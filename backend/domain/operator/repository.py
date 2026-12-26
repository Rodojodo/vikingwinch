from dataclasses import asdict

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from domain.operator import model
from domain.operator.entities import NewOperator, Operator
from domain.squadron.repository import squadron_exists


class OperatorRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def get(self, service_no: str) -> Operator | None:
        row = await self._session.scalar(select(model.Operator).where(model.Operator.service_no == service_no))
        return row and row.to_entity(Operator)

    async def get_by_auth_subject(self, subject: str) -> Operator | None:
        row = await self._session.scalar(select(model.Operator).where(model.Operator.auth_subject == subject))
        return row and row.to_entity(Operator)

    async def list_for_squadron(self, squadron_id: str) -> list[Operator]:
        rows = await self._session.scalars(select(model.Operator).where(model.Operator.squadron_id == squadron_id))
        return [row.to_entity(Operator) for row in rows]

    async def add(self, operator: NewOperator) -> Operator:
        row = model.Operator(**asdict(operator))
        self._session.add(row)
        await self._session.flush()
        return row.to_entity(Operator)

    async def update_identity(self, service_no: str, *, name: str, squadron_id: str) -> None:
        await self._session.execute(
            update(model.Operator)
            .where(model.Operator.service_no == service_no)
            .values(name=name, squadron_id=squadron_id)
        )


async def get_operators_from_sqn(db: AsyncSession, squadron: str):
    valid_squadron = await squadron_exists(db, squadron)
    if valid_squadron is False:
        raise ValueError("Squadron not found")
    stmt = select(model.Operator).where(model.Operator.squadron_id == squadron)
    result = await db.execute(stmt)
    operators = result.scalars().all()
    if len(operators) == 0:
        raise ValueError("Operators not found")
    return operators
