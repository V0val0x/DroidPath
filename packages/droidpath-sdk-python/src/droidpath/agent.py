"""Macro-aware DroidPath agent loop.

The agent ties together the pieces of the product:

* :class:`~droidpath.memory.AgentMemory` supplies relevant past episodes and facts.
* The macro model from :mod:`droidpath.macros` is the same one used in WP2.
* Every decision is recorded, and safety statuses stop the loop without confirming.

A planner is any object with ``decide(goal, context) -> AgentDecision``. The SDK
ships :class:`RulePlanner` (deterministic, no API key) and
:class:`ScriptedPlanner` (for tests); :class:`AnthropicPlanner` is available when
the optional ``anthropic`` package is installed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

from .macros import (
    Macro,
    MacroRun,
    run_macro,
    typed_parameters,
)
from .memory import AgentMemory, Episode, Fact, MemoryStep, redact_typed_text
from .models import ToolResult

#: Hard safety stops. Other statuses (needs_selection, path_deviation, ...) are
#: left to the planner so an agent can refine or recover.
BLOCKED_STATUSES = frozenset({"requires_confirmation", "secure_screen_active"})


@dataclass(frozen=True)
class AgentStep:
    """One executed decision."""

    index: int
    kind: str  # "tool" | "macro"
    tool: Optional[str] = None
    arguments: Dict[str, Any] = field(default_factory=dict)
    status: Optional[str] = None
    is_error: bool = False
    detail: str = ""
    elapsed_ms: float = 0.0
    thought: str = ""

    def to_memory(self) -> MemoryStep:
        return MemoryStep(
            tool=self.tool or f"macro:{self.kind}",
            arguments=dict(self.arguments),
            status=self.status,
            is_error=self.is_error,
            summary=self.detail[:500],
        )


@dataclass(frozen=True)
class AgentDecision:
    """What the planner wants to do next."""

    thought: str = ""
    tool: Optional[str] = None
    arguments: Dict[str, Any] = field(default_factory=dict)
    macro: Optional[Macro] = None
    macro_parameters: Dict[str, Any] = field(default_factory=dict)
    finish: bool = False
    summary: str = ""

    def validate(self) -> AgentDecision:
        chosen = sum([self.finish, self.tool is not None, self.macro is not None])
        if chosen != 1:
            raise ValueError("AgentDecision must be exactly one of finish, tool, or macro")
        if self.tool is not None and not self.tool.strip():
            raise ValueError("tool name must not be empty")
        if not isinstance(self.arguments, dict):
            raise ValueError("arguments must be an object")
        if not isinstance(self.macro_parameters, dict):
            raise ValueError("macro_parameters must be an object")
        return self


@dataclass
class AgentContext:
    """Everything the planner may use for the next decision."""

    goal: str
    history: List[AgentStep]
    memory_episodes: List[Episode]
    facts: List[Fact]
    macros: List[Macro]
    tool_schemas: List[Dict[str, Any]]

    @property
    def tool_names(self) -> List[str]:
        return [str(schema.get("name", "")) for schema in self.tool_schemas]

    def memory_summary(self, max_episodes: int = 3, max_facts: int = 5) -> str:
        lines: List[str] = []
        for episode in self.memory_episodes[:max_episodes]:
            lines.append(f"- past: {episode.goal} -> {episode.outcome}")
        for fact in self.facts[:max_facts]:
            lines.append(f"- fact: {fact.text}")
        return "\n".join(lines)


@dataclass(frozen=True)
class AgentRun:
    """Result of one agent goal."""

    goal: str
    steps: Tuple[AgentStep, ...]
    success: bool
    finished: bool
    outcome: str
    stopped_reason: Optional[str] = None
    summary: str = ""
    episode_id: Optional[str] = None
    elapsed_ms: float = 0.0

    def require_success(self) -> AgentRun:
        if not self.success:
            raise RuntimeError(
                f"agent goal {self.goal!r} failed: {self.stopped_reason or self.outcome}"
            )
        return self


class Planner(Protocol):
    """Minimal planning interface."""

    def decide(self, goal: str, context: AgentContext) -> AgentDecision: ...


class ScriptedPlanner:
    """Return pre-built decisions in order (used by tests and demos)."""

    def __init__(self, decisions: Sequence[AgentDecision]) -> None:
        self._decisions = list(decisions)
        self.contexts: List[AgentContext] = []

    def decide(self, goal: str, context: AgentContext) -> AgentDecision:
        self.contexts.append(context)
        if not self._decisions:
            return AgentDecision(finish=True, summary="script exhausted")
        return self._decisions.pop(0)


class RulePlanner:
    """Deterministic planner: open a named screen or run a named macro.

    Understands ``open <target>`` and ``macro <name>`` goals. It finishes after
    the first successful navigation or when the device asks for a selection.
    """

    def decide(self, goal: str, context: AgentContext) -> AgentDecision:
        if not context.history:
            lowered = goal.strip().lower()
            if lowered.startswith("macro "):
                name = goal.strip()[6:].strip()
                for macro in context.macros:
                    if macro.name.lower() == name.lower():
                        return AgentDecision(
                            thought=f"run recorded macro {macro.name!r}",
                            macro=macro,
                        )
                return AgentDecision(
                    finish=True,
                    summary=f"macro {name!r} is not in the library",
                )
            target = goal.strip()
            if lowered.startswith("open "):
                target = goal.strip()[5:].strip()
            if target:
                return AgentDecision(
                    thought=f"navigate to {target!r}",
                    tool="android_navigate_to_node",
                    arguments={
                        "target": target,
                        "auto_explore": True,
                        "step_timeout_ms": 5000,
                    },
                )
            return AgentDecision(finish=True, summary="nothing to do")

        last = context.history[-1]
        if last.kind == "macro":
            return AgentDecision(finish=True, summary="macro finished")
        if last.status in {"arrived", "already_at_target"}:
            return AgentDecision(finish=True, summary=f"arrived: {last.detail[:200]}")
        if last.status == "needs_selection":
            return AgentDecision(
                finish=True,
                summary="the device asked for a selection; refine the goal",
            )
        if last.status == "not_tapped":
            return AgentDecision(finish=True, summary="nothing was tapped; refine the goal")
        if last.is_error:
            return AgentDecision(finish=True, summary="the last step failed")
        return AgentDecision(
            thought="retry once with exploration",
            tool="android_explore_and_click",
            arguments={
                "target": goal.strip(),
                "max_scrolls": 8,
                "step_timeout_ms": 5000,
            },
        )


class DroidPathAgent:
    """Run a goal through a planner, DroidPath tools, and persistent memory."""

    def __init__(
        self,
        client: Any,
        *,
        planner: Optional[Planner] = None,
        memory: Optional[AgentMemory] = None,
        macros: Sequence[Macro] = (),
        max_steps: int = 8,
        stop_statuses: Sequence[str] = tuple(BLOCKED_STATUSES),
    ) -> None:
        if max_steps <= 0:
            raise ValueError("max_steps must be positive")
        self._client = client
        self._planner = planner or RulePlanner()
        self._memory = memory
        self._macros = list(macros)
        self._max_steps = max_steps
        self._stop_statuses = set(stop_statuses)

    def _tool_schemas(self) -> List[Dict[str, Any]]:
        try:
            tools = self._client.list_tools()
        except Exception:
            return []
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
            }
            for tool in tools
        ]

    def run(self, goal: str) -> AgentRun:
        goal = goal.strip()
        if not goal:
            raise ValueError("goal must not be empty")
        started = time.perf_counter()
        history: List[AgentStep] = []
        typed: List[str] = []  # by macros; memory must not keep it
        episodes = self._memory.recall(goal, limit=5) if self._memory else []
        facts = self._memory.recall_facts(goal, limit=5) if self._memory else []
        tool_schemas = self._tool_schemas()
        summary = ""
        stopped_reason: Optional[str] = None
        finished = False
        outcome = "max_steps"

        for index in range(self._max_steps):
            context = AgentContext(
                goal=goal,
                history=list(history),
                memory_episodes=episodes,
                facts=facts,
                macros=list(self._macros),
                tool_schemas=tool_schemas,
            )
            decision = self._planner.decide(goal, context).validate()
            if decision.finish:
                finished = True
                summary = decision.summary
                outcome = "success"
                break

            if decision.tool is not None:
                step_started = time.perf_counter()
                result: ToolResult = self._client.call_tool(decision.tool, decision.arguments)
                step = AgentStep(
                    index=index,
                    kind="tool",
                    tool=decision.tool,
                    arguments=dict(decision.arguments),
                    status=result.status,
                    is_error=result.is_error,
                    detail=result.text,
                    elapsed_ms=(time.perf_counter() - step_started) * 1000.0,
                    thought=decision.thought,
                )
                history.append(step)
                if result.is_error:
                    stopped_reason = f"step {index} {decision.tool} returned isError"
                    outcome = "failed"
                    break
                if result.status in self._stop_statuses:
                    stopped_reason = f"step {index} {decision.tool} returned status {result.status}"
                    outcome = "blocked"
                    break
                continue

            assert decision.macro is not None
            macro_started = time.perf_counter()
            typed_names = typed_parameters(decision.macro)
            typed += [
                str(value)
                for name, value in decision.macro_parameters.items()
                if name in typed_names
            ]
            macro_run: MacroRun = run_macro(
                self._client,
                decision.macro,
                decision.macro_parameters,
                stop_statuses=self._stop_statuses,
            )
            step = AgentStep(
                index=index,
                kind="macro",
                tool=f"macro:{decision.macro.name}",
                arguments={
                    name: "***" if name in typed_names else value
                    for name, value in decision.macro_parameters.items()
                },
                status=macro_run.outcomes[-1].status if macro_run.outcomes else None,
                is_error=not macro_run.success,
                detail=macro_run.stopped_reason or f"macro {decision.macro.name} completed",
                elapsed_ms=(time.perf_counter() - macro_started) * 1000.0,
                thought=decision.thought,
            )
            history.append(step)
            if not macro_run.success:
                stopped_reason = macro_run.stopped_reason
                outcome = "blocked" if "status" in (macro_run.stopped_reason or "") else "failed"
                break

        episode_id: Optional[str] = None
        if self._memory is not None:
            episode = self._memory.record_episode(
                goal,
                outcome,
                redact_typed_text([step.to_memory() for step in history], typed),
                tags=("agent", outcome),
                metadata={"summary": summary, "finished": finished},
            )
            episode_id = episode.episode_id

        return AgentRun(
            goal=goal,
            steps=tuple(history),
            success=outcome == "success",
            finished=finished,
            outcome=outcome,
            stopped_reason=stopped_reason,
            summary=summary,
            episode_id=episode_id,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )


class AnthropicPlanner:
    """Optional LLM planner using Anthropic tool use.

    Requires ``pip install anthropic`` and an API key. Macro replay is offered
    as an extra tool so the model can reuse the same macro model as WP2.
    """

    RUN_MACRO_TOOL = "droidpath_run_macro"

    def __init__(
        self,
        *,
        model: str = "claude-sonnet-5-5",
        api_key: Optional[str] = None,
        max_tokens: int = 1024,
        client: Any = None,
    ) -> None:
        self._model = model
        self._api_key = api_key
        self._max_tokens = max_tokens
        self._client = client
        self._notes: List[str] = []

    def _anthropic(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            import anthropic  # type: ignore[import-not-found]
        except ImportError as error:  # pragma: no cover - optional dependency
            raise RuntimeError("pip install anthropic to use AnthropicPlanner") from error
        self._client = anthropic.Anthropic(api_key=self._api_key)
        return self._client

    def _tools(self, context: AgentContext) -> List[Dict[str, Any]]:
        tools = [dict(schema) for schema in context.tool_schemas]
        if context.macros:
            tools.append(
                {
                    "name": self.RUN_MACRO_TOOL,
                    "description": "Replay a recorded DroidPath macro from the local library.",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "macro": {
                                "type": "string",
                                "enum": [macro.name for macro in context.macros],
                            },
                            "parameters": {"type": "object", "default": {}},
                        },
                        "required": ["macro"],
                    },
                }
            )
        return tools

    def _system(self, context: AgentContext) -> str:
        macro_lines = "\n".join(
            f"- {macro.name}: {macro.description or 'no description'}" for macro in context.macros
        )
        return (
            "You control an Android device through DroidPath tools. "
            "Prefer structured accessibility tools over coordinates. "
            "Never assume a hazardous action was confirmed: requires_confirmation "
            "and secure_screen_active must be reported to the user, not retried.\n"
            f"Goal: {context.goal}\n"
            f"Known macros:\n{macro_lines or '- none'}\n"
            f"Relevant memory:\n{context.memory_summary() or '- none'}"
        )

    def decide(self, goal: str, context: AgentContext) -> AgentDecision:
        api = self._anthropic()
        tools = self._tools(context)
        history_text = "\n".join(
            f"{step.index}. {step.tool or step.kind} -> status={step.status} "
            f"error={step.is_error} {step.detail[:200]}"
            for step in context.history
        )
        messages = [
            {
                "role": "user",
                "content": (
                    f"Goal: {goal}\n"
                    f"Steps so far:\n{history_text or '(none)'}\n"
                    "Choose exactly one tool call, or answer with a short final summary "
                    "if the goal is complete or cannot proceed."
                ),
            }
        ]
        response = api.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=self._system(context),
            tools=tools,
            messages=messages,
        )
        text_parts: List[str] = []
        for block in getattr(response, "content", []) or []:
            block_type = getattr(block, "type", None)
            if block_type == "text":
                text_parts.append(getattr(block, "text", ""))
            elif block_type == "tool_use":
                name = getattr(block, "name", "")
                raw_input = getattr(block, "input", {}) or {}
                if name == self.RUN_MACRO_TOOL:
                    macro_name = str(raw_input.get("macro", ""))
                    macro = next((item for item in context.macros if item.name == macro_name), None)
                    if macro is None:
                        return AgentDecision(
                            finish=True,
                            summary=f"model requested unknown macro {macro_name!r}",
                        )
                    return AgentDecision(
                        thought="".join(text_parts),
                        macro=macro,
                        macro_parameters=dict(raw_input.get("parameters") or {}),
                    )
                return AgentDecision(
                    thought="".join(text_parts),
                    tool=name,
                    arguments=dict(raw_input),
                )
        return AgentDecision(finish=True, summary="".join(text_parts) or "model finished")
