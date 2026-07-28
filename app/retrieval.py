from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from app.connectors.base import flatten_document, unique_preview

try:
    from langchain_core.documents import Document
    from langchain_text_splitters import RecursiveCharacterTextSplitter
except ImportError:  # pragma: no cover - optional dependency
    Document = None
    RecursiveCharacterTextSplitter = None

TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


def infer_schema(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    profile: dict[str, dict[str, Any]] = {}
    for record in records:
        for field, value in flatten_document(record).items():
            current = profile.setdefault(field, {"types": Counter(), "sample_values": []})
            current["types"][type(value).__name__] += 1
            sample = str(value)[:80]
            if sample and sample not in current["sample_values"] and len(current["sample_values"]) < 5:
                current["sample_values"].append(sample)
    return profile


def summarize_schema(schema: dict[str, dict[str, Any]]) -> str:
    lines = []
    for field, details in sorted(schema.items()):
        types = ", ".join(sorted(details["types"].keys()))
        previews = ", ".join(details["sample_values"])
        lines.append(f"{field}: {types}; samples: {previews}")
    return "\n".join(lines)


def build_source_documents(source_id: str, records: list[dict[str, Any]], schema: dict[str, dict[str, Any]]):
    if Document is None:
        return []

    documents = [
        Document(
            page_content="Schema summary\n" + summarize_schema(schema),
            metadata={"source_id": source_id, "kind": "schema", "doc_id": f"{source_id}:schema"},
        )
    ]

    for index, record in enumerate(records):
        flat = flatten_document(record)
        field_summary = ", ".join(f"{key}={value}" for key, value in flat.items())
        documents.append(
            Document(
                page_content=f"Record {index}\n{field_summary}",
                metadata={
                    "source_id": source_id,
                    "kind": "record",
                    "record_index": index,
                    "fields": unique_preview(flat.keys(), limit=12),
                    "doc_id": f"{source_id}:record:{index}",
                },
            )
        )

    field_mentions = Counter(field for record in records for field in flatten_document(record).keys())
    popular_fields = ", ".join(field for field, _ in field_mentions.most_common(12))
    documents.append(
        Document(
            page_content=f"Most frequent fields: {popular_fields}",
            metadata={"source_id": source_id, "kind": "field-profile", "doc_id": f"{source_id}:field-profile"},
        )
    )
    return documents


@dataclass
class Chunk:
    chunk_id: str
    text: str
    metadata: dict[str, Any]


def build_chunks(source_id: str, records: list[dict[str, Any]], schema: dict[str, dict[str, Any]]) -> list[Chunk]:
    if Document is not None and RecursiveCharacterTextSplitter is not None:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=420,
            chunk_overlap=60,
            separators=["\n", ", ", " ", ""],
        )
        chunks: list[Chunk] = []
        for chunk_index, document in enumerate(splitter.split_documents(build_source_documents(source_id, records, schema))):
            metadata = dict(document.metadata)
            chunk_id = f"{metadata.get('doc_id', source_id)}:chunk:{chunk_index}"
            metadata["chunk_id"] = chunk_id
            chunks.append(Chunk(chunk_id=chunk_id, text=document.page_content, metadata=metadata))
        return chunks

    chunks: list[Chunk] = []
    for document in build_source_documents_fallback(source_id, records, schema):
        chunks.append(Chunk(chunk_id=document["chunk_id"], text=document["text"], metadata=document["metadata"]))
    return chunks


def build_source_documents_fallback(source_id: str, records: list[dict[str, Any]], schema: dict[str, dict[str, Any]]):
    documents = [
        {
            "chunk_id": f"{source_id}:schema",
            "text": "Schema summary\n" + summarize_schema(schema),
            "metadata": {"source_id": source_id, "kind": "schema"},
        }
    ]

    for index, record in enumerate(records):
        flat = flatten_document(record)
        field_summary = ", ".join(f"{key}={value}" for key, value in flat.items())
        documents.append(
            {
                "chunk_id": f"{source_id}:record:{index}",
                "text": f"Record {index}\n{field_summary}",
                "metadata": {
                    "source_id": source_id,
                    "kind": "record",
                    "record_index": index,
                    "fields": unique_preview(flat.keys(), limit=12),
                },
            }
        )

    field_mentions = Counter(field for record in records for field in flatten_document(record).keys())
    popular_fields = ", ".join(field for field, _ in field_mentions.most_common(12))
    documents.append(
        {
            "chunk_id": f"{source_id}:field-profile",
            "text": f"Most frequent fields: {popular_fields}",
            "metadata": {"source_id": source_id, "kind": "field-profile"},
        }
    )
    return documents


def score_chunk(question: str, chunk: Chunk) -> float:
    question_tokens = tokenize(question)
    chunk_tokens = tokenize(chunk.text)
    if not question_tokens or not chunk_tokens:
        return 0.0

    question_counts = Counter(question_tokens)
    chunk_counts = Counter(chunk_tokens)
    overlap = sum(min(question_counts[token], chunk_counts[token]) for token in question_counts)
    normalization = math.sqrt(len(question_tokens) * len(chunk_tokens))

    score = overlap / normalization
    if any(keyword in question.lower() for keyword in {"schema", "fields", "columns"}):
        if chunk.metadata.get("kind") == "schema":
            score += 0.25
    if any(keyword in question.lower() for keyword in {"partner", "app", "token", "stale", "revocation"}):
        if chunk.metadata.get("kind") == "record":
            score += 0.10
    return score


def retrieve(question: str, chunks: list[Chunk], top_k: int = 6) -> list[tuple[Chunk, float]]:
    ranked = [(chunk, score_chunk(question, chunk)) for chunk in chunks]
    ranked.sort(key=lambda item: item[1], reverse=True)
    return [(chunk, score) for chunk, score in ranked[:top_k] if score > 0]


def chunk_to_json_ready(chunk: Chunk, score: float) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "score": round(score, 4),
        "text": chunk.text,
        "metadata": chunk.metadata,
    }


def serialize_chunks(chunks: list[Chunk]) -> list[dict[str, Any]]:
    return [{"chunk_id": chunk.chunk_id, "text": chunk.text, "metadata": chunk.metadata} for chunk in chunks]


def deserialize_chunks(serialized: list[dict[str, Any]]) -> list[Chunk]:
    return [Chunk(**item) for item in serialized]


def compact_record_preview(record: dict[str, Any], max_chars: int = 240) -> str:
    preview = json.dumps(record, default=str)
    return preview[:max_chars] + ("..." if len(preview) > max_chars else "")
