import pytest
from PIL import Image, ImageDraw

from core import ocr


@pytest.mark.parametrize(
    ("background", "text", "confidence", "reliable"),
    [
        ("#181a1b", "#ececec", 85, True),
        ("#fcfcfc", "#181a1b", 85, True),
        ("#181a1b", "#ececec", 35, False),
    ],
)
def test_run_ocr_handles_dark_and_light_screenshots(
    tmp_path, monkeypatch, background, text, confidence, reliable
):
    path = tmp_path / "editor.png"
    original = Image.new("RGB", (300, 100), background)
    draw = ImageDraw.Draw(original)
    draw.rectangle((30, 20, 179, 24), fill=text)
    draw.text((30, 40), "example = 42", fill=text)
    original.save(path)
    images = []

    def image_to_data(image, **kwargs):
        images.append(image.copy())
        return {"conf": [-1, confidence]}

    def image_to_string(image, **kwargs):
        assert image.tobytes() == images[0].tobytes()
        return "example = 42"

    monkeypatch.setattr(ocr, "get_ocr_threshold", lambda: 60)
    monkeypatch.setattr(ocr, "get_tesseract_status", lambda: {"available": True, "command": "fake"})
    monkeypatch.setattr(ocr.pytesseract.pytesseract, "tesseract_cmd", "fake")
    monkeypatch.setattr(ocr.pytesseract, "image_to_data", image_to_data)
    monkeypatch.setattr(ocr.pytesseract, "image_to_string", image_to_string)
    monkeypatch.setattr(ocr, "stream_log", lambda *args: None)

    result = ocr.run_ocr(str(path))

    gray = images[0].convert("L")
    assert gray.getpixel((0, 0)) > gray.getpixel((40, 21))
    if background == "#fcfcfc":
        assert images[0].mode == original.mode
        assert images[0].tobytes() == original.tobytes()
    assert result["success"]
    assert result["reliable"] is reliable
    assert result["use_vision_fallback"] is not reliable
    assert result["confidence"] == confidence
    assert result["text"] == ("example = 42" if reliable else "")
