-- Version 5: appen förenklades. Kontakter, dokument och inställningar togs bort.
-- Migrationer ändras aldrig i efterhand, så borttagningen blir en ny migration.

DROP TABLE IF EXISTS application_contacts;
DROP TABLE IF EXISTS contacts;
DROP TABLE IF EXISTS documents;
DROP TABLE IF EXISTS settings;

-- Påminnelsemejlen finns inte längre
ALTER TABLE applications DROP COLUMN IF EXISTS followed_up_at;
ALTER TABLE interviews DROP COLUMN IF EXISTS reminded_at;
ALTER TABLE applications DROP COLUMN IF EXISTS platsbanken_id;
