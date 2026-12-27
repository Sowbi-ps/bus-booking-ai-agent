"""The booking APIs.

Start with:  .venv/bin/python -m uvicorn main:app --reload
Then open:   http://127.0.0.1:8000/docs
"""

import os
import secrets
from datetime import date, datetime
from decimal import Decimal

import psycopg
from fastapi import FastAPI, HTTPException
from openai import OpenAIError
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from embeddings import embed

DATABASE_URL = os.getenv("DATABASE_URL", "host=localhost dbname=busbooking")
HOLD_MINUTES = 5

# (hours before departure, percent refunded). Keep the same as policies/refunds.md.
REFUND_RULES = [(24, 90), (12, 50)]

# Policy sections less similar than this to the question are ignored.
# 1 means the same meaning, 0 means unrelated.
MIN_SIMILARITY = 0.2

# Letters and digits for PNRs, without look-alikes such as 0/O and 1/I.
PNR_CHARACTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

# Other names people use for a city, and the name we store.
CITY_NAMES = {"bangalore": "bengaluru", "madras": "chennai", "kovai": "coimbatore"}

# Trip times are stored in Indian time, so compare them with Indian time.
NOW_IN_INDIA = "(now() AT TIME ZONE 'Asia/Kolkata')"

# A seat is free if it is available, or if someone's hold has run out.
SEAT_IS_FREE = "(s.status = 'available' OR (s.status = 'held' AND s.held_until <= now()))"

app = FastAPI(title="Bus Booking API")


def connect():
    """Open a database connection.

    Used as `with connect() as db:`. Everything inside the block is one
    transaction: it is all saved at the end, or all undone if there is an error.
    """
    # Indian time, so that "today" is right even when the server is in another country.
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, options="-c timezone=Asia/Kolkata")


def city_name(typed: str) -> str:
    """Turn 'Bangalore' into 'bengaluru'. Names not in the list are kept."""
    name = typed.strip().lower()
    return CITY_NAMES.get(name, name)


# ---------- What each request must contain ----------

class HoldRequest(BaseModel):
    trip_id: int
    seat_no: str = Field(examples=["L4"])


class ReleaseRequest(BaseModel):
    hold_code: str


class ConfirmRequest(BaseModel):
    hold_code: str
    passenger_name: str = Field(min_length=1, max_length=100, examples=["Asha"])
    phone: str = Field(pattern=r"^[6-9][0-9]{9}$", examples=["9876543210"])


class BookingRequest(BaseModel):
    pnr: str
    phone: str = Field(examples=["9876543210"])


class CancelRequest(BookingRequest):
    # The refund the customer agreed to. If it has changed since, we don't cancel.
    expected_refund: Decimal | None = None


class SupportRequest(BaseModel):
    phone: str = Field(pattern=r"^[6-9][0-9]{9}$", examples=["9876543210"])
    problem: str = Field(min_length=1, max_length=500, examples=["I left my bag on the bus"])


class PolicyQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=500, examples=["Can I bring two suitcases?"])


# ---------- 1. Search buses ----------

@app.get("/buses")
def search_buses(from_city: str, to_city: str, travel_date: date):
    with connect() as db:
        return db.execute(
            f"""
            SELECT t.trip_id, b.operator, b.bus_type, t.departure_time, t.arrival_time, t.fare,
                   (SELECT count(*) FROM seats s
                    WHERE s.trip_id = t.trip_id AND {SEAT_IS_FREE}) AS free_seats
            FROM trips t
            JOIN buses b USING (bus_id)
            WHERE lower(t.from_city) = %s
              AND lower(t.to_city) = %s
              AND t.departure_time::date = %s
              AND t.departure_time > {NOW_IN_INDIA}
            ORDER BY t.fare
            """,
            (city_name(from_city), city_name(to_city), travel_date),
        ).fetchall()


# ---------- 2. Show free seats ----------

@app.get("/trips/{trip_id}/seats")
def free_seats(trip_id: int):
    with connect() as db:
        trip = db.execute("SELECT 1 FROM trips WHERE trip_id = %s", (trip_id,)).fetchone()
        if trip is None:
            raise HTTPException(404, "Trip not found")
        return db.execute(
            f"""
            SELECT s.seat_no, s.berth_type
            FROM seats s
            WHERE s.trip_id = %s AND {SEAT_IS_FREE}
            ORDER BY s.seat_id
            """,
            (trip_id,),
        ).fetchall()


# ---------- 3. Hold a seat ----------

@app.post("/holds")
def hold_seat(request: HoldRequest):
    with connect() as db:
        # FOR UPDATE locks this seat's row. A second person asking for the same
        # seat waits here until our transaction ends, then sees it is taken.
        seat = db.execute(
            f"""
            SELECT s.seat_id, {SEAT_IS_FREE} AS is_free,
                   t.departure_time <= {NOW_IN_INDIA} AS has_left
            FROM seats s
            JOIN trips t USING (trip_id)
            WHERE s.trip_id = %s AND s.seat_no = %s
            FOR UPDATE OF s
            """,
            (request.trip_id, request.seat_no.strip().upper()),
        ).fetchone()

        if seat is None:
            raise HTTPException(404, "Seat not found on this trip")
        if seat["has_left"]:
            raise HTTPException(409, "This bus has already left")
        if not seat["is_free"]:
            raise HTTPException(409, "Seat not available")

        return db.execute(
            """
            UPDATE seats s
            SET status = 'held',
                hold_code = %s,
                held_until = now() + make_interval(mins => %s)
            FROM trips t JOIN buses b USING (bus_id)
            WHERE s.seat_id = %s AND t.trip_id = s.trip_id
            RETURNING s.trip_id, s.seat_no, b.operator, b.bus_type, t.from_city, t.to_city,
                      t.departure_time, t.arrival_time, t.fare, s.hold_code, s.held_until
            """,
            (secrets.token_urlsafe(16), HOLD_MINUTES, seat["seat_id"]),
        ).fetchone()


# Lets a customer who says "no" free the seat straight away.
@app.post("/holds/release")
def release_seat(request: ReleaseRequest):
    with connect() as db:
        released = db.execute(
            """
            UPDATE seats
            SET status = 'available', hold_code = NULL, held_until = NULL
            WHERE hold_code = %s
            RETURNING trip_id, seat_no
            """,
            (request.hold_code,),
        ).fetchone()
        if released is None:
            raise HTTPException(404, "Hold not found")
        return released


# ---------- 4. Confirm booking ----------

@app.post("/bookings")
def confirm_booking(request: ConfirmRequest):
    with connect() as db:
        seat = db.execute(
            """
            UPDATE seats
            SET status = 'booked', hold_code = NULL, held_until = NULL
            WHERE hold_code = %s AND held_until > now()
            RETURNING seat_id
            """,
            (request.hold_code,),
        ).fetchone()
        if seat is None:
            raise HTTPException(409, "Hold not found or expired. Please hold a seat again")

        pnr = "BX" + "".join(secrets.choice(PNR_CHARACTERS) for _ in range(6))
        db.execute(
            "INSERT INTO bookings (pnr, seat_id, passenger_name, phone) VALUES (%s, %s, %s, %s)",
            (pnr, seat["seat_id"], request.passenger_name, request.phone),
        )
        return find_booking(db, pnr, request.phone)


# ---------- 5. Check booking ----------

def refund_for(fare: Decimal, departure: datetime, now: datetime) -> Decimal:
    hours_left = (departure - now).total_seconds() / 3600
    for hours, percent in REFUND_RULES:
        if hours_left >= hours:
            return (fare * percent / 100).quantize(Decimal("0.01"))
    return Decimal("0.00")


def find_booking(db, pnr: str, phone: str):
    """Return a booking only if the PNR and phone number both match."""
    booking = db.execute(
        f"""
        SELECT k.pnr, k.status, k.passenger_name, s.seat_no, b.operator, b.bus_type,
               t.from_city, t.to_city, t.departure_time, t.arrival_time, t.fare,
               k.refund_amount, {NOW_IN_INDIA} AS now_in_india
        FROM bookings k
        JOIN seats s USING (seat_id)
        JOIN trips t USING (trip_id)
        JOIN buses b USING (bus_id)
        WHERE k.pnr = %s AND k.phone = %s
        """,
        (pnr.strip().upper(), phone.strip()),
    ).fetchone()
    if booking is None:
        # Same message for a wrong PNR and a wrong phone, so nobody can guess PNRs.
        raise HTTPException(404, "No booking matches this PNR and phone number")

    now = booking.pop("now_in_india")
    if booking["status"] == "confirmed":
        del booking["refund_amount"]
        if booking["departure_time"] > now:
            booking["refund_if_cancelled_now"] = refund_for(booking["fare"], booking["departure_time"], now)
    return booking


# POST, not GET, so the phone number stays out of the web address and server logs.
@app.post("/bookings/status")
def check_booking(request: BookingRequest):
    with connect() as db:
        return find_booking(db, request.pnr, request.phone)


# ---------- 6. Cancel booking ----------

@app.post("/bookings/cancel")
def cancel_booking(request: CancelRequest):
    with connect() as db:
        booking = find_booking(db, request.pnr, request.phone)  # stops here if the details don't match
        refund = booking.get("refund_if_cancelled_now")
        if refund is None:
            raise HTTPException(409, "Already cancelled, or the bus has already left")
        if request.expected_refund is not None and request.expected_refund != refund:
            raise HTTPException(409, f"Not cancelled: the refund is now {refund} rupees. Please confirm again")

        # Checking the status again here stops two cancellations at the same moment.
        cancelled = db.execute(
            """
            UPDATE bookings
            SET status = 'cancelled', refund_amount = %s
            WHERE pnr = %s AND status = 'confirmed'
            RETURNING seat_id
            """,
            (refund, booking["pnr"]),
        ).fetchone()
        if cancelled is None:
            raise HTTPException(409, "Already cancelled")

        db.execute("UPDATE seats SET status = 'available' WHERE seat_id = %s", (cancelled["seat_id"],))
        return find_booking(db, request.pnr, request.phone)


# ---------- 7. Search policies ----------

@app.post("/policies/search")
def search_policies(request: PolicyQuestion):
    """Find the policy sections closest in meaning to the question."""
    try:
        [question] = embed([request.question])
    except OpenAIError:
        raise HTTPException(503, "Policy search is not available right now")

    with connect() as db:
        # <=> is pgvector's distance between two meanings. Similarity is 1 minus distance.
        return db.execute(
            """
            SELECT title, content, round((1 - (embedding <=> %(q)s::vector))::numeric, 2) AS similarity
            FROM policies
            WHERE 1 - (embedding <=> %(q)s::vector) >= %(minimum)s
            ORDER BY embedding <=> %(q)s::vector
            LIMIT 3
            """,
            {"q": question, "minimum": MIN_SIMILARITY},
        ).fetchall()


# ---------- 8. Ask for a human ----------

@app.post("/support-requests")
def ask_for_human(request: SupportRequest):
    with connect() as db:
        return db.execute(
            "INSERT INTO support_requests (phone, problem) VALUES (%s, %s) RETURNING request_id",
            (request.phone, request.problem),
        ).fetchone()


# ---------- 9. Daily message limit (for the online demo) ----------

@app.post("/messages/count")
def count_message():
    """Add one to today's messages, or refuse if the daily limit is reached."""
    limit = int(os.getenv("DAILY_MESSAGE_LIMIT", "0"))
    with connect() as db:
        counted = db.execute(
            """
            INSERT INTO message_counts AS c (day, messages)
            SELECT CURRENT_DATE, 1 WHERE %(limit)s > 0
            ON CONFLICT (day) DO UPDATE SET messages = c.messages + 1
            WHERE c.messages < %(limit)s
            RETURNING messages
            """,
            {"limit": limit},
        ).fetchone()
    if counted is None:
        raise HTTPException(429, "The demo has reached its message limit for today. Please try tomorrow")
    return counted
