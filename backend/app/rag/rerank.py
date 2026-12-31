"""Rerank search results with FlashRank, a small model that runs on the CPU.

Searching never downloads anything. Fetch the model once with:
    python -m app.rag.rerank --download
"""
from __future__ import annotations

import shutil
import sys
import threading
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Sequence

from app.core.config import settings
from app.core.logging import get_logger

if TYPE_CHECKING:
    from app.rag.retrievers.hybrid import SearchResult

logger = get_logger(__name__)

# The most rows hybrid_search_chunks returns.
RERANK_CANDIDATES = 20

_lock = threading.Lock()
_ranker: Any = None
_load_failed = False


def _model_is_downloaded() -> bool:
    from flashrank.Config import model_file_map

    model_file = model_file_map[settings.RERANK_MODEL]
    return (Path(settings.RERANK_CACHE_DIR) / settings.RERANK_MODEL / model_file).is_file()


def _create_ranker() -> Any:
    from flashrank import Ranker

    return Ranker(
        model_name=settings.RERANK_MODEL,
        cache_dir=settings.RERANK_CACHE_DIR,  # FlashRank's default is /tmp
        max_length=512,
        log_level="WARNING",
    )


def get_ranker() -> Any | None:
    """Load the model once per process. None if it cannot be used."""
    global _ranker, _load_failed
    with _lock:
        if _ranker is None and not _load_failed:
            try:
                # Creating a Ranker without the files would start a download.
                if not _model_is_downloaded():
                    raise FileNotFoundError("model is not downloaded")
                _ranker = _create_ranker()
            except Exception as error:
                _load_failed = True  # restart the API to try again
                logger.warning("rerank_model_unavailable", error_type=type(error).__name__)
        return _ranker


def rerank(query: str, results: Sequence[SearchResult]) -> list[SearchResult]:
    """Return the results best first. On any problem, keep the order given."""
    ranker = get_ranker() if results else None
    if ranker is None:
        return list(results)
    try:
        from flashrank import RerankRequest

        passages = [
            {"id": index, "text": "\n".join(filter(None, (row.heading_path, row.content)))}
            for index, row in enumerate(results)
        ]
        ranked = ranker.rerank(RerankRequest(query=query, passages=passages))
        ordered = [
            replace(results[item["id"]], rerank_score=float(item["score"]))
            for item in ranked
        ]
        if len(ordered) != len(results):
            raise ValueError("reranker changed the number of results")
        return ordered
    except Exception as error:
        logger.warning("rerank_failed", error_type=type(error).__name__)
        return list(results)


def download() -> Path:
    """Fetch the model into the cache folder."""
    model_dir = Path(settings.RERANK_CACHE_DIR) / settings.RERANK_MODEL
    # A half-finished download leaves a folder FlashRank would treat as complete.
    if model_dir.exists() and not _model_is_downloaded():
        shutil.rmtree(model_dir)
    _create_ranker()
    return model_dir


if __name__ == "__main__":
    if sys.argv[1:] != ["--download"]:
        sys.exit("Usage: python -m app.rag.rerank --download")
    print(f"Model ready in {download()}")
