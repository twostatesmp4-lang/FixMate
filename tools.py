import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)

MANUALS_DIR = "manuals"
INVENTORY_PATH = "data/inventory.json"
VISIT_LOG_PATH = "data/visit_logs.jsonl"
STOPWORDS = {"is", "in", "on", "at", "to", "of", "the", "and", "or", "for", "what", "shows", "a", "an"}


# --- TASK B: search_manual ---
def search_manual(query: str, model: str, top_k: int = 3) -> list[dict]:
    """Search PDF manuals matching `model` and return top matching pages with text + page number."""
    model_tokens = [t for t in re.findall(r"\w+", model.lower()) if len(t) >= 2]
    query_terms = [
        t for t in re.findall(r"\w+", query.lower())
        if len(t) >= 2 and t not in STOPWORDS
    ]

    if not os.path.isdir(MANUALS_DIR):
        return [{"error": f"Manuals directory '{MANUALS_DIR}' not found"}]

    scored_files = []
    for f in os.listdir(MANUALS_DIR):
        if f.lower().endswith(".pdf"):
            fname = f.lower()
            matches = sum(1 for tok in model_tokens if tok in fname)
            if matches > 0:
                scored_files.append((matches, f))

    if not scored_files:
        return [{"error": f"No manual found for model '{model}' in {MANUALS_DIR}/"}]

    max_matches = max(m for m, _ in scored_files)
    matching_files = [f for m, f in scored_files if m == max_matches]

    results = []
    for filename in matching_files:
        path = os.path.join(MANUALS_DIR, filename)
        reader = PdfReader(path)
        for page_idx, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            text_lower = text.lower()

            score = 0
            for term in set(query_terms):
                count = text_lower.count(term)
                if count > 0:
                    is_code = any(c.isdigit() for c in term)
                    weight = 25 if is_code else 10
                    score += weight + min(count, 5)

            if score > 0:
                results.append({
                    "file": filename,
                    "page": page_idx,
                    "score": score,
                    "text": text.strip()[:1500],
                })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:top_k]


# --- TASK C: check_parts_stock ---
def check_parts_stock(part_query: str, model: str | None = None) -> list[dict]:
    """Check stock by part ID or name, optionally filtered by AC brand/model."""
    with open(INVENTORY_PATH, encoding="utf-8") as f:
        inventory = json.load(f)

    q = part_query.lower().strip()
    model_tokens = [t for t in re.findall(r"\w+", (model or "").lower()) if len(t) >= 2]

    matches = []
    for item in inventory:
        name_match = q in item["name"].lower() or q in item["part_id"].lower()
        model_match = (
            not model_tokens
            or any(tok in m.lower() for tok in model_tokens for m in item["models"])
        )
        if name_match and model_match:
            matches.append({**item, "in_stock": item["qty"] > 0})

    return matches


# --- TASK D: create_visit_log ---
def create_visit_log(
    job_id: str,
    customer_id: str,
    model: str,
    issue: str,
    resolution: str,
    parts_used: list[str] | None = None,
) -> dict:
    os.makedirs(os.path.dirname(VISIT_LOG_PATH), exist_ok=True)

    record = {
        "log_id": f"LOG-{uuid.uuid4().hex[:8].upper()}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "job_id": job_id,
        "customer_id": customer_id,
        "model": model,
        "issue": issue,
        "resolution": resolution,
        "parts_used": parts_used or [],
    }

    with open(VISIT_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

    return {"status": "saved", "record": record}