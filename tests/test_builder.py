from app.services.template import ReportLabLayout, LayoutElement
from app.services.builder import build_document

def test_build_document():
    layout = ReportLabLayout(width=500, height=800, elements=[
        LayoutElement("text", 10, 20, 100, 20, "Helvetica", 12, "normal", "#000000", False, "name")
    ])
    layout.elements[0].value = "John Doe"

    
    pdf_bytes = build_document(layout)
    
    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF")
