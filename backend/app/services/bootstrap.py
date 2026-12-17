"""Idempotent seeding of reference data (safe to run on every startup)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.models import (
    Capability, Competitor, IntegrationConfig, Solution, OntologyClass, OntologyRelationship, RoleDef, ScoringPolicy, ServicePractice,
    StageMapping, User, ValidationQuestionTemplate,
)
from app.services import reference_data as ref
from app.services.authz import ROLE_PERMISSIONS


def seed_reference_data(db: Session) -> dict:
    created: dict[str, int] = {}

    def bump(k):
        created[k] = created.get(k, 0) + 1

    for name, desc in ref.ROLES.items():
        perms = sorted(ROLE_PERMISSIONS.get(name, set()))
        role = db.get(RoleDef, name)
        if not role:
            db.add(RoleDef(name=name, description=desc, permissions=perms))
            bump("roles")
        elif role.permissions != perms or role.description != desc:
            role.permissions, role.description = perms, desc
            bump("roles_updated")
    db.flush()

    for raw, (norm, qual, is_open) in ref.DEFAULT_STAGE_MAPPINGS.items():
        exists = db.scalar(select(StageMapping).where(StageMapping.account_id.is_(None), StageMapping.source_system == "*",
                                                      StageMapping.raw_stage == raw))
        if not exists:
            db.add(StageMapping(account_id=None, source_system="*", raw_stage=raw, normalized_stage=norm,
                                qualification_state=qual, is_open=is_open))
            bump("stage_mappings")

    for cls, table in ref.ONTOLOGY_CLASSES.items():
        if not db.get(OntologyClass, cls):
            db.add(OntologyClass(name=cls, table_name=table, description=f"{cls} entity"))
            bump("ontology_classes")
    db.flush()
    for et, s, t in ref.ONTOLOGY_RELATIONSHIPS:
        if not db.scalar(select(OntologyRelationship).where(OntologyRelationship.edge_type == et,
                                                            OntologyRelationship.source_class == s,
                                                            OntologyRelationship.target_class == t)):
            db.add(OntologyRelationship(edge_type=et, source_class=s, target_class=t))
            bump("ontology_relationships")

    practices_by_code: dict[str, ServicePractice] = {p.code: p for p in db.scalars(select(ServicePractice)) if p.code}
    if not practices_by_code:  # only seed illustrative catalog into an empty catalog
        for i, (name, code, cat, aliases) in enumerate(ref.ILLUSTRATIVE_PRACTICES):
            p = ServicePractice(name=name, code=code, category=cat, aliases=aliases, sort_order=i,
                                taxonomy_version="illustrative-v1", origin="illustrative_seed",
                                description="Illustrative practice (not official TCS taxonomy)")
            db.add(p)
            practices_by_code[code] = p
            bump("service_practices")
        db.flush()
        for code, name, is_ai, desc, problems, keywords, outcomes in ref.ILLUSTRATIVE_CAPABILITIES:
            db.add(Capability(practice_id=practices_by_code[code].id, name=name, description=desc, is_ai=is_ai,
                              problems_addressed=problems, keywords=keywords, outcomes=outcomes,
                              industries=["Life Sciences and Healthcare"], maturity="established",
                              classification="illustrative", catalog_version="illustrative-v1"))
            bump("capabilities")

    # offerings and competitor reference list: insert missing names; upgrade empty placeholders only (never overwrite admin edits)
    existing_offerings = {o.name.lower(): o for o in db.scalars(select(Solution))}
    for o in ref.SEED_OFFERINGS:
        cur = existing_offerings.get(o["name"].lower())
        if not cur:
            db.add(Solution(catalog_version="illustrative-v1", **o))
            bump("offerings")
        elif (not (cur.description or "").strip()) and o.get("description") and cur.classification in ("placeholder", "illustrative"):
            for k, v in o.items():
                if k == "name":
                    continue
                setattr(cur, k, v)
            cur.catalog_version = "illustrative-v1"
            bump("offerings_upgraded")
    have = {n.lower() for n in db.scalars(select(Competitor.name))}
    for name, aliases in ref.REFERENCE_COMPETITORS:
        if name.lower() not in have:
            db.add(Competitor(name=name, aliases=aliases, origin="reference_list"))
            bump("competitors")

    if not db.scalar(select(ScoringPolicy).where(ScoringPolicy.name == ref.DEFAULT_SCORING_POLICY["name"])):
        pol = ref.DEFAULT_SCORING_POLICY
        db.add(ScoringPolicy(name=pol["name"], version=1, weights=pol["weights"], rubrics={**pol["rubrics"], "reference_value_usd": pol["reference_value_usd"]},
                             confidence_weights=pol["confidence_weights"], required_factors=pol["required_factors"],
                             status="approved", is_active=True, notes="Default policy from specification section 14"))
        bump("scoring_policies")

    if not db.scalar(select(ValidationQuestionTemplate).where(ValidationQuestionTemplate.name == "default_leadership_validation")):
        db.add(ValidationQuestionTemplate(name="default_leadership_validation", version=1, scope={},
                                          questions=[{"key": k, "text": t, "required": True} for k, t in ref.DEFAULT_VALIDATION_QUESTIONS]))
        bump("validation_templates")

    for name, kind in ref.INTEGRATIONS:
        if not db.get(IntegrationConfig, name):
            db.add(IntegrationConfig(name=name, kind=kind, enabled=False))
            bump("integrations")

    s = get_settings()
    if s.bootstrap_admin_email and s.bootstrap_admin_password:
        if not db.scalar(select(User).where(User.email == s.bootstrap_admin_email.lower())):
            db.add(User(email=s.bootstrap_admin_email.lower(), full_name="Administrator", role="admin",
                        password_hash=hash_password(s.bootstrap_admin_password)))
            bump("users")
    db.commit()
    return created
