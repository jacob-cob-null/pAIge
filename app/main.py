from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, Form, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
import json
from typing import Optional, List
from sqlmodel import Session, select
from pydantic import ValidationError

from app.models.schemas import GenerateResponse, DocumentManifest, GenerateRequest, SyntheticBatchResponse, SyntheticBatchRequest
from app.models.domain import JobRecord
from app.services.pipeline import orchestrate_generation
from app.services.synthetic_batch import generate_synthetic_billing_batch
from app.db import create_db_and_tables, get_session
from app.utils.errors import SchemaGenerationError
from app.config import settings

@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    yield

app = FastAPI(title="pAIge API", description="Synthetic Document Generation Pipeline", lifespan=lifespan)

# Enable CORS for React/Frontend development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In production, replace with specific React app URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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

@app.post("/generate", response_model=GenerateResponse)
async def generate_document(
    http_request: Request,
    prompt: Optional[str] = Form(None),
    mode: str = Form("online"),
    file_path: Optional[str] = Form(None),
    apply_filter: bool = Form(False),
    count: int = Form(1),
    variability: float = Form(0.5),
    filter_config_json: Optional[str] = Form(None),
    field_bank_json: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    request_json: Optional[str] = Form(None),
    session: Session = Depends(get_session)
):
    """
    Unified Endpoint: Generates a document from prompt or reference image.
    Supports ALL fields as individual Form parameters or as a single 'request_json' blob.
    """
    try:
        from app.models.schemas import GenerateRequest, FilterConfig

        # Priority 1: raw JSON body payloads (used by tests and direct API clients).
        content_type = (http_request.headers.get("content-type") or "").lower()
        if "application/json" in content_type:
            body = await http_request.json()
            request = GenerateRequest(**body)
        # Priority 2: parse the full request_json if provided in multipart form.
        elif request_json and request_json.strip():
            try:
                data = json.loads(request_json)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="Malformed JSON in 'request_json' field")
            
            # Ensure required file_path is present
            if "file_path" not in data or not data["file_path"]:
                data["file_path"] = settings.OUTPUT_DIR
            request = GenerateRequest(**data)
        else:
            # Construct from individual form fields (convenient for Swagger)
            filter_config = None
            if filter_config_json and filter_config_json.strip():
                try:
                    filter_config = FilterConfig(filters=json.loads(filter_config_json))
                except json.JSONDecodeError:
                    raise HTTPException(status_code=400, detail="Malformed JSON in 'filter_config_json' field")
                
            field_bank = None
            if field_bank_json and field_bank_json.strip():
                try:
                    field_bank = json.loads(field_bank_json)
                except json.JSONDecodeError:
                    raise HTTPException(status_code=400, detail="Malformed JSON in 'field_bank_json' field")

            request = GenerateRequest(
                prompt=prompt,
                mode=mode,
                file_path=file_path or settings.OUTPUT_DIR,
                apply_filter=apply_filter,
                filter_config=filter_config,
                variability=variability,
                count=count,
                field_bank=field_bank
            )
        
        image_bytes = await file.read() if file else None
        
        result = orchestrate_generation(
            prompt=request.prompt,
            mode=request.mode,
            file_path=request.file_path,
            apply_filter=request.apply_filter,
            filter_config=request.filter_config,
            variability=request.variability,
            count=request.count,
            manifest=request.manifest,
            field_bank=request.field_bank,
            reference_image=image_bytes
        )
        return GenerateResponse(file_paths=result["file_paths"], manifest_id=result["manifest_id"])
    except SchemaGenerationError as e:
        raise HTTPException(status_code=422, detail=f"LLM Schema Generation failed: {str(e)}")
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal Server Error: {str(e)}")


@app.post("/generate/synthetic-batch", response_model=SyntheticBatchResponse)
async def generate_synthetic_batch(
    request_json: Optional[str] = Form(None),
    file: UploadFile = File(...),
):
    try:
        if request_json and request_json.strip():
            try:
                payload = json.loads(request_json)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="Malformed JSON in 'request_json' field")

            # Backward-compatible input: allow either
            # "filter_config": {"filters": {...}} or "filter_config": {...}
            if isinstance(payload, dict):
                fc = payload.get("filter_config")
                if isinstance(fc, dict) and "filters" not in fc:
                    payload["filter_config"] = {"filters": fc}

            request = SyntheticBatchRequest(**payload)
        else:
            request = SyntheticBatchRequest()

        image_bytes = await file.read()
        result = generate_synthetic_billing_batch(
            sample_count=request.sample_count,
            seed=request.seed,
            prompt=request.prompt,
            mode=request.mode,
            reference_image=image_bytes,
            benchmark_sql_path=request.benchmark_sql_path,
            apply_filter=request.apply_filter,
            filter_config=request.filter_config.filters if request.filter_config else None,
            variability=request.variability,
            run_id=request.run_id,
            resume=request.resume,
            reset_outputs=request.reset_outputs,
        )
        return SyntheticBatchResponse(
            status=result["status"],
            generated_count=result["generated_count"],
            failed_count=result["failed_count"],
            skipped_count=result["skipped_count"],
            jsonl_path=result["jsonl_path"],
            pdf_count=result["pdf_count"],
            image_count=result["image_count"],
            output_paths=result["output_paths"],
            failed_samples=result["failed_samples"],
            run_issues=result["run_issues"],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Synthetic batch generation failed: {str(e)}")
