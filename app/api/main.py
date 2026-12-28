from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.database.session import (
    create_database_engine,
    create_session_factory,
    init_database,
)
from app.providers.openrouter import OpenRouterProvider
from app.providers.search import create_search_provider
from app.services.ai_analysis import AIAnalysisService
from app.services.crm import CrmService
from app.services.fetcher import HttpxFetcher
from app.services.research import ResearchService
from app.services.scoring import LeadScoringService, ScoringWeights


def create_app(
    settings: Settings | None = None,
    fetcher: object | None = None,
    search_provider: object | None = None,
    ai_provider: object | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""

    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    engine = create_database_engine(app_settings.database_url)
    session_factory = create_session_factory(engine)
    openrouter_provider = OpenRouterProvider(app_settings)
    configured_ai_provider = ai_provider or openrouter_provider
    ai_analysis_service = AIAnalysisService(
        session_factory,
        configured_ai_provider,
        app_settings.openrouter_model,
    )
    scoring_service = LeadScoringService(
        session_factory,
        ScoringWeights.from_settings(app_settings),
    )
    crm_service = CrmService(
        session_factory,
        high_potential_threshold=app_settings.high_potential_threshold,
        scoring_service=scoring_service,
    )
    research_service = ResearchService(
        session_factory,
        fetcher or HttpxFetcher(),
        scoring_service,
    )
    configured_search_provider = search_provider or create_search_provider(app_settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        init_database(engine)
        yield

    application = FastAPI(
        title=app_settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.settings = app_settings
    application.state.session_factory = session_factory
    application.state.openrouter_provider = openrouter_provider
    application.state.ai_analysis_service = ai_analysis_service
    application.state.research_service = research_service
    application.state.scoring_service = scoring_service
    application.state.crm_service = crm_service
    application.state.search_provider = configured_search_provider
    application.include_router(router)
    return application


app = create_app()
