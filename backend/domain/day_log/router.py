from datetime import date

from fastapi import APIRouter, Depends, status

from auth import Principal, get_current_principal
from dependencies import get_day_log_service
from domain.day_log.schema import DayLogRead, WinchHoursResponse, DayLogCreate
from domain.day_log.service import DayLogService

router = APIRouter(prefix="/winch/{winch_id}", tags=["day-log"], dependencies=[Depends(get_current_principal)])


@router.post("/day_log", response_model=DayLogRead, status_code=status.HTTP_201_CREATED)
async def create_day_log(
    winch_id: int,
    payload: DayLogCreate,
    day_logs: DayLogService = Depends(get_day_log_service),
    principal: Principal = Depends(get_current_principal),
):
    return await day_logs.create(principal, winch_id, payload)


@router.get("/day_log", response_model=list[DayLogRead])
async def get_day_log(
    winch_id: int,
    day: date,
    day_logs: DayLogService = Depends(get_day_log_service),
    principal: Principal = Depends(get_current_principal),
):
    return await day_logs.list_for_day(principal, winch_id, day)


@router.get("/hours", response_model=WinchHoursResponse)
async def get_winch_hours(
    winch_id: int,
    day_logs: DayLogService = Depends(get_day_log_service),
    principal: Principal = Depends(get_current_principal),
):
    return WinchHoursResponse(hours=await day_logs.latest_hours(principal, winch_id))
