from __future__ import annotations

from typing import Any, Optional

from app.connectors.base import SourceConnector, make_json_safe

try:
    from pymongo import MongoClient
except ImportError:  # pragma: no cover - optional dependency
    MongoClient = None


class MongoConnector(SourceConnector):
    def fetch(
        self,
        *,
        mongo_uri: str,
        database: str,
        collection: str,
        mongo_filter: Optional[dict[str, Any]] = None,
        limit: int = 250,
    ) -> list[dict[str, Any]]:
        if MongoClient is None:
            raise RuntimeError("pymongo is not installed. Add it from requirements.txt.")

        client = MongoClient(mongo_uri)
        try:
            cursor = client[database][collection].find(mongo_filter or {}).limit(limit)
            return [make_json_safe(document) for document in cursor]
        finally:
            client.close()
