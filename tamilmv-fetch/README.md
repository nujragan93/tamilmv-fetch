# TamilMV Magnet Scraper

Local command-line scraper that prints movie titles, release quality, and magnet links as JSON.

It does not run a Telegram bot, start a web server, download media, or output torrent file links.

## Install

```bash
python -m pip install -r requirements.txt
```

## Run

```bash
python -m tamilmvbot.angel --pretty
```

Useful options:

```bash
python -m tamilmvbot.angel --url https://www.1tamilmv.fi --limit 15 --timeout 15 --title vikram --pretty
```

To search by title and download the highest quality magnet already cached in AllDebrid:

```bash
python -m tamilmvbot.download --title "Dhurandhar"
```

The download command tries one magnet per quality tier, highest first, and calls `alldebrid-downloader --download --require-ready`.
If the highest quality is not cached in AllDebrid, it tries the next lower quality.
Downloads go to `~/Movies` by default; pass `--download-dir` to override it.
Pass `--quality 1080p` or another resolution to try only that quality.
When `--quality` is provided, the command exits with an error if that quality is missing or not cached.
Set `ALLDEBRID_DOWNLOADER_CMD` if the downloader executable is not named `alldebrid-downloader`.

To download the top 5 listing items at the highest cached quality available:

```bash
python -m tamilmvbot.download --top 5
```

Weekly cron example, running every Sunday at 03:00:

```cron
0 3 * * 0 cd /Users/nk/Desktop/repos/tamilmv-fetch && /Users/nk/Desktop/repos/tamilmv-fetch/.venv/bin/python -m tamilmvbot.download --top 5 >> /Users/nk/Downloads/tamilmv-weekly.log 2>&1
```

`--url` defaults to the `TAMILMV_URL` environment variable when set, otherwise `https://www.1tamilmv.fi`.

## Output

```json
[
  {
    "title": "Movie title",
    "quality": "4K, 1080p, 720p",
    "magnet_link": "magnet:?xt=urn:btih:..."
  }
]
```

Listing titles containing `PREDVD` or `HQ` are skipped. Use `--title` to return only release titles containing the provided text.
When `--title` is provided, `--limit` does not cap matching results.

Pages that fail to load or have no magnet links are skipped with warnings on stderr.
Topics with multiple magnets produce one JSON object per magnet.

## Test

```bash
python -m pytest
```
