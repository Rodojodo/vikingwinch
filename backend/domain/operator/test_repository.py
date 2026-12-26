from dataclasses import replace

import pytest
from sqlalchemy import select

from domain.operator import entities
from domain.operator.repository import OperatorRepository
from domain.operator.model import Operator

JANE = entities.Operator(service_no="OP-1", name="Jane Smith", squadron_id="A VGS", qualification_level="operator")
NEW_JANE = entities.NewOperator(
    service_no="OP-1", auth_subject="user_1", name="Jane Smith", squadron_id="A VGS", qualification_level="operator",
)


async def saved_operators(db_session) -> list[tuple]:
    """The rows in the database, not the objects this session already holds."""
    return [tuple(row) for row in await db_session.execute(
        select(Operator.service_no, Operator.auth_subject, Operator.name, Operator.squadron_id,
               Operator.qualification_level).order_by(Operator.service_no)
    )]


@pytest.mark.asyncio
async def test_add_saves_the_operator_and_returns_it(db_session):
    assert await OperatorRepository(db_session).add(NEW_JANE) == JANE
    assert await saved_operators(db_session) == [("OP-1", "user_1", "Jane Smith", "A VGS", "operator")]


@pytest.mark.asyncio
async def test_get_finds_an_operator_by_service_number(db_session):
    operators = OperatorRepository(db_session)
    await operators.add(NEW_JANE)

    assert await operators.get("OP-1") == JANE
    assert await operators.get("user_1") is None


@pytest.mark.asyncio
async def test_get_by_auth_subject_finds_an_operator_by_clerk_user(db_session):
    operators = OperatorRepository(db_session)
    await operators.add(NEW_JANE)

    assert await operators.get_by_auth_subject("user_1") == JANE
    assert await operators.get_by_auth_subject("OP-1") is None


@pytest.mark.asyncio
async def test_update_identity_changes_only_that_operators_name_and_squadron(db_session):
    operators = OperatorRepository(db_session)
    await operators.add(NEW_JANE)
    await operators.add(replace(NEW_JANE, service_no="OP-2", auth_subject="user_2"))

    await operators.update_identity("OP-1", name="Jane Jones", squadron_id="B VGS")

    assert await saved_operators(db_session) == [
        ("OP-1", "user_1", "Jane Jones", "B VGS", "operator"),
        ("OP-2", "user_2", "Jane Smith", "A VGS", "operator"),
    ]


@pytest.mark.asyncio
async def test_list_for_squadron_returns_only_that_squadrons_operators(db_session):
    operators = OperatorRepository(db_session)
    await operators.add(NEW_JANE)
    await operators.add(replace(NEW_JANE, service_no="OP-2", auth_subject="user_2"))
    await operators.add(replace(NEW_JANE, service_no="OP-3", auth_subject="user_3", squadron_id="B VGS"))

    listed = await operators.list_for_squadron("A VGS")

    assert sorted(listed, key=lambda operator: operator.service_no) == [JANE, replace(JANE, service_no="OP-2")]
    assert await operators.list_for_squadron("EMPTY VGS") == []
