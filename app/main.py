from fastapi import FastAPI, UploadFile, File, Form
from typing import Optional
from app.models.schemas import GenerateResponse, DocumentManifest
from app.services.pipeline import orchestrate_generation

app = FastAPI(title="pAIge API", description="Synthetic Document Generation Pipeline")

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.post("/generate", response_model=GenerateResponse)
async def generate_document(
    prompt: Optional[str] = Form(None),
    mode: str = Form("online"),
    file_path: str = Form(...),
    apply_filter: bool = Form(False),
    count: int = Form(1),
    # Since fast api forms don't naturally take complex objects cleanly without JSON body wrappers
    # We will assume a JSON request or handle manifest as a JSON string and parse if necessary.
    # For now we'll match the basic arguments. Reference image upload handling would go here.
):
    result = orchestrate_generation(
        prompt=prompt,
        mode=mode,
        file_path=file_path,
        apply_filter=apply_filter,
        count=count,
        manifest=None 
    )
    
    return GenerateResponse(file_paths=result["file_paths"], manifest_id=result["manifest_id"])
