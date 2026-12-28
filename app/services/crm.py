import csv
import io
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.database.models import (
    LeadScore,
    ProspectNote,
    ResearchHistory,
    ResearchProfile,
    ResearchRecord,
)
from app.services.scoring import LeadScoringService


class CrmRecordNotFoundError(LookupError):
    """Raised when a CRM record does not exist."""


@dataclass(frozen=True)
class DashboardSummary:
    total_stores: int
    stores_researched: int
    shopify_stores: int
    woocommerce_stores: int
    other_platforms: int
    high_potential_prospects: int
    research_failures: int
    pending_research: int
    average_qualification_score: float | None


class CrmService:
    """Manage CRM profile edits, notes, history, summary, and export."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        high_potential_threshold: int = 70,
        scoring_service: LeadScoringService | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.high_potential_threshold = high_potential_threshold
        self.scoring_service = scoring_service

    def summary(self) -> DashboardSummary:
        with self.session_factory() as session:
            records = session.scalars(
                select(ResearchRecord).options(
                    selectinload(ResearchRecord.profile),
                    selectinload(ResearchRecord.lead_score),
                )
            ).all()

        researched = [record for record in records if record.status == "complete"]
        scores = [
            record.lead_score.final_score
            for record in records
            if record.lead_score is not None
            and record.lead_score.status == "scored"
            and record.lead_score.final_score is not None
        ]
        platforms = [
            record.profile.platform
            for record in researched
            if record.profile is not None
        ]
        return DashboardSummary(
            total_stores=len(records),
            stores_researched=len(researched),
            shopify_stores=platforms.count("Shopify"),
            woocommerce_stores=platforms.count("WooCommerce"),
            other_platforms=sum(
                platform not in {"Shopify", "WooCommerce", "unknown"}
                for platform in platforms
            ),
            high_potential_prospects=sum(
                score >= self.high_potential_threshold for score in scores
            ),
            research_failures=sum(record.status == "failed" for record in records),
            pending_research=sum(
                record.status in {"pending", "discovered"} for record in records
            ),
            average_qualification_score=(
                round(sum(scores) / len(scores), 1) if scores else None
            ),
        )

    def update_profile(
        self,
        record_id: int,
        updates: dict[str, object],
    ) -> ResearchRecord:
        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            profile = record.profile
            if profile is None:
                profile = ResearchProfile(
                    research_record_id=record.id,
                    website_url=f"https://{record.canonical_domain}",
                    canonical_domain=record.canonical_domain,
                    research_status="pending",
                )
                session.add(profile)

            changed: list[str] = []
            for field_name, value in updates.items():
                if value is None or getattr(profile, field_name) == value:
                    continue
                setattr(profile, field_name, value)
                changed.append(field_name)
                if field_name == "store_name":
                    record.name = str(value)

            if changed:
                profile.last_researched_at = datetime.now(UTC)
                session.add(
                    ResearchHistory(
                        research_record_id=record.id,
                        action="profile_updated",
                        details="Updated fields: " + ", ".join(changed),
                    )
                )
            session.commit()
            session.expire_all()
            if self.scoring_service is not None:
                self.scoring_service.score_record(record.id)
            return self._get_record(session, record.id)

    def delete_record(self, record_id: int) -> None:
        with self.session_factory() as session:
            record = self._get_record(session, record_id)
            session.delete(record)
            session.commit()

    def add_note(self, record_id: int, note: str) -> ProspectNote:
        with self.session_factory() as session:
            self._get_record(session, record_id)
            note_record = ProspectNote(
                research_record_id=record_id,
                note=note.strip(),
            )
            session.add(note_record)
            session.add(
                ResearchHistory(
                    research_record_id=record_id,
                    action="note_added",
                    details="A prospect note was added.",
                )
            )
            session.commit()
            session.refresh(note_record)
            return note_record

    def list_notes(self, record_id: int) -> list[ProspectNote]:
        with self.session_factory() as session:
            self._get_record(session, record_id)
            notes = session.scalars(
                select(ProspectNote)
                .where(ProspectNote.research_record_id == record_id)
                .order_by(ProspectNote.created_at.desc())
            ).all()
            return list(notes)

    def update_note(self, note_id: int, note: str) -> ProspectNote:
        with self.session_factory() as session:
            note_record = session.get(ProspectNote, note_id)
            if note_record is None:
                raise CrmRecordNotFoundError(f"Prospect note {note_id} does not exist")
            note_record.note = note.strip()
            note_record.updated_at = datetime.now(UTC)
            session.add(
                ResearchHistory(
                    research_record_id=note_record.research_record_id,
                    action="note_updated",
                    details=f"Prospect note {note_id} was updated.",
                )
            )
            session.commit()
            session.refresh(note_record)
            return note_record

    def delete_note(self, note_id: int) -> None:
        with self.session_factory() as session:
            note_record = session.get(ProspectNote, note_id)
            if note_record is None:
                raise CrmRecordNotFoundError(f"Prospect note {note_id} does not exist")
            record_id = note_record.research_record_id
            session.delete(note_record)
            session.add(
                ResearchHistory(
                    research_record_id=record_id,
                    action="note_deleted",
                    details=f"Prospect note {note_id} was deleted.",
                )
            )
            session.commit()

    def history(self, record_id: int) -> list[ResearchHistory]:
        with self.session_factory() as session:
            self._get_record(session, record_id)
            history = session.scalars(
                select(ResearchHistory)
                .where(ResearchHistory.research_record_id == record_id)
                .order_by(ResearchHistory.occurred_at.desc())
            ).all()
            return list(history)

    def export_csv(self, records: list[ResearchRecord]) -> str:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "id",
                "name",
                "domain",
                "status",
                "platform",
                "country",
                "categories",
                "catalogue_size",
                "public_email",
                "final_score",
                "discovered_at",
                "last_researched_at",
            ]
        )
        for record in records:
            profile = record.profile
            score = record.lead_score
            writer.writerow(
                [
                    record.id,
                    record.name or "",
                    record.canonical_domain,
                    record.status,
                    profile.platform if profile else "",
                    profile.market if profile else "",
                    ("|".join(profile.product_categories) if profile else ""),
                    (profile.approximate_catalogue_size if profile else ""),
                    profile.public_email if profile else "",
                    (
                        score.final_score
                        if score is not None and score.final_score is not None
                        else ""
                    ),
                    record.created_at.isoformat(),
                    (profile.last_researched_at.isoformat() if profile else ""),
                ]
            )
        return output.getvalue()

    def _get_record(
        self,
        session: Session,
        record_id: int,
    ) -> ResearchRecord:
        record = session.scalar(
            select(ResearchRecord)
            .where(ResearchRecord.id == record_id)
            .options(
                selectinload(ResearchRecord.profile),
                selectinload(ResearchRecord.evidence),
                selectinload(ResearchRecord.opportunity_indicators),
                selectinload(ResearchRecord.opportunity_report),
                selectinload(ResearchRecord.lead_score).selectinload(
                    LeadScore.components
                ),
                selectinload(ResearchRecord.history),
                selectinload(ResearchRecord.notes),
            )
        )
        if record is None:
            raise CrmRecordNotFoundError(f"Research record {record_id} does not exist")
        return record
