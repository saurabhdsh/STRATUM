"""Import all models so metadata is complete for Alembic and create_all."""
from app.models.governance import AccountPermission, AuditLog, RoleDef, User  # noqa: F401
from app.models.account import (  # noqa: F401
    Account, BusinessFunction, BusinessProblem, BusinessSignal, BusinessUnit, Executive, ExecutiveRole,
    FinancialMetric, Industry, StrategicPriority,
)
from app.models.commercial import (  # noqa: F401
    AccountRevenue, Capability, Competitor, CompetitorPresence, CrmOpportunity, CrmOpportunitySnapshot, Engagement,
    FxRate, OpportunityPracticeMapping, ServicePractice, Solution, StageMapping,
)
from app.models.knowledge import (  # noqa: F401
    EntityEvidenceLink, EvidenceConflict, EvidenceRecord, GraphEdge, GraphNode, OntologyClass, OntologyRelationship,
    SourceDocument, SourcePassage,
)
from app.models.pursuit import (  # noqa: F401
    HypothesisCrmLink, LeadershipValidation, LifecycleTransition, OpportunityHypothesis, OpportunityScore,
    PursuitAction, PursuitPlan, ScoringPolicy, ValidationQuestionTemplate, WhitespaceCandidate,
)
from app.models.operations import (  # noqa: F401
    AskSession, AskTurn,
    AgentExecutionStep, AgentRun, BackgroundJob, DataQualityIssue, IngestionJob, IngestionMapping, IntegrationConfig,
    LearningProposal, ModelUsage, Notification, QuarantinedRecord, Schedule, UserFeedback,
)
from app.core.db import Base  # noqa: F401
