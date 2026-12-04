# FixMate (MeJa Labs)
Hands-free voice assistant for field technicians (AC repair first).

Run (Windows): put your key in `.env`, then double-click `run.bat`, open http://localhost:8000 in Chrome.

- backend/  Python server (Gemini Live relay + agent tools)
- web/      the page technicians talk to
- shared/   demo facts both of us build against
- manuals/  put manual PDFs here (not committed)
- backend/manual_search.py  searches the PDFs in manuals/ (test: test_search.bat "E4 no cooling" LG)
