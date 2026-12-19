"""Turning uploaded files into invoice text.

Kept separate from the Streamlit app so it can be unit tested.
"""

from pypdf import PdfReader

# utf-8-sig first: it reads plain UTF-8 too, and strips a byte-order mark if present.
ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")


def decode_text_bytes(raw_bytes: bytes) -> str:
    """Decode a .txt upload, trying common encodings in order."""
    for encoding in ENCODINGS:
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    # latin-1 accepts any byte sequence, so this is only a safety net.
    return raw_bytes.decode("utf-8", errors="replace")


def extract_pdf_text(file) -> str | None:
    """Return the text of a PDF, or None if it has no text layer (e.g. a scan)."""
    reader = PdfReader(file)
    pages = [page.extract_text() or "" for page in reader.pages]
    text = "\n".join(pages).strip()
    return text or None
