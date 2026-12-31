# TV Calendar

A calendar for everything you watch and play: TV shows, movies, anime and games. It runs on your own PC and opens in your browser. You add titles, and it fills in the air dates, shows what comes out on which day, tracks what you've watched and tells you when a date moves.

Your list stays on your PC, in one text file.

![The calendar with a few sample shows](docs/screenshot.jpg)

---

## 1. First: get your free API keys

The app gets its data from other services, and each person needs their own key. **Only TMDB is required.** The rest switch on extra parts.

| Key | Needed? | What it does | Where to get it |
|---|---|---|---|
| `TMDB_API_KEY` | **Yes** | Shows, movies, air dates, posters, search | Make an account at [themoviedb.org](https://www.themoviedb.org/signup), then go to [Settings > API](https://www.themoviedb.org/settings/api). Copy the **API Key**, not the longer "Read Access Token". |
| `IGDB_CLIENT_ID` and `IGDB_CLIENT_SECRET` | For games | Game search, upcoming games, how long a game takes | [dev.twitch.tv/console/apps](https://dev.twitch.tv/console/apps) > Register Your Application. Use `http://localhost` as the redirect URL, open the app, copy the Client ID and press **New Secret**. Twitch asks you to turn on two-factor login first. |
| `OMDB_API_KEY` | Optional | IMDb ratings | [omdbapi.com/apikey.aspx](https://www.omdbapi.com/apikey.aspx). Choose the free plan and click the link in the email. |
| `YT_API_KEY` | Optional | Trailers | [Google Cloud console](https://console.cloud.google.com/apis/library/youtube.googleapis.com): make a project, enable **YouTube Data API v3**, then Credentials > Create credentials > API key. |
| `TRAKT_CLIENT_ID` | Optional | Most anticipated movies | [trakt.tv/oauth/applications](https://trakt.tv/oauth/applications) > New Application. Use `urn:ietf:wg:oauth:2.0:oob` as the redirect URI and copy the Client ID. |
| `RAWG_API_KEY` | Optional | Extra game releases on the calendar | [rawg.io/apidocs](https://rawg.io/apidocs) |

### Where to put the keys

Put them in a file named **`.env`** in the main folder, next to `run.py`. You never need to edit the code. `Start TV Calendar.bat` makes this file and asks for the TMDB key by itself. To add the others, or to do it by hand:

1. Copy `.env.example` and name the copy `.env`.
2. Open `.env` in Notepad and paste each key after its `=`, without spaces or quotes:

   ```
   TMDB_API_KEY=paste_your_key_here
   ```
3. Save it and restart the app.

> **Keep `.env` to yourself.** Git ignores it, so it isn't uploaded if you fork this project.

---

## 2. Install and start it

These steps assume a new Windows PC with nothing installed.

### The easy way

1. On this page, press **Code > Download ZIP**. Right-click the downloaded file, choose **Extract All** and pick a normal folder, such as Documents.
2. Open the folder and double-click **`Start TV Calendar.bat`**. If Windows says it protected your PC, press **More info > Run anyway**. It says that about any downloaded script.
3. The black window does the rest:
   - it installs **Python** for your user account if you don't have it
   - it installs the app's packages, which takes a few minutes the first time
   - it asks for your **TMDB key** and checks that it works
4. The calendar opens in your browser. Next time, the same double-click opens it in a few seconds.

Press **Close** at the top right of the page to stop the app.

### Let Claude do it

Open [Claude Code](https://claude.com/claude-code), or a Claude app that can run commands on your PC, and paste this:

> Set up TV Calendar on this PC for me: https://github.com/Lostdawn95/tv-calendar-app
> Download it, read AI_SETUP.md in it and follow those steps. I'm not a programmer, so do as much as you can yourself. Don't ask me for keys in the chat. Open the file and I'll paste them there.

Claude checks what's missing, installs it and starts the app. You only make the TMDB account and paste the key. A Claude chat in the browser can't touch your PC, but it can guide you step by step with the same message.

### By hand

1. **Install Python.** Download it from [python.org](https://www.python.org/downloads/), run the installer and tick **Add python.exe to PATH** on the first screen.
2. **Get the project.** Use **Code > Download ZIP** and unpack it.
3. **Open a terminal in the folder.** In File Explorer, click the address bar, type `powershell` and press Enter.
4. **Install the app.** Run these one at a time:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install --upgrade pip
   .venv\Scripts\python -m pip install -e .
   copy .env.example .env
   notepad .env
   ```
5. **Paste your TMDB key** after `TMDB_API_KEY=`, save and close Notepad.
6. **Start it** and open <http://127.0.0.1:8050>:

   ```powershell
   .venv\Scripts\python run.py
   ```

On **macOS or Linux** the steps are the same with `python3`, `.venv/bin/python` and `cp`.

To see what's ready and what's missing, run `powershell -ExecutionPolicy Bypass -File setup.ps1 -Check`.

---

## 3. Make your own .exe (Windows)

Double-click **`Build EXE.bat`**. It installs what's missing, takes a few minutes and makes `dist\TV Calendar\TV Calendar.exe`, plus a shortcut in the main folder.

From a terminal, once the app is installed:

```powershell
.venv\Scripts\python -m pip install -e ".[exe]"
.venv\Scripts\python tools\build_exe.py
```

`pyproject.toml` lists everything the build needs. Your keys and your list are **not** packed into the program. It reads `.env` and `data` from the project folder, so keep the program there. To use it somewhere else, copy the whole `dist\TV Calendar` folder and put your `.env` next to the `.exe`.

---

## 4. Use it

**Add something:** type a name in **Search Media** on the left and press ➕ on the result. Its dates appear on the calendar.

**Mark an episode as watched:** tick its box on the calendar.

**Fix or delete a title:** press ✏️ **Edit** above the calendar.

### The buttons above the calendar

| Button | Opens |
|---|---|
| 🗓️ Calendar | The month view |
| ✏️ Edit | Change dates, links or a day shift, or delete a title |
| 🌸 Anime | Anime news and the season chart |
| 🎬 Film & TV | Awaited films and returning shows |
| 🕹️ Games | Most wanted and upcoming games |
| Trailers | New trailers from YouTube |
| ⏭️ Up next | Episodes you haven't watched yet, and your activity |
| 📊 Stats | What you watch and for how long |
| 📚 Library | Search everything you've added |
| 🩺 Health | Shows which services and keys work |

### The left side

Cards for search, episode details and ratings, your upcoming releases, upcoming TV and movies, box office, countdowns, MCU phases, your Steam wishlist, free games and deals, and more. Click a card's title to open or close it.

---

## 5. Settings

Every setting is explained in `.env.example`. These are the ones most people change:

| Setting | Meaning |
|---|---|
| `WATCH_REGION` | Country for "where to watch", such as `US`, `GB` or `DE` |
| `STEAM_COUNTRY` | Country for Steam prices |
| `PORT` | Change it if something else already uses 8050 |
| `PLANET_DATES` | Cinema dates in Israel |

### Optional extras

- **Telegram messages** about free games, new dates and announcements: make a bot with [@BotFather](https://t.me/BotFather), then add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` to `.env`. If you also set `SYNC_PASSWORD`, the app sends an encrypted backup of your list to that chat once a day.
- **Google Calendar copy:** run `.venv\Scripts\python tools\google_calendar_setup.py` and follow the steps it prints.
- **Downloads tracker:** choose your video folders in the 💾 Downloads card to see which episodes you already have.

---

## 6. Your data

Your list is `data/tv_shows.yaml`. The app creates it empty on the first start and keeps three automatic copies beside it (`.bak1` is the newest). To back it up or move it to another PC, copy the `data` folder.

`data` and `.env` are in `.gitignore`, so git leaves them out.

---

## 7. If something goes wrong

| Problem | Fix |
|---|---|
| A bar says the TMDB key is missing, or search finds nothing | Add `TMDB_API_KEY` to `.env` and restart |
| Not sure which key is wrong | Open 🩺 **Health** in the app |
| `python is not recognized` | Use `Start TV Calendar.bat`, or install Python again with **Add python.exe to PATH** ticked |
| `No module named dash`, or the installation broke halfway | Delete the `.venv` folder and double-click `Start TV Calendar.bat` again. Your list and keys stay |
| Port 8050 is in use | The app is already running, or set `PORT=8051` in `.env` |

---

## For developers

```bash
pip install -e ".[test]"
python -m pytest
```

The code is in `tv_calendar/`: `api` talks to the services, `domain` does the calculations, `ui` draws the page, `callbacks` handles clicks, `excel` stores the data and `sync` runs the background checks.

This product uses the TMDB API but is not endorsed or certified by TMDB. IMDb's datasets are for personal and non-commercial use only.
