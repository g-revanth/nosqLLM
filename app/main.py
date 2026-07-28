from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import ensure_data_dirs, settings
from app.models import QueryRequest, RemoteSourceRequest
from app.services.catalog import DataCatalog
from app.services.ingestion import IngestionService
from app.services.query_service import QueryService

ensure_data_dirs()

app = FastAPI(title=settings.app_name, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

catalog = DataCatalog()
ingestion_service = IngestionService(catalog=catalog)
query_service = QueryService(catalog=catalog)

static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/sources")
def list_sources():
    return catalog.list_sources()


@app.post("/api/ingest/upload")
async def ingest_upload(file: UploadFile = File(...), label: Optional[str] = Form(default=None)):
    try:
        content = await file.read()
        return ingestion_service.ingest_upload(filename=file.filename or "upload.json", content=content, label=label)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/ingest/source")
def ingest_source(request: RemoteSourceRequest):
    try:
        return ingestion_service.ingest_remote(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/query")
def query_source(request: QueryRequest):
    try:
        return query_service.answer(request)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/")
def index():
    return FileResponse(static_dir / "index.html")
