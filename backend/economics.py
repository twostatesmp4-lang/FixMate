"""Unit economics per service visit. All numbers are ASSUMPTIONS you can edit in data/economics.json.
AI prices come from Google's Vertex AI pricing page for the Gemini Live model (audio in $3 / out $12 per 1M tokens, 25 tokens per second)."""
import json
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "data" / "economics.json"

DEFAULTS = {
    "usd_to_inr": 90,                     # assumption
    "audio_in_usd_per_min": 0.0045,       # 25 tok/s x 60 x $3 per 1M
    "audio_out_usd_per_min": 0.018,       # 25 tok/s x 60 x $12 per 1M
    "agent_speaking_share": 0.4,          # assumption: agent talks 40% of the session
    "context_overhead_multiplier": 2.5,   # assumption: earlier turns are re-billed each turn
    "hosting_and_other_inr_per_visit": 2, # assumption: Cloud Run, search, storage
    "technician_cost_inr_per_hour": 300,  # assumption
    "paperwork_minutes_saved": 10,        # assumption: no form filling after the job
    "lookup_minutes_saved": 8,            # assumption: no PDF search or helpdesk call
    "repeat_visit_cost_inr": 900,         # assumption: travel + labour for one repeat visit
    "repeat_rate_without": 0.20,          # assumption
    "repeat_rate_with": 0.14,             # assumption (illustrative target, to be validated)
}


def load():
    a = dict(DEFAULTS)
    try:
        a.update(json.loads(PATH.read_text(encoding="utf-8")))
    except Exception:
        pass
    return a


def compute(session_seconds: float = 600.0):
    a = load()
    minutes = max(session_seconds, 60.0) / 60.0           # bill at least one minute
    out_min = minutes * a["agent_speaking_share"]
    ai_usd = (minutes * a["audio_in_usd_per_min"] + out_min * a["audio_out_usd_per_min"]) * a["context_overhead_multiplier"]
    ai_inr = ai_usd * a["usd_to_inr"] + a["hosting_and_other_inr_per_visit"]
    time_saved_inr = (a["paperwork_minutes_saved"] + a["lookup_minutes_saved"]) / 60.0 * a["technician_cost_inr_per_hour"]
    repeat_saved_inr = (a["repeat_rate_without"] - a["repeat_rate_with"]) * a["repeat_visit_cost_inr"]
    saved = time_saved_inr + repeat_saved_inr
    return {
        "session_minutes": round(minutes, 1),
        "ai_cost_inr": round(ai_inr, 1),
        "time_saved_inr": round(time_saved_inr),
        "repeat_saved_inr": round(repeat_saved_inr),
        "net_saving_inr": round(saved - ai_inr),
        "return_multiple": round(saved / ai_inr, 1) if ai_inr else None,
        "note": "Estimates from stated assumptions, not measured results.",
    }