from fastapi import APIRouter, Depends

from auth import Principal, get_current_principal
from dependencies import get_reset_service
from domain.reset.service import ResetService

router = APIRouter(tags=["development"])


@router.post("/dev/reset-testvgs")
async def reset_testvgs_endpoint(
    reset: ResetService = Depends(get_reset_service),
    principal: Principal = Depends(get_current_principal),
):
    return await reset.reset(principal)
