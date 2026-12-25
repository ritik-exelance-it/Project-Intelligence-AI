"""Best-effort prompt-injection and suspicious-URL detection."""

import re
import unicodedata
from typing import Iterable
from urllib.parse import urlsplit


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


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return ZERO_WIDTH_RE.sub("", text)


def suspicious_url(url: str) -> str | None:
    candidate = url.rstrip(".,;:)]")
    parsed = urlsplit(candidate)
    if parsed.scheme.lower() not in {"http", "https"}:
        return "non-http or unsupported URL scheme"

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return "URL has no valid host"
    if "@" in candidate:
        return "URL contains user information"
    if "xn--" in host:
        return "URL uses punycode"
    if host in SHORTENER_HOSTS:
        return "URL uses a known shortener"
    if re.search(r"(^|:)(10\.|127\.|169\.254\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", host):
        return "URL uses an IP literal or private-address host"
    if host.endswith(".localhost") or host in {"localhost", "0.0.0.0"}:
        return "URL uses a local host"
    if re.match(r"^(?:\d{1,3}\.){3}\d{1,3}$", host):
        return "URL uses an IP literal"
    if host.startswith("169.254.") or host.startswith("fe80:"):
        return "URL uses a link-local host"
    return None


def scan_trust(
    body_text: str,
    metadata_texts: Iterable[str] = (),
) -> list[tuple[str, str, str, str]]:
    """Scan text and metadata and return validation-check records."""
    texts = [normalize_text(body_text), *(
        normalize_text(text) for text in metadata_texts if text
    )]
    combined = "\n".join(texts)
    checks: list[tuple[str, str, str, str]] = []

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


def extract_document_text(extension: str, file_content: bytes) -> str:
    """Extract a bounded text view for trust scanning."""
    if extension == ".pdf":
        try:
            import fitz

            document = fitz.open(stream=file_content, filetype="pdf")
            parts = []
            for page in document:
                parts.append(page.get_text("text"))
                parts.append(str(page.get_links()))
            document.close()
            return "\n".join(parts)[:500_000]
        except Exception:
            return ""

    if extension == ".docx":
        try:
            import io

            from docx import Document

            document = Document(io.BytesIO(file_content))
            parts = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    parts.extend(cell.text for cell in row.cells)
            return "\n".join(parts)[:500_000]
        except Exception:
            return ""

    if extension in {".txt", ".md", ".csv"}:
        try:
            return file_content.decode("utf-8-sig")[:500_000]
        except UnicodeDecodeError:
            return ""

    return ""
