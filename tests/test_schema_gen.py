import pytest
from unittest.mock import patch
from app.services.schema_gen import generate_schema
from app.models.schemas import DocumentManifest
from app.utils.errors import SchemaGenerationError

@patch("app.services.schema_gen.query_model")
def test_schema_gen_success(mock_query_model):
    mock_query_model.return_value = '{"dimensions": {"width": 100, "height": 100, "units": "pt"}, "elements": []}'
    
    manifest = generate_schema(prompt="Make a blank page")
    assert isinstance(manifest, DocumentManifest)
    assert mock_query_model.call_count == 1

@patch("app.services.schema_gen.query_model")
def test_schema_gen_auditor_retry_success(mock_query_model):
    mock_query_model.side_effect = [
        '{"invalid": "json"', 
        '{"dimensions": {"width": 100, "height": 100, "units": "pt"}, "elements": []}'
    ]
    
    manifest = generate_schema(prompt="Make a blank page")
    assert isinstance(manifest, DocumentManifest)
    assert mock_query_model.call_count == 2

@patch("app.services.schema_gen.query_model")
def test_schema_gen_exhaustion(mock_query_model):
    mock_query_model.return_value = '{"bad": "data"}'
    
    with pytest.raises(SchemaGenerationError) as exc_info:
        generate_schema(prompt="Fail me")
        
    assert exc_info.value.attempt == 3 
    assert mock_query_model.call_count == 4 
