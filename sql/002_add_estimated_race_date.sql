-- Migrasi 002: Dukungan tanggal race estimasi (YYYY-MM) pada tabel race_goals
ALTER TABLE race_goals
ADD COLUMN IF NOT EXISTS is_estimated_date BOOLEAN DEFAULT FALSE;
