"""Demo 3: the verify half of the "Cursor fixes a bug and checks it on a real Pixel" loop.

After each agent edit the loop optionally rebuilds/installs (DROIDPATH_DEMO_BUILD_CMD,
run without a shell), relaunches the app and checks that the expected text is on screen.
Env: DROIDPATH_DEMO_PACKAGE (default com.android.settings), DROIDPATH_DEMO_EXPECT
(default "Settings"), DROIDPATH_DEMO_ROUNDS (default 2), DROIDPATH_USD_PER_MTOK (optional).
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import Meter, node_labels, run_main  # noqa: E402


def run(client: Any) -> None:
    package = os.environ.get("DROIDPATH_DEMO_PACKAGE", "com.android.settings")
    expect = os.environ.get("DROIDPATH_DEMO_EXPECT", "Settings")
    try:
        rounds = max(1, int(os.environ.get("DROIDPATH_DEMO_ROUNDS", "2")))
    except ValueError:
        rounds = 2
    build_cmd = os.environ.get("DROIDPATH_DEMO_BUILD_CMD", "")
    m = Meter()
    m.log(f"verify loop: {package} must show {expect!r}")
    for number in range(1, rounds + 1):
        if build_cmd:
            m.log(f"round {number}: build/install")
            subprocess.run(shlex.split(build_cmd), check=True)
        m.call(f"round {number}: launch app", client.launch_app, package)
        tree = m.call(f"round {number}: read screen", client.get_ui_tree)
        ok = any(expect.lower() in label.lower() for label in node_labels(tree.nodes))
        m.log(f"round {number}: {'PASS' if ok else 'FAIL (hand the tree back to the agent)'}")
        if ok:
            break
    print(m.summary())


def main() -> int:
    return run_main(run)


if __name__ == "__main__":
    raise SystemExit(main())
