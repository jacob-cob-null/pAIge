from app.models.schemas import DocumentManifest

class LayoutElement:
    def __init__(self, type_: str, x: float, y: float, w: float, h: float, font: str, size: float, style: str, color: str, fill: bool, placeholder: str, alignment: str = "left", source_content: str = ""):
        self.type = type_
        self.x = x
        self.y = y
        self.w = w
        self.h = h
        self.font = font
        self.size = size
        self.style = style
        self.color = color
        self.fill = fill
        self.placeholder = placeholder
        self.alignment = alignment
        self.source_content = source_content  # Original text extracted from image
        self.value = ""

class ReportLabLayout:
    def __init__(self, width: float, height: float, elements: list[LayoutElement]):
        self.width = width
        self.height = height
        self.elements = elements

def build_template(manifest: DocumentManifest) -> ReportLabLayout:
    """
    Translates manifest elements into layout objects.
    """
    elements = []
    # Force top-to-bottom initialization regardless of the JSON generator's order
    for el in sorted(manifest.elements, key=lambda e: e.y):
        elements.append(LayoutElement(
            type_=el.type,
            x=el.x,
            y=el.y,
            w=el.w,
            h=el.h,
            font=el.font or "Helvetica",
            size=el.size or 12.0,
            style=el.style,
            color=el.color or "#000000",
            fill=el.fill or False,
            placeholder=el.content_placeholder,
            alignment=getattr(el, 'alignment', 'left'),
            source_content=el.content or ""
        ))
    return ReportLabLayout(manifest.dimensions.width, manifest.dimensions.height, elements)
