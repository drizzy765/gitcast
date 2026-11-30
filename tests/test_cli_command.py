import sys
from types import ModuleType, SimpleNamespace

import pytest

from cli import gitcast


@pytest.mark.parametrize(
    ("platform", "trusted", "display", "wayland", "expected", "hint"),
    [
        ("darwin", True, None, None, "OK", None),
        ("darwin", False, None, None, "UNAVAILABLE", "Accessibility"),
        ("linux", None, None, None, "UNAVAILABLE", "DISPLAY"),
        ("linux", None, None, "wayland-0", "UNAVAILABLE", "XWayland"),
        ("linux", None, ":1", "wayland-0", "OK", None),
    ],
)
def test_doctor_reports_hotkey_readiness(
    monkeypatch, capsys, platform, trusted, display, wayland, expected, hint
):
    cloud = ModuleType("core.cloud_client")
    cloud.check_server_health = lambda: {"status": "ok"}
    ocr = ModuleType("core.ocr")
    ocr.get_tesseract_status = lambda: {"available": True}
    settings = ModuleType("config.settings")
    settings.GITHUB_TOKEN = None
    settings.get_active_byok_key = lambda: None

    def make_listener(hotkeys):
        pytest.fail("Doctor must not create a keyboard listener")

    pynput = ModuleType("pynput")
    pynput.keyboard = SimpleNamespace(GlobalHotKeys=make_listener)
    quartz = ModuleType("Quartz")
    quartz.AXIsProcessTrusted = lambda: trusted
    for name, module in {
        "core.cloud_client": cloud,
        "core.ocr": ocr,
        "config.settings": settings,
        "pynput": pynput,
        "Quartz": quartz,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(sys, "platform", platform)
    for key, value in (("DISPLAY", display), ("WAYLAND_DISPLAY", wayland)):
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    monkeypatch.delenv("PYNPUT_BACKEND", raising=False)
    monkeypatch.delenv("PYNPUT_BACKEND_KEYBOARD", raising=False)

    gitcast._run_doctor()

    output = capsys.readouterr().out
    assert f"Global hotkeys: {expected}" in output
    if hint:
        assert hint in output


def test_unusable_backend_returns_a_hint(monkeypatch):
    class DisplayConnectionError(Exception):
        pass

    def fail_import(name):
        raise DisplayConnectionError("test backend rejected the display")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("DISPLAY", ":1")
    monkeypatch.setattr(gitcast, "import_module", fail_import, raising=False)

    ready, hint = gitcast._hotkey_status()
    assert not ready
    assert "DISPLAY" in hint
