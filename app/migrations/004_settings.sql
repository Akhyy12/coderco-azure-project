-- Version 4: inställningar per arbetsyta (veckomål och hemlig kalenderlänk).

CREATE TABLE settings (
    workspace       TEXT PRIMARY KEY,
    weekly_goal     INTEGER NOT NULL DEFAULT 5 CHECK (weekly_goal BETWEEN 1 AND 50),
    calendar_token  TEXT UNIQUE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
