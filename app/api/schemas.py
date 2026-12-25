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
