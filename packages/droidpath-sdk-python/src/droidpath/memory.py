"""Persistent agent memory for DroidPath runs.

Every episode (goal, executed steps, outcome) is stored in a local SQLite
database and can be recalled by keyword relevance. Facts are short notes an
agent can carry across sessions, and macros recorded in WP2 can be referenced
from an episode.

    memory = AgentMemory()
    memory.record_episode("open night light", "success", steps)
    for episode in memory.recall("night light settings"):
        print(episode.goal, episode.outcome)

SQLite is part of the Python standard library, so the runtime stays
dependency-free. The database lives in ``~/.droidpath/memory.db`` by default.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

DEFAULT_MEMORY_PATH = Path.home() / ".droidpath" / "memory.db"
MEMORY_SCHEMA_VERSION = 1

_TOKEN = re.compile(r"[a-z0-9]+")


class DroidPathMemoryError(Exception):
    """Raised for invalid memory operations or corrupt memory files."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tokens(value: str) -> List[str]:
    return _TOKEN.findall(value.lower())


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _loads(value: Optional[str], fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except ValueError:
        return fallback


@dataclass(frozen=True)
class MemoryStep:
    """One tool call captured in an episode."""

    tool: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    status: Optional[str] = None
    is_error: bool = False
    summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tool": self.tool,
            "arguments": dict(self.arguments),
            "status": self.status,
            "is_error": self.is_error,
            "summary": self.summary,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> MemoryStep:
        return cls(
            tool=str(payload.get("tool", "")),
            arguments=dict(payload.get("arguments") or {}),
            status=payload.get("status"),
            is_error=bool(payload.get("is_error", False)),
            summary=str(payload.get("summary", "")),
        )

    def search_text(self) -> str:
        return " ".join(
            [
                self.tool,
                " ".join(str(value) for value in self.arguments.values()),
                self.status or "",
                self.summary,
            ]
        )


@dataclass(frozen=True)
class Episode:
    """A remembered goal and its executed steps."""

    episode_id: str
    goal: str
    outcome: str
    steps: Tuple[MemoryStep, ...] = ()
    tags: Tuple[str, ...] = ()
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_utc_now)
    score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "goal": self.goal,
            "outcome": self.outcome,
            "steps": [step.to_dict() for step in self.steps],
            "tags": list(self.tags),
            "metadata": dict(self.metadata),
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> Episode:
        raw_steps = payload.get("steps", [])
        return cls(
            episode_id=str(payload.get("episode_id", "")),
            goal=str(payload.get("goal", "")),
            outcome=str(payload.get("outcome", "")),
            steps=tuple(
                MemoryStep.from_dict(item) for item in raw_steps if isinstance(item, Mapping)
            ),
            tags=tuple(str(tag) for tag in payload.get("tags", []) or []),
            metadata=dict(payload.get("metadata") or {}),
            created_at=str(payload.get("created_at", "")),
        )

    def search_text(self) -> str:
        parts = [self.goal, self.outcome, " ".join(self.tags)]
        parts.extend(step.search_text() for step in self.steps)
        parts.extend(str(value) for value in self.metadata.values())
        return " ".join(parts)


@dataclass(frozen=True)
class Fact:
    """A short durable note."""

    fact_id: str
    text: str
    tags: Tuple[str, ...] = ()
    source_episode: Optional[str] = None
    created_at: str = field(default_factory=_utc_now)
    score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fact_id": self.fact_id,
            "text": self.text,
            "tags": list(self.tags),
            "source_episode": self.source_episode,
            "created_at": self.created_at,
        }


_REDACTED = "***"
_TYPE_TEXT = "android_type_text"


def _scrub(value: Any, typed: Sequence[str]) -> Any:
    if isinstance(value, str):
        for text in typed:
            value = value.replace(text, _REDACTED)
        return value
    if isinstance(value, Mapping):
        return {key: _scrub(item, typed) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(item, typed) for item in value]
    return value


def redact_typed_text(
    steps: Sequence[MemoryStep], typed: Sequence[str] = ()
) -> Tuple[MemoryStep, ...]:
    """Remove what ``android_type_text`` typed, plus the strings in *typed*.

    The typed argument becomes ``"***"``. Typed text of three characters or
    more is also removed from the other arguments and summaries, because a later
    screen can show it again. An empty text only clears a field and stays.
    """
    found = set(typed)
    for step in steps:
        if step.tool == _TYPE_TEXT and isinstance(step.arguments.get("text"), str):
            found.add(step.arguments["text"])
    known = sorted((text for text in found if len(text) >= 3 and text != _REDACTED), key=len)[::-1]
    clean = []
    for step in steps:
        arguments = _scrub(step.arguments, known)
        if step.tool == _TYPE_TEXT and arguments.get("text"):
            arguments["text"] = _REDACTED
        clean.append(replace(step, arguments=arguments, summary=_scrub(step.summary, known)))
    return tuple(clean)


class AgentMemory:
    """SQLite-backed episodic and factual memory."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_MEMORY_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection: Optional[sqlite3.Connection] = sqlite3.connect(
            str(self.path), check_same_thread=False, isolation_level=None
        )
        self._connection.row_factory = sqlite3.Row
        with self._lock:
            self._connection.execute("PRAGMA journal_mode=WAL")
            self._connection.execute("PRAGMA foreign_keys=ON")
            self._initialize()

    def _initialize(self) -> None:
        connection = self._require_connection()
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS episodes (
                episode_id TEXT PRIMARY KEY,
                goal TEXT NOT NULL,
                outcome TEXT NOT NULL,
                tags TEXT NOT NULL,
                metadata TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS steps (
                episode_id TEXT NOT NULL,
                idx INTEGER NOT NULL,
                tool TEXT NOT NULL,
                arguments TEXT NOT NULL,
                status TEXT,
                is_error INTEGER NOT NULL,
                summary TEXT NOT NULL,
                PRIMARY KEY (episode_id, idx),
                FOREIGN KEY (episode_id) REFERENCES episodes(episode_id) ON DELETE CASCADE
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS facts (
                fact_id TEXT PRIMARY KEY,
                text TEXT NOT NULL,
                tags TEXT NOT NULL,
                source_episode TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(MEMORY_SCHEMA_VERSION),),
        )
        self._drop_saved_typed_text()

    def _drop_saved_typed_text(self) -> None:
        """Clean episodes of older versions, which kept what was typed."""
        connection = self._require_connection()
        connection.execute("PRAGMA secure_delete=ON")
        rows = connection.execute(
            "SELECT episode_id, arguments FROM steps WHERE tool = ?", (_TYPE_TEXT,)
        ).fetchall()
        episodes = {
            row["episode_id"]
            for row in rows
            if isinstance(arguments := _loads(row["arguments"], {}), dict)
            and arguments.get("text") not in (None, "", _REDACTED)
        }
        if not episodes:
            return
        connection.execute("BEGIN")
        try:
            for episode_id in episodes:
                steps = redact_typed_text(self._steps(episode_id))
                connection.executemany(
                    "UPDATE steps SET arguments = ?, summary = ? WHERE episode_id = ? AND idx = ?",
                    [
                        (_dumps(step.arguments), step.summary, episode_id, index)
                        for index, step in enumerate(steps)
                    ],
                )
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def __enter__(self) -> AgentMemory:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise DroidPathMemoryError("memory is closed")
        return self._connection

    # ------------------------------------------------------------------ episodes

    def record_episode(
        self,
        goal: str,
        outcome: str,
        steps: Sequence[MemoryStep] = (),
        *,
        tags: Sequence[str] = (),
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> Episode:
        """Store an episode. Typed text is not kept, see :func:`redact_typed_text`."""
        goal = goal.strip()
        if not goal:
            raise DroidPathMemoryError("episode goal must not be empty")
        if not outcome.strip():
            raise DroidPathMemoryError("episode outcome must not be empty")
        episode = Episode(
            episode_id=str(uuid.uuid4()),
            goal=goal,
            outcome=outcome.strip(),
            steps=redact_typed_text(steps),
            tags=tuple(tags),
            metadata=dict(metadata or {}),
        )
        with self._lock:
            connection = self._require_connection()
            connection.execute("BEGIN")
            try:
                connection.execute(
                    "INSERT INTO episodes(episode_id, goal, outcome, tags, metadata, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        episode.episode_id,
                        episode.goal,
                        episode.outcome,
                        _dumps(list(episode.tags)),
                        _dumps(episode.metadata),
                        episode.created_at,
                    ),
                )
                for index, step in enumerate(episode.steps):
                    connection.execute(
                        "INSERT INTO steps(episode_id, idx, tool, arguments, status,"
                        " is_error, summary) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            episode.episode_id,
                            index,
                            step.tool,
                            _dumps(step.arguments),
                            step.status,
                            1 if step.is_error else 0,
                            step.summary,
                        ),
                    )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise
        return episode

    def _episode_rows(self, limit: int = 500) -> List[sqlite3.Row]:
        with self._lock:
            return list(
                self._require_connection().execute(
                    "SELECT * FROM episodes ORDER BY created_at DESC LIMIT ?", (limit,)
                )
            )

    def _steps(self, episode_id: str) -> Tuple[MemoryStep, ...]:
        with self._lock:
            step_rows = list(
                self._require_connection().execute(
                    "SELECT * FROM steps WHERE episode_id = ? ORDER BY idx", (episode_id,)
                )
            )
        return tuple(
            MemoryStep(
                tool=step["tool"],
                arguments=_loads(step["arguments"], {}),
                status=step["status"],
                is_error=bool(step["is_error"]),
                summary=step["summary"],
            )
            for step in step_rows
        )

    def _hydrate(self, row: sqlite3.Row) -> Episode:
        return Episode(
            episode_id=row["episode_id"],
            goal=row["goal"],
            outcome=row["outcome"],
            steps=self._steps(row["episode_id"]),
            tags=tuple(_loads(row["tags"], [])),
            metadata=_loads(row["metadata"], {}),
            created_at=row["created_at"],
        )

    def episodes(self, limit: int = 20) -> List[Episode]:
        return [self._hydrate(row) for row in self._episode_rows(limit)]

    def recall(self, query: str, limit: int = 5) -> List[Episode]:
        """Rank episodes by token overlap with *query*."""
        tokens = set(_tokens(query))
        if not tokens:
            return self.episodes(limit)
        scored: List[Episode] = []
        for row in self._episode_rows(self._scan_limit()):
            episode = self._hydrate(row)
            doc = set(_tokens(episode.search_text()))
            if not doc:
                continue
            overlap = len(tokens & doc)
            if overlap == 0:
                continue
            score = overlap / len(tokens) + 0.25 * (overlap / len(doc))
            scored.append(
                Episode(
                    episode_id=episode.episode_id,
                    goal=episode.goal,
                    outcome=episode.outcome,
                    steps=episode.steps,
                    tags=episode.tags,
                    metadata=episode.metadata,
                    created_at=episode.created_at,
                    score=round(score, 4),
                )
            )
        scored.sort(key=lambda item: (item.score, item.created_at), reverse=True)
        return scored[:limit]

    # ------------------------------------------------------------------ facts

    def remember(
        self,
        text: str,
        *,
        tags: Sequence[str] = (),
        source_episode: Optional[str] = None,
    ) -> Fact:
        text = text.strip()
        if not text:
            raise DroidPathMemoryError("fact text must not be empty")
        fact = Fact(
            fact_id=str(uuid.uuid4()),
            text=text,
            tags=tuple(tags),
            source_episode=source_episode,
        )
        with self._lock:
            self._require_connection().execute(
                "INSERT INTO facts(fact_id, text, tags, source_episode, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    fact.fact_id,
                    fact.text,
                    _dumps(list(fact.tags)),
                    fact.source_episode,
                    fact.created_at,
                ),
            )
        return fact

    def recall_facts(self, query: str, limit: int = 5) -> List[Fact]:
        tokens = set(_tokens(query))
        with self._lock:
            rows = list(self._require_connection().execute("SELECT * FROM facts"))
        scored: List[Fact] = []
        for row in rows:
            tags = tuple(_loads(row["tags"], []))
            text = row["text"]
            doc = set(_tokens(text + " " + " ".join(tags)))
            overlap = len(tokens & doc) if tokens else 0
            if tokens and overlap == 0:
                continue
            score = (overlap / len(tokens)) if tokens else 1.0
            scored.append(
                Fact(
                    fact_id=row["fact_id"],
                    text=text,
                    tags=tags,
                    source_episode=row["source_episode"],
                    created_at=row["created_at"],
                    score=round(score, 4),
                )
            )
        scored.sort(key=lambda item: (item.score, item.created_at), reverse=True)
        return scored[:limit]

    # ------------------------------------------------------------------ maintenance

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            connection = self._require_connection()
            episode_count = connection.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
            step_count = connection.execute("SELECT COUNT(*) FROM steps").fetchone()[0]
            fact_count = connection.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
        return {
            "path": str(self.path),
            "episodes": int(episode_count),
            "steps": int(step_count),
            "facts": int(fact_count),
            "schema_version": MEMORY_SCHEMA_VERSION,
        }

    def _scan_limit(self) -> int:
        """Cap scan size so recall stays fast on large memories."""
        return 2000

    def prune(self, keep_episodes: int = 200) -> int:
        """Delete the oldest episodes beyond *keep_episodes*; return the count."""
        if keep_episodes < 0:
            raise DroidPathMemoryError("keep_episodes must be >= 0")
        with self._lock:
            connection = self._require_connection()
            rows = list(
                connection.execute(
                    "SELECT episode_id FROM episodes ORDER BY created_at DESC LIMIT -1 OFFSET ?",
                    (keep_episodes,),
                )
            )
            for row in rows:
                connection.execute("DELETE FROM episodes WHERE episode_id = ?", (row[0],))
        return len(rows)

    def export_jsonl(self, path: Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines: List[str] = []
        for episode in self.episodes(limit=100_000):
            lines.append(json.dumps({"type": "episode", **episode.to_dict()}, sort_keys=True))
        for fact in self._all_facts():
            lines.append(json.dumps({"type": "fact", **fact.to_dict()}, sort_keys=True))
        target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return target

    def _all_facts(self) -> List[Fact]:
        with self._lock:
            rows = list(self._require_connection().execute("SELECT * FROM facts"))
        return [
            Fact(
                fact_id=row["fact_id"],
                text=row["text"],
                tags=tuple(_loads(row["tags"], [])),
                source_episode=row["source_episode"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def import_jsonl(self, path: Path) -> Tuple[int, int]:
        """Import episodes and facts; return ``(episodes, facts)`` counts."""
        episodes = 0
        facts = 0
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except ValueError:
                continue
            if not isinstance(payload, dict):
                continue
            if payload.get("type") == "episode":
                episode = Episode.from_dict(payload)
                if not episode.episode_id:
                    continue
                self.record_episode(
                    episode.goal,
                    episode.outcome,
                    episode.steps,
                    tags=episode.tags,
                    metadata=episode.metadata,
                )
                episodes += 1
            elif payload.get("type") == "fact":
                text = str(payload.get("text", "")).strip()
                if not text:
                    continue
                self.remember(
                    text,
                    tags=payload.get("tags") or [],
                    source_episode=payload.get("source_episode"),
                )
                facts += 1
        return episodes, facts
