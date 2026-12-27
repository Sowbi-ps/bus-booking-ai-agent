-- Counts chat messages per day, for the online demo's daily limit. Safe to run more than once.

CREATE TABLE IF NOT EXISTS message_counts (
    day       DATE PRIMARY KEY,
    messages  INTEGER NOT NULL
);
