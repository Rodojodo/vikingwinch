from fastapi import APIRouter, Depends

from auth import Principal, get_current_principal
from dependencies import get_operator_service
from domain.operator.schema import OperatorRead
from domain.operator.service import OperatorService

router = APIRouter(tags=["operators"], dependencies=[Depends(get_current_principal)])


@router.get("/operators/me", response_model=OperatorRead)
async def get_current_operator(
    operators: OperatorService = Depends(get_operator_service),
    principal: Principal = Depends(get_current_principal),
):
    return await operators.get_me(principal)


@router.get("/operators/{service_no}", response_model=OperatorRead)
async def get_operator(
    service_no: str,
    operators: OperatorService = Depends(get_operator_service),
    principal: Principal = Depends(get_current_principal),
):
    return await operators.get(principal, service_no)


@router.get("/squadrons/{squadron_id}/operators", response_model=list[OperatorRead])
async def get_operators_for_squadron(
    squadron_id: str,
    operators: OperatorService = Depends(get_operator_service),
    principal: Principal = Depends(get_current_principal),
):
    return await operators.list_for_squadron(principal, squadron_id)
