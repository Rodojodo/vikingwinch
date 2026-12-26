import pytest
from domain.squadron.repository import SquadronRepository
from domain.squadron.model import Squadron



@pytest.mark.asyncio
async def test_get_squadron_from_sn_hit(db_session):
    # Arrange: Seed test database
    mock_squadron = Squadron(
        id="123 VGS"
    )
    db_session.add(mock_squadron)
    await db_session.commit()
    # Act
    result = await SquadronRepository(db_session).exists("123 VGS")
    # Assert
    assert result



@pytest.mark.asyncio
async def test_get_squadron_from_sn_miss(db_session):
    result = await SquadronRepository(db_session).exists("123 VGS")
    assert not result
