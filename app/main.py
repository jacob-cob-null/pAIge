from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, Form, Depends, HTTPException
from typing import Optional, List
from sqlmodel import Session, select

from app.models.schemas import GenerateResponse, DocumentManifest
from app.models.domain import JobRecord
from app.services.pipeline import orchestrate_generation
from app.db import create_db_and_tables, get_session

@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    yield

app = FastAPI(title="pAIge API", description="Synthetic Document Generation Pipeline", lifespan=lifespan)

@app.get("/manifests", response_model=List[JobRecord])
def read_manifests(skip: int = 0, limit: int = 10, session: Session = Depends(get_session)):
    manifests = session.exec(select(JobRecord).offset(skip).limit(limit)).all()
    return manifests

@app.get("/manifest/{id}", response_model=JobRecord)
def read_manifest(id: str, session: Session = Depends(get_session)):
    manifest = session.get(JobRecord, id)
    if not manifest:
        raise HTTPException(status_code=404, detail="Manifest not found")
    return manifest

@app.get("/health")
def health_check():
    return {"status": "ok"}

import json

@app.post("/generate", response_model=GenerateResponse)
async def generate_document(
    prompt: Optional[str] = Form(None),
    mode: str = Form("online"),
    file_path: str = Form(...),
    apply_filter: bool = Form(False),
    count: int = Form(1),
    variability: float = Form(0.5, description="Variability range for filters (0.0=Static, 1.0=Full Random)"),
    filter_config: Optional[str] = Form(None, description="JSON string of filters, e.g. {\"WaterMark\": 0.5}"),
):
    parsed_config = None
    if filter_config:
        try:
            # Safely replace single quotes with double quotes if users type them by habit
            parsed_config = json.loads(filter_config.replace("'", '"'))
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="filter_config must be a valid JSON string")

    result = orchestrate_generation(
        prompt=prompt,
        mode=mode,
        file_path=file_path,
        apply_filter=apply_filter,
        filter_config=parsed_config,
        variability=variability,
        count=count,
        manifest=None
    )
    
    return GenerateResponse(file_paths=result["file_paths"], manifest_id=result["manifest_id"])
