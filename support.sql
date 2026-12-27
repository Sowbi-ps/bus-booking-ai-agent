-- Step 5: saves requests for a human to call back. Keeps your existing data.
-- Safe to run more than once.

CREATE TABLE IF NOT EXISTS support_requests (
    request_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    phone       TEXT NOT NULL,
    problem     TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
