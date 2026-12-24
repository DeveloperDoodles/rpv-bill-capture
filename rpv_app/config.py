"""
Settings for the RPV Bill OCR app.

Defaults live here. Anything can be overridden per machine by putting the same
key in `settings.json` in the project folder (see settings.example.json).
"""

from __future__ import annotations

import json
import os
import platform
import shutil
from dataclasses import dataclass, field, fields
from typing import Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SETTINGS_FILE = os.path.join(PROJECT_ROOT, "settings.json")
CALIBRATION_FILE = os.path.join(PROJECT_ROOT, "rpv_regions.json")
LOGS_DIR = os.path.join(PROJECT_ROOT, "logs")
PENDING_FILE = os.path.join(LOGS_DIR, "pending_writes.jsonl")
UI_STATE_FILE = os.path.join(LOGS_DIR, "ui_state.json")
# Where update.bat and the "new version available" check look.
UPDATE_REPO = "DeveloperDoodles/rpv-bill-capture"

_RETIRED = {"spreadsheet_id", "worksheet_name", "header_rows", "columns", "empty_row_check", "machine_name",
            "timestamp_format", "sheet_invoice_with_prefix", "oauth_client_file", "oauth_token_file"}


@dataclass
class Settings:
    # ── Kaarya ───────────────────────────────────────────────────────────
    kaarya_url: str = ""             # the address staff open Kaarya with, e.g. https://192.168.1.100
    kaarya_ca_file: str = ""         # only if Windows doesn't trust Kaarya's certificate: path to kaarya-root-ca.crt
    send_invoice_prefix: bool = False  # Kaarya keeps bill numbers without the "L" (81678)

    # ── Validation ───────────────────────────────────────────────────────
    invoice_prefix: str = "L"
    invoice_digits: int = 5          # L61371 → 5 digits after the L
    max_amount: float = 100_000_000  # anything above this is treated as a misread
    require_decimals: bool = True    # RPV always shows ".00", so a missing dot = misread
    party_codes_file: str = os.path.join(PROJECT_ROOT, "party_codes.csv")

    # ── OCR ──────────────────────────────────────────────────────────────
    confidence_threshold: float = 80    # below → the value is marked red for the clerk
    amount_confidence_threshold: float = 88  # stricter for money
    upscale_factor: float = 0       # 0 = automatic (recommended), or a fixed factor like 2
    sharpen: bool = True
    binarize: bool = True
    tesseract_path: str = ""  # leave blank to auto-detect

    # ── Convenience ──────────────────────────────────────────────────────
    capture_hotkey: str = "F9"        # press anywhere (even inside RPV) to capture; "" = off
    sounds: bool = True               # short beep: saved / please check / problem
    auto_upload_minutes: float = 2    # try to send waiting bills this often; 0 = only by hand
    next_click_delay: float = 1.2     # seconds RPV needs to show the next page after its Next button is clicked
    keep_logs_days: int = 90          # delete audit logs and crop images older than this; 0 = keep all
    check_for_updates: bool = True    # show a note when a newer version is on GitHub

    @property
    def project_root(self) -> str:
        return PROJECT_ROOT


def _find_tesseract(explicit: str = "") -> Optional[str]:
    if explicit and os.path.exists(explicit):
        return explicit
    path = shutil.which("tesseract")
    if path:
        return path
    if platform.system() == "Windows":
        for p in (
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
        ):
            if os.path.exists(p):
                return p
    return None


def load_settings(path: str = SETTINGS_FILE) -> Settings:
    """Load defaults, then apply overrides from settings.json if present."""
    s = Settings()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            overrides = json.load(f)
        known = {f.name for f in fields(Settings)}
        # Settings of the old Google Sheets version are ignored, so an old settings.json still works.
        unknown = [k for k in overrides if k not in known and k not in _RETIRED and not k.startswith("_")]
        if unknown:
            raise ValueError(f"Unknown setting(s) in {os.path.basename(path)}: {', '.join(unknown)}")
        for key, value in overrides.items():
            if key.startswith("_") or key in _RETIRED:
                continue  # "_comment" keys, and settings that no longer exist
            setattr(s, key, value)
    from .kaarya import normalise_url
    s.kaarya_url = normalise_url(s.kaarya_url)
    return s


def update_settings(changes: dict, path: str = SETTINGS_FILE) -> None:
    """Change some keys in settings.json and keep the rest (retired keys are dropped)."""
    data = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    data = {k: v for k, v in data.items() if k not in _RETIRED}
    data.update(changes)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def tesseract_path(s: Settings) -> Optional[str]:
    return _find_tesseract(s.tesseract_path)


def load_calibration() -> Optional[dict]:
    if os.path.exists(CALIBRATION_FILE):
        with open(CALIBRATION_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def save_calibration(data: dict) -> None:
    with open(CALIBRATION_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_party_codes(s: Settings) -> dict[str, str]:
    """
    Load the list of valid party codes from a CSV with columns: code,name
    (a header row is optional). Returns {} if the file doesn't exist.
    """
    import csv
    path = s.party_codes_file
    if not path or not os.path.exists(path):
        return {}
    codes: dict[str, str] = {}
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.reader(f):
            if not row or not row[0].strip():
                continue
            code = row[0].strip().upper()
            if code in ("CODE", "PARTY CODE", "PARTY_CODE"):
                continue  # header row
            codes[code] = row[1].strip() if len(row) > 1 else ""
    return codes
