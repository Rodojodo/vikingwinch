import pytest
from sqlalchemy.exc import IntegrityError

from domain.operator.model import Operator
from domain.squadron.model import Squadron


def test_operator_has_no_provider_columns():
    assert {"auth_provider", "auth_tenant_id"}.isdisjoint(Operator.__table__.columns.keys())


@pytest.mark.asyncio
async def test_auth_subject_is_unique(db_session):
    db_session.add(Squadron(id="123 VGS"))
    db_session.add_all([
        Operator(service_no="SGT-2005", auth_subject="user_dup", name="A",
                 squadron_id="123 VGS", qualification_level="operator"),
        Operator(service_no="OFF-1001", auth_subject="user_dup", name="B",
                 squadron_id="123 VGS", qualification_level="operator"),
    ])

    with pytest.raises(IntegrityError):
        await db_session.commit()
