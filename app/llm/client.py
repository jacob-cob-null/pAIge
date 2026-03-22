import json
from enum import Enum
from typing import Optional
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from app.config import settings
from app.llm.prompts import ARCHITECT_PROMPT, AUDITOR_PROMPT

class Persona(Enum):
    ARCHITECT = "architect"
    AUDITOR = "auditor"
    DATA_SYNTH = "data_synth"

def get_llm(mode: str):
    if mode == "online":
        return ChatGoogleGenerativeAI(model="gemini-2.5-flash", google_api_key=settings.GOOGLE_API_KEY)
    else:
        raise NotImplementedError("Offline mode not yet implemented")

def query_model(persona: Persona, mode: str = "online", text_input: Optional[str] = None, image_input=None) -> str:
    if persona == Persona.ARCHITECT:
        sys_prompt = ARCHITECT_PROMPT
    elif persona == Persona.AUDITOR:
        sys_prompt = AUDITOR_PROMPT
    else:
        sys_prompt = "You are a helpful AI."

    llm = get_llm(mode)
    
    content = [{"type": "text", "text": text_input or "Generate"}]
    
    messages = [
        SystemMessage(content=sys_prompt),
        HumanMessage(content=content)
    ]
    
    response = llm.invoke(messages)
    return response.content
