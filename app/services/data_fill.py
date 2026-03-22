from faker import Faker
from app.services.template import ReportLabLayout

fake = Faker()

import json
from langchain_google_genai import ChatGoogleGenerativeAI
from app.config import settings

def layout_data(layout: ReportLabLayout, manifest=None) -> ReportLabLayout:
    """
    Populates layout placeholders with smart mock data using LLM Data Synth, 
    falling back to Faker if it fails.
    """
    placeholders = [el.placeholder for el in layout.elements]
    smart_data = {}
    
    if placeholders and settings.GOOGLE_API_KEY:
        try:
            llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", api_key=settings.GOOGLE_API_KEY)
            prompt = f"""
            You are a synthetic data generator. Given these document placeholders, 
            generate highly realistic, contextually appropriate text for a professional document.
            Return ONLY a valid JSON dictionary mapping each placeholder to its string value.
            Placeholders: {placeholders}
            """
            response = llm.invoke(prompt)
            text = response.content.strip()
            if text.startswith("```json"):
                text = text[7:-3]
            smart_data = json.loads(text.strip("` \n"))
        except Exception as e:
            print(f"LLM Data Synth failed: {e}")

    for el in layout.elements:
        ph_exact = el.placeholder
        ph = el.placeholder.lower()
        
        if ph_exact in smart_data:
            el.value = str(smart_data[ph_exact])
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
