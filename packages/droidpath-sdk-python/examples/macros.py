"""Record, save, and replay a portable DroidPath macro.

    python examples/macros.py

Requires a connected Android device and ``droidpath-mcp`` on PATH (or
``DROIDPATH_MCP_BIN``). The recorded macro contains only tool names and
arguments - no screen content or personal data.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from droidpath import DroidPathClient, MacroParameter, MacroStore


def main() -> None:
    with DroidPathClient(deploy=True) as client:
        with client.recording(
            "open_display_settings",
            description="Open Display settings from the Settings root",
            parameters=(MacroParameter("target", required=False, default="Display"),),
            tags=("settings", "example"),
        ) as recording:
            client.navigate_to_node("Display", auto_explore=True, step_timeout_ms=5000)

        macro = recording.finish()
        print("recorded steps:")
        for step in macro.steps:
            print(" ", step.tool, json.dumps(step.arguments))

        store = MacroStore(Path(tempfile.mkdtemp(prefix="droidpath-macros-")))
        saved = store.save(macro)
        print("saved:", saved)
        print("library:", [item.name for item in store.list()])

        run = client.run_macro(macro)
        print("replay success:", run.success, "| stopped:", run.stopped_reason)
        for outcome in run.outcomes:
            print(" ", outcome.index, outcome.step.tool, outcome.status)


if __name__ == "__main__":
    main()
