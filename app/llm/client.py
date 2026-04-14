import json
from enum import Enum
from typing import Optional
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI

from app.config import settings
from app.llm.prompts import ARCHITECT_PROMPT, AUDITOR_PROMPT, FILLER_PROMPT, ARCHITECT_IMAGE_PROMPT

class Persona(Enum):
    ARCHITECT = "architect"
    AUDITOR = "auditor"
    FILLER = "filler"

def get_llm(mode: str = "online", provider: str = None, model: Optional[str] = None):
    provider = provider or settings.ARCHITECT_PROVIDER
    
    #TODO:: Implement Local method through Ollama
    if mode != "online":
        raise NotImplementedError("Offline mode not yet implemented")

    providers = {
        "groq": lambda m: ChatGroq(
            model=m or "llama-3.3-70b-versatile",
            groq_api_key=settings.GROQ_API_KEY,
            max_tokens=8192,
        ),
        "cerebras": lambda m: ChatOpenAI(
            model=m or "llama3.1-70b",
            openai_api_key=settings.CEREBRAS_API_KEY,
            openai_api_base="https://api.cerebras.ai/v1",
            max_tokens=8192,
        )
    }

    if provider not in providers:
        raise ValueError(f"Unknown provider: {provider}. Available providers: {list(providers.keys())}")

    return providers[provider](model)

def query_model(
    persona: Persona, 
    mode: str = "online", 
    text_input: Optional[str] = None, 
    image_input=None,
    provider: Optional[str] = None,
    model: Optional[str] = None
) -> str:
    if persona == Persona.ARCHITECT:
        sys_prompt = ARCHITECT_IMAGE_PROMPT if image_input else ARCHITECT_PROMPT
    elif persona == Persona.AUDITOR:
        sys_prompt = AUDITOR_PROMPT
    elif persona == Persona.FILLER:
        sys_prompt = FILLER_PROMPT
    else:
        sys_prompt = "You are a helpful AI."

    llm = get_llm(mode, provider, model)
    
    content = [{"type": "text", "text": text_input or "Generate"}]
    
    # Add image if provided (base64 string)
    if image_input:
        content.append({
            "type": "image_url",
            "image_url": {
                "url": f"data:image/jpeg;base64,{image_input}"
            }
        })
    
    messages = [
        SystemMessage(content=sys_prompt),
        HumanMessage(content=content)
    ]
    
    response = llm.invoke(messages)
    return response.content
