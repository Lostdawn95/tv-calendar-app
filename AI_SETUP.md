# Setup instructions for an AI assistant

You are helping someone install TV Calendar on their own PC. Assume a fresh computer with nothing installed and a person who doesn't program. Do as much as you can yourself, explain each step in one plain sentence, and ask only for what they alone can do.

## Rules

- **Keys are private.** Never ask for a key in the chat, print one, or put one in a command. The person pastes keys into `.env` in Notepad, or into the window that `setup.ps1` opens.
- Before installing Python, say so and get a yes. `setup.ps1` installs it when it's missing, for the current user and without administrator rights.
- Never overwrite an existing `.env` or anything in `data`. Those are the person's keys and list.
- Say that something works only after you ran the check for it.
- If you can't run commands on their PC (a chat in a browser), give them one step at a time from "By hand" in `README.md` and wait for the result.

## Windows

1. **Get the project.** If this folder isn't on the PC yet, download the repository's ZIP (Code > Download ZIP) and unpack it to a normal folder, such as `Documents\TV Calendar`. Git isn't needed.
2. **See what's missing.** This changes nothing:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 -Check
   ```
3. **Install.** Allow up to 10 minutes. It's safe to run again:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 -NoAsk
   ```
4. **The TMDB key.** Only the person can do this. Open both pages for them, then open the file:
   - `https://www.themoviedb.org/signup` to make a free account
   - `https://www.themoviedb.org/settings/api` to copy the **API Key** (the short one)
   - `notepad .env`, paste it right after `TMDB_API_KEY=`, and save
5. **Check the key.** Run step 2 again. It must say `TMDB key in .env: works`.
6. **Start it** by running `Start TV Calendar.bat` in its own window. Then check that `http://127.0.0.1:8050` answers with status 200.
7. **Offer the rest:** the optional keys in section 1 of `README.md`, their country (`WATCH_REGION` and `STEAM_COUNTRY` in `.env`), and an `.exe` with `setup.ps1 -Exe`. Restart the app after changing `.env`.

## macOS and Linux

`setup.ps1` is for Windows only. Check for Python 3.10 or newer with `python3 --version`. If it's missing, install it with the system's package manager after a yes. Then run these in the project folder:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
[ -f .env ] || cp .env.example .env
.venv/bin/python run.py
```

Do steps 4 to 6 above in the same way, with a text editor in place of Notepad.

## When something fails

| What you see | What to do |
|---|---|
| `Python did not install` or winget is missing | Have the person install Python from python.org with **Add Python to PATH** ticked, then run step 3 again |
| `TMDB REJECTED the key` | They probably copied the long Read Access Token, or a space |
| Port 8050 is in use | The app may already be running. Open the page first. Otherwise set `PORT=8051` in `.env` |
| Shows load but games or trailers don't | Those keys are optional and not set. The 🩺 Health button in the app shows which services work |
| Packages fail to install | Read the last lines of the output. The usual causes are no internet, a full disk or antivirus |

Your work is done when the page opens, the key check says `works`, and the person has added a first show with ➕.
