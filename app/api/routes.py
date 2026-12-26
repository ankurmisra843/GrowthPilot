from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.api.schemas import (
    AppInfoResponse,
    DiscoveryRequest,
    DiscoveryResponse,
    HealthResponse,
    LeadScoreResponse,
    ManualScoreAdjustmentRequest,
    ResearchCreateRequest,
    ResearchCreateResponse,
    ResearchImportError,
    ResearchImportRequest,
    ResearchImportResponse,
    ResearchRecordResponse,
    SearchResultResponse,
)
from app.providers.search import (
    SearchProviderDisabledError,
    SearchProviderError,
)
from app.services.health import check_database
from app.services.research import (
    ResearchNotCompleteError,
    ResearchRecordNotFoundError,
)
from app.services.scoring import (
    ScoreNotAvailableError,
    ScoreRecordNotFoundError,
)
from app.services.url_normalization import InvalidStoreUrlError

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


@router.post("/research", response_model=ResearchCreateResponse)
def create_research(
    request: Request,
    payload: ResearchCreateRequest,
) -> ResearchCreateResponse:
    service = request.app.state.research_service
    try:
        record, duplicate = service.create(payload.url, payload.name)
    except InvalidStoreUrlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if payload.research_now and not duplicate:
        record = service.research(record.id)
    return ResearchCreateResponse(
        record=ResearchRecordResponse.model_validate(record),
        duplicate=duplicate,
    )


@router.get("/research", response_model=list[ResearchRecordResponse])
def list_research(
    request: Request,
    min_score: int | None = Query(default=None, ge=0, le=100),
    qualification_status: Literal["all", "scored", "insufficient_research"] = Query(
        default="all"
    ),
    sort_score: Literal["none", "asc", "desc"] = Query(default="none"),
) -> list[ResearchRecordResponse]:
    records = request.app.state.research_service.list_records(
        min_score=min_score,
        qualification_status=qualification_status,
        sort_score=sort_score,
    )
    return [ResearchRecordResponse.model_validate(record) for record in records]


@router.get("/research/{record_id}", response_model=ResearchRecordResponse)
def get_research(request: Request, record_id: int) -> ResearchRecordResponse:
    try:
        record = request.app.state.research_service.get_record(record_id)
    except ResearchRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ResearchRecordResponse.model_validate(record)


@router.post("/research/{record_id}/run", response_model=ResearchRecordResponse)
def run_research(request: Request, record_id: int) -> ResearchRecordResponse:
    try:
        record = request.app.state.research_service.research(record_id)
    except ResearchRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ResearchRecordResponse.model_validate(record)


@router.post("/research/{record_id}/enrich", response_model=ResearchRecordResponse)
def enrich_research(request: Request, record_id: int) -> ResearchRecordResponse:
    try:
        record = request.app.state.research_service.enrich(record_id)
    except ResearchRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ResearchNotCompleteError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ResearchRecordResponse.model_validate(record)


@router.post(
    "/research/{record_id}/adjust-score",
    response_model=LeadScoreResponse,
)
def adjust_score(
    request: Request,
    record_id: int,
    payload: ManualScoreAdjustmentRequest,
) -> LeadScoreResponse:
    try:
        score = request.app.state.scoring_service.adjust_score(
            record_id,
            payload.adjustment,
            payload.explanation,
        )
    except ScoreRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ScoreNotAvailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return LeadScoreResponse.model_validate(score)


@router.post("/research/import", response_model=ResearchImportResponse)
def import_research(
    request: Request,
    payload: ResearchImportRequest,
) -> ResearchImportResponse:
    prospects = [(item.url, item.name, item.research_now) for item in payload.prospects]
    result = request.app.state.research_service.import_prospects(
        prospects,
    )
    return ResearchImportResponse(
        created=result.created,
        duplicates=result.duplicates,
        failed=result.failed,
        records=[
            ResearchRecordResponse.model_validate(record) for record in result.records
        ],
        errors=[ResearchImportError.model_validate(item) for item in result.errors],
    )


@router.post("/research/discover", response_model=DiscoveryResponse)
def discover_research(
    request: Request,
    payload: DiscoveryRequest,
) -> DiscoveryResponse:
    provider = request.app.state.search_provider
    try:
        results = provider.search(payload.query, payload.limit)
    except SearchProviderDisabledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SearchProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return DiscoveryResponse(
        results=[
            SearchResultResponse(
                url=item.url,
                title=item.title,
                description=item.description,
            )
            for item in results
        ]
    )
