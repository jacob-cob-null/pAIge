import os
import json
import pytest
from app.services.manifest import export_manifest
from app.models.schemas import DocumentManifest

@pytest.fixture
def mock_manifest():
    return DocumentManifest(
        dimensions={"width": 595.27, "height": 841.89, "units": "pt"},
        elements=[{
             "type": "text", "x": 100, "y": 100, "w": 200, "h": 50,
             "font": "Helvetica", "size": 12, "style": None, "content_placeholder": "title"
        }]
    )

def test_export_manifest_creates_file(mock_manifest, tmp_path):
    output_dir = str(tmp_path)
    manifest_id = export_manifest(mock_manifest, output_dir=output_dir)
    
    expected_file = os.path.join(output_dir, f"{manifest_id}.json")
    assert os.path.exists(expected_file)
    
    with open(expected_file, "r", encoding="utf-8") as f:
        data = json.load(f)
        assert data["dimensions"]["width"] == 595.27
        assert len(data["elements"]) == 1
        assert data["elements"][0]["type"] == "text"
