import pytest
from pydantic import ValidationError

from app.config import settings
from app.models.schemas import DocumentElement, PageDimensions, DocumentManifest
from app.models.filters import FilterConfig
from app.utils.errors import PaigeError, SchemaGenerationError

def test_config_defaults():
    assert settings.DEFAULT_LLM_MODE == "online"
    assert settings.DEFAULT_DPI == 300
    assert settings.MAX_AUDITOR_RETRIES == 3

def test_document_manifest_validation():
    # Build valid manifest
    dims_data = {"width": 600, "height": 800, "units": "pt"}
    elem_data = {
        "type": "text", "x": 10, "y": 20, "w": 100, "h": 50, 
        "content_placeholder": "company_name"
    }
    manifest = DocumentManifest(dimensions=dims_data, elements=[elem_data])
    
    assert manifest.dimensions.width == 600
    assert len(manifest.elements) == 1
    assert manifest.elements[0].type == "text"
    assert manifest.elements[0].font == "Helvetica"  # Check default

def test_document_manifest_invalid_data():
    # Missing required 'content_placeholder' field
    with pytest.raises(ValidationError):
        dim = PageDimensions(width=600, height=800, units="pt")
        DocumentElement(type="text", x=0, y=0, w=100, h=100) # Throws Error

def test_filter_config_validation():
    # Valid augraphy filter names and intensities
    config = FilterConfig(filters={"WaterMark": 0.5, "InkBleed": 0.9})
    assert config.filters["WaterMark"] == 0.5

def test_filter_config_invalid_name():
    # Rejects an unknown filter
    with pytest.raises(ValidationError) as exc_info:
        FilterConfig(filters={"FakeFilterClass": 0.5})
    assert "Invalid filter name" in str(exc_info.value)

def test_filter_config_invalid_intensity():
    # Rejects intensity > 1.0 or < 0.0
    with pytest.raises(ValidationError) as exc_info:
        FilterConfig(filters={"WaterMark": 1.5})
    assert "Intensity for WaterMark must be between 0.0 and 1.0" in str(exc_info.value)

def test_custom_errors():
    try:
        raise SchemaGenerationError("LLM failed", attempt=2)
    except SchemaGenerationError as e:
        assert isinstance(e, PaigeError)
        assert e.attempt == 2
        assert str(e) == "LLM failed"
