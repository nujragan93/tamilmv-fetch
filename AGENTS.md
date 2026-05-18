# Repository Guidelines

## Project Structure & Module Organization

This repository is a small Python monorepo with two editable packages:

- `tamilmv-fetch/`: TamilMV scraper and download orchestrator. Source lives in `tamilmvbot/`; tests live in `tests/`.
- `alldebrid-downloader/`: AllDebrid CLI, API client, config, downloader, and TUI modules. Source lives in `alldebrid_downloader/`; tests live in `tests/`.
- `.env.example`: template for local secrets and runtime configuration.
- Root `README.md`: setup, command examples, cron example, and package relationship notes.

The `tamilmv-fetch` command shells out to the `alldebrid-downloader` command, so install both packages in the same virtual environment when developing end-to-end behavior.

## Build, Test, and Development Commands

From the repository root:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e ./alldebrid-downloader -e ./tamilmv-fetch
.venv/bin/python -m pip install pytest
cp .env.example .env
```

Run the scraper as JSON:

```bash
.venv/bin/python -m tamilmvbot.scraper --pretty
```

Run the integrated downloader:

```bash
.venv/bin/tamilmv-fetch --title "Dhurandhar"
.venv/bin/tamilmv-fetch --top 5
```

Run package tests:

```bash
cd tamilmv-fetch && ../.venv/bin/python -m pytest
cd ../alldebrid-downloader && ../.venv/bin/python -m pytest
```

## Coding Style & Naming Conventions

Use standard Python style with 4-space indentation and descriptive snake_case names for modules, functions, variables, and test files. Keep CLI entry points thin; place scraping, API, config, and download logic in package modules where they can be unit tested. Prefer explicit arguments and environment-variable fallbacks over hidden global state.

## Testing Guidelines

Tests use `pytest`. Add tests under the package-local `tests/` directory and name files `test_*.py`. Use mocks for network calls, subprocess calls, filesystem downloads, and AllDebrid interactions. Cover CLI argument handling, parsing edge cases, quality selection, cache-readiness decisions, and download-path behavior when those areas change.

## Commit & Pull Request Guidelines

Recent commits use short imperative summaries, for example `Add tamilmv-fetch command`. Keep commits focused and describe the user-visible change or technical fix. Pull requests should include a concise description, commands run, relevant output or screenshots for CLI behavior, linked issues when applicable, and notes about any configuration or secret requirements.

Before each commit, run `pylint`.

## Security & Configuration Tips

Copy `.env.example` to `.env` and set `ALLDEBRID_API_KEY` locally. Never commit real API keys, magnet links containing private data, downloaded media, logs with secrets, or generated virtual environments. Use `ALLDEBRID_DOWNLOADER_CMD` only when the downloader executable is not named `alldebrid-downloader`.
