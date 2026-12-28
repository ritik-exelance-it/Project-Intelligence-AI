"""Single inspection pipeline: parse, screen, assess quality and summarise risk."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any

from app.ingestion.parser import ParsedDocument, parse_document
from app.ingestion.trust_checker import Check, extract_document_text_for_trust, scan_trust

MIN_MEANINGFUL_CHARS = 20
MAX_GARBLED_RATIO = 0.05


@dataclass(frozen=True)
class InspectionResult:
    extracted_text: str
    extraction_metadata: dict[str, Any]
    checks: list[Check]
    overall_status: str
    risk_level: str


def _clean(value: Any) -> Any:
    """Remove NUL and lone surrogates, which PostgreSQL text/jsonb cannot store."""
    if isinstance(value, str):
        return value.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")
    if isinstance(value, dict):
        return {_clean(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def quality_checks(parsed: ParsedDocument, text: str) -> list[Check]:
    checks: list[Check] = []
    visible = "".join(text.split())

    if not visible:
        hint = " It may be a scanned image; OCR is not supported." if parsed.source_format == "pdf" else ""
        checks.append(("content_quality", "review_required", "high",
                       f"No text could be extracted.{hint}"))
    elif len(visible) < MIN_MEANINGFUL_CHARS:
        checks.append(("content_quality", "warning", "medium",
                       f"Very little content ({len(visible)} characters)"))
    else:
        checks.append(("content_quality", "passed", "info", "Document contains readable content"))

    # U+FFFD and private-use glyphs indicate broken font maps or wrong encodings.
    garbled = sum(1 for ch in visible if ch == "\ufffd" or "\ue000" <= ch <= "\uf8ff")
    if visible and garbled / len(visible) > MAX_GARBLED_RATIO:
        checks.append(("extraction_anomaly", "review_required", "high",
                       f"{garbled / len(visible):.0%} of extracted characters are unreadable"))
    else:
        checks.append(("extraction_anomaly", "passed", "info", "Extracted text looks readable"))

    if parsed.source_format in {"pdf", "docx"}:
        missing = [name for name in ("title", "author") if not parsed.metadata.get(name)]
        if missing:
            checks.append(("source_metadata", "warning", "low",
                           f"Missing source metadata: {', '.join(missing)}"))
        else:
            checks.append(("source_metadata", "passed", "info", "Title and author are present"))

    return checks


def summarise(checks: list[Check]) -> tuple[str, str]:
    """Return ``(overall_status, risk_level)``. Flags, not a certainty score."""
    statuses = {check[1] for check in checks}
    if "review_required" in statuses or "failed" in statuses:
        return "review_required", "high"
    if "warning" in statuses:
        return "warning", "medium"
    return "passed", "low"


def inspect_document(
    filename: str,
    file_content: bytes,
    extra_texts: tuple[str, ...] = (),
    max_text_chars: int = 2_000_000,
) -> InspectionResult:
    """Parse and screen one document. Raises ``DocumentParseError`` if unreadable."""
    parsed = parse_document(filename, file_content)
    text = _clean(parsed.extracted_text)

    trust = extract_document_text_for_trust(filename, file_content, parsed=parsed)
    checks: list[Check] = [
        *scan_trust(
            trust.text,
            metadata_texts=[filename, *extra_texts],
            parse_failed=trust.parse_failed,
            truncated=trust.truncated,
            parse_error=trust.error,
        ),
        *trust.structural_findings,
        *quality_checks(parsed, text),
    ]

    metadata: dict[str, Any] = {
        **parsed.metadata,
        "source_format": parsed.source_format,
        "block_count": len(parsed.blocks),
        "content_sha256": hashlib.sha256(" ".join(text.split()).lower().encode()).hexdigest(),
    }
    if parsed.page_count is not None:
        metadata["page_count"] = parsed.page_count

    if len(text) > max_text_chars:
        text = text[:max_text_chars]
        metadata["text_truncated"] = True
        checks.append(("extraction_truncation", "review_required", "high",
                       f"Stored text was cut at {max_text_chars:,} characters"))

    checks = _clean([list(c) for c in checks])
    checks = [tuple(c) for c in checks]
    overall, risk = summarise(checks)
    return InspectionResult(text, _clean(metadata), checks, overall, risk)
