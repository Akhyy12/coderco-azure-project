-- Version 1: ansökningar och statusbyten.
-- IF NOT EXISTS gör att den går att köra på en databas där tabellerna redan finns.

CREATE TABLE IF NOT EXISTS applications (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company     TEXT NOT NULL CHECK (char_length(company) BETWEEN 1 AND 120),
    role        TEXT NOT NULL CHECK (char_length(role) BETWEEN 1 AND 120),
    status      TEXT NOT NULL DEFAULT 'saved'
                CHECK (status IN ('saved', 'applied', 'interview', 'offer', 'rejected')),
    applied_on  DATE,
    link        TEXT,
    contact     TEXT,
    notes       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS status_changes (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  BIGINT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    status          TEXT NOT NULL,
    changed_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
