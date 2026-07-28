from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class Settings:
    app_name: str = "NoSQLLM"
    data_dir: Path = Path(os.getenv("APP_DATA_DIR", "data"))
    openai_api_key: Optional[str] = os.getenv("OPENAI_API_KEY")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    mongo_sample_size: int = int(os.getenv("MONGO_SAMPLE_SIZE", "250"))
    s3_sample_size: int = int(os.getenv("S3_SAMPLE_SIZE", "250"))
    elasticsearch_url: Optional[str] = os.getenv("ELASTICSEARCH_URL")
    elasticsearch_index_prefix: str = os.getenv("ELASTICSEARCH_INDEX_PREFIX", "nosqllm")
    faiss_dimension: int = int(os.getenv("FAISS_DIMENSION", "128"))

    @property
    def sources_dir(self) -> Path:
        return self.data_dir / "sources"

    @property
    def chunks_dir(self) -> Path:
        return self.data_dir / "chunks"

    @property
    def faiss_dir(self) -> Path:
        return self.data_dir / "faiss"


settings = Settings()


def ensure_data_dirs() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.sources_dir.mkdir(parents=True, exist_ok=True)
    settings.chunks_dir.mkdir(parents=True, exist_ok=True)
    settings.faiss_dir.mkdir(parents=True, exist_ok=True)
