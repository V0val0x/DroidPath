"""Demo 1: Google Maps route to an address and the travel time.

Needs droidpath-mcp on PATH and a device with a test Google account.
Env: DROIDPATH_DEMO_ADDRESS (default "Linz Hauptbahnhof"), DROIDPATH_USD_PER_MTOK (optional).
No payment, send or share action is part of this scenario.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import Meter, node_labels, run_main  # noqa: E402

DURATION = re.compile(r"\b\d+\s*(?:h|hr|min)\b(?:\s*\d+\s*min)?", re.I)


def run(client: Any) -> None:
    address = os.environ.get("DROIDPATH_DEMO_ADDRESS", "Linz Hauptbahnhof")
    m = Meter()
    m.log("Google Maps: route to " + address)
    m.call("launch Maps", client.launch_app, "com.google.android.apps.maps")
    m.call("tap search box", client.explore_and_click, "Search here")
    m.call("type address", client.type_text, address, press_enter=True)
    m.call("open directions", client.explore_and_click, "Directions")
    tree = m.call("read screen", client.get_ui_tree)
    labels = node_labels(tree.nodes)
    times = [label for label in labels if DURATION.search(label)]
    m.log("travel time: " + (times[0] if times else "not found on screen"))
    print(m.summary())


def main() -> int:
    return run_main(run)


if __name__ == "__main__":
    raise SystemExit(main())
