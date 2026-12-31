"""Connect TV Calendar to your Google Calendar (through a small Apps Script).

Step 1:  python tools/google_calendar_setup.py
         Makes a secret key (saved in .env, never shown), writes your copy of
         the script to .google/TVCalendar.gs with the key filled in, and opens
         it in Notepad plus script.google.com in your browser.
         Paste it there, Deploy as a Web app, copy the Web app URL.

Step 2:  python tools/google_calendar_setup.py --url "https://script.google.com/macros/s/.../exec"
         Saves the link in .env, checks it, and runs the first sync.

         python tools/google_calendar_setup.py --sync     # sync now
After that the PC app keeps the calendar up to date once a day by itself.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import secrets
import subprocess
import sys
import webbrowser

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
TEMPLATE = pathlib.Path(__file__).resolve().parent / "TVCalendar.gs"


def env_get(key: str) -> str:
    if ENV.is_file():
        for line in ENV.read_text("utf-8").splitlines():
            if line.strip().startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def env_set(key: str, value: str, comment: str = "") -> None:
    lines = ENV.read_text("utf-8").splitlines() if ENV.is_file() else []
    for i, line in enumerate(lines):
        if line.strip().startswith(key + "="):
            lines[i] = f"{key}={value}"
            break
    else:
        if comment and comment not in lines:
            lines += ["", comment]
        lines.append(f"{key}={value}")
    ENV.write_text("\n".join(lines) + "\n", "utf-8")
    os.environ[key] = value


def step1() -> int:
    secret = env_get("GOOGLE_SCRIPT_SECRET")
    if not secret:
        secret = secrets.token_urlsafe(32)
        env_set("GOOGLE_SCRIPT_SECRET", secret, "# Google Calendar copy (Apps Script bridge)")
        print("🔑 Made a secret key and saved it in .env.")
    gdir = ROOT / ".google"
    gdir.mkdir(exist_ok=True)
    mine = gdir / "TVCalendar.gs"
    mine.write_text(TEMPLATE.read_text("utf-8").replace("__SECRET__", secret), "utf-8")
    print(f"📄 Your script (key already inside): {mine}")
    print("""
Now, in the browser tab that opens (script.google.com):
  1. New project. Delete the sample code, paste ALL of the Notepad text. Save (Ctrl+S).
  2. Deploy > New deployment > gear icon > Web app.
       Execute as: Me      Who has access: Anyone      > Deploy
  3. Authorize access > pick your account > "Google hasn't verified this app"
       > Advanced > Go to (your project) > Allow.
  4. Copy the "Web app" URL (ends in /exec) and run:
       python tools/google_calendar_setup.py --url "PASTE-URL-HERE"
""")
    try:
        subprocess.Popen(["notepad.exe", str(mine)])
    except OSError:
        pass
    webbrowser.open("https://script.google.com/home/projects/create")
    return 0


def step2(url: str | None) -> int:
    if url:
        url = url.strip().strip('"')
        if not re.match(r"^https://script\.google\.com/macros/s/[\w-]+/exec$", url):
            print("That doesn't look like a Web app URL (https://script.google.com/macros/s/…/exec).")
            return 2
        env_set("GOOGLE_SCRIPT_URL", url)
        print("🔗 Saved the link in .env.")
    sys.path.insert(0, str(ROOT))
    from tv_calendar import settings
    from tv_calendar.sync import gcal

    if not gcal.is_set_up():
        print("Run step 1 first (python tools/google_calendar_setup.py).")
        return 2
    gcal.ping()
    print("✅ The script answers and the key matches.")
    print("Loading your calendar data… (the first sync can take a minute)")
    from tv_calendar.app import bootstrap_data
    bootstrap_data(refresh_air_dates=False)
    res = gcal.sync()
    print(f"✅ \"{settings.GOOGLE_CALENDAR_NAME}\" in Google Calendar: {res['total']} events "
          f"({res['added']} added, {res['updated']} updated, {res['removed']} removed).")
    print("The PC app now keeps it up to date once a day.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="the Web app URL from the Apps Script deployment")
    ap.add_argument("--sync", action="store_true", help="just sync now")
    a = ap.parse_args()
    if a.url or a.sync:
        return step2(a.url)
    return step1()


if __name__ == "__main__":
    sys.exit(main())
