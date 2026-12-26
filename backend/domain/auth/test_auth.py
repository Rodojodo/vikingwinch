import pytest
from httpx import ASGITransport, AsyncClient

from auth import get_current_principal
from main import app


@pytest.mark.asyncio
async def test_database_backed_route_requires_bearer_token():
    app.dependency_overrides.pop(get_current_principal, None)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get("/squadrons/example/exists")
    assert response.status_code == 401
