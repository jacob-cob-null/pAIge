import json
import logging
from pydantic import ValidationError
from app.models.schemas import DocumentManifest
from app.utils.errors import SchemaGenerationError
from app.llm.client import query_model, Persona
from app.config import settings

logger = logging.getLogger(__name__)

def clean_json_response(response: str) -> str:
    """Remove markdown code blocks if present."""
    response = response.strip()
    if response.startswith("```json"):
        response = response[7:]
    if response.startswith("```"):
        response = response[3:]
    if response.endswith("```"):
        response = response[:-3]
    return response.strip()

def generate_schema(
    prompt: str = None, 
    reference_image=None, 
    mode: str = "online",
    field_bank: dict = None
) -> DocumentManifest:
    provider = settings.ARCHITECT_PROVIDER
    model = settings.ARCHITECT_MODEL

    if not prompt and not reference_image:
        raise ValueError("Must provide prompt or reference_image")
        
    # Inject Field Bank as a locked constraint for the Architect
    architect_input = prompt or "Generate layout"
    if field_bank:
        architect_input = f"User Request: {prompt}\n\nFIELD BANK (LOCKED DATA):\n{json.dumps(field_bank, indent=2)}"

    raw_response = query_model(Persona.ARCHITECT, mode, architect_input, reference_image, provider=provider, model=model)
    raw_response = clean_json_response(raw_response)

    
    current_json = raw_response
    for attempt in range(settings.MAX_AUDITOR_RETRIES + 1):
        try:
            data = json.loads(current_json)
            manifest = DocumentManifest(**data)
            return manifest
        except (json.JSONDecodeError, ValidationError) as e:
            if attempt == settings.MAX_AUDITOR_RETRIES:
                raise SchemaGenerationError(f"Failed to generate valid schema after {attempt} retries. Last error: {str(e)}", attempt=attempt)
            
            error_context = f"Invalid JSON or schema mismatch.\nJSON:\n{current_json}\n\nErrors:\n{str(e)}"
            logger.warning(f"Schema generation failed. Auditor retry {attempt + 1}/{settings.MAX_AUDITOR_RETRIES}")
            
            raw_response = query_model(Persona.AUDITOR, mode, error_context, provider=provider, model=model)
            current_json = clean_json_response(raw_response)

    raise SchemaGenerationError("Unexpected exhaustion of retries")
