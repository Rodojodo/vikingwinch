"""Builds the services for FastAPI. Tests override get_transaction_runner."""
from fastapi import Depends

from database.session import SessionLocal
from database.transaction import TransactionRunner
from domain.day_log.service import DayLogService
from domain.launch.service import LaunchService
from domain.operator.identity import fetch_clerk_operator
from domain.operator.service import OperatorService
from domain.repositories import Repos
from domain.reset.service import ResetService
from domain.squadron.service import SquadronService
from domain.winch.service import WinchService


def get_transaction_runner() -> TransactionRunner[Repos]:
    return TransactionRunner(SessionLocal, Repos)


def get_operator_service(tx: TransactionRunner[Repos] = Depends(get_transaction_runner)) -> OperatorService:
    return OperatorService(tx, fetch_clerk_operator)


def get_squadron_service(tx: TransactionRunner[Repos] = Depends(get_transaction_runner)) -> SquadronService:
    return SquadronService(tx)


def get_winch_service(tx: TransactionRunner[Repos] = Depends(get_transaction_runner)) -> WinchService:
    return WinchService(tx)


def get_day_log_service(tx: TransactionRunner[Repos] = Depends(get_transaction_runner)) -> DayLogService:
    return DayLogService(tx)


def get_launch_service(tx: TransactionRunner[Repos] = Depends(get_transaction_runner)) -> LaunchService:
    return LaunchService(tx)


def get_reset_service(tx: TransactionRunner[Repos] = Depends(get_transaction_runner)) -> ResetService:
    return ResetService(tx)
