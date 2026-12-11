"""Build the document index (in memory).   uv run python -m app.rag.ingest

One chunk per page, so table rows stay whole and every citation has an exact page.
The fare family comes from the document's own title text.
"""
from __future__ import annotations

import functools
import re
from pathlib import Path

import chromadb
import pymupdf
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

DOCS = Path(__file__).resolve().parents[2] / "data" / "docs"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"


def load_chunks() -> list[dict]:
    chunks = []
    for path in sorted(DOCS.glob("*.pdf")):
        with pymupdf.open(path) as doc:
            first = doc[0].get_text()
            family = re.search(r"Fare Rules:\s*(\w+)", first)
            if family:
                doc_type, fare_family = "fare_rules", family.group(1)
            else:
                doc_type = "compensation" if "Compensation Policy" in first else "conditions"
                fare_family = "all"
            for number, page in enumerate(doc, 1):
                text = page.get_text()
                heading = re.search(r"^(\d+(?:–\d+)?)\. [A-Z].*$", text, re.M)
                chunks.append({"chunk_id": f"{path.name}#p{number}", "text": text, "source": path.name,
                               "page": number, "section": heading.group(0) if heading else "",
                               "doc_type": doc_type, "fare_family": fare_family})
    return chunks


def _flat(text: str) -> str:
    return " ".join(str(text or "").split())


@functools.lru_cache(maxsize=None)
def page_lines(source: str, page: int) -> tuple[str, ...]:
    """The page as quotable units: one per table row, one per paragraph, in the document's own words."""
    with pymupdf.open(DOCS / source) as doc:
        sheet = doc[page - 1]
        tables = sheet.find_tables().tables
        lines = []
        for x0, y0, x1, y1, text, *_ in sheet.get_text("blocks"):
            if any(pymupdf.Rect(x0, y0, x1, y1).intersects(t.bbox) for t in tables):
                continue
            if not text.startswith("Aurora Air |") and not re.fullmatch(r"Page \d+ of \d+", text.strip()):
                lines.append(_flat(text))
        for table in tables:
            header, *rows = table.extract()
            for row in rows:
                if len(row) == 2:
                    lines.append(f"{_flat(row[0])}: {_flat(row[1])}")
                else:
                    lines.append("; ".join(f"{_flat(h)}: {_flat(c)}" for h, c in zip(header, row)))
    return tuple(line for line in lines if line)


@functools.lru_cache(maxsize=1)
def build_index():
    chunks = load_chunks()
    collection = chromadb.EphemeralClient().get_or_create_collection(
        "aurora", embedding_function=SentenceTransformerEmbeddingFunction(model_name=EMBED_MODEL),
        metadata={"hnsw:space": "cosine"})
    collection.upsert(ids=[c["chunk_id"] for c in chunks], documents=[c["text"] for c in chunks],
                      metadatas=[{k: c[k] for k in ("source", "page", "section", "doc_type", "fare_family")}
                                 for c in chunks])
    return collection


def main() -> None:
    print(f"indexed {build_index().count()} pages from {DOCS}")


if __name__ == "__main__":
    main()
