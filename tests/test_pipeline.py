import pytest
from unittest.mock import patch, MagicMock

from app.services.pipeline import orchestrate_generation
from app.models.schemas import DocumentManifest

@pytest.fixture
def mock_manifest():
    return DocumentManifest(
        dimensions={"width": 600, "height": 800, "units": "pt"},
        elements=[]
    )

@patch("app.services.pipeline.Session")
@patch("app.services.pipeline.generate_field_bank")
@patch("app.services.pipeline.export_manifest")
@patch("app.services.pipeline.generate_schema")
@patch("app.services.pipeline.build_template")
@patch("app.services.pipeline.resolve_placeholders")
@patch("app.services.pipeline.build_document")
@patch("app.services.pipeline.render")
@patch("builtins.open")
@patch("os.makedirs")
def test_pipeline_with_manifest(
    mock_makedirs, mock_open, mock_render, mock_build, mock_resolve, 
    mock_template, mock_generate, mock_export, mock_field_bank, mock_session, mock_manifest
):
    mock_export.return_value = "custom-uuid"
    mock_build.return_value = b"%PDF"
    mock_field_bank.return_value = {"id": 1}
    mock_resolve.return_value = mock_manifest # Just return manifest for test
    
    result = orchestrate_generation(
        prompt="test prompt",
        manifest=mock_manifest,
        file_path="mock/path",
        count=2
    )
    
    mock_field_bank.assert_called_once_with("test prompt")
    mock_export.assert_called_once_with(mock_manifest)
    
    assert mock_template.call_count == 2
    assert mock_resolve.call_count == 2
    assert mock_build.call_count == 2
    
    # Saved 2 files
    assert mock_open.call_count == 2
    
    assert result["manifest_id"] == "custom-uuid"
    assert len(result["file_paths"]) == 2

@patch("app.services.pipeline.Session")
@patch("app.services.pipeline.generate_field_bank")
@patch("app.services.pipeline.export_manifest")
@patch("app.services.pipeline.generate_schema")
@patch("app.services.pipeline.build_template")
@patch("app.services.pipeline.resolve_placeholders")
@patch("app.services.pipeline.build_document")
@patch("app.services.pipeline.render")
@patch("builtins.open")
def test_pipeline_with_prompt_and_filter(
    mock_open, mock_render, mock_build, mock_resolve, 
    mock_template, mock_generate, mock_export, mock_field_bank, mock_session, mock_manifest
):
    mock_generate.return_value = mock_manifest
    mock_export.return_value = "custom-uuid2"
    mock_build.return_value = b"%PDF"
    mock_render.return_value = b"%PDF augmented"
    mock_field_bank.return_value = {"id": 1}
    mock_resolve.return_value = mock_manifest
    
    result = orchestrate_generation(
        prompt="Generate invoice",
        apply_filter=True,
    )
    
    mock_field_bank.assert_called_once_with("Generate invoice")
    mock_generate.assert_called_once()
    mock_render.assert_called_once()
    
    assert result["manifest_id"] == "custom-uuid2"
    assert len(result["file_paths"]) == 1

