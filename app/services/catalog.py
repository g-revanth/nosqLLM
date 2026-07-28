from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import ensure_data_dirs, settings
from app.models import SourceSummary, SourceType
from app.retrieval import deserialize_chunks, serialize_chunks


class DataCatalog:
    def __init__(self) -> None:
        ensure_data_dirs()
        self.catalog_path = settings.data_dir / "catalog.json"

    def _read_catalog(self) -> list[dict[str, Any]]:
        if not self.catalog_path.exists():
            return []
        return json.loads(self.catalog_path.read_text())

    def _write_catalog(self, items: list[dict[str, Any]]) -> None:
        self.catalog_path.write_text(json.dumps(items, indent=2, default=str))

    def save_source(
        self,
        *,
        source_id: str,
        label: str,
        source_type: SourceType,
        schema: dict[str, Any],
        records: list[dict[str, Any]],
        chunks: list[dict[str, Any]],
        source_config: dict[str, Any],
        retrieval_backends: list[str],
    ) -> SourceSummary:
        created_at = datetime.utcnow()
        summary = SourceSummary(
            source_id=source_id,
            label=label,
            source_type=source_type,
            document_count=len(records),
            field_count=len(schema),
            created_at=created_at,
            schema_fields=sorted(schema.keys()),
            retrieval_backends=retrieval_backends,
        )

        source_path = settings.sources_dir / f"{source_id}.json"
        source_payload = {
            "summary": summary.dict(),
            "schema": schema,
            "records": records,
            "source_config": source_config,
        }
        source_path.write_text(json.dumps(source_payload, indent=2, default=str))

        chunk_path = settings.chunks_dir / f"{source_id}.json"
        chunk_path.write_text(json.dumps(chunks, indent=2, default=str))

        catalog = [item for item in self._read_catalog() if item["source_id"] != source_id]
        catalog.append(summary.dict())
        self._write_catalog(catalog)
        return summary

    def list_sources(self) -> list[SourceSummary]:
        items = self._read_catalog()
        return [SourceSummary(**item) for item in sorted(items, key=lambda item: item["created_at"], reverse=True)]

    def load_source(self, source_id: str) -> dict[str, Any]:
        path = settings.sources_dir / f"{source_id}.json"
        if not path.exists():
            raise FileNotFoundError(f"Unknown source_id: {source_id}")
        return json.loads(path.read_text())

    def load_chunks(self, source_id: str):
        path = settings.chunks_dir / f"{source_id}.json"
        if not path.exists():
            raise FileNotFoundError(f"No chunks found for source_id: {source_id}")
        return deserialize_chunks(json.loads(path.read_text()))
