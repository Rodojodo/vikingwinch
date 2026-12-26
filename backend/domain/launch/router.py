from datetime import date

from fastapi import APIRouter, Depends, status

from auth import Principal, get_current_principal
from dependencies import get_launch_service
from domain.launch.schema import (
    LaunchCreate,
    LaunchRead,
    RemarkCreate,
    RepairCreate,
    LaunchCorrectionCreate,
)
from domain.launch.service import LaunchService

router = APIRouter(prefix="/launches", tags=["launches"], dependencies=[Depends(get_current_principal)])


@router.post("", response_model=LaunchRead, status_code=status.HTTP_201_CREATED)
async def create_launch(
    payload: LaunchCreate,
    launches: LaunchService = Depends(get_launch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await launches.create_launch(principal, payload)


@router.post("/corrections", response_model=list[LaunchRead], status_code=status.HTTP_201_CREATED)
async def create_launch_correction(
    payload: LaunchCorrectionCreate,
    launches: LaunchService = Depends(get_launch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await launches.create_corrections(principal, payload)


@router.delete("/{launch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_launch(
    launch_id: int,
    launches: LaunchService = Depends(get_launch_service),
    principal: Principal = Depends(get_current_principal),
):
    await launches.delete(principal, launch_id)


@router.post("/remarks", response_model=LaunchRead)
async def add_remark(
    payload: RemarkCreate,
    launches: LaunchService = Depends(get_launch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await launches.add_remark(principal, payload)


@router.post("/repairs", response_model=LaunchRead)
async def add_repair(
    payload: RepairCreate,
    launches: LaunchService = Depends(get_launch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await launches.add_repair(principal, payload)


@router.get("", response_model=list[LaunchRead])
async def get_launches(
    winch_id: int,
    day: date,
    launches: LaunchService = Depends(get_launch_service),
    principal: Principal = Depends(get_current_principal),
):
    """All launches for a winch on a given date (?winch_id=N&day=YYYY-MM-DD)."""
    return await launches.list_for_day(principal, winch_id, day)
