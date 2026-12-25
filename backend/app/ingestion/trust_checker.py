"""Best-effort prompt-injection and suspicious-URL detection."""

import codecs
import io
import ipaddress
import re
import unicodedata
import zipfile
from typing import Iterable
from urllib.parse import urlsplit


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
) -> list[tuple[str, str, str, str]]:
    """Scan text and metadata and return validation-check records."""
    texts = [
        normalize_text(body_text),
        *(normalize_text(text) for text in metadata_texts if text),
    ]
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


def _decode_text_bytes(file_content: bytes) -> str:
    if file_content.startswith(codecs.BOM_UTF32_LE) or file_content.startswith(codecs.BOM_UTF32_BE):
        encoding = "utf-32"
    elif file_content.startswith(codecs.BOM_UTF16_LE) or file_content.startswith(codecs.BOM_UTF16_BE):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    return file_content.decode(encoding)[:MAX_SCAN_TEXT_CHARS]


def extract_document_text(extension: str, file_content: bytes) -> str:
    """Extract a bounded text view (including metadata) for trust scanning."""
    if extension == ".pdf":
        document = None
        try:
            import fitz

            document = fitz.open(stream=file_content, filetype="pdf")
            parts: list[str] = []
            if document.metadata:
                parts.extend(str(value) for value in document.metadata.values() if value)
            for page in document:
                parts.append(page.get_text("text"))
                for link in page.get_links():
                    uri = link.get("uri")
                    if uri:
                        parts.append(str(uri))
            return "\n".join(parts)[:MAX_SCAN_TEXT_CHARS]
        except Exception:
            return ""
        finally:
            if document is not None:
                document.close()

    if extension == ".docx":
        try:
            from docx import Document

            document = Document(io.BytesIO(file_content))
            parts: list[str] = []
            props = document.core_properties
            for prop_value in (
                props.title,
                props.subject,
                props.author,
                props.keywords,
                props.comments,
            ):
                if prop_value:
                    parts.append(str(prop_value))

            parts.extend(paragraph.text for paragraph in document.paragraphs if paragraph.text)
            for table in document.tables:
                for row in table.rows:
                    parts.extend(cell.text for cell in row.cells if cell.text)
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

            return "\n".join(parts)[:MAX_SCAN_TEXT_CHARS]
        except Exception:
            return ""

    if extension == ".xlsx":
        workbook = None
        try:
            import openpyxl

            workbook = openpyxl.load_workbook(
                io.BytesIO(file_content),
                read_only=True,
                data_only=True,
            )
            parts = []
            props = workbook.properties
            for prop_value in (
                props.title,
                props.subject,
                props.creator,
                props.keywords,
                props.description,
            ):
                if prop_value:
                    parts.append(str(prop_value))

            total_chars = sum(len(part) for part in parts)
            for sheet_name in workbook.sheetnames:
                parts.append(sheet_name)
                total_chars += len(sheet_name)
                sheet = workbook[sheet_name]
                for row in sheet.iter_rows(values_only=True):
                    for value in row:
                        if value is not None:
                            text = str(value)
                            parts.append(text)
                            total_chars += len(text) + 1
                            if total_chars >= MAX_SCAN_TEXT_CHARS:
                                return "\n".join(parts)[:MAX_SCAN_TEXT_CHARS]
            return "\n".join(parts)[:MAX_SCAN_TEXT_CHARS]
        except Exception:
            return ""
        finally:
            if workbook is not None:
                workbook.close()

    if extension in {".txt", ".md", ".csv"}:
        try:
            return _decode_text_bytes(file_content)
        except UnicodeDecodeError:
            return ""

    return ""
