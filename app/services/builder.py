import io
from reportlab.pdfgen import canvas
from reportlab.lib.colors import black, HexColor
from app.services.template import ReportLabLayout

def get_color(color_str: str):
    try:
        if color_str.startswith("#"):
            return HexColor(color_str)
        return black
    except Exception:
        return black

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
        el_color = get_color(el.color)
        
        if el.type.lower() in ["text", "string"]:
            c.setFillColor(el_color)
            
            resolved_font = el.font
            try:
                c.setFont(resolved_font, el.size)
            except Exception:
                resolved_font = "Helvetica"
                c.setFont(resolved_font, el.size)
            
            # Handle text wrapping
            text = str(el.value or el.placeholder) # Fallback to placeholder if value empty
            
            # Make sure we have a width to wrap against
            max_width = getattr(el, 'w', 0)
            if max_width <= 0:
                # Default max width leaves a 36pt right margin
                max_width = filled_layout.width - el.x - 36
            
            words = text.split()
            lines = []
            current_line = ""
            
            for word in words:
                test_line = current_line + " " + word if current_line else word
                if c.stringWidth(test_line, resolved_font, el.size) <= max_width:
                    current_line = test_line
                else:
                    if current_line:
                        lines.append(current_line)
                    current_line = word
            if current_line:
                lines.append(current_line)
            
            # Start at the top of the element box and move down
            # y_offset should be the baseline of the first line
            # Convert top-down el.y to bottom-up ReportLab y
            y_offset = filled_layout.height - el.y - (el.size * 0.8)
            
            for line in lines:
                c.drawString(el.x, y_offset, line)
                y_offset -= (el.size * 1.2)
        elif el.type.lower() == "line":
            c.setStrokeColor(el_color)
            c.setLineWidth(el.h)
            rl_y = filled_layout.height - el.y
            c.line(el.x, rl_y, el.x + el.w, rl_y)
        elif el.type.lower() == "shape":
            rl_y = filled_layout.height - el.y - el.h
            if el.fill:
                c.setFillColor(el_color)
                c.rect(el.x, rl_y, el.w, el.h, stroke=0, fill=1)
            else:
                c.setStrokeColor(el_color)
                c.rect(el.x, rl_y, el.w, el.h, stroke=1, fill=0)
        elif el.type.lower() == "image":
            # For images, we would handle paths, but for mock, draw a rect
            rl_y = filled_layout.height - el.y - el.h
            c.setStrokeColor(el_color)
            c.rect(el.x, rl_y, el.w, el.h, stroke=1, fill=0)
            c.setFillColor(el_color)
            c.drawString(el.x + 5, rl_y + el.h/2, "[IMAGE PLACEHOLDER]")
            
    c.showPage()
    c.save()
    return buffer.getvalue()
