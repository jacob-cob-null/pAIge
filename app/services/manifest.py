import json
import os
import uuid
from typing import Dict, Any

from app.config import settings
from app.models.schemas import DocumentManifest

def export_manifest(manifest: DocumentManifest, output_dir: str = None) -> str:
    """
    Assigns a UUID, writes manifest to disk as JSON, returns the UUID for reproducibility.
    Provides local storage backing for Phase 4, to be updated to SQLite ORM in Phase 6.
    """
    manifest_id = str(uuid.uuid4())
    
    base_dir = output_dir if output_dir else settings.MANIFEST_DIR
    os.makedirs(base_dir, exist_ok=True)
    
    file_path = os.path.join(base_dir, f"{manifest_id}.json")
    
    with open(file_path, "w", encoding="utf-8") as f:
        # Pydantic v2 `model_dump` serialization
        json.dump(manifest.model_dump(), f, indent=2)
        
    return manifest_id
