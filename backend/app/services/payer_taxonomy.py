"""Standard payer business-unit taxonomy. Industry reference data, not account-specific logic.

Used when a payer account has no BU rows yet. CP flags only if a BU is missing.
"""
from __future__ import annotations

# 12 business lines + 9 horizontal functions = 21 rows (standard payer map).
PAYER_UNITS: list[dict] = [
    {"name": "MA Individual", "unit_type": "business_unit", "aliases": ["Medicare Advantage Individual", "Individual MA"]},
    {"name": "Group MA", "unit_type": "business_unit", "aliases": ["Group Medicare Advantage"]},
    {"name": "Medicaid", "unit_type": "business_unit", "aliases": ["Medicaid managed care"]},
    {"name": "Other lines", "unit_type": "business_unit", "aliases": ["Commercial", "Specialty"]},
    {"name": "Stars & quality", "unit_type": "business_unit", "aliases": ["Stars", "Quality"]},
    {"name": "Clinical & UM", "unit_type": "business_unit", "aliases": ["Clinical", "Utilization Management"]},
    {"name": "Claims & PI", "unit_type": "business_unit", "aliases": ["Claims", "Payment Integrity"]},
    {"name": "Provider & network", "unit_type": "business_unit", "aliases": ["Provider", "Network"]},
    {"name": "Pharmacy", "unit_type": "business_unit", "aliases": ["Rx"]},
    {"name": "Primary care", "unit_type": "business_unit", "aliases": ["CenterWell", "Care delivery"]},
    {"name": "Home health", "unit_type": "business_unit", "aliases": ["Home"]},
    {"name": "Member experience", "unit_type": "business_unit", "aliases": ["Member", "CX"]},
    {"name": "Finance", "unit_type": "horizontal_function", "aliases": ["CFO"]},
    {"name": "HR", "unit_type": "horizontal_function", "aliases": ["Human Resources"]},
    {"name": "Procurement", "unit_type": "horizontal_function", "aliases": []},
    {"name": "Marketing & digital", "unit_type": "horizontal_function", "aliases": ["Marketing", "Digital"]},
    {"name": "Enterprise IT", "unit_type": "horizontal_function", "aliases": ["IT"]},
    {"name": "Data & AI", "unit_type": "horizontal_function", "aliases": ["Data", "AI"]},
    {"name": "Risk & compliance", "unit_type": "horizontal_function", "aliases": ["Risk", "Compliance"]},
    {"name": "Cybersecurity", "unit_type": "horizontal_function", "aliases": ["Cyber"]},
    {"name": "GBS / GCC", "unit_type": "horizontal_function", "aliases": ["GBS", "GCC", "Captive"]},
]
