"""
update.bat: get the newest version from GitHub and put it over this one.

In Python instead of PowerShell, because Windows 7's PowerShell can't download or unzip. Everything is
downloaded and checked before the first file is replaced, so a lost connection changes nothing.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

from .config import PROJECT_ROOT, UPDATE_REPO

# Only these come from the download. This PC's own files (settings.json, rpv_regions.json, party_codes.csv,
# logs, venv) aren't among them. update.bat isn't either: it is running right now.
FOLDERS = ("rpv_app", "install", "wheels", "tests")
FILES = ("run.bat", "requirements.txt", "README.md", "settings.example.json", "party_codes.example.csv")


def replace_with(archive: bytes, target: str = PROJECT_ROOT) -> str:
    """Put the program from the zip into `target`. Returns the new version."""
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        if z.testzip() is not None:
            raise ValueError("The download is damaged. Try again.")
        top = z.namelist()[0].split("/")[0] + "/"
        names = [n for n in z.namelist() if not n.endswith("/")]
        if top + "rpv_app/__main__.py" not in names:
            raise ValueError("The download isn't RPV Bill Capture.")
        new = os.path.join(target, "_new")
        shutil.rmtree(new, ignore_errors=True)
        for n in names:
            rel = n[len(top):]
            if rel in FILES or rel.split("/")[0] in FOLDERS:
                path = os.path.normpath(os.path.join(new, *rel.split("/")))
                if not path.startswith(new + os.sep):
                    raise ValueError("The download isn't right.")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as f:
                    f.write(z.read(n))
    for name in FOLDERS:
        if os.path.isdir(os.path.join(new, name)):
            shutil.rmtree(os.path.join(target, name), ignore_errors=True)
            shutil.copytree(os.path.join(new, name), os.path.join(target, name), dirs_exist_ok=True)
    for name in FILES:
        if os.path.exists(os.path.join(new, name)):
            shutil.copy2(os.path.join(new, name), os.path.join(target, name))
    shutil.rmtree(new, ignore_errors=True)
    with open(os.path.join(target, "rpv_app", "__init__.py"), encoding="utf-8") as f:
        return f.read().split('__version__ = "')[1].split('"')[0]


def main() -> int:
    print("Getting the newest version...")
    try:
        req = urllib.request.Request(f"https://github.com/{UPDATE_REPO}/archive/refs/heads/main.zip",
                                     headers={"User-Agent": "rpv-bill-capture"})
        with urllib.request.urlopen(req, timeout=120) as r:
            version = replace_with(r.read())
    except Exception as e:
        print(f"\nNOT updated, the old version still works: {e}")
        return 1
    pip = [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r",
           os.path.join(PROJECT_ROOT, "requirements.txt")]
    if subprocess.call(pip + ["--no-index", "--find-links", os.path.join(PROJECT_ROOT, "wheels")]) != 0:
        subprocess.call(pip)
    print(f"\nUpdated to version {version}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
