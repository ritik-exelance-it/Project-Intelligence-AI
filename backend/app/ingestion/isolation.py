"""Run parsing in a throwaway process with a wall-clock and memory limit."""

from __future__ import annotations

import multiprocessing
from typing import Any, Callable

from app.ingestion.extractors import DocumentParseError


def _child(connection: Any, memory_limit_mb: int, func: Callable, args: tuple) -> None:
    try:
        try:
            import resource  # POSIX only; Windows relies on the timeout and parser limits.

            limit = memory_limit_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        except (ImportError, ValueError, OSError):
            pass
        connection.send(("ok", func(*args)))
    except DocumentParseError as exc:
        connection.send(("parse_error", str(exc)))
    except MemoryError:
        connection.send(("parse_error", "Document needs more memory than the parser limit"))
    except BaseException as exc:  # report, never hang the parent
        connection.send(("error", type(exc).__name__))
    finally:
        connection.close()


def run_isolated(
    func: Callable,
    args: tuple,
    *,
    timeout_seconds: float,
    memory_limit_mb: int,
) -> Any:
    """Call a picklable module-level ``func`` in a child process."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_child, args=(sender, memory_limit_mb, func, args), daemon=True
    )
    process.start()
    sender.close()
    try:
        # Read before join: a large result would otherwise block the child forever.
        if not receiver.poll(timeout_seconds):
            raise DocumentParseError("Parsing exceeded the time limit")
        try:
            kind, value = receiver.recv()
        except EOFError as exc:
            raise RuntimeError("Parser process exited unexpectedly") from exc
    finally:
        receiver.close()
        process.join(timeout=5)
        if process.is_alive():
            process.kill()
            process.join()

    if kind == "ok":
        return value
    if kind == "parse_error":
        raise DocumentParseError(value)
    raise RuntimeError(f"Parser process failed: {value}")
