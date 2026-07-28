from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any, Optional

from app.guardrails import detect_risky_request, enforce_safe_plan
from app.models import QueryPlan, QueryRequest, QueryResponse, RetrievedChunk
from app.retrieval import chunk_to_json_ready, compact_record_preview
from app.services.catalog import DataCatalog
from app.services.hybrid_retrieval import HybridRetrievalEngine

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover - optional dependency
    OpenAI = None

from app.config import settings


class QueryService:
    def __init__(self, catalog: Optional[DataCatalog] = None) -> None:
        self.catalog = catalog or DataCatalog()
        self.retrieval_engine = HybridRetrievalEngine()

    def answer(self, request: QueryRequest) -> QueryResponse:
        source = self.catalog.load_source(request.source_id)
        chunks = self.catalog.load_chunks(request.source_id)
        plan = self._build_plan(request.question, source)
        plan = enforce_safe_plan(plan)

        ranked = self.retrieval_engine.search(request.source_id, request.question, chunks, top_k=request.top_k)
        citations = [RetrievedChunk(**chunk_to_json_ready(chunk, score)) for chunk, score in ranked]
        answer = self._generate_answer(
            question=request.question,
            source=source,
            citations=citations,
            plan=plan,
        )
        return QueryResponse(source_id=request.source_id, answer=answer, plan=plan, citations=citations)

    def _build_plan(self, question: str, source: dict[str, Any]) -> QueryPlan:
        lowered = question.lower()
        risky_terms = detect_risky_request(question)

        intent = "overview"
        if any(token in lowered for token in {"stale", "expired", "older than", "without revocation"}):
            intent = "stale_token_audit"
        elif any(token in lowered for token in {"count", "how many", "per partner", "per app", "group by"}):
            intent = "aggregation"
        elif any(token in lowered for token in {"field", "schema", "column", "shape"}):
            intent = "schema_exploration"
        elif any(token in lowered for token in {"find", "show", "lookup", "which"}):
            intent = "lookup"

        filters: dict[str, Any] = {}
        partner_match = re.search(r"partner\s+([A-Za-z0-9_-]+)", question, re.IGNORECASE)
        app_match = re.search(r"app\s+([A-Za-z0-9_-]+)", question, re.IGNORECASE)
        if partner_match:
            filters["partner"] = partner_match.group(1)
        if app_match:
            filters["app"] = app_match.group(1)

        requires_aggregation = intent in {"aggregation", "stale_token_audit"}
        operations = ["aggregate" if requires_aggregation else "find"]
        warnings = []
        if risky_terms:
            warnings.append(
                "Read-only guardrails are active. The request contains write-oriented terms: " + ", ".join(risky_terms)
            )

        summary = source["summary"]
        rationale = (
            f"Built a {intent} plan for {summary['label']} using indexed snapshot data and read-only guardrails."
        )
        return QueryPlan(
            intent=intent,
            safe_mode=True,
            requires_aggregation=requires_aggregation,
            rationale=rationale,
            suggested_operations=operations,
            filters=filters,
            warnings=warnings,
        )

    def _generate_answer(
        self,
        *,
        question: str,
        source: dict[str, Any],
        citations: list[RetrievedChunk],
        plan: QueryPlan,
    ) -> str:
        if settings.openai_api_key and OpenAI is not None:
            answer = self._try_openai(question=question, source=source, citations=citations, plan=plan)
            if answer:
                return answer

        return self._fallback_answer(question=question, source=source, citations=citations, plan=plan)

    def _try_openai(
        self,
        *,
        question: str,
        source: dict[str, Any],
        citations: list[RetrievedChunk],
        plan: QueryPlan,
    ) -> Optional[str]:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            prompt = {
                "question": question,
                "source_summary": source["summary"],
                "plan": plan.dict(),
                "citations": [citation.dict() for citation in citations],
            }
            response = client.responses.create(
                model=settings.openai_model,
                input=[
                    {
                        "role": "system",
                        "content": "You are a careful data analyst. Use only the supplied evidence and mention uncertainty.",
                    },
                    {
                        "role": "user",
                        "content": json.dumps(prompt, default=str),
                    },
                ],
            )
            return getattr(response, "output_text", None)
        except Exception:
            return None

    def _fallback_answer(
        self,
        *,
        question: str,
        source: dict[str, Any],
        citations: list[RetrievedChunk],
        plan: QueryPlan,
    ) -> str:
        if not citations:
            return (
                "I could not find enough relevant indexed context to answer that confidently. "
                "Try a more specific question about fields, partners, apps, timestamps, or token status."
            )

        summary = source["summary"]
        schema = source["schema"]
        records = source["records"]
        intro = (
            f"Question analyzed against source '{summary['label']}' with {summary['document_count']} indexed documents. "
            f"Intent: {plan.intent}. Recommended operation: {', '.join(plan.suggested_operations)}. "
            f"Retrieved via {', '.join(summary.get('retrieval_backends', ['lexical']))}."
        )

        if plan.intent == "schema_exploration":
            fields = ", ".join(sorted(schema.keys())[:20])
            return f"{intro} The indexed schema includes fields such as {fields}."

        if plan.intent == "aggregation":
            aggregates = self._summarize_groupings(records)
            return f"{intro} Snapshot grouping hints: {aggregates}"

        if plan.intent == "stale_token_audit":
            stale_hints = self._find_stale_token_hints(records)
            return f"{intro} Token-audit hints: {stale_hints}"

        evidence = " ".join(
            f"Evidence {index + 1}: {citation.text[:180].replace(chr(10), ' ')}."
            for index, citation in enumerate(citations[:3])
        )
        return f"{intro} {evidence}"

    def _summarize_groupings(self, records: list[dict[str, Any]]) -> str:
        partner_counter = Counter()
        app_counter = Counter()
        for record in records:
            partner = self._nested_lookup(record, ["partner", "partnerId", "partner_id"])
            app = self._nested_lookup(record, ["app", "appId", "app_id"])
            if partner:
                partner_counter[str(partner)] += 1
            if app:
                app_counter[str(app)] += 1

        partner_preview = ", ".join(f"{key}={value}" for key, value in partner_counter.most_common(3)) or "none"
        app_preview = ", ".join(f"{key}={value}" for key, value in app_counter.most_common(3)) or "none"
        return f"top partners: {partner_preview}; top apps: {app_preview}."

    def _find_stale_token_hints(self, records: list[dict[str, Any]]) -> str:
        suspicious = []
        for record in records[:50]:
            revoked = self._nested_lookup(record, ["revoked", "isRevoked", "revocation_status"])
            expires_at = self._nested_lookup(record, ["expiresAt", "expiry", "expiration"])
            status = self._nested_lookup(record, ["status", "tokenStatus"])
            if str(revoked).lower() in {"false", "none", ""} and expires_at:
                suspicious.append(compact_record_preview(record))
            elif status and str(status).lower() in {"active", "valid"} and expires_at:
                suspicious.append(compact_record_preview(record))
            if len(suspicious) >= 3:
                break

        if not suspicious:
            return (
                "no obvious stale-token pattern was detected in the sampled snapshot, "
                "but you should ask a more specific question using expiration and revocation fields."
            )
        return "possible stale records include: " + " | ".join(suspicious)

    def _nested_lookup(self, record: dict[str, Any], candidates: list[str]) -> Any:
        lowered = {key.lower(): value for key, value in record.items()}
        for candidate in candidates:
            if candidate in record:
                return record[candidate]
            if candidate.lower() in lowered:
                return lowered[candidate.lower()]
        return None
