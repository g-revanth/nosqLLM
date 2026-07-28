from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any


class SourceConnector(ABC):
    @abstractmethod
    def fetch(self, **kwargs: Any) -> list[dict[str, Any]]:
        raise NotImplementedError


def make_json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): make_json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [make_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if hasattr(value, "__str__") and value.__class__.__name__ in {"ObjectId", "DBRef"}:
        return str(value)
    return value


def flatten_document(payload: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in payload.items():
        compound = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            flat.update(flatten_document(value, compound))
        elif isinstance(value, list):
            if value and all(isinstance(item, dict) for item in value):
                flat[compound] = json.dumps([flatten_document(item) for item in value], default=str)
            else:
                flat[compound] = json.dumps(value, default=str)
        else:
            flat[compound] = value
    return flat


def unique_preview(items: Iterable[str], limit: int = 5) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item not in seen:
            seen.append(item)
        if len(seen) >= limit:
            break
    return seen
