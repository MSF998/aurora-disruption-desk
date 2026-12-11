from __future__ import annotations

from app.contract import traced_tool


@traced_tool("retrieve")
def retrieve(query: str, filters: dict, top_k: int = 6) -> list[dict]:
    """filters must be the ones actually applied, e.g. {"fare_family": ["Light", null]} or {"doc_type": "conditions"}. TODO."""
    raise NotImplementedError
