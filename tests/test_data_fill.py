from app.services.template import ReportLabLayout, LayoutElement
from app.services.data_fill import layout_data

def test_layout_data():
    layout = ReportLabLayout(width=500, height=800, elements=[
        LayoutElement("text", 10, 20, 100, 20, "Helvetica", 12, None, "name"),
        LayoutElement("text", 10, 50, 100, 20, "Helvetica", 12, None, "amount")
    ])
    
    # Assert they are empty before
    assert layout.elements[0].value == ""
    
    filled = layout_data(layout)
    
    assert filled.elements[0].value != ""
    assert isinstance(filled.elements[0].value, str)
    assert "$" in str(filled.elements[1].value)
