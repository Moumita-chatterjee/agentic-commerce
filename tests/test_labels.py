"""Tests for the shared labels (common/labels.py)."""

from types import SimpleNamespace

from common.labels import offer_label


def test_offer_label_with_attributes():
    offer = SimpleNamespace(name="Wireless Mouse M185", attributes={"color": "white"})
    assert offer_label(offer) == "Wireless Mouse M185 (color: white)"


def test_offer_label_without_attributes():
    offer = SimpleNamespace(name="USB Keyboard", attributes={})
    assert offer_label(offer) == "USB Keyboard"
