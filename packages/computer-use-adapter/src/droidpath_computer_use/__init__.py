"""Anthropic/OpenAI computer-use backend powered by DroidPath.

Instead of a screenshot-only coordinate loop, every observation contains the
live accessibility tree plus an optional compressed JPEG, and every action is
executed through DroidPath's structured tools and safety gates.
"""

from .adapter import (
    ActionResult,
    ComputerUseAdapter,
    ScreenState,
    compact_tree,
    computer_tool_definition,
    parse_android_bounds,
)

__version__ = "2.4.0"
__all__ = [
    "ActionResult",
    "ComputerUseAdapter",
    "ScreenState",
    "__version__",
    "compact_tree",
    "computer_tool_definition",
    "parse_android_bounds",
]
