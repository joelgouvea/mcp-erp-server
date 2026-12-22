"""Business rules. The MCP server and the REST API are thin layers over this module."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

import psycopg
from pydantic import BaseModel, Field

from erp_mcp import db


class Status(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    PICKING = "picking"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


TRANSITIONS: dict[Status, list[Status]] = {
    Status.DRAFT: [Status.CONFIRMED, Status.CANCELLED],
    Status.CONFIRMED: [Status.PICKING, Status.CANCELLED],
    Status.PICKING: [Status.SHIPPED, Status.CANCELLED],
    Status.SHIPPED: [Status.DELIVERED],
    Status.DELIVERED: [],
    Status.CANCELLED: [],
}

OrderNumber = Annotated[int, Field(ge=1, le=2_147_483_647)]
Version = Annotated[int, Field(ge=1, le=2_147_483_647)]
RequestId = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z0-9_.:-]{1,100}$",
        description="Unique id for this change. Send the same id again when retrying.",
    ),
]
Reason = Annotated[str, Field(max_length=500, pattern=r"^[^\x00]*$")]


class Order(BaseModel):
    number: int
    customer: str
    status: Status
    version: int


class Transitions(BaseModel):
    number: int
    status: Status
    version: int
    allowed: list[Status]


class Event(BaseModel):
    actor: str
    from_status: Status
    to_status: Status
    reason: str | None
    request_id: str
    created_at: datetime


class History(BaseModel):
    number: int
    events: list[Event]


class UpdateResult(BaseModel):
    order: Order
    event: Event
    replayed: bool


class DomainError(Exception):
    code = "error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class Unauthenticated(DomainError):
    code = "unauthenticated"


class PermissionDenied(DomainError):
    code = "permission_denied"


class OrderNotFound(DomainError):
    code = "order_not_found"


class InvalidTransition(DomainError):
    code = "invalid_transition"


class VersionConflict(DomainError):
    code = "version_conflict"


class RequestIdConflict(DomainError):
    code = "request_id_conflict"


EVENT_QUERY = """
    SELECT u.username AS actor, e.actor_id, e.order_number, e.expected_version,
           e.from_status, e.to_status, e.reason, e.request_id, e.created_at
    FROM order_events e JOIN users u ON u.id = e.actor_id
    WHERE e.company_id = %s
"""


def _authenticate(conn, token: str | None) -> dict:
    user = None
    if token:
        user = conn.execute(
            "SELECT id, company_id, username, role FROM users WHERE token_hash = %s",
            (db.token_hash(token),),
        ).fetchone()
    if user is None:
        raise Unauthenticated("Missing or unknown token.")
    return user


def _order(conn, user: dict, number: int, *, lock: bool = False) -> Order:
    # Filtering by company makes another tenant's order indistinguishable from a missing one.
    query = (
        "SELECT number, customer, status, version FROM orders WHERE company_id = %s AND number = %s"
    )
    row = conn.execute(
        query + (" FOR UPDATE" if lock else ""), (user["company_id"], number)
    ).fetchone()
    if row is None:
        raise OrderNotFound(f"Order {number} was not found.")
    return Order(**row)


class OrderService:
    def __init__(self, database_url: str):
        self.database_url = database_url

    def get_order(self, token: str | None, number: int) -> Order:
        with db.connect(self.database_url) as conn:
            return _order(conn, _authenticate(conn, token), number)

    def allowed_transitions(self, token: str | None, number: int) -> Transitions:
        order = self.get_order(token, number)
        return Transitions(
            number=order.number,
            status=order.status,
            version=order.version,
            allowed=TRANSITIONS[order.status],
        )

    def history(self, token: str | None, number: int) -> History:
        with db.connect(self.database_url) as conn:
            user = _authenticate(conn, token)
            _order(conn, user, number)
            rows = conn.execute(
                EVENT_QUERY + " AND e.order_number = %s ORDER BY e.id",
                (user["company_id"], number),
            ).fetchall()
            return History(number=number, events=[Event(**row) for row in rows])

    def update_status(
        self,
        token: str | None,
        number: int,
        new_status: Status,
        expected_version: int,
        request_id: str,
        reason: str | None = None,
    ) -> UpdateResult:
        try:
            # One transaction: the status change and its event are saved together or not at all.
            with db.connect(self.database_url) as conn:
                user = _authenticate(conn, token)
                if user["role"] != "operator":
                    raise PermissionDenied("This user can read orders but not change them.")
                # The row lock serializes writers, so concurrent retries see each other.
                order = _order(conn, user, number, lock=True)
                find = EVENT_QUERY + " AND e.request_id = %s"
                key = (user["company_id"], request_id)

                previous = conn.execute(find, key).fetchone()
                if previous:
                    same_change = (
                        previous["actor_id"],
                        previous["order_number"],
                        previous["to_status"],
                        previous["expected_version"],
                    ) == (user["id"], number, new_status, expected_version)
                    if not same_change:
                        raise RequestIdConflict("This request_id was used for another change.")
                    return UpdateResult(order=order, event=Event(**previous), replayed=True)

                if order.version != expected_version:
                    raise VersionConflict(
                        f"Order is at version {order.version}, not {expected_version}. "
                        "Read it again before retrying."
                    )
                if new_status not in TRANSITIONS[order.status]:
                    raise InvalidTransition(f"Cannot move from {order.status} to {new_status}.")

                updated = conn.execute(
                    "UPDATE orders SET status = %s, version = version + 1 "
                    "WHERE company_id = %s AND number = %s "
                    "RETURNING number, customer, status, version",
                    (new_status, user["company_id"], number),
                ).fetchone()
                conn.execute(
                    "INSERT INTO order_events (company_id, order_number, actor_id, request_id, "
                    "from_status, to_status, expected_version, reason) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        user["company_id"],
                        number,
                        user["id"],
                        request_id,
                        order.status,
                        new_status,
                        expected_version,
                        reason,
                    ),
                )
                event = conn.execute(find, key).fetchone()
                return UpdateResult(order=Order(**updated), event=Event(**event), replayed=False)
        except psycopg.errors.UniqueViolation:
            # Two different orders raced for the same request_id.
            raise RequestIdConflict("This request_id was used for another change.") from None
