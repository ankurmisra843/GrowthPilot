from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.schemas import AppInfoResponse, HealthResponse
from app.services.health import check_database

router = APIRouter()


@router.get("/", response_model=AppInfoResponse)
def root(request: Request) -> AppInfoResponse:
    settings = request.app.state.settings
    return AppInfoResponse(name=settings.app_name, environment=settings.app_env)


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse | JSONResponse:
    database_connected = check_database(request.app.state.session_factory)
    ai_enabled = request.app.state.openrouter_provider.enabled

    if not database_connected:
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "database": "unavailable",
                "ai_enabled": ai_enabled,
            },
        )

    return HealthResponse(
        status="ok",
        database="connected",
        ai_enabled=ai_enabled,
    )
