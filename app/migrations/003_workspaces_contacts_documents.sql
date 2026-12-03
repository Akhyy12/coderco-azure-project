-- Version 3: arbetsytor (din data + demo-sandlådor), kontakter och dokument.

-- Varje rad tillhör en arbetsyta. 'owner' är din riktiga data.
-- Demo-besökare får en egen yta ('demo-<slumpat id>') som städas bort efter ett dygn.
ALTER TABLE applications ADD COLUMN workspace TEXT NOT NULL DEFAULT 'owner';
CREATE INDEX applications_workspace_idx ON applications (workspace, status, position);

CREATE TABLE contacts (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workspace          TEXT NOT NULL DEFAULT 'owner',
    name               TEXT NOT NULL CHECK (char_length(name) BETWEEN 1 AND 120),
    company            TEXT,
    title              TEXT,
    email              TEXT,
    phone              TEXT,
    linkedin           TEXT,
    notes              TEXT,
    last_contacted_on  DATE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX contacts_workspace_idx ON contacts (workspace, name);

CREATE TABLE application_contacts (
    application_id  BIGINT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    contact_id      BIGINT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    PRIMARY KEY (application_id, contact_id)
);

-- Dokument: själva filen ligger i Blob Storage (eller på disk lokalt),
-- databasen håller bara reda på vad som finns.
CREATE TABLE documents (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  BIGINT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL CHECK (kind IN ('cv', 'letter', 'other')),
    filename        TEXT NOT NULL,
    blob_name       TEXT NOT NULL UNIQUE,
    content_type    TEXT NOT NULL,
    size_bytes      INTEGER NOT NULL,
    uploaded_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE events DROP CONSTRAINT events_kind_check;
ALTER TABLE events ADD CONSTRAINT events_kind_check
    CHECK (kind IN ('created', 'status', 'note', 'interview', 'imported', 'reminder', 'document', 'contact'));
