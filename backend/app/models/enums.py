"""Canonical vocabularies. Stored as strings; validated in domain services and by CHECK constraints."""
from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"                    # platform administration
    ACCOUNT_LEADER = "account_leader"  # validates, approves pursuits
    ACCOUNT_MEMBER = "account_member"  # contributes, proposes
    PRACTICE_HEAD = "practice_head"
    ANALYST = "analyst"
    VIEWER = "viewer"


class AccessLevel(StrEnum):
    READ = "read"
    WRITE = "write"
    LEAD = "lead"  # can approve leadership validations / lifecycle gates


class DataClassification(StrEnum):
    """How an assertion/value is known. Never conflated."""
    ACTUAL = "actual"                  # source-backed system-of-record value
    SOURCE_BACKED = "source_backed"
    HUMAN_VALIDATED = "human_validated"
    AI_INFERRED = "ai_inferred"
    ESTIMATED = "estimated"
    ILLUSTRATIVE = "illustrative"
    UNVERIFIED = "unverified"
    CONFLICTING = "conflicting"
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"


class UnitType(StrEnum):
    BUSINESS_UNIT = "business_unit"
    HORIZONTAL_FUNCTION = "horizontal_function"
    SEGMENT = "segment"
    SUBSIDIARY = "subsidiary"


class QualificationState(StrEnum):
    QUALIFIED = "qualified"
    UNQUALIFIED = "unqualified"
    UNKNOWN = "unknown"


class NormalizedStage(StrEnum):
    PROSPECT = "prospect"
    QUALIFYING = "qualifying"
    QUALIFIED = "qualified"
    PROPOSAL = "proposal"
    NEGOTIATION = "negotiation"
    WON = "won"
    LOST = "lost"
    DEFERRED = "deferred"
    UNKNOWN = "unknown"


class CoverageState(StrEnum):
    """Presence state of a BU x practice cell. Lack of evidence is NOT verified absence."""
    CONFIRMED_PRESENCE = "confirmed_presence"
    LIMITED_PRESENCE = "limited_presence"
    VERIFIED_ABSENT = "verified_absent"   # human-validated absence (verified zero)
    UNKNOWN = "unknown"


class WhitespaceClass(StrEnum):
    PRESENCE = "presence"
    CAPABILITY = "capability"
    STRATEGIC = "strategic"
    COMPETITIVE = "competitive"
    EXPANSION = "expansion"
    PIPELINE = "pipeline"
    CONVERSION = "conversion"
    AI_TRANSFORMATION = "ai_transformation"
    UNKNOWN_COVERAGE = "unknown_coverage"


class LifecycleState(StrEnum):
    DISCOVERED = "discovered"
    HYPOTHESIS_GENERATED = "hypothesis_generated"
    EVIDENCE_REVIEWED = "evidence_reviewed"
    ACCOUNT_LEADER_REVIEW = "account_leader_review"
    PURSUIT_APPROVED = "pursuit_approved"
    CUSTOMER_VALIDATED = "customer_validated"
    CRM_LINKED = "crm_opportunity_created_or_linked"
    QUALIFICATION_CONFIRMED = "qualification_confirmed"
    WON = "won"
    LOST = "lost"
    DEFERRED = "deferred"
    REJECTED = "rejected"


class IngestionStatus(StrEnum):
    UPLOADED = "uploaded"
    PROFILED = "profiled"
    PREVIEWED = "previewed"
    COMMITTED = "committed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    DUPLICATE = "duplicate"  # identical file+mapping already committed (idempotent replay)


class IssueSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"
    AWAITING_REVIEW = "awaiting_review"


class EvidenceVerification(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    DISPUTED = "disputed"
    REJECTED = "rejected"


class FeedbackCategory(StrEnum):
    INCORRECT_MAPPING = "incorrect_mapping"
    INTERPRETATION = "interpretation"
    DUPLICATE = "duplicate"
    IRRELEVANT = "irrelevant_recommendation"
    MISSING_CAPABILITY = "missing_capability"
    INCORRECT_PRIORITIZATION = "incorrect_prioritization"
    VALIDATED = "validated_recommendation"
    SUCCESSFUL_CONVERSION = "successful_conversion"
    REJECTION = "rejection"


def values(e) -> list[str]:
    return [m.value for m in e]
