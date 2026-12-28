from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from app.api.schemas import (
    AIAnalysisResponse,
    AppInfoResponse,
    DashboardSummaryResponse,
    DiscoveryRequest,
    DiscoveryResponse,
    HealthResponse,
    LeadScoreResponse,
    ManualScoreAdjustmentRequest,
    ProspectNoteRequest,
    ProspectNoteResponse,
    ProspectProfileUpdateRequest,
    ResearchCreateRequest,
    ResearchCreateResponse,
    ResearchHistoryResponse,
    ResearchImportError,
    ResearchImportRequest,
    ResearchImportResponse,
    ResearchRecordResponse,
    SearchResultResponse,
)
from app.providers.openrouter import (
    OpenRouterDisabledError,
    OpenRouterRateLimitError,
    OpenRouterUnavailableError,
)
from app.providers.search import (
    SearchProviderDisabledError,
    SearchProviderError,
)
from app.services.ai_analysis import (
    AIAnalysisIncompleteError,
    AIAnalysisRecordNotFoundError,
    AIAnalysisValidationError,
)
from app.services.crm import CrmRecordNotFoundError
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
    search: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    country: str | None = Query(default=None),
    category: str | None = Query(default=None),
    research_status: Literal["all", "pending", "complete", "failed"] = Query(
        default="all"
    ),
    sort_date: Literal[
        "discovery_desc",
        "discovery_asc",
        "research_desc",
        "research_asc",
    ] = Query(default="discovery_desc"),
) -> list[ResearchRecordResponse]:
    records = request.app.state.research_service.list_records(
        min_score=min_score,
        qualification_status=qualification_status,
        sort_score=sort_score,
        search=search,
        platform=platform,
        country=country,
        category=category,
        research_status=research_status,
        sort_date=sort_date,
    )
    return [ResearchRecordResponse.model_validate(record) for record in records]


@router.get("/crm/summary", response_model=DashboardSummaryResponse)
def crm_summary(request: Request) -> DashboardSummaryResponse:
    summary = request.app.state.crm_service.summary()
    return DashboardSummaryResponse(
        total_stores=summary.total_stores,
        stores_researched=summary.stores_researched,
        shopify_stores=summary.shopify_stores,
        woocommerce_stores=summary.woocommerce_stores,
        other_platforms=summary.other_platforms,
        high_potential_prospects=summary.high_potential_prospects,
        research_failures=summary.research_failures,
        pending_research=summary.pending_research,
        average_qualification_score=summary.average_qualification_score,
    )


@router.get("/research/export")
def export_research(request: Request) -> Response:
    records = request.app.state.research_service.list_records()
    csv_data = request.app.state.crm_service.export_csv(records)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="growthpilot-prospects.csv"'
        },
    )


@router.get("/research/{record_id}", response_model=ResearchRecordResponse)
def get_research(request: Request, record_id: int) -> ResearchRecordResponse:
    try:
        record = request.app.state.research_service.get_record(record_id)
    except ResearchRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ResearchRecordResponse.model_validate(record)


@router.patch("/research/{record_id}", response_model=ResearchRecordResponse)
def update_research(
    request: Request,
    record_id: int,
    payload: ProspectProfileUpdateRequest,
) -> ResearchRecordResponse:
    try:
        record = request.app.state.crm_service.update_profile(
            record_id,
            payload.model_dump(exclude_unset=True),
        )
    except CrmRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ResearchRecordResponse.model_validate(record)


@router.delete("/research/{record_id}", status_code=204)
def delete_research(request: Request, record_id: int) -> Response:
    try:
        request.app.state.crm_service.delete_record(record_id)
    except CrmRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


@router.get(
    "/research/{record_id}/history",
    response_model=list[ResearchHistoryResponse],
)
def get_research_history(
    request: Request,
    record_id: int,
) -> list[ResearchHistoryResponse]:
    try:
        history = request.app.state.crm_service.history(record_id)
    except CrmRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [ResearchHistoryResponse.model_validate(item) for item in history]


@router.get(
    "/research/{record_id}/notes",
    response_model=list[ProspectNoteResponse],
)
def get_research_notes(
    request: Request,
    record_id: int,
) -> list[ProspectNoteResponse]:
    try:
        notes = request.app.state.crm_service.list_notes(record_id)
    except CrmRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [ProspectNoteResponse.model_validate(item) for item in notes]


@router.post(
    "/research/{record_id}/notes",
    response_model=ProspectNoteResponse,
)
def add_research_note(
    request: Request,
    record_id: int,
    payload: ProspectNoteRequest,
) -> ProspectNoteResponse:
    try:
        note = request.app.state.crm_service.add_note(record_id, payload.note)
    except CrmRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ProspectNoteResponse.model_validate(note)


@router.patch(
    "/research/notes/{note_id}",
    response_model=ProspectNoteResponse,
)
def update_research_note(
    request: Request,
    note_id: int,
    payload: ProspectNoteRequest,
) -> ProspectNoteResponse:
    try:
        note = request.app.state.crm_service.update_note(note_id, payload.note)
    except CrmRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ProspectNoteResponse.model_validate(note)


@router.delete("/research/notes/{note_id}", status_code=204)
def delete_research_note(request: Request, note_id: int) -> Response:
    try:
        request.app.state.crm_service.delete_note(note_id)
    except CrmRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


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
    "/research/{record_id}/ai-analysis",
    response_model=AIAnalysisResponse,
)
def run_ai_analysis(
    request: Request,
    record_id: int,
    force_refresh: bool = Query(default=False),
) -> AIAnalysisResponse:
    try:
        result = request.app.state.ai_analysis_service.analyze(
            record_id,
            force_refresh=force_refresh,
        )
    except AIAnalysisRecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AIAnalysisIncompleteError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OpenRouterDisabledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OpenRouterRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except (OpenRouterUnavailableError, AIAnalysisValidationError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    output = result.cache.output_json
    return AIAnalysisResponse(
        record_id=result.cache.research_record_id,
        task=result.cache.task,
        model=result.cache.model,
        research_summary=output["research_summary"],
        analytics_opportunity_analysis=output["analytics_opportunity_analysis"],
        research_report=output["research_report"],
        hypotheses=output["hypotheses"],
        unknown_information=output["unknown_information"],
        cached=result.cached,
        created_at=result.cache.created_at,
        updated_at=result.cache.updated_at,
    )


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
