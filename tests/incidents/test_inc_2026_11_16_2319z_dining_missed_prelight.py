"""User-reported issue: "Just now I walked down the stairs and past the foyer,
but the dining light did not turn on early as expected."
User expected: restore advance dining lighting through Predictive Controls.
Observed: foyer detection23:20:01.812478Z did not authorize dining; local dining
detection23:20:09.940629Z finally did, and the light turned ON23:20:10.084546Z.
Source: November16 report and approved read-only Homelab evidence in
tmp/dining-early-20261116/{status,audit-window,bridge-trace,active-history,
light-history}.json; bridge trace0eb324d1e95a87e75e5a768b2f29c792 executed stop.
Test scope: real runtime/public active, not physical actuation. Retain the four
material positive timestamps, count2 and zero learned counts. The nine-node
physical subgraph retains foyer choices and their interaction representations;
unobserved external neighbors are omitted. Pre-walk inference was not captured:
23:19:40 cold inference is synthetic, not a restored production posterior.
Acceptance amendment: after reviewing ambiguous same-day guest/foyer evidence,
the user explicitly approved removing reciprocal Foyer/Guest motion adjacency
and trying unique-forward prelighting anyway. This fixture uses that NEW map
and opts foyer in; it does not rewrite the historical November2 guest replay.
"""

from datetime import UTC, datetime, timedelta

import yaml

from custom_components.predictive_controls.model import PredictiveMap
from tests.runtime_replay import ActiveEdge, RuntimeScenario

_MAP = """
nodes:
  top_of_staircase_motion:
    zone: upstairs_hallway
    role: transition_gate
    entities: {mmwave: binary_sensor.top_of_staircase_motion_motion_detection}
    adjacent: [bottom_of_staircase_motion, bottom_of_staircase_motion_interaction]
    initial_weight: 0.85
  top_of_staircase_motion_interaction:
    zone: upstairs_hallway
    role: transition_gate
    entities: {interaction_scene_001: event.top_of_staircase_motion_scene_001}
    adjacent: [bottom_of_staircase_motion]
  bottom_of_staircase_motion:
    zone: staircase_bottom
    role: transition_gate
    entities: {mmwave: binary_sensor.bottom_of_staircase_motion_motion_detection}
    adjacent: [foyer_pir_motion, guest_bedroom_motion,
      guest_bedroom_motion_interaction, top_of_staircase_motion,
      top_of_staircase_motion_interaction]
    initial_weight: 0.85
  bottom_of_staircase_motion_interaction:
    zone: staircase_bottom
    role: transition_gate
    entities: {interaction_scene_001: event.bottom_of_staircase_motion_scene_001}
    adjacent: [foyer_pir_motion, guest_bedroom_motion, top_of_staircase_motion]
  foyer_pir_motion:
    zone: foyer
    role: transition_gate
    unique_forward_prediction: true
    entities: {motion: binary_sensor.foyer_pir_motion_motion_detection}
    adjacent: [dining_room_motion, dining_room_motion_interaction,
      bottom_of_staircase_motion, bottom_of_staircase_motion_interaction]
    transition_seconds: {dining_room_motion: 15}
    initial_weight: 0.85
  dining_room_motion:
    zone: dining_room
    role: transition_gate
    entities: {mmwave: binary_sensor.dining_room_motion_motion_detection}
    adjacent: [foyer_pir_motion]
    initial_weight: 0.75
  dining_room_motion_interaction:
    zone: dining_room
    role: transition_gate
    entities: {interaction_scene_001: event.dining_room_motion_scene_001}
    adjacent: [foyer_pir_motion]
  guest_bedroom_motion:
    zone: guest_bedroom
    role: room_occupancy
    entities:
      mmwave: binary_sensor.guest_bedroom_guest_bedroom_motion_motion_detection
    adjacent: [bottom_of_staircase_motion, bottom_of_staircase_motion_interaction]
    initial_weight: 0.75
  guest_bedroom_motion_interaction:
    zone: guest_bedroom
    role: room_occupancy
    occupancy_behavior: sticky
    entities:
      interaction_scene_001: event.guest_bedroom_guest_bedroom_motion_scene_001
    adjacent: [bottom_of_staircase_motion]
"""


def test_inc_2026_11_16_2319z_dining_missed_prelight() -> None:
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    top_at = datetime(2026, 11, 16, 23, 19, 47, 877596, tzinfo=UTC)
    bottom_at = datetime(2026, 11, 16, 23, 19, 57, 917544, tzinfo=UTC)
    foyer_at = datetime(2026, 11, 16, 23, 20, 1, 812478, tzinfo=UTC)
    dining_at = datetime(2026, 11, 16, 23, 20, 9, 940629, tzinfo=UTC)
    with RuntimeScenario(datetime(2026, 11, 16, 23, 19, 40, tzinfo=UTC)) as scenario:
        live = scenario.create(predictive_map, 2)
        counts = live.runtime.chain.counts
        assert all(value == 0 for row in counts.values() for value in row.values())
        live.send(
            "binary_sensor.top_of_staircase_motion_motion_detection", "on", top_at,
        )
        live.send(
            "binary_sensor.bottom_of_staircase_motion_motion_detection",
            "on", bottom_at,
        )
        assert not live.view().active("dining_room")
        live.send("binary_sensor.foyer_pir_motion_motion_detection", "on", foyer_at)
        assert live.view().active("dining_room"), (
            "Missing early dining active at the retained foyer approach",
            live.attributes["dining_room"],
        )
        assert live.input_edges_for("dining_room") == (
            ActiveEdge(foyer_at, "dining_room", True),
        )
        assert live.attributes["dining_room"]["phase"] == "predicted"
        live.inference_snapshot()
        restored = scenario.create(predictive_map, 2)
        restored.restore(live.checkpoint())
        for replay in (live, restored):
            replay.send(
                "binary_sensor.dining_room_motion_motion_detection", "on", dining_at,
            )
            assert replay.view().active("dining_room")
            assert replay.attributes["dining_room"]["phase"] == "active"
        for replay in (live, restored):
            replay.advance(foyer_at + timedelta(seconds=10))
            assert replay.view().active("dining_room")
            assert replay.runtime.chain.counts == counts
            replay.inference_snapshot()
        assert live.edges_for("dining_room") == (
            ActiveEdge(foyer_at, "dining_room", True),
        )
