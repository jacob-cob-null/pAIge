@echo off
echo Starting pAIge server...

:: Activate the virtual environment if it exists
if exist ".venv\" (
    call .venv\Scripts\activate.bat
)

:: Run the FastAPI development server
python -m uvicorn app.main:app --reload
