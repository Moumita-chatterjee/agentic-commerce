"""Tests for the card details form (ui/card_form.py)."""

import pytest

from ui.card_form import publishable_key


def test_publishable_key_accepts_test_key(monkeypatch):
    monkeypatch.setenv("STRIPE_PUBLISHABLE_KEY", "pk_test_abc")
    assert publishable_key() == "pk_test_abc"


@pytest.mark.parametrize("key", ["", "pk_live_abc", "sk_test_abc"])
def test_publishable_key_refuses_anything_else(monkeypatch, key):
    monkeypatch.setenv("STRIPE_PUBLISHABLE_KEY", key)
    with pytest.raises(RuntimeError):
        publishable_key()
