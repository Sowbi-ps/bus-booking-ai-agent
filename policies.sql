-- Step 4: adds policy search and refunds. Keeps your existing bookings.
-- Safe to run more than once. Run it again after schema.sql.

CREATE EXTENSION IF NOT EXISTS vector;  -- pgvector: lets PostgreSQL compare meanings

CREATE TABLE IF NOT EXISTS policies (
    policy_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title      TEXT NOT NULL,
    content    TEXT NOT NULL,
    embedding  VECTOR(1536) NOT NULL    -- the section's meaning, as 1,536 numbers
);

-- How much was refunded when a booking was cancelled.
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS refund_amount NUMERIC(8, 2);
