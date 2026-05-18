# AllDebrid Downloader

Command-line downloader for submitting magnet links to AllDebrid, waiting for them to resolve, and optionally downloading every resolved file.

## Requirements

- Python 3.14+
- An AllDebrid API key

## Setup

```bash
/usr/local/bin/python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
cp .env.example .env
```

Edit `.env` and set `ALLDEBRID_API_KEY`. Do not commit or share the real key.

## Run

```bash
.venv/bin/alldebrid-downloader "magnet:?xt=urn:btih:..."
```

Add `--download` to download all files after the magnet is ready:

```bash
.venv/bin/alldebrid-downloader --download "magnet:?xt=urn:btih:..."
```

Useful options:

```bash
.venv/bin/alldebrid-downloader --download --download-dir ~/Movies --poll-interval 5 --timeout 3600 "magnet:?xt=urn:btih:..."
```

Refresh Plex or Jellyfin after a successful download:

```bash
.venv/bin/alldebrid-downloader --download --refresh plex --refresh jellyfin "magnet:?xt=urn:btih:..."
```

For `--refresh plex`, set `PLEX_URL`, `PLEX_TOKEN`, and `PLEX_LIBRARY_SECTION_ID`.
For `--refresh jellyfin`, set `JELLYFIN_URL` and `JELLYFIN_API_KEY`.

When the final download directory is named `Movies`, video files are downloaded to a temporary staging folder and then renamed from filenames that follow `<URL>-<MovieTitle> (Year) <Language><other metadata>`. Movie files are moved as `Title (Year).ext`.

## Test

```bash
.venv/bin/python -m pytest
```
