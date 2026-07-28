import unittest

from app.retrieval import build_chunks, infer_schema, retrieve


class RetrievalTests(unittest.TestCase):
    def test_token_question_prefers_relevant_records(self):
        records = [
            {"partner": "alpha", "app": "web", "status": "active", "revoked": False},
            {"partner": "beta", "app": "mobile", "status": "revoked", "revoked": True},
        ]
        schema = infer_schema(records)
        chunks = build_chunks("src_demo", records, schema)

        ranked = retrieve("Which partner has active tokens?", chunks, top_k=2)
        self.assertTrue(ranked)
        self.assertIn("alpha", ranked[0][0].text)


if __name__ == "__main__":
    unittest.main()
