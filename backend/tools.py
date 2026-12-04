"""Tool implementations. Mehak plugs her manual search in via backend/manual_search.py."""

def search_manual(query: str, model: str | None = None):
    try:
        import manual_search  # Mehak's module
    except ImportError:
        return {"found": False, "note": "Manual search is not connected yet."}
    hits = manual_search.search(query, model)
    if not hits:
        return {"found": False, "note": "No matching section in the manuals."}
    return {"found": True, "results": hits[:4]}
