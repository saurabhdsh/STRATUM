"""Default reference data. The practice/capability catalog is ILLUSTRATIVE and is NOT the official TCS taxonomy;
administrators replace it with an approved catalog via the catalog import API."""
from __future__ import annotations

ROLES = {
    "admin": "Platform administrator",
    "account_leader": "Account leader: validates assumptions, approves pursuits and lifecycle gates",
    "account_member": "Account team member",
    "practice_head": "Service practice head",
    "analyst": "Account planning analyst",
    "viewer": "Read-only viewer",
}

# raw stage (lower-case) -> (normalized_stage, qualification_state, is_open)
DEFAULT_STAGE_MAPPINGS = {
    "prospect": ("prospect", "unqualified", True),
    "prospecting": ("prospect", "unqualified", True),
    "identified": ("prospect", "unqualified", True),
    "lead": ("prospect", "unqualified", True),
    "unqualified": ("qualifying", "unqualified", True),
    "qualifying": ("qualifying", "unqualified", True),
    "discovery": ("qualifying", "unqualified", True),
    "qualified": ("qualified", "qualified", True),
    "solutioning": ("proposal", "qualified", True),
    "proposal": ("proposal", "qualified", True),
    "rfp": ("proposal", "qualified", True),
    "negotiation": ("negotiation", "qualified", True),
    "commit": ("negotiation", "qualified", True),
    "won": ("won", "qualified", False),
    "closed won": ("won", "qualified", False),
    "lost": ("lost", "qualified", False),
    "closed lost": ("lost", "qualified", False),
    "deferred": ("deferred", "unknown", False),
    "on hold": ("deferred", "unknown", True),
}

ONTOLOGY_CLASSES = {
    "Customer": "accounts", "BusinessUnit": "business_units", "BusinessFunction": "business_functions",
    "StrategicPriority": "strategic_priorities", "BusinessProblem": "business_problems", "Opportunity": "opportunity_hypotheses",
    "Capability": "capabilities", "ServicePractice": "service_practices", "AccountOwner": "users",
    "CustomerExecutive": "executives", "ExecutiveRole": "executive_roles", "BusinessTrigger": "business_signals",
    "TransformationInitiative": None, "FinancialMetric": "financial_metrics", "Competitor": "competitors",
    "ExistingEngagement": "engagements", "CrmOpportunity": "crm_opportunities", "Solution": "solutions",
    "Industry": "industries", "Evidence": "evidence_records", "Risk": None, "Relationship": None,
    "PursuitAction": "pursuit_actions", "CommercialValidation": "leadership_validations",
}

# (edge_type, source_class, target_class)
ONTOLOGY_RELATIONSHIPS = [
    ("BELONGS_TO", "BusinessUnit", "Customer"), ("BELONGS_TO", "BusinessFunction", "BusinessUnit"),
    ("BELONGS_TO", "CustomerExecutive", "BusinessUnit"), ("BELONGS_TO", "Customer", "Industry"),
    ("BELONGS_TO", "Capability", "ServicePractice"), ("BELONGS_TO", "Solution", "Capability"),
    ("BELONGS_TO", "CrmOpportunity", "BusinessUnit"), ("BELONGS_TO", "ExistingEngagement", "BusinessUnit"),
    ("HAS_PRIORITY", "Customer", "StrategicPriority"), ("HAS_PRIORITY", "BusinessUnit", "StrategicPriority"),
    ("FACES_PROBLEM", "StrategicPriority", "BusinessProblem"), ("FACES_PROBLEM", "BusinessUnit", "BusinessProblem"),
    ("TRIGGERED_BY", "StrategicPriority", "BusinessTrigger"), ("TRIGGERED_BY", "BusinessProblem", "BusinessTrigger"),
    ("TRIGGERED_BY", "Opportunity", "BusinessTrigger"),
    ("ADDRESSES", "Opportunity", "BusinessProblem"), ("ADDRESSES", "Capability", "BusinessProblem"),
    ("ADDRESSES", "TransformationInitiative", "StrategicPriority"),
    ("ALIGNED_WITH", "Opportunity", "Capability"), ("ALIGNED_WITH", "Opportunity", "ServicePractice"),
    ("ALIGNED_WITH", "CrmOpportunity", "ServicePractice"), ("ALIGNED_WITH", "TransformationInitiative", "BusinessUnit"),
    ("HAS_EXISTING_ENGAGEMENT", "BusinessUnit", "ExistingEngagement"), ("HAS_EXISTING_ENGAGEMENT", "Customer", "ExistingEngagement"),
    ("ALIGNED_WITH", "ExistingEngagement", "ServicePractice"),
    ("COMPETES_WITH", "Competitor", "BusinessUnit"), ("COMPETES_WITH", "Competitor", "Customer"),
    ("OWNED_BY", "Opportunity", "AccountOwner"), ("OWNED_BY", "PursuitAction", "AccountOwner"),
    ("OWNED_BY", "CrmOpportunity", "AccountOwner"),
    ("SUPPORTED_BY", "StrategicPriority", "Evidence"), ("SUPPORTED_BY", "BusinessProblem", "Evidence"),
    ("SUPPORTED_BY", "Opportunity", "Evidence"), ("SUPPORTED_BY", "BusinessTrigger", "Evidence"),
    ("CONTRADICTED_BY", "Opportunity", "Evidence"), ("CONTRADICTED_BY", "StrategicPriority", "Evidence"),
    ("VALIDATED_BY", "Opportunity", "CommercialValidation"),
    ("CONVERTED_TO", "Opportunity", "CrmOpportunity"),
    ("HAS_ROLE", "CustomerExecutive", "ExecutiveRole"),
    ("BELONGS_TO", "BusinessTrigger", "BusinessUnit"),
]

ILLUSTRATIVE_PRACTICES = [
    ("AI and Data", "AID", "Data & AI", ["ai", "data", "analytics", "ai & data", "data and analytics", "ai.cloud data"]),
    ("Cloud Transformation", "CLD", "Cloud", ["cloud", "cloud infrastructure", "cloud migration"]),
    ("Application Development", "ADM", "Applications", ["app dev", "application development", "adm", "digital applications"]),
    ("Application Management Services", "AMS", "Applications", ["ams", "application maintenance", "application support"]),
    ("Enterprise Applications", "EAS", "Applications", ["eas", "erp", "enterprise apps", "sap", "oracle", "salesforce", "crm platforms"]),
    ("Quality Engineering", "QE", "Engineering", ["qe", "testing", "quality assurance", "qa", "assurance"]),
    ("Cybersecurity", "CYB", "Security", ["cyber", "security", "cyber security", "iam"]),
    ("Infrastructure Services", "INF", "Infrastructure", ["infrastructure", "cis", "cloud infrastructure services", "ims", "network"]),
    ("Digital Engineering", "DEN", "Engineering", ["engineering", "iot", "digital engineering", "product engineering"]),
    ("Business Process Services", "BPS", "Operations", ["bps", "bpo", "business process", "operations"]),
    ("Consulting", "CON", "Consulting", ["consulting", "advisory", "c&si", "consulting and services integration"]),
    ("Industry Solutions", "IND", "Industry", ["industry solutions", "products", "platforms", "industry platforms"]),
]

# Illustrative capability catalog for Life Sciences & Healthcare. Every record is classification=illustrative.
ILLUSTRATIVE_CAPABILITIES = [
    ("BPS", "Claims Operations Modernization", True,
     "Intelligent claims intake, adjudication support and payment integrity operations combining process redesign and automation.",
     ["claims backlog", "claims processing cost", "administrative cost", "payment accuracy", "auto-adjudication"],
     ["claims", "adjudication", "payment integrity", "administrative cost", "automation", "claims operations"],
     ["Lower cost per claim", "Higher auto-adjudication rate"]),
    ("AID", "Agentic AI for Operations", True,
     "Design, build and govern agentic AI workflows that automate knowledge-intensive operational processes with human oversight.",
     ["manual knowledge work", "operational efficiency", "ai adoption", "process automation"],
     ["agentic", "genai", "generative ai", "ai agents", "automation", "llm", "ai transformation"],
     ["Reduced handling time", "Governed AI adoption"]),
    ("AID", "Enterprise Data Platform and Knowledge Fabric", True,
     "Modern data platforms, interoperability, master data and knowledge graphs for analytics and AI readiness.",
     ["fragmented data", "interoperability", "data quality", "analytics latency"],
     ["data platform", "interoperability", "fhir", "data quality", "knowledge graph", "analytics", "lakehouse", "data"],
     ["Trusted data for AI", "Faster insights"]),
    ("AID", "Predictive Analytics for Care and Risk", True,
     "Predictive models for risk adjustment, care management, member engagement and fraud/waste/abuse detection.",
     ["risk adjustment accuracy", "care gaps", "fraud waste abuse", "member churn"],
     ["predictive", "risk adjustment", "care management", "fraud", "stars", "quality ratings", "member engagement", "machine learning"],
     ["Improved quality ratings", "Earlier intervention"]),
    ("AID", "AI Governance, Evaluation and AI Operations", True,
     "Responsible AI governance, model evaluation, monitoring and managed AI operations.",
     ["ai risk", "regulatory ai compliance", "model monitoring"],
     ["ai governance", "responsible ai", "model risk", "evaluation", "ai operations", "mlops"],
     ["Compliant AI at scale"]),
    ("CLD", "Cloud Migration and Modernization", False,
     "Assessment, migration and modernization of workloads to hyperscale cloud with FinOps.",
     ["data center exit", "legacy infrastructure cost", "scalability"],
     ["cloud", "migration", "modernization", "finops", "hyperscaler", "mainframe"],
     ["Lower run cost", "Elastic scale"]),
    ("ADM", "Legacy Application Modernization", False,
     "Re-architecture of legacy core systems (e.g. mainframe claims/enrollment platforms) to modular cloud-native services.",
     ["legacy core systems", "slow time to market", "technical debt"],
     ["legacy", "modernization", "mainframe", "microservices", "core platform", "enrollment"],
     ["Faster releases", "Reduced technical debt"]),
    ("AMS", "Managed Application Services", False,
     "Outcome-based application maintenance and support with automation and SRE practices.",
     ["application run cost", "service reliability"],
     ["application support", "maintenance", "sre", "run cost", "ams"], ["Lower run cost"]),
    ("EAS", "ERP and CRM Platform Transformation", False,
     "Enterprise application transformation including ERP finance modernization and CRM/member engagement platforms.",
     ["finance transformation", "crm fragmentation", "erp upgrade"],
     ["erp", "sap", "oracle", "salesforce", "crm", "finance transformation", "hr"], ["Unified platforms"]),
    ("QE", "Quality Engineering and Test Automation", False,
     "Continuous testing, test automation and validation (incl. regulated computer system validation).",
     ["release quality", "validation cost", "regulatory validation"],
     ["testing", "test automation", "validation", "csv", "quality"], ["Fewer defects", "Faster validation"]),
    ("CYB", "Cyber Resilience and Identity", False,
     "Identity and access management, threat management and resilience for regulated health data.",
     ["data breach risk", "hipaa compliance", "identity sprawl"],
     ["security", "cyber", "identity", "iam", "hipaa", "privacy", "zero trust", "ransomware"], ["Reduced cyber risk"]),
    ("INF", "Infrastructure and Workplace Services", False,
     "Hybrid infrastructure operations, network and digital workplace services.",
     ["infrastructure cost", "workplace productivity"], ["infrastructure", "network", "workplace", "data center"], ["Lower TCO"]),
    ("DEN", "Connected Health and Device Engineering", False,
     "Engineering for connected medical devices, remote monitoring and digital health products.",
     ["remote patient monitoring", "device connectivity", "home health"],
     ["iot", "connected device", "remote monitoring", "home health", "medical device", "digital health"], ["New digital services"]),
    ("BPS", "Member and Provider Experience Operations", True,
     "Contact center, enrollment, provider data management and member services operations with AI assistance.",
     ["member experience", "provider data accuracy", "enrollment cost", "contact center cost"],
     ["member experience", "contact center", "provider data", "enrollment", "customer service", "call center"], ["Better CX at lower cost"]),
    ("CON", "Value-Based Care and Business Transformation Consulting", False,
     "Advisory for operating model, value-based care, pharmacy and cost transformation programs.",
     ["operating model", "value-based care", "cost transformation", "pharmacy cost"],
     ["consulting", "operating model", "value-based care", "transformation", "cost reduction", "pharmacy", "strategy"], ["Program clarity"]),
    ("IND", "Life Sciences Clinical and Regulatory Platforms", True,
     "Platforms for clinical trial operations, pharmacovigilance and regulatory submissions.",
     ["clinical trial cycle time", "pharmacovigilance case volume", "regulatory submission"],
     ["clinical", "trial", "pharmacovigilance", "regulatory", "submission", "r&d", "drug safety"], ["Faster trials"]),
]

DEFAULT_SCORING_POLICY = {
    "name": "commercial_attractiveness",
    "weights": {"demand": 25, "strategic_alignment": 20, "commercial_value": 20, "right_to_win": 20, "urgency": 10, "feasibility": 5},
    "required_factors": ["demand", "strategic_alignment", "right_to_win"],
    "confidence_weights": {"source_credibility": 25, "recency": 15, "coverage": 20, "corroboration": 15, "mapping_confidence": 10, "human_validation": 15},
    "rubrics": {
        "demand": "0-100: count/strength of dated customer demand signals and problems linked to the BU (each signal ~25 pts, high impact +10, capped).",
        "strategic_alignment": "0-100: linkage to evidenced strategic priorities (priority linked 60, source-backed/validated +40; inferred only 40).",
        "commercial_value": "0-100: only from a defensible value range or CRM amounts; log-scaled vs policy reference value. Unknown if no defensible value.",
        "right_to_win": "0-100: average of available right-to-win components (relationships, capability maturity, industry experience, presence, prior engagements, incumbents).",
        "urgency": "0-100: recency of triggering signals (<=90d 90, <=180d 70, <=365d 50, older 25) and signal urgency labels.",
        "feasibility": "0-100: capability maturity and prerequisites (leading 85, established 70, emerging 45).",
    },
    "reference_value_usd": 10_000_000,
}

DEFAULT_VALIDATION_QUESTIONS = [
    ("problem_confirmed", "Is the customer business problem confirmed?"),
    ("strategically_relevant", "Is the opportunity strategically relevant?"),
    ("bu_mapping_correct", "Is the BU mapping correct?"),
    ("presence_understood", "Is current TCS presence understood?"),
    ("capability_appropriate", "Is the recommended capability appropriate?"),
    ("sponsor_credible", "Is there a credible stakeholder or sponsor?"),
    ("value_defensible", "Is commercial potential defensible?"),
    ("competition_understood", "Is the competitive position understood?"),
    ("strategy_viable", "Is the pursuit strategy viable?"),
    ("crm_ready", "Is the opportunity ready for CRM progression?"),
]

INTEGRATIONS = [
    ("openai", "llm_provider"), ("anthropic", "llm_provider"), ("azure_openai", "llm_provider"), ("bedrock", "llm_provider"),
    ("gemini", "llm_provider"), ("openai_compatible", "llm_provider"),
    ("web_research", "research"), ("crm_api", "crm"), ("revenue_system", "revenue"),
    ("weave", "knowledge_fabric"), ("keel", "governance"), ("noryx", "evaluation"), ("tokenops", "cost"),
    ("sso_oidc", "sso"), ("malware_scan", "malware_scan"), ("email_notifications", "notification"),
]

# ---------------------------------------------------------------------------------------------------------------------
# TCS offerings (platforms / IP, accelerators, solutions, engagement formats).
# Nothing here is asserted as official TCS product information. Weave 2.0 and KEEL use the one-line descriptions from
# CLAUDE.md §9. QEVAL and ArchIQ use ILLUSTRATIVE descriptions so whitespace can map them until an offering owner
# replaces them with the approved catalog sheet. Matching keywords are editable by catalog administrators.
SPEC_SOURCE = "Project specification CLAUDE.md §9 (one-line description); replace with the approved offering sheet"
ILLUSTRATIVE_OFFERING_SOURCE = "Illustrative seed for whitespace mapping; replace with the approved offering sheet"
SEED_OFFERINGS = [
    {"name": "Weave 2.0", "offering_type": "platform", "aliases": ["Weave"], "is_ai": True, "approved": True, "classification": "illustrative",
     "description": "Enterprise knowledge and context fabric: ontology, knowledge graph, hybrid retrieval, context envelopes and evidence.",
     "keywords": ["ontology", "knowledge graph", "knowledge fabric", "hybrid retrieval", "semantic search", "context", "evidence",
                  "enterprise knowledge", "retrieval", "grounding", "ai assistance", "ai assistant", "fragmented data",
                  "data platform", "analytics"],
     "problems_addressed": ["Enterprise knowledge fragmented across systems and documents",
                            "AI assistants need grounded, evidence-backed enterprise context"],
     "source_documents": [SPEC_SOURCE]},
    {"name": "KEEL", "offering_type": "platform", "aliases": [], "is_ai": True, "approved": True, "classification": "illustrative",
     "description": "Agent governance and control plane for enterprise AI agents.",
     "keywords": ["agent governance", "ai governance", "agentic ai", "ai agents", "control plane", "guardrails", "responsible ai",
                  "ai operations", "agent orchestration", "automation", "genai", "generative ai"],
     "problems_addressed": ["Governing, controlling and auditing AI agents operating in enterprise processes"],
     "source_documents": [SPEC_SOURCE]},
    {"name": "QEVAL", "offering_type": "platform", "aliases": ["Q Eval"], "is_ai": True, "approved": True, "classification": "illustrative",
     "description": "Quality and AI evaluation platform for validating model behaviour, regression suites and release quality "
                    "across intelligent automation and software delivery.",
     "keywords": ["evaluation", "quality", "test automation", "validation", "model risk", "regression", "quality engineering",
                  "ai evaluation", "responsible ai", "release quality"],
     "problems_addressed": ["AI and software release quality lack continuous, auditable evaluation",
                            "Model and automation regression risk before production"],
     "source_documents": [ILLUSTRATIVE_OFFERING_SOURCE]},
    {"name": "ArchIQ", "offering_type": "platform", "aliases": ["Arch IQ"], "is_ai": False, "approved": True, "classification": "illustrative",
     "description": "Architecture intelligence for assessing application landscapes, technical debt and modernization pathways.",
     "keywords": ["architecture", "modernization", "legacy", "technical debt", "application landscape", "core platform",
                  "microservices", "mainframe", "cloud migration", "assessment"],
     "problems_addressed": ["Opaque legacy application landscapes and modernization sequencing",
                            "Technical debt slowing time-to-market for core platforms"],
     "source_documents": [ILLUSTRATIVE_OFFERING_SOURCE]},
    {"name": "Immersion Day", "offering_type": "engagement_format", "aliases": ["Immersion Days"], "is_ai": False, "approved": True,
     "classification": "illustrative", "applies_to": ["platform", "solution", "accelerator"],
     "description": "Structured working session with customer stakeholders to explore a priority problem and experience the relevant "
                    "platform or solution hands-on.",
     "keywords": [], "problems_addressed": [],
     "source_documents": ["Generic engagement-format definition; replace with the approved Immersion Day playbook"]},
]

# Market competitor REFERENCE LIST: names and aliases only. No presence, revenue, share or performance is asserted;
# account-level competitive facts come only from CRM imports, user-entered/validated records and evidence documents.
REFERENCE_COMPETITORS = [
    ("Accenture", ["Accenture plc"]), ("Cognizant", ["Cognizant Technology Solutions"]), ("Infosys", ["Infosys BPM"]),
    ("Wipro", []), ("HCLTech", ["HCL Technologies", "HCL"]), ("Capgemini", []), ("Deloitte", ["Deloitte Consulting"]),
    ("IBM Consulting", ["IBM"]), ("Genpact", []), ("NTT DATA", ["NTT Data"]), ("EPAM Systems", ["EPAM"]),
    ("DXC Technology", ["DXC"]), ("Tech Mahindra", []), ("LTIMindtree", []), ("Kyndryl", []),
]

# Illustrative MARKET reference only — typical competitive strengths ("upper hands") used to brief account teams.
# Never treat these as account-specific facts, win rates, revenue or share. Administrators should replace with approved CI.
COMPETITOR_MARKET_POSITIONING = {
    "Accenture": {
        "classification": "illustrative",
        "upper_hands": [
            "C-suite brand and strategy-to-execution consulting depth",
            "Packaged industry clouds and large GenAI transformation programs",
            "Global delivery scale with strong change-management narrative",
        ],
        "typical_battlegrounds": ["Consulting-led transformation", "Cloud and industry platforms", "GenAI programs"],
    },
    "Cognizant": {
        "classification": "illustrative",
        "upper_hands": [
            "Deep healthcare / payer operations and BPS footprint",
            "Competitive pricing on large application and BPO contracts",
            "Incumbency in claims, enrollment and provider operations at many US payers",
        ],
        "typical_battlegrounds": ["Healthcare BPS", "Application management", "Digital engineering"],
    },
    "Infosys": {
        "classification": "illustrative",
        "upper_hands": [
            "Strong digital and cloud modernization brands (Cobalt and related)",
            "Competitive delivery cost and large engineering talent pools",
            "Industry packages and platforms for banking and healthcare",
        ],
        "typical_battlegrounds": ["Application modernization", "Cloud migration", "Digital engineering"],
    },
    "Wipro": {
        "classification": "illustrative",
        "upper_hands": [
            "Full-stack IT and consulting with competitive AMS pricing",
            "Capco and design acquisitions strengthening financial-services advisory",
            "Cloud and engineering alliances with major hyperscalers",
        ],
        "typical_battlegrounds": ["AMS", "Cloud", "Consulting"],
    },
    "HCLTech": {
        "classification": "illustrative",
        "upper_hands": [
            "Infrastructure, workplace and engineering services strength",
            "Product engineering and digital engineering scale",
            "Competitive run-cost propositions on infra and AMS",
        ],
        "typical_battlegrounds": ["Infrastructure", "Digital engineering", "AMS"],
    },
    "Capgemini": {
        "classification": "illustrative",
        "upper_hands": [
            "European consulting strength and industry platforms",
            "Cloud and data partnerships with major hyperscalers",
            "Engineering and product development scale (incl. Capgemini Engineering)",
        ],
        "typical_battlegrounds": ["Consulting", "Cloud/data", "Engineering"],
    },
    "Deloitte": {
        "classification": "illustrative",
        "upper_hands": [
            "Audit-adjacent trust and C-suite relationships",
            "Strategy and human-capital advisory alongside technology",
            "Strong healthcare and life-sciences consulting brand",
        ],
        "typical_battlegrounds": ["Advisory-led transformation", "ERP/finance", "Risk and cyber"],
    },
    "IBM Consulting": {
        "classification": "illustrative",
        "upper_hands": [
            "Hybrid cloud and watsonx / AI platform narrative",
            "Mainframe and mission-critical modernization heritage",
            "Software-plus-services pull-through",
        ],
        "typical_battlegrounds": ["Hybrid cloud", "AI platforms", "Mainframe modernization"],
    },
    "Genpact": {
        "classification": "illustrative",
        "upper_hands": [
            "Process operations and finance/BPS depth",
            "Industry process frameworks and digital operations",
            "Competitive BPS pricing with analytics overlays",
        ],
        "typical_battlegrounds": ["BPS", "Finance operations", "Process transformation"],
    },
}


def competitor_market_note(name: str) -> dict | None:
    raw = COMPETITOR_MARKET_POSITIONING.get(name)
    if not raw:
        return None
    return {
        **raw,
        "note": "Illustrative market reference only — not account evidence, revenue, share or win rate. "
                "Confirm with approved competitive intelligence before pursuit decisions.",
    }
