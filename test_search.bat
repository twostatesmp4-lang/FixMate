@echo off
REM Tests manual search without voice. Example:  test_search.bat "E4 error no cooling" LG
if not exist .venv ( python -m venv .venv )
call .venv\Scripts\activate
python -m pip install -q -r backend\requirements.txt
python backend\manual_search.py %*
