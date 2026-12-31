# TV Calendar

If the person wants to install, set up or start the app, follow @AI_SETUP.md.

- The app starts with `python run.py` and answers on http://127.0.0.1:8050. Settings and keys come from `.env` (see `.env.example`); the list is in `data/tv_shows.yaml`.
- Never print, copy or commit `.env` or `data`.
- Tests: `pip install -e ".[test]"`, then `python -m pytest`. They run offline on a temporary copy.
- Code: `tv_calendar/api` (services), `domain` (calculations), `ui` (page), `callbacks` (clicks), `excel` (storage), `sync` (background checks).
