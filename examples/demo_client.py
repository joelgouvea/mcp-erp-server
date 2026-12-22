"""Walk through the demo with a real MCP client over stdio. No LLM and no paid key needed.

    python examples/demo_client.py

Runs in a temporary database schema, so it gives the same result every time.
"""

import asyncio
import os
import sys
import uuid

import psycopg
from mcp import StdioServerParameters
from mcp.client import Client

from erp_mcp import db

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://erp:local-demo-only@127.0.0.1:54329/erp"
)

CHANGE = {
    "order_number": 1042,
    "new_status": "picking",
    "expected_version": 1,
    "request_id": "demo-0001",
    "reason": "Stock reserved",
}


def server(database_url: str, token: str) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "erp_mcp.mcp_server"],
        env={"DATABASE_URL": database_url, "ERP_TOKEN": token},
    )


async def call(client: Client, title: str, tool: str, arguments: dict) -> None:
    result = await client.call_tool(tool, arguments)
    outcome = result.content[0].text if result.is_error else result.structured_content
    print(f"\n## {title}\n{tool} -> {'REFUSED: ' if result.is_error else ''}{outcome}")


async def run(database_url: str) -> None:
    order = {"order_number": 1042}
    async with Client(server(database_url, "demo-acme-viewer")) as viewer:
        await call(viewer, "Viewer reads order 1042", "get_order", order)
        await call(viewer, "Viewer tries to change it", "update_order_status", CHANGE)
    async with Client(server(database_url, "demo-acme-operator")) as operator:
        await call(operator, "Operator checks the options", "list_allowed_transitions", order)
        await call(operator, "Operator changes the status", "update_order_status", CHANGE)
        await call(operator, "Same request sent again", "update_order_status", CHANGE)
        await call(operator, "Exactly one event in the history", "get_order_history", order)


def main() -> None:
    schema = f"demo_{uuid.uuid4().hex}"
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    separator = "&" if "?" in DATABASE_URL else "?"
    database_url = f"{DATABASE_URL}{separator}options=-csearch_path%3D{schema}"
    try:
        db.initialize(database_url)
        asyncio.run(run(database_url))
    finally:
        with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")


if __name__ == "__main__":
    main()
