import sys
from pathlib import Path

from PIL import Image

# Add project root to path so we can import core
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.framing import add_programming_frame


def test_add_programming_frame_enlarges_image(tmp_path):
    """A framed screenshot is saved next to the original and is larger."""
    source = tmp_path / "screenshot.png"
    Image.new("RGB", (120, 80), (200, 200, 200)).save(source)

    framed = add_programming_frame(str(source))
    framed_path = Path(framed)

    assert framed_path.exists()
    assert framed_path.name == "screenshot_framed.png"
    with Image.open(source) as original, Image.open(framed_path) as result:
        assert result.width > original.width
        assert result.height > original.height


def test_add_programming_frame_missing_path_returns_unchanged(tmp_path):
    """A missing screenshot is returned as-is and nothing is written."""
    missing = tmp_path / "missing.png"

    result = add_programming_frame(str(missing))

    assert result == str(missing)
    assert not missing.exists()
    assert list(tmp_path.iterdir()) == []


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__]))
