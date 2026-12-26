from fastapi import APIRouter, Depends

from auth import Principal, get_current_principal
from dependencies import get_squadron_service
from domain.squadron.schema import SquadronExistsResponse
from domain.squadron.service import SquadronService

router = APIRouter(prefix="/squadrons", tags=["squadrons"], dependencies=[Depends(get_current_principal)])


@router.get("/{squadron_id}/exists", response_model=SquadronExistsResponse)
async def squadron_exists(
    squadron_id: str,
    squadrons: SquadronService = Depends(get_squadron_service),
    principal: Principal = Depends(get_current_principal),
):
    exists = await squadrons.exists(principal, squadron_id)
    return SquadronExistsResponse(id=squadron_id, exists=exists)
