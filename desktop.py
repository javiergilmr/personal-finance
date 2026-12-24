"""Desktop launcher: starts the server (if needed) and shows the app in its own native window.

No browser is involved: the window is rendered with the WebView2 component that ships with
Windows. When the window is closed, the server is stopped if this script started it.

Run with:  pythonw desktop.py   (python desktop.py shows errors in the console)
Needs:     pip install -r requirements-desktop.txt
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

import webview

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("PORT", "8501"))
URL = f"http://localhost:{PORT}"
TITLE = "Personal Finance"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PersonalFinance"
LOG = DATA_DIR / "server.log"


def is_up() -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/_stcore/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def start_server() -> subprocess.Popen:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":  # streamlit works the same with the console flavour
        python = python.with_name("python.exe")
    return subprocess.Popen(
        [str(python), "-m", "streamlit", "run", "app.py", "--server.headless", "true",
         "--server.address", "127.0.0.1", "--server.port", str(PORT), "--browser.gatherUsageStats", "false"],
        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=LOG.open("w"),
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def log(text: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with (DATA_DIR / "desktop.log").open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


def already_running() -> bool:
    """One window at a time: a second launch just brings the first one to the front."""
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW(None, False, "PersonalFinanceDesktopWindow")
    if kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return False
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, TITLE)
    if hwnd:
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
    return True


def set_window_icon() -> None:
    """Best effort: show assets/icon.ico in the title bar and the taskbar."""
    try:
        user32 = ctypes.windll.user32
        hwnd = 0
        for _ in range(50):  # the window may take a moment to exist
            hwnd = user32.FindWindowW(None, TITLE)
            if hwnd:
                break
            time.sleep(0.1)
        if not hwnd:
            return
        flags = 0x10 | 0x40  # LR_LOADFROMFILE | LR_DEFAULTSIZE
        icon = user32.LoadImageW(None, str(ROOT / "assets" / "icon.ico"), 1, 0, 0, flags)  # IMAGE_ICON
        for which in (0, 1):  # ICON_SMALL, ICON_BIG
            user32.SendMessageW(hwnd, 0x80, which, icon)  # WM_SETICON
    except Exception:
        pass


def set_app_identity() -> None:
    """Give the process its own Windows identity so the taskbar shows our icon, not pythonw's."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PersonalFinance.Desktop")
    except Exception:
        pass


def main() -> int:
    set_app_identity()
    if already_running():
        return 0
    server = None if is_up() else start_server()
    try:
        if server is not None:
            for _ in range(60):
                if is_up():
                    break
                if server.poll() is not None:
                    break
                time.sleep(1)
        if not is_up():
            ctypes.windll.user32.MessageBoxW(
                None, f"The app could not start. Check {LOG}", TITLE, 0x10)
            return 1
        window = webview.create_window(TITLE, URL, width=1400, height=900, min_size=(900, 600))
        loaded = threading.Event()
        window.events.loaded += loaded.set

        def watchdog() -> None:
            # If the web component fails to start the window would stay invisible forever.
            if not loaded.wait(40):
                log("The window did not load the app in 40 s")
                ctypes.windll.user32.MessageBoxW(
                    None, f"The window could not start. Check {DATA_DIR / 'desktop.log'}", TITLE, 0x10)
                window.destroy()

        # Private mode: each launch gets its own temporary web profile, so two launches (or a
        # leftover process) can never lock each other. Nothing needed is stored in the browser.
        webview.start(lambda: (set_window_icon(), watchdog()), icon=str(ROOT / "assets" / "icon.ico"))
    finally:
        if server is not None:
            subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"],
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # pythonw has no console: keep the error somewhere visible
        log(traceback.format_exc())
        ctypes.windll.user32.MessageBoxW(None, f"Error. See {DATA_DIR / 'desktop.log'}", TITLE, 0x10)
        sys.exit(1)
