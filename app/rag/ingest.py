"""Build the document index.   uv run python -m app.rag.ingest

TODO:
  * Metadata per chunk: source (file base name), page, section, doc_type (fare_rules | conditions | compensation),
    fare_family (Light | Classic | Flex | null for documents that apply to everyone).
  * Take the fare family from the document's own title text, not only from the file name.
  * Keep table rows whole (fare summary, compensation bands, care thresholds, cause codes).
"""
from __future__ import annotations

from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / "data" / "docs"


def main() -> None:
    print([p.name for p in sorted(DOCS.glob("*.pdf"))])
    raise NotImplementedError


if __name__ == "__main__":
    main()
