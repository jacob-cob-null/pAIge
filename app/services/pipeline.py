import os
import uuid
from typing import Optional, List, Dict
from io import BytesIO

from app.models.schemas import DocumentManifest
from app.config import settings
from app.services.schema_gen import generate_schema
from app.services.template import build_template
from app.services.data_fill import layout_data, generate_smart_data_batch
from app.services.builder import build_document
from app.services.renderer import render
from app.services.manifest import export_manifest
from sqlmodel import Session
from app.db import engine
from app.models.domain import JobRecord

def orchestrate_generation(
    prompt: Optional[str],
    reference_image: Any = None,
    mode: str = "online",
    file_path: str = None,
    apply_filter: bool = False,
    filter_config: Optional[Dict[str, float]] = None,
    count: int = 1,
    manifest: Optional[DocumentManifest] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None
) -> dict:
    
    source_manifest = manifest
    
    # Generate schema if one wasn't provided directly
    if not source_manifest:
        if not prompt and not reference_image:
            raise ValueError("Must provide either a prompt, an image, or a valid manifest.")
        source_manifest = generate_schema(
            prompt=prompt, 
            reference_image=reference_image, 
            mode=mode,
            provider=provider,
            model=model
        )
    
    # Export it and capture UUID
    manifest_id = export_manifest(source_manifest)
    
    output_files = []
    base_file_path = file_path if file_path else settings.OUTPUT_DIR
    os.makedirs(base_file_path, exist_ok=True)
    
    # Batch generate synthetic data for all requested documents at once
    placeholders = [el.content_placeholder for el in source_manifest.elements]
    smart_data_batch = generate_smart_data_batch(
        placeholders, 
        count, 
        chunk_size=50,
        provider=provider,
        model=model
    )

    # Pipeline execution loop
    for i in range(count):
        # 1. Template
        layout = build_template(source_manifest)
        
        # 2. Synthetic Data Injection
        filled_layout = layout_data(layout, smart_data_dict=smart_data_batch[i])
        
        # 3. Validation & PDF Rendering
        raw_pdf_bytes = build_document(filled_layout)
        
        # 4. Augraphy 
        if apply_filter:
            final_pdf_bytes = render(
                pdf_bytes=raw_pdf_bytes, 
                filter_config=filter_config or {"DirtyRollers": 0.3}, # default filter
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
