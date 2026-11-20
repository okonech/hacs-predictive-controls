"""User-reported issue: "I just walked from alex offoce to upstairs bathroom and the
light did not turn on. Why not".
User expected: automatic relight on entry (inferred from the original report);
the follow-up explicitly asks for relight on a fresh detection five minutes later.
Observed: after a physical OFF at 02:44:07.550Z, the control entity stayed ON and
did not emit a new ON on the later reported entry. The 09:43Z confirmation walk
repeated the OFF mismatch but included a real bathroom motion clear.
Source: November 20 UTC report, confirmation walk, and approved Homelab history,
traces, and policy audit. The confirmation walk supplies the recorded test inputs.
Test scope: public OFF, hold, and ON on synthetic re-entry five minutes after the
OFF press. The OFF binding is a fixture, not a deployment claim. No claim is made
about lamp actuation, proved occupancy departure, or the original latent state.
"""

from datetime import datetime, timedelta

import pytest

from custom_components.predictive_controls.model import PredictiveMap
from tests.runtime_replay import ActiveEdge, RuntimeScenario

ROOM = "room"
PADDLE = "event.room_off"

# Project the recorded route onto the observed devices, preserving their roles,
# profiles, weights, adjacency, and configured edge timing.
NODES = {
    ROOM: ("mmwave", "sticky", 0.70, ("upper",)),
    "office": ("mmwave", "sustained", 0.75, ("upper",)),
    "upper": ("mmwave", "transient", 0.85, ("office", ROOM, "paddle", "lower")),
    "lower": ("mmwave", "transient", 0.85, ("upper", "foyer")),
    "foyer": ("motion", "transient", 0.85, ("lower", "dining")),
    "dining": ("mmwave", "transient", 0.75, ("foyer", "kitchen")),
    "kitchen": ("mmwave", "sustained", 0.80, ("dining",)),
    "paddle": ("interaction_scene_001", "sticky", 1.0, ("upper",)),
}
EDGE_SECONDS = {
    "foyer": {"dining": 15},
    "dining": {"foyer": 15, "kitchen": 15},
    "kitchen": {"dining": 15},
}

WALK = (
    ("09:39:18.667586", "dining", "on"),
    ("09:39:28.532490", "dining", "off"),
    ("09:43:03.087633", "upper", "on"),
    ("09:43:08.570809", ROOM, "on"),
    ("09:43:11.751000", "paddle", "pressed"),
    ("09:43:13.465088", "upper", "off"),
    ("09:43:13.470211", "upper", "on"),
    ("09:43:19.085361", "lower", "on"),
    ("09:43:21.429146", "foyer", "on"),
    ("09:43:21.584471", "office", "off"),
    ("09:43:27.213875", "upper", "off"),
    ("09:43:27.309151", ROOM, "off"),
    ("09:43:27.801920", "dining", "on"),
    ("09:43:33.009531", "kitchen", "on"),
    ("09:43:36.347763", "lower", "off"),
    ("09:43:40.497498", "foyer", "off"),
    ("09:43:44.387825", "lower", "on"),
    ("09:43:46.105286", "foyer", "on"),
    ("09:43:47.879321", "upper", "on"),
    ("09:43:48.300341", "kitchen", "off"),
    ("09:43:51.993982", "dining", "off"),
    ("09:43:54.263638", "office", "on"),
    ("09:43:59.561051", "foyer", "off"),
    ("09:44:00.269640", "lower", "off"),
    ("09:44:01.995860", "upper", "off"),
)


def _at(time: str) -> datetime:
    return datetime.fromisoformat(f"2026-11-20T{time}+00:00")


def _map() -> PredictiveMap:
    nodes = {
        node: {
            "zone": ROOM if node == "paddle" else node,
            "role": "transition_gate" if behavior == "transient" else "room_occupancy",
            "occupancy_behavior": behavior,
            "initial_weight": weight,
            "adjacent": list(neighbors),
            "transition_seconds": EDGE_SECONDS.get(node, {}),
            "entities": {
                signal: PADDLE if node == "paddle" else f"binary_sensor.{node}",
            },
        }
        for node, (signal, behavior, weight, neighbors) in NODES.items()
    }
    return PredictiveMap.from_mapping({
        "zones": {ROOM: {"occupancy_behavior": "sticky", "manual_off_entity": PADDLE}},
        "nodes": nodes,
    })


@pytest.mark.scenario
def test_inc_2026_11_20_0244z_upstairs_bathroom_manual_off_lockout() -> None:
    initial_on = _at("09:43:08.570848")
    pressed_at = _at("09:43:11.751000")
    off_received = _at("09:43:11.751463")
    return_at = pressed_at + timedelta(minutes=5)
    hall_at = return_at - timedelta(seconds=2)

    with RuntimeScenario(_at("09:39:18")) as scenario:
        replay = scenario.create(_map(), 2, initial_states={})
        # Preserve the measured receipt times at the public edges; use recorded
        # occurrence as receipt elsewhere in this cold replay.
        for time, node, state in WALK:
            at = _at(time)
            if node == "paddle":
                after_off = replay.send(
                    PADDLE, at.isoformat(), at, processing_at=off_received,
                    attributes={"event_type": "KeyPressed"},
                )
                assert not after_off.active(ROOM), (
                    "The paddle must clear the light signal"
                )
            else:
                replay.send(
                    f"binary_sensor.{node}", state, at,
                    processing_at=initial_on if node == ROOM and state == "on" else at,
                )

        before_return = (
            ActiveEdge(initial_on, ROOM, True),
            ActiveEdge(off_received, ROOM, False),
        )
        assert replay.edges_for(ROOM) == before_return

        # Synthetic return: neither elapsed time nor hallway motion may relight
        # the room before the fresh local detection.
        assert not replay.advance(hall_at).active(ROOM)
        assert not replay.send("binary_sensor.upper", "on", hall_at).active(ROOM)
        assert not replay.advance(return_at).active(ROOM)
        assert replay.edges_for(ROOM) == before_return

        assert replay.send(f"binary_sensor.{ROOM}", "on", return_at).active(ROOM)
        assert replay.edges_for(ROOM) == (
            *before_return,
            ActiveEdge(return_at, ROOM, True),
        )
