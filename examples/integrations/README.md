# DroidPath integration examples

Copy-paste starting points for connecting DroidPath (`v2.7.2`, 16 MCP tools) to common MCP clients and Python agent frameworks.

## MCP clients (Cline, OpenCode, Cursor, Claude Desktop, Gemini CLI)

DroidPath exposes an MCP stdio server. The command is the same across clients:

```bash
npx -y droidpath mcp
```

- `opencode-cline-mcp.json` — MCP server config in the `mcpServers` format used by Cline, Cursor, and Claude Desktop (`claude_desktop_config.json`).
- `gemini_cli_mcp.json` — MCP server config for Gemini CLI (`~/.gemini/settings.json`).
- OpenCode: add the same command as a local MCP server (`command`: `["npx", "-y", "droidpath", "mcp"]`) in your OpenCode MCP config.

Before using MCP tools, make sure an Android device is connected and healthy:

```bash
npx -y droidpath doctor --fix
```

## Python agent frameworks (`pip install droidpath`)

All Python examples use the local `droidpath` Python SDK over MCP stdio (no screenshots) and preserve DroidPath's safety gates (`requires_confirmation` and `secure_screen_active`):

- `langchain_tool_example.py` — exposes `navigate_to_node`, `explore_and_click`, `get_ui_tree`, and `get_setting` as plain callables or LangChain/LangGraph `StructuredTool` objects.
- `openai_agents_example.py` — loads all 16 OpenAI tool schemas from `schemas/openai-tools.json` (or live `client.list_tools()`), provides a safe `dispatch_tool_call()` that blocks model-injected `confirmed=true` without host approval, and wraps tools for `openai-agents` (`agents.function_tool`).
- `crewai_tool_example.py` — `CrewAIDroidPathToolset` JSON-string adapter and `make_crewai_tools()` helper for CrewAI agents.

## Running the integration tests

```bash
pytest examples/integrations/test_integrations.py -q
```

SDK install and API reference: [`packages/droidpath-sdk-python/README.md`](../../packages/droidpath-sdk-python/README.md).
Migrating from `mobile-mcp`? See [`docs/migrate-from-mobile-mcp.md`](../../docs/migrate-from-mobile-mcp.md).
