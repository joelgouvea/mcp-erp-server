"""The REST API shares the business rules with the MCP server."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from erp_mcp.api import create_app


@pytest.fixture
def api(database_url):
    with TestClient(create_app(database_url)) as client:
        yield client


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def change(request_id, new_status="picking"):
    return {"new_status": new_status, "expected_version": 1, "request_id": request_id}


@pytest.mark.parametrize(
    ("token", "number", "body", "status", "code"),
    [
        (None, 1042, change("a"), 401, "unauthenticated"),
        ("nope", 1042, change("a"), 401, "unauthenticated"),
        ("demo-acme-viewer", 1042, change("a"), 403, "permission_denied"),
        ("demo-globex-operator", 1042, change("a"), 404, "order_not_found"),
        ("demo-acme-operator", 1042, change("a", "delivered"), 409, "invalid_transition"),
    ],
)
def test_errors_map_to_http_status(api, token, number, body, status, code):
    headers = bearer(token) if token else {}

    response = api.post(f"/orders/{number}/status", json=body, headers=headers)

    assert response.status_code == status
    assert response.json()["error"] == code


def test_concurrent_updates_only_one_wins(api):
    headers = bearer("demo-acme-operator")

    def attempt(i):
        return api.post("/orders/1042/status", json=change(f"race-{i}"), headers=headers)

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = sorted(r.status_code for r in pool.map(attempt, range(8)))

    assert codes == [200] + [409] * 7
    events = api.get("/orders/1042/history", headers=headers).json()["events"]
    assert len(events) == 1


def test_concurrent_retries_record_one_event(api):
    headers = bearer("demo-acme-operator")

    def attempt(_):
        return api.post("/orders/1042/status", json=change("same"), headers=headers)

    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(attempt, range(8)))

    assert [r.status_code for r in responses] == [200] * 8
    assert sum(not r.json()["replayed"] for r in responses) == 1
