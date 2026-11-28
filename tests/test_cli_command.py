import sys
from types import ModuleType, SimpleNamespace

import pytest

from cli import gitcast


@pytest.mark.parametrize(
    ("platform", "trusted", "expected", "hint"),
    [
        ("darwin", True, "OK", None),
        ("darwin", False, "UNAVAILABLE", "Accessibility"),
        ("linux", None, "UNAVAILABLE", "DISPLAY"),
    ],
)
def test_doctor_reports_hotkey_readiness(monkeypatch, capsys, platform, trusted, expected, hint):
    cloud = ModuleType("core.cloud_client")
    cloud.check_server_health = lambda: {"status": "ok"}
    ocr = ModuleType("core.ocr")
    ocr.get_tesseract_status = lambda: {"available": True}
    settings = ModuleType("config.settings")
    settings.GITHUB_TOKEN = None
    settings.get_active_byok_key = lambda: None

    def make_listener(hotkeys):
        assert hotkeys == {}
        return SimpleNamespace(IS_TRUSTED=trusted)

    pynput = ModuleType("pynput")
    pynput.keyboard = SimpleNamespace(GlobalHotKeys=make_listener)
    for name, module in {
        "core.cloud_client": cloud,
        "core.ocr": ocr,
        "config.settings": settings,
        "pynput": pynput if trusted is not None else None,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(sys, "platform", platform)

    gitcast._run_doctor()

    output = capsys.readouterr().out
    assert f"Global hotkeys: {expected}" in output
    if hint:
        assert hint in output
