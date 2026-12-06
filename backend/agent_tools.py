import re
"""Agent tools for FixMate. Wraps Mehak's root tools.py (inventory + visit log) and adds
step tracking, spoken read-back before logging, and escalation.

Per-conversation memory lives in the `state` dict that main.py creates for each connection.
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
ROOT = BACKEND.parent
# Mehak's tools.py uses relative paths ("manuals", "data/..."), so run from the repo root.
os.chdir(ROOT)
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(ROOT))   # root tools.py must win over any other tools.py

import tools as mehak          # noqa: E402  (repo-root tools.py)
import manual_search           # noqa: E402  (backend/manual_search.py: cached, fast)

import threading  # noqa: E402

def _preload():
    try:
        manual_search._load()  # read the PDFs once so voice replies stay fast
    except Exception as e:
        print("[agent_tools] manual preload failed:", e)

threading.Thread(target=_preload, daemon=True).start()  # don't block server start-up

ESCALATION_PATH = ROOT / "data" / "escalations.jsonl"
DEMO_JOB_ID, DEMO_CUSTOMER_ID = "J1001", "C001"


# ---------- 1. manual search ----------
PLAN_CLIENT = None  # a google-genai client, set by main.py
PLAN_MODELS = ["gemini-2.5-flash", "gemini-2.0-flash"]


def _auto_plan(hits, query, lang_name):
    """Draft a 3-5 step checklist from the manual excerpts on the server, so a plan always exists
    (the voice model does not reliably call start_plan itself)."""
    if PLAN_CLIENT is None:
        return None
    try:
        from google.genai import types
    except Exception:
        return None
    excerpts = "\n---\n".join(f"[page {h['page']}] {str(h['text'])[:700]}" for h in hits[:3])
    prompt = (f"You draft a field repair checklist for an air conditioner technician from service manual excerpts.\n"
              f"Fault: {query}\nExcerpts:\n{excerpts}\n\n"
              f"Write 3 to 5 short, concrete checking steps in order, based only on the excerpts and basic safe practice. "
              f"Step 1 must be to isolate power at the breaker. Each step under 15 words. Do not invent numbers or specifications. "
              f"Write the steps in {lang_name}. Output ONLY a JSON array of strings.")
    for model in PLAN_MODELS:
        try:
            r = PLAN_CLIENT.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2))
            steps = [str(x).strip() for x in json.loads(r.text) if str(x).strip()][:6]
            if len(steps) >= 2:
                return steps
        except Exception as e:
            print(f"[FixMate] auto plan with {model} failed: {e}", flush=True)
    return None


def _clean_query(query: str):
    """Fix speech/vision slips: 'EO4' or 'E 04' or 'E-04' -> 'E04'. Return (cleaned query, fault codes found)."""
    q = str(query or "")
    q = re.sub(r"\b([A-Za-z]{1,2})[\s\-]?[Oo](\d)\b", r"\g<1>0\2", q)      # letter O typed for zero
    q = re.sub(r"\b([A-Za-z]{1,2})[\s\-](\d{1,3})\b", r"\1\2", q)           # 'E 04' / 'E-04'
    codes = re.findall(r"\b[A-Za-z]{1,2}\d{1,3}\b", q)
    return q, codes


def search_manual(query: str, model: str | None = None, state=None):
    q, codes = _clean_query(query)
    if state is not None:
        if model:
            state['brand'] = str(model)
        if codes:
            state['issue'] = codes[0].upper() + ' fault'
    tries = [q]
    if codes:                                             # code-only retries, in case the query had other-language words
        brand = (model or "").strip()
        tries += [f"{codes[0]} error {brand}".strip(), codes[0]]
    hits = []
    for t in tries:
        hits = manual_search.search(t, model)             # fast, cached
        if hits:
            break
    if not hits:                                          # fall back to Mehak's model-filtered search
        try:
            old = mehak.search_manual(query=q, model=model or "")
            hits = [{"text": h["text"], "page": h["page"], "source": h["file"]}
                    for h in old if "error" not in h]
        except Exception:
            hits = []
    print(f"[FixMate] search_manual query={query!r} cleaned={q!r} model={model!r} -> {len(hits)} hits", flush=True)
    if not hits:
        return {"found": False, "note": "No matching section in the manuals."}
    out = {"found": True, "results": hits[:3]}
    if state is not None and codes and not state.get("plan"):
        steps = _auto_plan(hits, q, state.get("lang_name", "English"))
        if steps:
            state["plan"], state["idx"] = steps, 0
            out.update({"plan_saved": True, "auto_plan": steps,
                        "instruction": "The repair plan is ALREADY saved and shown on the technician's screen. Do NOT call start_plan. "
                                       "Say the safety warning, then ONLY step 1, citing the manual page, then stop and wait. "
                                       "Never read two steps together and never invent steps."})
    return out


# ---------- 2. step-by-step tracking ----------
def start_plan(steps: list, state=None):
    steps = [str(s).strip() for s in (steps or []) if str(s).strip()]
    if not steps:
        return {"error": "Give at least one step."}
    state["plan"], state["idx"] = steps, 0
    return {"step_number": 1, "total": len(steps), "step": steps[0], "is_last": len(steps) == 1}


def get_next_step(action: str = "next", state=None):
    plan = state.get("plan")
    if not plan:
        return {"error": "No plan yet. Call start_plan first."}
    if state.get("closed"):
        return {"job_closed": True, "message": "This job is already finished and its visit log is saved. Do NOT read any step. Tell the technician the job is closed and offer a new job (they can tap New job on screen)."}
    state["paused"] = False
    i = state.get("idx", 0)
    action = (action or "next").lower()
    skipped = False
    if action in ("next", "skip"):
        if action == "skip":
            state.setdefault("skipped", []).append(i + 1)
            skipped = True
        if i + 1 >= len(plan):
            return {"all_steps_done": True, "message": "That was the last step. Ask if the fault is fixed; if not, escalate."}
        i += 1
    elif action == "back":
        i = max(0, i - 1)
    state["idx"] = i                                       # "repeat"/"current" keep i
    out = {"step_number": i + 1, "total": len(plan), "steps_left": len(plan) - i - 1,
           "step": plan[i], "is_last": i == len(plan) - 1}
    if skipped:
        out["skipped_previous"] = True
    return out


def pause_session(reason: str = "", state=None):
    state["paused"] = True
    return {"paused": True, "instruction": "Say ONE short sentence like 'Sure, take your time. Say ready when you want to continue.' Then stay silent until the technician speaks."}


def safety_alert(hazard: str, action: str = "", state=None):
    state.setdefault("safety_events", []).append(hazard)
    return {"alert": True, "hazard": hazard, "action": action or "Stop work and make the area safe first."}


# ---------- 3. parts stock ----------
def check_parts_stock(part: str, model: str | None = None, state=None):
    matches = mehak.check_parts_stock(part, model)
    if not matches and model:                              # retry without the model filter
        matches = mehak.check_parts_stock(part, None)
    if not matches:
        return {"found": False, "note": f"No part matching '{part}' in the inventory."}
    return {"found": True, "parts": [
        {"name": m["name"], "part_id": m["part_id"], "qty": m["qty"], "price_inr": m["price"], "in_stock": m["in_stock"]}
        for m in matches[:3]]}


# ---------- 4. visit log with spoken read-back ----------
def _job_stats(state):
    bits = []
    plan, idx = state.get("plan") or [], state.get("idx", 0)
    if plan:
        bits.append(f"steps followed {min(idx + 1, len(plan))} of {len(plan)}")
    if state.get("t0"):
        bits.append(f"time on job {max(1, round((time.time() - state['t0']) / 60))} min")
    if state.get("skipped"):
        bits.append("steps skipped: " + ", ".join(str(n) for n in state["skipped"]))
    if state.get("safety_events"):
        bits.append("safety alerts: " + "; ".join(state["safety_events"]))
    if state.get("escalated"):
        bits.append("escalated to senior")
    return bits


def prepare_visit_log(model: str, issue: str, resolution: str, parts_used: list | None = None,
                      job_id: str | None = None, customer_id: str | None = None, state=None):
    model = re.sub(r"^b['\"](.*)['\"]$", r"\1", str(model).strip())
    bits = _job_stats(state)
    full_resolution = f"{resolution} ({'; '.join(bits)})" if bits else resolution
    draft = {"job_id": job_id or DEMO_JOB_ID, "customer_id": customer_id or DEMO_CUSTOMER_ID,
             "model": model, "issue": issue, "resolution": full_resolution, "parts_used": parts_used or []}
    state["draft"] = draft
    parts = ", ".join(draft["parts_used"]) or "none"
    return {"awaiting_confirmation": True,
            "read_back": f"Model {model}. Issue: {issue}. Fix: {full_resolution}. Parts used: {parts}.",
            "instruction": "Read this back to the technician and ask them to confirm. Do NOT save yet."}


def confirm_visit_log(state=None):
    draft = state.get("draft")
    if not draft:
        return {"error": "Nothing to confirm. Call prepare_visit_log first."}
    result = mehak.create_visit_log(**draft)
    state["draft"] = None
    state["closed"] = True
    rec = result["record"]
    parts = ", ".join(rec["parts_used"]) or "none"
    message = (f"Service report {rec['log_id']}\nUnit: {rec['model']}\nProblem: {rec['issue']}\n"
               f"Work done: {rec['resolution']}\nParts used: {parts}\nThank you for choosing us.")
    return {"status": "saved", "log_id": rec["log_id"], "record": rec, "customer_message": message}


# ---------- 5. escalation ----------
def escalate_to_senior(summary: str, reason: str = "unresolved", state=None):
    rec = {"timestamp": datetime.now(timezone.utc).isoformat(), "reason": reason, "summary": summary,
           "step_reached": (state.get("idx", 0) + 1) if state.get("plan") else None}
    state["escalated"] = True
    ESCALATION_PATH.parent.mkdir(exist_ok=True)
    with open(ESCALATION_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    return {"status": "escalation_recorded", "note": "Summary saved for the senior engineer (email sending is added later)."}