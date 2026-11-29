import sys
import os
import shutil
import subprocess
import httpx
import webbrowser
from importlib.metadata import PackageNotFoundError, version
from importlib import import_module

_browser_opened = False


def _package_version() -> str:
    try:
        return version("gitcast")
    except PackageNotFoundError:
        return "development"


def _hotkey_status() -> tuple[bool, str | None]:
    macos = sys.platform == "darwin"
    linux = sys.platform.startswith("linux")
    if linux:
        backend = os.getenv("PYNPUT_BACKEND_KEYBOARD") or os.getenv("PYNPUT_BACKEND")
        if backend in (None, "", "xorg") and not os.getenv("DISPLAY"):
            if os.getenv("WAYLAND_DISPLAY"):
                return False, "Use an XWayland session with DISPLAY set; hotkeys are limited to XWayland apps."
            return False, "Run in an X11 session with DISPLAY set."

    try:
        import_module("pynput")
        trusted = not macos or import_module("Quartz").AXIsProcessTrusted()
    except Exception:
        # Optional desktop backends can fail to import with platform-specific exceptions.
        if macos:
            return False, "Install pynput and allow your terminal under Privacy & Security > Accessibility."
        if linux:
            return False, "Install pynput and run in a supported X11 session with DISPLAY set."
        return False, "Install pynput and run in a supported desktop session."
    if not trusted:
        return False, "Allow your terminal in System Settings > Privacy & Security > Accessibility."
    return True, None


def _run_doctor() -> None:
    from core.cloud_client import check_server_health
    from core.ocr import get_tesseract_status
    from config.settings import GITHUB_TOKEN, get_active_byok_key

    tesseract = get_tesseract_status()
    cloud = check_server_health()
    cloud_ready = cloud.get("status") == "ok"

    print(f"Gitcast {_package_version()} diagnostic")
    print(f"Cloud generation: {'OK' if cloud_ready else 'UNREACHABLE'}")
    print(f"Generation mode: {'BYOK' if get_active_byok_key() else 'Gitcast shared cloud'}")
    print(f"Tesseract OCR: {'OK' if tesseract['available'] else 'MISSING'}")
    if not tesseract["available"]:
        print(f"  {tesseract['message']}")
    hotkey_ready, hotkey_hint = _hotkey_status()
    print(f"Global hotkeys: {'OK' if hotkey_ready else 'UNAVAILABLE'}")
    if hotkey_hint:
        print(f"  {hotkey_hint}")
    print("Publishing: configure Twitter keys only when you are ready to post directly to X")
    print(f"GitHub PR publish: {'OK' if GITHUB_TOKEN else 'TOKEN MISSING (optional)'}")
    if not GITHUB_TOKEN:
        print("  Add GITHUB_TOKEN to your env via gitcast --setup to post PR descriptions to GitHub.")


def main():
    if "--version" in sys.argv or "-V" in sys.argv:
        print(_package_version())
        return

    if "doctor" in sys.argv:
        _run_doctor()
        return

    if "--setup" in sys.argv:
        from config.settings import get_active_env_path
        env_path = str(get_active_env_path(for_write=True))
        example_path = os.path.join(
            os.path.dirname(__file__), '..', '.env.example')
        if not os.path.exists(example_path):
            example_path = os.path.join(
                os.path.dirname(__file__), '.env.example')
        
        if not os.path.exists(env_path):
            if os.path.exists(example_path):
                shutil.copy(example_path, env_path)
            else:
                # If neither is found, create an empty or minimal env file
                with open(env_path, 'w') as f:
                    f.write("# Gitcast Environment Variables\nBYOK_KEY=\nBYOK_PROVIDER=groq\n")
        
        try:
            if sys.platform == "win32":
                subprocess.run(["notepad", env_path], check=False)
            elif sys.platform == "darwin":
                subprocess.run(["open", "-t", env_path], check=False)
            else:
                result = subprocess.run(["xdg-open", env_path], check=False)
                if result.returncode != 0:
                    print(f"[Gitcast] Created/configured .env at: {env_path}")
                    print("Please open it in an editor to add your API keys.")
        except Exception as e:
            print(f"[Gitcast] Created/configured .env at: {env_path}")
            print(f"Could not automatically open editor: {e}")
        sys.exit(0)

    if len(sys.argv) < 2:
        # start FastAPI server in background thread
        import threading
        import webbrowser
        import time
        import urllib.request

        # ensure storage exists before server starts
        from pathlib import Path
        def ensure_storage_dirs():
            home = Path.home() / ".gitcast"
            home.mkdir(parents=True, exist_ok=True)

            # try to create in package location
            try:
                from config.settings import STORAGE_DIR
                dirs = [
                    STORAGE_DIR,
                    STORAGE_DIR / "screenshots",
                    STORAGE_DIR / "drafts",
                    STORAGE_DIR / "data",
                ]
                for d in dirs:
                    d.mkdir(parents=True, exist_ok=True)
                print("> [OK] Storage directories ready")
            except Exception as e:
                print(f"> [!!] Storage setup warning: {e}")

        # call before starting server thread:
        ensure_storage_dirs()

        def start_server():
            from api.server import start_server as run
            run()

        server_thread = threading.Thread(
            target=start_server, daemon=True)
        server_thread.start()

        # wait for server to be ready (max 5 seconds)
        for _ in range(10):
            try:
                urllib.request.urlopen(
                    "http://localhost:8000/health",
                    timeout=1)
                break
            except Exception:
                time.sleep(0.5)

        # open browser
        global _browser_opened
        if not _browser_opened:
            webbrowser.open("http://localhost:8000")
            _browser_opened = True

        # ASCII Logo
        print(" ██████╗ ██╗████████╗ ██████╗  █████╗  ███████╗████████╗")
        print("██╔════╝ ██║╚══██╔══╝██╔════╝ ██╔══██╗ ██╔════╝╚══██╔══╝")
        print("██║  ███╗██║   ██║   ██║      ███████║ ███████╗   ██║   ")
        print("██║   ██║██║   ██║   ██║      ██╔══██║ ╚════██║   ██║   ")
        print("╚██████╔╝██║   ██║   ╚██████╗ ██║  ██║ ███████║   ██║   ")
        print(" ╚═════╝ ╚═╝   ╚═╝    ╚═════╝ ╚═╝  ╚═╝ ╚══════╝   ╚═╝   ")

        from config.settings import get_active_byok_key, GITCAST_API_URL

        if get_active_byok_key():
            print("> [OK] Using your own API key")
        else:
            print("> [OK] Using Gitcast shared key")
            print(">      Add your own for unlimited:")
            print(">      gitcast --setup")

        print("[OK] server running at http://localhost:8000")
        print("[OK] browser opened")
        print("\n> [OK] Gitcast daemon is listening globally.")
        print("> Press Ctrl+Alt+S (or Ctrl+Shift+P) while coding to capture a screenshot + git diff and generate posts.\n")

        try:
            from core.tray import run_tray
            from core.trigger import on_trigger
            run_tray(trigger_callback=on_trigger)
        except Exception as exc:
            print(f"> [!!] System tray unavailable: {exc}")
            print("> [OK] Gitcast is still available at http://localhost:8000/app")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                return
        return

    command = sys.argv[1]

    if command == "capture":
        from core.screenshot_session import ScreenshotSession
        session = ScreenshotSession()
        session.run()
        return

    thought = " ".join(sys.argv[1:])
    print(f"[Gitcast] Initializing capture with thought: '{thought}'")

    try:
        # Call the internal trigger endpoint
        response = httpx.post(
            "http://localhost:8000/api/cli/trigger",
            json={"thought": thought},
            timeout=30
        )
        
        if response.status_code == 200:
            print("[Gitcast] Context captured. Opening Draft Room...")
        else:
            print(f"[Gitcast Error] Failed to trigger: {response.text}")
            
    except Exception as e:
        print(f"[Gitcast Error] Connection failed: {e}")
        print("Is Gitcast running? (python -m gitcast or python main.py)")

if __name__ == "__main__":
    main()
