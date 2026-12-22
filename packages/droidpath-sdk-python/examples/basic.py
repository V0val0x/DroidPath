"""Basic DroidPath Python SDK example.

Run with a connected Android device and `droidpath-mcp` on PATH:

    python examples/basic.py
"""

from __future__ import annotations

import json

from droidpath import DroidPathClient, ToolResult


def wait_for_label_cycle(client: DroidPathClient, label: str) -> ToolResult:
    """Wait for ``label`` to appear, then to disappear, instead of sleeping."""
    client.wait_for(label, state="appeared", timeout_ms=3000).require_ok()
    return client.wait_for(label, state="disappeared", timeout_ms=3000).require_ok()


def main() -> None:
    with DroidPathClient(deploy=True) as client:
        info = client.server_info
        if info is not None:
            print(f"connected to {info.name} {info.version} ({info.protocol_version})")

        stats = client.graph_stats().require_ok()
        print("graph before:", json.dumps(stats.data, indent=2))

        tree = client.get_ui_tree().require_ok()
        print(f"visible nodes: {len(tree.nodes)}")
        for node in tree.nodes[:10]:
            label = node.get("text") or node.get("content_desc") or node.get("resource_id")
            print(f"  {node.get('index'):>3}  {label}")

        result = client.navigate_to_node("Night Light", auto_explore=True)
        print("navigation:", result.status or result.text)
        if result.is_error:
            result.require_ok()

        wait_for_label_cycle(client, "Night Light")


if __name__ == "__main__":
    main()
