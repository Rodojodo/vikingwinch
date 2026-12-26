import inspect
import os
from unittest.mock import create_autospec

import pytest
import pytest_asyncio

# Inject dummy environment variables for CI/CD before app imports
os.environ.setdefault("DB_USER", "test_user")
os.environ.setdefault("DB_PASSWORD", "test_pass")
os.environ.setdefault("DB_NAME", "test_db")
os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_PORT", "3306")
os.environ.setdefault("ENVIRONMENT", "test")

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from database.session import get_db
from auth import Principal, get_current_principal
from database.base import Base
from database.transaction import TransactionRunner
from dependencies import get_transaction_runner
from domain.repositories import Repos
from main import app

# 1. Define the transient in-memory SQLite engine
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"
test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestingSessionLocal = async_sessionmaker(
    bind=test_engine, class_=AsyncSession, expire_on_commit=False
)

# 2. Database schema lifecycle management, only for tests that ask for db_session
@pytest_asyncio.fixture
async def setup_test_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

# 3. Session yielding fixture
@pytest_asyncio.fixture
async def db_session(setup_test_db) -> AsyncSession:
    async with TestingSessionLocal() as session:
        yield session

# 4. FastAPI Dependency Override. Like the real get_db, each request gets its own session.
async def get_test_db():
    async with TestingSessionLocal() as session:
        yield session

@pytest.fixture(autouse=True)
def override_dependency():
    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_transaction_runner] = lambda: TransactionRunner(TestingSessionLocal, Repos)
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        subject="test-subject",
        squadron_id="123 VGS",
        operator_sn="test-operator",
        bypass_authorization=True,
    )
    yield
    app.dependency_overrides.clear()

# 5. For service tests, which use no database
@pytest.fixture
def repos():
    """Repos of mocks that accept only the real methods and arguments, and find nothing by default."""
    repos = Repos(session=None)
    for name, repository in vars(repos).items():
        mock = create_autospec(repository, instance=True)
        for method, _ in inspect.getmembers(type(repository), inspect.iscoroutinefunction):
            getattr(mock, method).return_value = [] if method.startswith("list_") else None
        setattr(repos, name, mock)
    return repos


class FakeTransactionRunner:
    """Runs functions against the mocks. Set times to 2 to act like a database that retries."""

    def __init__(self, repos):
        self.repos = repos
        self.times = 1

    async def run(self, fn):
        for _ in range(self.times):
            result = await fn(self.repos)
        return result


@pytest.fixture
def tx(repos):
    return FakeTransactionRunner(repos)
