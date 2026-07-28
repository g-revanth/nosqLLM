from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from app.config import settings
from app.retrieval import Chunk, retrieve as lexical_retrieve, tokenize

try:
    from elasticsearch import Elasticsearch, helpers
except ImportError:  # pragma: no cover - optional dependency
    Elasticsearch = None
    helpers = None

try:
    from langchain_community.vectorstores import FAISS as LangChainFAISS
    from langchain_core.documents import Document
    from langchain_core.embeddings import Embeddings
except ImportError:  # pragma: no cover - optional dependency
    LangChainFAISS = None
    Document = None
    Embeddings = object


class DeterministicEmbeddings(Embeddings):
    """Local hash embeddings keep FAISS usable even without remote embedding APIs."""

    def __init__(self, dimension: int = 128) -> None:
        self.dimension = dimension

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        tokens = tokenize(text)
        if not tokens:
            return vector

        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[bucket] += sign

        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


class HybridRetrievalEngine:
    def __init__(self) -> None:
        self.embeddings = DeterministicEmbeddings(dimension=settings.faiss_dimension)
        self.es_client = self._build_es_client()

    def index_source(self, source_id: str, chunks: list[Chunk]) -> list[str]:
        backends = ["lexical"]
        if self._faiss_available():
            self._build_faiss_index(source_id, chunks)
            backends.append("faiss")
        if self.es_client is not None:
            if self._index_elasticsearch(source_id, chunks):
                backends.append("elasticsearch")
        return backends

    def search(self, source_id: str, question: str, chunks: list[Chunk], top_k: int = 6) -> list[tuple[Chunk, float]]:
        chunk_lookup = {chunk.chunk_id: chunk for chunk in chunks}
        merged_scores: dict[str, float] = defaultdict(float)

        lexical_hits = lexical_retrieve(question, chunks, top_k=top_k * 2)
        self._accumulate_scores(merged_scores, [(chunk.chunk_id, score) for chunk, score in lexical_hits], weight=0.30)

        if self._faiss_available() and self._faiss_index_path(source_id).exists():
            faiss_hits = self._search_faiss(source_id, question, top_k=top_k * 2)
            self._accumulate_scores(merged_scores, faiss_hits, weight=0.45)

        if self.es_client is not None:
            elastic_hits = self._search_elasticsearch(source_id, question, top_k=top_k * 2)
            self._accumulate_scores(merged_scores, elastic_hits, weight=0.25)

        if not merged_scores:
            return lexical_hits[:top_k]

        ranked = []
        for chunk_id, score in merged_scores.items():
            chunk = chunk_lookup.get(chunk_id)
            if chunk is not None:
                ranked.append((chunk, score))

        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked[:top_k]

    def _accumulate_scores(
        self,
        merged_scores: dict[str, float],
        results: list[tuple[str, float]],
        *,
        weight: float,
    ) -> None:
        if not results:
            return

        best_score = max(score for _, score in results) or 1.0
        for chunk_id, score in results:
            merged_scores[chunk_id] += (score / best_score) * weight

    def _build_es_client(self):
        if Elasticsearch is None or not settings.elasticsearch_url:
            return None
        try:
            return Elasticsearch(settings.elasticsearch_url)
        except Exception:
            return None

    def _faiss_available(self) -> bool:
        return LangChainFAISS is not None and Document is not None

    def _faiss_index_path(self, source_id: str) -> Path:
        return settings.faiss_dir / source_id

    def _build_faiss_index(self, source_id: str, chunks: list[Chunk]) -> None:
        documents = [
            Document(page_content=chunk.text, metadata={**chunk.metadata, "chunk_id": chunk.chunk_id})
            for chunk in chunks
        ]
        vector_store = LangChainFAISS.from_documents(documents, self.embeddings)
        index_path = self._faiss_index_path(source_id)
        index_path.mkdir(parents=True, exist_ok=True)
        vector_store.save_local(str(index_path))

    def _search_faiss(self, source_id: str, question: str, top_k: int = 6) -> list[tuple[str, float]]:
        try:
            vector_store = LangChainFAISS.load_local(
                str(self._faiss_index_path(source_id)),
                self.embeddings,
                allow_dangerous_deserialization=True,
            )
            hits = vector_store.similarity_search_with_score(question, k=top_k)
            results = []
            for document, distance in hits:
                chunk_id = document.metadata.get("chunk_id")
                if chunk_id:
                    results.append((chunk_id, 1.0 / (1.0 + float(distance))))
            return results
        except Exception:
            return []

    def _es_index_name(self, source_id: str) -> str:
        return f"{settings.elasticsearch_index_prefix}-{source_id}".lower()

    def _index_elasticsearch(self, source_id: str, chunks: list[Chunk]) -> bool:
        if self.es_client is None or helpers is None:
            return False

        index_name = self._es_index_name(source_id)
        try:
            if not self.es_client.indices.exists(index=index_name):
                self.es_client.indices.create(
                    index=index_name,
                    mappings={
                        "properties": {
                            "chunk_id": {"type": "keyword"},
                            "source_id": {"type": "keyword"},
                            "kind": {"type": "keyword"},
                            "content": {"type": "text"},
                            "metadata_json": {"type": "text"},
                        }
                    },
                )

            actions = []
            for chunk in chunks:
                actions.append(
                    {
                        "_index": index_name,
                        "_id": chunk.chunk_id,
                        "_source": {
                            "chunk_id": chunk.chunk_id,
                            "source_id": source_id,
                            "kind": chunk.metadata.get("kind", "unknown"),
                            "content": chunk.text,
                            "metadata_json": json.dumps(chunk.metadata, default=str),
                        },
                    }
                )

            helpers.bulk(self.es_client, actions, refresh="wait_for")
            return True
        except Exception:
            return False

    def _search_elasticsearch(self, source_id: str, question: str, top_k: int = 6) -> list[tuple[str, float]]:
        if self.es_client is None:
            return []

        try:
            response = self.es_client.search(
                index=self._es_index_name(source_id),
                size=top_k,
                query={
                    "multi_match": {
                        "query": question,
                        "fields": ["content^3", "kind^2", "metadata_json"],
                    }
                },
            )
            hits = response.get("hits", {}).get("hits", [])
            return [(hit["_source"]["chunk_id"], float(hit.get("_score", 0.0))) for hit in hits]
        except Exception:
            return []
