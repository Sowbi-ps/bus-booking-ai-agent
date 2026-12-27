"""Prepares the online database each time the app starts. Keeps existing bookings.

    python setup_database.py
"""

from pathlib import Path

from load_policies import load_policies, read_sections
from main import connect

PROJECT = Path(__file__).parent


def run_file(db, name: str):
    db.execute((PROJECT / name).read_text(encoding="utf-8"))


def setup():
    with connect() as db:
        # schema.sql erases everything, so it runs only when there are no tables yet.
        is_new = db.execute("SELECT to_regclass('buses') IS NULL AS is_new").fetchone()["is_new"]
        if is_new:
            run_file(db, "schema.sql")
            run_file(db, "seed.sql")
        for name in ["policies.sql", "support.sql", "usage.sql", "add_trips.sql"]:
            run_file(db, name)

        stored = db.execute("SELECT title, content FROM policies").fetchall()

    if sorted((row["title"], row["content"]) for row in stored) != sorted(read_sections()):
        load_policies()  # only when a policy has changed, because it uses OpenAI


if __name__ == "__main__":
    setup()
    print("Database is ready")
