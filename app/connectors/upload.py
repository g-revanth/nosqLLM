from __future__ import annotations

import csv
import io
import json
from typing import Any

from app.connectors.base import make_json_safe


def parse_upload(filename: str, content: bytes) -> list[dict[str, Any]]:
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    text = content.decode("utf-8", errors="replace")

    if suffix == "csv":
        reader = csv.DictReader(io.StringIO(text))
        return [make_json_safe(dict(row)) for row in reader]

    if suffix in {"json", "jsonl", "ndjson"}:
        if suffix == "json":
            payload = json.loads(text)
            if isinstance(payload, list):
                return [make_json_safe(item) for item in payload if isinstance(item, dict)]
            if isinstance(payload, dict):
                if isinstance(payload.get("records"), list):
                    return [make_json_safe(item) for item in payload["records"] if isinstance(item, dict)]
                return [make_json_safe(payload)]

        records: list[dict[str, Any]] = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            if isinstance(item, dict):
                records.append(make_json_safe(item))
        return records

    raise ValueError("Unsupported upload type. Use CSV, JSON, JSONL, or NDJSON.")
