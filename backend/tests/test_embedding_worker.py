from unittest.mock import MagicMock

import httpx
import pytest

from app.ai.embeddings import EmbeddingError, InvalidEmbeddingError, OllamaEmbeddings
from app.ingestion.parser import parse_document
from app.workers.embedding_worker import process_job

JOB = {"id": "job-1", "attempts": 1, "document_version_id": "version-1"}


def _embedder(handler) -> OllamaEmbeddings:
    return OllamaEmbeddings(
        "http://ollama.test", "m", client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def _ok(request: httpx.Request) -> httpx.Response:
    import json

    count = len(json.loads(request.content)["input"])
    return httpx.Response(200, json={"embeddings": [[0.1] * 768] * count})


def _db(outcome: str, lease_held: bool = True) -> MagicMock:
    db = MagicMock()
    table = db.table.return_value
    table.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
        {"original_filename": "a.txt", "storage_path": "p/a.txt"}
    ]
    heartbeat = table.update.return_value.eq.return_value.eq.return_value.eq.return_value
    heartbeat.execute.return_value.data = [{}] if lease_held else []
    db.storage.from_.return_value.download.return_value = b"Some approved document text."
    db.rpc.return_value.execute.return_value.data = outcome
    return db


def test_chunks_are_saved_with_embeddings() -> None:
    db = _db("indexed")
    assert process_job(db, JOB, _embedder(_ok), parser=parse_document) == "indexed"
    name, params = db.rpc.call_args.args
    assert name == "complete_embed_job"
    assert len(params["p_chunks"][0]["embedding"]) == 768


def test_unreachable_server_is_retried_without_leaking_its_address() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused http://ollama.test")

    db = _db("pending")
    assert process_job(db, JOB, _embedder(down), parser=parse_document) == "pending"
    name, params = db.rpc.call_args.args
    assert name == "fail_ingestion_job"
    assert params["p_permanent"] is False
    assert "ollama.test" not in params["p_error"]


def test_lost_lease_writes_nothing() -> None:
    db = _db("indexed", lease_held=False)
    assert process_job(db, JOB, _embedder(_ok), parser=parse_document) is None
    db.rpc.assert_not_called()


@pytest.mark.parametrize("vectors", [[[0.1] * 5], [], [["x"] * 768]])
def test_bad_embeddings_are_rejected(vectors) -> None:
    embedder = _embedder(lambda _: httpx.Response(200, json={"embeddings": vectors}))
    with pytest.raises(InvalidEmbeddingError):
        embedder.embed_batch(["a"])


def test_server_error_is_temporary() -> None:
    with pytest.raises(EmbeddingError) as error:
        _embedder(lambda _: httpx.Response(500)).embed_batch(["a"])
    assert not isinstance(error.value, InvalidEmbeddingError)
