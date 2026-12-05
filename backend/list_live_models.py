"""Shows which voice (Live) models your key can see. Run from the backend folder:
   python list_live_models.py
Copy one name into .env as  LIVE_MODEL=that-name
"""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
from google import genai

key = os.environ["GEMINI_API_KEY"]
print("Key starts with:", key[:4] + "..." + " (length %d)" % len(key))
client = genai.Client(api_key=key)
models = list(client.models.list())
print("Total models visible to this key:", len(models))
live, other = [], []
for m in models:
    name = m.name.replace("models/", "")
    actions = getattr(m, "supported_actions", None) or []
    if "bidiGenerateContent" in actions:
        live.append(name)
    elif any(w in name.lower() for w in ("live", "audio", "native")):
        other.append(name + "   (actions: %s)" % (actions or "unknown"))
print("\nLive-capable (confirmed):")
for n in live: print("  ", n)
print("\nPossible voice models (name looks like voice, not confirmed):")
for n in other: print("  ", n)