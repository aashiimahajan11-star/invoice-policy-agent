"""Tests for turning uploads into invoice text (the encoding and scanned-PDF edge cases)."""

import io
from pathlib import Path

from pypdf import PdfWriter

from io_utils import decode_text_bytes, extract_pdf_text

SAMPLES = Path(__file__).resolve().parent.parent / "sample_invoices"


def test_decodes_utf8():
    assert decode_text_bytes("Total: €462".encode("utf-8")) == "Total: €462"


def test_decodes_utf8_with_bom():
    assert decode_text_bytes("Total: €462".encode("utf-8-sig")) == "Total: €462"


def test_decodes_windows_1252():
    # € is 0x80 in cp1252, which is invalid as utf-8.
    assert decode_text_bytes("Total: €462".encode("cp1252")) == "Total: €462"


def test_sample_text_invoice_decodes():
    text = decode_text_bytes((SAMPLES / "invoice_002.txt").read_bytes())
    assert "Joe's Coffee" in text


def test_pdf_without_text_returns_none():
    """A scanned PDF has no text layer; we should return None, not an empty string."""
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    buffer.seek(0)
    assert extract_pdf_text(buffer) is None


def test_sample_pdf_invoice_has_text():
    with open(SAMPLES / "Invoice.pdf", "rb") as f:
        text = extract_pdf_text(f)
    assert text
