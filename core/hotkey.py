import importlib
import os
import sys
import time

_listener = None
_last_trigger_time = 0
COOLDOWN_SECONDS = 3


def check_hotkey_status():
    """Whether the global hotkey listener can start, without grabbing a keyboard.

    The doctor reports this, so importing this module must work on a machine with
    no pynput installed and with no graphical session.
    """
    try:
        importlib.import_module("pynput.keyboard")
    except Exception as exc:
        if sys.platform == "darwin":
            hint = "install pynput and grant Accessibility / Input Monitoring permission"
        elif sys.platform.startswith("linux"):
            hint = "install pynput and python3-xlib, and use a graphical session"
        else:
            hint = "install pynput"
        return {"available": False, "message": f"{type(exc).__name__}: {exc}; {hint}"}
    if sys.platform.startswith("linux") and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    ):
        return {
            "available": False,
            "message": "no graphical display detected; use a desktop session and grant the desktop's "
            "accessibility permission to the process",
        }
    return {"available": True, "message": "pynput is available"}


def start_hotkey_listener(callback):
    from pynput import keyboard

    global _listener
    def on_activate():
        global _last_trigger_time
        now = time.time()
        if now - _last_trigger_time < COOLDOWN_SECONDS:
            print("[Hotkey] cooldown — ignoring rapid repeat")
            return
        _last_trigger_time = now
        callback()

    _listener = keyboard.GlobalHotKeys({
        '<ctrl>+<shift>+p': on_activate,
        '<ctrl>+<alt>+s': on_activate
    })
    _listener.start()
    return _listener

def stop_hotkey_listener():
    global _listener
    if _listener:
        _listener.stop()
        _listener = None
        print("[Hotkey] Listener stopped.")