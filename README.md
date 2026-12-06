# FixMate

Hands-free voice assistant for field technicians (AC repair first). Talk to it in English, Hindi or Hinglish. It answers from the service manuals, quotes the page, and guides the repair one step at a time.

Team ByteSized (Mehak and Jainy), Build with Google Gemini.

## Features
- Answers only from the manuals, with page numbers
- Step-by-step repair guide (next, repeat, back, pause)
- Safety alerts, parts stock check, escalation to a senior
- Spoken read-back, then saves the visit log

## Stack
Gemini Live API (`google-genai`), Python, FastAPI, `pypdf`, plain HTML/JS, Docker and Cloud Run.

## Run
1. Put manual PDFs in `manuals/`.
2. Create a `.env` file in the project root with `GEMINI_API_KEY=your_key`.
3. Start the server:

Windows:
```
run.bat
```

Mac / Linux:
```
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
cd backend && python -m uvicorn main:app --port 8000
```

4. Open http://localhost:8000 in Chrome and allow the microphone.

## Layout
`backend/` server and agent tools · `web/` the page · `data/` inventory and logs · `manuals/` PDFs
