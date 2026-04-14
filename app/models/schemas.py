from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from app.models.filters import FilterConfig

class DocumentElement(BaseModel):
    type: str = Field(..., description="Type of element: text, table, image, line, shape, logo")
    x: float = Field(..., description="X coordinate position")
    y: float = Field(..., description="Y coordinate position")
    w: float = Field(..., description="Width of the element")
    h: float = Field(..., description="Height of the element")
    font: Optional[str] = Field("Helvetica", description="Font family")
    size: Optional[float] = Field(12.0, description="Font size in points (float accepted)")
    style: Optional[str] = Field(None, description="Additional style information (e.g., bold, italic)")
    color: str = Field("#000000", description="Hex color code (e.g., #FF5733)")
    fill: bool = Field(False, description="Whether to fill a shape or box")
    opacity: float = Field(1.0, description="Opacity of the element (0.0=Transparent, 1.0=Opaque)")
    alignment: str = Field("left", description="Horizontal alignment: left, center, right")
    content: Optional[str] = Field(None, description="Direct text content or image description")
    content_placeholder: str = Field(..., description="Placeholder data type or description (e.g. 'invoice_number')")

class PageDimensions(BaseModel):
    width: float = Field(595.27, description="Page width in points (default A4)")
    height: float = Field(841.89, description="Page height in points (default A4)")
    units: str = Field("pt", description="Measurement units")

class DocumentManifest(BaseModel):
    dimensions: PageDimensions
    elements: List[DocumentElement]

class GenerateRequest(BaseModel):
    prompt: Optional[str] = None
    # 'reference_image' is typically handled via UploadFile in FastAPI Form fields,
    # so we keep it out of the pure JSON body schema, but it represents the structure.
    mode: str = Field("online", description="LLM mode: 'online' or 'offline'")
    file_path: str = Field(..., description="Local base path to save generated documents")
    apply_filter: bool = Field(False, description="Apply Augraphy distortions")
    filter_config: Optional[FilterConfig] = Field(None, description="Augraphy filters -> intensity map")
    variability: float = Field(0.5, description="Variability range for filters (0.0=Static, 1.0=Full Random)")
    count: int = Field(1, description="Number of variants to generate")
    manifest: Optional[DocumentManifest] = None
    field_bank: Optional[Dict[str, Any]] = None

class GenerateResponse(BaseModel):
    file_paths: List[str]
    manifest_id: str


class SyntheticBatchRequest(BaseModel):
    sample_count: int = Field(60, description="Number of synthetic samples to generate")
    seed: Optional[int] = Field(None, description="Deterministic seed for reproducibility")
    prompt: Optional[str] = Field("Generate Philippine medical billing claim document")
    mode: str = Field("online", description="LLM mode: 'online' or 'offline'")
    benchmark_sql_path: str = Field("databank/Benchmark_raw.sql")
    apply_filter: bool = Field(False, description="Apply Augraphy rendering filters")
    variability: float = Field(0.5, description="Filter variability range")
    filter_config: Optional[FilterConfig] = Field(None, description="Filter intensity map")
    run_id: Optional[str] = Field(None, description="Run identifier for metadata tracking")
    resume: bool = Field(False, description="Continue from existing sample index")
    reset_outputs: bool = Field(True, description="Start fresh by clearing synthetic outputs")


class SyntheticBatchResponse(BaseModel):
    status: str
    generated_count: int
    failed_count: int
    skipped_count: int
    jsonl_path: str
    pdf_count: int
    image_count: int
    output_paths: Dict[str, str]
    failed_samples: List[Dict[str, Any]]
    run_issues: List[str] = []
