"""Synthetic manual-lighting policy boundaries, separate from retained incidents."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest

from custom_components.predictive_controls.const import DISPATCH_UPDATE
from custom_components.predictive_controls.manual_off import ManualOff, _timestamp
from custom_components.predictive_controls.model import (
    PredictiveMap,
    PredictiveMapError,
)
from custom_components.predictive_controls.zone_model.persistence import (
    target_map_fingerprint,
)
from tests.runtime_replay import RuntimeReplay, RuntimeScenario
from tests.test_visitors_mode import RecordingStore

NOW = datetime(2026, 11, 7, tzinfo=UTC)
PRESS = {"event_type": "KeyPressed", "value": 0}


def at(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


def raw_map(source: object = "event.off") -> dict[str, Any]:
    return {
        "zones": {
            "hall": {"role": "transition_gate", "occupancy_behavior": "transient"},
            "room": {
                "role": "room_occupancy", "occupancy_behavior": "sticky",
                "manual_off_entity": source,
            },
        },
        "nodes": {
            "hall": {
                "role": "transition_gate", "zone": "hall",
                "entities": {"motion": "binary_sensor.hall"},
                "adjacent": ["room"],
            },
            "room": {
                "role": "room_occupancy", "zone": "room",
                "entities": {
                    "mmwave": "binary_sensor.room", "presence": "binary_sensor.alias",
                },
                "adjacent": ["hall"],
            },
            "second": {
                "role": "room_occupancy", "zone": "room",
                "entities": {"mmwave": "binary_sensor.second"}, "adjacent": [],
            },
            "press": {
                "role": "room_occupancy", "zone": "room",
                "entities": {"interaction": "event.press"}, "adjacent": [],
            },
        },
    }


def mapping(source: object = "event.off") -> PredictiveMap:
    return PredictiveMap.from_mapping(raw_map(source))


def acquired(scenario: RuntimeScenario) -> RuntimeReplay:
    replay = scenario.create(mapping(), 2, initial_states={})
    replay.send("binary_sensor.hall", "on", at(.1))
    replay.send("binary_sensor.room", "on", at(1))
    assert replay.view().active("room")
    return replay


def command(
    replay: RuntimeReplay, seconds: float = 2, receipt: float | None = None,
) -> None:
    replay.send("event.off", at(seconds).isoformat(), at(seconds), attributes=PRESS,
                processing_at=at(seconds if receipt is None else receipt))


def wire(manual: ManualOff) -> dict[str, Any]:
    data = manual.store_data()
    assert data is not None
    return cast(dict[str, Any], deepcopy(data))


@pytest.mark.parametrize("seconds,expected", ((4.999, False), (5, True), (5.001, True)))
def test_public_minimum_boundary_requires_real_fresh_generation(
    seconds: float, expected: bool,
) -> None:
    with RuntimeScenario(at(0)) as scenario:
        from custom_components.predictive_controls.binary_sensor import HomeActiveSensor

        replay = acquired(scenario)
        engine = replay.runtime.confidence._engine
        assert engine is not None
        before = engine.snapshot
        command(replay)
        assert engine.snapshot == before
        assert not replay.view().active("room")
        assert not HomeActiveSensor(replay.runtime, "test").is_on
        state = replay.runtime.manual_off.state_for_zone("room")
        assert state is not None and state.recovery_after == at(5)
        replay.send("binary_sensor.second", "on", at(seconds))
        assert replay.view().active("room") is expected
        assert HomeActiveSensor(replay.runtime, "test").is_on is expected
        assert replay.runtime.confidence.policy_states["room"].active


def test_delayed_command_and_aliases_do_not_shorten_off_or_recover() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = acquired(scenario)
        command(replay, receipt=10)
        state = replay.runtime.manual_off.state_for_zone("room")
        assert state is not None and state.recovery_after == at(13)
        replay.send("binary_sensor.room", "on", at(13))
        replay.send("binary_sensor.alias", "on", at(14))
        replay.send("event.press", at(15).isoformat(), at(15), attributes=PRESS)
        replay.advance(at(20))
        assert not replay.view().active("room")
        replay.send("binary_sensor.second", "on", at(21))
        assert replay.view().active("room")
        command(replay, seconds=2, receipt=22)
        assert replay.view().active("room"), (
            "Duplicate after recovery must stay deduplicated"
        )


def test_new_already_off_command_gets_its_own_successful_publication() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = acquired(scenario)
        command(replay)
        command(replay, seconds=3)
        state = replay.runtime.manual_off.state_for_zone("room")
        assert state is not None and state.command_at == at(3)
        assert state.recovery_after == at(6)
        assert len(replay.edges_for("room")) == 2
        assert len(replay.writes_for("room")) >= 3
        replay.send("binary_sensor.second", "on", at(5))
        assert not replay.view().active("room")


def test_restored_null_deadline_is_published_after_entity_attachment() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = acquired(scenario)
        replay.advance(at(2))
        assert replay.runtime.manual_off.accept(
            "event.off", at(2).isoformat(), PRESS, at(2),
        )
        saved = wire(replay.runtime.manual_off)
        assert replay.runtime.manual_off.restore(saved, at(2))
        asyncio.run(replay.entities["room"].async_added_to_hass())
        state = replay.runtime.manual_off.state_for_zone("room")
        assert state is not None and state.recovery_after == at(5)
        assert not replay.view().active("room")


def test_independent_manual_restore_rejection_and_save_retry(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = acquired(scenario)
        command(replay)
        saved = replay.checkpoint()
        state = replay.runtime.manual_off.state_for_zone("room")
        assert state is not None
        assert not replay.runtime.restore_stored_state(
            {"manual_off": saved["manual_off"]}, at(2),
        )
        assert replay.runtime.manual_off.state_for_zone("room") == state
        bad = cast(dict[str, Any], deepcopy(saved))
        bad["manual_off"]["zones"]["room"]["suppressed"] = 1
        assert replay.runtime.restore_stored_state(bad, at(2))
        assert replay.runtime.manual_off.store_data() is None
        assert "Rejected stored manual OFF state" in caplog.text
        assert replay.runtime.restore_stored_state(saved, at(2))
        assert replay.runtime.manual_off.state_for_zone("room") == state
        store = RecordingStore()
        replay.runtime._transition_store = store
        store.fail = True
        with pytest.raises(OSError, match="save failed"):
            asyncio.run(replay.runtime.async_save_transition_counts())
        assert replay.runtime.manual_off.state_for_zone("room") == state
        store.fail = False
        asyncio.run(replay.runtime.async_save_transition_counts())
        assert store.saved[-1]["manual_off"] == saved["manual_off"]


def test_default_manual_fields_are_absent_from_public_attributes_and_wire() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(mapping(None), 2, initial_states={})
        assert "manual_off" not in replay.checkpoint()
        assert "manual_off_at" not in replay.entities["room"].extra_state_attributes
        assert "manual_off_suppressed" not in (
            replay.entities["room"].extra_state_attributes
        )


def test_write_failure_retries_without_inference_change_or_deadline_renewal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = acquired(scenario)
        entity = replay.entities["room"]
        original = entity.async_write_ha_state

        def fail() -> None:
            raise RuntimeError("OFF write failed")

        monkeypatch.setattr(entity, "async_write_ha_state", fail)
        with pytest.raises(RuntimeError, match="OFF write failed"):
            command(replay)
        state = replay.runtime.manual_off.state_for_zone("room")
        assert state is not None and state.suppressed and state.recovery_after is None
        assert replay.view().active("room")
        monkeypatch.setattr(entity, "async_write_ha_state", original)
        replay.advance(at(5))
        assert not replay.view().active("room")
        state = replay.runtime.manual_off.state_for_zone("room")
        assert state is not None and state.recovery_after == at(8)
        replay.runtime._publish_update()
        assert replay.runtime.manual_off.state_for_zone("room") == state
        replay.send("binary_sensor.second", "on", at(8))
        assert replay.view().active("room")


def test_committed_recovery_survives_subscriber_failure_without_second_motion() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = acquired(scenario)
        command(replay)

        def fail_after_commit() -> None:
            current = next(row for row in replay.runtime.confidence.episode_states
                           if row.node_id == "second")
            if current.started_at == at(8):
                raise RuntimeError("Other subscriber failed")

        listeners = replay.hass.dispatchers[DISPATCH_UPDATE]
        listeners.insert(0, fail_after_commit)
        with pytest.raises(RuntimeError, match="Other subscriber failed"):
            replay.send("binary_sensor.second", "on", at(8))
        state = replay.runtime.manual_off.state_for_zone("room")
        assert state is not None and not state.suppressed
        assert not replay.view().active("room")
        listeners.remove(fail_after_commit)
        replay.runtime._publish_update()
        assert replay.view().active("room")


def test_visitors_hold_and_count_are_independent_of_manual_suppression() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = acquired(scenario)
        asyncio.run(replay.runtime.async_set_visitors_mode(True))
        command(replay)
        assert "room" in replay.runtime.visitors.held_zones
        replay.send("sensor.replay_people", "0", at(3))
        assert not replay.view().active("room")
        assert not replay.runtime.confidence.policy_states["room"].active
        replay.send("binary_sensor.second", "on", at(8))
        assert replay.view().active("room")
        assert not replay.runtime.confidence.policy_states["room"].active


@pytest.mark.parametrize("published", (False, True))
def test_matching_restore_preserves_absolute_deadline_and_command_frontier(
    published: bool,
) -> None:
    manual = ManualOff(mapping())
    assert manual.accept("event.off", at(2).isoformat(), PRESS, at(2))
    if published:
        assert manual.acknowledge("room", at(2), at(3))
    saved = wire(manual)
    restored = ManualOff(mapping())
    assert restored.restore(saved, at(10))
    assert restored.store_data() == saved
    assert not restored.accept("event.off", at(2).isoformat(), PRESS, at(10))
    if not published:
        assert not restored.recover("room", at(10), fresh=True)
        assert restored.acknowledge("room", at(2), at(10))
        assert not restored.recover("room", at(12.999), fresh=True)
    assert restored.recover("room", at(20), fresh=True)
    assert not restored.accept("event.off", at(2).isoformat(), PRESS, at(20))
    assert not restored.acknowledge("room", at(2), at(21))
    assert not restored.recover("room", at(22), fresh=True)
    assert restored.restore(restored.store_data(), at(22))


def test_default_absence_source_pruning_and_fingerprint_independence() -> None:
    assert target_map_fingerprint(mapping()) == target_map_fingerprint(mapping(None))
    manual = ManualOff(mapping())
    assert manual.store_data() is None
    assert manual.restore(None, at(0))
    assert not manual.accept("event.other", at(1).isoformat(), PRESS, at(1))
    assert not manual.acknowledge("room", at(1), at(1))
    assert not manual.recover("room", at(1), fresh=True)
    assert manual.accept("event.off", at(2).isoformat(), PRESS, at(2))
    assert manual.accept("event.off", at(3).isoformat(), PRESS, at(3))
    assert not manual.acknowledge("room", at(2), at(3))
    assert not manual.acknowledge("room", at(3), at(2))
    assert manual.acknowledge("room", at(3), at(3))
    assert not manual.acknowledge("room", at(3), at(4))
    assert not manual.recover("room", at(3), fresh=True)
    assert not manual.recover("room", at(8), fresh=False)
    saved = wire(manual)
    for source in (None, "event.replacement"):
        replacement = ManualOff(mapping(source))
        assert replacement.restore(saved, at(10))
        assert replacement.store_data() is None


@pytest.mark.parametrize("value", (
    3, "unknown", "2026-11-07", "2026-11-07T00:00:00+01:00",
))
def test_invalid_occurrence_is_not_coerced(value: object) -> None:
    with pytest.raises(ValueError):
        _timestamp(value)


@pytest.mark.parametrize("level,attributes", (
    ("unknown", PRESS), (at(3).isoformat(), PRESS),
    (at(1).isoformat(), None), (at(1).isoformat(), {}),
    (at(1).isoformat(), {"event_type": "KeyHeldDown"}),
))
def test_invalid_or_future_command_cannot_suppress(
    level: str, attributes: object,
) -> None:
    manual = ManualOff(mapping())
    assert not manual.accept("event.off", level, attributes, at(2))
    assert manual.store_data() is None


@pytest.mark.parametrize("source", (
    "", "light.room", "event.", "event.Bad", " event.off", 1, True, {}, [],
))
def test_configuration_requires_event_identity(source: object) -> None:
    with pytest.raises(PredictiveMapError, match="manual_off_entity"):
        mapping(source)


@pytest.mark.parametrize("conflict", (
    "duplicate", "different_zone", "state_binding", "unmapped_zone",
))
def test_configuration_requires_unique_zone_owned_off_source(conflict: str) -> None:
    raw = raw_map("event.press")
    if conflict == "duplicate":
        raw["zones"]["hall"]["manual_off_entity"] = "event.off"
        raw["zones"]["room"]["manual_off_entity"] = "event.off"
    elif conflict == "different_zone":
        raw["nodes"]["press"]["zone"] = "hall"
    elif conflict == "state_binding":
        raw["nodes"]["press"]["entities"] = {"motion": "event.press"}
    else:
        raw["zones"]["absent"] = {
            "role": "room_occupancy", "occupancy_behavior": "sticky",
            "manual_off_entity": "event.absent",
        }
    message = {
        "duplicate": "Manual OFF source must be unique",
        "different_zone": "Manual OFF source must belong",
        "state_binding": "Manual OFF source must belong",
        "unmapped_zone": "Manual OFF zone must have a physical node",
    }[conflict]
    with pytest.raises(PredictiveMapError, match=message):
        PredictiveMap.from_mapping(raw)


@pytest.mark.parametrize("mutation", (
    "version", "boolean_version", "envelope", "zones", "zone_id", "row",
    "row_keys", "command_type", "future_command", "naive_deadline", "early_deadline",
    "future_deadline", "suppression_type", "released_null", "released_future",
    "source_type",
))
def test_malformed_restore_resets_atomically(mutation: str) -> None:
    manual = ManualOff(mapping())
    manual.accept("event.off", at(2).isoformat(), PRESS, at(2))
    manual.acknowledge("room", at(2), at(2))
    raw = wire(manual)
    row = raw["zones"]["room"]
    if mutation == "version":
        raw["version"] = 2
    elif mutation == "boolean_version":
        raw["version"] = True
    elif mutation == "envelope":
        raw["extra"] = None
    elif mutation == "zones":
        raw["zones"] = []
    elif mutation == "zone_id":
        raw["zones"] = {1: row}
    elif mutation == "row":
        raw["zones"]["room"] = []
    elif mutation == "row_keys":
        del row["command_at"]
    elif mutation == "command_type":
        row["command_at"] = 3
    elif mutation == "future_command":
        row["command_at"] = at(8).isoformat()
    elif mutation == "naive_deadline":
        row["recovery_after"] = "2026-11-07T00:00:05"
    elif mutation == "early_deadline":
        row["recovery_after"] = at(4.999).isoformat()
    elif mutation == "future_deadline":
        row["recovery_after"] = at(8.001).isoformat()
    elif mutation == "suppression_type":
        row["suppressed"] = 1
    elif mutation == "released_null":
        row.update(suppressed=False, recovery_after=None)
    elif mutation == "released_future":
        row.update(suppressed=False, recovery_after=at(6).isoformat())
    else:
        row["entity_id"] = None
    assert not manual.restore(raw, at(5))
    assert manual.store_data() is None
