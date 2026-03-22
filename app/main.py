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
    request: GenerateRequest,
    session: Session = Depends(get_session)
):
    """
    Main generation endpoint. Supports full Data-First pipeline via JSON body.
    """
    # variability is not in GenerateRequest currently, let's add it if needed or use default
    # Looking back at main.py, it was a Form field. Let's ensure it's handled.
    
    result = orchestrate_generation(
        prompt=request.prompt,
        mode=request.mode,
        file_path=request.file_path,
        apply_filter=request.apply_filter,
        filter_config=request.filter_config,
        variability=request.variability,
        count=request.count,
        manifest=request.manifest,
        field_bank=request.field_bank
    )
    
    return GenerateResponse(file_paths=result["file_paths"], manifest_id=result["manifest_id"])
