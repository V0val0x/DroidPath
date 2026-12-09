"""Demo 2: open a page in Chrome through android_open_url and read its title.

Needs droidpath-mcp on PATH and a device. Env: DROIDPATH_DEMO_URL (default
https://example.com), DROIDPATH_DEMO_TITLE (expected text, default "Example Domain"),
DROIDPATH_USD_PER_MTOK (optional).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import Meter, node_labels, run_main  # noqa: E402


def run(client: Any) -> None:
    url = os.environ.get("DROIDPATH_DEMO_URL", "https://example.com")
    expected = os.environ.get("DROIDPATH_DEMO_TITLE", "Example Domain")
    m = Meter()
    m.log("Chrome: open " + url)
    info = m.call("screen info", client.screen_info)
    m.log("screen: " + info.text[:80])
    m.call("open url", client.open_url, url)
    m.call("wait for page", client.wait_for, expected, timeout_ms=8000)
    tree = m.call("read screen", client.get_ui_tree)
    labels = node_labels(tree.nodes)
    found = next((label for label in labels if expected.lower() in label.lower()), None)
    m.log("page title: " + (found or "not found on screen"))
    print(m.summary())


def main() -> int:
    return run_main(run)


if __name__ == "__main__":
    raise SystemExit(main())
