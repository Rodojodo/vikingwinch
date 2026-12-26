"""How the API answers when a service raises a domain error."""
import httpx
import pytest
from fastapi import Depends, FastAPI

from core.errors import DomainError, Forbidden, NotFound, RuleViolation, ServiceUnavailable
from main import app as real_app


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/route", "/dependency"])
@pytest.mark.parametrize("error, status", [
    (NotFound, 404),
    (Forbidden, 403),
    (RuleViolation, 400),
    (ServiceUnavailable, 503),
])
async def test_domain_error_becomes_its_status_and_message(error, status, path):
    async def fail():
        raise error("Winch not found")

    app = FastAPI(exception_handlers=real_app.exception_handlers)
    app.get("/route")(fail)
    app.get("/dependency", dependencies=[Depends(fail)])(lambda: None)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(path)

    assert (response.status_code, response.json()) == (status, {"detail": "Winch not found"})
    # Only a database outage tells the caller when to retry.
    assert "retry-after" not in response.headers


def test_domain_errors_are_not_value_errors():
    # Routers that have not moved to services yet turn every ValueError into a 404.
    assert not issubclass(DomainError, ValueError)
