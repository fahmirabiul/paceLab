-- Skema Database Awal paceLab (Supabase / PostgreSQL)
-- Jalankan seluruh skrip ini di menu SQL Editor pada dashboard Supabase Anda.

-- 1. Tabel Users (Multi-User, terisolasi per telegram chat_id)
CREATE TABLE IF NOT EXISTS users (
    chat_id BIGINT PRIMARY KEY,
    name TEXT,
    age INTEGER,
    hr_max INTEGER,
    hr_zone2_min INTEGER,
    hr_zone2_max INTEGER,
    vdot NUMERIC(4,1),
    plan_mode TEXT CHECK (plan_mode IN ('byop', 'auto')) DEFAULT 'auto',
    morning_check_enabled BOOLEAN DEFAULT FALSE,
    garmin_email TEXT,
    garmin_password_encrypted TEXT,
    garmin_token_encrypted TEXT,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Tabel Race Goals (Target Race 1 & 2 yang saling terhubung)
CREATE TABLE IF NOT EXISTS race_goals (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(chat_id) ON DELETE CASCADE,
    priority TEXT CHECK (priority IN ('primary', 'secondary')) NOT NULL,
    race_name TEXT NOT NULL,
    distance_km NUMERIC(6,2) NOT NULL,
    race_date DATE NOT NULL,
    is_estimated_date BOOLEAN DEFAULT FALSE,
    target_pace TEXT,
    is_completed BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Tabel Training Blocks (Jadwal blok aktif: BYOP terkunci atau Auto)
CREATE TABLE IF NOT EXISTS training_blocks (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(chat_id) ON DELETE CASCADE,
    block_name TEXT NOT NULL,
    phase TEXT,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    weekly_volume_target TEXT,
    sessions_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_locked BOOLEAN DEFAULT FALSE,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Tabel Activity Logs (Riwayat Lari & S&C + Hasil Pre-Computation)
CREATE TABLE IF NOT EXISTS activity_logs (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(chat_id) ON DELETE CASCADE,
    garmin_activity_id TEXT UNIQUE,
    activity_date DATE NOT NULL,
    activity_started_at TIMESTAMPTZ,
    activity_type TEXT CHECK (activity_type IN ('run', 'strength', 'rest')) NOT NULL,
    sc_focus TEXT CHECK (sc_focus IN ('upper', 'lower_full', 'unknown')) DEFAULT 'unknown',
    session_label TEXT,
    distance_km NUMERIC(6,2),
    duration_seconds INTEGER,
    raw_pace_sec_per_km INTEGER,
    gap_pace_sec_per_km INTEGER,
    avg_hr INTEGER,
    max_hr INTEGER,
    efficiency_factor NUMERIC(5,3),
    cardiac_drift_pct NUMERIC(5,2),
    gct_balance_left_pct NUMERIC(4,1),
    avg_cadence INTEGER,
    signal_status TEXT CHECK (signal_status IN ('green', 'yellow', 'red')),
    ai_evaluation TEXT,
    notes TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 5. Tabel Wellness Logs (Data Tidur & RHR Harian untuk Tren Recovery)
CREATE TABLE IF NOT EXISTS wellness_logs (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(chat_id) ON DELETE CASCADE,
    log_date DATE NOT NULL,
    sleep_minutes INTEGER,
    sleep_score INTEGER,
    rhr INTEGER,
    hrv_status TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (user_id, log_date)
);

-- 6. Tabel Knowledge Cache (Cache aturan kasus baru dari buku sumber)
CREATE TABLE IF NOT EXISTS knowledge_cache (
    id BIGSERIAL PRIMARY KEY,
    topic_tag TEXT UNIQUE NOT NULL,
    rule_summary TEXT NOT NULL,
    source_book TEXT,
    usage_count INTEGER DEFAULT 1,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
