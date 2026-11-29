from unittest.mock import MagicMock

import pytest

from core import security


@pytest.fixture(autouse=True)
def mock_analytics(monkeypatch):
    """Keep scan_for_secrets from reporting to analytics over the network."""
    tracker = MagicMock()
    monkeypatch.setattr(security, "track", tracker)
    return tracker


def test_sk_key_with_twenty_chars_is_not_clean():
    text = "sk-" + "A" * 20

    result = security.scan_for_secrets(text)

    assert result["clean"] is False
    assert text in result["matches"]


def test_ordinary_prose_and_code_is_clean_with_no_matches():
    text = (
        "The quick brown fox jumps over the lazy dog. "
        "def greet(name): return f'Hello, {name}!'"
    )

    result = security.scan_for_secrets(text)

    assert result["clean"] is True
    assert result["matches"] == []


@pytest.mark.parametrize(
    "text",
    [
        "TOKEN=" + "a" * 20,
        "Bearer " + "a" * 20,
        "a" * 32,
    ],
)
def test_other_secret_patterns_are_not_clean(text):
    result = security.scan_for_secrets(text)

    assert result["clean"] is False
    assert result["matches"]
