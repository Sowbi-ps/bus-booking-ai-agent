-- Adds daily buses on every route for the next 14 days. Keeps existing trips and bookings.
-- Safe to run again whenever you need newer dates, for example before a demo.

-- 12 more made-up buses: 6 AC sleepers and 6 AC seaters.
INSERT INTO buses (operator, bus_type)
SELECT operator, bus_type
FROM (VALUES ('Practice Lines', 'AC Sleeper'), ('Example Coaches', 'AC Seater')) AS new (operator, bus_type)
CROSS JOIN generate_series(1, 6) AS number
WHERE number > (SELECT count(*) FROM buses b WHERE b.operator = new.operator);

-- Each route has two buses per operator. While one travels out, the other travels back,
-- and the next day they swap. So a bus is never in two places at once.
WITH routes (route, city_a, city_b, hours, sleeper_fare, seater_fare) AS (
    VALUES (0, 'Bengaluru', 'Chennai',    6.5, 850,  650),
           (1, 'Bengaluru', 'Hyderabad',  9.0, 1200, 950),
           (2, 'Bengaluru', 'Coimbatore', 7.5, 700,  500)
),
fleet AS (
    SELECT bus_id, bus_type, row_number() OVER (PARTITION BY operator ORDER BY bus_id) - 1 AS number
    FROM buses
    WHERE operator IN ('Practice Lines', 'Example Coaches')
),
plan AS (
    SELECT f.bus_id, r.*, f.bus_type,
           (day - DATE '2026-01-01' + f.number) % 2 = 0 AS going_out,
           day + CASE f.bus_type WHEN 'AC Sleeper' THEN TIME '22:00' ELSE TIME '19:00' END AS leaves
    FROM fleet f
    JOIN routes r ON r.route = f.number / 2
    CROSS JOIN (SELECT CURRENT_DATE + n AS day FROM generate_series(1, 14) AS n) AS days
)
INSERT INTO trips (bus_id, from_city, to_city, departure_time, arrival_time, fare)
SELECT bus_id,
       CASE WHEN going_out THEN city_a ELSE city_b END,
       CASE WHEN going_out THEN city_b ELSE city_a END,
       leaves,
       leaves + hours * INTERVAL '1 hour',
       CASE bus_type WHEN 'AC Sleeper' THEN sleeper_fare ELSE seater_fare END
FROM plan
ON CONFLICT (bus_id, departure_time) DO NOTHING;

-- Seats for any trip that has none yet.
INSERT INTO seats (trip_id, seat_no, berth_type)
SELECT t.trip_id, kind.letter || n, kind.berth
FROM trips t
JOIN buses b USING (bus_id)
JOIN (VALUES ('L', 'lower', 10, false), ('U', 'upper', 10, false), ('S', 'seater', 20, true))
     AS kind (letter, berth, how_many, is_seater) ON kind.is_seater = (b.bus_type = 'AC Seater')
CROSS JOIN LATERAL generate_series(1, kind.how_many) AS n
WHERE NOT EXISTS (SELECT 1 FROM seats s WHERE s.trip_id = t.trip_id);
