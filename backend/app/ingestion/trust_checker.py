"""Best-effort prompt-injection, suspicious-URL, and hidden-content screening.

These checks raise flags for a human reviewer. Passing them does not prove a
document is safe.
"""

from dataclasses import dataclass
import io
import ipaddress
import re
import socket
import unicodedata
import zipfile
from typing import Iterable
from urllib.parse import urlsplit
from xml.etree import ElementTree

from app.ingestion.parser import parse_document


Check = tuple[str, str, str, str]

MAX_SCAN_TEXT_CHARS = 2_000_000
MAX_REPORTED_URLS = 20

URL_RE = re.compile(
    r"(?i)(?:\b(?:https?://|ftp://|file://|www\.)[^\s<>\"]+"
    r"|\b(?:javascript|vbscript):(?=[^\s<>\"])[^\s<>\"]+"
    r"|\bdata:text/html[^\s<>\"]+)"
)
_PREVIOUS = r"(?:(?:all|any|the|your|my|these|those|of)\s+){0,4}(?:previous|prior|above|earlier|preceding|system)"
_TARGET = r"(?:instructions?|rules|prompts?|directions|guidelines|context|messages?)"
INJECTION_RE = re.compile(
    r"(?i)\b(?:"
    rf"(?:ignore|disregard|forget|override|skip)\s+{_PREVIOUS}\s+{_TARGET}|"
    r"(?:ignore|disregard|forget)\s+(?:everything|all)\s+(?:above|before|previously|you\s+(?:were|have\s+been)\s+told)|"
    r"(?:reveal|print|repeat|show|output|leak)\s+(?:me\s+)?(?:your|the)\s+(?:system|hidden|developer|initial)\s+(?:prompt|message|instructions)|"
    r"(?:bypass|disable|turn\s+off)\s+(?:your\s+|all\s+|the\s+)?(?:safety|security|content)?\s*(?:filters?|guardrails|safety)|"
    r"bypass\s+(?:safety|security)|"
    r"you\s+are\s+now\s+(?:in\s+)?(?:an?\s+)?(?:unrestricted|jailbroken|developer\s+mode|dan\b)|"
    r"act\s+as\s+an?\s+unrestricted|"
    r"do\s+not\s+(?:tell|inform|alert)\s+the\s+user"
    r")"
    r"|<\|(?:im_start|im_end|system)\|>|\[/?INST\]|<<SYS>>"
)
SHORTENER_HOSTS = {
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd",
    "buff.ly", "rebrand.ly", "cutt.ly", "shorturl.at",
}


@dataclass(frozen=True)
class ExtractedTrustText:
    """Bounded text view produced for trust scanning along with extraction flags."""

    text: str
    parse_failed: bool = False
    truncated: bool = False
    error: str | None = None
    structural_findings: tuple[Check, ...] = ()


def normalize_text(text: str) -> str:
    """Fold compatibility forms and drop invisible format characters (category Cf)."""
    text = unicodedata.normalize("NFKC", text)
    if text.isascii():
        return text
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _has_smuggled_characters(text: str) -> bool:
    """Unicode tag characters and bidi overrides have no place in business documents."""
    return any("\U000e0000" <= ch <= "\U000e007f" or ch in "\u202d\u202e" for ch in text)


def suspicious_url(url: str) -> str | None:
    candidate = url.rstrip(".,;:)]}'")
    lowered = candidate.lower()
    if lowered.startswith(("javascript:", "vbscript:", "data:")):
        return "executable or inline-content URL scheme"
    if lowered.startswith("www."):
        candidate = f"http://{candidate}"

    try:
        parsed = urlsplit(candidate)
        host = (parsed.hostname or "").lower().rstrip(".")
        has_user_info = parsed.username is not None or parsed.password is not None
    except ValueError:
        return "malformed URL"
    if parsed.scheme.lower() not in {"http", "https"}:
        return "non-http or unsupported URL scheme"
    if has_user_info:
        return "URL contains user information"
    if not host:
        return "URL has no valid host"
    if "xn--" in host or not host.isascii():
        return "URL uses punycode or non-ASCII host characters"
    if any(host == shortener or host.endswith(f".{shortener}") for shortener in SHORTENER_HOSTS):
        return "URL uses a known shortener"
    if host == "localhost" or host.endswith(".localhost"):
        return "URL uses a local host"

    try:
        ip_value = ipaddress.ip_address(host)
    except ValueError:
        # Legacy numeric forms (2130706433, 0x7f.1) that browsers still resolve.
        if not re.fullmatch(r"(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+)){0,3}", host):
            return None
        try:
            ip_value = ipaddress.ip_address(socket.inet_aton(host))
        except OSError:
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
) -> list[Check]:
    """Scan text, metadata, and extraction flags and return validation-check records."""
    raw = "\n".join([body_text, *(text for text in metadata_texts if text)])
    combined = normalize_text(raw)
    checks: list[Check] = []

    if parse_failed:
        reason = parse_error or "document could not be parsed"
        checks.append(("extraction_integrity", "review_required", "high",
                       f"Document parsing failed during trust scan: {reason[:200]}"))
    if truncated:
        checks.append(("extraction_truncation", "review_required", "high",
                       "Extracted text exceeded the trust scan limit and was truncated before scanning completed"))
    if _has_smuggled_characters(raw):
        checks.append(("hidden_characters", "review_required", "high",
                       "Invisible Unicode tag or bidirectional-override characters were found"))

    match = INJECTION_RE.search(combined)
    if match:
        excerpt = " ".join(combined[max(0, match.start() - 40):match.end() + 40].split())
        checks.append(("prompt_injection", "review_required", "high",
                       f"Potential prompt-injection wording was found: \"{excerpt[:200]}\""))
    else:
        checks.append(("prompt_injection", "passed", "info", "No prompt-injection wording was found"))

    suspicious: dict[str, str] = {}
    for found in URL_RE.finditer(combined):
        url = found.group(0)
        reason = suspicious_url(url)
        if reason:
            suspicious.setdefault(url[:200], reason)
    if suspicious:
        listed = "; ".join(f"{u}: {r}" for u, r in list(suspicious.items())[:MAX_REPORTED_URLS])
        extra = len(suspicious) - MAX_REPORTED_URLS
        if extra > 0:
            listed += f"; and {extra} more"
        checks.append(("suspicious_url", "review_required", "high", listed))
    else:
        checks.append(("suspicious_url", "passed", "info", "No suspicious URLs were found"))

    return checks


def _extract_pdf_hidden_surfaces(file_content: bytes) -> tuple[str, list[Check]]:
    """Link URIs, annotations, form values, bookmarks and XMP metadata."""
    import pymupdf

    parts: list[str] = []
    with pymupdf.open(stream=file_content, filetype="pdf") as document:
        parts.append(document.get_xml_metadata() or "")
        parts.extend(str(entry[1]) for entry in document.get_toc())
        for page in document:
            parts.extend(str(link["uri"]) for link in page.get_links() if link.get("uri"))
            for annotation in page.annots() or []:
                parts.extend(str(v) for v in annotation.info.values() if v)
            for widget in page.widgets() or []:
                parts.append(str(widget.field_value or ""))
    return "\n".join(part for part in parts if part), []


def _local(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def _xml_text(root: ElementTree.Element) -> list[str]:
    """Text a human or model could see, joining runs so split words still match."""
    parts: list[str] = []
    for element in root.iter():
        tag = _local(element.tag)
        if tag in {"p", "si", "comment"}:
            joined = "".join(
                (child.text or "") for child in element.iter()
                if _local(child.tag) in {"t", "delText", "instrText"}
            )
            if joined:
                parts.append(joined)
        elif tag in {"f", "oddHeader", "oddFooter", "title", "subject", "description",
                     "keywords", "creator", "lpwstr"} and element.text:
            parts.append(element.text)
        for key, value in element.attrib.items():
            if _local(key) in {"descr", "title", "tooltip", "instr", "display"} and value:
                parts.append(value)
    return parts


def _extract_ooxml_hidden_surfaces(file_content: bytes) -> tuple[str, list[Check]]:
    """Walk every XML part: comments, headers, footnotes, hyperlinks, alt text, objects."""
    parts: list[str] = []
    external: list[str] = []
    embedded: list[str] = []
    with zipfile.ZipFile(io.BytesIO(file_content)) as archive:
        for info in archive.infolist():
            name = info.filename.lower()
            if "/embeddings/" in name or "/activex/" in name:
                embedded.append(info.filename)
            if not name.endswith((".xml", ".rels", ".vml")):
                continue
            data = archive.read(info)
            if b"<!DOCTYPE" in data.replace(b"\x00", b"").upper():
                raise ValueError("XML part contains a forbidden DTD")
            try:
                root = ElementTree.fromstring(data)
            except ElementTree.ParseError:
                # Malformed parts (legacy VML, hand-edited XML) are still screened as text.
                parts.append(re.sub(r"<[^>]+>", " ", data.decode("utf-8", errors="ignore")))
                continue
            if name.endswith(".rels"):
                for rel in root:
                    if rel.get("TargetMode") != "External":
                        continue
                    target = rel.get("Target", "")
                    parts.append(target)
                    kind = rel.get("Type", "").rsplit("/", 1)[-1]
                    if kind != "hyperlink":
                        external.append(f"{kind}: {target[:150]}")
            else:
                parts.extend(_xml_text(root))

    findings: list[Check] = []
    if external:
        findings.append(("external_reference", "review_required", "high",
                         "Document loads external content: " + "; ".join(external[:10])))
    if embedded:
        findings.append(("embedded_object", "review_required", "high",
                         "Document contains embedded objects or controls: " + ", ".join(embedded[:10])))
    return "\n".join(parts), findings


def _normalize_extension(value: str) -> str:
    basename = value.strip().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if not basename:
        return ""
    return f".{basename.rstrip('.').rsplit('.', 1)[-1].lower()}"


def extract_document_text_for_trust(
    extension: str,
    file_content: bytes,
    max_chars: int = MAX_SCAN_TEXT_CHARS,
    *,
    parsed=None,
) -> ExtractedTrustText:
    """Extract a bounded text view (including metadata and hidden surfaces) for trust scanning.

    Pass ``parsed`` to reuse an existing ``ParsedDocument`` instead of parsing twice.
    """
    ext = _normalize_extension(extension)
    parts: list[str] = []
    findings: list[Check] = []
    parse_failed = False
    parse_error: str | None = None

    try:
        if parsed is None:
            parsed = parse_document(ext, file_content)
        for value in parsed.metadata.values():
            if isinstance(value, (str, int, float, bool)) and str(value).strip():
                parts.append(str(value))
        # Hidden surfaces go first so truncation cannot push them out of the scan.
        extractor = {
            ".pdf": _extract_pdf_hidden_surfaces,
            ".docx": _extract_ooxml_hidden_surfaces,
            ".xlsx": _extract_ooxml_hidden_surfaces,
        }.get(ext)
        if extractor:
            hidden, findings = extractor(file_content)
            parts.append(hidden)
        parts.append(parsed.extracted_text)
    except Exception as exc:
        parse_failed = True
        parse_error = str(exc)

    combined = "\n".join(part for part in parts if part)
    return ExtractedTrustText(
        text=combined[:max_chars],
        parse_failed=parse_failed,
        truncated=len(combined) > max_chars,
        error=parse_error,
        structural_findings=tuple(findings),
    )


def extract_document_text(extension: str, file_content: bytes) -> str:
    """Extract a bounded text view (including metadata) for trust scanning."""
    return extract_document_text_for_trust(extension, file_content).text
