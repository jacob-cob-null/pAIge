import io
import logging
from reportlab.pdfgen import canvas
from reportlab.lib.colors import black, HexColor, white
from reportlab.platypus import Table, TableStyle, Paragraph
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from app.services.template import ReportLabLayout
import json

logger = logging.getLogger(__name__)


def _smart_col_widths(table_width: float, num_cols: int, hint_weights: list = None) -> list:
    """
    Returns column widths in points for a table.
    Uses parsed hint_weights if available, otherwise applies sensible defaults
    based on column count (avoids the naive equal-split for 2-col label/value tables).
    """
    if hint_weights and len(hint_weights) == num_cols:
        total = sum(hint_weights)
        return [(w / total) * table_width for w in hint_weights]

    # Sensible defaults by column count
    if num_cols == 1:
        ratios = [1.0]
    elif num_cols == 2:
        ratios = [0.68, 0.32]   # Wide label col, narrower value col
    elif num_cols == 3:
        ratios = [0.50, 0.30, 0.20]
    elif num_cols == 4:
        ratios = [0.35, 0.25, 0.20, 0.20]
    else:
        ratios = [1.0 / num_cols] * num_cols

    return [r * table_width for r in ratios]

def _luminance(hex_color: str) -> float:
    """Returns perceptual luminance (0-255) of a hex color string."""
    try:
        h = hex_color.lstrip('#')
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return 0.299 * r + 0.587 * g + 0.114 * b
    except Exception:
        return 0.0


def _safe_text_color(el_color, hex_str: str, is_filled: bool):
    """
    For non-filled text elements, always render in near-black (#1A1A1A).
    The vision model frequently copies brand/accent colors from the document
    onto text elements. Since this pipeline generates monochrome training data,
    we ignore any LLM-assigned color on non-filled text.
    Filled elements (text on colored shapes) keep their color so white-on-dark
    headers still render correctly.
    """
    if not is_filled:
        return HexColor("#1A1A1A")
    return el_color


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
    
    # Prevent vertical overlap by tracking the previously-drawn element bottom
    prev_bottom_rl = filled_layout.height
    min_gap = 6  # points of safe spacing between stacked elements

    for el in filled_layout.elements:
        el_color = get_color(el.color)
        
        if el.type.lower() in ["text", "string"]:
            # Use a safe text color: override bright accent colors on non-filled elements
            text_color = _safe_text_color(el_color, el.color or "#000000", el.fill)
            c.setFillColor(text_color)
            
            resolved_font = el.font
            try:
                c.setFont(resolved_font, el.size)
            except Exception:
                resolved_font = "Helvetica"
                c.setFont(resolved_font, el.size)
            
            # Handle text wrapping and compute actual content height so we can
            # avoid vertical overlaps with following elements.
            text = str(el.value or el.placeholder)  # Fallback to placeholder if value empty

            # Make sure we have a width to wrap against
            max_width = getattr(el, 'w', 0)
            if max_width <= 0:
                max_width = filled_layout.width - el.x - 36

            # --- SINGLE-LINE AUTO-SCALE ---
            is_single_line = el.h > 0 and el.h <= el.size * 2.2
            full_text_width = c.stringWidth(text, resolved_font, el.size)

            content_height = el.h if el.h and el.h > 0 else (el.size * 1.2)

            if is_single_line and full_text_width > max_width:
                # Binary-shrink font size until text fits, minimum 6pt
                shrunk_size = el.size
                while shrunk_size > 6 and c.stringWidth(text, resolved_font, shrunk_size) > max_width:
                    shrunk_size -= 0.5
                # Use shrunk height as the content height for overlap checks
                content_height = max(el.h if el.h and el.h > 0 else 0, shrunk_size * 1.2)
                c.setFont(resolved_font, shrunk_size)
                y_offset = filled_layout.height - el.y - (shrunk_size * 0.8)
                line_width = c.stringWidth(text, resolved_font, shrunk_size)
                draw_x = el.x
                if el.alignment == "center":
                    draw_x = el.x + (el.w - line_width) / 2
                elif el.alignment == "right":
                    draw_x = el.x + (el.w - line_width)
                # If this element would overlap the previous one, nudge it down
                curr_top_rl = filled_layout.height - el.y
                if curr_top_rl > prev_bottom_rl - min_gap:
                    new_top_rl = prev_bottom_rl - min_gap
                    el.y = filled_layout.height - new_top_rl
                    y_offset = filled_layout.height - el.y - (shrunk_size * 0.8)
                    curr_top_rl = new_top_rl
                c.drawString(draw_x, y_offset, text)
                # Update prev_bottom_rl for next element
                prev_bottom_rl = curr_top_rl - content_height
                continue  # skip the wrap loop below

            # --- MULTI-LINE WRAP ---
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

            # Compute content height and ensure we don't draw past the element box
            content_height = max(el.h if el.h and el.h > 0 else 0, len(lines) * el.size * 1.2)

            # If this element would overlap the previous one, nudge it down
            curr_top_rl = filled_layout.height - el.y
            if curr_top_rl > prev_bottom_rl - min_gap:
                new_top_rl = prev_bottom_rl - min_gap
                el.y = filled_layout.height - new_top_rl
                curr_top_rl = new_top_rl

            y_offset = filled_layout.height - el.y - (el.size * 0.8)
            # The element's bottom boundary in ReportLab coords (y increases upward in ReportLab).
            min_y_boundary = filled_layout.height - el.y - el.h

            for line in lines:
                # Stop if the next line would render below the element's declared bottom
                if y_offset < min_y_boundary:
                    break
                line_width = c.stringWidth(line, resolved_font, el.size)
                draw_x = el.x
                if el.alignment == "center":
                    draw_x = el.x + (el.w - line_width) / 2
                elif el.alignment == "right":
                    draw_x = el.x + (el.w - line_width)

                c.drawString(draw_x, y_offset, line)
                y_offset -= (el.size * 1.2)

            # Update prev_bottom_rl for next element
            prev_bottom_rl = curr_top_rl - content_height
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
            # el.value should be a list of lists.
            # Parse strings: try JSON first, then Python literal_eval (handles single-quoted strings
            # returned by the Filler LLM), then fall back to a single-cell table.
            table_data = el.value
            if isinstance(table_data, str):
                try:
                    table_data = json.loads(table_data)
                except Exception:
                    try:
                        import ast
                        table_data = ast.literal_eval(table_data)
                    except Exception:
                        logger.warning(f"Could not parse table data string, rendering as single cell.")
                        table_data = [[table_data]]
            
            if not isinstance(table_data, list) or not table_data:
                table_data = [["[EMPTY TABLE]"]]
            
            # Ensure all rows are lists and wrap content in Paragraphs for better rendering
            styles = getSampleStyleSheet()
            # Body cells always render in near-black regardless of brand color;
            # the brand color (el_color) is reserved for the header row + grid lines.
            cell_style = ParagraphStyle(
                'TableCell',
                parent=styles['Normal'],
                fontName=el.font or 'Helvetica',
                fontSize=el.size or 10,
                textColor=HexColor("#1A1A1A"),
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
            
            # Calculate column widths from hint or smart defaults
            num_cols = len(formatted_data[0]) if formatted_data and formatted_data[0] else 1
            hint_weights = None
            if el.placeholder and "columns:" in el.placeholder:
                try:
                    import re
                    match = re.search(r'columns:\s*\[(.*?)\]', el.placeholder)
                    if match:
                        parsed = [float(x.strip()) for x in match.group(1).split(',')]
                        if len(parsed) == num_cols:
                            hint_weights = parsed
                except Exception as e:
                    logger.debug(f"Failed to parse column weight hints: {e}")

            col_widths = _smart_col_widths(el.w, num_cols, hint_weights)

            # Create ReportLab Table
            t = Table(formatted_data, colWidths=col_widths)
            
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

            # Wrap to determine actual table height and avoid overlaps
            tw, th = t.wrap(el.w, el.h)
            content_height = th if th and th > 0 else el.h

            # If the table would overlap the previously drawn element, nudge it down
            curr_top_rl = filled_layout.height - el.y
            if curr_top_rl > prev_bottom_rl - min_gap:
                new_top_rl = prev_bottom_rl - min_gap
                el.y = filled_layout.height - new_top_rl
                curr_top_rl = new_top_rl

            rl_y = filled_layout.height - el.y - th
            t.drawOn(c, el.x, rl_y)

            # Update prev_bottom_rl for next element
            prev_bottom_rl = curr_top_rl - content_height

        elif el.type.lower() == "logo":
            # Render a generic seal/logo placeholder (two concentric circles).
            # Always use a dark color so the circles are visible on white backgrounds.
            logo_hex = el.color or "#000000"
            logo_color = get_color(logo_hex) if _luminance(logo_hex) <= 200 else black
            rl_y = filled_layout.height - el.y - el.h
            center_x = el.x + el.w / 2
            center_y = rl_y + el.h / 2
            outer_r = min(el.w, el.h) / 2
            inner_r = outer_r * 0.55
            c.setStrokeColor(logo_color)
            c.setLineWidth(1.5)
            c.circle(center_x, center_y, outer_r, stroke=1, fill=0)
            c.circle(center_x, center_y, inner_r, stroke=1, fill=0)
            c.setFillColor(logo_color)
            label_size = max(6, min(int(outer_r * 0.35), 9))
            c.setFont("Helvetica-Bold", label_size)
            c.drawCentredString(center_x, center_y - label_size * 0.4, "LOGO")
        elif el.type.lower() == "image":
            # Generic image placeholder: bordered box with diagonal cross-lines
            rl_y = filled_layout.height - el.y - el.h
            c.setStrokeColor(el_color)
            c.setLineWidth(0.75)
            c.rect(el.x, rl_y, el.w, el.h, stroke=1, fill=0)
            c.line(el.x, rl_y, el.x + el.w, rl_y + el.h)
            c.line(el.x + el.w, rl_y, el.x, rl_y + el.h)
            c.setFillColor(el_color)
            label_size = max(7, min(el.size or 9, 10))
            c.setFont("Helvetica", label_size)
            c.drawCentredString(el.x + el.w / 2, rl_y + el.h / 2 - label_size * 0.4, "[IMAGE]")
            
    c.showPage()
    c.save()
    return buffer.getvalue()
