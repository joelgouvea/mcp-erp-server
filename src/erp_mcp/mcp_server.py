"""MCP server (stdio). The caller's identity comes from the environment, never from the model."""

import os
from collections.abc import Callable

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from erp_mcp.service import (
    DomainError,
    History,
    Order,
    OrderNumber,
    OrderService,
    Reason,
    RequestId,
    Status,
    Transitions,
    UpdateResult,
    Version,
)

INSTRUCTIONS = """Work on the orders of one company.
Before changing a status, call list_allowed_transitions and use the version it returns.
Create one request_id per intended change and reuse it only to retry that same change."""

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False
)


def build_server(database_url: str, token: str | None) -> MCPServer:
    server = MCPServer("erp-orders", instructions=INSTRUCTIONS)
    service = OrderService(database_url)

    def run(operation: Callable, *args):
        # Only domain errors reach the model; anything else stays generic.
        try:
            return operation(token, *args)
        except DomainError as error:
            raise ToolError(f"{error.code}: {error.message}") from None

    @server.tool(annotations=READ)
    def get_order(order_number: OrderNumber) -> Order:
        """Get an order's customer, status and version."""
        return run(service.get_order, order_number)

    @server.tool(annotations=READ)
    def list_allowed_transitions(order_number: OrderNumber) -> Transitions:
        """List the statuses this order can move to now."""
        return run(service.allowed_transitions, order_number)

    @server.tool(annotations=READ)
    def get_order_history(order_number: OrderNumber) -> History:
        """Get who changed the order, from what to what, and when."""
        return run(service.history, order_number)

    @server.tool(annotations=WRITE)
    def update_order_status(
        order_number: OrderNumber,
        new_status: Status,
        expected_version: Version,
        request_id: RequestId,
        reason: Reason | None = None,
    ) -> UpdateResult:
        """Change an order's status. Requires the operator role."""
        return run(
            service.update_status, order_number, new_status, expected_version, request_id, reason
        )

    return server


def main() -> None:
    build_server(os.environ["DATABASE_URL"], os.environ.get("ERP_TOKEN")).run("stdio")


if __name__ == "__main__":
    main()
