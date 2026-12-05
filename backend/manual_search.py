"""Real manual search over the PDFs in the repo's manuals/ folder (no cloud needed).

Contract used by the agent (do not change):
    search(query, model=None) -> list of {"text", "page", "source"}

Test without voice:   python backend/manual_search.py "E4 error no cooling" "LG"
"""
import json
import logging
import math
import re
import sys
import threading
from pathlib import Path

from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)  # hide harmless font warnings
MANUALS_DIR = Path(__file__).resolve().parent.parent / "manuals"
CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "manual_cache.json"
_lock = threading.Lock()
_pages = None  # list of dicts: {"source", "page", "text", "tokens"}
_df = {}


def _tok(s: str):
    s = s.lower()
    toks = re.findall(r"[a-z0-9]+", s)
    # also join letter+digit codes written like "E-4" or "E 4" -> "e4"
    toks += [a + b for a, b in re.findall(r"\b([a-z]{1,3})[-\s]([0-9]{1,3})\b", s)]
    return toks


def _load():
    with _lock:
        _load_locked()


def _load_locked():
    """Read every PDF once. The text is cached in data/manual_cache.json so later starts take a second."""
    global _pages
    if _pages is not None:
        return
    _pages = []
    try:
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    changed = False
    for pdf in sorted(MANUALS_DIR.glob("*.pdf")):
        st = pdf.stat()
        sig = [st.st_size]  # size only, so the cache still works after the files are copied elsewhere
        entry = cache.get(pdf.name)
        if entry and entry.get("sig") == sig:
            texts = entry["pages"]
            print(f"[manual_search] {pdf.name}: {len(texts)} pages (cached)")
        else:
            print(f"[manual_search] reading {pdf.name} (first time only, can take a minute)...")
            try:
                reader = PdfReader(str(pdf))
            except Exception as e:
                print(f"[manual_search] cannot open {pdf.name}: {e}")
                continue
            texts = []
            for pg in reader.pages:
                try:
                    texts.append(pg.extract_text() or "")
                except Exception:
                    texts.append("")
            cache[pdf.name] = {"sig": sig, "pages": texts}
            changed = True
            with_text = sum(1 for t in texts if t.strip())
            print(f"[manual_search] {pdf.name}: {len(texts)} pages, {with_text} with text")
            if with_text == 0:
                print(f"[manual_search] WARNING {pdf.name} has no extractable text (scanned PDF?)")
        for i, text in enumerate(texts, start=1):
            _pages.append({"source": pdf.stem, "page": i, "text": text, "tokens": _tok(text)})
    if changed:
        try:
            CACHE_PATH.parent.mkdir(exist_ok=True)
            CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
        except Exception as e:
            print("[manual_search] could not write cache:", e)
    for p in _pages:
        for t in set(p["tokens"]):
            _df[t] = _df.get(t, 0) + 1
    print(f"[manual_search] ready: {len(_pages)} pages searchable")


def _is_code(t):  # looks like an error code: letters+digits, e.g. e4, ch05, f1
    return bool(re.fullmatch(r"[a-z]{1,3}[0-9]{1,3}", t))


def _snippet(text, qtoks, width=1400):
    flat = re.sub(r"[ \t]+", " ", text)
    flat = re.sub(r"\n\s*\n+", "\n", flat).strip()
    low = flat.lower()
    pos = -1
    for t in qtoks:
        if _is_code(t):
            m = re.search(r"\b" + re.escape(t[0:len(re.match(r'[a-z]+', t).group())]) + r"[-\s]?" + t[len(re.match(r'[a-z]+', t).group()):] + r"\b", low)
            if m:
                pos = m.start()
                break
    if pos < 0:
        pos = 0
    start = max(0, pos - 200)
    return flat[start:start + width]


def search(query: str, model: str | None = None):
    _load()
    if not _pages:
        return []
    qtoks = [t for t in _tok(query) if len(t) > 1 or t.isdigit()]
    stop = {"the", "is", "of", "and", "to", "on", "in", "what", "does", "mean", "for", "a", "an", "my", "it", "how"}
    qtoks = [t for t in qtoks if t not in stop]
    mtoks = [t for t in _tok(model or "") if len(t) > 1]
    n = len(_pages)
    scored = []
    for p in _pages:
        if not p["tokens"]:
            continue
        tf = {}
        for t in p["tokens"]:
            tf[t] = tf.get(t, 0) + 1
        score = 0.0
        for t in set(qtoks):
            if t in tf:
                idf = math.log(1 + n / (1 + _df.get(t, 0)))
                w = 3.0 if _is_code(t) else 1.0
                score += w * idf * (1 + math.log(tf[t]))
        if score <= 0:
            continue
        src = p["source"].lower()
        if any(m in src for m in mtoks):  # brand/model hint matches the manual's file name
            score *= 1.6
        scored.append((score, p))
    scored.sort(key=lambda x: -x[0])
    return [
        {"text": _snippet(p["text"], qtoks), "page": p["page"], "source": p["source"]}
        for _, p in scored[:4]
    ]


if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else "error code"
    m = sys.argv[2] if len(sys.argv) > 2 else None
    hits = search(q, m)
    if not hits:
        print("NO RESULTS")
    for h in hits:
        print(f"\n--- {h['source']}  page {h['page']} ---\n{h['text'][:600]}")