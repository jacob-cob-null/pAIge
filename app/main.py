from fastapi import FastAPI, UploadFile, File, Form
from typing import Optional
from app.models.schemas import GenerateResponse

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
):
    # TODO: Implement full pipeline execution
    # For now, returning stub
    return GenerateResponse(file_paths=[], manifest_id="test-id")
