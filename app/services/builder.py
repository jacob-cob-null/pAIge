import io
from reportlab.pdfgen import canvas
from reportlab.lib.colors import black, HexColor, white
from reportlab.platypus import Table, TableStyle, Paragraph
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from app.services.template import ReportLabLayout
import json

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
        elif el.type.lower() == "table":
            # el.value should be a list of lists. If it's a string, try to parse it as JSON.
            table_data = el.value
            if isinstance(table_data, str):
                try:
                    table_data = json.loads(table_data)
                except Exception:
                    # Fallback: Treat string as a single cell if parsing fails
                    table_data = [[table_data]]
            
            if not isinstance(table_data, list) or not table_data:
                table_data = [["[EMPTY TABLE]"]]
            
            # Ensure all rows are lists and wrap content in Paragraphs for better rendering
            styles = getSampleStyleSheet()
            cell_style = ParagraphStyle(
                'TableCell',
                parent=styles['Normal'],
                fontName=el.font or 'Helvetica',
                fontSize=el.size or 10,
                textColor=el_color,
                leading=(el.size or 10) * 1.2
            )
            header_style = ParagraphStyle(
                'TableHeader',
                parent=cell_style,
                fontName='Helvetica-Bold',
                textColor=white
            )

            formatted_data = []
            for i, row in enumerate(table_data):
                current_row = []
                is_header = (i == 0)
                active_style = header_style if is_header else cell_style
                
                if isinstance(row, list):
                    for item in row:
                        current_row.append(Paragraph(str(item), active_style))
                else:
                    current_row.append(Paragraph(str(row), active_style))
                formatted_data.append(current_row)
            
            # Create ReportLab Table
            # x, y are top-left. We need to calculate bottom-up rl_y.
            # Table height is dynamic unless we fix it.
            t = Table(formatted_data, colWidths=el.w / len(formatted_data[0]) if formatted_data[0] else None)
            
            style_cmds = [
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('GRID', (0, 0), (-1, -1), 0.5, el_color),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]
            
            # Header styling (first row)
            style_cmds.append(('BACKGROUND', (0, 0), (-1, 0), el_color))
            
            # Alternating row colors ONLY if el.fill is True
            if el.fill:
                # Use a light version of the color if possible, or a default light gray
                # For now, let's use a 10% opacity version of the brand color or #F2F2F2
                bg_color = HexColor("#F2F2F2")
                for i in range(1, len(formatted_data)):
                    if i % 2 == 0:
                        style_cmds.append(('BACKGROUND', (0, i), (-1, i), bg_color))

            t.setStyle(TableStyle(style_cmds))
            
            # Wrap and draw
            tw, th = t.wrap(el.w, el.h)
            rl_y = filled_layout.height - el.y - th
            t.drawOn(c, el.x, rl_y)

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
