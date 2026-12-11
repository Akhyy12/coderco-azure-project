-- Version 5: the app was simplified. Contacts, documents and settings were removed.
-- Migrations are never edited afterwards, so the removal is a new migration.

DROP TABLE IF EXISTS application_contacts;
DROP TABLE IF EXISTS contacts;
DROP TABLE IF EXISTS documents;
DROP TABLE IF EXISTS settings;

-- The reminder emails no longer exist
ALTER TABLE applications DROP COLUMN IF EXISTS followed_up_at;
ALTER TABLE interviews DROP COLUMN IF EXISTS reminded_at;
ALTER TABLE applications DROP COLUMN IF EXISTS platsbanken_id;
