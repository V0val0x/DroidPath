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

from .agent import (
    AgentContext,
    AgentDecision,
    AgentRun,
    AgentStep,
    AnthropicPlanner,
    DroidPathAgent,
    Planner,
    RulePlanner,
    ScriptedPlanner,
)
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
from .memory import (
    DEFAULT_MEMORY_PATH,
    MEMORY_SCHEMA_VERSION,
    AgentMemory,
    DroidPathMemoryError,
    Episode,
    Fact,
    MemoryStep,
)
from .models import ImageContent, ServerInfo, ToolInfo, ToolResult

__version__ = "2.5.1"
__all__ = [
    "DEFAULT_MEMORY_PATH",
    "MACRO_SCHEMA_VERSION",
    "MEMORY_SCHEMA_VERSION",
    "AgentContext",
    "AgentDecision",
    "AgentMemory",
    "AgentRun",
    "AgentStep",
    "AnthropicPlanner",
    "BrowserConnectionError",
    "BrowserError",
    "BrowserSession",
    "BrowserTab",
    "DroidPathAgent",
    "DroidPathClient",
    "DroidPathConfigurationError",
    "DroidPathConnectionError",
    "DroidPathError",
    "DroidPathMemoryError",
    "DroidPathProtocolError",
    "DroidPathRpcError",
    "DroidPathTimeout",
    "DroidPathToolError",
    "Episode",
    "Fact",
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
    "MemoryStep",
    "Planner",
    "RulePlanner",
    "ScriptedPlanner",
    "ServerInfo",
    "ToolInfo",
    "ToolResult",
    "__version__",
    "make_client",
    "parse_tabs",
    "pick_tab",
    "run_macro",
]
