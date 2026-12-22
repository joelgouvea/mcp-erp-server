"""REST API over the same business rules as the MCP server."""

import os

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from erp_mcp.service import (
    DomainError,
    History,
    InvalidTransition,
    Order,
    OrderNotFound,
    OrderNumber,
    OrderService,
    PermissionDenied,
    Reason,
    RequestId,
    RequestIdConflict,
    Status,
    Transitions,
    Unauthenticated,
    UpdateResult,
    Version,
    VersionConflict,
)

HTTP_STATUS = {
    Unauthenticated: 401,
    PermissionDenied: 403,
    OrderNotFound: 404,
    InvalidTransition: 409,
    VersionConflict: 409,
    RequestIdConflict: 409,
}

security = HTTPBearer(auto_error=False)


def bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> str | None:
    return credentials.credentials if credentials else None


class StatusChange(BaseModel):
    new_status: Status
    expected_version: Version
    request_id: RequestId
    reason: Reason | None = None


def create_app(database_url: str | None = None) -> FastAPI:
    app = FastAPI(title="ERP orders (synthetic demo)")

    def service() -> OrderService:
        return OrderService(database_url or os.environ["DATABASE_URL"])

    @app.exception_handler(DomainError)
    def domain_error(_: Request, error: DomainError) -> JSONResponse:
        return JSONResponse(
            {"error": error.code, "message": error.message}, HTTP_STATUS[type(error)]
        )

    @app.get("/orders/{number}")
    def get_order(number: OrderNumber, token=Depends(bearer_token)) -> Order:
        return service().get_order(token, number)

    @app.get("/orders/{number}/transitions")
    def transitions(number: OrderNumber, token=Depends(bearer_token)) -> Transitions:
        return service().allowed_transitions(token, number)

    @app.get("/orders/{number}/history")
    def history(number: OrderNumber, token=Depends(bearer_token)) -> History:
        return service().history(token, number)

    @app.post("/orders/{number}/status")
    def update_status(
        number: OrderNumber, change: StatusChange, token=Depends(bearer_token)
    ) -> UpdateResult:
        return service().update_status(
            token,
            number,
            change.new_status,
            change.expected_version,
            change.request_id,
            change.reason,
        )

    return app


app = create_app()
