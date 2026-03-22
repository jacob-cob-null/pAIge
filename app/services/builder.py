import io
from reportlab.pdfgen import canvas
from reportlab.lib.colors import black
from app.services.template import ReportLabLayout

def build_document(filled_layout: ReportLabLayout) -> bytes:
    """
    Renders the filled layout to PDF bytes.
    """
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(filled_layout.width, filled_layout.height))
    
    # ReportLab y=0 is at the bottom. The standard manifest might define y=0 from top.
    # We will assume native reportlab coords for now, but in reality 
    # we might need y = filled_layout.height - el.y
    
    for el in filled_layout.elements:
        if el.type.lower() == "text":
            try:
                c.setFont(el.font, el.size)
            except Exception:
                # Fallback if font missing
                c.setFont("Helvetica", el.size)
            
            # Handle text wrapping
            text = str(el.value)
            # Make sure we have a width to wrap against
            max_width = getattr(el, 'w', 0)
            
            if max_width > 0:
                words = text.split()
                lines = []
                current_line = ""
                
                for word in words:
                    test_line = current_line + " " + word if current_line else word
                    if c.stringWidth(test_line, el.font, el.size) <= max_width:
                        current_line = test_line
                    else:
                        if current_line:
                            lines.append(current_line)
                        current_line = word
                if current_line:
                    lines.append(current_line)
                
                y_offset = el.y
                for line in lines:
                    c.drawString(el.x, y_offset, line)
                    y_offset -= (el.size * 1.2) # Move down 1.2x font size for next line
            else:
                # Fallback if no valid width is provided
                c.drawString(el.x, el.y, text)
        elif el.type.lower() == "line":
            c.setStrokeColor(black)
            c.line(el.x, el.y, el.x + el.w, el.y + el.h)
        elif el.type.lower() == "shape":
            c.setStrokeColor(black)
            c.rect(el.x, el.y, el.w, el.h, stroke=1, fill=0)
        elif el.type.lower() == "image":
            # For images, we would handle paths, but for mock, draw a rect
            c.setStrokeColor(black)
            c.rect(el.x, el.y, el.w, el.h, stroke=1, fill=0)
            c.drawString(el.x + 5, el.y + el.h/2, "[IMAGE PLACEHOLDER]")
            
    c.showPage()
    c.save()
    return buffer.getvalue()
