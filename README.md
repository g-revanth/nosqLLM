# NoSQLLM

NoSQLLM is an LLM-assisted retrieval application for natural-language querying and contextual reasoning over NoSQL data sources such as MongoDB exports, live MongoDB collections, JSON/CSV uploads, and S3 object snapshots.

The project is designed around the kind of operational questions teams actually ask in production:

- Which partners have active auth tokens older than 90 days?
- Which apps still have tokens that were never revoked after expiry?
- What fields exist in this collection, and which ones can I trust for analysis?
- Show me the shape of the data before I write a risky query.

## What It Does

NoSQLLM turns semi-structured NoSQL data into a safer question-answering workflow:

1. Ingests source data from:
   - CSV, JSON, JSONL, or NDJSON uploads
   - MongoDB collections
   - S3 objects or prefixes
2. Infers schema context from nested records
3. Uses LangChain documents and splitters to build retrieval chunks for:
   - schema summaries
   - individual records
   - frequent-field profiles
4. Stores a local FAISS vector index for semantic search
5. Optionally mirrors chunks into Elasticsearch for hybrid keyword + semantic retrieval
6. Plans safe read-only analysis instead of blindly generating write queries
7. Answers natural-language questions with citations from indexed context
8. Uses OpenAI responses when `OPENAI_API_KEY` is configured, with a deterministic fallback when it is not

## Why This Project Matters

Traditional SQL databases already give analysts a strong starting point:

- strict schemas
- tables and joins that are easier to inspect
- mature BI tools
- predictable query planners
- lower ambiguity around field names and record shapes

NoSQL data is different:

- schemas drift silently across documents
- nested objects and arrays are common
- field presence is inconsistent
- records are often application-shaped rather than analytics-shaped
- developers end up answering operational questions by manually reading documents or writing one-off scripts

That is exactly where NoSQLLM helps. It bridges the gap between application-oriented storage and human questions.

WHY?

> I built NoSQLLM because operational data in MongoDB was useful but hard to reason about quickly. We had cases like auth tokens where support, security, or partner teams wanted answers in plain English such as which partners still had stale active tokens, which apps had tokens older than policy allowed, or whether revocation fields were missing. SQL-style tooling did not map well because the data was nested, inconsistent, and stored for application workflows rather than reporting. So I built a retrieval system that indexes schema context and representative documents, then uses guarded natural-language query planning to answer those questions safely.

This project is especially strong for auth-token analysis in MongoDB because token documents often contain:

- nested partner or app metadata
- issue, expiry, and revocation timestamps
- optional fields that appear only for certain token types
- status fields that are not always consistent across services

That makes straightforward analytics harder than it looks. A natural-language layer helps teams ask:

- "Show tokens per partner and per app"
- "Which active tokens are older than the allowed lifetime?"
- "Find tokens that expired but were never revoked"
- "Which collections contain revocation metadata and which do not?"

NoSQLLM helps by first understanding schema shape, then retrieving relevant records, then planning a safe read-only analysis path.

## Architecture

```text
User/UI
  -> FastAPI API
  -> Ingestion service
     -> Upload parser | Mongo connector | S3 connector
  -> Schema inference + LangChain document builder
  -> LangChain text splitter
  -> Local catalog persistence
  -> FAISS vector index
  -> Elasticsearch hybrid index (optional)
  -> Query planner + guardrails
  -> Hybrid retriever (lexical + FAISS + Elasticsearch)
  -> OpenAI response generation (optional)
```

## Project Structure

```text
app/
  connectors/        # Upload, MongoDB, and S3 ingestion
  services/          # Ingestion, query orchestration, catalog
  static/            # Lightweight browser UI
  config.py          # Settings and storage paths
  guardrails.py      # Read-only safety logic
  main.py            # FastAPI entrypoint
  models.py          # Pydantic API models
  retrieval.py       # Schema inference, LangChain docs, lexical fallback
  services/hybrid_retrieval.py  # FAISS + Elasticsearch orchestration
tests/
```

## Run It

### 1. Install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Optional environment configuration

```bash
cp .env.example .env
```

Set `OPENAI_API_KEY` if you want model-generated answers instead of the deterministic fallback.

### 3. Start the app

```bash
uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

## API Examples

### Upload a CSV or JSON file

```bash
curl -X POST http://127.0.0.1:8000/api/ingest/upload \
  -F "label=Partner token snapshot" \
  -F "file=@tokens.json"
```

### Index a MongoDB collection

```bash
curl -X POST http://127.0.0.1:8000/api/ingest/source \
  -H "Content-Type: application/json" \
  -d '{
    "source_type": "mongo",
    "label": "Production auth tokens",
    "mongo_uri": "mongodb+srv://user:pass@cluster.example.net/",
    "database": "auth",
    "collection": "tokens",
    "limit": 250
  }'
```

### Index an S3 prefix

```bash
curl -X POST http://127.0.0.1:8000/api/ingest/source \
  -H "Content-Type: application/json" \
  -d '{
    "source_type": "s3",
    "label": "Token archive in S3",
    "s3_uri": "s3://security-lake/tokens/",
    "aws_region": "us-east-1",
    "file_format": "jsonl",
    "limit": 250
  }'
```

### Ask a question

```bash
curl -X POST http://127.0.0.1:8000/api/query \
  -H "Content-Type: application/json" \
  -d '{
    "source_id": "src_1234567890",
    "question": "Which partners have active tokens older than 90 days without revocation?"
  }'
```

## Guardrails

The project is intentionally read-only.

- It only plans `find`, `aggregate`, `countDocuments`, and `distinct`
- It blocks suspicious write-like intent such as `delete`, `drop`, `update`, and `revoke`
- It blocks write-capable aggregation stages such as `$out` and `$merge`
- It defaults to snapshot-based reasoning after ingestion

That makes it safer for production support, security review, and partner-operations workflows.

## Where LangChain, FAISS, and Elasticsearch Are Used

They are now integrated into the MVP:

- LangChain is used to represent source content as `Document` objects and split them into retrieval chunks
- FAISS is used as the local semantic index persisted under `data/faiss/`
- Elasticsearch is used as an optional secondary index for keyword-heavy hybrid retrieval when `ELASTICSEARCH_URL` is configured

The runtime behavior is:

1. Every ingested source is converted into schema and record documents
2. LangChain splits those documents into chunks
3. The chunks are always stored locally for lexical fallback
4. FAISS indexes those chunks locally using deterministic embeddings
5. Elasticsearch optionally indexes the same chunks for text search
6. Query-time retrieval merges scores from lexical search, FAISS, and Elasticsearch

## Suggested Next Upgrade

If you want to make this even closer to a production story, the next step would be:

1. Swap deterministic embeddings for OpenAI or domain-specific embeddings
2. Add live read-only Mongo aggregation execution with secrets stored outside the catalog
3. Add scheduled re-indexing for Mongo and S3 sources
4. Add policy templates for token-audit checks
5. Add row-level provenance and confidence scoring

## Why NoSQL More Than SQL

The short version:

- SQL already gives structure first, then queries
- NoSQL often gives raw documents first, then humans have to infer structure later

So the pain point is bigger in NoSQL. This project reduces that ambiguity layer.
