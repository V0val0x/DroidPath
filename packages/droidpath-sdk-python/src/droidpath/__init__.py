"""DroidPath Python SDK.

Control Android devices from AI agents through DroidPath's sub-millisecond
Shadow DOM stream, persistent A* screen graph, and MCP server.

Quick start::

    from droidpath import DroidPathClient

    with DroidPathClient(deploy=True) as client:
        stats = client.graph_stats()
        print(stats.data)

    # All nine MCP tools are exposed as typed methods:
    # navigate_to_node, explore_and_click, get_ui_tree, graph_stats,
    # list_devices, tap_element, swipe, type_text, keyevent.
"""

from .browser import (
    BrowserConnectionError,
    BrowserError,
    BrowserSession,
    BrowserTab,
    parse_tabs,
    pick_tab,
)
from .client import DroidPathClient, make_client
from .errors import (
    DroidPathConfigurationError,
    DroidPathConnectionError,
    DroidPathError,
    DroidPathProtocolError,
    DroidPathRpcError,
    DroidPathTimeout,
    DroidPathToolError,
)
from .macros import (
    MACRO_SCHEMA_VERSION,
    Macro,
    MacroError,
    MacroParameter,
    MacroRecorder,
    MacroRun,
    MacroStep,
    MacroStepOutcome,
    MacroStore,
    MacroValidationError,
    run_macro,
)
from .models import ImageContent, ServerInfo, ToolInfo, ToolResult

__version__ = "2.4.0"
__all__ = [
    "MACRO_SCHEMA_VERSION",
    "BrowserConnectionError",
    "BrowserError",
    "BrowserSession",
    "BrowserTab",
    "DroidPathClient",
    "DroidPathConfigurationError",
    "DroidPathConnectionError",
    "DroidPathError",
    "DroidPathProtocolError",
    "DroidPathRpcError",
    "DroidPathTimeout",
    "DroidPathToolError",
    "ImageContent",
    "Macro",
    "MacroError",
    "MacroParameter",
    "MacroRecorder",
    "MacroRun",
    "MacroStep",
    "MacroStepOutcome",
    "MacroStore",
    "MacroValidationError",
    "ServerInfo",
    "ToolInfo",
    "ToolResult",
    "__version__",
    "make_client",
    "parse_tabs",
    "pick_tab",
    "run_macro",
]
