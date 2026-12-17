from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AccountRevenue, BusinessProblem, BusinessSignal, CrmOpportunity, CrmOpportunitySnapshot, Engagement, OpportunityHypothesis,
    StrategicPriority,
)

_BU_REFS = [CrmOpportunitySnapshot, CrmOpportunity, AccountRevenue, Engagement, StrategicPriority, BusinessProblem, BusinessSignal,
            OpportunityHypothesis]


def bu_is_referenced(db: Session, bu_id: str) -> bool:
    for model in _BU_REFS:
        if db.scalar(select(func.count()).select_from(model).where(model.business_unit_id == bu_id)):
            return True
    return False
