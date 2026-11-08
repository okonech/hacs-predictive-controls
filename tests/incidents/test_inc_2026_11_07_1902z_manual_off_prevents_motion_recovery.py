"""User-reported issue: Upstairs light OFF while Predictive Controls is ON.
Expected: "ONLY use the predictive binary_sensor.upstairs_bathroom_active state";
manual OFF may suppress this public state without removing internal occupancy,
with further fresh motion reactivating after a three-second minimum.
Observed November7: motion/public ON19:02:26Z, physical KeyPressed19:07:13.818Z,
light OFF19:07:14.067471Z; later motion19:54:00.413281Z has no new public ON edge.
Source: November7 conversation; approved read-only Homelab
tmp/bathrooms-20261107/{history,upstairs-physical-control-history}.json and traces.
Scope: public policy recovery, not hardware actuation. Certified OFF direction is
an explicit synthetic policy-boundary fixture, not a claim about real Scene001.
Prior hallway qualification is synthetic; material bathroom motion times are real.
"""

from datetime import datetime

import pytest

from custom_components.predictive_controls.model import PredictiveMap
from tests.runtime_replay import ActiveEdge, RuntimeScenario

MOTION = "binary_sensor.upstairs_bathroom_motion_motion_detection"
OFF = "event.upstairs_bathroom_motion_scene_001"
ZONE = "upstairs_bathroom"


def at(time: str) -> datetime:
    return datetime.fromisoformat(f"2026-11-07T{time}+00:00")


def bathroom_map() -> PredictiveMap:
    return PredictiveMap.from_mapping({
        "zones": {
            "upstairs_hallway": {
                "role": "transition_gate", "occupancy_behavior": "transient",
            },
            ZONE: {
                "role": "room_occupancy", "occupancy_behavior": "sticky",
                "manual_off_entity": OFF,
            },
        },
        "nodes": {
            "top_of_staircase_motion": {
                "zone": "upstairs_hallway", "role": "transition_gate",
                "entities": {"mmwave": "binary_sensor.top_of_staircase_motion"},
                "adjacent": ["upstairs_bathroom_motion"], "initial_weight": .85,
            },
            "upstairs_bathroom_motion": {
                "zone": ZONE, "role": "room_occupancy",
                "entities": {"mmwave": MOTION},
                "adjacent": ["top_of_staircase_motion"], "initial_weight": .7,
            },
            "upstairs_bathroom_light_interaction": {
                "zone": ZONE, "role": "room_occupancy",
                "entities": {"interaction_scene_001": OFF}, "adjacent": [],
            },
        },
    })


@pytest.mark.scenario
def test_inc_2026_11_07_1902z_manual_off_prevents_motion_recovery() -> None:
    with RuntimeScenario(at("19:02:23")) as scenario:
        replay = scenario.create(bathroom_map(), 2, initial_states={})
        replay.send("binary_sensor.top_of_staircase_motion", "on", at("19:02:24"))
        replay.send(MOTION, "on", at("19:02:26.780893"),
                    processing_at=at("19:02:26.786459"))
        assert replay.edges_for(ZONE) == (
            ActiveEdge(at("19:02:26.786459"), ZONE, True),
        )
        replay.send(OFF, at("19:07:13.818").isoformat(), at("19:07:13.818"),
                    attributes={"event_type": "KeyPressed", "value": 0})
        assert not replay.view().active(ZONE), (
            "Certified manual OFF must publish existing zone active OFF"
        )
        assert replay.runtime.confidence.policy_states[ZONE].active
        replay.send(MOTION, "off", at("19:07:34.464987"))
        replay.advance(at("19:53:59"))
        assert not replay.view().active(ZONE), "Timer expiry is not fresh motion"
        replay.send(MOTION, "on", at("19:54:00.413281"))
        assert replay.view().active(ZONE)
        assert replay.edges_for(ZONE) == (
            ActiveEdge(at("19:02:26.786459"), ZONE, True),
            ActiveEdge(at("19:07:13.818"), ZONE, False),
            ActiveEdge(at("19:54:00.413281"), ZONE, True),
        )
        replay.send(MOTION, "off", at("19:55:18.806936"))
