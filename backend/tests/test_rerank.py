"""Reranking tests. A fake model is used: nothing is downloaded."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import numpy as np
import pytest

from app.core.config import settings
from app.rag import rerank as rerank_module
from app.rag.retrievers.hybrid import HybridRetriever


@pytest.fixture(autouse=True)
def fresh_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setattr(rerank_module, "_ranker", None)
    monkeypatch.setattr(rerank_module, "_load_failed", False)
    monkeypatch.setattr(settings, "RERANK_CACHE_DIR", str(tmp_path))


class ReverseRanker:
    """Ranks the last passage first, with numpy scores like FlashRank."""

    def __init__(self) -> None:
        self.passages: list[dict[str, Any]] = []

    def rerank(self, request: Any) -> list[dict[str, Any]]:
        self.passages = request.passages
        return [
            {**passage, "score": np.float32(1 / (position + 1))}
            for position, passage in enumerate(reversed(request.passages))
        ]


def _row(number: int) -> dict[str, Any]:
    keys = ("document_id", "version_id", "project_id", "project_name",
            "document_title", "filename")
    return {
        **{key: "x" for key in keys},
        "chunk_id": f"c{number}", "heading_path": "Setup", "page_number": 1,
        "chunk_index": number, "content": f"text {number}", "metadata": {},
        "vector_rank": number, "keyword_rank": None, "rrf_score": 1 / number,
    }


def _search(rows: int, limit: int) -> tuple[list[Any], dict[str, Any]]:
    db = Mock()
    db.rpc.return_value.execute.return_value = SimpleNamespace(
        data=[_row(number) for number in range(1, rows + 1)]
    )
    embeddings = Mock()
    embeddings.embed_batch.return_value = [[0.0] * 768]
    results = HybridRetriever(db, embeddings=embeddings).search("q", limit=limit)
    return results, db.rpc.call_args.args[1]


def test_off_keeps_order_and_asks_only_for_limit() -> None:
    results, params = _search(rows=3, limit=3)
    assert params["p_match_count"] == 3
    assert [r.chunk_id for r in results] == ["c1", "c2", "c3"]
    assert all(r.rerank_score is None for r in results)


def test_on_reranks_twenty_and_cuts_to_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = ReverseRanker()
    monkeypatch.setattr(settings, "RERANK_ENABLED", True)
    monkeypatch.setattr(rerank_module, "_ranker", fake)

    results, params = _search(rows=20, limit=2)

    assert params["p_match_count"] == 20
    assert [r.chunk_id for r in results] == ["c20", "c19"]
    assert all(type(r.rerank_score) is float for r in results)
    assert results[0].rrf_score == 1 / 20
    assert fake.passages[0]["text"] == "Setup\ntext 1"


def test_missing_model_keeps_order_and_never_downloads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create = Mock()
    monkeypatch.setattr(settings, "RERANK_ENABLED", True)
    monkeypatch.setattr(rerank_module, "_create_ranker", create)

    results, _ = _search(rows=3, limit=2)

    assert [r.chunk_id for r in results] == ["c1", "c2"]
    create.assert_not_called()


def test_load_failure_is_tried_once(monkeypatch: pytest.MonkeyPatch) -> None:
    create = Mock(side_effect=RuntimeError("broken"))
    monkeypatch.setattr(rerank_module, "_model_is_downloaded", lambda: True)
    monkeypatch.setattr(rerank_module, "_create_ranker", create)

    assert rerank_module.get_ranker() is None
    assert rerank_module.get_ranker() is None
    assert create.call_count == 1


def test_ranker_error_keeps_order(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = Mock()
    broken.rerank.side_effect = RuntimeError("boom")
    monkeypatch.setattr(settings, "RERANK_ENABLED", True)
    monkeypatch.setattr(rerank_module, "_ranker", broken)

    results, _ = _search(rows=3, limit=3)

    assert [r.chunk_id for r in results] == ["c1", "c2", "c3"]


def test_no_results_does_not_load_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    load = Mock()
    monkeypatch.setattr(rerank_module, "get_ranker", load)
    assert rerank_module.rerank("q", []) == []
    load.assert_not_called()


def test_half_downloaded_model_is_fetched_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any,
) -> None:
    partial = tmp_path / settings.RERANK_MODEL
    partial.mkdir()
    (partial / "half.tmp").write_text("x")
    monkeypatch.setattr(rerank_module, "_create_ranker", Mock())

    rerank_module.download()

    assert not partial.exists()
