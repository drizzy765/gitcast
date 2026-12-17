"""Direct tests for core.ocr.filter_browser_chrome (issue #20).

The helper is pure string filtering, so these tests never invoke Tesseract
and never touch the network.
"""

import importlib.util
import sys
import types
from pathlib import Path

# core.ocr imports pytesseract at module import time, but that package is not
# installed in every environment. Only when it is genuinely unavailable,
# insert a minimal in-memory stub so the module can be imported. The stub
# exposes the attributes other OCR tests monkeypatch; none of the tests here
# call any OCR function, and a real installation is never shadowed.
if importlib.util.find_spec("pytesseract") is None:
    _stub = types.ModuleType("pytesseract")
    _stub.pytesseract = types.SimpleNamespace(tesseract_cmd="")
    _stub.Output = types.SimpleNamespace(DICT="dict")
    _stub.TesseractNotFoundError = type("TesseractNotFoundError", (Exception,), {})
    _stub.image_to_data = lambda *args, **kwargs: None
    _stub.image_to_string = lambda *args, **kwargs: ""
    sys.modules["pytesseract"] = _stub

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.ocr import filter_browser_chrome


def test_removes_lines_shorter_than_three_characters():
    text = "\n".join(["a", "ab", "   ", "xyz", "This is a sentence."])
    assert filter_browser_chrome(text) == "xyz\nThis is a sentence."


def test_keeps_short_code_lines():
    text = "\n".join(["if", "{", "}", "x = 42"])
    assert filter_browser_chrome(text) == text


def test_removes_localhost_url_lines_but_keeps_prose_mentioning_localhost():
    text = "\n".join([
        "http://localhost:8000/",
        "localhost:8000",
        "Serving on localhost:3000 now",
        "Keep this line please",
    ])
    assert filter_browser_chrome(text) == (
        "Serving on localhost:3000 now\nKeep this line please"
    )


def test_removes_clock_like_lines():
    text = "\n".join(["9:41", "12:30 PM", "14:05pm", "Build finished at dawn"])
    assert filter_browser_chrome(text) == "Build finished at dawn"


def test_removes_digit_only_icon_and_badge_leftovers():
    text = "\n".join([
        "404",
        "--- 1 ---",
        ")))[][]]123",
        "x = 42",
    ])
    assert filter_browser_chrome(text) == "x = 42"


def test_keeps_code_lines_with_digits_next_to_code_punctuation():
    text = "\n".join([
        "(42)",
        "value = 1",
        ".5",
        "items[0]",
    ])
    assert filter_browser_chrome(text) == text


def test_keeps_normal_prose_and_code():
    text = "\n".join([
        "This sprint adds OCR filtering to the pipeline.",
        "def process_data(items):",
        "return items[0]",
        "x = 42",
        "import os",
    ])
    assert filter_browser_chrome(text) == text
