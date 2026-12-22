import os
import uuid

import psycopg
import pytest

from erp_mcp import db

BASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://erp:local-demo-only@127.0.0.1:54329/erp"
)


@pytest.fixture
def database_url():
    """A freshly seeded, throwaway schema. It never touches tables outside of it."""
    schema = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(BASE_URL, autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    separator = "&" if "?" in BASE_URL else "?"
    url = f"{BASE_URL}{separator}options=-csearch_path%3D{schema}"
    db.initialize(url)
    yield url
    with psycopg.connect(BASE_URL, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def anyio_backend():
    return "asyncio"
