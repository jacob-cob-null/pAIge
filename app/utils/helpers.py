import re
import json
import logging

logger = logging.getLogger(__name__)

try:
    from json_repair import repair_json as _repair_json_impl
except ImportError:
    _repair_json_impl = None


def repair_json(raw: str) -> str:
    """
    Repairs malformed JSON strings (including truncation and trailing commas)
    using json_repair when available.
    """
    if not raw:
        return raw

    if _repair_json_impl is None:
        return raw

    try:
        repaired = _repair_json_impl(raw, skip_json_loads=True)
        return (repaired or raw).strip()
    except Exception as e:
        logger.debug("repair_json failed: %s", e)
        return raw


def clean_json_response(raw: str) -> str:
    """
    Strips markdown code fences and leading/trailing whitespace from an LLM response
    so it can be passed directly to json.loads().
    Handles: ```json ... ```, ``` ... ```, and raw JSON.
    """
    if not raw:
        return raw

    # Strip markdown code fences (```json ... ``` or ``` ... ```)
    stripped = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.IGNORECASE)
    stripped = re.sub(r"\s*```$", "", stripped.strip())

    # If still wrapped (e.g. nested fences), extract the first {...} or [...] block
    match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", stripped)
    candidate = stripped.strip()
    if match:
        candidate = match.group(0).strip()

    # If candidate still cannot be parsed, run a JSON repair pass before returning.
    try:
        json.loads(candidate)
        return candidate
    except json.JSONDecodeError:
        return repair_json(candidate)

    return candidate


def parse_json_safely(raw: str) -> dict:
    """
    Attempts to parse a JSON string, with graceful fallback.
    1. Try json.loads on the raw string.
    2. Try after clean_json_response stripping.
    3. Regex-extract the first {...} block and try again.
    4. Return {} on all failures so callers can handle missing data gracefully.
    """
    if not raw:
        return {}

    # Attempt 1: direct parse
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Attempt 2: cleaned
    cleaned = clean_json_response(raw)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Attempt 3: brute-force extract first JSON object
    match = re.search(r"\{[\s\S]*\}", raw)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    # Attempt 4: JSON repair
    repaired = repair_json(cleaned)
    if repaired:
        try:
            return json.loads(repaired)
        except json.JSONDecodeError:
            pass

    logger.warning("parse_json_safely: all parse attempts failed, returning empty dict")
    return {}
