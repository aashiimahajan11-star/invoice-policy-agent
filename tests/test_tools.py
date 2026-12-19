"""Tests for the deterministic policy checks. No API calls."""

import pytest

from policy import APPROVED_VENDORS, MAX_LINE_AMOUNT, PO_REQUIRED_OVER
from tools import check_line_amount_limit, check_po_required, check_vendor_approved


class TestLineAmountLimit:
    def test_under_limit_passes(self):
        result = check_line_amount_limit("Printer paper", 120.00)
        assert result["passed"] is True
        assert result["rule"] == "max_line_amount"

    def test_exactly_at_limit_passes(self):
        assert check_line_amount_limit("Desk", MAX_LINE_AMOUNT)["passed"] is True

    def test_over_limit_fails(self):
        result = check_line_amount_limit("Office chairs", MAX_LINE_AMOUNT + 0.01)
        assert result["passed"] is False
        assert "Office chairs" in result["reason"]


class TestPoRequired:
    def test_small_invoice_needs_no_po(self):
        assert check_po_required(PO_REQUIRED_OVER - 1, None)["passed"] is True

    def test_large_invoice_without_po_fails(self):
        result = check_po_required(PO_REQUIRED_OVER + 1, None)
        assert result["passed"] is False
        assert result["rule"] == "po_required"

    @pytest.mark.parametrize("po", ["", None])
    def test_empty_po_counts_as_missing(self, po):
        assert check_po_required(2000.00, po)["passed"] is False

    def test_large_invoice_with_po_passes(self):
        result = check_po_required(2000.00, "PO-4471")
        assert result["passed"] is True
        assert "PO-4471" in result["reason"]


class TestVendorApproved:
    @pytest.mark.parametrize("vendor", APPROVED_VENDORS)
    def test_approved_vendors_pass(self, vendor):
        assert check_vendor_approved(vendor)["passed"] is True

    def test_unknown_vendor_fails(self):
        result = check_vendor_approved("Joe's Coffee & Catering")
        assert result["passed"] is False
        assert result["rule"] == "vendor_approved"
