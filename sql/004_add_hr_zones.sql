-- Migrasi 004: Simpan konfigurasi zona HR (Z1-Z5) hasil tarik profil Garmin atau kalkulasi HR Max.
ALTER TABLE users
ADD COLUMN IF NOT EXISTS hr_zones JSONB DEFAULT '{}'::jsonb;
