import unittest

from app.guardrails import detect_risky_request, enforce_safe_plan
from app.models import QueryPlan


class GuardrailTests(unittest.TestCase):
    def test_detects_dangerous_language(self):
        risky = detect_risky_request("Find stale tokens and delete the expired ones")
        self.assertIn("delete", risky)

    def test_filters_non_readonly_operations(self):
        plan = QueryPlan(
            intent="aggregation",
            safe_mode=False,
            requires_aggregation=True,
            rationale="test",
            suggested_operations=["aggregate", "delete"],
            filters={"pipeline_stages": ["$match", "$out"]},
            warnings=[],
        )

        result = enforce_safe_plan(plan)
        self.assertEqual(result.suggested_operations, ["aggregate"])
        self.assertEqual(result.filters["pipeline_stages"], ["$match"])
        self.assertTrue(result.warnings)


if __name__ == "__main__":
    unittest.main()
