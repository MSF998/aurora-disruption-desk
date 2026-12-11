from __future__ import annotations

from app.contract import traced_tool
from app.rag.ingest import build_index


@traced_tool("retrieve")
def retrieve(query: str, filters: dict, top_k: int = 6) -> list[dict]:
    """filters are the ones applied, e.g. {"fare_family": ["Light", None]}; None means documents for everyone."""
    clauses = []
    for key, value in filters.items():
        values = value if isinstance(value, list) else [value]
        clauses.append({key: {"$in": ["all" if v is None else v for v in values]}})
    where = None if not clauses else clauses[0] if len(clauses) == 1 else {"$and": clauses}
    found = build_index().query(query_texts=[query], n_results=top_k, where=where)
    return [{"chunk_id": i, "source": m["source"], "page": m["page"], "section": m["section"], "text": d}
            for i, d, m in zip(found["ids"][0], found["documents"][0], found["metadatas"][0])]
