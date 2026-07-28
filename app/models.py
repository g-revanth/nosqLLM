from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class SourceType(str, Enum):
    upload = "upload"
    mongo = "mongo"
    s3 = "s3"


class RemoteSourceRequest(BaseModel):
    source_type: SourceType
    label: str = Field(..., description="Human-friendly name for the source")
    mongo_uri: Optional[str] = None
    database: Optional[str] = None
    collection: Optional[str] = None
    mongo_filter: Optional[dict[str, Any]] = None
    s3_uri: Optional[str] = None
    aws_region: Optional[str] = None
    file_format: Optional[str] = None
    limit: int = 250


class QueryRequest(BaseModel):
    source_id: str
    question: str
    top_k: int = 6
    allow_live_query: bool = False


class SourceSummary(BaseModel):
    source_id: str
    label: str
    source_type: SourceType
    document_count: int
    field_count: int
    created_at: datetime
    schema_fields: list[str]
    retrieval_backends: list[str] = Field(default_factory=list)


class QueryPlan(BaseModel):
    intent: str
    safe_mode: bool
    requires_aggregation: bool
    rationale: str
    suggested_operations: list[str]
    filters: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class RetrievedChunk(BaseModel):
    chunk_id: str
    score: float
    text: str
    metadata: dict[str, Any]


class QueryResponse(BaseModel):
    source_id: str
    answer: str
    plan: QueryPlan
    citations: list[RetrievedChunk]
