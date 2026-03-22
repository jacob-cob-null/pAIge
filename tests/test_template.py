from app.models.schemas import DocumentManifest, PageDimensions, DocumentElement
from app.services.template import build_template

def test_build_template():
    manifest = DocumentManifest(
        dimensions=PageDimensions(width=500, height=800, units="pt"),
        elements=[
            DocumentElement(type="text", x=10, y=20, w=100, h=20, content_placeholder="name")
        ]
    )
    layout = build_template(manifest)
    
    assert layout.width == 500
    assert layout.height == 800
    assert len(layout.elements) == 1
    assert layout.elements[0].placeholder == "name"
    assert layout.elements[0].type == "text"
