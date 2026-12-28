from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AppInfoResponse(BaseModel):
    name: str
    environment: str


class HealthResponse(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["connected", "unavailable"]
    ai_enabled: bool


class ResearchCreateRequest(BaseModel):
    url: str
    name: str | None = None
    research_now: bool = True


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    field_name: str
    observed_value: str
    source_url: str
    observed_at: datetime
    extraction_method: str
    confidence: float


class OpportunityIndicatorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    indicator_type: str
    observation: str
    evidence_url: str
    observed_at: datetime
    confidence: float
    why_it_matters: str
    classification: Literal[
        "verified_fact",
        "reasonable_observation",
        "ai_hypothesis",
        "unknown",
    ]


class OpportunityReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    summary: str
    verified_facts: list[dict[str, object]]
    reasonable_observations: list[dict[str, object]]
    ai_hypotheses: list[dict[str, object]]
    unknown_information: list[dict[str, object]]
    generated_by: str
    generated_at: datetime


class ResearchProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    store_name: str | None
    website_url: str
    canonical_domain: str
    market: str | None
    platform: str
    platform_confidence: float
    product_categories: list[str]
    approximate_catalogue_size: int | None
    currency: str | None
    visible_pricing: list[dict[str, object]]
    shipping_information: str | None
    returns_information: str | None
    contact_page_url: str | None
    about_page_url: str | None
    public_email: str | None
    social_links: list[str]
    blog_presence: bool
    research_status: str
    error_message: str | None
    last_researched_at: datetime


class ScoreComponentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    factor: str
    points_awarded: int
    max_points: int
    qualified: bool
    explanation: str
    evidence_field: str | None
    evidence_url: str | None


class LeadScoreResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: Literal["scored", "insufficient_research"]
    base_score: int
    manual_adjustment: int
    final_score: int | None
    explanation: str
    manual_adjustment_explanation: str | None
    calculated_at: datetime
    updated_at: datetime
    components: list[ScoreComponentResponse] = Field(default_factory=list)


class ResearchHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    details: str
    occurred_at: datetime


class ProspectNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    note: str
    created_at: datetime
    updated_at: datetime


class ResearchRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    canonical_domain: str
    name: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    profile: ResearchProfileResponse | None = None
    evidence: list[EvidenceResponse] = Field(default_factory=list)
    opportunity_indicators: list[OpportunityIndicatorResponse] = Field(
        default_factory=list
    )
    opportunity_report: OpportunityReportResponse | None = None
    lead_score: LeadScoreResponse | None = None
    history: list[ResearchHistoryResponse] = Field(default_factory=list)
    notes: list[ProspectNoteResponse] = Field(default_factory=list)


class ResearchCreateResponse(BaseModel):
    record: ResearchRecordResponse
    duplicate: bool


class ResearchImportRequest(BaseModel):
    prospects: list[ResearchCreateRequest]


class ResearchImportError(BaseModel):
    url: str
    error: str


class ResearchImportResponse(BaseModel):
    created: int
    duplicates: int
    failed: int
    records: list[ResearchRecordResponse]
    errors: list[ResearchImportError]


class DiscoveryRequest(BaseModel):
    query: str = Field(min_length=1)
    limit: int = Field(default=5, ge=1, le=10)


class SearchResultResponse(BaseModel):
    url: str
    title: str
    description: str


class DiscoveryResponse(BaseModel):
    results: list[SearchResultResponse]


class ManualScoreAdjustmentRequest(BaseModel):
    adjustment: int = Field(ge=-100, le=100)
    explanation: str = Field(min_length=5)


class ProspectProfileUpdateRequest(BaseModel):
    store_name: str | None = None
    market: str | None = None
    platform: str | None = None
    product_categories: list[str] | None = None
    approximate_catalogue_size: int | None = Field(default=None, ge=0)
    currency: str | None = None
    shipping_information: str | None = None
    returns_information: str | None = None
    contact_page_url: str | None = None
    about_page_url: str | None = None
    public_email: str | None = None
    social_links: list[str] | None = None


class ProspectNoteRequest(BaseModel):
    note: str = Field(min_length=1)


class DashboardSummaryResponse(BaseModel):
    total_stores: int
    stores_researched: int
    shopify_stores: int
    woocommerce_stores: int
    other_platforms: int
    high_potential_prospects: int
    research_failures: int
    pending_research: int
    average_qualification_score: float | None


class AIHypothesisResponse(BaseModel):
    hypothesis: str
    rationale: str
    evidence_urls: list[str]
    confidence: float


class AIAnalysisResponse(BaseModel):
    record_id: int
    task: str
    model: str
    research_summary: str
    analytics_opportunity_analysis: str
    research_report: str
    hypotheses: list[AIHypothesisResponse]
    unknown_information: list[str]
    cached: bool
    created_at: datetime
    updated_at: datetime
