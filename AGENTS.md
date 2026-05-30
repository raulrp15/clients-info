# clients-info

Flask web app that searches for local businesses (focused on Sevilla, Spain) and identifies those without a website.

## Run

```bash
python app.py
```

Serves at `http://127.0.0.1:5000` with Flask debug mode.

## Setup

- Dependencies in `requirements.txt` — already installed in `venv/` (Python 3.14).
- `lxml` version pinned loosely (`>=5.1.0`); `5.1.0` does **not** compile on Python 3.14 — `6.x` is required.
- `GOOGLE_PLACES_API_KEY` is **optional**. Without it, the app falls back to scraping Google Search, then Spanish directories (Páginas Amarillas, Cylex).
- Copy `.env.example` to `.env` to set the key.

## Architecture

| File | Role |
|------|------|
| `app.py` | Flask routes: `/` (UI), `/search` (POST JSON), `/export` (CSV download) |
| `scraper.py` | `search_businesses()` — tries Google Places API first, then Google Search scraping, then directories |
| `templates/index.html` | Single-page UI with filtering (all / sin web) and CSV export |
| `static/style.css` | Styles |

## Scraping quirks

- Google Search scraping easily gets blocked (403/429). Once blocked, a global `GOOGLE_BLOCKED` flag skips further Google Search attempts for that session.
- The Google Places API requires a real API key from `https://console.cloud.google.com/apis/credentials` with "Places API" enabled.
- Directory scraping (Páginas Amarillas, Cylex) is the last-resort fallback.
- No tests, no linter, no type checker, no CI.
