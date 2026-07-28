from __future__ import annotations

import csv
import io
import json
from typing import Any, Optional
from urllib.parse import urlparse

from app.connectors.base import SourceConnector, make_json_safe

try:
    import boto3
except ImportError:  # pragma: no cover - optional dependency
    boto3 = None


def _parse_s3_uri(s3_uri: str) -> tuple[str, str]:
    parsed = urlparse(s3_uri)
    if parsed.scheme != "s3" or not parsed.netloc:
        raise ValueError("S3 URI must look like s3://bucket/key-or-prefix")
    return parsed.netloc, parsed.path.lstrip("/")


def _decode_records(body: bytes, file_format: str, object_key: str) -> list[dict[str, Any]]:
    normalized_format = (file_format or object_key.rsplit(".", 1)[-1]).lower()
    text = body.decode("utf-8", errors="replace")

    if normalized_format == "csv":
        reader = csv.DictReader(io.StringIO(text))
        return [make_json_safe(dict(row)) for row in reader]

    if normalized_format in {"jsonl", "ndjson"}:
        records = []
        for line in text.splitlines():
            line = line.strip()
            if line:
                records.append(make_json_safe(json.loads(line)))
        return [record for record in records if isinstance(record, dict)]

    if normalized_format == "json":
        payload = json.loads(text)
        if isinstance(payload, list):
            return [make_json_safe(item) for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            return [make_json_safe(payload)]

    raise ValueError(f"Unsupported S3 object format for {object_key}")


class S3Connector(SourceConnector):
    def fetch(
        self,
        *,
        s3_uri: str,
        aws_region: Optional[str] = None,
        file_format: Optional[str] = None,
        limit: int = 250,
    ) -> list[dict[str, Any]]:
        if boto3 is None:
            raise RuntimeError("boto3 is not installed. Add it from requirements.txt.")

        bucket, key = _parse_s3_uri(s3_uri)
        client = boto3.client("s3", region_name=aws_region)

        if key and not key.endswith("/"):
            body = client.get_object(Bucket=bucket, Key=key)["Body"].read()
            return _decode_records(body, file_format or "", key)[:limit]

        paginator = client.get_paginator("list_objects_v2")
        documents: list[dict[str, Any]] = []
        for page in paginator.paginate(Bucket=bucket, Prefix=key):
            for item in page.get("Contents", []):
                object_key = item["Key"]
                body = client.get_object(Bucket=bucket, Key=object_key)["Body"].read()
                documents.extend(_decode_records(body, file_format or "", object_key))
                if len(documents) >= limit:
                    return documents[:limit]
        return documents[:limit]
