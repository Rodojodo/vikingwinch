from datetime import date

from fastapi import APIRouter, Depends

from auth import Principal, get_current_principal
from dependencies import get_winch_service
from domain.winch.schema import (
    WinchRead,
    WinchStatusRead,
    BroughtForwardInfoResponse,
    WinchDayDataResponse,
    ExportDataResponse,
)
from domain.winch.service import WinchService

router = APIRouter(tags=["winches"], dependencies=[Depends(get_current_principal)])


@router.get("/winches/{winch_id}", response_model=WinchRead)
async def get_winch(
    winch_id: int,
    winches: WinchService = Depends(get_winch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await winches.get(principal, winch_id)


@router.get("/squadrons/{squadron_id}/winches", response_model=list[WinchRead])
async def get_winches_for_squadron(
    squadron_id: str,
    winches: WinchService = Depends(get_winch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await winches.list_for_squadron(principal, squadron_id)


@router.get("/squadrons/{squadron_id}/winch_status", response_model=list[WinchStatusRead])
async def get_winch_statuses_for_squadron(
    squadron_id: str,
    day: date,
    winches: WinchService = Depends(get_winch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await winches.statuses_for_squadron(principal, squadron_id, day)


@router.get("/winch/{winch_id}/bf_info", response_model=BroughtForwardInfoResponse)
async def get_bf_info(
    winch_id: int,
    day: date,
    winches: WinchService = Depends(get_winch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await winches.brought_forward(principal, winch_id, day)


@router.get("/winch/{winch_id}/day_data", response_model=WinchDayDataResponse)
async def get_winch_day_data(
    winch_id: int,
    day: date,
    winches: WinchService = Depends(get_winch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await winches.day_data(principal, winch_id, day)


@router.get("/winch/{winch_id}/export_data", response_model=ExportDataResponse)
async def get_export_data(
    winch_id: int,
    squadron_id: str,
    day: date,
    winches: WinchService = Depends(get_winch_service),
    principal: Principal = Depends(get_current_principal),
):
    return await winches.export_data(principal, winch_id, squadron_id, day)
