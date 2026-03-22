from faker import Faker
from app.services.template import ReportLabLayout

fake = Faker()

import json
from app.llm.client import get_llm
from app.config import settings
import time

def generate_smart_data_batch(
    placeholders: list, 
    total_count: int, 
    chunk_size: int = 50
) -> list:
    provider = settings.SYNTHESIZER_PROVIDER
    model = settings.SYNTHESIZER_MODEL

    """
    Calls the LLM in chunks to generate `total_count` dictionaries mapping placeholders to realistic data.
    """
    if not placeholders:
        return [{}] * total_count

    # Define standard keywords that Faker can handle well locally
    faker_keywords = [
        "name", "date", "address", "location", "amount", "price", 
        "total", "currency", "number", "id", "company", "phone", "email"
    ]
    
    # Filter out placeholders that match Faker keywords
    complex_placeholders = []
    for ph in placeholders:
        ph_lower = ph.lower()
        if not any(k in ph_lower for k in faker_keywords):
            complex_placeholders.append(ph)

    # If all placeholders can be handled by Faker locally, skip the LLM call entirely!
    if not complex_placeholders:
        print(f"Skipping LLM: All {len(placeholders)} placeholders can be mapped locally.")
        return [{}] * total_count
        
    print(f"Routing {len(complex_placeholders)}/{len(placeholders)} complex placeholders to LLM.")

    llm = get_llm(mode="online", provider=provider, model=model)
    master_data_list = []
    remaining = total_count

    while remaining > 0:
        current_chunk = min(remaining, chunk_size)
        try:
            prompt = f"""
            You are a synthetic data generator. Given these document placeholders, 
            generate {current_chunk} distinct sets of highly realistic, contextually appropriate text for a professional document.
            Return ONLY a valid JSON ARRAY containing exactly {current_chunk} dictionaries.
            Each dictionary must map each placeholder to its generated string value.
            Placeholders: {complex_placeholders}
            """
            response = llm.invoke(prompt)
            text = response.content.strip()
            if text.startswith("```json"):
                text = text[7:-3]
            elif text.startswith("```"):
                text = text[3:-3]
            
            chunk_data = json.loads(text.strip(" \n`"))
            if isinstance(chunk_data, list):
                if len(chunk_data) >= current_chunk:
                    master_data_list.extend(chunk_data[:current_chunk])
                else:
                    master_data_list.extend(chunk_data)
                    master_data_list.extend([{}] * (current_chunk - len(chunk_data)))
            else:
                master_data_list.extend([{}] * current_chunk)
                
            if remaining > current_chunk:
                time.sleep(2) # Rate limit cooling timeout
                
        except Exception as e:
            print(f"LLM Data Synth batch failed: {e}")
            master_data_list.extend([{}] * current_chunk)
            
        remaining -= current_chunk
        
    return master_data_list[:total_count]

def layout_data(layout: ReportLabLayout, smart_data_dict: dict = None) -> ReportLabLayout:
    """
    Populates layout placeholders with smart mock data, falling back to Faker if needed.
    """
    if smart_data_dict is None:
        smart_data_dict = {}

    for el in layout.elements:
        ph_exact = el.placeholder
        ph = el.placeholder.lower()
        
        if ph_exact in smart_data_dict:
            el.value = str(smart_data_dict[ph_exact])
        elif "name" in ph:
            el.value = fake.name()
        elif "date" in ph:
            el.value = fake.date()
        elif "address" in ph or "location" in ph:
            el.value = fake.address().replace('\n', ', ')
        elif "amount" in ph or "price" in ph or "total" in ph or "currency" in ph:
            el.value = f"${fake.pyfloat(left_digits=3, right_digits=2, positive=True)}"
        elif "number" in ph or "id" in ph:
            el.value = str(fake.random_number(digits=6))
        elif "company" in ph:
            el.value = fake.company()
        elif "phone" in ph:
            el.value = fake.phone_number()
        elif "email" in ph:
            el.value = fake.email()
        elif "text" in ph or "desc" in ph:
            el.value = fake.sentence()
        else:
            el.value = fake.word()
            
    return layout
