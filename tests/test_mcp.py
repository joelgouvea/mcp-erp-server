"""Behaviour seen by an agent: every test goes through a real MCP client."""

import pytest
from mcp.client import Client

from erp_mcp import db
from erp_mcp.mcp_server import build_server

pytestmark = pytest.mark.anyio

VIEWER = "demo-acme-viewer"
OPERATOR = "demo-acme-operator"
OTHER_COMPANY = "demo-globex-operator"


async def call(database_url, token, tool, **arguments):
    async with Client(build_server(database_url, token)) as client:
        return await client.call_tool(tool, arguments)


def update(**overrides):
    return {
        "order_number": 1042,
        "new_status": "picking",
        "expected_version": 1,
        "request_id": "req-0001",
        **overrides,
    }


async def history(database_url):
    result = await call(database_url, OPERATOR, "get_order_history", order_number=1042)
    return result.structured_content["events"]


def error_of(result):
    assert result.is_error, result.structured_content
    return result.content[0].text


async def test_viewer_reads_an_order(database_url):
    result = await call(database_url, VIEWER, "get_order", order_number=1042)

    order = result.structured_content
    assert (order["number"], order["status"], order["version"]) == (1042, "confirmed", 1)
    assert order["customer"] == "Initech Supplies (fictional)"


async def test_lists_only_valid_transitions(database_url):
    result = await call(database_url, VIEWER, "list_allowed_transitions", order_number=1042)

    assert result.structured_content["allowed"] == ["picking", "cancelled"]


async def test_unknown_order(database_url):
    result = await call(database_url, VIEWER, "get_order", order_number=9999)

    assert "order_not_found" in error_of(result)


@pytest.mark.parametrize("tool", ["get_order", "list_allowed_transitions", "get_order_history"])
async def test_another_company_cannot_see_the_order(database_url, tool):
    result = await call(database_url, OTHER_COMPANY, tool, order_number=1042)

    assert "order_not_found" in error_of(result)


async def test_another_company_cannot_change_the_order(database_url):
    result = await call(database_url, OTHER_COMPANY, "update_order_status", **update())

    assert "order_not_found" in error_of(result)
    assert await history(database_url) == []


async def test_viewer_cannot_update(database_url):
    result = await call(database_url, VIEWER, "update_order_status", **update())

    assert "permission_denied" in error_of(result)
    assert await history(database_url) == []


async def test_operator_updates_and_the_change_is_recorded(database_url):
    result = await call(
        database_url, OPERATOR, "update_order_status", **update(reason="Stock reserved")
    )

    assert result.structured_content["order"]["status"] == "picking"
    assert result.structured_content["order"]["version"] == 2
    assert result.structured_content["replayed"] is False
    [event] = await history(database_url)
    assert event["actor"] == "ana.operator"
    assert (event["from_status"], event["to_status"]) == ("confirmed", "picking")
    assert event["reason"] == "Stock reserved"
    assert event["created_at"]


async def test_retrying_the_same_request_records_one_event(database_url):
    first = await call(database_url, OPERATOR, "update_order_status", **update())
    second = await call(database_url, OPERATOR, "update_order_status", **update())

    assert second.structured_content["replayed"] is True
    assert second.structured_content["event"] == first.structured_content["event"]
    assert len(await history(database_url)) == 1


async def test_request_id_cannot_be_reused_for_a_different_change(database_url):
    await call(database_url, OPERATOR, "update_order_status", **update())

    result = await call(
        database_url, OPERATOR, "update_order_status", **update(new_status="cancelled")
    )

    assert "request_id_conflict" in error_of(result)
    assert len(await history(database_url)) == 1


async def test_stale_version_is_rejected(database_url):
    await call(database_url, OPERATOR, "update_order_status", **update())

    result = await call(
        database_url,
        OPERATOR,
        "update_order_status",
        **update(new_status="cancelled", request_id="req-0002"),
    )

    assert "version_conflict" in error_of(result)
    assert len(await history(database_url)) == 1


async def test_invalid_transition_is_rejected(database_url):
    result = await call(
        database_url, OPERATOR, "update_order_status", **update(new_status="delivered")
    )

    assert "invalid_transition" in error_of(result)
    assert await history(database_url) == []


@pytest.mark.parametrize(
    "bad", [{"new_status": "teleported"}, {"request_id": ""}, {"order_number": -1}]
)
async def test_malformed_arguments_are_rejected(database_url, bad):
    result = await call(database_url, OPERATOR, "update_order_status", **update(**bad))

    assert result.is_error
    assert await history(database_url) == []


async def test_unknown_token_is_rejected(database_url):
    result = await call(database_url, "nope", "get_order", order_number=1042)

    assert "unauthenticated" in error_of(result)


async def test_write_tool_is_the_only_one_not_marked_read_only(database_url):
    async with Client(build_server(database_url, VIEWER)) as client:
        tools = (await client.list_tools()).tools

    read_only = {t.name: t.annotations.read_only_hint for t in tools}
    assert read_only == {
        "get_order": True,
        "list_allowed_transitions": True,
        "get_order_history": True,
        "update_order_status": False,
    }


async def test_seeding_again_keeps_existing_data(database_url):
    await call(database_url, OPERATOR, "update_order_status", **update())

    db.initialize(database_url)

    result = await call(database_url, VIEWER, "get_order", order_number=1042)
    assert result.structured_content["status"] == "picking"
    assert len(await history(database_url)) == 1
