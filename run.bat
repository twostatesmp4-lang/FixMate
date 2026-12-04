@echo off
REM Starts FixMate on Windows. Double-click or run "run.bat" in the VS Code terminal.
if not exist .venv ( python -m venv .venv )
call .venv\Scripts\activate
python -m pip install -r backend\requirements.txt
cd backend
python -m uvicorn main:app --reload --port 8000