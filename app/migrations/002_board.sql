-- Version 2: tavlan, taggar, intervjuer och tidslinje.

-- Fler fält på ansökan
ALTER TABLE applications ADD COLUMN location       TEXT;
ALTER TABLE applications ADD COLUMN work_mode      TEXT CHECK (work_mode IN ('onsite', 'hybrid', 'remote'));
ALTER TABLE applications ADD COLUMN salary         TEXT;
ALTER TABLE applications ADD COLUMN deadline       DATE;
ALTER TABLE applications ADD COLUMN tags           TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE applications ADD COLUMN platsbanken_id TEXT;
-- Ordningen inom en kolumn på tavlan. Ett decimaltal gör att ett kort kan
-- läggas mellan två andra utan att resten behöver numreras om.
ALTER TABLE applications ADD COLUMN position       DOUBLE PRECISION NOT NULL DEFAULT 0;
ALTER TABLE applications ADD COLUMN followed_up_at TIMESTAMPTZ;

UPDATE applications SET position = extract(epoch FROM created_at);

-- Tidslinjen: allt som händer med en ansökan
CREATE TABLE events (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  BIGINT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL CHECK (kind IN ('created', 'status', 'note', 'interview', 'imported', 'reminder')),
    status          TEXT,
    body            TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX events_application_idx ON events (application_id, created_at);

-- Flytta över gamla statusbyten till tidslinjen
INSERT INTO events (application_id, kind, status, created_at)
SELECT application_id, 'status', status, changed_at FROM status_changes;
DROP TABLE status_changes;

-- Intervjuer
CREATE TABLE interviews (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  BIGINT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    starts_at       TIMESTAMPTZ NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('phone', 'video', 'onsite', 'technical', 'case')),
    with_whom       TEXT,
    location        TEXT,
    prep            TEXT,
    outcome         TEXT,
    reminded_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX interviews_starts_idx ON interviews (starts_at);
