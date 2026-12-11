-- Version 4: settings per workspace (weekly goal and secret calendar link).

CREATE TABLE settings (
    workspace       TEXT PRIMARY KEY,
    weekly_goal     INTEGER NOT NULL DEFAULT 5 CHECK (weekly_goal BETWEEN 1 AND 50),
    calendar_token  TEXT UNIQUE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
