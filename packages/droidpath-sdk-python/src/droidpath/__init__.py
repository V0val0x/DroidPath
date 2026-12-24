"""DroidPath Python SDK.

Control Android devices from AI agents through DroidPath's local
Shadow DOM stream, persistent A* screen graph, and MCP server.

Quick start::

    from droidpath import DroidPathClient

    with DroidPathClient(deploy=True) as client:
        stats = client.graph_stats()
        print(stats.data)

    # The sixteen MCP tools: navigate_to_node, explore_and_click,
    # get_ui_tree, graph_stats, list_devices, tap_element, long_press,
    # swipe, type_text, keyevent, set_slider, wait_for, launch_app,
    # open_url, get_screen_info, get_setting.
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
from .export_test import export_test
from .health import Health, check_health, ensure_healthy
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
from .media import MediaError, PushedMedia, cleanup_media, push_media
from .memory import (
    DEFAULT_MEMORY_PATH,
    MEMORY_SCHEMA_VERSION,
    AgentMemory,
    DroidPathMemoryError,
    Episode,
    Fact,
    MemoryStep,
)
from .models import ImageContent, ServerInfo, StoredSetting, ToolInfo, ToolResult
from .recipes import (
    RECIPE_SCHEMA_VERSION,
    Postcondition,
    Recipe,
    RecipeError,
    RecipeResult,
    SettingCheck,
    recipe_from_trace,
    run_recipe,
)
from .repair import LocalModel, ModelRepair, save_proposal

__version__ = "2.7.1"
__all__ = [
    "DEFAULT_MEMORY_PATH",
    "MACRO_SCHEMA_VERSION",
    "MEMORY_SCHEMA_VERSION",
    "RECIPE_SCHEMA_VERSION",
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
    "Health",
    "ImageContent",
    "LocalModel",
    "Macro",
    "MacroError",
    "MacroParameter",
    "MacroRecorder",
    "MacroRun",
    "MacroStep",
    "MacroStepOutcome",
    "MacroStore",
    "MacroValidationError",
    "MediaError",
    "MemoryStep",
    "ModelRepair",
    "Planner",
    "Postcondition",
    "PushedMedia",
    "Recipe",
    "RecipeError",
    "RecipeResult",
    "RulePlanner",
    "ScriptedPlanner",
    "ServerInfo",
    "SettingCheck",
    "StoredSetting",
    "ToolInfo",
    "ToolResult",
    "__version__",
    "check_health",
    "cleanup_media",
    "ensure_healthy",
    "export_test",
    "make_client",
    "parse_tabs",
    "pick_tab",
    "push_media",
    "recipe_from_trace",
    "run_macro",
    "run_recipe",
    "save_proposal",
]
