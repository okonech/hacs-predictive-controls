"""Synthetic PATH009/010 qualification, separate from frozen incident streams."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest

from custom_components.predictive_controls.model import PredictiveMap
from custom_components.predictive_controls.zone_model import persistence
from custom_components.predictive_controls.zone_model.engine import ZoneModelEngine
from custom_components.predictive_controls.zone_model.persistence import (
    restore_target_state,
    serialize_target_state,
)
from custom_components.predictive_controls.zone_model.types import (
    OccupancyEvidence,
    OccupancyObservation,
    SensorInput,
    ZoneBeliefState,
)
from tests.runtime_replay import ActiveEdge, RuntimeReplay, RuntimeScenario


def at(seconds: float) -> datetime:
    return datetime(2026, 11, 1, tzinfo=UTC) + timedelta(seconds=seconds)


def evidence_map(*, shared_head_zone: bool = False) -> PredictiveMap:
    neighbors = {
        "a": ["b"], "b": ["a", "room", "x"], "room": ["b"],
        "x": ["b", "y"], "y": ["x", "z"], "z": ["y", "w"], "w": ["z"],
        "d": ["e"], "e": ["d", "f"], "f": ["e"],
    }
    return PredictiveMap.from_mapping({"nodes": {
        node: {
            "zone": "outside" if shared_head_zone and node in {"w", "f"} else node,
            "role": "room_occupancy" if node == "room" else "transition_gate",
            "occupancy_behavior": "sticky" if node == "room" else "transient",
            "entities": {
                "mmwave" if node == "room" else "motion": f"binary_sensor.{node}",
            },
            "adjacent": peers,
        } for node, peers in neighbors.items()
    }})


def room_belief(replay: RuntimeReplay) -> ZoneBeliefState:
    return next(state for state in replay.inference_snapshot().belief_states
                if state.zone == "room")


def record(replay: RuntimeReplay) -> OccupancyEvidence:
    result = room_belief(replay).occupancy_evidence
    assert result is not None
    return result


def ambiguous(replay: RuntimeReplay) -> None:
    for seconds, node in enumerate(("a", "b", "room", "x", "y", "z")):
        replay.send(f"binary_sensor.{node}", "on", at(seconds))
    replay.send("binary_sensor.w", "on", at(5.5))
    replay.send("binary_sensor.room", "off", at(6))
    replay.advance(at(16))
    assert replay.view().active("room")
    assert not room_belief(replay).physical_hold


@pytest.mark.parametrize("count", (1, 2))
@pytest.mark.parametrize("restart", (False, True))
@pytest.mark.parametrize("shared_head_zone", (False, True))
def test_count_complete_public_release_and_committed_restore(
    count: int, restart: bool, shared_head_zone: bool,
) -> None:
    mapping = evidence_map(shared_head_zone=shared_head_zone)
    with RuntimeScenario(at(0)) as scenario:
        live = scenario.create(mapping, count)
        ambiguous(live)
        if count == 2:
            assert record(live).resolved_at is None
            assert all(
                visit.node_id != "room"
                for path in live.inference_snapshot().selected_paths
                if path is not None for visit in path.occurrences
            )
            if restart:
                restored = scenario.create(mapping, count)
                restored.restore(live.checkpoint())
                assert restored.inference_snapshot() == live.inference_snapshot()
                live = restored
            for seconds, node in ((20, "d"), (21, "e"), (22, "f")):
                live.send(f"binary_sensor.{node}", "on", at(seconds))
            assert record(live).resolved_at == at(22)
            if shared_head_zone:
                assert {path.endpoint.zone
                        for path in live.inference_snapshot().selected_paths
                        if path is not None} == {"outside"}
        else:
            assert record(live).resolved_at == at(5)
        assert record(live).resolution_kind == "count_complete"
        saved = live.checkpoint()
        if restart:
            restored = scenario.create(mapping, count)
            restored.restore(saved)
            assert restored.inference_snapshot() == live.inference_snapshot()
            live = restored
        live.send("binary_sensor.w", "unknown", at(23))
        live.send("binary_sensor.f", "unknown", at(24))
        assert record(live).resolution_kind == "count_complete"
        live.advance(at(142))
        assert live.view().active("room")
        live.advance(at(1000))
        assert not live.view().active("room")
        edges = live.edges_for("room")
        assert sum(not edge.active for edge in edges) == 1
        assert edges[-1].at > at(142)


@pytest.mark.parametrize("failure", ("unlocated", "unknown", "provisional"))
def test_incomplete_or_untrusted_outside_proof_retains(failure: str) -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        ambiguous(replay)
        if failure == "unknown":
            replay.send("binary_sensor.w", "unknown", at(17))
        if failure == "provisional":
            for seconds, node in ((20, "d"), (21, "e")):
                replay.send(f"binary_sensor.{node}", "on", at(seconds))
        elif failure != "unlocated":
            for seconds, node in ((20, "d"), (21, "e"), (22, "f")):
                replay.send(f"binary_sensor.{node}", "on", at(seconds))
        replay.advance(at(2000))
        assert record(replay).resolved_at is None
        assert replay.edges_for("room") == (ActiveEdge(at(2), "room", True),)
        restored = scenario.create(evidence_map(), 2)
        restored.restore(replay.checkpoint())
        assert restored.inference_snapshot() == replay.inference_snapshot()


def test_settled_outside_path_releases_without_live_head() -> None:
    """A settled occupant's confirmed path still places its slot outside."""

    steps = ((1020, "d", "on"), (1021, "e", "on"), (1022, "f", "on"))
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        ambiguous(replay)
        replay.send("binary_sensor.w", "off", at(17))
        for seconds, node, state in steps:
            replay.send(f"binary_sensor.{node}", state, at(seconds))
        paths = tuple(p for p in replay.inference_snapshot().selected_paths if p)
        assert len(paths) == 2 and all(
            p.track_confidence == "confirmed" and p.endpoint.zone != "room"
            for p in paths
        )
        assert record(replay).resolution_kind == "count_complete"
        assert record(replay).resolved_at == at(steps[-1][0])
        replay.advance(at(4000))
        assert not replay.view().active("room")
        assert [edge.active for edge in replay.edges_for("room")] == [True, False]


def test_established_resolution_is_not_restorable_under_strict_only_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Version 1 never produced established-proof resolutions; reject its root."""

    mapping = evidence_map()
    fingerprint = persistence._target_map_fingerprint_payload(mapping)
    assert fingerprint["occupancy_evidence_version"] == 4
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(mapping, 2)
        ambiguous(replay)
        replay.send("binary_sensor.w", "off", at(17))
        for seconds, node in ((1020, "d"), (1021, "e"), (1022, "f")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        assert record(replay).resolution_kind == "count_complete"
        engine = replay.runtime.confidence._engine
        assert engine is not None
        payload = serialize_target_state(mapping, engine)
    restored = restore_target_state(mapping, deepcopy(payload), at(1022))
    assert restored.snapshot == engine.snapshot

    def forbidden(_value: object) -> None:
        raise AssertionError("Stale-version inference reached the snapshot decoder")

    monkeypatch.setattr(persistence, "_decode_snapshot", forbidden)
    for stale_version in (1, 3):
        stale_payload = deepcopy(payload)
        stale_fp = dict(fingerprint, occupancy_evidence_version=stale_version)
        stale_payload["map_fingerprint"] = persistence._fingerprint(stale_fp)
        with pytest.raises(ValueError, match="fingerprint"):
            restore_target_state(mapping, stale_payload, at(1022))


@pytest.mark.parametrize("count", (0, 1, 2))
@pytest.mark.parametrize("withdrawal", (
    "none", "resolved", "generation", "occurrence", "off", "unknown", "unqualified",
))
def test_qualified_residency_uses_exact_evidence_not_retired_history(
    count: int, withdrawal: str,
) -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        for seconds, node in enumerate(("a", "b", "room", "x", "y", "z", "w")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        replay.advance(at(1000))
        engine = replay.runtime.confidence._engine
        assert engine is not None
        snapshot = engine.snapshot
        belief = next(row for row in snapshot.belief_states if row.zone == "room")
        evidence = belief.occupancy_evidence
        assert evidence is not None and evidence.resolved_at is None
        assert "room" not in engine._selected_paths.covered_nodes
        if withdrawal == "resolved":
            evidence = replace(
                evidence, resolved_at=at(1000), resolution_kind="direct_departure",
            )
        elif withdrawal == "generation":
            evidence = replace(evidence, latest=OccupancyObservation(
                "room", f"room:2:{at(3).isoformat()}", "positive", at(3),
            ))
        elif withdrawal == "unqualified":
            evidence = replace(evidence, admission_probability=0.01)
        beliefs = tuple(
            replace(row, occupancy_evidence=evidence) if row.zone == "room" else row
            for row in snapshot.belief_states
        )
        states = tuple(
            replace(row, alias_states=(("binary_sensor.room", withdrawal),))
            if row.node_id == "room" and withdrawal in {"off", "unknown"}
            else replace(row, started_at=at(3))
            if row.node_id == "room" and withdrawal == "occurrence" else row
            for row in snapshot.episode_states
        )
        assert engine._qualified_resident_nodes(
            states, beliefs=beliefs, count=count,
        ) == (frozenset({"room"}) if count and withdrawal == "none" else frozenset())
        with pytest.raises(ValueError, match="aggregate/coverage"):
            ZoneModelEngine.restore(evidence_map(), replace(
                snapshot, path_health=tuple(
                    replace(row, unsupported_started_at=at(1000))
                    if row.node_id == "room" else row
                    for row in snapshot.path_health
                ),
            ), (), at(1000))


def test_slot_older_than_latest_room_detection_never_proves_absence() -> None:
    """Only paths refreshed after the latest room detection count as outside."""

    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        ambiguous(replay)
        for seconds, node in ((20, "d"), (21, "e"), (22, "f")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        assert record(replay).resolution_kind == "count_complete"
        replay.send("binary_sensor.room", "on", at(30))
        replay.send("binary_sensor.room", "off", at(31))
        assert record(replay).resolved_at is None
        replay.send("binary_sensor.f", "off", at(32))
        replay.send("binary_sensor.e", "off", at(33))
        replay.send("binary_sensor.e", "on", at(40))
        assert record(replay).resolved_at is None
        replay.advance(at(4000))
        assert replay.view().active("room")


def test_direct_departure_uses_latest_not_earlier_source() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        for seconds, node in enumerate(("a", "b", "room")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        replay.send("binary_sensor.room", "off", at(3))
        replay.advance(at(13))
        assert record(replay).resolved_at is None
        replay.send("binary_sensor.b", "off", at(14))
        replay.advance(at(19))
        replay.send("binary_sensor.b", "on", at(20))
        assert record(replay).resolution_kind == "direct_departure"
        assert record(replay).resolved_at == at(20)
        replay.advance(at(1000))
        assert not replay.view().active("room")


def test_count_changes_do_not_resolve_and_zero_clears() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        ambiguous(replay)
        original = record(replay)
        replay.send("sensor.replay_people", "1", at(20))
        assert record(replay) == original
        replay.send("sensor.replay_people", "2", at(21))
        assert record(replay) == original
        replay.send("sensor.replay_people", "0", at(22))
        assert room_belief(replay).occupancy_evidence is None
        assert not replay.view().active("room")
        replay.send("sensor.replay_people", "2", at(23))
        assert room_belief(replay).occupancy_evidence is None
        assert not replay.view().active("room")


def test_restore_rejects_reused_generation_at_different_occurrence() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        for seconds, node in enumerate(("a", "b", "room")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        replay.send("binary_sensor.room", "off", at(3))
        replay.advance(at(13))
        replay.send("binary_sensor.room", "on", at(20))
        original = replay.checkpoint()
        restore_target_state(replay.map, original, at(20))
        corrupted = json.loads(json.dumps(original))
        raw = next(item for item in corrupted["snapshot"]["belief_states"]
                   if item["zone"] == "room")["occupancy_evidence"]
        assert raw["admission"]["at"] == at(2).isoformat()
        assert raw["latest"]["at"] == at(20).isoformat()
        raw["latest"]["episode_id"] = f"room:1:{at(20).isoformat()}"
        with pytest.raises(ValueError, match="Occupancy"):
            restore_target_state(replay.map, corrupted, at(20))
        assert replay.checkpoint() == original


def observation(node: str = "room", generation: int = 1,
                seconds: float = 2) -> OccupancyObservation:
    return OccupancyObservation(
        node, f"{node}:{generation}:{at(seconds).isoformat()}", "positive", at(seconds),
    )


@pytest.mark.parametrize(("field", "value"), (
    ("at", None), ("at", at(2).replace(tzinfo=None)),
    ("kind", "interaction"), ("node_id", "other"),
    ("episode_id", "room:1:invalid"),
))
def test_observation_constructor_rejects_malformed_fields(
    field: str, value: object,
) -> None:
    fields: dict[str, object] = {
        "node_id": "room", "episode_id": observation().episode_id,
        "kind": "positive", "at": at(2),
    }
    fields[field] = value
    with pytest.raises(ValueError):
        OccupancyObservation(
            cast(str, fields["node_id"]), cast(str, fields["episode_id"]),
            cast(str, fields["kind"]), cast(datetime, fields["at"]),
        )


@pytest.mark.parametrize(("field", "value"), (
    ("admission", None), ("latest", None),
    ("latest", observation("room", 1, 3)),
    ("admission", observation(generation=2)),
    ("latest", observation("other", 1, 1)),
    ("authorization_reason", "local_interaction"),
    ("admission_probability", True), ("admission_probability", "0.8"),
    ("admission_probability", 0.0), ("admission_probability", 1.0),
    ("admission_probability", float("nan")),
    ("resolved_at", at(3)), ("resolution_kind", "count_complete"),
))
def test_evidence_constructor_rejects_malformed_fields(
    field: str, value: object,
) -> None:
    fields: dict[str, object] = {
        "admission": observation(), "latest": observation(),
        "authorization_reason": "selected_path", "admission_probability": 0.8,
        "resolved_at": None, "resolution_kind": None,
    }
    fields[field] = value
    with pytest.raises(ValueError):
        OccupancyEvidence(
            cast(OccupancyObservation, fields["admission"]),
            cast(OccupancyObservation, fields["latest"]),
            cast(str, fields["authorization_reason"]),
            cast(float, fields["admission_probability"]),
            cast(datetime | None, fields["resolved_at"]),
            cast(str | None, fields["resolution_kind"]),
        )


@pytest.mark.parametrize(("resolution", "kind"), (
    ("not a datetime", "count_complete"),
    (at(3).replace(tzinfo=None), "count_complete"),
    (at(1), "direct_departure"), (at(3), "invented"),
))
def test_resolution_constructor_rejects_malformed_pair(
    resolution: object, kind: str,
) -> None:
    with pytest.raises(ValueError):
        OccupancyEvidence(
            observation(), observation(), "selected_path", 0.8,
            cast(datetime, resolution), kind,
        )


def test_retention_lifetime_and_equal_time_generation_advance() -> None:
    first = observation()
    latest = observation(generation=2)
    evidence = OccupancyEvidence(first, latest, "selected_path", 0.8)
    assert evidence.retains(at(1), first.episode_id)
    assert evidence.retains(at(2), latest.episode_id)
    assert not evidence.retains(at(2), first.episode_id)
    assert not evidence.retains(at(3), latest.episode_id)
    assert not evidence.retains(None, None)
    assert not replace(evidence, resolved_at=at(3),
                       resolution_kind="count_complete").retains(at(1), None)
    belief = ZoneBeliefState("room", "stay_presence", 0.0, at(2), "asserted")
    with pytest.raises(ValueError, match="Occupancy evidence has invalid type"):
        replace(belief, occupancy_evidence=cast(OccupancyEvidence, "invalid"))


@pytest.mark.parametrize("mutation", (
    "inventory_missing", "inventory_duplicate", "field_missing", "record_extra",
    "observation_extra", "admission_unqualified", "wrong_zone", "future_latest",
    "future_resolution",
))
def test_malformed_record_restore_is_atomic(mutation: str) -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        for seconds, node in enumerate(("a", "b", "room")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        original = replay.checkpoint()
        invalid = json.loads(json.dumps(original))
        rows = invalid["snapshot"]["belief_states"]
        raw = next(row for row in rows if row["zone"] == "room")
        occupancy = raw["occupancy_evidence"]
        if mutation == "inventory_missing":
            rows.pop()
        elif mutation == "inventory_duplicate":
            rows[0]["zone"] = rows[1]["zone"]
        elif mutation == "field_missing":
            del raw["occupancy_evidence"]
        elif mutation == "record_extra":
            occupancy["extra"] = True
        elif mutation == "observation_extra":
            occupancy["latest"]["extra"] = True
        elif mutation == "admission_unqualified":
            occupancy["admission_probability"] = 0.1
        elif mutation == "wrong_zone":
            occupancy["admission"] = {
                "node_id": "a", "episode_id": observation("a", 1, 0).episode_id,
                "kind": "positive", "at": at(0).isoformat(),
            }
        elif mutation == "future_latest":
            occupancy["latest"]["at"] = at(3).isoformat()
            occupancy["latest"]["episode_id"] = observation("room", 2, 3).episode_id
        else:
            occupancy["resolved_at"] = at(3).isoformat()
            occupancy["resolution_kind"] = "count_complete"
        incoming = deepcopy(invalid)
        public = (replay.view(), tuple(replay.edges), replay.writes, replay.deliveries)
        with pytest.raises(ValueError):
            restore_target_state(replay.map, invalid, at(2))
        with pytest.raises(AssertionError, match="replay checkpoint"):
            replay.restore(invalid)
        assert invalid == incoming
        assert replay.checkpoint() == original
        assert (replay.view(), tuple(replay.edges), replay.writes,
                replay.deliveries) == public


def test_real_local_support_rearms_without_recreating_movement() -> None:
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 1)
        ambiguous(replay)
        before = record(replay)
        paths = replay.inference_snapshot().selected_paths
        assert before.resolved_at == at(5)
        replay.send("binary_sensor.room", "on", at(20))
        current = record(replay)
        assert current.admission == before.admission
        assert current.latest.at == at(20) and current.resolved_at is None
        assert replay.inference_snapshot().selected_paths == paths
        replay.advance(at(2000))
        assert replay.edges_for("room") == (ActiveEdge(at(2), "room", True),)


def test_count_complete_trust_boundary_and_zero_defense() -> None:
    engine = ZoneModelEngine(evidence_map(), 1, at(0))
    for seconds, node in enumerate(("a", "b", "room", "x", "y", "z", "w")):
        engine.observe(SensorInput(f"binary_sensor.{node}", "on", at(seconds)))
    head = next(state for state in engine.snapshot.episode_states
                if state.node_id == "w")
    assert head.assertion_trust_until is not None
    expiry = head.assertion_trust_until
    assert engine._count_complete_outside("room", at(2), expiry - timedelta(
        microseconds=1,
    ))
    # The room's own sensor is still ON: only the strict live proof applies.
    assert not engine._count_complete_outside("room", at(2), expiry)
    empty = ZoneModelEngine(evidence_map(), 0, at(0))
    assert not empty._count_complete_outside("room", at(0), at(0))


def test_established_proof_ignores_head_trust_once_room_is_quiet() -> None:
    engine = ZoneModelEngine(evidence_map(), 1, at(0))
    for seconds, node in enumerate(("a", "b", "room", "x", "y", "z", "w")):
        engine.observe(SensorInput(f"binary_sensor.{node}", "on", at(seconds)))
    engine.observe(SensorInput("binary_sensor.room", "off", at(7)))
    head = next(state for state in engine.snapshot.episode_states
                if state.node_id == "w")
    assert head.assertion_trust_until is not None
    later = head.assertion_trust_until + timedelta(hours=1)
    engine.advance(later)
    assert engine._count_complete_outside("room", at(2), later)
    assert not engine._count_complete_outside("room", at(6), later)
    # Pacing between two outside nodes keeps the slot outside the room.
    engine.observe(SensorInput("binary_sensor.w", "on", later))
    engine.observe(SensorInput("binary_sensor.z", "off", later + timedelta(seconds=1)))
    pace = later + timedelta(seconds=60)
    engine.observe(SensorInput("binary_sensor.z", "on", pace))
    path = engine._selected_paths.paths[0]
    assert path is not None and path.track_confidence == "confirmed"
    assert [visit.node_id for visit in path.route[-3:]] == ["z", "w", "z"]
    assert engine._count_complete_outside("room", at(2), pace)
    # A fresh room detection blocks the proof until the room is quiet again.
    engine.observe(SensorInput("binary_sensor.room", "on", pace))
    assert not engine._count_complete_outside("room", at(2), pace)


def test_settled_stay_nodes_boundaries_and_multi_sensor_zone_suppression() -> None:
    """Only quiet (clear) stay nodes with unresolved qualified evidence qualify."""

    multi_map = PredictiveMap.from_mapping({"nodes": {
        "a": {"zone": "a", "role": "transition",
              "entities": {"mmwave": "binary_sensor.a"}, "adjacent": ["b"]},
        "b": {"zone": "b", "role": "transition",
              "entities": {"mmwave": "binary_sensor.b"},
              "adjacent": ["a", "room", "room_aux"]},
        "room": {"zone": "room", "role": "room_occupancy",
                 "entities": {"mmwave": "binary_sensor.room"},
                 "adjacent": ["b", "room_aux"]},
        "room_aux": {"zone": "room", "role": "room_occupancy",
                     "entities": {"mmwave": "binary_sensor.room_aux"},
                     "adjacent": ["b", "room"]},
    }})
    empty = ZoneModelEngine(multi_map, 0, at(0))
    assert empty._settled_stay_nodes() == frozenset()

    engine = ZoneModelEngine(multi_map, 2, at(0))
    for seconds, node in enumerate(("a", "b", "room")):
        engine.observe(SensorInput(f"binary_sensor.{node}", "on", at(seconds)))
    # Room sensor still ON -> active resident, NOT settled quiet stay.
    assert "room" not in engine._settled_stay_nodes()

    # Room sensor turns OFF -> clearing (10s hold) is NOT yet a settled quiet stay.
    engine.observe(SensorInput("binary_sensor.room", "off", at(3)))
    assert engine._settled_stay_nodes() == frozenset()
    # Once the clearing hold expires into "clear", the stay node qualifies.
    engine.advance(at(15))
    assert engine._settled_stay_nodes() == frozenset({"room"})

    # Sibling sensor in the same stay zone turns ON -> whole zone is active, not quiet.
    engine.observe(SensorInput("binary_sensor.room_aux", "on", at(16)))
    assert engine._settled_stay_nodes() == frozenset()

    # Room turns ON then OFF and reaches "clear" while sibling room_aux stays ON:
    # zone_known_on still suppresses settled status for the zone.
    engine.observe(SensorInput("binary_sensor.room", "on", at(17)))
    engine.observe(SensorInput("binary_sensor.room", "off", at(18)))
    engine.advance(at(30))
    assert engine._settled_stay_nodes() == frozenset()

    # Sibling turns OFF while room is already "clear" -> room qualifies as settled.
    engine.observe(SensorInput("binary_sensor.room_aux", "off", at(31)))
    assert engine._settled_stay_nodes() == frozenset({"room"})

    # Unavailable node does not qualify as settled quiet stay.
    engine.observe(SensorInput("binary_sensor.room", "unavailable", at(32)))
    assert engine._settled_stay_nodes() == frozenset()


def test_direct_departure_suppressed_while_another_slot_occupies_stay_room() -> None:
    """Fix #3A: visitor exiting stay room must not resolve while another slot stays."""

    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(evidence_map(), 2)
        # Occupant 1 walks a -> b -> room and settles quiet (past clearing hold).
        for seconds, node in enumerate(("a", "b", "room")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((3, "a"), (4, "b"), (5, "room")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        replay.advance(at(20))

        # Occupant 2 walks y -> x -> b -> room so both slots end in room.
        for seconds, node in ((25, "y"), (26, "x"), (27, "b"), (28, "room")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((29, "y"), (30, "x"), (31, "b"), (32, "room")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        replay.advance(at(45))

        slots = [
            p.endpoint.zone
            for p in replay.inference_snapshot().selected_paths
            if p is not None
        ]
        assert slots == ["room", "room"]

        # Visitor exits room -> b -> x -> y -> z -> w while occupant 1 remains.
        replay.send("binary_sensor.b", "on", at(50))
        assert record(replay).resolved_at is None
        assert replay.view().active("room")
        for seconds, node in ((51, "x"), (52, "y"), (53, "z"), (54, "w")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in (
            (55, "b"), (56, "x"), (57, "y"), (58, "z"), (59, "w"),
        ):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))

        # Advance well past ordinary hold; room stays active while slot 1 remains.
        replay.advance(at(1000))
        assert replay.view().active("room")

        # Inverse: once the last remaining occupant stands up and departs room -> b,
        # no slot remains in room so direct_departure resolves and room turns off.
        replay.send("binary_sensor.room", "on", at(1010))
        replay.send("binary_sensor.room", "off", at(1011))
        replay.send("binary_sensor.b", "on", at(1015))
        assert record(replay).resolution_kind == "direct_departure"
        assert record(replay).resolved_at == at(1015)
        replay.advance(at(2000))
        assert not replay.view().active("room")


def test_settled_stay_rebind_after_visitor_exit_and_two_settled_stays_fresh_origin(
) -> None:
    """Finding 2 & Finding 3 end-to-end public-contract checks."""

    layout = PredictiveMap.from_mapping({
        "zones": {
            "stairs": {"role": "transition_gate", "occupancy_behavior": "transient"},
            "hall": {"role": "transition_gate", "occupancy_behavior": "transient"},
            "bath": {"role": "room_occupancy", "occupancy_behavior": "sustained"},
            "office": {"role": "room_occupancy", "occupancy_behavior": "sustained"},
        },
        "nodes": {
            "stairs": {
                "zone": "stairs", "role": "transition_gate",
                "entities": {"motion": "binary_sensor.stairs"},
                "adjacent": ["hall"], "initial_weight": 0.5,
            },
            "hall": {
                "zone": "hall", "role": "transition_gate",
                "entities": {"motion": "binary_sensor.hall"},
                "adjacent": ["stairs", "bath", "office"], "initial_weight": 0.5,
            },
            "bath": {
                "zone": "bath", "role": "room_occupancy",
                "entities": {"motion": "binary_sensor.bath"},
                "adjacent": ["hall"], "initial_weight": 0.5,
            },
            "office": {
                "zone": "office", "role": "room_occupancy",
                "entities": {"motion": "binary_sensor.office"},
                "adjacent": ["hall"], "initial_weight": 0.5,
            },
        },
    })
    initial = {
        "binary_sensor.stairs": "off", "binary_sensor.hall": "off",
        "binary_sensor.bath": "off", "binary_sensor.office": "off",
    }

    # Finding 2: visitor exits office -> hall and hall clears; resident moves
    # inside settled office (must rebind existing slot, not pull hall back in),
    # visitor later enters bath, and when resident stands up and exits office ->
    # hall -> stairs, office releases cleanly without a phantom second slot.
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(layout, 2, initial_states=initial)
        for seconds, node in ((0, "stairs"), (2, "hall"), (4, "office")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((5, "stairs"), (6, "hall"), (10, "office")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        for seconds, node in ((100, "stairs"), (102, "hall"), (104, "office")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((105, "stairs"), (106, "hall"), (115, "office")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        replay.send("binary_sensor.hall", "on", at(120))
        replay.send("binary_sensor.hall", "off", at(130))
        replay.send("binary_sensor.office", "on", at(200))
        replay.send("binary_sensor.office", "off", at(210))
        replay.send("binary_sensor.bath", "on", at(220))
        replay.send("binary_sensor.bath", "off", at(230))
        replay.send("binary_sensor.office", "on", at(245))
        replay.send("binary_sensor.hall", "on", at(250))
        replay.send("binary_sensor.stairs", "on", at(252))
        for node in ("office", "hall", "stairs"):
            replay.send(f"binary_sensor.{node}", "off", at(262))
        replay.advance(at(1200))
        assert not replay.view().active("office")
        assert replay.view().active("bath")

    # Finding 3: with count=2 and both slots holding settled stay rooms, a
    # fresh ordinary origin stairs -> hall must not steal office or bath.
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(layout, 2, initial_states=initial)
        for seconds, node in ((0, "stairs"), (2, "hall"), (4, "office")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((5, "stairs"), (6, "hall"), (10, "office")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        for seconds, node in ((40, "stairs"), (42, "hall"), (44, "bath")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((45, "stairs"), (46, "hall"), (50, "bath")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        replay.send("binary_sensor.stairs", "on", at(200))
        replay.send("binary_sensor.hall", "on", at(202))
        replay.send("binary_sensor.stairs", "off", at(205))
        replay.send("binary_sensor.hall", "off", at(210))
        replay.advance(at(1200))
        assert replay.view().active("office")
        assert replay.view().active("bath")

    # Finding 2a: visitor exits office -> hall and hall turns OFF (still in its
    # clearing debounce window, NOT yet clear-confirmed) when resident moves in
    # settled office. Resident rebinds office without pulling clearing hall back
    # in, so a subsequent genuine resident exit releases office cleanly.
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(layout, 2, initial_states=initial)
        for seconds, node in ((0, "stairs"), (2, "hall"), (4, "office")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((5, "stairs"), (6, "hall"), (10, "office")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        for seconds, node in ((100, "stairs"), (102, "hall"), (104, "office")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((105, "stairs"), (106, "hall"), (115, "office")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        replay.send("binary_sensor.hall", "on", at(120))
        replay.send("binary_sensor.hall", "off", at(123))
        # At t=125 hall is still in its 5s stable_clear_window ("clearing").
        replay.send("binary_sensor.office", "on", at(125))
        replay.send("binary_sensor.office", "off", at(135))
        replay.send("binary_sensor.bath", "on", at(160))
        replay.send("binary_sensor.bath", "off", at(170))
        replay.send("binary_sensor.office", "on", at(200))
        replay.send("binary_sensor.hall", "on", at(205))
        replay.send("binary_sensor.stairs", "on", at(207))
        for node in ("office", "hall", "stairs"):
            replay.send(f"binary_sensor.{node}", "off", at(217))
        replay.advance(at(1200))
        assert not replay.view().active("office")
        assert replay.view().active("bath")

    # Finding 2b: multi-sensor settled room (office_a + office_b in zone office).
    # Visitor advances office_a's episode, exits to hall and clears; resident
    # then triggers office_b (same zone, different node) and later exits cleanly.
    multi_layout = PredictiveMap.from_mapping({
        "zones": {
            "stairs": {"role": "transition_gate", "occupancy_behavior": "transient"},
            "hall": {"role": "transition_gate", "occupancy_behavior": "transient"},
            "bath": {"role": "room_occupancy", "occupancy_behavior": "sustained"},
            "office": {"role": "room_occupancy", "occupancy_behavior": "sustained"},
        },
        "nodes": {
            "stairs": {
                "zone": "stairs", "role": "transition_gate",
                "entities": {"motion": "binary_sensor.stairs"},
                "adjacent": ["hall"], "initial_weight": 0.5,
            },
            "hall": {
                "zone": "hall", "role": "transition_gate",
                "entities": {"motion": "binary_sensor.hall"},
                "adjacent": ["stairs", "bath", "office_a", "office_b"],
                "initial_weight": 0.5,
            },
            "bath": {
                "zone": "bath", "role": "room_occupancy",
                "entities": {"motion": "binary_sensor.bath"},
                "adjacent": ["hall"], "initial_weight": 0.5,
            },
            "office_a": {
                "zone": "office", "role": "room_occupancy",
                "entities": {"motion": "binary_sensor.office_a"},
                "adjacent": ["hall", "office_b"], "initial_weight": 0.5,
            },
            "office_b": {
                "zone": "office", "role": "room_occupancy",
                "entities": {"motion": "binary_sensor.office_b"},
                "adjacent": ["hall", "office_a"], "initial_weight": 0.5,
            },
        },
    })
    multi_initial = {
        "binary_sensor.stairs": "off", "binary_sensor.hall": "off",
        "binary_sensor.bath": "off", "binary_sensor.office_a": "off",
        "binary_sensor.office_b": "off",
    }
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(multi_layout, 2, initial_states=multi_initial)
        for seconds, node in ((0, "stairs"), (2, "hall"), (4, "office_a")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((5, "stairs"), (6, "hall"), (10, "office_a")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        for seconds, node in ((100, "stairs"), (102, "hall"), (104, "office_a")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((105, "stairs"), (106, "hall"), (115, "office_a")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        replay.send("binary_sensor.hall", "on", at(120))
        replay.send("binary_sensor.hall", "off", at(130))
        replay.send("binary_sensor.office_b", "on", at(200))
        replay.send("binary_sensor.office_b", "off", at(210))
        replay.send("binary_sensor.bath", "on", at(220))
        replay.send("binary_sensor.bath", "off", at(230))
        replay.send("binary_sensor.office_b", "on", at(245))
        replay.send("binary_sensor.hall", "on", at(250))
        replay.send("binary_sensor.stairs", "on", at(252))
        for node in ("office_b", "hall", "stairs"):
            replay.send(f"binary_sensor.{node}", "off", at(262))
        replay.advance(at(1200))
        assert not replay.view().active("office")
        assert replay.view().active("bath")

    # Review Issue 3: an old unconsumed stay origin left ON past its traversal
    # window (e.g. 15 minutes old) must NOT hijack a genuine quiet-room exit.
    with RuntimeScenario(at(0)) as scenario:
        replay = scenario.create(layout, 2, initial_states=initial)
        for seconds, node in ((0, "stairs"), (2, "hall"), (4, "office")):
            replay.send(f"binary_sensor.{node}", "on", at(seconds))
        for seconds, node in ((5, "stairs"), (6, "hall"), (10, "office")):
            replay.send(f"binary_sensor.{node}", "off", at(seconds))
        # Unconsumed stay origin in bath stays ON for 10+ minutes (>90s window).
        replay.send("binary_sensor.bath", "on", at(50))
        # Resident genuinely exits quiet office -> hall -> stairs at t=700s.
        replay.send("binary_sensor.hall", "on", at(700))
        replay.send("binary_sensor.stairs", "on", at(702))
        for node in ("hall", "stairs"):
            replay.send(f"binary_sensor.{node}", "off", at(710))
        replay.advance(at(1200))
        assert not replay.view().active("office")


