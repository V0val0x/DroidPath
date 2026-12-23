"""Agent memory tests: episodes, recall, facts, persistence, and export."""

from __future__ import annotations

from pathlib import Path

import pytest

from droidpath import AgentMemory, DroidPathMemoryError, MemoryStep


def _steps() -> list[MemoryStep]:
    return [
        MemoryStep(
            "android_navigate_to_node",
            {"target": "Display and touch"},
            status="arrived",
            summary="opened display settings",
        ),
        MemoryStep(
            "android_tap_element",
            {"text": "Night Light"},
            status=None,
            summary="tapped night light",
        ),
    ]


def test_record_and_read_episodes(tmp_path: Path) -> None:
    memory = AgentMemory(tmp_path / "memory.db")
    try:
        episode = memory.record_episode(
            "open night light",
            "success",
            _steps(),
            tags=("settings", "display"),
            metadata={"device": "pixel"},
        )
        assert episode.episode_id
        stored = memory.episodes()
        assert len(stored) == 1
        assert stored[0].goal == "open night light"
        assert stored[0].steps[0].tool == "android_navigate_to_node"
        assert stored[0].steps[0].arguments == {"target": "Display and touch"}
        assert stored[0].tags == ("settings", "display")
        assert stored[0].metadata == {"device": "pixel"}
        stats = memory.stats()
        assert stats["episodes"] == 1
        assert stats["steps"] == 2
    finally:
        memory.close()


def test_recall_ranks_relevant_episode_first(tmp_path: Path) -> None:
    memory = AgentMemory(tmp_path / "memory.db")
    try:
        memory.record_episode("open battery saver", "success", tags=("battery",))
        memory.record_episode("open night light", "success", tags=("display", "night"))
        memory.record_episode("send a telegram message", "success", tags=("telegram",))
        ranked = memory.recall("night light display")
        assert ranked
        assert ranked[0].goal == "open night light"
        assert ranked[0].score > 0
        assert all("telegram" not in item.goal for item in ranked)
    finally:
        memory.close()


def test_facts_round_trip_and_recall(tmp_path: Path) -> None:
    memory = AgentMemory(tmp_path / "memory.db")
    try:
        fact = memory.remember(
            "Night Light lives under Display and touch on Android 17",
            tags=("display", "android17"),
        )
        assert fact.fact_id
        recalled = memory.recall_facts("display night light")
        assert recalled
        assert recalled[0].text.startswith("Night Light lives")
        assert memory.recall_facts("unrelated-query") == []
    finally:
        memory.close()


def test_memory_persists_across_reopen(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    first = AgentMemory(path)
    first.record_episode("persisted goal", "success")
    first.remember("persisted fact")
    first.close()

    second = AgentMemory(path)
    try:
        assert [item.goal for item in second.episodes()] == ["persisted goal"]
        assert [item.text for item in second.recall_facts("persisted")] == ["persisted fact"]
    finally:
        second.close()


def test_prune_keeps_newest(tmp_path: Path) -> None:
    memory = AgentMemory(tmp_path / "memory.db")
    try:
        for index in range(5):
            memory.record_episode(f"goal {index}", "success")
        removed = memory.prune(keep_episodes=2)
        assert removed == 3
        remaining = memory.episodes()
        assert len(remaining) == 2
    finally:
        memory.close()


def test_export_and_import(tmp_path: Path) -> None:
    source = AgentMemory(tmp_path / "source.db")
    try:
        source.record_episode("exported goal", "success", _steps(), tags=("tag",))
        source.remember("exported fact", tags=("fact",))
        exported = source.export_jsonl(tmp_path / "memory.jsonl")
    finally:
        source.close()

    target = AgentMemory(tmp_path / "target.db")
    try:
        counts = target.import_jsonl(exported)
        assert counts == (1, 1)
        assert [item.goal for item in target.episodes()] == ["exported goal"]
        assert [item.text for item in target.recall_facts("exported")] == ["exported fact"]
    finally:
        target.close()


def test_validation_and_closed_memory(tmp_path: Path) -> None:
    memory = AgentMemory(tmp_path / "memory.db")
    with pytest.raises(DroidPathMemoryError):
        memory.record_episode("", "success")
    with pytest.raises(DroidPathMemoryError):
        memory.record_episode("goal", "")
    with pytest.raises(DroidPathMemoryError):
        memory.remember("")
    with pytest.raises(DroidPathMemoryError):
        memory.prune(keep_episodes=-1)
    memory.close()
    with pytest.raises(DroidPathMemoryError, match="closed"):
        memory.episodes()


def _on_disk(directory: Path) -> bytes:
    return b"".join(path.read_bytes() for path in directory.iterdir())


def test_typed_text_is_not_stored(tmp_path: Path) -> None:
    steps = [
        MemoryStep("android_type_text", {"text": "hunter22", "press_enter": True}),
        MemoryStep("android_type_text", {"text": ""}),
        MemoryStep(
            "android_get_ui_tree", {}, summary='500,300 EditText "hunter22" #login [tap,edit]'
        ),
    ]
    memory = AgentMemory(tmp_path / "memory.db")
    episode = memory.record_episode("log in", "success", steps)
    assert episode.steps[0].arguments == {"text": "***", "press_enter": True}
    assert episode.steps[1].arguments == {"text": ""}
    assert memory.episodes()[0].steps == episode.steps
    assert steps[0].arguments["text"] == "hunter22"  # the caller's step is left alone
    memory.export_jsonl(tmp_path / "export.jsonl")
    memory.close()
    assert b"hunter22" not in _on_disk(tmp_path)


def test_typed_text_of_older_versions_is_dropped_on_open(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    with AgentMemory(path) as memory:
        kept = memory.record_episode("open settings", "success", _steps())
        old = memory.record_episode(
            "log in", "success", [MemoryStep("android_type_text"), MemoryStep("android_keyevent")]
        )
        connection = memory._require_connection()
        connection.execute(
            "UPDATE steps SET arguments = ? WHERE episode_id = ? AND idx = 0",
            ('{"text": "hunter22"}', old.episode_id),
        )
        connection.execute(
            "UPDATE steps SET summary = ? WHERE episode_id = ? AND idx = 1",
            ("the field shows hunter22", old.episode_id),
        )
    assert b"hunter22" in _on_disk(tmp_path)
    with AgentMemory(path) as memory:
        by_id = {episode.episode_id: episode for episode in memory.episodes()}
        assert by_id[old.episode_id].steps[0].arguments == {"text": "***"}
        assert by_id[old.episode_id].steps[1].summary == "the field shows ***"
        assert by_id[kept.episode_id].steps == kept.steps
        assert b"hunter22" not in _on_disk(tmp_path)
