"""🛠️ Build the whole app into a Windows program: dist\\TV Calendar\\TV Calendar.exe

    python tools/build_exe.py

* One folder (``--onedir``): starts in a couple of seconds, where a single
  self-unpacking .exe would unpack ~150 MB on every launch.
* Everything the app needs is inside (Python, Dash, pandas, ...). Your data,
  ``.env`` and backups are NOT copied in: the .exe finds them by looking up
  from its own folder, so the .exe and ``Start TV Calendar.bat`` always
  share the same data.
* It opens the app in your browser by itself (``OPEN_BROWSER``); its console
  window shows the log, and closing it (or ⏻ Close in the app) stops it.
* A "TV Calendar" shortcut is put in the project folder.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the project folder
TOP = ROOT
NAME = "TV Calendar"
DIST = ROOT / "dist"
WORK = ROOT / "build"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def pyinstaller_args() -> list[str]:
    return [
        str(ROOT / "run.py"),
        "--name", NAME,
        "--onedir", "--console", "--noconfirm", "--clean",
        "--distpath", str(DIST), "--workpath", str(WORK), "--specpath", str(WORK),
        "--paths", str(ROOT),
        # Dash serves its own JS/CSS bundles from the package folders.
        "--collect-all", "dash",
        "--collect-all", "dash_bootstrap_components",
        "--collect-data", "plotly",
        # Many app modules are imported inside functions: take them all.
        "--collect-submodules", "tv_calendar",
        "--exclude-module", "IPython",
        "--exclude-module", "tkinter",
        "--exclude-module", "matplotlib",
        "--exclude-module", "pytest",
    ]


def make_shortcut(target: Path, link: Path) -> bool:
    ps = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{link}'); "
          f"$s.TargetPath = '{target}'; $s.WorkingDirectory = '{target.parent}'; "
          f"$s.Description = 'TV Calendar Tracker'; $s.Save()")
    return subprocess.run(["powershell", "-NoProfile", "-Command", ps]).returncode == 0


def main() -> int:
    try:
        import PyInstaller.__main__ as pyinstaller
    except ImportError:
        print("Installing PyInstaller…")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])
        import PyInstaller.__main__ as pyinstaller

    started = time.time()
    print(f"🛠️ Building {NAME}.exe (a few minutes)…")
    pyinstaller.run(pyinstaller_args())
    exe = DIST / NAME / f"{NAME}.exe"
    if not exe.is_file():
        print("❌ Build failed: no .exe was made (see the messages above).")
        return 1
    shutil.rmtree(WORK, ignore_errors=True)            # build scratch, not needed afterwards
    link = TOP / f"{NAME}.lnk"
    made = make_shortcut(exe, link)
    size = sum(f.stat().st_size for f in (DIST / NAME).rglob("*") if f.is_file()) / 1e6
    print(f"\n✔ Built in {time.time() - started:.0f} s: {exe}  ({size:.0f} MB folder)")
    if made:
        print(f"✔ Shortcut: {link}")
    print("Double-click it to start the app; it opens in your browser.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
