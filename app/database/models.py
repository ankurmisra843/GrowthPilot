from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class ResearchRecord(Base):
    """A prospect and its current research status."""

    __tablename__ = "research_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    canonical_domain: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="discovered")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    profile: Mapped["ResearchProfile | None"] = relationship(
        back_populates="research_record",
        uselist=False,
        cascade="all, delete-orphan",
    )
    evidence: Mapped[list["EvidenceRecord"]] = relationship(
        back_populates="research_record",
        cascade="all, delete-orphan",
    )
    opportunity_indicators: Mapped[list["OpportunityIndicator"]] = relationship(
        back_populates="research_record",
        cascade="all, delete-orphan",
    )
    opportunity_report: Mapped["OpportunityReport | None"] = relationship(
        back_populates="research_record",
        uselist=False,
        cascade="all, delete-orphan",
    )
    lead_score: Mapped["LeadScore | None"] = relationship(
        back_populates="research_record",
        uselist=False,
        cascade="all, delete-orphan",
    )
    history: Mapped[list["ResearchHistory"]] = relationship(
        back_populates="research_record",
        cascade="all, delete-orphan",
    )
    notes: Mapped[list["ProspectNote"]] = relationship(
        back_populates="research_record",
        cascade="all, delete-orphan",
    )
    ai_analysis_cache: Mapped[list["AIAnalysisCache"]] = relationship(
        back_populates="research_record",
        cascade="all, delete-orphan",
    )


class ResearchProfile(Base):
    """Observed facts about a researched ecommerce store."""

    __tablename__ = "research_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"),
        unique=True,
        index=True,
    )
    store_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    website_url: Mapped[str] = mapped_column(String(2048))
    canonical_domain: Mapped[str] = mapped_column(String(255), index=True)
    market: Mapped[str | None] = mapped_column(String(255), nullable=True)
    platform: Mapped[str] = mapped_column(String(64), default="unknown")
    platform_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    product_categories: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
    )
    approximate_catalogue_size: Mapped[int | None] = mapped_column(nullable=True)
    currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    visible_pricing: Mapped[list[dict[str, object]]] = mapped_column(
        JSON,
        default=list,
    )
    shipping_information: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    returns_information: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    contact_page_url: Mapped[str | None] = mapped_column(
        String(2048),
        nullable=True,
    )
    about_page_url: Mapped[str | None] = mapped_column(
        String(2048),
        nullable=True,
    )
    public_email: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
    )
    social_links: Mapped[list[str]] = mapped_column(JSON, default=list)
    blog_presence: Mapped[bool] = mapped_column(default=False)
    research_status: Mapped[str] = mapped_column(String(32), default="pending")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_researched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )

    research_record: Mapped[ResearchRecord] = relationship(back_populates="profile")


class EvidenceRecord(Base):
    """A source-backed observation for one research field."""

    __tablename__ = "research_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"),
        index=True,
    )
    field_name: Mapped[str] = mapped_column(String(64), index=True)
    observed_value: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(String(2048))
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    extraction_method: Mapped[str] = mapped_column(String(64))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)

    research_record: Mapped[ResearchRecord] = relationship(back_populates="evidence")


class OpportunityIndicator(Base):
    """A potential analytics opportunity derived from public evidence."""

    __tablename__ = "opportunity_indicators"

    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"),
        index=True,
    )
    indicator_type: Mapped[str] = mapped_column(String(64), index=True)
    observation: Mapped[str] = mapped_column(Text)
    evidence_url: Mapped[str] = mapped_column(String(2048))
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    confidence: Mapped[float] = mapped_column(Float)
    why_it_matters: Mapped[str] = mapped_column(Text)
    classification: Mapped[str] = mapped_column(String(32), index=True)

    research_record: Mapped[ResearchRecord] = relationship(
        back_populates="opportunity_indicators"
    )


class OpportunityReport(Base):
    """A deterministic opportunity report for one researched store."""

    __tablename__ = "opportunity_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"),
        unique=True,
        index=True,
    )
    summary: Mapped[str] = mapped_column(Text)
    verified_facts: Mapped[list[dict[str, object]]] = mapped_column(JSON)
    reasonable_observations: Mapped[list[dict[str, object]]] = mapped_column(JSON)
    ai_hypotheses: Mapped[list[dict[str, object]]] = mapped_column(JSON)
    unknown_information: Mapped[list[dict[str, object]]] = mapped_column(JSON)
    generated_by: Mapped[str] = mapped_column(String(64))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )

    research_record: Mapped[ResearchRecord] = relationship(
        back_populates="opportunity_report"
    )


class LeadScore(Base):
    """A transparent rule-based qualification score."""

    __tablename__ = "lead_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"),
        unique=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), index=True)
    base_score: Mapped[int] = mapped_column(default=0)
    manual_adjustment: Mapped[int] = mapped_column(default=0)
    final_score: Mapped[int | None] = mapped_column(nullable=True)
    explanation: Mapped[str] = mapped_column(Text)
    manual_adjustment_explanation: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    research_record: Mapped[ResearchRecord] = relationship(back_populates="lead_score")
    components: Mapped[list["ScoreComponent"]] = relationship(
        back_populates="lead_score",
        cascade="all, delete-orphan",
    )


class ScoreComponent(Base):
    """An individual factor contributing to a lead score."""

    __tablename__ = "score_components"

    id: Mapped[int] = mapped_column(primary_key=True)
    lead_score_id: Mapped[int] = mapped_column(
        ForeignKey("lead_scores.id", ondelete="CASCADE"),
        index=True,
    )
    factor: Mapped[str] = mapped_column(String(64), index=True)
    points_awarded: Mapped[int] = mapped_column(default=0)
    max_points: Mapped[int] = mapped_column(default=0)
    qualified: Mapped[bool] = mapped_column(default=False)
    explanation: Mapped[str] = mapped_column(Text)
    evidence_field: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    evidence_url: Mapped[str | None] = mapped_column(
        String(2048),
        nullable=True,
    )

    lead_score: Mapped[LeadScore] = relationship(back_populates="components")


class ResearchHistory(Base):
    """A durable audit entry for research and CRM actions."""

    __tablename__ = "research_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"),
        index=True,
    )
    action: Mapped[str] = mapped_column(String(64), index=True)
    details: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        index=True,
    )

    research_record: Mapped[ResearchRecord] = relationship(back_populates="history")


class ProspectNote(Base):
    """A human-authored prospect note."""

    __tablename__ = "prospect_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"),
        index=True,
    )
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    research_record: Mapped[ResearchRecord] = relationship(back_populates="notes")


class AIAnalysisCache(Base):
    """Cached structured output from an opt-in AI analysis."""

    __tablename__ = "ai_analysis_cache"
    __table_args__ = (
        UniqueConstraint(
            "research_record_id",
            "task",
            "model",
            "input_hash",
            name="uq_ai_analysis_cache_key",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    research_record_id: Mapped[int] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"),
        index=True,
    )
    task: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(128), index=True)
    input_hash: Mapped[str] = mapped_column(String(64), index=True)
    output_json: Mapped[dict[str, object]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    research_record: Mapped[ResearchRecord] = relationship(
        back_populates="ai_analysis_cache"
    )
