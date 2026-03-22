#!/bin/bash

echo "Starting pAIge server..."

# Activate the virtual environment if it exists
if [ -d ".venv" ]; then
    source .venv/Scripts/activate
fi

# Run the FastAPI development server
python -m uvicorn app.main:app --reload
