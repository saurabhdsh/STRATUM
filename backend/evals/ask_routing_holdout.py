"""Held-out ASK routing evaluation (deterministic planner). Run: cd backend && PYTHONPATH=. uv run python evals/ask_routing_holdout.py
These phrasings were NOT used to tune the router. Result 2026-12-17: 12/14."""
from app.ask.engine import route, extract_params, Entities
cases = [
 ("how big is our crm pipeline overall", "pipeline_summary"),
 ("split the qualified pipeline by business unit", "pipeline_by"),
 ("what new deals appeared in the latest import", "pipeline_movement"),
 ("list the largest unqualified deals", "crm_opportunities"),
 ("where is our weakest footprint in the account", "presence_gaps"),
 ("rank the opportunity hypotheses by right to win", "hypotheses"),
 ("which ideas lack evidence", "hypotheses"),
 ("what has the client announced recently", "recent_signals"),
 ("what is overdue in our pursuit plans", "next_actions"),
 ("how well are we converting recommendations", "kpis"),
 ("what does the annual report say about pharmacy", "search_evidence"),
 ("which business units offer the most untapped opportunity", "whitespace_by_bu"),
 ("explain HYP-00002", "hypothesis_detail"),
 ("show me genAI plays for member experience", "hypotheses"),
]
ok = 0
for q, exp in cases:
    r = route(q); top = r[0][0] if r[0][1] >= 0.2 else "search_evidence"
    ok += top == exp
    print(("OK  " if top == exp else "MISS"), q, "->", top, r[0][1])
print(f"{ok}/{len(cases)}")
