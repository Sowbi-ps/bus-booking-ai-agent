"""Creates a separate test database, so tests never touch your real bookings.

Import this before main or agent, because it tells them which database to use.
"""

import os
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "host=localhost dbname=busbooking_test")
NAME = conninfo_to_dict(TEST_DATABASE_URL)["dbname"]
assert NAME.endswith("_test"), "Tests erase their database, so its name must end in _test"

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
PROJECT = Path(__file__).parent.parent


def reset():
    """Give the test database fresh tables and sample trips."""
    with psycopg.connect(make_conninfo(TEST_DATABASE_URL, dbname="postgres"), autocommit=True) as db:
        if not db.execute("SELECT 1 FROM pg_database WHERE datname = %s", (NAME,)).fetchone():
            db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(NAME)))
    with psycopg.connect(TEST_DATABASE_URL) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")  # erase everything
        for file in ["schema.sql", "seed.sql", "policies.sql", "support.sql", "usage.sql"]:
            db.execute((PROJECT / file).read_text(encoding="utf-8"))
