import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from app.main import app
from app.models.schemas import GenerateRequest, GenerateResponse

client = TestClient(app)

@pytest.fixture
def mock_generate_request():
    return {
        "prompt": "Test invoice",
        "file_path": "outputs/test",
        "count": 1,
        "mode": "online",
        "apply_filter": False
    }

@patch("app.main.orchestrate_generation")
def test_generate_endpoint_success(mock_orchestrate, mock_generate_request):
    mock_orchestrate.return_value = {
        "file_paths": ["outputs/test/uuid_1.pdf"],
        "manifest_id": "uuid-123"
    }
    
    response = client.post("/generate", json=mock_generate_request)
    
    assert response.status_code == 200
    data = response.json()
    assert data["manifest_id"] == "uuid-123"
    assert "outputs/test/uuid_1.pdf" in data["file_paths"]
    
    mock_orchestrate.assert_called_once()

@patch("app.main.orchestrate_generation")
def test_generate_endpoint_validation_error(mock_orchestrate):
    # Missing required field 'file_path'
    invalid_request = {
        "prompt": "Test invoice"
    }
    
    response = client.post("/generate", json=invalid_request)
    assert response.status_code == 422 # FastAPI validation error

@patch("app.main.orchestrate_generation")
def test_generate_endpoint_value_error(mock_orchestrate, mock_generate_request):
    mock_orchestrate.side_value = ValueError("Invalid prompt")
    mock_orchestrate.side_effect = ValueError("Invalid prompt")
    
    response = client.post("/generate", json=mock_generate_request)
    assert response.status_code == 400
    assert "Invalid prompt" in response.json()["detail"]

from app.utils.errors import SchemaGenerationError

@patch("app.main.orchestrate_generation")
def test_generate_endpoint_schema_error(mock_orchestrate, mock_generate_request):
    mock_orchestrate.side_effect = SchemaGenerationError("LLM failed", attempt=3)
    
    response = client.post("/generate", json=mock_generate_request)
    assert response.status_code == 422
    assert "LLM Schema Generation failed" in response.json()["detail"]

def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
