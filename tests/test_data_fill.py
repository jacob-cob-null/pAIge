from unittest.mock import patch, MagicMock
from app.services.template import ReportLabLayout, LayoutElement
from app.services.data_fill import generate_field_bank, resolve_placeholders

def test_generate_field_bank():
    bank = generate_field_bank("medical invoice")
    assert "patient_name" in bank
    assert "npi_number" in bank
    assert bank["document_type"] == "medical"
    
    bank_fin = generate_field_bank("bank statement")
    assert "account_number" in bank_fin
    assert bank_fin["document_type"] == "financial"

@patch("app.services.data_fill.get_llm")
def test_resolve_placeholders_success(mock_get_llm):
    # Mock LLM success
    mock_llm = MagicMock()
    mock_get_llm.return_value = mock_llm
    
    # Response content must be a JSON string as expected by parse_json_safely
    mock_response = MagicMock()
    mock_response.content = '{"patient_name": "The patient is John Doe.", "total_amount": "123.45"}'
    mock_llm.invoke.return_value = mock_response
    
    layout = ReportLabLayout(width=500, height=800, elements=[
        LayoutElement("text", 10, 20, 100, 20, "Helvetica", 12, "normal", "#000000", False, "patient_name"),
        LayoutElement("text", 10, 50, 100, 20, "Helvetica", 12, "normal", "#000000", False, "total_amount")
    ])
    field_bank = {"patient_name": "John Doe", "total_amount": "123.45"}

    filled = resolve_placeholders(layout, field_bank)
    
    assert "John Doe" in filled.elements[0].value
    assert "123.45" in filled.elements[1].value

@patch("app.services.data_fill.get_llm")
def test_resolve_placeholders_fallback(mock_get_llm):
    # Mock LLM failure to test fallback
    mock_get_llm.side_effect = Exception("LLM Error")
    
    layout = ReportLabLayout(width=500, height=800, elements=[
        LayoutElement("text", 10, 20, 100, 20, "Helvetica", 12, "normal", "#000000", False, "patient_name"),
        LayoutElement("text", 10, 50, 100, 20, "Helvetica", 12, "normal", "#000000", False, "total_amount")
    ])
    field_bank = {"patient_name": "John Doe", "total_amount": "123.45"}

    filled = resolve_placeholders(layout, field_bank)
    
    # Fallback should pull directly from field_bank
    assert filled.elements[0].value == "John Doe"
    assert filled.elements[1].value == "123.45"
