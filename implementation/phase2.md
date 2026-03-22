# Phase 2: Core API & LLM Generation

## Overview
Phase 2 focuses on establishing the API shell using FastAPI and implementing the first critical piece of the generation pipeline: Schema Generation using the Architect and Auditor personas via an LLM.

## Tasks
1. **API Setup**: Implement `app/main.py` offering a `GET /health` and `POST /generate` endpoint.
2. **LLM Foundation**: Implement `app/llm/prompts.py` and `app/llm/client.py` for standardizing Gemini/LangChain inference calls.
3. **Schema Pipeline**: Implement `app/services/schema_gen.py` to route user prompts to the Architect, validate with Pydantic, and correct errors via the Auditor.
4. **Testing**: Add `tests/test_schema_gen.py` to verify the retry loop and failure exhaustion.

## Success Criteria
- FastAPI server starts successfully and exposes Swagger docs.
- The Architect LLM can generate a valid JSON manifest from simple prompts.
- The Auditor properly corrects deliberately invalid JSON structure according to retry limits.
