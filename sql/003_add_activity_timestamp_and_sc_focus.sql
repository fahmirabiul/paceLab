-- Migrasi 003: Waktu aktual aktivitas Garmin & klasifikasi S&C (upper vs lower_full)
ALTER TABLE activity_logs
ADD COLUMN IF NOT EXISTS activity_started_at TIMESTAMPTZ,
ADD COLUMN IF NOT EXISTS sc_focus TEXT CHECK (sc_focus IN ('upper', 'lower_full', 'unknown')) DEFAULT 'unknown';
