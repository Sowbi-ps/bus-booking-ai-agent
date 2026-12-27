-- Made-up sample data. Run schema.sql first, then this file once.

INSERT INTO buses (operator, bus_type) VALUES
    ('Demo Travels',   'AC Sleeper'),
    ('Sample Express', 'Non-AC Sleeper'),
    ('Test Roadways',  'AC Seater');

-- 5 routes, 2 trips each. CURRENT_DATE + 1 means tomorrow.
-- The first date and time is departure, the second is arrival.
INSERT INTO trips (bus_id, from_city, to_city, departure_time, arrival_time, fare) VALUES
    (1, 'Bengaluru', 'Chennai',    CURRENT_DATE + 1 + TIME '22:30', CURRENT_DATE + 2 + TIME '05:00', 850),
    (2, 'Bengaluru', 'Chennai',    CURRENT_DATE + 1 + TIME '21:00', CURRENT_DATE + 2 + TIME '04:00', 600),
    (3, 'Bengaluru', 'Hyderabad',  CURRENT_DATE + 1 + TIME '20:00', CURRENT_DATE + 2 + TIME '05:30', 950),
    (1, 'Bengaluru', 'Hyderabad',  CURRENT_DATE + 3 + TIME '21:30', CURRENT_DATE + 4 + TIME '06:30', 1200),
    (2, 'Chennai',   'Bengaluru',  CURRENT_DATE + 2 + TIME '22:00', CURRENT_DATE + 3 + TIME '05:00', 650),
    (1, 'Chennai',   'Bengaluru',  CURRENT_DATE + 2 + TIME '23:00', CURRENT_DATE + 3 + TIME '05:30', 900),
    (3, 'Hyderabad', 'Bengaluru',  CURRENT_DATE + 2 + TIME '19:30', CURRENT_DATE + 3 + TIME '05:00', 950),
    (1, 'Hyderabad', 'Bengaluru',  CURRENT_DATE + 4 + TIME '21:00', CURRENT_DATE + 5 + TIME '06:00', 1250),
    (3, 'Bengaluru', 'Coimbatore', CURRENT_DATE + 4 + TIME '08:00', CURRENT_DATE + 4 + TIME '15:30', 500),
    (2, 'Bengaluru', 'Coimbatore', CURRENT_DATE + 4 + TIME '22:15', CURRENT_DATE + 5 + TIME '06:00', 550);

-- Sleeper buses: 10 lower (L1-L10) and 10 upper (U1-U10) berths per trip.
INSERT INTO seats (trip_id, seat_no, berth_type)
SELECT t.trip_id, b.letter || n, b.berth
FROM trips t
JOIN buses USING (bus_id)
CROSS JOIN (VALUES ('L', 'lower'), ('U', 'upper')) AS b (letter, berth)
CROSS JOIN generate_series(1, 10) AS n
WHERE bus_type <> 'AC Seater';

-- Seater buses: 20 seats (S1-S20) per trip.
INSERT INTO seats (trip_id, seat_no, berth_type)
SELECT t.trip_id, 'S' || n, 'seater'
FROM trips t
JOIN buses USING (bus_id)
CROSS JOIN generate_series(1, 20) AS n
WHERE bus_type = 'AC Seater';
