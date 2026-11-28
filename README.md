# FixMate

Hands-free voice assistant for field technicians (AC repair first, telecom tower second). Team: MeJa Labs.

## Structure
- `backend/`  Cloud Run service: Gemini Live relay, agent tools
- `web/`      technician web app (mic + speaker)
- `shared/`   demo facts both of us build against
- `manuals/`  local manual PDFs (git-ignored)

## Rules
- Never commit `.env` or API keys.
- Work on branches: `voice/...` (Jainy) and `data/...` (Mehak); merge via pull request.
