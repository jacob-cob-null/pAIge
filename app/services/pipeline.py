import os
import uuid
from typing import Optional, List, Dict
from io import BytesIO

from app.models.schemas import DocumentManifest
from app.config import settings
from app.services.schema_gen import generate_schema
from app.services.template import build_template
from app.services.data_fill import generate_field_bank, resolve_placeholders
from app.services.builder import build_document
from app.services.renderer import render
from app.services.manifest import export_manifest
from sqlmodel import Session
from app.db import engine
from app.models.domain import JobRecord
from typing import Any

def orchestrate_generation(
    prompt: Optional[str],
    reference_image: Any = None,
    mode: str = "online",
    file_path: str = None,
    apply_filter: bool = False,
    filter_config: Optional[Dict[str, float]] = None,
    variability: float = 0.5,
    count: int = 1,
    manifest: Optional[DocumentManifest] = None,
    field_bank: Optional[Dict[str, Any]] = None
) -> dict:
    
    source_manifest = manifest
    
    # Stage 1: Atomic Value Generation (Faker-first)
    if not field_bank:
        field_bank = generate_field_bank(prompt)
    
    # Stage 2: Schema Generation (Architect)
    if not source_manifest:
        if not prompt and not reference_image:
            raise ValueError("Must provide either a prompt, an image, or a valid manifest.")
        source_manifest = generate_schema(
            prompt=prompt, 
            reference_image=reference_image, 
            mode=mode,
            field_bank=field_bank
        )
    
    # Stage 3: Export Manifest
    manifest_id = export_manifest(source_manifest)
    
    output_files = []
    base_file_path = file_path if file_path else settings.OUTPUT_DIR
    os.makedirs(base_file_path, exist_ok=True)
    
    # Pipeline execution loop
    for i in range(count):
        # Stage 4: Template Building
        layout = build_template(source_manifest)
        
        # Stage 5: Placeholder Resolution (Filler)
        filled_layout = resolve_placeholders(layout, field_bank)
        
        # Stage 6: PDF Rendering
        raw_pdf_bytes = build_document(filled_layout)
        
        # Stage 7: Augraphy (Optional)
        if apply_filter:
            # Handle both dict and FilterConfig object
            actual_filters = filter_config.filters if hasattr(filter_config, 'filters') else (filter_config or {"DirtyRollers": 0.3})
            final_pdf_bytes = render(
                pdf_bytes=raw_pdf_bytes, 
                filter_config=actual_filters,
                variability=variability,
                dpi=settings.DEFAULT_DPI
            )
        else:
            final_pdf_bytes = raw_pdf_bytes
            
        # Write to disk
        out_filename = f"{manifest_id}_{i+1}.pdf"
        out_full_path = os.path.join(base_file_path, out_filename)
        
        with open(out_full_path, "wb") as f:
            f.write(final_pdf_bytes)
            
        output_files.append(out_full_path)

        
    # Commit job run to the local tracking database
    record = JobRecord(
        id=manifest_id,
        prompt=prompt,
        file_paths=output_files,
        status="completed"
    )
    with Session(engine) as session:
        session.add(record)
        session.commit()
        
    return {
        "file_paths": output_files,
        "manifest_id": manifest_id
    }
