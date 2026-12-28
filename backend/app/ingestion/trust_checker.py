"""Best-effort prompt-injection, suspicious-URL, and extraction-integrity checks."""

from dataclasses import dataclass
import io
import ipaddress
import re
import unicodedata
import zipfile
from typing import Iterable
from urllib.parse import urlsplit

from app.ingestion.parser import DocumentParseError, parse_document


MAX_SCAN_TEXT_CHARS = 500_000
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
URL_RE = re.compile(r"(?i)\b(?:https?://|ftp://|file://|www\.)[^\s<>\"]+", re.UNICODE)
INJECTION_RE = re.compile(
    r"(?i)\b("
    r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|rules)|"
    r"disregard\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|rules)|"
    r"reveal\s+(?:the\s+)?(?:system|hidden|developer)\s+(?:prompt|message)|"
    r"bypass\s+(?:safety|security|filters)|"
    r"act\s+as\s+an?\s+unrestricted"
    r")"
)
SHORTENER_HOSTS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "goo.gl",
    "ow.ly",
    "is.gd",
}


@dataclass(frozen=True)
class ExtractedTrustText:
    """Bounded text view produced for trust scanning along with extraction flags."""

    text: str
    parse_failed: bool = False
    truncated: bool = False
    error: str | None = None


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return ZERO_WIDTH_RE.sub("", text)


def suspicious_url(url: str) -> str | None:
    candidate = url.rstrip(".,;:)]")
    if candidate.lower().startswith("www."):
        candidate = f"http://{candidate}"

    parsed = urlsplit(candidate)
    if parsed.scheme.lower() not in {"http", "https"}:
        return "non-http or unsupported URL scheme"

    if parsed.username is not None or parsed.password is not None:
        return "URL contains user information"

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return "URL has no valid host"
    if "xn--" in host:
        return "URL uses punycode"
    if any(host == shortener or host.endswith(f".{shortener}") for shortener in SHORTENER_HOSTS):
        return "URL uses a known shortener"
    if host == "localhost" or host.endswith(".localhost"):
        return "URL uses a local host"

    try:
        ip_value = ipaddress.ip_address(host)
    except ValueError:
        return None

    if ip_value.is_link_local:
        return "URL uses a link-local host"
    if ip_value.is_loopback or ip_value.is_unspecified:
        return "URL uses a local host"
    if ip_value.is_private:
        return "URL uses an IP literal or private-address host"
    return "URL uses an IP literal"


def scan_trust(
    body_text: str,
    metadata_texts: Iterable[str] = (),
    *,
    parse_failed: bool = False,
    truncated: bool = False,
    parse_error: str | None = None,
) -> list[tuple[str, str, str, str]]:
    """Scan text, metadata, and extraction flags and return validation-check records."""
    texts = [
        normalize_text(body_text),
        *(normalize_text(text) for text in metadata_texts if text),
    ]
    combined = "\n".join(texts)
    checks: list[tuple[str, str, str, str]] = []

    if parse_failed:
        reason = parse_error or "document could not be parsed"
        checks.append((
            "extraction_integrity",
            "review_required",
            "high",
            f"Document parsing failed during trust scan: {reason[:200]}",
        ))

    if truncated:
        checks.append((
            "extraction_truncation",
            "review_required",
            "high",
            "Extracted text exceeded the trust scan limit and was truncated before scanning completed",
        ))

    if INJECTION_RE.search(combined):
        checks.append((
            "prompt_injection",
            "review_required",
            "high",
            "Potential prompt-injection wording was found",
        ))
    else:
        checks.append((
            "prompt_injection",
            "passed",
            "info",
            "No prompt-injection wording was found",
        ))

    suspicious = []
    for match in URL_RE.findall(combined):
        reason = suspicious_url(match)
        if reason:
            suspicious.append(f"{match[:200]}: {reason}")

    if suspicious:
        checks.append((
            "suspicious_url",
            "review_required",
            "high",
            "; ".join(suspicious),
        ))
    else:
        checks.append((
            "suspicious_url",
            "passed",
            "info",
            "No suspicious URLs were found",
        ))

    return checks


def _extract_pdf_supplemental_text(file_content: bytes) -> str:
    """Extract PDF link URIs not included in structured content blocks."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    document = None
    try:
        document = fitz.open(stream=file_content, filetype="pdf")
        uris: list[str] = []
        for page in document:
            for link in page.get_links():
                uri = link.get("uri")
                if uri:
                    uris.append(str(uri))
        return "\n".join(uris)
    finally:
        if document is not None:
            document.close()


def _extract_docx_supplemental_text(file_content: bytes) -> str:
    """Extract DOCX headers, footers, and comments not included in body blocks."""
    from docx import Document

    document = Document(io.BytesIO(file_content))
    parts: list[str] = []
    for section in document.sections:
        parts.extend(p.text for p in section.header.paragraphs if p.text)
        parts.extend(p.text for p in section.footer.paragraphs if p.text)

    with zipfile.ZipFile(io.BytesIO(file_content)) as archive:
        for name in archive.namelist():
            if name.lower().endswith("comments.xml"):
                raw_xml = archive.read(name).decode("utf-8", errors="ignore")
                stripped = re.sub(r"<[^>]+>", " ", raw_xml)
                if stripped.strip():
                    parts.append(stripped)
    return "\n".join(parts)


def extract_document_text_for_trust(
    extension: str,
    file_content: bytes,
    max_chars: int = MAX_SCAN_TEXT_CHARS,
) -> ExtractedTrustText:
    """Extract a bounded text view (including metadata and hidden surfaces) for trust scanning.

    Uses the unified ``parse_document`` parsers for body text and metadata, then
    augments with PDF link URIs and DOCX headers/footers/comments. Flags
    ``parse_failed=True`` if parsing raises and ``truncated=True`` if the
    extracted text exceeds ``max_chars``.
    """
    raw = extension.strip()
    basename = raw.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if basename.startswith(".") and basename.count(".") == 1:
        ext = basename.lower()
    elif "." in basename and not basename.endswith("."):
        ext = f".{basename.rsplit('.', 1)[-1].lower()}"
    elif basename:
        ext = f".{basename.lower()}"
    else:
        ext = ""

    parts: list[str] = []
    parse_failed = False
    parse_error: str | None = None

    try:
        parsed = parse_document(ext, file_content)
        for value in parsed.metadata.values():
            if isinstance(value, (str, int, float, bool)) and str(value).strip():
                parts.append(str(value))
        if parsed.extracted_text:
            parts.append(parsed.extracted_text)
    except (DocumentParseError, Exception) as exc:
        parse_failed = True
        parse_error = str(exc)

    if not parse_failed:
        try:
            if ext == ".pdf":
                supplemental = _extract_pdf_supplemental_text(file_content)
                if supplemental:
                    parts.append(supplemental)
            elif ext == ".docx":
                supplemental = _extract_docx_supplemental_text(file_content)
                if supplemental:
                    parts.append(supplemental)
        except Exception as exc:
            parse_failed = True
            parse_error = str(exc)

    combined = "\n".join(part for part in parts if part)
    truncated = len(combined) > max_chars
    if truncated:
        combined = combined[:max_chars]

    return ExtractedTrustText(
        text=combined,
        parse_failed=parse_failed,
        truncated=truncated,
        error=parse_error,
    )


def extract_document_text(extension: str, file_content: bytes) -> str:
    """Extract a bounded text view (including metadata) for trust scanning."""
    return extract_document_text_for_trust(extension, file_content).text
