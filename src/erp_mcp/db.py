"""Connection, schema and synthetic seed data."""

import hashlib
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

COMPANIES = [(1, "Acme Trading (fictional)"), (2, "Globex Logistics (fictional)")]

# Public demo tokens for synthetic data. A real deployment would use an identity provider.
USERS = [
    (1, 1, "vic.viewer", "viewer", "demo-acme-viewer"),
    (2, 1, "ana.operator", "operator", "demo-acme-operator"),
    (3, 2, "gus.operator", "operator", "demo-globex-operator"),
]

ORDERS = [
    (1, 1042, "Initech Supplies (fictional)", "confirmed"),
    (1, 1043, "Umbrella Retail (fictional)", "draft"),
    (2, 2001, "Stark Components (fictional)", "shipped"),
]


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def connect(database_url: str) -> psycopg.Connection:
    return psycopg.connect(database_url, row_factory=dict_row)


def initialize(database_url: str) -> None:
    """Create the tables and insert the demo rows. Safe to run again: nothing is overwritten."""
    schema = (Path(__file__).parent / "schema.sql").read_text()
    with connect(database_url) as conn, conn.cursor() as cur:
        cur.execute(schema)
        cur.executemany("INSERT INTO companies VALUES (%s, %s) ON CONFLICT DO NOTHING", COMPANIES)
        cur.executemany(
            "INSERT INTO users VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            [(*user[:4], token_hash(user[4])) for user in USERS],
        )
        cur.executemany(
            "INSERT INTO orders (company_id, number, customer, status) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ORDERS,
        )


def main() -> None:
    initialize(os.environ["DATABASE_URL"])
    print("Database ready.")


if __name__ == "__main__":
    main()
