from __future__ import annotations

from typing import Any, Optional
from uuid import uuid4

from app.config import settings
from app.connectors.mongo import MongoConnector
from app.connectors.s3 import S3Connector
from app.connectors.upload import parse_upload
from app.models import RemoteSourceRequest, SourceSummary, SourceType
from app.retrieval import build_chunks, infer_schema, serialize_chunks
from app.services.catalog import DataCatalog
from app.services.hybrid_retrieval import HybridRetrievalEngine


class IngestionService:
    def __init__(self, catalog: Optional[DataCatalog] = None) -> None:
        self.catalog = catalog or DataCatalog()
        self.mongo_connector = MongoConnector()
        self.s3_connector = S3Connector()
        self.retrieval_engine = HybridRetrievalEngine()

    def ingest_upload(self, *, filename: str, content: bytes, label: Optional[str] = None) -> SourceSummary:
        records = parse_upload(filename, content)
        source_id = f"src_{uuid4().hex[:10]}"
        source_label = label or filename
        return self._persist_source(
            source_id=source_id,
            label=source_label,
            source_type=SourceType.upload,
            records=records,
            source_config={"filename": filename},
        )

    def ingest_remote(self, request: RemoteSourceRequest) -> SourceSummary:
        source_id = f"src_{uuid4().hex[:10]}"
        if request.source_type == SourceType.mongo:
            records = self.mongo_connector.fetch(
                mongo_uri=request.mongo_uri or "",
                database=request.database or "",
                collection=request.collection or "",
                mongo_filter=request.mongo_filter,
                limit=min(request.limit, settings.mongo_sample_size),
            )
            source_config: dict[str, Any] = {
                "database": request.database,
                "collection": request.collection,
                "mongo_filter": request.mongo_filter or {},
                "ingestion_mode": "snapshot",
            }
        elif request.source_type == SourceType.s3:
            records = self.s3_connector.fetch(
                s3_uri=request.s3_uri or "",
                aws_region=request.aws_region,
                file_format=request.file_format,
                limit=min(request.limit, settings.s3_sample_size),
            )
            source_config = {
                "s3_uri": request.s3_uri,
                "aws_region": request.aws_region,
                "file_format": request.file_format,
                "ingestion_mode": "snapshot",
            }
        else:
            raise ValueError(f"Unsupported remote source type: {request.source_type}")

        return self._persist_source(
            source_id=source_id,
            label=request.label,
            source_type=request.source_type,
            records=records,
            source_config=source_config,
        )

    def _persist_source(
        self,
        *,
        source_id: str,
        label: str,
        source_type: SourceType,
        records: list[dict[str, Any]],
        source_config: dict[str, Any],
    ) -> SourceSummary:
        if not records:
            raise ValueError("No records were found in the selected source.")

        schema = infer_schema(records)
        chunks = build_chunks(source_id, records, schema)
        retrieval_backends = self.retrieval_engine.index_source(source_id, chunks)
        return self.catalog.save_source(
            source_id=source_id,
            label=label,
            source_type=source_type,
            schema=schema,
            records=records,
            chunks=serialize_chunks(chunks),
            source_config=source_config,
            retrieval_backends=retrieval_backends,
        )
