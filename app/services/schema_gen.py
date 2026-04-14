import json
import re
import logging
from pydantic import ValidationError
from app.models.schemas import DocumentManifest, DocumentElement
from app.utils.errors import SchemaGenerationError
from app.utils.helpers import clean_json_response, repair_json
from app.services.vision import process_image_for_llm
from app.llm.client import query_model, Persona
from app.config import settings

logger = logging.getLogger(__name__)

# Removed local clean_json_response, now using app.utils.helpers.clean_json_response

def _sanitize_placeholder(raw: str) -> str:
    """
    Converts raw LLM text in content_placeholder to a valid snake_case key.
    e.g. 'Name of Patient: Juan dela Cruz' -> 'name_of_patient_juan_dela_cruz'
    Strips the | columns: hint before sanitizing.
    """
    if not raw:
        return raw
    # Preserve any column hint — sanitize only the key part
    parts = raw.split('|', 1)
    key_part = parts[0]
    hint_part = f" | {parts[1]}" if len(parts) > 1 else ""

    # Lowercase, replace non-alphanumeric runs with underscores
    slug = re.sub(r'[^a-z0-9]+', '_', key_part.lower().strip())
    slug = slug.strip('_')  # Remove leading/trailing underscores
    return slug + hint_part


def normalize_vision_layout(manifest: DocumentManifest) -> DocumentManifest:
    """
    Scales coordinates AND font sizes from 1000x1000 normalized grid to 612x792 points.
    Font sizes emitted by the Vision LLM are relative to the 1000-unit page height;
    they must be scaled by 0.792 to match the physical 792pt page.
    """
    if manifest.dimensions.units != "normalized":
        return manifest

    logger.info("Normalizing vision layout from 1000x1000 to 612x792")
    for el in manifest.elements:
        # Scale spatial coordinates
        el.x = round((el.x / 1000.0) * 612.0, 2)
        el.y = round((el.y / 1000.0) * 792.0, 2)
        el.w = round((el.w / 1000.0) * 612.0, 2)
        el.h = round((el.h / 1000.0) * 792.0, 2)
        # Scale font size proportionally to page height; clamp to readable minimum
        if el.size:
            el.size = max(6.0, round(el.size * 0.792, 1))
        # Sanitize placeholder keys so the Filler can match them
        if el.content_placeholder:
            el.content_placeholder = _sanitize_placeholder(el.content_placeholder)

    manifest.dimensions.width = 612.0
    manifest.dimensions.height = 792.0
    manifest.dimensions.units = "pt"
    return manifest


def compact_vertical_gaps(manifest: DocumentManifest, max_gap_pt: float = 30.0) -> DocumentManifest:
    """
    Post-processing step: collapses vertical gaps between elements that exceed
    max_gap_pt. This corrects for over-estimated spacing from the vision model
    (e.g. when the document image has large margins or is photographed off-center).

    Strategy:
      - Sort all elements by y.
      - Track the adjusted bottom of the previous element.
      - If the gap to the next element > max_gap_pt, shift all later elements up.
      - Background shapes (fill=True, wide) are excluded from the gap check but
        are also shifted so they stay behind the content they belong to.
    """
    if len(manifest.elements) < 2:
        return manifest

    MIN_GAP_PT = 6.0  # Always maintain a small breathing room

    def is_background(el):
        """Wide filled shapes are background bars, not layout content anchors."""
        return el.type.lower() == "shape" and el.fill and el.w > 300

    # Sort by y; background shapes are sorted last among ties so they don't
    # anchor the gap calculation.
    indexed = sorted(
        enumerate(manifest.elements),
        key=lambda p: (p[1].y, 1 if is_background(p[1]) else 0)
    )

    cumulative_shift = 0.0
    # Track the cumulative shift that was active when each background was "passed"
    # so it receives the same shift as the content that immediately follows it.
    prev_adj_bottom = indexed[0][1].y + indexed[0][1].h  # First element is not shifted
    pending_backgrounds = []  # (orig_idx, el) waiting for the next shift delta

    for rank, (orig_idx, el) in enumerate(indexed):
        if rank == 0:
            continue

        if is_background(el):
            # Defer shifting until we know what shift the adjacent content will get
            pending_backgrounds.append((orig_idx, el))
            continue

        # Determine how much to shift THIS content element
        shifted_top = el.y - cumulative_shift
        gap = shifted_top - prev_adj_bottom

        if gap > max_gap_pt:
            excess = gap - max_gap_pt
            cumulative_shift += excess

        new_y = max(el.y - cumulative_shift, prev_adj_bottom + MIN_GAP_PT)
        manifest.elements[orig_idx].y = round(new_y, 2)
        prev_adj_bottom = new_y + el.h

        # Now apply the current cumulative_shift to any pending backgrounds
        # so they stay visually behind the content they belong to.
        for bg_idx, bg_el in pending_backgrounds:
            manifest.elements[bg_idx].y = round(max(bg_el.y - cumulative_shift, 0), 2)
        pending_backgrounds = []

    # Flush any remaining pending backgrounds using the final shift
    for bg_idx, bg_el in pending_backgrounds:
        manifest.elements[bg_idx].y = round(max(bg_el.y - cumulative_shift, 0), 2)

    return manifest


def _page_fill_ratio(manifest: DocumentManifest) -> float:
    if not manifest.elements or manifest.dimensions.height <= 0:
        return 0.0

    content_elements = [el for el in manifest.elements if el.type.lower() != "line"]
    if not content_elements:
        return 0.0

    top = min(el.y for el in content_elements)
    bottom = max(el.y + max(el.h, 0) for el in content_elements)
    return max(0.0, min(1.0, (bottom - top) / manifest.dimensions.height))


def _enrich_sparse_manifest(manifest: DocumentManifest) -> DocumentManifest:
    if not manifest.elements:
        return manifest

    page_width = manifest.dimensions.width
    page_height = manifest.dimensions.height
    brand_color = "#1B3A5C"

    has_shape = any(el.type.lower() == "shape" for el in manifest.elements)
    tables = [el for el in manifest.elements if el.type.lower() == "table"]

    if not has_shape:
        manifest.elements.append(
            DocumentElement(
                type="shape",
                x=36.0,
                y=20.0,
                w=max(100.0, min(540.0, page_width - 72.0)),
                h=34.0,
                font="Helvetica",
                size=10.0,
                style="normal",
                color=brand_color,
                fill=True,
                opacity=1.0,
                alignment="left",
                content="header_bar",
                content_placeholder="header_bar_shape",
            )
        )

    if not tables:
        existing_bottom = max(el.y + max(el.h, 0) for el in manifest.elements)
        table_y = min(max(existing_bottom + 20.0, 140.0), max(page_height - 220.0, 140.0))
        table_h = max(120.0, min(220.0, page_height - table_y - 36.0))
        manifest.elements.append(
            DocumentElement(
                type="table",
                x=36.0,
                y=table_y,
                w=max(120.0, min(540.0, page_width - 72.0)),
                h=table_h,
                font="Helvetica",
                size=10.0,
                style="normal",
                color=brand_color,
                fill=False,
                opacity=1.0,
                alignment="left",
                content="Description | Amount",
                content_placeholder="statement_table | columns: [65, 35]",
            )
        )
    else:
        for table_el in tables:
            base = (table_el.content_placeholder or "statement_table").split("|", 1)[0].strip() or "statement_table"
            if "columns:" not in (table_el.content_placeholder or ""):
                table_el.content_placeholder = f"{base} | columns: [65, 35]"

    fill_ratio = _page_fill_ratio(manifest)
    if fill_ratio < 0.40:
        logger.warning("Sparse manifest detected after enrichment. fill_ratio=%.2f", fill_ratio)

    return manifest

def generate_schema(
    prompt: str = None, 
    reference_image=None, 
    mode: str = "online",
    field_bank: dict = None
) -> DocumentManifest:
    def _finalize_manifest(manifest: DocumentManifest) -> DocumentManifest:
        if reference_image:
            manifest = normalize_vision_layout(manifest)
            manifest = compact_vertical_gaps(manifest)
            manifest = _enrich_sparse_manifest(manifest)
            logger.info("Applied coordinate normalization, gap compaction, and sparse enrichment")
        return manifest

    if reference_image:
        provider = settings.VISION_PROVIDER
        model = settings.VISION_MODEL
        # Preprocess image to base64
        processed_image = process_image_for_llm(reference_image)
    else:
        provider = settings.ARCHITECT_PROVIDER
        model = settings.ARCHITECT_MODEL
        processed_image = None

    if not prompt and not reference_image:
        raise ValueError("Must provide prompt or reference_image")
        
    # Inject Field Bank as a locked constraint for the Architect
    architect_input = prompt or "Generate layout"
    if field_bank:
        architect_input = f"User Request: {prompt}\n\nFIELD BANK (LOCKED DATA):\n{json.dumps(field_bank, indent=2)}"

    raw_response = query_model(Persona.ARCHITECT, mode, architect_input, processed_image, provider=provider, model=model)
    logger.debug(f"RAW ARCHITECT RESPONSE:\n{raw_response}")
    # Temporary print for direct visibility in user terminal
    print(f"DEBUG: RAW ARCHITECT RESPONSE (First 500 chars):\n{raw_response[:500]}...")
    
    raw_response = clean_json_response(raw_response)

    
    current_json = raw_response
    for attempt in range(settings.MAX_AUDITOR_RETRIES + 1):
        try:
            data = json.loads(current_json)
            manifest = DocumentManifest(**data)
            return _finalize_manifest(manifest)
        except (json.JSONDecodeError, ValidationError) as e:
            logger.warning(f"Validation failed: {str(e)}")
            print(f"DEBUG: Validation Error: {str(e)}")

            tail_200 = (current_json or "")[-200:]
            logger.debug("Broken JSON tail (200 chars): %s", tail_200)

            repaired_json = repair_json(current_json)
            if repaired_json and repaired_json != current_json:
                try:
                    repaired_data = json.loads(repaired_json)
                    repaired_manifest = DocumentManifest(**repaired_data)
                    logger.info("Recovered schema via local JSON repair before auditor retry")
                    return _finalize_manifest(repaired_manifest)
                except (json.JSONDecodeError, ValidationError) as repair_error:
                    logger.warning("Local JSON repair did not fully resolve schema: %s", repair_error)
                    current_json = repaired_json
            
            if attempt == settings.MAX_AUDITOR_RETRIES:
                raise SchemaGenerationError(f"Failed to generate valid schema after {attempt} retries. Last error: {str(e)}", attempt=attempt)
            
            json_tail = (current_json or "")[-1000:]
            error_context = f"Invalid JSON or schema mismatch.\nJSON tail (last 1000 chars max):\n{json_tail}\n\nErrors:\n{str(e)}"
            if field_bank:
                error_context += f"\n\nVALID FIELD BANK KEYS:\n{list(field_bank.keys())}"
                
            logger.warning(f"Schema generation failed. Auditor retry {attempt + 1}/{settings.MAX_AUDITOR_RETRIES}")
            
            raw_response = query_model(Persona.AUDITOR, mode, error_context, provider=provider, model=model)
            current_json = clean_json_response(raw_response)

    raise SchemaGenerationError("Unexpected exhaustion of retries")
