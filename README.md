# tamilmv-fetch

Monorepo for scraping TamilMV magnet links, choosing the best cached release, and downloading it through AllDebrid.

## Projects

- `tamilmv-fetch/`: TamilMV scraper and download orchestrator.
- `alldebrid-downloader/`: AllDebrid magnet uploader, cache checker, unlocker, and downloader.

The scraper project shells out to the `alldebrid-downloader` command when downloading. Install both projects in editable mode from the same virtual environment.

## Setup

```bash
cd /Users/nk/Desktop/repos/tamilmv-fetch
python -m venv .venv
.venv/bin/python -m pip install -e ./alldebrid-downloader -e ./tamilmv-fetch
.venv/bin/python -m pip install pytest
cp .env.example .env
```

Set `ALLDEBRID_API_KEY` in `.env`.

## Commands

Scrape TamilMV magnets as JSON:

```bash
.venv/bin/python -m tamilmvbot.scraper --pretty
```

Download the highest cached quality for a title:

```bash
.venv/bin/tamilmv-fetch --title "Dhurandhar"
```

Download only a specific quality:

```bash
.venv/bin/tamilmv-fetch --title "Dhurandhar" --quality 1080p
```

Download the top 5 listing items, highest cached quality first:

```bash
.venv/bin/tamilmv-fetch --top 5
```

Refresh Plex or Jellyfin after successful downloads:

```bash
.venv/bin/tamilmv-fetch --top 5 --refresh plex --refresh jellyfin
```

Submit a magnet directly to AllDebrid:

```bash
.venv/bin/alldebrid-downloader --download --require-ready "magnet:?xt=urn:btih:..."
```

Downloads default to `~/Movies` for the TamilMV download command.

For `--refresh plex`, set `PLEX_URL`, `PLEX_TOKEN`, and `PLEX_LIBRARY_SECTION_ID`.
For `--refresh jellyfin`, set `JELLYFIN_URL` and `JELLYFIN_API_KEY`.

## Weekly Cron

Run every Sunday at 03:00 and append logs to `~/Downloads/tamilmv-weekly.log`:

```cron
0 3 * * 0 cd /Users/nk/Desktop/repos/tamilmv-fetch && /Users/nk/Desktop/repos/tamilmv-fetch/.venv/bin/tamilmv-fetch --top 5 >> /Users/nk/Downloads/tamilmv-weekly.log 2>&1
```

## Tests

```bash
cd /Users/nk/Desktop/repos/tamilmv-fetch/alldebrid-downloader
../.venv/bin/python -m pytest

cd /Users/nk/Desktop/repos/tamilmv-fetch/tamilmv-fetch
../.venv/bin/python -m pytest
```
