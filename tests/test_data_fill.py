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

def test_resolve_placeholders_fallback():
    # Test that it falls back to direct mapping if LLM is not used/fails
    layout = ReportLabLayout(width=500, height=800, elements=[
        LayoutElement("text", 10, 20, 100, 20, "Helvetica", 12, "normal", "#000000", False, "patient_name"),
        LayoutElement("text", 10, 50, 100, 20, "Helvetica", 12, "normal", "#000000", False, "total_amount")
    ])
    field_bank = {"patient_name": "John Doe", "total_amount": "123.45"}

    
    # We expect the fallback logic in resolve_placeholders to work even without an LLM mock here
    # (though it might print a failure message for the LLM call)
    filled = resolve_placeholders(layout, field_bank)
    
    assert filled.elements[0].value == "John Doe"
    assert filled.elements[1].value == "123.45"

