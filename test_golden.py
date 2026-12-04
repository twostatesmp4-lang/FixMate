import json
from tools import search_manual

with open("shared/demo_facts.json", encoding="utf-8") as f:
    facts = json.load(f)

unit = facts["unit"]
model = f"{unit['brand']} {unit['model']}"          # "Daikin FTKM35"
error_code = unit["error_code"]                     # "E4"
query = f"{error_code} cause {unit['expected_cause']}"

hits = search_manual(query=query, model=model)

if not hits or "error" in hits[0]:
    print("[FAIL]", hits[0] if hits else "No results returned")
    raise SystemExit(1)

top = hits[0]
if isinstance(top.get("page"), int) and error_code.lower() in top.get("text", "").lower():
    print(f"[PASS] Found '{error_code}' in {top['file']} on page {top['page']}")
    print("\n--- Snippet ---\n", top["text"][:500])
else:
    print(f"[FAIL] Top hit did not contain '{error_code}' with a page number.")
    raise SystemExit(1)