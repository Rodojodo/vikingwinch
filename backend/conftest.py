import pytest
import pytest_asyncio
import os
from datetime import datetime, timezone

# Inject dummy environment variables for CI/CD before app imports
os.environ.setdefault("DB_USER", "test_user")
os.environ.setdefault("DB_PASSWORD", "test_pass")
os.environ.setdefault("DB_NAME", "test_db")
os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_PORT", "3306")
os.environ.setdefault("ENVIRONMENT", "test")

from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from database.session import get_db
from auth import Principal, get_current_principal
from database.base import Base
from domain.day_log.model import Day_Log
from domain.launch.model import Launch
from domain.operator.model import Operator
from domain.squadron.model import Squadron
from domain.winch.model import Winch
from main import app

# 1. Define the transient in-memory SQLite engine
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"
test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestingSessionLocal = async_sessionmaker(
    bind=test_engine, class_=AsyncSession, expire_on_commit=False
)


# SQLite ignores foreign keys unless asked, so without this an orphan insert
# could never fail in the test suite (test-plan §4, SR-003). MySQL enforces them.
@event.listens_for(test_engine.sync_engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# 2. Database schema lifecycle management
@pytest_asyncio.fixture(autouse=True)
async def setup_test_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

# 3. Session yielding fixture
@pytest_asyncio.fixture
async def db_session() -> AsyncSession:
    async with TestingSessionLocal() as session:
        yield session

# 4. FastAPI Dependency Override
@pytest.fixture(autouse=True)
def override_dependency(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        provider="test",
        mode="individual_operator",
        subject="test-subject",
        squadron_id="123 VGS",
        operator_sn="test-operator",
    )
    yield
    app.dependency_overrides.clear()


# 5. Principal factory (test-plan §3, FR-024 and FR-027)
@pytest.fixture
def as_principal():
    """Make the API see the given operator as the authenticated principal.

    Uses a real provider name ("clerk"), so the authorize_* checks run in full
    instead of returning early for the default "test" principal (auth.py:217,
    234, 244).
    """

    def _as(operator_sn: str, squadron_id: str, provider: str = "clerk") -> Principal:
        principal = Principal(
            provider=provider,
            mode="individual_operator",
            subject=f"{provider}|{operator_sn}",
            squadron_id=squadron_id,
            operator_sn=operator_sn,
        )
        app.dependency_overrides[get_current_principal] = lambda: principal
        return principal

    return _as


# 6. Seed helpers: build parent rows so FK-enforced inserts succeed
class Seeder:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def squadron(self, squadron_id: str) -> Squadron:
        row = Squadron(id=squadron_id)
        self.session.add(row)
        await self.session.flush()
        return row

    async def winch(self, winch_id: int, squadron_id: str, registration: str | None = None) -> Winch:
        row = Winch(id=winch_id, registration=registration or f"Winch {winch_id}", squadron_id=squadron_id)
        self.session.add(row)
        await self.session.flush()
        return row

    async def operator(
        self,
        service_no: str,
        squadron_id: str,
        name: str | None = None,
        auth_subject: str | None = None,
    ) -> Operator:
        row = Operator(
            service_no=service_no,
            auth_provider="clerk",
            auth_subject=auth_subject or f"clerk|{service_no}",
            name=name or f"Operator {service_no}",
            squadron_id=squadron_id,
            qualification_level="operator",
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def day_log(
        self,
        log_type: str,
        winch_id: int,
        squadron_id: str,
        operator_sn: str,
        timestamp: datetime | None = None,
        hours: float | None = None,
    ) -> Day_Log:
        row = Day_Log(
            type=log_type,
            winch_id=winch_id,
            squadron_id=squadron_id,
            operator_sn=operator_sn,
            timestamp=timestamp or datetime.now(timezone.utc),
            hours=hours,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def launch(
        self,
        launch_id: int,
        winch_id: int,
        squadron_id: str,
        operator_sn: str,
        drum: str = "left",
        launch_number: int | None = 1,
        remarks: str | None = None,
    ) -> Launch:
        row = Launch(
            launch_id=launch_id,
            winch_id=winch_id,
            squadron_id=squadron_id,
            operator_sn=operator_sn,
            drum=drum,
            launch_number=launch_number,
            timestamp=datetime.now(timezone.utc),
            remarks=remarks,
        )
        self.session.add(row)
        await self.session.flush()
        return row


@pytest.fixture
def seed(db_session) -> Seeder:
    return Seeder(db_session)
