import asyncio
from datetime import date, datetime, timedelta, timezone
import html
import logging
import re
from typing import Any, Optional
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    CallbackQueryHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)
from src.analytics import analyze_run, evaluate_morning_readiness
from src.coach_ai import CoachAI
from src.crypto import SecretCipher
from src.db import Database
from src.formatting import split_telegram_message, to_telegram_html
from src.garmin_service import GarminAuthError, GarminMFARequired, GarminService
from src.periodization import (
    estimate_vdot_from_run,
    format_vdot_profile_text,
    generate_auto_blocks,
    parse_distance_km,
    parse_flexible_race_date,
)

logger = logging.getLogger(__name__)

# Conversation states
(
    ONB_NAME_AGE,
    ONB_RACE1,
    ONB_RACE2,
    ONB_VDOT,
    ONB_PLAN_MODE,
    ONB_BYOP_TEXT,
    ONB_BYOP_CONFIRM,
    GARMIN_EMAIL,
    GARMIN_PASSWORD,
    GARMIN_MFA,
    PLAN_BYOP_INPUT,
    PLAN_BYOP_CONFIRM,
    PLAN_RACE_SELECT,
    PLAN_RACE_DATE_INPUT,
    SETTINGS_VDOT_INPUT,
) = range(15)


def _cancel_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("❌ Batal", callback_data="wizard_cancel")]])


def _main_menu_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🏃 Sync & Evaluasi Lari", callback_data="dash_sync"),
                InlineKeyboardButton("🌅 Cek Readiness", callback_data="dash_readiness"),
            ],
            [
                InlineKeyboardButton("📊 Progres Mingguan (/meso)", callback_data="dash_meso"),
                InlineKeyboardButton("🏆 Target Race (/makro)", callback_data="dash_makro"),
            ],
            [
                InlineKeyboardButton("📋 Plan & Tanggal Race", callback_data="dash_plan"),
                InlineKeyboardButton("⚙️ Settings", callback_data="dash_settings"),
            ],
            [
                InlineKeyboardButton("🏋️ Catat S&C", callback_data="dash_log_sc"),
                InlineKeyboardButton("🛌 Catat Rest/Sakit", callback_data="dash_rest"),
            ],
            [
                InlineKeyboardButton("🔗 Konek Garmin", callback_data="reconnect_garmin"),
                InlineKeyboardButton("📖 Daftar Isi & Panduan", callback_data="dash_help"),
            ],
        ]
    )


HELP_GUIDE_TEXT = """📖 <b>DAFTAR ISI &amp; PANDUAN PACELAB</b>

<b>1. Setup Awal</b>
• /start — Menu utama tombol cepat &amp; daftar profil baru
• /connect_garmin — Hubungkan akun Garmin (aman &amp; terenkripsi)

<b>2. Evaluasi &amp; Catatan Harian</b>
• /sync — Tarik &amp; evaluasi lari terbaru (atau /sync YYYY-MM-DD / kemarin untuk tanggal tertentu)
• /log_sc — Catat sesi Strength Training manual (tinggal ketuk tombol pilihan)
• /rest — Catat hari istirahat atau sakit agar tidak dianggap bolos

<b>3. Mingguan, Target Race &amp; Rencana</b>
• /meso — Evaluasi mingguan: kuota sesi, volume km, timing S&amp;C, &amp; tidur (otomatis Minggu 20:00 WIB)
• /makro — Lintasan Target Race 1/2, hitung mundur, &amp; tren kebugaran
• /plan — Lihat daftar latihan aktif, semua fase, ganti plan, atau ubah tanggal race

<b>4. Pengaturan</b>
• /settings — Profil VDOT &amp; Pace (/km), Morning Check (05:00-09:00 WIB), Update VDOT, Tarik Riwayat, &amp; Re-connect Garmin
• /cancel — Batalkan proses input yang sedang berjalan"""


def parse_sync_date_arg(args: list[str], today: Optional[date] = None) -> Optional[date]:
    """Parse optional date argument for /sync (YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY, or kemarin)."""
    if not args:
        return None
    ref_today = today or date.today()
    token = args[0].strip().lower()
    if token in {"hari_ini", "today"}:
        return ref_today
    if token in {"kemarin", "yesterday"}:
        return ref_today - timedelta(days=1)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", token):
        return date.fromisoformat(token)
    m = re.fullmatch(r"(\d{2})[-/](\d{2})[-/](\d{4})", token)
    if m:
        day_s, mon_s, yr_s = m.groups()
        return date(int(yr_s), int(mon_s), int(day_s))
    raise ValueError("Format tanggal tidak dikenali. Gunakan `YYYY-MM-DD`, `DD-MM-YYYY`, atau `kemarin`.")


CATEGORY_ICONS = {
    "easy": "🏃",
    "quality": "⚡",
    "long_run": "🛣️",
    "strength": "🏋️",
}


def _format_sessions_preview(blocks: list[dict[str, Any]]) -> str:
    today_iso = date.today().isoformat()
    lines: list[str] = []
    for b in blocks[:6]:
        s_date = b.get("start_date") or "?"
        e_date = b.get("end_date") or "?"
        is_active = s_date != "?" and e_date != "?" and s_date <= today_iso <= e_date
        active_tag = " ✅ <i>(Aktif)</i>" if is_active else ""
        b_name = html.escape(str(b.get("block_name") or ""))
        lines.append(f"<b>{b_name}</b>{active_tag}")
        lines.append(f"📅 {s_date} s/d {e_date}")
        if b.get("weekly_volume_target"):
            lines.append(f"🎯 Target: {html.escape(str(b.get('weekly_volume_target')))}")
        for s in (b.get("sessions") or [])[:6]:
            if isinstance(s, dict):
                icon = CATEGORY_ICONS.get(s.get("category") or "", "•")
                cnt = s.get("count") or 1
                day_val = s.get("day")
                day_suffix = f" ({html.escape(str(day_val))})" if day_val else ""
                lbl = html.escape(str(s.get("label") or ""))
                lines.append(f"• {icon} {lbl} — <b>{cnt}x/mgg</b>{day_suffix}")
            else:
                lines.append(f"• {html.escape(str(s))}")
        lines.append("")
    return "\n".join(lines).strip()


class PaceLabBot:
    """Multi-user Telegram bot controller for paceLab."""

    def __init__(self, db: Database, cipher: SecretCipher, coach: CoachAI) -> None:
        self.db = db
        self.cipher = cipher
        self.coach = coach

    # --- Helpers ---
    def _get_garmin_for_user(self, user: dict[str, Any]) -> GarminService:
        token_enc = user.get("garmin_token_encrypted")
        if not token_enc:
            raise GarminAuthError("Akun Garmin belum terhubung.")
        token_dump = self.cipher.decrypt(token_enc)
        return GarminService.from_token_dump(token_dump)

    async def _send_formatted(
        self,
        chat_id: int,
        raw_text: str,
        context: ContextTypes.DEFAULT_TYPE,
        edit_message: Any = None,
        reply_markup: Any = None,
    ) -> None:
        html_text = to_telegram_html(raw_text)
        chunks = split_telegram_message(html_text)
        if edit_message and len(chunks) == 1:
            await edit_message.edit_text(chunks[0], parse_mode="HTML", reply_markup=reply_markup)
            return
        if edit_message:
            try:
                await edit_message.delete()
            except Exception:
                pass
        for idx, chunk in enumerate(chunks):
            markup = reply_markup if idx == len(chunks) - 1 else None
            await context.bot.send_message(chat_id=chat_id, text=chunk, parse_mode="HTML", reply_markup=markup)

    async def backfill_user_history(
        self, user_id: int, garmin: GarminService, days: int = 90
    ) -> tuple[int, Optional[float]]:
        """Import running activities within last N days (plus recent 7d strength) for baseline & /makro."""
        runs = await asyncio.to_thread(garmin.get_runs_last_days, days, 100)
        inserted = 0
        best_vdot: Optional[float] = None
        for run in runs:
            act_id = str(run.get("activityId"))
            if not act_id:
                continue
            start_local = run.get("startTimeLocal") or ""
            analysis = analyze_run(run, {}, wellness_today=None, baseline=None, active_block=None)
            est_v = estimate_vdot_from_run(analysis.distance_km, analysis.duration_seconds)
            if est_v and (best_vdot is None or est_v > best_vdot):
                best_vdot = est_v

            if self.db.activity_exists(act_id):
                continue
            self.db.log_activity(
                {
                    "user_id": user_id,
                    "garmin_activity_id": act_id,
                    "activity_date": start_local[:10],
                    "activity_started_at": self._format_garmin_start_iso(start_local),
                    "activity_type": "run",
                    "session_label": analysis.activity_name,
                    "distance_km": analysis.distance_km,
                    "duration_seconds": analysis.duration_seconds,
                    "raw_pace_sec_per_km": analysis.raw_pace_sec_per_km,
                    "gap_pace_sec_per_km": analysis.gap_pace_sec_per_km,
                    "avg_hr": analysis.avg_hr,
                    "max_hr": analysis.max_hr,
                    "efficiency_factor": analysis.efficiency_factor,
                    "gct_balance_left_pct": analysis.gct_balance_left_pct,
                    "avg_cadence": analysis.avg_cadence,
                    "signal_status": "green",
                }
            )
            inserted += 1

        # Also backfill recent 7d strength activities silently so 48h rule & weekly meso stay accurate
        strength_acts = await asyncio.to_thread(garmin.get_recent_strength, 7)
        for s_act in strength_acts:
            s_id = str(s_act.get("activityId"))
            if not s_id or self.db.activity_exists(s_id):
                continue
            guess_focus, _ = await asyncio.to_thread(garmin.get_strength_focus, s_id)
            start_local = s_act.get("startTimeLocal") or ""
            self.db.log_activity(
                {
                    "user_id": user_id,
                    "garmin_activity_id": s_id,
                    "activity_date": start_local[:10],
                    "activity_started_at": self._format_garmin_start_iso(start_local),
                    "activity_type": "strength",
                    "sc_focus": guess_focus,
                    "session_label": s_act.get("activityName") or "Strength",
                    "duration_seconds": int(round(float(s_act.get("duration") or 0))),
                }
            )

        user = self.db.get_user(user_id)
        applied_vdot = None
        if user and user.get("vdot") is None and best_vdot is not None:
            self.db.upsert_user({"chat_id": user_id, "vdot": best_vdot})
            applied_vdot = best_vdot
        return inserted, applied_vdot

    async def _send_reconnect_prompt(self, chat_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔄 Re-connect Garmin", callback_data="reconnect_garmin")]]
        )
        await context.bot.send_message(
            chat_id=chat_id,
            text="⚠️ Sesi Garmin Anda kedaluwarsa atau gagal diakses. Silakan hubungkan ulang akun Garmin Anda.",
            reply_markup=kb,
        )

    async def wizard_cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data.clear()
        if update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.edit_message_text("Proses dibatalkan.")
        elif update.message:
            await update.message.reply_text("Proses dibatalkan.")
        return ConversationHandler.END

    # --- /start Onboarding Wizard ---
    async def start_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        chat_id = update.effective_chat.id
        existing = self.db.get_user(chat_id)
        if existing and existing.get("name"):
            garmin_status = "Terhubung ✅" if existing.get("garmin_token_encrypted") else "Belum Terhubung ⚠️"
            await update.message.reply_text(
                f"Halo kembali, {existing['name']}.\n"
                f"Status Garmin: {garmin_status}\n\n"
                "Pilih menu di bawah untuk mulai:",
                reply_markup=_main_menu_markup(),
            )
            return ConversationHandler.END

        await update.message.reply_text(
            "Selamat datang di **paceLab**.\n"
            "Mari siapkan profil Anda dalam beberapa langkah singkat.\n\n"
            "1️⃣ Masukkan **Nama Panggilan** dan **Usia** Anda (pisahkan koma, contoh: `Fahmi, 28`):",
            parse_mode="Markdown",
            reply_markup=_cancel_markup(),
        )
        return ONB_NAME_AGE

    async def onb_name_age(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        parts = [p.strip() for p in update.message.text.split(",")]
        if len(parts) < 2 or not parts[1].isdigit():
            await update.message.reply_text(
                "Format belum sesuai. Contoh: `Fahmi, 28`",
                parse_mode="Markdown",
                reply_markup=_cancel_markup(),
            )
            return ONB_NAME_AGE

        age = int(parts[1])
        hr_max = 220 - age
        context.user_data["onb_name"] = parts[0]
        context.user_data["onb_age"] = age
        context.user_data["onb_hr_max"] = hr_max

        await update.message.reply_text(
            f"Oke, {parts[0]} (estimasi HR Max: {hr_max} bpm).\n\n"
            "2️⃣ Masukkan **Target Race 1 (Utama)** dengan format:\n"
            "`Nama Race, Jarak, Tanggal, Target Pace(opsional)`\n"
            "*(Tanggal boleh eksak `2027-05-23` atau estimasi bulan `2027-05`)*\n"
            "Contoh: `10K Sub-50, 10km, 2027-05, 5:00`",
            parse_mode="Markdown",
            reply_markup=_cancel_markup(),
        )
        return ONB_RACE1

    async def onb_race1(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        parts = [p.strip() for p in update.message.text.split(",")]
        if len(parts) < 3:
            await update.message.reply_text(
                "Format kurang lengkap. Contoh: `10K Sub-50, 10km, 2027-05, 5:00`",
                parse_mode="Markdown",
                reply_markup=_cancel_markup(),
            )
            return ONB_RACE1
        try:
            dist = parse_distance_km(parts[1])
            race_iso, is_est = parse_flexible_race_date(parts[2])
        except ValueError:
            await update.message.reply_text(
                "Jarak harus angka (contoh `10` atau `21.1`) dan tanggal harus `YYYY-MM-DD` atau `YYYY-MM`.",
                parse_mode="Markdown",
                reply_markup=_cancel_markup(),
            )
            return ONB_RACE1

        context.user_data["race1"] = {
            "name": parts[0],
            "distance_km": dist,
            "race_date": race_iso,
            "is_estimated_date": is_est,
            "target_pace": parts[3] if len(parts) > 3 else None,
        }

        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("⏭️ Lewati Race 2 (1 Race Saja)", callback_data="skip_race2")],
                [InlineKeyboardButton("❌ Batal", callback_data="wizard_cancel")],
            ]
        )
        await update.message.reply_text(
            "3️⃣ Jika ada **Target Race 2 (Lanjutan)**, kirim dengan format yang sama:\n"
            "`HM Sub-2:00, 21.1, 2027-09, 5:40`\n"
            "Atau klik tombol Lewati jika hanya fokus 1 race:",
            parse_mode="Markdown",
            reply_markup=kb,
        )
        return ONB_RACE2

    async def onb_race2(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if update.callback_query:
            await update.callback_query.answer()
            context.user_data["race2"] = None
            target_msg = update.callback_query.message
        else:
            parts = [p.strip() for p in update.message.text.split(",")]
            if len(parts) < 3:
                await update.message.reply_text(
                    "Format kurang lengkap. Contoh: `HM Sub-2:00, 21.1, 2027-09, 5:40`",
                    parse_mode="Markdown",
                    reply_markup=_cancel_markup(),
                )
                return ONB_RACE2
            try:
                dist = parse_distance_km(parts[1])
                race_iso, is_est = parse_flexible_race_date(parts[2])
            except ValueError:
                await update.message.reply_text(
                    "Jarak harus angka (contoh `21.1`) dan tanggal `YYYY-MM-DD` atau `YYYY-MM`.",
                    parse_mode="Markdown",
                    reply_markup=_cancel_markup(),
                )
                return ONB_RACE2
            context.user_data["race2"] = {
                "name": parts[0],
                "distance_km": dist,
                "race_date": race_iso,
                "is_estimated_date": is_est,
                "target_pace": parts[3] if len(parts) > 3 else None,
            }
            target_msg = update.message

        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("🔍 Belum tahu (Scan Garmin nanti)", callback_data="vdot_auto")],
                [InlineKeyboardButton("❌ Batal", callback_data="wizard_cancel")],
            ]
        )
        await target_msg.reply_text(
            "4️⃣ Masukkan angka **VDOT** Anda saat ini (contoh: `36`), atau klik tombol di bawah jika belum tahu:",
            parse_mode="Markdown",
            reply_markup=kb,
        )
        return ONB_VDOT

    async def onb_vdot(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if update.callback_query:
            await update.callback_query.answer()
            context.user_data["onb_vdot"] = None
            target_msg = update.callback_query.message
        else:
            try:
                context.user_data["onb_vdot"] = float(update.message.text.strip())
            except ValueError:
                await update.message.reply_text(
                    "Masukkan angka VDOT valid (contoh: `36`).",
                    parse_mode="Markdown",
                    reply_markup=_cancel_markup(),
                )
                return ONB_VDOT
            target_msg = update.message

        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("📋 BYOP (Saya punya Training Block sendiri)", callback_data="mode_byop")],
                [InlineKeyboardButton("⚙️ Auto-Generate (Buatkan otomatis)", callback_data="mode_auto")],
                [InlineKeyboardButton("❌ Batal", callback_data="wizard_cancel")],
            ]
        )
        await target_msg.reply_text(
            "5️⃣ Pilih mode **Training Block** Anda:",
            parse_mode="Markdown",
            reply_markup=kb,
        )
        return ONB_PLAN_MODE

    async def onb_plan_mode(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id
        mode = "byop" if query.data == "mode_byop" else "auto"

        hr_max = context.user_data["onb_hr_max"]
        self.db.upsert_user(
            {
                "chat_id": chat_id,
                "name": context.user_data["onb_name"],
                "age": context.user_data["onb_age"],
                "hr_max": hr_max,
                "hr_zone2_min": int(round(hr_max * 0.65)),
                "hr_zone2_max": int(round(hr_max * 0.79)),
                "vdot": context.user_data.get("onb_vdot"),
                "plan_mode": mode,
            }
        )
        r1 = context.user_data["race1"]
        self.db.replace_race_goal(
            chat_id,
            "primary",
            r1["name"],
            r1["distance_km"],
            r1["race_date"],
            r1["is_estimated_date"],
            r1.get("target_pace"),
        )
        r2 = context.user_data.get("race2")
        if r2:
            self.db.replace_race_goal(
                chat_id,
                "secondary",
                r2["name"],
                r2["distance_km"],
                r2["race_date"],
                r2["is_estimated_date"],
                r2.get("target_pace"),
            )

        if mode == "auto":
            blocks = generate_auto_blocks(
                r1["name"],
                r1["distance_km"],
                r1["race_date"],
                r2["name"] if r2 else None,
                r2["distance_km"] if r2 else None,
                r2["race_date"] if r2 else None,
            )
            self.db.save_training_blocks(chat_id, blocks, is_locked=False)
            context.user_data.clear()
            await query.edit_message_text(
                f"✅ Profil & {len(blocks)} blok latihan otomatis siap!\n"
                "Langkah terakhir: jalankan /connect_garmin untuk menghubungkan akun Garmin Anda."
            )
            return ConversationHandler.END

        await query.edit_message_text(
            "Silakan **paste teks** atau **kirim file `.md`** rencana latihan Anda sekarang.\n\n"
            "*(Format bebas: boleh berupa daftar menu mingguan tanpa hari, jadwal Senin–Minggu, atau gabungan fase. Sesi Prehab tidak perlu ditulis)*",
            parse_mode="Markdown",
            reply_markup=_cancel_markup(),
        )
        return ONB_BYOP_TEXT

    async def onb_byop_receive(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        raw_text = ""
        if update.message.document:
            file = await update.message.document.get_file()
            raw_bytes = await file.download_as_bytearray()
            raw_text = raw_bytes.decode("utf-8", errors="ignore")
        elif update.message.text:
            raw_text = update.message.text

        if not raw_text.strip():
            await update.message.reply_text("Teks kosong. Kirim ulang teks atau file `.md` Anda.")
            return ONB_BYOP_TEXT

        await update.message.reply_text("⏳ Membaca dan menyusun kuota mingguan Training Block Anda...")
        try:
            blocks = self.coach.parse_byop_plan(raw_text)
            if not blocks:
                await update.message.reply_text("Plan tidak terbaca. Pastikan teks berisi daftar sesi latihan.")
                return ONB_BYOP_TEXT
            context.user_data["parsed_blocks"] = blocks
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✅ Konfirmasi & Kunci Plan", callback_data="byop_lock")],
                    [InlineKeyboardButton("❌ Batal", callback_data="wizard_cancel")],
                ]
            )
            await update.message.reply_text(
                "<b>Preview Training Block Terdeteksi:</b>\n\n" + _format_sessions_preview(blocks),
                parse_mode="HTML",
                reply_markup=kb,
            )
            return ONB_BYOP_CONFIRM
        except Exception as exc:
            logger.exception("Error parsing onboarding BYOP plan: %s", exc)
            await update.message.reply_text(f"❌ Gagal memproses plan: {exc}")
            return ONB_BYOP_TEXT

    async def onb_byop_confirm(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id
        blocks = context.user_data.get("parsed_blocks") or []
        self.db.save_training_blocks(chat_id, blocks, is_locked=True)
        context.user_data.clear()
        await query.edit_message_text(
            "✅ Training Block BYOP dikunci sebagai *Source of Truth*.\n"
            "Jalankan /connect_garmin untuk menghubungkan akun Garmin Anda.",
            parse_mode="Markdown",
        )
        return ConversationHandler.END

    # --- /connect_garmin Wizard ---
    async def connect_garmin_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        target = update.callback_query.message if update.callback_query else update.message
        if update.callback_query:
            await update.callback_query.answer()
        await target.reply_text(
            "Masukkan **Email Garmin** Anda:",
            parse_mode="Markdown",
            reply_markup=_cancel_markup(),
        )
        return GARMIN_EMAIL

    async def garmin_email_step(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data["garmin_email"] = update.message.text.strip()
        await update.message.reply_text(
            "Masukkan **Password Garmin** Anda:\n*(Pesan ini akan langsung dihapus otomatis demi keamanan)*",
            parse_mode="Markdown",
            reply_markup=_cancel_markup(),
        )
        return GARMIN_PASSWORD

    async def garmin_password_step(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        password = update.message.text
        try:
            await update.message.delete()
        except Exception:
            pass

        email = context.user_data.get("garmin_email", "")
        chat_id = update.effective_chat.id
        context.user_data["garmin_password"] = password

        status_msg = await context.bot.send_message(
            chat_id=chat_id,
            text="⏳ Sedang menghubungkan ke Garmin Connect...\n(Proses verifikasi keamanan membutuhkan sekitar 5–20 detik, mohon tunggu)",
        )

        try:
            garmin, token_dump = await asyncio.to_thread(GarminService.login, email, password)
        except GarminMFARequired as mfa_err:
            context.user_data["mfa_state"] = mfa_err.mfa_state
            await status_msg.edit_text(
                "🔐 Akun Garmin Anda menggunakan 2FA. Masukkan kode 2FA yang masuk ke email/authenticator Anda:",
                reply_markup=_cancel_markup(),
            )
            return GARMIN_MFA
        except GarminAuthError as err:
            context.user_data.clear()
            await status_msg.edit_text(f"❌ {err}")
            return ConversationHandler.END

        return await self._finalize_garmin_connect(
            chat_id, context, garmin, email, password, token_dump, status_msg=status_msg
        )

    async def garmin_mfa_step(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        code = update.message.text.strip()
        chat_id = update.effective_chat.id
        mfa_state = context.user_data.get("mfa_state")
        email = context.user_data.get("garmin_email", "")
        password = context.user_data.get("garmin_password", "")

        status_msg = await update.message.reply_text("⏳ Memverifikasi kode 2FA Garmin...")
        try:
            garmin, token_dump = await asyncio.to_thread(GarminService.resume_mfa, mfa_state, code)
        except GarminAuthError as err:
            context.user_data.clear()
            await status_msg.edit_text(f"❌ {err}")
            return ConversationHandler.END

        return await self._finalize_garmin_connect(
            chat_id, context, garmin, email, password, token_dump, status_msg=status_msg
        )

    async def _finalize_garmin_connect(
        self,
        chat_id: int,
        context: ContextTypes.DEFAULT_TYPE,
        garmin: GarminService,
        email: str,
        password: str,
        token_dump: str,
        status_msg: Any = None,
    ) -> int:
        user_row = self.db.get_user(chat_id) or {}
        hr_zones = await asyncio.to_thread(garmin.get_user_hr_zones, user_row.get("hr_max"))
        user_update: dict[str, Any] = {
            "chat_id": chat_id,
            "garmin_email": email,
            "garmin_password_encrypted": self.cipher.encrypt(password),
            "garmin_token_encrypted": self.cipher.encrypt(token_dump),
            "is_active": True,
        }
        if hr_zones:
            user_update["hr_zones"] = hr_zones
            if hr_zones.get("Z2"):
                user_update["hr_zone2_min"] = hr_zones["Z2"]["min_bpm"]
                user_update["hr_zone2_max"] = hr_zones["Z2"]["max_bpm"]
            if hr_zones.get("hr_max"):
                user_update["hr_max"] = hr_zones["hr_max"]

        self.db.upsert_user(user_update)
        wellness = await asyncio.to_thread(garmin.get_daily_wellness, date.today())
        self.db.upsert_wellness(chat_id, wellness)
        imported, est_vdot = await self.backfill_user_history(chat_id, garmin, days=90)
        context.user_data.clear()
        vdot_note = f"\n🔍 Estimasi VDOT awal dari riwayat Garmin: {est_vdot} (bisa diubah di /settings)." if est_vdot else ""
        zone_note = "\n❤️ Zona HR berhasil disinkronkan dari profil Garmin." if hr_zones else ""
        success_text = (
            f"✅ Garmin berhasil terhubung & token dienkripsi aman! ({imported} riwayat lari terakhir diimpor untuk baseline).{vdot_note}{zone_note}\n"
            "Ketik /sync untuk evaluasi lari terbaru Anda."
        )
        if status_msg:
            await status_msg.edit_text(success_text)
        else:
            await context.bot.send_message(chat_id=chat_id, text=success_text)
        return ConversationHandler.END

    # --- /sync Command ---
    async def sync_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        user = self.db.get_user(chat_id)
        if not user or not user.get("garmin_token_encrypted"):
            await update.message.reply_text("Akun Garmin belum terhubung. Jalankan /connect_garmin terlebih dahulu.")
            return

        wib_today = datetime.now(timezone(timedelta(hours=7))).date()
        try:
            target_date = parse_sync_date_arg(context.args or [], today=wib_today)
        except ValueError as exc:
            await update.message.reply_text(f"❌ {exc}", parse_mode="Markdown")
            return

        if target_date is None:
            loading_msg = await update.message.reply_text("⏳ Menarik data Garmin & menganalisis sesi terbaru...")
        else:
            loading_msg = await update.message.reply_text(
                f"⏳ Menarik data Garmin & mengevaluasi sesi pada `{target_date.isoformat()}`...",
                parse_mode="Markdown",
            )
        try:
            garmin = self._get_garmin_for_user(user)
            if target_date is None:
                await self.sync_and_evaluate_user(user, garmin, context, force_latest=True, loading_msg=loading_msg)
            else:
                await self.evaluate_runs_for_date(user, garmin, target_date, context, loading_msg=loading_msg)
        except GarminAuthError:
            try:
                await loading_msg.delete()
            except Exception:
                pass
            await self._send_reconnect_prompt(chat_id, context)

    async def evaluate_runs_for_date(
        self,
        user: dict[str, Any],
        garmin: GarminService,
        target_date: date,
        context: ContextTypes.DEFAULT_TYPE,
        loading_msg: Any = None,
        force_reeval: bool = False,
        target_garmin_id: Optional[str] = None,
    ) -> None:
        """Evaluate all running sessions on target_date chronologically (with Opsi A cache)."""
        chat_id = user["chat_id"]
        runs = await asyncio.to_thread(garmin.get_runs_by_date, target_date)
        if target_garmin_id:
            runs = [r for r in runs if str(r.get("activityId")) == str(target_garmin_id)]

        if not runs:
            msg = f"Tidak ditemukan aktivitas lari pada `{target_date.isoformat()}`."
            if loading_msg:
                await loading_msg.edit_text(msg, parse_mode="Markdown")
            else:
                await context.bot.send_message(chat_id=chat_id, text=msg, parse_mode="Markdown")
            return

        # Sync historical strength window [target_date - 5d, target_date] silently for 48h rule accuracy
        strength_acts = await asyncio.to_thread(garmin.get_strength_for_window, target_date, 5)
        for s_act in strength_acts:
            s_id = str(s_act.get("activityId") or "")
            if s_id and not self.db.activity_exists(s_id):
                guess_focus, _ = await asyncio.to_thread(garmin.get_strength_focus, s_id)
                s_local = s_act.get("startTimeLocal") or ""
                self.db.log_activity(
                    {
                        "user_id": chat_id,
                        "garmin_activity_id": s_id,
                        "activity_date": s_local[:10] or target_date.isoformat(),
                        "activity_started_at": self._format_garmin_start_iso(s_local),
                        "activity_type": "strength",
                        "sc_focus": guess_focus,
                        "session_label": s_act.get("activityName") or "Strength",
                        "duration_seconds": int(round(float(s_act.get("duration") or 0))),
                    }
                )

        wellness = await asyncio.to_thread(garmin.get_daily_wellness, target_date)
        self.db.upsert_wellness(chat_id, wellness)
        active_block = self.db.get_active_block(chat_id)

        first_msg_target = loading_msg
        for run in runs:
            act_id = str(run.get("activityId") or "")
            if not act_id:
                continue

            existing = self.db.get_activity_by_garmin_id(chat_id, act_id)
            if existing and existing.get("ai_evaluation") and not force_reeval:
                kb = InlineKeyboardMarkup(
                    [[InlineKeyboardButton("🔄 Evaluasi Ulang", callback_data=f"reeval_{act_id}")]]
                )
                await self._send_formatted(
                    chat_id,
                    str(existing["ai_evaluation"]),
                    context,
                    edit_message=first_msg_target,
                    reply_markup=kb,
                )
                first_msg_target = None
                continue

            run_start_local = run.get("startTimeLocal") or ""
            ref_iso = self._format_garmin_start_iso(run_start_local)
            ref_dt = datetime.fromisoformat(ref_iso) if ref_iso else datetime.combine(
                target_date, datetime.max.time(), tzinfo=timezone(timedelta(hours=7))
            )

            details = await asyncio.to_thread(garmin.get_activity_details, act_id)
            baseline = self.db.get_baseline_metrics(
                chat_id,
                days=28,
                reference_date=target_date,
                reference_dt=ref_dt,
                exclude_garmin_id=act_id,
            )
            analysis = analyze_run(
                run,
                details,
                wellness_today=wellness,
                baseline=baseline,
                active_block=active_block,
            )
            evaluation_text = await asyncio.to_thread(
                self.coach.evaluate_run,
                analysis,
                wellness_today=wellness,
                baseline=baseline,
                recent_sc_hours_ago=baseline.get("last_lower_sc_hours_ago"),
            )
            self.db.upsert_activity_log(
                {
                    "user_id": chat_id,
                    "garmin_activity_id": act_id,
                    "activity_date": target_date.isoformat(),
                    "activity_started_at": ref_iso,
                    "activity_type": "run",
                    "session_label": analysis.activity_name,
                    "distance_km": analysis.distance_km,
                    "duration_seconds": analysis.duration_seconds,
                    "raw_pace_sec_per_km": analysis.raw_pace_sec_per_km,
                    "gap_pace_sec_per_km": analysis.gap_pace_sec_per_km,
                    "avg_hr": analysis.avg_hr,
                    "max_hr": analysis.max_hr,
                    "efficiency_factor": analysis.efficiency_factor,
                    "cardiac_drift_pct": analysis.cardiac_drift_pct,
                    "gct_balance_left_pct": analysis.gct_balance_left_pct,
                    "avg_cadence": analysis.avg_cadence,
                    "signal_status": analysis.signal_status,
                    "ai_evaluation": evaluation_text,
                }
            )
            await self._send_formatted(
                chat_id,
                evaluation_text,
                context,
                edit_message=first_msg_target,
            )
            first_msg_target = None

    async def reeval_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id
        act_id = query.data.replace("reeval_", "", 1)

        user = self.db.get_user(chat_id)
        if not user or not user.get("garmin_token_encrypted"):
            await query.message.reply_text("Akun Garmin belum terhubung. Jalankan /connect_garmin terlebih dahulu.")
            return

        existing = self.db.get_activity_by_garmin_id(chat_id, act_id)
        if not existing or not existing.get("activity_date"):
            await query.edit_message_text("Data aktivitas tidak ditemukan di database.")
            return

        target_date = date.fromisoformat(str(existing["activity_date"])[:10])
        await query.edit_message_text("⏳ Mengevaluasi ulang sesi dengan konteks historis terbaru...")
        try:
            garmin = self._get_garmin_for_user(user)
            await self.evaluate_runs_for_date(
                user,
                garmin,
                target_date,
                context,
                loading_msg=query.message,
                force_reeval=True,
                target_garmin_id=act_id,
            )
        except GarminAuthError:
            await query.message.delete()
            await self._send_reconnect_prompt(chat_id, context)

    def _format_garmin_start_iso(self, start_time_local: str) -> Optional[str]:
        raw = (start_time_local or "").strip()
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw.replace(" ", "T"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone(timedelta(hours=7)))
            return dt.isoformat()
        except ValueError:
            return None

    def _build_plan_overview(self, chat_id: int) -> tuple[str, InlineKeyboardMarkup]:
        block = self.db.get_active_block(chat_id)
        goals = self.db.get_race_goals(chat_id)
        goal_lines = [
            f"• <b>{html.escape(str(g['race_name']))}</b> ({g['distance_km']} km) — {g['race_date']}{' <i>(~Estimasi)</i>' if g.get('is_estimated_date') else ''}"
            for g in goals
        ]
        if block:
            block_txt = _format_sessions_preview(
                [
                    {
                        "block_name": block["block_name"],
                        "start_date": block["start_date"],
                        "end_date": block["end_date"],
                        "weekly_volume_target": block.get("weekly_volume_target"),
                        "sessions": block.get("sessions_json") or [],
                    }
                ]
            )
            block_info = f"📋 <b>RENCANA LATIHAN AKTIF</b>\n\n{block_txt}"
        else:
            block_info = "Belum ada blok aktif."

        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("📅 Lihat Semua Fase", callback_data="dash_all_phases")],
                [InlineKeyboardButton("📋 Import / Ganti Plan BYOP", callback_data="plan_import_byop")],
                [InlineKeyboardButton("📅 Ubah Tanggal Race", callback_data="plan_edit_race_date")],
                [InlineKeyboardButton("🔄 Hitung Ulang Auto-Plan", callback_data="plan_regen_auto")],
            ]
        )
        text = f"{block_info}\n\n🏆 <b>Target Race:</b>\n" + ("\n".join(goal_lines) or "-")
        return text, kb

    async def sync_and_evaluate_user(
        self,
        user: dict[str, Any],
        garmin: GarminService,
        context: ContextTypes.DEFAULT_TYPE,
        force_latest: bool = False,
        loading_msg: Any = None,
    ) -> None:
        chat_id = user["chat_id"]
        runs = await asyncio.to_thread(garmin.get_recent_runs, 3)
        if not runs:
            if force_latest:
                if loading_msg:
                    await loading_msg.edit_text("Belum ada aktivitas lari terbaru di Garmin.")
                else:
                    await context.bot.send_message(chat_id=chat_id, text="Belum ada aktivitas lari terbaru di Garmin.")
            return

        strength_acts = await asyncio.to_thread(garmin.get_recent_strength, 5)
        for s_act in strength_acts:
            s_id = str(s_act.get("activityId"))
            if not self.db.activity_exists(s_id):
                guess_focus, exercises = await asyncio.to_thread(garmin.get_strength_focus, s_id)
                start_local = s_act.get("startTimeLocal") or ""
                self.db.log_activity(
                    {
                        "user_id": chat_id,
                        "garmin_activity_id": s_id,
                        "activity_date": start_local[:10],
                        "activity_started_at": self._format_garmin_start_iso(start_local),
                        "activity_type": "strength",
                        "sc_focus": guess_focus,
                        "session_label": s_act.get("activityName") or "Strength",
                        "duration_seconds": int(round(float(s_act.get("duration") or 0))),
                    }
                )
                guess_txt = {
                    "upper": "Upper / Core",
                    "lower_full": "Lower / Full Body",
                    "unknown": "belum teridentifikasi",
                }[guess_focus]
                ex_hint = f"\nGerakan: {', '.join(exercises)}" if exercises else ""
                kb = InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("💪 Upper / Core (Non-Kuota Lari)", callback_data=f"sc_confirm_{s_id}_upper")],
                        [InlineKeyboardButton("🏋️ Lower / Full Body (S&C Lari)", callback_data=f"sc_confirm_{s_id}_lower_full")],
                    ]
                )
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=f"🏋️ Terdeteksi S&C Garmin ({start_local[:16]} | estimasi: {guess_txt}).{ex_hint}\nKonfirmasi bagian latihan:",
                    reply_markup=kb,
                )

        target_run = runs[0]
        act_id = str(target_run["activityId"])
        if not force_latest and self.db.activity_exists(act_id):
            return

        run_start_local = target_run.get("startTimeLocal") or ""
        act_date_str = run_start_local[:10]
        details = await asyncio.to_thread(garmin.get_activity_details, act_id)
        wellness = await asyncio.to_thread(garmin.get_daily_wellness, date.fromisoformat(act_date_str))
        self.db.upsert_wellness(chat_id, wellness)

        baseline = self.db.get_baseline_metrics(chat_id, days=28)
        active_block = self.db.get_active_block(chat_id)

        analysis = analyze_run(
            target_run,
            details,
            wellness_today=wellness,
            baseline=baseline,
            active_block=active_block,
        )
        evaluation_text = self.coach.evaluate_run(
            analysis,
            wellness_today=wellness,
            baseline=baseline,
            recent_sc_hours_ago=baseline.get("last_lower_sc_hours_ago"),
        )

        if not self.db.activity_exists(act_id):
            self.db.log_activity(
                {
                    "user_id": chat_id,
                    "garmin_activity_id": act_id,
                    "activity_date": act_date_str,
                    "activity_started_at": self._format_garmin_start_iso(run_start_local),
                    "activity_type": "run",
                    "session_label": analysis.activity_name,
                    "distance_km": analysis.distance_km,
                    "duration_seconds": analysis.duration_seconds,
                    "raw_pace_sec_per_km": analysis.raw_pace_sec_per_km,
                    "gap_pace_sec_per_km": analysis.gap_pace_sec_per_km,
                    "avg_hr": analysis.avg_hr,
                    "max_hr": analysis.max_hr,
                    "efficiency_factor": analysis.efficiency_factor,
                    "cardiac_drift_pct": analysis.cardiac_drift_pct,
                    "gct_balance_left_pct": analysis.gct_balance_left_pct,
                    "avg_cadence": analysis.avg_cadence,
                    "signal_status": analysis.signal_status,
                    "ai_evaluation": evaluation_text,
                }
            )

        await self._send_formatted(chat_id, evaluation_text, context, edit_message=loading_msg)

    # --- /meso, /makro, /log_sc, /rest ---
    async def meso_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        if not self.db.get_user(chat_id):
            await update.message.reply_text("Profil belum terdaftar. Jalankan /start terlebih dahulu.")
            return
        loading = await update.message.reply_text("⏳ Menyusun ringkasan Meso pekan ini...")
        summary = self.db.get_weekly_summary(chat_id)
        text = await asyncio.to_thread(self.coach.evaluate_meso, summary)
        await self._send_formatted(chat_id, text, context, edit_message=loading)

    async def makro_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        if not self.db.get_user(chat_id):
            await update.message.reply_text("Profil belum terdaftar. Jalankan /start terlebih dahulu.")
            return
        loading = await update.message.reply_text("⏳ Menghitung lintasan Makro & tren 90 hari...")
        summary = self.db.get_makro_summary(chat_id)
        text = await asyncio.to_thread(self.coach.evaluate_makro, summary)
        await self._send_formatted(chat_id, text, context, edit_message=loading)
        if summary.get("total_runs_90d", 0) < 3:
            kb = InlineKeyboardMarkup(
                [[InlineKeyboardButton("📥 Tarik Riwayat 90 Hari dari Garmin", callback_data="settings_backfill")]]
            )
            await update.message.reply_text(
                "Data 90 hari di database masih minim. Klik tombol di bawah untuk mengimpor riwayat Garmin Anda:",
                reply_markup=kb,
            )

    async def log_sc_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not context.args:
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("🏋️ Lower Body Berat", callback_data="quick_sc_Lower Body Berat")],
                    [InlineKeyboardButton("💪 Upper / Core", callback_data="quick_sc_Upper / Core")],
                    [InlineKeyboardButton("🔥 Full Body S&C", callback_data="quick_sc_Full Body S&C")],
                ]
            )
            await update.message.reply_text(
                "Pilih jenis latihan S&amp;C hari ini (atau ketik <code>/log_sc catatan</code>):",
                parse_mode="HTML",
                reply_markup=kb,
            )
            return
        notes = " ".join(context.args)
        focus = "upper" if any(k in notes.lower() for k in ("upper", "core", "chest", "arm", "back")) else "lower_full"
        self.db.log_activity(
            {
                "user_id": update.effective_chat.id,
                "activity_date": date.today().isoformat(),
                "activity_started_at": datetime.now(timezone(timedelta(hours=7))).isoformat(),
                "activity_type": "strength",
                "sc_focus": focus,
                "session_label": "Manual S&C",
                "notes": notes,
            }
        )
        await update.message.reply_text(
            f"✅ Sesi S&C dicatat ({notes})."
        )

    async def rest_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not context.args:
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("😴 Rest Terencana", callback_data="quick_rest_Rest Terencana")],
                    [InlineKeyboardButton("🦵 Pemulihan Otot / Sendi", callback_data="quick_rest_Pemulihan Otot/Sendi")],
                    [InlineKeyboardButton("🤒 Sakit / Kurang Tidur", callback_data="quick_rest_Sakit / Kurang Tidur")],
                ]
            )
            await update.message.reply_text(
                "Pilih alasan istirahat hari ini (atau ketik <code>/rest alasan</code>):",
                parse_mode="HTML",
                reply_markup=kb,
            )
            return
        reason = " ".join(context.args)
        self.db.log_activity(
            {
                "user_id": update.effective_chat.id,
                "activity_date": date.today().isoformat(),
                "activity_type": "rest",
                "session_label": "Rest / Recovery",
                "notes": reason,
            }
        )
        await update.message.reply_text(f"✅ Hari istirahat dicatat ({reason}).")

    async def quick_log_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id
        data = query.data
        if data.startswith("quick_sc_"):
            notes = data.replace("quick_sc_", "", 1)
            focus = "upper" if "upper" in notes.lower() else "lower_full"
            self.db.log_activity(
                {
                    "user_id": chat_id,
                    "activity_date": date.today().isoformat(),
                    "activity_started_at": datetime.now(timezone(timedelta(hours=7))).isoformat(),
                    "activity_type": "strength",
                    "sc_focus": focus,
                    "session_label": "Manual S&C",
                    "notes": notes,
                }
            )
            await query.edit_message_text(f"✅ Sesi S&C dicatat ({notes}).")
        elif data.startswith("sc_confirm_"):
            rest = data.replace("sc_confirm_", "", 1)
            if rest.endswith("_lower_full"):
                act_id = rest[: -len("_lower_full")]
                focus = "lower_full"
                txt = "Lower / Full Body (aturan jeda 48 jam sebelum VO2max/R-Pace aktif)"
            else:
                act_id = rest[: -len("_upper")]
                focus = "upper"
                txt = "Upper / Core (aman, tidak memicu batasan 48 jam lari)"
            self.db.update_activity_sc_focus(chat_id, act_id, focus)
            await query.edit_message_text(f"✅ S&C dikonfirmasi: {txt}.")
        elif data.startswith("quick_rest_"):
            reason = data.replace("quick_rest_", "", 1)
            self.db.log_activity(
                {
                    "user_id": chat_id,
                    "activity_date": date.today().isoformat(),
                    "activity_type": "rest",
                    "session_label": "Rest / Recovery",
                    "notes": reason,
                }
            )
            await query.edit_message_text(f"✅ Hari istirahat dicatat ({reason}).")

    # --- /plan Interactive Hub ---
    async def plan_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        text, kb = self._build_plan_overview(update.effective_chat.id)
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)
        return ConversationHandler.END

    async def plan_action_cb(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id

        if query.data == "plan_import_byop":
            await query.message.reply_text(
                "Silakan **paste teks** atau **kirim file `.md`** rencana latihan baru Anda:",
                parse_mode="Markdown",
                reply_markup=_cancel_markup(),
            )
            return PLAN_BYOP_INPUT

        if query.data == "plan_edit_race_date":
            goals = self.db.get_race_goals(chat_id)
            if not goals:
                await query.message.reply_text("Belum ada Target Race. Jalankan /start dulu.")
                return ConversationHandler.END
            buttons = [
                [
                    InlineKeyboardButton(
                        f"{g['race_name']} ({g['race_date']})",
                        callback_data=f"edit_race_{g['priority']}",
                    )
                ]
                for g in goals
            ]
            buttons.append([InlineKeyboardButton("❌ Batal", callback_data="wizard_cancel")])
            await query.message.reply_text(
                "Pilih Race yang ingin diubah tanggalnya:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )
            return PLAN_RACE_SELECT

        if query.data == "plan_regen_auto":
            goals = self.db.get_race_goals(chat_id)
            r1 = next((g for g in goals if g["priority"] == "primary"), None)
            r2 = next((g for g in goals if g["priority"] == "secondary"), None)
            if not r1:
                await query.message.reply_text("Target Race 1 belum diatur.")
                return ConversationHandler.END
            blocks = generate_auto_blocks(
                r1["race_name"],
                float(r1["distance_km"]),
                r1["race_date"],
                r2["race_name"] if r2 else None,
                float(r2["distance_km"]) if r2 else None,
                r2["race_date"] if r2 else None,
            )
            self.db.upsert_user({"chat_id": chat_id, "plan_mode": "auto"})
            self.db.save_training_blocks(chat_id, blocks, is_locked=False)
            await query.message.reply_text(f"✅ {len(blocks)} blok Auto-Plan berhasil dihitung ulang!")
            return ConversationHandler.END

        return ConversationHandler.END

    async def plan_byop_receive(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        raw_text = ""
        if update.message.document:
            file = await update.message.document.get_file()
            raw_bytes = await file.download_as_bytearray()
            raw_text = raw_bytes.decode("utf-8", errors="ignore")
        elif update.message.text:
            raw_text = update.message.text
        if not raw_text.strip():
            await update.message.reply_text("Teks kosong. Kirim ulang teks atau file `.md`.")
            return PLAN_BYOP_INPUT

        await update.message.reply_text("⏳ Membaca struktur Training Block baru Anda...")
        try:
            blocks = self.coach.parse_byop_plan(raw_text)
            if not blocks:
                await update.message.reply_text("Plan tidak terbaca. Pastikan teks berisi daftar sesi latihan.")
                return PLAN_BYOP_INPUT
            context.user_data["parsed_blocks"] = blocks
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✅ Konfirmasi & Kunci Plan", callback_data="plan_byop_lock")],
                    [InlineKeyboardButton("❌ Batal", callback_data="wizard_cancel")],
                ]
            )
            await update.message.reply_text(
                "<b>Preview Training Block Terdeteksi:</b>\n\n" + _format_sessions_preview(blocks),
                parse_mode="HTML",
                reply_markup=kb,
            )
            return PLAN_BYOP_CONFIRM
        except Exception as exc:
            logger.exception("Error parsing BYOP plan: %s", exc)
            await update.message.reply_text(f"❌ Gagal memproses plan: {exc}")
            return PLAN_BYOP_INPUT

    async def plan_byop_confirm(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id
        blocks = context.user_data.get("parsed_blocks") or []
        self.db.upsert_user({"chat_id": chat_id, "plan_mode": "byop"})
        self.db.save_training_blocks(chat_id, blocks, is_locked=True)
        context.user_data.clear()
        await query.edit_message_text("✅ Plan BYOP diperbarui dan dikunci!")
        return ConversationHandler.END

    async def plan_race_select(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        priority = query.data.replace("edit_race_", "")
        context.user_data["edit_race_priority"] = priority
        await query.edit_message_text(
            f"Masukkan tanggal baru untuk Race **{priority}** (`YYYY-MM-DD` atau estimasi `YYYY-MM`):",
            parse_mode="Markdown",
            reply_markup=_cancel_markup(),
        )
        return PLAN_RACE_DATE_INPUT

    async def plan_race_date_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        chat_id = update.effective_chat.id
        priority = context.user_data.get("edit_race_priority", "primary")
        try:
            race_iso, is_est = parse_flexible_race_date(update.message.text)
        except ValueError:
            await update.message.reply_text(
                "Format harus `YYYY-MM-DD` atau `YYYY-MM`.",
                parse_mode="Markdown",
                reply_markup=_cancel_markup(),
            )
            return PLAN_RACE_DATE_INPUT

        self.db.update_race_goal_date(chat_id, priority, race_iso, is_est)
        user = self.db.get_user(chat_id) or {}
        extra_msg = ""
        if user.get("plan_mode") == "auto":
            goals = self.db.get_race_goals(chat_id)
            r1 = next((g for g in goals if g["priority"] == "primary"), None)
            r2 = next((g for g in goals if g["priority"] == "secondary"), None)
            if r1:
                blocks = generate_auto_blocks(
                    r1["race_name"],
                    float(r1["distance_km"]),
                    r1["race_date"],
                    r2["race_name"] if r2 else None,
                    float(r2["distance_km"]) if r2 else None,
                    r2["race_date"] if r2 else None,
                )
                self.db.save_training_blocks(chat_id, blocks, is_locked=False)
                extra_msg = "\nBlok Auto-Plan otomatis dihitung ulang mengikuti tanggal baru."

        context.user_data.clear()
        est_txt = " (~Estimasi)" if is_est else ""
        await update.message.reply_text(f"✅ Tanggal race diperbarui menjadi `{race_iso}`{est_txt}.{extra_msg}", parse_mode="Markdown")
        return ConversationHandler.END

    # --- /help & Dashboard Callbacks ---
    async def help_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(HELP_GUIDE_TEXT, parse_mode="HTML", reply_markup=_main_menu_markup())

    async def unknown_text_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(
            "Silakan pilih menu di bawah atau ketik /help untuk melihat daftar perintah paceLab:",
            reply_markup=_main_menu_markup(),
        )

    async def dashboard_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id
        action = query.data

        if action == "dash_help":
            await query.message.reply_text(HELP_GUIDE_TEXT, parse_mode="HTML", reply_markup=_main_menu_markup())
        elif action == "dash_sync":
            user = self.db.get_user(chat_id)
            if not user or not user.get("garmin_token_encrypted"):
                await query.message.reply_text("Akun Garmin belum terhubung. Jalankan /connect_garmin terlebih dahulu.")
                return
            loading_msg = await query.message.reply_text("⏳ Menarik data Garmin & menganalisis sesi terbaru...")
            try:
                garmin = self._get_garmin_for_user(user)
                await self.sync_and_evaluate_user(user, garmin, context, force_latest=True, loading_msg=loading_msg)
            except GarminAuthError:
                try:
                    await loading_msg.delete()
                except Exception:
                    pass
                await self._send_reconnect_prompt(chat_id, context)
        elif action == "dash_meso":
            if not self.db.get_user(chat_id):
                await query.message.reply_text("Jalankan /start terlebih dahulu.")
                return
            loading = await query.message.reply_text("⏳ Menyusun ringkasan Meso pekan ini...")
            summary = self.db.get_weekly_summary(chat_id)
            text = await asyncio.to_thread(self.coach.evaluate_meso, summary)
            await self._send_formatted(chat_id, text, context, edit_message=loading)
        elif action == "dash_makro":
            if not self.db.get_user(chat_id):
                await query.message.reply_text("Jalankan /start terlebih dahulu.")
                return
            loading = await query.message.reply_text("⏳ Menghitung lintasan Makro & tren 90 hari...")
            summary = self.db.get_makro_summary(chat_id)
            text = await asyncio.to_thread(self.coach.evaluate_makro, summary)
            await self._send_formatted(chat_id, text, context, edit_message=loading)
            if summary.get("total_runs_90d", 0) < 3:
                kb = InlineKeyboardMarkup(
                    [[InlineKeyboardButton("📥 Tarik Riwayat 90 Hari dari Garmin", callback_data="settings_backfill")]]
                )
                await query.message.reply_text(
                    "Data 90 hari di database masih minim. Klik tombol di bawah untuk mengimpor riwayat Garmin Anda:",
                    reply_markup=kb,
                )
        elif action == "dash_plan":
            text, kb = self._build_plan_overview(chat_id)
            await query.message.reply_text(text, parse_mode="HTML", reply_markup=kb)
        elif action == "dash_all_phases":
            blocks = self.db.get_all_blocks(chat_id)
            if not blocks:
                await query.message.reply_text("Belum ada training plan tersimpan.")
                return
            formatted_blocks = []
            for b in blocks:
                formatted_blocks.append(
                    {
                        "block_name": b["block_name"],
                        "start_date": b["start_date"],
                        "end_date": b["end_date"],
                        "weekly_volume_target": b.get("weekly_volume_target"),
                        "sessions": b.get("sessions_json") or [],
                    }
                )
            await query.message.reply_text(
                "📅 <b>SELURUH FASE TRAINING PLAN</b>\n\n" + _format_sessions_preview(formatted_blocks),
                parse_mode="HTML",
            )
        elif action == "dash_log_sc":
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("🏋️ Lower Body Berat", callback_data="quick_sc_Lower Body Berat")],
                    [InlineKeyboardButton("💪 Upper / Core", callback_data="quick_sc_Upper / Core")],
                    [InlineKeyboardButton("🔥 Full Body S&C", callback_data="quick_sc_Full Body S&C")],
                ]
            )
            await query.message.reply_text("Pilih jenis latihan S&C hari ini:", reply_markup=kb)
        elif action == "dash_rest":
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("😴 Rest Terencana", callback_data="quick_rest_Rest Terencana")],
                    [InlineKeyboardButton("🦵 Pemulihan Otot / Sendi", callback_data="quick_rest_Pemulihan Otot/Sendi")],
                    [InlineKeyboardButton("🤒 Sakit / Kurang Tidur", callback_data="quick_rest_Sakit / Kurang Tidur")],
                ]
            )
            await query.message.reply_text("Pilih alasan istirahat hari ini:", reply_markup=kb)
        elif action == "dash_settings":
            user = self.db.get_user(chat_id)
            if not user:
                await query.message.reply_text("Jalankan /start terlebih dahulu.")
                return
            text, kb = self._build_settings_markup(user)
            await query.message.reply_text(text, reply_markup=kb)
        elif action == "dash_readiness":
            await self._trigger_manual_readiness(chat_id, query.message, context)

    async def build_and_send_morning_readiness(
        self,
        user: dict[str, Any],
        target_date: date,
        context: ContextTypes.DEFAULT_TYPE,
        loading_msg: Any = None,
        require_sleep: bool = False,
    ) -> bool:
        """Compute multi-factor Morning Readiness and send 3-bullet actionable verdict."""
        chat_id = user["chat_id"]
        garmin = self._get_garmin_for_user(user)
        wellness = await asyncio.to_thread(garmin.get_daily_wellness, target_date)
        if require_sleep and not wellness.get("sleep_minutes"):
            return False

        self.db.upsert_wellness(chat_id, wellness)
        history_14d = self.db.get_recent_wellness_logs(chat_id, days=14, reference_date=target_date)
        baseline = self.db.get_baseline_metrics(chat_id, days=28, reference_date=target_date)
        active_block = self.db.get_active_block(chat_id)
        weekly_summary = self.db.get_weekly_summary(chat_id)

        result = evaluate_morning_readiness(
            wellness_today=wellness,
            wellness_history_14d=history_14d,
            baseline=baseline,
            active_block=active_block,
            weekly_summary=weekly_summary,
            today=target_date,
        )
        await self._send_formatted(chat_id, result["text"], context, edit_message=loading_msg)
        return True

    async def _trigger_manual_readiness(
        self, chat_id: int, reply_target: Any, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        user = self.db.get_user(chat_id)
        if not user or not user.get("garmin_token_encrypted"):
            await reply_target.reply_text("Akun Garmin belum terhubung. Jalankan /connect_garmin terlebih dahulu.")
            return
        loading = await reply_target.reply_text("⏳ Menganalisis kesiapan pagi (tidur, RHR, HRV & jeda beban)...")
        today_wib = datetime.now(timezone(timedelta(hours=7))).date()
        try:
            await self.build_and_send_morning_readiness(user, today_wib, context, loading_msg=loading, require_sleep=False)
        except GarminAuthError:
            try:
                await loading.delete()
            except Exception:
                pass
            await self._send_reconnect_prompt(chat_id, context)

    # --- /settings ---
    def _build_settings_markup(self, user: dict[str, Any]) -> tuple[str, InlineKeyboardMarkup]:
        mc_status = "ON" if user.get("morning_check_enabled") else "OFF"
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("🎯 Profil VDOT & Pace", callback_data="settings_vdot_profile")],
                [InlineKeyboardButton("🌅 Cek Readiness Sekarang", callback_data="settings_readiness")],
                [InlineKeyboardButton(f"🌅 Morning Check: {mc_status}", callback_data="toggle_morning")],
                [InlineKeyboardButton("✏️ Update VDOT", callback_data="settings_vdot")],
                [InlineKeyboardButton("📥 Tarik Riwayat 90 Hari", callback_data="settings_backfill")],
                [InlineKeyboardButton("🔄 Re-connect Garmin", callback_data="reconnect_garmin")],
            ]
        )
        text = (
            f"⚙️ Pengaturan paceLab ({user.get('name')})\n"
            f"VDOT: {user.get('vdot') or '-'} | Mode: {user.get('plan_mode')}"
        )
        return text, kb

    async def settings_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        user = self.db.get_user(chat_id)
        if not user:
            await update.message.reply_text("Jalankan /start terlebih dahulu.")
            return
        text, kb = self._build_settings_markup(user)
        await update.message.reply_text(text, reply_markup=kb)

    async def settings_vdot_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        await query.message.reply_text(
            "Masukkan nilai VDOT baru Anda (contoh: <code>38</code>):",
            parse_mode="HTML",
            reply_markup=_cancel_markup(),
        )
        return SETTINGS_VDOT_INPUT

    async def settings_vdot_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        chat_id = update.effective_chat.id
        try:
            vdot_val = float(update.message.text.strip())
            if not (20 <= vdot_val <= 85):
                raise ValueError
        except ValueError:
            await update.message.reply_text("Masukkan angka VDOT valid antara 20 sampai 85.", reply_markup=_cancel_markup())
            return SETTINGS_VDOT_INPUT

        self.db.upsert_user({"chat_id": chat_id, "vdot": vdot_val})
        await update.message.reply_text(f"✅ VDOT diperbarui menjadi {vdot_val}.")
        return ConversationHandler.END

    async def settings_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id
        user = self.db.get_user(chat_id)
        if not user:
            return
        if query.data == "settings_vdot_profile":
            if not user.get("hr_zones") and user.get("garmin_token_encrypted"):
                try:
                    garmin = self._get_garmin_for_user(user)
                    hr_zones = await asyncio.to_thread(garmin.get_user_hr_zones, user.get("hr_max"))
                    if hr_zones:
                        self.db.upsert_user({"chat_id": chat_id, "hr_zones": hr_zones})
                        user = {**user, "hr_zones": hr_zones}
                except Exception:
                    pass
            profile_txt = format_vdot_profile_text(user)
            await self._send_formatted(chat_id, profile_txt, context)
        elif query.data == "settings_readiness":
            await self._trigger_manual_readiness(chat_id, query.message, context)
        elif query.data == "toggle_morning":
            new_val = not bool(user.get("morning_check_enabled"))
            self.db.upsert_user({"chat_id": chat_id, "morning_check_enabled": new_val})
            await query.edit_message_text(f"✅ Morning Check diubah menjadi: {'ON' if new_val else 'OFF'}")
        elif query.data == "settings_backfill":
            if not user.get("garmin_token_encrypted"):
                await query.message.reply_text("Akun Garmin belum terhubung.")
                return
            msg = await query.message.reply_text("⏳ Mengimpor riwayat lari 90 hari terakhir dari Garmin...")
            try:
                garmin = self._get_garmin_for_user(user)
                imported, est_vdot = await self.backfill_user_history(chat_id, garmin, days=90)
                vdot_note = f"\n🔍 Estimasi VDOT dari riwayat Anda: {est_vdot}" if est_vdot else ""
                await msg.edit_text(
                    f"✅ Selesai! {imported} riwayat lari baru berhasil diimpor untuk analisis Makro & baseline.{vdot_note}"
                )
            except GarminAuthError:
                await msg.delete()
                await self._send_reconnect_prompt(chat_id, context)
