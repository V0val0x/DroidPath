#!/usr/bin/env python3
"""Configurable fake ``droidpath-mcp`` stdio server for SDK edge-case tests."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from typing import Any, Dict

TOOL_NAMES = [
    "android_navigate_to_node",
    "android_explore_and_click",
    "android_get_ui_tree",
    "android_graph_stats",
    "android_list_devices",
    "android_tap_element",
    "android_swipe",
    "android_type_text",
    "android_keyevent",
    "android_launch_app",
    "android_wait_for",
    "android_set_slider",
    "android_long_press",
    "android_open_url",
    "android_get_screen_info",
    "android_get_setting",
    "android_batch_actions",
    "android_run_skill",
]

LOG_PATH = os.environ.get("FAKE_RPC_LOG")
LOG_LOCK = threading.Lock()


def log_request(payload: Dict[str, Any]) -> None:
    if not LOG_PATH:
        return
    with LOG_LOCK, open(LOG_PATH, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def send(payload: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def text_result(text: str, is_error: bool = False) -> Dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    if name == "test_error":
        return text_result("boom", is_error=True)
    if name == "test_image":
        return {
            "content": [
                {"type": "text", "text": json.dumps({"status": "ok"})},
                {
                    "type": "image",
                    "data": "aGVsbG8=",
                    "mimeType": "image/jpeg",
                },
            ],
            "isError": False,
        }
    if name == "test_plain":
        return text_result("Tapped (10, 20)")
    if name == "test_list":
        return text_result(json.dumps([{"text": "a"}, {"text": "b"}]))
    if name == "test_malformed_payload":
        return text_result("{not json")
    if name == "android_graph_stats":
        return text_result(
            json.dumps(
                {
                    "vertex_count": 42,
                    "seed_vertex_count": 7,
                    "edge_count": 99,
                    "current_state_hash": "0x00000000000000ff",
                    "current_package": "com.android.settings",
                    "daemon_state": "connected",
                    "has_fresh_shadow_dom": True,
                    "storage_path": "/tmp/graph.json",
                }
            )
        )
    if name == "android_get_setting":
        if arguments.get("key") not in ("bluetooth_on", "screen_brightness"):
            return text_result("'key' must be one of: bluetooth_on.", is_error=True)
        switch = arguments["key"] == "bluetooth_on"
        return text_result(
            json.dumps(
                {
                    "key": arguments["key"],
                    "value": "0" if switch else "102",
                    "on": False if switch else None,
                    "device": arguments.get("device_serial", "fake-1"),
                }
            )
        )
    if name == "android_get_ui_tree":
        return text_result(json.dumps([{"text": "Settings", "resource_id": "mock:id/title"}]))
    return text_result(json.dumps({"status": "ok", "echo": arguments, "name": name}))


def respond(request: Dict[str, Any]) -> None:
    request_id = request.get("id")
    method = request.get("method")
    params = request.get("params") or {}
    if method == "initialize":
        if os.environ.get("FAKE_INITIALIZE_NOT_FOUND") == "1":
            send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": "Method not found: initialize"},
                }
            )
            return
        send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "fake-mcp", "version": "9.9.9"},
                },
            }
        )
        return
    if method == "tools/list":
        send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "tools": [
                        {
                            "name": name,
                            "description": f"fake {name}",
                            "inputSchema": {"type": "object"},
                        }
                        for name in TOOL_NAMES
                    ]
                },
            }
        )
        return
    if method == "tools/call":
        name = str(params.get("name", ""))
        arguments = params.get("arguments") or {}
        if name == "test_slow":
            time.sleep(float(arguments.get("delay", 1.0)))
            send({"jsonrpc": "2.0", "id": request_id, "result": text_result("slow ok")})
            return
        if name == "test_crash":
            os._exit(3)
        if name == "test_bad_envelope":
            send({"jsonrpc": "2.0", "id": request_id, "result": "not-an-object"})
            return
        if name == "test_no_content":
            send({"jsonrpc": "2.0", "id": request_id, "result": {"isError": False}})
            return
        if name == "test_rpc_error":
            send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": "intentional", "data": {"x": 1}},
                }
            )
            return
        send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": handle_tool(name, arguments),
            }
        )
        return
    send(
        {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    )


def main() -> int:
    if os.environ.get("FAKE_MALFORMED_BOOT") == "1":
        sys.stdout.write("this is not json\n")
        sys.stdout.flush()
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            continue
        if not isinstance(request, dict):
            continue
        log_request(request)
        if "id" not in request:
            continue
        if os.environ.get("FAKE_OUT_OF_ORDER") == "1" and request.get("method") == "tools/call":
            threading.Thread(target=respond, args=(request,), daemon=True).start()
        else:
            respond(request)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
