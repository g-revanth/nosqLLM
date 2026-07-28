from __future__ import annotations

from app.models import QueryPlan

RISKY_TERMS = {
    "delete",
    "drop",
    "truncate",
    "update",
    "insert",
    "patch",
    "destroy",
    "remove",
    "revoke",
    "expire",
}

READ_ONLY_OPERATIONS = {"find", "aggregate", "countDocuments", "distinct"}
BLOCKED_PIPELINE_STAGES = {"$out", "$merge"}


def detect_risky_request(question: str) -> list[str]:
    lowered = question.lower()
    return sorted(term for term in RISKY_TERMS if term in lowered)


def enforce_safe_plan(plan: QueryPlan) -> QueryPlan:
    warnings = list(plan.warnings)
    blocked = [op for op in plan.suggested_operations if op not in READ_ONLY_OPERATIONS]
    if blocked:
        warnings.append(f"Blocked non-read-only operations: {', '.join(blocked)}")
        plan.suggested_operations = [op for op in plan.suggested_operations if op in READ_ONLY_OPERATIONS]
        plan.safe_mode = True

    risky_filters = [stage for stage in plan.filters.get("pipeline_stages", []) if stage in BLOCKED_PIPELINE_STAGES]
    if risky_filters:
        warnings.append(f"Blocked pipeline stages: {', '.join(risky_filters)}")
        plan.filters["pipeline_stages"] = [
            stage for stage in plan.filters.get("pipeline_stages", []) if stage not in BLOCKED_PIPELINE_STAGES
        ]
        plan.safe_mode = True

    plan.warnings = warnings
    return plan
