"""
Health check: `python -m rpv_app --doctor` (run.bat option 6).

Checks everything the app needs and prints one line per check with what to do about it,
so a problem on a PC can be found without guessing.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys

from . import __version__

OK, WARN, FAIL = "OK  ", "WARN", "FAIL"


def _line(status: str, what: str, detail: str = "") -> str:
    text = f"[{status}] {what}"
    if detail:
        text += f"\n         {detail}"
    print(text)
    return status


def run() -> int:
    from .config import (CALIBRATION_FILE, PENDING_FILE, SETTINGS_FILE, load_calibration,
                         load_party_codes, load_settings, tesseract_path)

    print(f"\n=== RPV Bill Capture {__version__} — health check ===\n")
    results = []

    v = sys.version_info
    results.append(_line(OK if v >= (3, 8) else FAIL, f"Python {v.major}.{v.minor}.{v.micro}",
                         "" if v >= (3, 8) else "Install Python (see the install folder)."))

    missing = []
    for mod in ("PIL", "pytesseract", "tkinter"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    results.append(_line(FAIL if missing else OK, "Python packages",
                         f"Missing: {', '.join(missing)} — run INSTALL.bat again." if missing else ""))

    # Settings
    settings = None
    if not os.path.exists(SETTINGS_FILE):
        results.append(_line(FAIL, "settings.json", "Not found: run Setup (option 5)."))
    try:
        settings = load_settings()
        if os.path.exists(SETTINGS_FILE):
            results.append(_line(OK, "settings.json"))
    except Exception as e:
        results.append(_line(FAIL, "settings.json", str(e)))
    if settings and not settings.kaarya_url:
        results.append(_line(FAIL, "Kaarya's address", "Not set: run Setup (option 5)."))
    elif settings:
        from .kaarya import KaaryaClient, KaaryaError
        try:
            KaaryaClient(settings.kaarya_url, settings.kaarya_ca_file)._call("GET", "/api/health")
            results.append(_line(OK, f"Kaarya answers at {settings.kaarya_url}"))
        except KaaryaError as e:
            results.append(_line(FAIL, f"Kaarya at {settings.kaarya_url}", str(e)))

    # Tesseract
    path = tesseract_path(settings) if settings else None
    if path:
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10)
            ver = (out.stdout or out.stderr).splitlines()[0]
            results.append(_line(OK, f"Tesseract: {ver}", path))
        except Exception as e:
            results.append(_line(FAIL, "Tesseract found but did not run", f"{path}: {e}"))
    else:
        results.append(_line(FAIL, "Tesseract OCR", "Not found: install it (see the install folder)."))

    # Calibration
    cal = load_calibration()
    if not cal or cal.get("mode") != "fields" or "page_no" not in cal.get("regions", {}):
        results.append(_line(FAIL, "Calibration", "Not done: run option 2 with a bill open in RPV."))
    else:
        detail = f"made {cal.get('created', '?')}; " \
                 f"Next button: {'yes' if cal.get('next_button') else 'no'}"
        try:
            from .capture import screenshot
            size = list(screenshot().size)
            if cal.get("screen_size") and size != list(cal["screen_size"]):
                results.append(_line(FAIL, "Calibration",
                                     f"Screen is now {size[0]}×{size[1]} but calibration was made at "
                                     f"{cal['screen_size'][0]}×{cal['screen_size'][1]} . Calibrate again."))
            else:
                results.append(_line(OK, "Calibration", detail))
        except Exception:
            results.append(_line(OK, "Calibration", detail + " (screen size not checked)"))

    # Extras
    codes = load_party_codes(settings) if settings else {}
    results.append(_line(OK, f"Party code list: {len(codes)} codes" if codes
                         else "Party code list: none (codes only checked for format)"))
    if os.path.exists(PENDING_FILE):
        from .store import PendingQueue
        n = len(PendingQueue(PENDING_FILE))
        if n:
            results.append(_line(WARN, f"{n} bill(s) waiting to upload", "Open the capture window and sign in to send them."))

    from . import qol
    latest = qol.latest_version() if (settings is None or settings.check_for_updates) else None
    if qol.newer_version_available(latest):
        results.append(_line(WARN, f"Version {latest} is available (this is {__version__})", "Run update.bat."))

    fails, warns = results.count(FAIL), results.count(WARN)
    print()
    if fails:
        print(f"{fails} problem(s) to fix (FAIL), {warns} warning(s).")
    elif warns:
        print(f"Everything needed is in place. {warns} warning(s).")
    else:
        print("Everything is in place.")
    print(f"System: {platform.system()} {platform.release()}")
    return 1 if fails else 0
