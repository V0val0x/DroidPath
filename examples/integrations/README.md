# DroidPath integration examples

Copy-paste starting points for connecting DroidPath to common MCP clients and Python agent loops.

## MCP clients (Cline, OpenCode, Cursor, Claude Desktop)

DroidPath exposes an MCP stdio server. The command is the same across clients:

```bash
npx -y droidpath mcp
```

- `opencode-cline-mcp.json` — MCP server config in the `mcpServers` format used by Cline and Cursor (copy the `droidpath` entry into your client config).
- OpenCode: add the same command as a local MCP server (`command`: `["npx", "-y", "droidpath", "mcp"]`) in your OpenCode MCP config.
- Claude Desktop: add the same `mcpServers.droidpath` entry to `claude_desktop_config.json`.

Before using MCP tools, make sure `droidpath-mcp` is installed and an Android device is connected (`droidpath-mcp doctor` or `npx -y droidpath doctor`).

## Python SDK (LangGraph / LangChain / custom loops)

- `langchain_tool_example.py` — minimal Python wrapper that exposes `DroidPathClient.navigate_to_node`, `DroidPathClient.explore_and_click`, and `DroidPathClient.get_ui_tree` as callable tools for LangChain, LangGraph, or a custom agent loop. It uses the local `droidpath` Python SDK (no screenshots).

SDK install and API reference: [`packages/droidpath-sdk-python/README.md`](../../packages/droidpath-sdk-python/README.md).
