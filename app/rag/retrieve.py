"""Hybrid search: meaning (embeddings) and exact words (BM25), merged by reciprocal rank fusion.

Both rankings see only the pages that pass the filters, so the fare-family lock holds for either.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from app.contract import traced_tool
from app.rag.ingest import build_index

RRF_K = 60
_STOP = set("a an and are can do does for from get how i if in is it me my of on or the to we what with you your".split())


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in _STOP]


def bm25_rank(query: str, docs: dict[str, str], k1: float = 1.5, b: float = 0.75) -> list[str]:
    """Ids of the documents sharing a word with the query, best first."""
    counts = {i: Counter(_tokens(text)) for i, text in docs.items()}
    if not counts:
        return []
    average = sum(sum(c.values()) for c in counts.values()) / len(counts)
    scores: dict[str, float] = {}
    for term in set(_tokens(query)):
        holding = [i for i, c in counts.items() if term in c]
        idf = math.log(1 + (len(counts) - len(holding) + 0.5) / (len(holding) + 0.5))
        for i in holding:
            tf = counts[i][term]
            length = sum(counts[i].values())
            scores[i] = scores.get(i, 0.0) + idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / average))
    return sorted(scores, key=lambda i: (-scores[i], i))


def rrf(rankings: list[list[str]], k: int = RRF_K) -> list[str]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, i in enumerate(ranking, 1):
            scores[i] = scores.get(i, 0.0) + 1 / (k + rank)
    return sorted(scores, key=lambda i: -scores[i])  # ties keep the first ranking's order


@traced_tool("retrieve")
def retrieve(query: str, filters: dict, top_k: int = 6) -> list[dict]:
    """filters are the ones applied, e.g. {"fare_family": ["Light", None]}; None means documents for everyone."""
    clauses = []
    for key, value in filters.items():
        values = value if isinstance(value, list) else [value]
        clauses.append({key: {"$in": ["all" if v is None else v for v in values]}})
    where = None if not clauses else clauses[0] if len(clauses) == 1 else {"$and": clauses}
    index = build_index()
    allowed = index.get(where=where, include=["documents", "metadatas"])
    if not allowed["ids"]:
        return []
    docs = dict(zip(allowed["ids"], allowed["documents"]))
    meta = dict(zip(allowed["ids"], allowed["metadatas"]))
    by_meaning = index.query(query_texts=[query], n_results=len(docs), where=where)["ids"][0]
    return [{"chunk_id": i, "source": meta[i]["source"], "page": meta[i]["page"], "section": meta[i]["section"],
             "text": docs[i]} for i in rrf([by_meaning, bm25_rank(query, docs)])[:top_k]]
