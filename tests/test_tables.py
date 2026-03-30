import pytest
from app.services.template import ReportLabLayout, LayoutElement
from app.services.builder import build_document
import os

def test_build_document_with_table():
    # Setup elements
    table_val = [
        ["Header A", "Header B", "Header C"],
        ["Row 1 Col A", "Row 1 Col B", "Row 1 Col C"],
        ["Row 2 Col A", "Row 2 Col B", "Row 2 Col C"]
    ]
    
    el = LayoutElement(
        type_="table",
        x=36, y=100, w=540, h=100,
        font="Helvetica", size=10,
        style="normal", color="#1D4E89",
        fill=True,
        placeholder="items_table"
    )
    el.value = table_val
    
    layout = ReportLabLayout(width=612, height=792, elements=[el])
    
    # Execution
    pdf_bytes = build_document(layout)
    
    # Assertion
    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF")
    
    # Save a temporary copy to verify manually if needed
    with open("outputs/pytest_table_test.pdf", "wb") as f:
        f.write(pdf_bytes)

def test_build_document_with_stringified_table():
    # LLM might return a JSON string
    table_val = '[["Header", "Content"], ["Item 1", "Val 1"]]'
    
    el = LayoutElement(
        type_="table",
        x=36, y=100, w=540, h=100,
        font="Helvetica", size=10,
        style="normal", color="#000000",
        fill=False,
        placeholder="items_table"
    )
    el.value = table_val
    
    layout = ReportLabLayout(width=612, height=792, elements=[el])
    
    # Execution
    pdf_bytes = build_document(layout)
    
    # Assertion
    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF")
