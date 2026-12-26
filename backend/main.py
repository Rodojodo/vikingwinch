import os

from fastapi import FastAPI, Request, status, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, InterfaceError
from fastapi.middleware.cors import CORSMiddleware

from core.errors import DomainError, Forbidden, NotFound, RuleViolation, ServiceUnavailable
from database.session import get_db, ping
from domain.day_log.router import router as day_log_router
from domain.launch.router import router as launch_router
from domain.operator.router import router as operator_router
from domain.squadron.router import router as squadron_router
from domain.winch.router import router as winch_router
from domain.reset.router import router as reset_router


async def db_unavailable_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Database temporarily unavailable; retry shortly."},
        headers={"Retry-After": "5"},
    )


DOMAIN_ERROR_STATUS = {
    NotFound: status.HTTP_404_NOT_FOUND,
    Forbidden: status.HTTP_403_FORBIDDEN,
    RuleViolation: status.HTTP_400_BAD_REQUEST,
    ServiceUnavailable: status.HTTP_503_SERVICE_UNAVAILABLE,
}


async def domain_error_handler(request: Request, exc: DomainError):
    return JSONResponse(
        status_code=DOMAIN_ERROR_STATUS[type(exc)],
        content={"detail": str(exc)},
    )


is_production = os.getenv("ENVIRONMENT", "local") == "production"
app = FastAPI(
    title="Winch Log API",
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json",
)

origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
configured_origins = os.getenv("CORS_ALLOWED_ORIGINS")
if configured_origins:
    origins = [origin.strip() for origin in configured_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)


app.add_exception_handler(OperationalError, db_unavailable_handler)
app.add_exception_handler(InterfaceError, db_unavailable_handler)
app.add_exception_handler(DomainError, domain_error_handler)

@app.get("/health", tags=["meta"])
async def health(db=Depends(get_db)):
    await ping(db)
    return {"status": "ok"}

app.include_router(day_log_router)
app.include_router(launch_router)
app.include_router(operator_router)
app.include_router(squadron_router)
app.include_router(winch_router)
app.include_router(reset_router)
