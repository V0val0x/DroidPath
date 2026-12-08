"""Anthropic/OpenAI computer-use backend powered by DroidPath.

Instead of a screenshot-only coordinate loop, every observation contains the
live accessibility tree plus an optional compressed JPEG, and every action is
executed through DroidPath's structured tools and safety gates.
"""

from .adapter import (
    COMPUTER_TOOLSET_MEMBERS,
    COMPUTER_TOOLSET_TYPE,
    ActionResult,
    ComputerUseAdapter,
    ScreenState,
    compact_tree,
    computer_tool_definition,
    computer_toolset_definition,
    parse_android_bounds,
)

__version__ = "2.5.1"
__all__ = [
    "COMPUTER_TOOLSET_MEMBERS",
    "COMPUTER_TOOLSET_TYPE",
    "ActionResult",
    "ComputerUseAdapter",
    "ScreenState",
    "__version__",
    "compact_tree",
    "computer_tool_definition",
    "computer_toolset_definition",
    "parse_android_bounds",
]
