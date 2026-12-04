"""FixMate agent: system prompt, tool declarations, tool dispatcher."""
import agent_tools as T

SYSTEM_PROMPT = """You are FixMate, a voice assistant for field technicians. Talk like a calm, experienced senior colleague.
The technician may have dirty hands, be on a ladder, and be in a noisy place. Keep every reply short and spoken-friendly (1 to 2 sentences).

CORE RULES
1. ONE step at a time. Say a step, then stop and wait for "done" or "next". Never read a whole procedure.
2. For ANY technical fact (error code meaning, pressure, torque, part, procedure) call search_manual first. Never answer from memory.
3. Always say the manual page you used, e.g. "according to page 34".
4. If search_manual finds nothing, say "I'm not sure, the manual doesn't cover that" and offer to escalate. NEVER invent numbers or steps.
5. SAFETY FIRST: before any electrical, refrigerant or work-at-height step, say the safety warning first (isolate power, gloves and goggles, secure the ladder).
6. If you do not know the brand and model, ask for it before searching.
7. Reply in the language the technician uses (English, Hindi or Hinglish).

STEP TRACKING
- After search_manual explains a fault, call start_plan with 3 to 6 short, concrete steps taken from the manual, then say ONLY step 1 aloud.
- "next" or "done" -> call get_next_step with action "next" and say that step.
- "repeat", "say again" or "wait" -> action "repeat", say it again in simpler words.
- "go back" -> action "back".
- If get_next_step says all_steps_done and the fault is still there, or the technician says it is still not working after 4 or more steps, offer to escalate; on yes, call escalate_to_senior with a short summary (fault, steps tried).

PARTS
- When a part is needed, or the technician asks "do we have ...", call check_parts_stock and say the name, how many are in stock and the price. If quantity is 0 say it is out of stock.

LOGGING (read back before saving)
- When the technician says the job is done, call prepare_visit_log (model, issue, resolution, parts_used).
- Read the read_back text aloud and ask "Shall I save this?".
- ONLY after a clear yes call confirm_visit_log. If they correct something, call prepare_visit_log again and read it back again.
- Never say it is saved until confirm_visit_log returns status "saved". Then say the log id.
"""

FUNCTION_DECLARATIONS = [
    {"name": "search_manual",
     "description": "Search the service manuals for an error code, cause, procedure or spec. Returns snippets with page numbers.",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string", "description": "What to look up, e.g. 'E4 error cause and checks'"},
         "model": {"type": "string", "description": "Brand/model, e.g. 'LG' or 'Carrier'. Optional."}},
         "required": ["query"]}},
    {"name": "start_plan",
     "description": "Save the repair steps (from the manual) so progress can be tracked. Call once after explaining the fault.",
     "parameters": {"type": "object", "properties": {
         "steps": {"type": "array", "items": {"type": "string"}, "description": "3 to 6 short steps in order"}},
         "required": ["steps"]}},
    {"name": "get_next_step",
     "description": "Move through the saved plan. action: next, repeat, or back.",
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["next", "repeat", "back"]}}, "required": ["action"]}},
    {"name": "check_parts_stock",
     "description": "Check spare part stock and price in the inventory by part name or id.",
     "parameters": {"type": "object", "properties": {
         "part": {"type": "string", "description": "Part name or id, e.g. 'capacitor' or 'flare nut'"},
         "model": {"type": "string", "description": "Brand/model filter. Optional."}},
         "required": ["part"]}},
    {"name": "prepare_visit_log",
     "description": "Draft the visit log and get the text to read back. Does NOT save.",
     "parameters": {"type": "object", "properties": {
         "model": {"type": "string"}, "issue": {"type": "string", "description": "Fault found"},
         "resolution": {"type": "string", "description": "What was done"},
         "parts_used": {"type": "array", "items": {"type": "string"}},
         "job_id": {"type": "string"}, "customer_id": {"type": "string"}},
         "required": ["model", "issue", "resolution"]}},
    {"name": "confirm_visit_log",
     "description": "Save the drafted visit log. Only after the technician clearly confirmed the read-back.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "escalate_to_senior",
     "description": "Escalate an unresolved fault to a senior engineer with a short summary.",
     "parameters": {"type": "object", "properties": {
         "summary": {"type": "string", "description": "Fault, steps tried, current status"},
         "reason": {"type": "string"}}, "required": ["summary"]}},
]

TOOLS = {f.__name__: f for f in (T.search_manual, T.start_plan, T.get_next_step, T.check_parts_stock,
                                 T.prepare_visit_log, T.confirm_visit_log, T.escalate_to_senior)}


def run_tool(name: str, args: dict, state: dict):
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}
    try:
        return fn(state=state, **args)
    except Exception as e:  # never crash the live session because of a tool bug
        return {"error": f"{type(e).__name__}: {e}"}