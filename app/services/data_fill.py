import json
import logging
import time
from faker import Faker
from langchain_core.messages import HumanMessage, SystemMessage
from app.services.template import ReportLabLayout
from app.llm.client import query_model, Persona, get_llm
from app.config import settings
from app.utils.helpers import parse_json_safely

from app.llm.prompts import FILLER_PROMPT
fake = Faker()
logger = logging.getLogger(__name__)

def generate_field_bank(prompt: str = "") -> dict:
    """
    Stage 1: Atomic Value Generation
    Uses Faker to generate a comprehensive set of statistically correct data points
    required for the specific document type, inferred from the prompt.
    """
    prompt_lower = prompt.lower()
    doc_type = "general"
    if "medical" in prompt_lower or "health" in prompt_lower or "patient" in prompt_lower:
        doc_type = "medical"
    elif "bank" in prompt_lower or "statement" in prompt_lower or "financial" in prompt_lower:
        doc_type = "financial"
    elif "invoice" in prompt_lower or "bill" in prompt_lower:
        doc_type = "invoice"

    bank = {
        "document_type": doc_type,
        "document_id": f"DOC-{fake.random_number(digits=8)}",
        "issue_date": fake.date_this_year().strftime("%m/%d/%Y"),
        "company_name": fake.company(),
        "company_address": fake.address().replace('\n', ', '),
        "company_phone": fake.phone_number(),
        "company_email": fake.company_email(),
        "person_name": fake.name(),
        "person_address": fake.address().replace('\n', ', '),
        "person_phone": fake.phone_number(),
        "person_email": fake.email(),
        "currency": "$",
        "total_amount": f"{fake.pyfloat(left_digits=3, right_digits=2, positive=True):.2f}",
    }
    
    # Add domain-specific fields
    if doc_type == "medical":
        bank.update({
            "npi_number": str(fake.random_number(digits=10, fix_len=True)),
            "patient_name": bank["person_name"],
            "patient_dob": fake.date_of_birth(minimum_age=18, maximum_age=90).strftime("%m/%d/%Y"),
            "insurance_id": f"INS-{fake.random_number(digits=9, fix_len=True)}",
            "provider_name": bank["company_name"] + " Medical Group",
            "diagnosis_code": f"ICD-10-{fake.bothify(text='??.##')}",
            "procedure_code": f"CPT-{fake.random_number(digits=5, fix_len=True)}",
        })
    elif doc_type == "financial":
        bank.update({
            "account_number": str(fake.random_number(digits=12, fix_len=True)),
            "routing_number": str(fake.random_number(digits=9, fix_len=True)),
            "opening_balance": f"{fake.pyfloat(left_digits=4, right_digits=2, positive=True):.2f}",
            "closing_balance": f"{fake.pyfloat(left_digits=4, right_digits=2, positive=True):.2f}",
            "bank_branch": fake.city() + " Main Branch",
            "transactions": [
                {
                    "date": fake.date_this_month().strftime("%m/%d"),
                    "description": fake.catch_phrase(),
                    "amount": f"{fake.pyfloat(left_digits=3, right_digits=2, positive=True):.2f}"
                } for _ in range(5)
            ]
        })
    elif doc_type == "invoice":
        bank.update({
            "invoice_number": f"INV-{fake.random_number(digits=6)}",
            "due_date": fake.date_this_month().strftime("%m/%d/%Y"),
            "tax_amount": f"{fake.pyfloat(left_digits=2, right_digits=2, positive=True):.2f}",
            "line_items": [
                {
                    "item": fake.word().capitalize(),
                    "qty": fake.random_int(min=1, max=10),
                    "price": f"{fake.pyfloat(left_digits=2, right_digits=2, positive=True):.2f}",
                    "total": f"{fake.pyfloat(left_digits=3, right_digits=2, positive=True):.2f}"
                } for _ in range(5)
            ]
        })
        
    return bank

def _clean_placeholder(ph: str) -> str:
    """Strip any | columns: [...] hint from a placeholder before key lookup."""
    return ph.split('|')[0].strip() if ph else ""


def resolve_placeholders(layout: ReportLabLayout, field_bank: dict) -> ReportLabLayout:
    """
    Stage 4: LLM Content Filler / Placeholder Resolution
    """
    # Send clean placeholder keys to the filler (strip | columns: hints)
    placeholders = [_clean_placeholder(el.placeholder) for el in layout.elements if el.placeholder]
    if not placeholders:
        return layout

    prompt_text = f"""### FIELD BANK:
{json.dumps(field_bank, indent=2)}

### PLACEHOLDERS TO FILL:
{placeholders}
"""

    resolved_data = {}
    try:
        # Prefer direct llm.invoke path so tests can patch get_llm deterministically.
        llm = get_llm(
            mode="online",
            provider=settings.SYNTHESIZER_PROVIDER,
            model=settings.SYNTHESIZER_MODEL,
        )
        messages = [
            SystemMessage(content=FILLER_PROMPT),
            HumanMessage(content=[{"type": "text", "text": prompt_text}]),
        ]
        response = llm.invoke(messages)
        raw_response = response.content if hasattr(response, "content") else str(response)
        resolved_data = parse_json_safely(raw_response)
        if not resolved_data:
            logger.warning("Placeholder resolution returned empty or invalid JSON")
    except Exception as e:
        logger.error(f"Placeholder resolution failed: {e}")
    
    # Apply resolved data or use fallback mapping
    for el in layout.elements:
        # Use clean key (without | columns: hint) for all lookups
        clean_ph = _clean_placeholder(el.placeholder)

        if clean_ph in resolved_data:
            val = resolved_data[clean_ph]
            # If the LLM mistakenly returned a dict (e.g. {'type': 'text', 'content': 'val'})
            # try to extract the content, otherwise stringify the whole thing.
            if isinstance(val, dict):
                if "content" in val:
                    el.value = str(val["content"])
                else:
                    el.value = str(val)
            elif isinstance(val, list):
                el.value = val  # Keep lists for tables
            else:
                el.value = str(val)
        else:
            # Fallback 1: direct key match against field_bank using clean placeholder
            ph_lower = clean_ph.lower()
            matched = False
            for key, val in field_bank.items():
                if key.lower() == ph_lower or key.lower() in ph_lower:
                    if isinstance(val, (list, dict)):
                        el.value = val
                    else:
                        el.value = str(val)
                    matched = True
                    break

            # Fallback 2: use the original text content extracted from the image
            # This ensures elements always show something meaningful rather than
            # a raw placeholder key like 'physician_credential_3'.
            if not matched and getattr(el, 'source_content', ''):
                el.value = el.source_content
                logger.debug(f"Using source_content fallback for placeholder: {clean_ph}")
    
    return layout

def layout_data(layout: ReportLabLayout, smart_data_dict: dict = None) -> ReportLabLayout:
    """
    Deprecated: Use resolve_placeholders instead.
    Maintained for temporary compatibility during refactor.
    """
    if smart_data_dict:
        for el in layout.elements:
            if el.placeholder in smart_data_dict:
                el.value = str(smart_data_dict[el.placeholder])
    return layout
