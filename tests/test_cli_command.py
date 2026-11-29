import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from cli import gitcast as cli
from core import hotkey


@pytest.fixture
def doctor_without_external_services(monkeypatch):
    """Doctor reports the hotkey line without importing the cloud, OCR or keyboard backends."""
    cloud = types.ModuleType("core.cloud_client")
    cloud.check_server_health = lambda: {"status": "ok"}
    monkeypatch.setitem(sys.modules, "core.cloud_client", cloud)

    ocr = types.ModuleType("core.ocr")
    ocr.get_tesseract_status = lambda: {"available": True, "message": ""}
    monkeypatch.setitem(sys.modules, "core.ocr", ocr)

    settings = types.ModuleType("config.settings")
    settings.get_active_byok_key = lambda: None
    monkeypatch.setitem(sys.modules, "config.settings", settings)


def test_doctor_reports_hotkey_ready(capsys, doctor_without_external_services, monkeypatch):
    monkeypatch.setattr(
        hotkey,
        "check_hotkey_status",
        lambda: {"available": True, "message": "pynput is available"},
    )

    cli._run_doctor()

    assert "Hotkey listener: OK" in capsys.readouterr().out


def test_doctor_reports_hotkey_failure_with_hint(capsys, doctor_without_external_services, monkeypatch):
    monkeypatch.setattr(
        hotkey,
        "check_hotkey_status",
        lambda: {"available": False, "message": "install pynput and grant Accessibility permission"},
    )

    cli._run_doctor()

    out = capsys.readouterr().out
    assert "Hotkey listener: UNAVAILABLE" in out
    assert "install pynput" in out


def test_hotkey_status_check_does_not_start_a_listener(monkeypatch):
    def missing(_name):
        raise ImportError("No module named pynput")

    monkeypatch.setattr(hotkey.importlib, "import_module", missing)

    status = hotkey.check_hotkey_status()

    assert status["available"] is False
    assert "install pynput" in status["message"]
