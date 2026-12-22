from datetime import date, time, timedelta, timezone
import logging
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    filters,
)
from src.bot import (
    GARMIN_EMAIL,
    GARMIN_MFA,
    GARMIN_PASSWORD,
    ONB_BYOP_CONFIRM,
    ONB_BYOP_TEXT,
    ONB_NAME_AGE,
    ONB_PLAN_MODE,
    ONB_RACE1,
    ONB_RACE2,
    ONB_VDOT,
    PLAN_BYOP_CONFIRM,
    PLAN_BYOP_INPUT,
    PLAN_RACE_DATE_INPUT,
    PLAN_RACE_SELECT,
    SETTINGS_VDOT_INPUT,
    PaceLabBot,
)
from src.coach_ai import CoachAI
from src.config import load_settings
from src.crypto import SecretCipher
from src.db import Database
from src.formatting import to_telegram_html
from src.garmin_service import GarminAuthError

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("paceLab")

WIB = timezone(timedelta(hours=7))


async def job_auto_post_run(context) -> None:
    bot_ctrl: PaceLabBot = context.application.bot_data["ctrl"]
    for user in bot_ctrl.db.get_active_garmin_users():
        try:
            garmin = bot_ctrl._get_garmin_for_user(user)
            await bot_ctrl.sync_and_evaluate_user(user, garmin, context, force_latest=False)
        except GarminAuthError:
            logger.warning("Garmin token expired for chat_id=%s", user["chat_id"])
        except Exception as exc:
            logger.exception("Auto-sync error for chat_id=%s: %s", user["chat_id"], exc)


async def job_morning_check(context) -> None:
    bot_ctrl: PaceLabBot = context.application.bot_data["ctrl"]
    today_iso = date.today().isoformat()
    for user in bot_ctrl.db.get_active_garmin_users():
        if not user.get("morning_check_enabled"):
            continue
        chat_id = user["chat_id"]
        existing = bot_ctrl.db.get_wellness_for_date(chat_id, today_iso)
        if existing and existing.get("sleep_minutes"):
            continue
        try:
            garmin = bot_ctrl._get_garmin_for_user(user)
            wellness = garmin.get_daily_wellness(date.today())
            if wellness.get("sleep_minutes"):
                bot_ctrl.db.upsert_wellness(chat_id, wellness)
                mins = wellness["sleep_minutes"]
                flag = "🟢" if mins >= 420 else ("🟡" if mins >= 360 else "🔴")
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=(
                        f"{flag} Morning Readiness ({today_iso})\n"
                        f"• Tidur: {mins // 60}j {mins % 60}m (Score {wellness.get('sleep_score') or '-'})\n"
                        f"• RHR: {wellness.get('rhr') or '-'} bpm"
                    ),
                )
        except Exception as exc:
            logger.warning("Morning check error chat_id=%s: %s", chat_id, exc)


async def job_weekly_review(context) -> None:
    bot_ctrl: PaceLabBot = context.application.bot_data["ctrl"]
    for user in bot_ctrl.db.get_active_garmin_users():
        try:
            summary = bot_ctrl.db.get_weekly_summary(user["chat_id"])
            text = bot_ctrl.coach.evaluate_meso(summary)
            await context.bot.send_message(
                chat_id=user["chat_id"],
                text=to_telegram_html(f"📊 Weekly Wrap-Up\n\n{text}"),
                parse_mode="HTML",
            )
        except Exception as exc:
            logger.warning("Weekly review error chat_id=%s: %s", user["chat_id"], exc)


def main() -> None:
    settings = load_settings()
    db = Database(settings.supabase_url, settings.supabase_key)
    cipher = SecretCipher(settings.encryption_key)
    coach = CoachAI(api_key=settings.gemini_api_key, model=settings.gemini_model)
    ctrl = PaceLabBot(db=db, cipher=cipher, coach=coach)

    app = Application.builder().token(settings.telegram_bot_token).build()
    app.bot_data["ctrl"] = ctrl

    onboarding_conv = ConversationHandler(
        entry_points=[CommandHandler("start", ctrl.start_cmd)],
        states={
            ONB_NAME_AGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.onb_name_age)],
            ONB_RACE1: [MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.onb_race1)],
            ONB_RACE2: [
                CallbackQueryHandler(ctrl.onb_race2, pattern="^skip_race2$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.onb_race2),
            ],
            ONB_VDOT: [
                CallbackQueryHandler(ctrl.onb_vdot, pattern="^vdot_auto$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.onb_vdot),
            ],
            ONB_PLAN_MODE: [CallbackQueryHandler(ctrl.onb_plan_mode, pattern="^mode_(byop|auto)$")],
            ONB_BYOP_TEXT: [
                MessageHandler((filters.TEXT | filters.Document.ALL) & ~filters.COMMAND, ctrl.onb_byop_receive)
            ],
            ONB_BYOP_CONFIRM: [CallbackQueryHandler(ctrl.onb_byop_confirm, pattern="^byop_lock$")],
        },
        fallbacks=[
            CallbackQueryHandler(ctrl.wizard_cancel, pattern="^wizard_cancel$"),
            CommandHandler("cancel", ctrl.wizard_cancel),
        ],
    )

    garmin_conv = ConversationHandler(
        entry_points=[
            CommandHandler("connect_garmin", ctrl.connect_garmin_cmd),
            CallbackQueryHandler(ctrl.connect_garmin_cmd, pattern="^reconnect_garmin$"),
        ],
        states={
            GARMIN_EMAIL: [MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.garmin_email_step)],
            GARMIN_PASSWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.garmin_password_step)],
            GARMIN_MFA: [MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.garmin_mfa_step)],
        },
        fallbacks=[
            CallbackQueryHandler(ctrl.wizard_cancel, pattern="^wizard_cancel$"),
            CommandHandler("cancel", ctrl.wizard_cancel),
        ],
    )

    plan_conv = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(
                ctrl.plan_action_cb, pattern="^plan_(import_byop|edit_race_date|regen_auto)$"
            )
        ],
        states={
            PLAN_BYOP_INPUT: [
                MessageHandler((filters.TEXT | filters.Document.ALL) & ~filters.COMMAND, ctrl.plan_byop_receive)
            ],
            PLAN_BYOP_CONFIRM: [CallbackQueryHandler(ctrl.plan_byop_confirm, pattern="^plan_byop_lock$")],
            PLAN_RACE_SELECT: [CallbackQueryHandler(ctrl.plan_race_select, pattern="^edit_race_")],
            PLAN_RACE_DATE_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.plan_race_date_input)
            ],
        },
        fallbacks=[
            CallbackQueryHandler(ctrl.wizard_cancel, pattern="^wizard_cancel$"),
            CommandHandler("cancel", ctrl.wizard_cancel),
        ],
    )

    settings_vdot_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(ctrl.settings_vdot_start, pattern="^settings_vdot$")],
        states={
            SETTINGS_VDOT_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.settings_vdot_input)
            ],
        },
        fallbacks=[
            CallbackQueryHandler(ctrl.wizard_cancel, pattern="^wizard_cancel$"),
            CommandHandler("cancel", ctrl.wizard_cancel),
        ],
    )

    app.add_handler(onboarding_conv)
    app.add_handler(garmin_conv)
    app.add_handler(plan_conv)
    app.add_handler(settings_vdot_conv)
    app.add_handler(CommandHandler("sync", ctrl.sync_cmd))
    app.add_handler(CommandHandler("meso", ctrl.meso_cmd))
    app.add_handler(CommandHandler("makro", ctrl.makro_cmd))
    app.add_handler(CommandHandler("plan", ctrl.plan_cmd))
    app.add_handler(CommandHandler("log_sc", ctrl.log_sc_cmd))
    app.add_handler(CommandHandler("rest", ctrl.rest_cmd))
    app.add_handler(CommandHandler("settings", ctrl.settings_cmd))
    app.add_handler(CommandHandler("help", ctrl.help_cmd))
    app.add_handler(CallbackQueryHandler(ctrl.dashboard_callback, pattern="^dash_"))
    app.add_handler(CallbackQueryHandler(ctrl.quick_log_callback, pattern="^(quick_(sc|rest)_|sc_confirm_)"))
    app.add_handler(CallbackQueryHandler(ctrl.settings_callback, pattern="^(toggle_morning|settings_backfill|settings_vdot_profile)$"))
    app.add_handler(CallbackQueryHandler(ctrl.reeval_callback, pattern="^reeval_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, ctrl.unknown_text_handler))

    jq = app.job_queue
    jq.run_repeating(job_auto_post_run, interval=3600, first=60)
    for hour in range(5, 10):
        jq.run_daily(job_morning_check, time=time(hour=hour, minute=0, tzinfo=WIB))
    jq.run_daily(job_weekly_review, time=time(hour=20, minute=0, tzinfo=WIB), days=(6,))

    logger.info("paceLab bot started (always-on polling)...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
