"""Show the top 3 passages with and without reranking. Read only.

    python -m app.rag.compare_rerank "first question" "second question"
"""
from __future__ import annotations

import sys
import time

from app.core.config import settings
from app.core.supabase import get_supabase
from app.rag.rerank import get_ranker, rerank
from app.rag.retrievers.hybrid import HybridRetriever, SearchResult


def _show(title: str, results: list[SearchResult]) -> None:
    print(f"  {title}")
    for position, row in enumerate(results[:3], start=1):
        text = " ".join(row.content.split())[:150]
        print(f"    {position}. {row.document_title} | page {row.page_number} | {row.heading_path}")
        print(f"       {text}")


def main(questions: list[str]) -> None:
    if not questions:
        sys.exit('Usage: python -m app.rag.compare_rerank "your question"')
    if get_ranker() is None:
        sys.exit("No model. Run: python -m app.rag.rerank --download")
    settings.RERANK_ENABLED = False  # fetch the plain order, then rerank it here
    retriever = HybridRetriever(get_supabase())
    try:
        for question in questions:
            rows = retriever.search(question, limit=20)
            start = time.perf_counter()
            reranked = rerank(question, rows)
            elapsed = time.perf_counter() - start
            print(f"\nQ: {question}")
            _show("Without reranking", rows)
            _show(f"With reranking ({elapsed:.2f}s for {len(rows)} passages)", reranked)
    finally:
        retriever.close()


if __name__ == "__main__":
    main(sys.argv[1:])
