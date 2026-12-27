-- Step 1: the tables for the bus booking project.
-- WARNING: running this file again deletes all existing data and starts fresh.

DROP TABLE IF EXISTS bookings, seats, trips, buses;

-- The vehicle itself.
CREATE TABLE buses (
    bus_id    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operator  TEXT NOT NULL,
    bus_type  TEXT NOT NULL CHECK (bus_type IN ('AC Sleeper', 'Non-AC Sleeper', 'AC Seater'))
);

-- One journey by one bus at one date and time.
CREATE TABLE trips (
    trip_id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    bus_id          INTEGER NOT NULL REFERENCES buses (bus_id),
    from_city       TEXT NOT NULL,
    to_city         TEXT NOT NULL,
    departure_time  TIMESTAMP NOT NULL,           -- Indian time
    arrival_time    TIMESTAMP NOT NULL,           -- date and time: night buses arrive the next day
    fare            NUMERIC(8, 2) NOT NULL CHECK (fare > 0),
    CHECK (from_city <> to_city),
    CHECK (arrival_time > departure_time),
    UNIQUE (bus_id, departure_time)               -- a bus can't start two trips at once
);

-- Every seat on every trip.
CREATE TABLE seats (
    seat_id     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trip_id     INTEGER NOT NULL REFERENCES trips (trip_id),
    seat_no     TEXT NOT NULL,
    berth_type  TEXT NOT NULL CHECK (berth_type IN ('lower', 'upper', 'seater')),
    status      TEXT NOT NULL DEFAULT 'available'
                CHECK (status IN ('available', 'held', 'booked')),
    held_until  TIMESTAMPTZ,
    hold_code   TEXT UNIQUE,                      -- secret token given to whoever held the seat
    UNIQUE (trip_id, seat_no),                    -- only one L4 per trip
    CHECK ((status = 'held') = (held_until IS NOT NULL)), -- a hold must have an expiry
    CHECK ((status = 'held') = (hold_code IS NOT NULL))   -- and a code
);

-- Who booked which seat.
CREATE TABLE bookings (
    booking_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pnr             TEXT NOT NULL UNIQUE,
    seat_id         INTEGER NOT NULL REFERENCES seats (seat_id),  -- the seat tells us the trip
    passenger_name  TEXT NOT NULL,
    phone           TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'confirmed'
                    CHECK (status IN ('confirmed', 'cancelled')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Safety net: a seat can have only one confirmed booking.
-- Cancelled bookings don't count, so a cancelled seat can be sold again.
CREATE UNIQUE INDEX one_confirmed_booking_per_seat
    ON bookings (seat_id) WHERE status = 'confirmed';

-- Makes searching for buses faster.
CREATE INDEX trips_search ON trips (from_city, to_city, departure_time);
