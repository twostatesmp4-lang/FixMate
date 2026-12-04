"""Agent tools for FixMate. Wraps Mehak's root tools.py (inventory + visit log) and adds
step tracking, spoken read-back before logging, and escalation.

Per-conversation memory lives in the `state` dict that main.py creates for each connection.
"""
import json
import os
import sys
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

try:
    manual_search._load()      # read the PDFs once at startup so voice replies stay fast
except Exception as e:
    print("[agent_tools] manual preload failed:", e)

ESCALATION_PATH = ROOT / "data" / "escalations.jsonl"
DEMO_JOB_ID, DEMO_CUSTOMER_ID = "J1001", "C001"


# ---------- 1. manual search ----------
def search_manual(query: str, model: str | None = None, state=None):
    hits = manual_search.search(query, model)            # fast, cached
    if not hits:                                          # fall back to Mehak's model-filtered search
        try:
            old = mehak.search_manual(query=query, model=model or "")
            hits = [{"text": h["text"], "page": h["page"], "source": h["file"]}
                    for h in old if "error" not in h]
        except Exception:
            hits = []
    if not hits:
        return {"found": False, "note": "No matching section in the manuals."}
    return {"found": True, "results": hits[:3]}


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
    i = state.get("idx", 0)
    action = (action or "next").lower()
    if action == "next":
        if i + 1 >= len(plan):
            return {"all_steps_done": True, "message": "That was the last step. Ask if the fault is fixed; if not, escalate."}
        i += 1
    elif action == "back":
        i = max(0, i - 1)
    state["idx"] = i                                       # "repeat"/"current" keep i
    return {"step_number": i + 1, "total": len(plan), "step": plan[i], "is_last": i == len(plan) - 1}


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
def prepare_visit_log(model: str, issue: str, resolution: str, parts_used: list | None = None,
                      job_id: str | None = None, customer_id: str | None = None, state=None):
    draft = {"job_id": job_id or DEMO_JOB_ID, "customer_id": customer_id or DEMO_CUSTOMER_ID,
             "model": model, "issue": issue, "resolution": resolution, "parts_used": parts_used or []}
    state["draft"] = draft
    parts = ", ".join(draft["parts_used"]) or "none"
    return {"awaiting_confirmation": True,
            "read_back": f"Model {model}. Issue: {issue}. Fix: {resolution}. Parts used: {parts}.",
            "instruction": "Read this back to the technician and ask them to confirm. Do NOT save yet."}


def confirm_visit_log(state=None):
    draft = state.get("draft")
    if not draft:
        return {"error": "Nothing to confirm. Call prepare_visit_log first."}
    result = mehak.create_visit_log(**draft)
    state["draft"] = None
    return {"status": "saved", "log_id": result["record"]["log_id"], "record": result["record"]}


# ---------- 5. escalation ----------
def escalate_to_senior(summary: str, reason: str = "unresolved", state=None):
    rec = {"timestamp": datetime.now(timezone.utc).isoformat(), "reason": reason, "summary": summary,
           "step_reached": (state.get("idx", 0) + 1) if state.get("plan") else None}
    ESCALATION_PATH.parent.mkdir(exist_ok=True)
    with open(ESCALATION_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    return {"status": "escalation_recorded", "note": "Summary saved for the senior engineer (email sending is added later)."}