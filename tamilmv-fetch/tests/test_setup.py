from __future__ import annotations

from pathlib import Path


def test_setup_declares_tamilmv_fetch_console_script():
    setup_py = Path(__file__).resolve().parents[1] / "setup.py"

    assert '"tamilmv-fetch=tamilmvbot.download:main"' in setup_py.read_text()
