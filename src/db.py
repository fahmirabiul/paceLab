from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from supabase import Client, create_client
from src.formatting import format_minutes_hm


class Database:
    """Supabase wrapper for multi-user paceLab persistence."""

    def __init__(self, url: str, key: str) -> None:
        self.client: Client = create_client(url, key)

    def health_check(self) -> bool:
        res = self.client.table("users").select("chat_id", count="exact").limit(1).execute()
        return res is not None

    # --- Users ---
    def get_user(self, chat_id: int) -> Optional[dict[str, Any]]:
        res = self.client.table("users").select("*").eq("chat_id", chat_id).limit(1).execute()
        return res.data[0] if res.data else None

    def get_active_garmin_users(self) -> list[dict[str, Any]]:
        res = (
            self.client.table("users")
            .select("*")
            .eq("is_active", True)
            .neq("garmin_token_encrypted", "")
            .execute()
        )
        return [u for u in (res.data or []) if u.get("garmin_token_encrypted")]

    def upsert_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        payload["updated_at"] = datetime.now(timezone.utc).isoformat()
        try:
            res = self.client.table("users").upsert(payload, on_conflict="chat_id").execute()
            return res.data[0]
        except Exception as exc:
            if "hr_zones" in payload and "hr_zones" in str(exc):
                fallback_payload = {k: v for k, v in payload.items() if k != "hr_zones"}
                res = self.client.table("users").upsert(fallback_payload, on_conflict="chat_id").execute()
                return res.data[0]
            raise

    # --- Race Goals ---
    def get_race_goals(self, user_id: int) -> list[dict[str, Any]]:
        res = (
            self.client.table("race_goals")
            .select("*")
            .eq("user_id", user_id)
            .order("race_date")
            .execute()
        )
        return res.data or []

    def replace_race_goal(
        self,
        user_id: int,
        priority: str,
        race_name: str,
        distance_km: float,
        race_date: str,
        is_estimated_date: bool = False,
        target_pace: Optional[str] = None,
    ) -> dict[str, Any]:
        self.client.table("race_goals").delete().eq("user_id", user_id).eq(
            "priority", priority
        ).execute()
        res = (
            self.client.table("race_goals")
            .insert(
                {
                    "user_id": user_id,
                    "priority": priority,
                    "race_name": race_name,
                    "distance_km": distance_km,
                    "race_date": race_date,
                    "is_estimated_date": is_estimated_date,
                    "target_pace": target_pace,
                }
            )
            .execute()
        )
        return res.data[0]

    def update_race_goal_date(
        self, user_id: int, priority: str, race_date: str, is_estimated_date: bool
    ) -> Optional[dict[str, Any]]:
        res = (
            self.client.table("race_goals")
            .update({"race_date": race_date, "is_estimated_date": is_estimated_date})
            .eq("user_id", user_id)
            .eq("priority", priority)
            .execute()
        )
        return res.data[0] if res.data else None

    # --- Training Blocks ---
    def get_active_block(self, user_id: int) -> Optional[dict[str, Any]]:
        res = (
            self.client.table("training_blocks")
            .select("*")
            .eq("user_id", user_id)
            .eq("is_active", True)
            .order("start_date", desc=True)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def get_all_blocks(self, user_id: int) -> list[dict[str, Any]]:
        res = (
            self.client.table("training_blocks")
            .select("*")
            .eq("user_id", user_id)
            .order("start_date")
            .execute()
        )
        return res.data or []

    def save_training_blocks(
        self, user_id: int, blocks: list[dict[str, Any]], is_locked: bool
    ) -> None:
        self.client.table("training_blocks").update({"is_active": False}).eq(
            "user_id", user_id
        ).execute()
        today = date.today()
        today_iso = today.isoformat()
        primary_race_date = None
        if len(blocks) == 1 and not blocks[0].get("end_date"):
            goals = self.get_race_goals(user_id)
            r1 = next((g for g in goals if g.get("priority") == "primary"), None)
            if r1 and r1.get("race_date"):
                primary_race_date = r1["race_date"]

        rows = []
        active_idx = None
        for idx, b in enumerate(blocks):
            start = b.get("start_date") or (today + timedelta(weeks=idx * 6)).isoformat()
            fallback_end = (
                primary_race_date
                if (primary_race_date and primary_race_date >= start)
                else (date.fromisoformat(start) + timedelta(weeks=6, days=-1)).isoformat()
            )
            end = b.get("end_date") or fallback_end
            if active_idx is None and start <= today_iso <= end:
                active_idx = idx
            rows.append(
                {
                    "user_id": user_id,
                    "block_name": b.get("block_name") or f"Blok {idx + 1}",
                    "phase": b.get("phase") or "",
                    "start_date": start,
                    "end_date": end,
                    "weekly_volume_target": b.get("weekly_volume_target") or "",
                    "sessions_json": b.get("sessions") or [],
                    "is_locked": is_locked,
                    "is_active": False,
                }
            )
        if rows:
            if active_idx is None:
                active_idx = next((i for i, r in enumerate(rows) if r["end_date"] >= today_iso), 0)
            rows[active_idx]["is_active"] = True
            self.client.table("training_blocks").insert(rows).execute()

    # --- Activity & Wellness Logs ---
    def activity_exists(self, garmin_activity_id: str) -> bool:
        res = (
            self.client.table("activity_logs")
            .select("id")
            .eq("garmin_activity_id", str(garmin_activity_id))
            .limit(1)
            .execute()
        )
        return bool(res.data)

    def get_activity_by_garmin_id(
        self, user_id: int, garmin_activity_id: str
    ) -> Optional[dict[str, Any]]:
        res = (
            self.client.table("activity_logs")
            .select("*")
            .eq("user_id", user_id)
            .eq("garmin_activity_id", str(garmin_activity_id))
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def upsert_activity_log(self, payload: dict[str, Any]) -> dict[str, Any]:
        res = (
            self.client.table("activity_logs")
            .upsert(payload, on_conflict="garmin_activity_id")
            .execute()
        )
        return res.data[0]

    def log_activity(self, payload: dict[str, Any]) -> dict[str, Any]:
        res = self.client.table("activity_logs").insert(payload).execute()
        return res.data[0]

    def update_activity_sc_focus(
        self, user_id: int, garmin_activity_id: str, sc_focus: str
    ) -> Optional[dict[str, Any]]:
        label = "S&C Upper / Core" if sc_focus == "upper" else "S&C Lower / Full Body"
        res = (
            self.client.table("activity_logs")
            .update({"sc_focus": sc_focus, "session_label": label})
            .eq("user_id", user_id)
            .eq("garmin_activity_id", str(garmin_activity_id))
            .execute()
        )
        return res.data[0] if res.data else None

    def upsert_wellness(self, user_id: int, wellness: dict[str, Any]) -> None:
        if not wellness.get("log_date"):
            return
        allowed_cols = ("log_date", "sleep_minutes", "sleep_score", "rhr", "hrv_status")
        row = {
            "user_id": user_id,
            **{k: wellness.get(k) for k in allowed_cols if k in wellness},
        }
        self.client.table("wellness_logs").upsert(
            row, on_conflict="user_id,log_date"
        ).execute()

    def get_wellness_for_date(self, user_id: int, log_date: str) -> Optional[dict[str, Any]]:
        res = (
            self.client.table("wellness_logs")
            .select("*")
            .eq("user_id", user_id)
            .eq("log_date", log_date)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def get_recent_wellness_logs(
        self, user_id: int, days: int = 14, reference_date: Optional[date] = None
    ) -> list[dict[str, Any]]:
        ref = reference_date or date.today()
        cutoff = (ref - timedelta(days=days)).isoformat()
        res = (
            self.client.table("wellness_logs")
            .select("*")
            .eq("user_id", user_id)
            .gte("log_date", cutoff)
            .lte("log_date", ref.isoformat())
            .order("log_date", desc=False)
            .execute()
        )
        return res.data or []

    def get_baseline_metrics(
        self,
        user_id: int,
        days: int = 28,
        reference_date: Optional[date] = None,
        reference_dt: Optional[datetime] = None,
        exclude_garmin_id: Optional[str] = None,
    ) -> dict[str, Any]:
        ref_date = reference_date or date.today()
        ref_dt = reference_dt or datetime.now(timezone.utc)
        if ref_dt.tzinfo is None:
            ref_dt = ref_dt.replace(tzinfo=timezone(timedelta(hours=7)))
        ref_iso = ref_date.isoformat()
        cutoff = (ref_date - timedelta(days=days)).isoformat()

        acts = (
            self.client.table("activity_logs")
            .select("garmin_activity_id,activity_type,sc_focus,session_label,duration_seconds,efficiency_factor,activity_started_at,activity_date")
            .eq("user_id", user_id)
            .gte("activity_date", cutoff)
            .lte("activity_date", ref_iso)
            .execute()
        ).data or []
        well = (
            self.client.table("wellness_logs")
            .select("log_date,rhr,sleep_minutes")
            .eq("user_id", user_id)
            .gte("log_date", cutoff)
            .lte("log_date", ref_iso)
            .execute()
        ).data or []

        def _is_prior_activity(act: dict[str, Any]) -> bool:
            if exclude_garmin_id and str(act.get("garmin_activity_id") or "") == str(exclude_garmin_id):
                return False
            dt_str = act.get("activity_started_at")
            if dt_str:
                dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone(timedelta(hours=7)))
                return dt <= ref_dt
            return str(act.get("activity_date") or "") <= ref_iso

        prior_acts = [a for a in acts if _is_prior_activity(a)]
        efs = [
            float(a["efficiency_factor"])
            for a in prior_acts
            if a.get("efficiency_factor") and str(a.get("activity_date") or "") <= ref_iso
        ]
        prior_well = [w for w in well if str(w.get("log_date") or "") < ref_iso] or well
        rhrs = [int(w["rhr"]) for w in prior_well if w.get("rhr")]
        sleeps = [int(w["sleep_minutes"]) for w in prior_well if w.get("sleep_minutes")]

        def _hours_since(act: dict[str, Any]) -> Optional[float]:
            dt_str = act.get("activity_started_at")
            if dt_str:
                dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone(timedelta(hours=7)))
                diff = (ref_dt - dt).total_seconds() / 3600.0
                return round(diff, 1) if diff >= 0 else None
            date_str = act.get("activity_date")
            if date_str:
                dt = datetime.fromisoformat(f"{date_str}T12:00:00+07:00")
                diff = (ref_dt - dt).total_seconds() / 3600.0
                return round(diff, 1) if diff >= 0 else None
            return None

        # Only lower/full-body S&C triggers the 48h running spacing check
        lower_sc_acts = [
            a
            for a in prior_acts
            if a.get("activity_type") == "strength"
            and a.get("sc_focus") == "lower_full"
            and _hours_since(a) is not None
        ]
        last_lower_sc_hours = None
        if lower_sc_acts:
            latest_sc = max(
                lower_sc_acts,
                key=lambda x: x.get("activity_started_at") or x.get("activity_date") or "",
            )
            last_lower_sc_hours = _hours_since(latest_sc)

        long_runs = [
            a
            for a in prior_acts
            if a.get("activity_type") == "run"
            and ("long" in (a.get("session_label") or "").lower() or (a.get("duration_seconds") or 0) >= 4500)
            and _hours_since(a) is not None
        ]
        last_lr_hours = None
        last_lr_dur_min = None
        if long_runs:
            latest_lr = max(
                long_runs,
                key=lambda x: x.get("activity_started_at") or x.get("activity_date") or "",
            )
            last_lr_hours = _hours_since(latest_lr)
            if latest_lr.get("duration_seconds"):
                last_lr_dur_min = round(latest_lr["duration_seconds"] / 60.0)

        return {
            "avg_ef": round(sum(efs) / len(efs), 3) if efs else None,
            "avg_rhr": round(sum(rhrs) / len(rhrs), 1) if rhrs else None,
            "avg_sleep_minutes": round(sum(sleeps) / len(sleeps)) if sleeps else None,
            "last_lower_sc_hours_ago": last_lower_sc_hours,
            "last_long_run_hours_ago": last_lr_hours,
            "last_long_run_duration_min": last_lr_dur_min,
        }

    def get_weekly_summary(self, user_id: int) -> dict[str, Any]:
        today = date.today()
        monday = (today - timedelta(days=today.weekday())).isoformat()
        acts = (
            self.client.table("activity_logs")
            .select("*")
            .eq("user_id", user_id)
            .gte("activity_date", monday)
            .order("activity_date")
            .execute()
        ).data or []
        well = (
            self.client.table("wellness_logs")
            .select("*")
            .eq("user_id", user_id)
            .gte("log_date", monday)
            .order("log_date")
            .execute()
        ).data or []

        runs = [a for a in acts if a.get("activity_type") == "run"]
        strengths = [a for a in acts if a.get("activity_type") == "strength"]
        rests = [a for a in acts if a.get("activity_type") == "rest"]
        total_km = round(sum(float(r.get("distance_km") or 0) for r in runs), 2)

        realized_counts = {
            "easy": 0,
            "quality": 0,
            "long_run": 0,
            "strength_performance_lower": len([s for s in strengths if s.get("sc_focus") == "lower_full"]),
            "strength_upper": len([s for s in strengths if s.get("sc_focus") == "upper"]),
        }
        for r in runs:
            lbl = (r.get("session_label") or "").lower()
            if "long" in lbl:
                realized_counts["long_run"] += 1
            elif any(k in lbl for k in ("quality", "tempo", "threshold", "interval", "rep", "r-pace", "speed")):
                realized_counts["quality"] += 1
            else:
                realized_counts["easy"] += 1

        formatted_wellness = [
            {
                "date": w.get("log_date"),
                "sleep": format_minutes_hm(w.get("sleep_minutes")),
                "sleep_score": w.get("sleep_score"),
                "rhr": w.get("rhr"),
                "hrv_status": w.get("hrv_status"),
            }
            for w in well
        ]

        return {
            "week_start": monday,
            "today": today.isoformat(),
            "total_km": total_km,
            "run_count": len(runs),
            "realized_counts": realized_counts,
            "runs": [
                {
                    "date": r.get("activity_date"),
                    "label": r.get("session_label"),
                    "km": r.get("distance_km"),
                    "signal": r.get("signal_status"),
                }
                for r in runs
            ],
            "strength_sessions": [
                {
                    "date": s.get("activity_date"),
                    "sc_focus": s.get("sc_focus") or "unknown",
                    "label": s.get("session_label"),
                }
                for s in strengths
            ],
            "rest_notes": [r.get("notes") for r in rests if r.get("notes")],
            "wellness_week": formatted_wellness,
            "active_block": self.get_active_block(user_id),
        }

    def get_makro_summary(self, user_id: int) -> dict[str, Any]:
        today = date.today()
        user = self.get_user(user_id) or {}
        goals = self.get_race_goals(user_id)
        enriched_goals = []
        for g in goals:
            r_date = date.fromisoformat(g["race_date"])
            days_left = (r_date - today).days
            enriched_goals.append(
                {
                    **g,
                    "days_remaining": days_left,
                    "weeks_remaining": max(0, round(days_left / 7)),
                }
            )

        cutoff_90 = (today - timedelta(days=90)).isoformat()
        runs = (
            self.client.table("activity_logs")
            .select("activity_date,session_label,distance_km,gap_pace_sec_per_km,avg_hr,efficiency_factor,signal_status")
            .eq("user_id", user_id)
            .eq("activity_type", "run")
            .gte("activity_date", cutoff_90)
            .order("activity_date")
            .execute()
        ).data or []

        def _is_steady_aerobic(r: dict[str, Any]) -> bool:
            lbl = (r.get("session_label") or "").lower()
            return not any(
                k in lbl for k in ("rep", "interval", "quality", "tempo", "threshold", "speed", "track")
            )

        steady_runs = [r for r in runs if _is_steady_aerobic(r) and r.get("efficiency_factor")]
        pace_hr_comparison = None
        if len(steady_runs) >= 4:
            early = steady_runs[: len(steady_runs) // 2]
            recent = steady_runs[len(steady_runs) // 2 :]
            def _fmt_avg(group: list[dict[str, Any]]) -> dict[str, Any]:
                paces = [int(g["gap_pace_sec_per_km"]) for g in group if g.get("gap_pace_sec_per_km")]
                hrs = [int(g["avg_hr"]) for g in group if g.get("avg_hr")]
                efs = [float(g["efficiency_factor"]) for g in group if g.get("efficiency_factor")]
                avg_p = round(sum(paces) / len(paces)) if paces else 0
                m, s = divmod(avg_p, 60)
                return {
                    "avg_gap_pace": f"{m}:{s:02d}/km" if avg_p else "-",
                    "avg_hr": round(sum(hrs) / len(hrs)) if hrs else None,
                    "avg_ef": round(sum(efs) / len(efs), 3) if efs else None,
                    "sample_runs": len(group),
                }
            pace_hr_comparison = {"early_period": _fmt_avg(early), "recent_period": _fmt_avg(recent)}

        return {
            "today": today.isoformat(),
            "vdot": user.get("vdot"),
            "plan_mode": user.get("plan_mode"),
            "race_goals": enriched_goals,
            "active_block": self.get_active_block(user_id),
            "total_runs_90d": len(runs),
            "total_km_90d": round(sum(float(r.get("distance_km") or 0) for r in runs), 1),
            "ef_trend_90d": [
                {"date": r["activity_date"], "ef": r["efficiency_factor"]}
                for r in steady_runs
            ][-15:],
            "easy_pace_hr_comparison": pace_hr_comparison,
        }
