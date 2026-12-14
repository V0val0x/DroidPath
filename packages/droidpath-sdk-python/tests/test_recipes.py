"""The shipped recipes are valid macros that use the real MCP tool surface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Set

import pytest

from droidpath import Macro

REPO_ROOT = Path(__file__).resolve().parents[3]
RECIPES = REPO_ROOT / "recipes"
SCHEMAS = REPO_ROOT / "schemas" / "mcp-tools.json"

RECIPE_FILES = (
    "android_dev_debug_loop.json",
    "maps_search_place.json",
    "browser_open_and_find.json",
    "settings_toggle_check.json",
    "message_draft_hitl.json",
    "checkout_hitl.json",
)

# The last step of these recipes must stay gated, so a run stops for a person.
HITL_LAST_TARGET = {
    "message_draft_hitl.json": "send_label",
    "checkout_hitl.json": "pay_label",
}


def _tool_arguments() -> Dict[str, Set[str]]:
    payload = json.loads(SCHEMAS.read_text(encoding="utf-8"))
    return {
        tool["name"]: set(tool["inputSchema"].get("properties", {})) for tool in payload["tools"]
    }


def _example_values(macro: Macro) -> Dict[str, Any]:
    return {parameter.name: parameter.example for parameter in macro.parameters}


@pytest.fixture(scope="module")
def allowed_arguments() -> Dict[str, Set[str]]:
    return _tool_arguments()


@pytest.mark.parametrize("filename", RECIPE_FILES)
def test_recipe_loads_validates_and_plans(
    filename: str, allowed_arguments: Dict[str, Set[str]]
) -> None:
    path = RECIPES / filename
    assert path.is_file(), f"missing recipe {path}"

    macro = Macro.load(path)
    assert macro.schema_version == 1
    assert macro.macro_id.startswith("recipe-")
    assert macro.steps, "a recipe needs at least one step"

    for parameter in macro.parameters:
        assert parameter.example is not None, (
            f"{filename}: parameter {parameter.name} has no example"
        )

    planned = macro.plan(_example_values(macro))
    assert len(planned) == len(macro.steps)
    for step in planned:
        assert step.tool in allowed_arguments, f"{filename}: unknown tool {step.tool}"
        unknown = set(step.arguments) - allowed_arguments[step.tool]
        assert not unknown, f"{filename}: {step.tool} does not accept {sorted(unknown)}"
        assert "${" not in json.dumps(step.arguments), f"{filename}: unresolved placeholder"


@pytest.mark.parametrize("filename", RECIPE_FILES)
def test_recipe_never_confirms_anything(filename: str) -> None:
    raw = (RECIPES / filename).read_text(encoding="utf-8").lower()
    assert "confirmed" not in raw


@pytest.mark.parametrize("filename,target_parameter", sorted(HITL_LAST_TARGET.items()))
def test_hitl_recipe_ends_with_the_gated_step(filename: str, target_parameter: str) -> None:
    macro = Macro.load(RECIPES / filename)
    last = macro.steps[-1]
    assert last.tool == "android_explore_and_click"
    assert last.arguments.get("target") == "${" + target_parameter + "}"
    assert "confirmed" not in last.arguments
