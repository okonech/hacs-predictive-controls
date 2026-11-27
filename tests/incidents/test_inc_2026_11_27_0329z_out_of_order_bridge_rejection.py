"""User-reported issue: "Please check the kitchen overhead predictive controls
activities somewhere around 10:30 to 10:35. We were both in the kitchen, and
when I moved to go downstairs to the basement, the light turned off while
Shaila was still in the kitchen. After I came back up, we were both inside
the kitchen for some period of time, and the light went off again. I noticed
that the raw sensors themselves were correct; they detected kitchen presence
for 6-8 minutes, and the kitchen was just reporting some kind of jump warning
error."

User expected: once dining_room bridges the early kitchen arrival (4.174s
earlier), kitchen must activate with evidence provenance, clear its
unsupported_jump warning, remain active through BOTH dining_room release
windows (Instance #1 at ~03:32:27Z when one occupant goes to the basement gym
and Instance #2 at ~03:35:33Z when both are in the kitchen after returning),
and release cleanly after kitchen mmWave clears at 03:38:40.817345Z.

Observed in production: kitchen mmWave fired 4.174s before dining_room at
03:29:53.902250Z -> 03:29:58.076092Z, was rejected as an unsupported_jump, and
was never retroactively bridged when dining_room arrived. Kitchen stayed
inactive (or only held briefly via speculative dining_room prediction) and
dropped OFF at both dining_room releases while raw kitchen presence stayed
continuously ON for 8m47s (03:29:53.902250Z -> 03:38:40.817345Z). A second
early arrival also occurred when returning from the basement gym: foyer fired
0.712s before dining_room (03:32:37.009051Z -> 03:32:37.721431Z).

Source: November 26 2026 (2026-11-27T03:27Z-03:39Z UTC) report and approved
read-only Homelab evidence cached in homelab/tmp/{pc-status,hist-corridor-all,
hist-kitchen-raw}.json.

Test scope: real runtime and public active/reliability outputs, no mocked
inference. Retains the exact 2-occupant corridor subgraph from
homelab/home-assistant/predictive-controls-map.yaml and verbatim microsecond
sensor transitions from 03:27:00Z through 03:38:56.088100Z, with zero learned
transition counts and cold startup at 03:27:00Z seeded with the observed
03:27:00Z live level (master_bedroom_entrance ON, all others OFF).
"""

from datetime import UTC, datetime, timedelta

import pytest
import yaml

from custom_components.predictive_controls.model import PredictiveMap
from custom_components.predictive_controls.status import project_reliability_warnings
from tests.runtime_replay import RuntimeReplay, RuntimeScenario

_MAP = """
zones:
  entrance_hallway:
    role: transition_gate
    occupancy_behavior: transient
  dining_room:
    role: transition_gate
    occupancy_behavior: transient
  kitchen:
    role: room_occupancy
    occupancy_behavior: sustained
  foyer:
    role: transition_gate
    occupancy_behavior: transient
  staircase_bottom:
    role: transition_gate
    occupancy_behavior: transient
  upstairs_hallway:
    role: transition_gate
    occupancy_behavior: transient
  master_bedroom_entrance:
    role: transition_gate
    occupancy_behavior: transient
  gym:
    role: room_occupancy
    occupancy_behavior: sustained
  guest_bedroom:
    role: room_occupancy
    occupancy_behavior: sustained

nodes:
  master_bedroom_entrance:
    zone: master_bedroom_entrance
    role: transition_gate
    entities:
      motion: binary_sensor.master_bedroom_entrance_pir_motion_motion_detection
    adjacent: [top_of_staircase_motion, top_of_staircase_motion_interaction]
    initial_weight: 0.8
  top_of_staircase_motion:
    zone: upstairs_hallway
    role: transition_gate
    entities:
      mmwave: binary_sensor.top_of_staircase_motion_motion_detection
    adjacent:
      - bottom_of_staircase_motion
      - bottom_of_staircase_motion_interaction
      - master_bedroom_entrance
    initial_weight: 0.85
  top_of_staircase_motion_interaction:
    zone: upstairs_hallway
    role: transition_gate
    entities:
      interaction_scene_001: event.top_of_staircase_motion_scene_001
    adjacent: [bottom_of_staircase_motion, master_bedroom_entrance]
    initial_weight: 1.0
  bottom_of_staircase_motion:
    zone: staircase_bottom
    role: transition_gate
    entities:
      mmwave: binary_sensor.bottom_of_staircase_motion_motion_detection
    adjacent:
      - foyer_pir_motion
      - guest_bedroom_motion
      - guest_bedroom_motion_interaction
      - top_of_staircase_motion
      - top_of_staircase_motion_interaction
    initial_weight: 0.85
  bottom_of_staircase_motion_interaction:
    zone: staircase_bottom
    role: transition_gate
    entities:
      interaction_scene_001: event.bottom_of_staircase_motion_scene_001
    adjacent: [foyer_pir_motion, guest_bedroom_motion, top_of_staircase_motion]
    initial_weight: 1.0
  guest_bedroom_motion:
    zone: guest_bedroom
    role: room_occupancy
    entities:
      mmwave: binary_sensor.guest_bedroom_guest_bedroom_motion_motion_detection
    adjacent:
      - bottom_of_staircase_motion
      - bottom_of_staircase_motion_interaction
    initial_weight: 0.75
  guest_bedroom_motion_interaction:
    zone: guest_bedroom
    role: room_occupancy
    occupancy_behavior: sticky
    entities:
      interaction_scene_001: event.guest_bedroom_guest_bedroom_motion_scene_001
    adjacent: [bottom_of_staircase_motion]
    initial_weight: 1.0
  foyer_pir_motion:
    zone: foyer
    role: transition_gate
    unique_forward_prediction: true
    entities:
      motion: binary_sensor.foyer_pir_motion_motion_detection
    adjacent:
      - dining_room_motion
      - dining_room_motion_interaction
      - bottom_of_staircase_motion
      - bottom_of_staircase_motion_interaction
    transition_seconds: {dining_room_motion: 15}
    initial_weight: 0.85
  dining_room_motion:
    zone: dining_room
    role: transition_gate
    entities:
      mmwave: binary_sensor.dining_room_motion_motion_detection
    adjacent:
      - entrance_mmwave_dimmer
      - entrance_mmwave_dimmer_interaction
      - kitchen_overhead_mmwave_dimmer
      - kitchen_overhead_mmwave_dimmer_interaction
      - foyer_pir_motion
      - gym_lights_motion
      - gym_lights_motion_interaction
    transition_seconds:
      kitchen_overhead_mmwave_dimmer: 15
      foyer_pir_motion: 15
    initial_weight: 0.75
  dining_room_motion_interaction:
    zone: dining_room
    role: transition_gate
    entities:
      interaction_scene_001: event.dining_room_motion_scene_001
    adjacent:
      - entrance_mmwave_dimmer
      - kitchen_overhead_mmwave_dimmer
      - foyer_pir_motion
      - gym_lights_motion
    initial_weight: 1.0
  kitchen_overhead_mmwave_dimmer:
    zone: kitchen
    role: room_occupancy
    entities:
      mmwave: binary_sensor.mmwave_dimmer_motion_detection_2
    adjacent:
      - entrance_mmwave_dimmer
      - entrance_mmwave_dimmer_interaction
      - dining_room_motion
      - dining_room_motion_interaction
    transition_seconds: {dining_room_motion: 15}
    initial_weight: 0.8
  kitchen_overhead_mmwave_dimmer_interaction:
    zone: kitchen
    role: room_occupancy
    occupancy_behavior: sticky
    entities:
      interaction_scene_001: event.mmwave_dimmer_scene_001_2
    adjacent: [entrance_mmwave_dimmer, dining_room_motion]
    initial_weight: 1.0
  entrance_mmwave_dimmer:
    zone: entrance_hallway
    role: transition_gate
    entities:
      mmwave: binary_sensor.entrance_mmwave_dimmer_motion_detection
    adjacent:
      - dining_room_motion
      - dining_room_motion_interaction
      - kitchen_overhead_mmwave_dimmer
      - kitchen_overhead_mmwave_dimmer_interaction
    initial_weight: 0.75
  entrance_mmwave_dimmer_interaction:
    zone: entrance_hallway
    role: transition_gate
    entities:
      interaction_scene_001: event.entrance_mmwave_dimmer_scene_001
    adjacent: [dining_room_motion, kitchen_overhead_mmwave_dimmer]
    initial_weight: 1.0
  gym_lights_motion:
    zone: gym
    role: room_occupancy
    entities:
      mmwave: binary_sensor.gym_lights_motion_motion_detection
    adjacent: [dining_room_motion, dining_room_motion_interaction]
    initial_weight: 0.8
  gym_lights_motion_interaction:
    zone: gym
    role: room_occupancy
    occupancy_behavior: sticky
    entities:
      interaction_scene_001: event.gym_lights_motion_scene_001
    adjacent: [dining_room_motion]
    initial_weight: 1.0
"""

_MASTER = "binary_sensor.master_bedroom_entrance_pir_motion_motion_detection"
_TOP = "binary_sensor.top_of_staircase_motion_motion_detection"
_BOTTOM = "binary_sensor.bottom_of_staircase_motion_motion_detection"
_FOYER = "binary_sensor.foyer_pir_motion_motion_detection"
_DINING = "binary_sensor.dining_room_motion_motion_detection"
_KITCHEN = "binary_sensor.mmwave_dimmer_motion_detection_2"
_ENTRANCE = "binary_sensor.entrance_mmwave_dimmer_motion_detection"
_GYM = "binary_sensor.gym_lights_motion_motion_detection"
_GUEST = "binary_sensor.guest_bedroom_guest_bedroom_motion_motion_detection"


def _ts(minute: int, second: int, microsecond: int = 0) -> datetime:
    return datetime(2026, 11, 27, 3, minute, second, microsecond, tzinfo=UTC)


_PRE_BRIDGE_EVENTS: tuple[tuple[datetime, str, str], ...] = (
    (_ts(27, 2, 308256), _MASTER, "off"),
    (_ts(27, 24, 630769), _MASTER, "on"),
    (_ts(27, 25, 204598), _TOP, "on"),
    (_ts(27, 51, 277490), _KITCHEN, "on"),
    (_ts(28, 24, 97587), _TOP, "off"),
    (_ts(28, 27, 455412), _MASTER, "off"),
    (_ts(28, 37, 403516), _KITCHEN, "off"),
    (_ts(29, 0, 665586), _MASTER, "on"),
    (_ts(29, 2, 705564), _TOP, "on"),
    (_ts(29, 14, 536788), _MASTER, "off"),
    (_ts(29, 49, 612247), _BOTTOM, "on"),
    (_ts(29, 51, 837378), _FOYER, "on"),
)

_KITCHEN_EARLY_AT = _ts(29, 53, 902250)
_TOP_OFF_BEFORE_DINING_AT = _ts(29, 57, 107606)
_DINING_BRIDGE_AT = _ts(29, 58, 76092)

_INSTANCE_1_EVENTS: tuple[tuple[datetime, str, str], ...] = (
    (_ts(30, 2, 767109), _ENTRANCE, "on"),
    (_ts(30, 6, 223322), _BOTTOM, "off"),
    (_ts(30, 11, 973309), _FOYER, "off"),
    (_ts(30, 13, 600567), _MASTER, "on"),
    (_ts(30, 14, 258909), _TOP, "on"),
    (_ts(30, 26, 446276), _TOP, "off"),
    (_ts(30, 26, 559526), _ENTRANCE, "off"),
    (_ts(30, 28, 194255), _MASTER, "off"),
    (_ts(30, 28, 800257), _TOP, "on"),
    (_ts(30, 35, 361300), _BOTTOM, "on"),
    (_ts(30, 39, 885701), _FOYER, "on"),
    (_ts(30, 44, 595589), _TOP, "off"),
    (_ts(30, 54, 162219), _GUEST, "on"),
    (_ts(31, 10, 881372), _BOTTOM, "off"),
    (_ts(31, 11, 146257), _ENTRANCE, "on"),
    (_ts(31, 11, 661252), _GUEST, "off"),
    (_ts(31, 17, 86109), _FOYER, "off"),
    (_ts(31, 27, 25222), _ENTRANCE, "off"),
    (_ts(31, 28, 667647), _DINING, "off"),
    (_ts(31, 41, 664519), _DINING, "on"),
    (_ts(31, 46, 692019), _FOYER, "on"),
    (_ts(32, 4, 165798), _FOYER, "off"),
    (_ts(32, 4, 920372), _GYM, "on"),
    (_ts(32, 5, 557010), _DINING, "off"),
)

_FOYER_EARLY_RETURN_AT = _ts(32, 37, 9051)
_DINING_RETURN_BRIDGE_AT = _ts(32, 37, 721431)

_INSTANCE_2_EVENTS: tuple[tuple[datetime, str, str], ...] = (
    (_ts(32, 49, 244102), _FOYER, "off"),
    (_ts(33, 6, 530515), _GYM, "off"),
    (_ts(34, 39, 158471), _ENTRANCE, "on"),
    (_ts(34, 57, 526634), _ENTRANCE, "off"),
    (_ts(35, 11, 210123), _DINING, "off"),
)

_EXIT_EVENTS: tuple[tuple[datetime, str, str], ...] = (
    (_ts(36, 56, 684214), _DINING, "on"),
    (_ts(36, 58, 872926), _ENTRANCE, "on"),
    (_ts(37, 22, 934136), _ENTRANCE, "off"),
    (_ts(37, 53, 952802), _DINING, "off"),
    (_ts(38, 1, 374438), _DINING, "on"),
    (_ts(38, 20, 610470), _FOYER, "on"),
    (_ts(38, 32, 32867), _BOTTOM, "on"),
    (_ts(38, 39, 131363), _TOP, "on"),
    (_ts(38, 40, 817345), _KITCHEN, "off"),
    (_ts(38, 43, 353733), _DINING, "off"),
    (_ts(38, 53, 872417), _FOYER, "off"),
    (_ts(38, 56, 88100), _BOTTOM, "off"),
)


def _initial_levels() -> dict[str, str]:
    return {
        _MASTER: "on",
        _TOP: "off",
        _BOTTOM: "off",
        _FOYER: "off",
        _DINING: "off",
        _KITCHEN: "off",
        _ENTRANCE: "off",
        _GYM: "off",
        _GUEST: "off",
    }


def _policy_reason(replay: RuntimeReplay, zone: str) -> str | None:
    return next(
        state.activation_reason
        for state in replay.inference_snapshot().policy_states
        if state.zone == zone
    )


def _active_jump_warnings(
    replay: RuntimeReplay, node_id: str, at: datetime,
) -> list[dict[str, object]]:
    return [
        row for row in project_reliability_warnings(
            replay.runtime.confidence.reliability_warning_occurrences, at,
        )
        if row["node_id"] == node_id
        and row["kind"] == "unsupported_jump"
        and row["active"] is True
    ]


@pytest.mark.scenario
def test_inc_2026_11_27_0329z_out_of_order_bridge_rejection() -> None:
    """Reproduce both kitchen light-off instances and verify 10s 2-hop bridging."""
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    with RuntimeScenario(_ts(27, 0)) as scenario:
        replay = scenario.create(
            predictive_map, 2, initial_states=_initial_levels(),
        ).watch_reliability()

        # Replay up to the early kitchen arrival on foyer -> dining_room -> kitchen.
        for at, entity_id, state in _PRE_BRIDGE_EVENTS:
            replay.send(entity_id, state, at)

        # At 03:29:53.902250Z, kitchen fires 4.174s BEFORE dining_room.
        # REQ-PATH-006 still holds: no speculative activation before dining_room.
        replay.send(_KITCHEN, "on", _KITCHEN_EARLY_AT)
        assert not replay.view().active("kitchen")
        assert _active_jump_warnings(
            replay, "kitchen_overhead_mmwave_dimmer", _KITCHEN_EARLY_AT,
        )

        replay.send(_TOP, "off", _TOP_OFF_BEFORE_DINING_AT)

        # At 03:29:58.076092Z, dining_room arrives (4.174s <= 10s): bridges kitchen!
        replay.send(_DINING, "on", _DINING_BRIDGE_AT)
        assert replay.view().active("kitchen"), (
            "Kitchen must activate when dining_room bridges the 4.174s early arrival",
            replay.attributes["kitchen"],
        )
        assert replay.attributes["kitchen"]["phase"] == "active"
        assert replay.attributes["kitchen"]["activation_provenance"] == "evidence"
        assert not _active_jump_warnings(
            replay, "kitchen_overhead_mmwave_dimmer", _DINING_BRIDGE_AT,
        )
        assert _policy_reason(replay, "kitchen") == "early_arrival_bridge"

        # Verify persistence/restore across the bridged state.
        restored = scenario.create(predictive_map, 2).watch_reliability()
        restored.restore(replay.checkpoint())

        # Instance #1: second occupant descends, then Alex goes downstairs to gym.
        # Dining room clears at 03:32:05.557010Z and releases before 03:32:37Z.
        for at, entity_id, state in _INSTANCE_1_EVENTS:
            for instance in (replay, restored):
                instance.send(entity_id, state, at)

        # Advance past dining_room release (~03:32:27Z) up to just before foyer return.
        check_instance_1_at = _ts(32, 35)
        for instance in (replay, restored):
            instance.advance(check_instance_1_at)
            assert not instance.view().active("dining_room")
            assert instance.view().active("kitchen"), (
                "Instance #1 regression: kitchen turned off when dining_room released "
                "while Shaila remained continuously detected in kitchen",
                instance.attributes["kitchen"],
            )
            assert instance.attributes["kitchen"]["phase"] == "active"
            assert not _active_jump_warnings(
                instance, "kitchen_overhead_mmwave_dimmer", check_instance_1_at,
            )
            instance.inference_snapshot()

        # Second early arrival: returning from gym, foyer fires 0.712s BEFORE
        # dining_room.
        for instance in (replay, restored):
            instance.send(_FOYER, "on", _FOYER_EARLY_RETURN_AT)
            assert not instance.view().active("foyer")
            assert _active_jump_warnings(
                instance, "foyer_pir_motion", _FOYER_EARLY_RETURN_AT,
            )

        for instance in (replay, restored):
            instance.send(_DINING, "on", _DINING_RETURN_BRIDGE_AT)
            assert instance.view().active("foyer"), (
                "Foyer must activate when dining_room bridges the 0.712s early return",
                instance.attributes["foyer"],
            )
            assert instance.attributes["foyer"]["phase"] == "active"
            assert instance.attributes["foyer"]["activation_provenance"] == "evidence"
            assert not _active_jump_warnings(
                instance, "foyer_pir_motion", _DINING_RETURN_BRIDGE_AT,
            )
            assert instance.view().active("kitchen")
            assert _policy_reason(instance, "foyer") == "early_arrival_bridge"

        # Instance #2: both occupants are back in kitchen; dining_room clears at
        # 03:35:11.210123Z and releases (~03:35:33Z) while kitchen stays ON.
        for at, entity_id, state in _INSTANCE_2_EVENTS:
            for instance in (replay, restored):
                instance.send(entity_id, state, at)

        check_instance_2_at = _ts(36, 0)
        for instance in (replay, restored):
            instance.advance(check_instance_2_at)
            assert not instance.view().active("dining_room")
            assert instance.view().active("kitchen"), (
                "Instance #2 regression: kitchen turned off when dining_room released "
                "while both occupants remained continuously detected in kitchen",
                instance.attributes["kitchen"],
            )
            assert instance.attributes["kitchen"]["phase"] == "active"
            assert not _active_jump_warnings(
                instance, "kitchen_overhead_mmwave_dimmer", check_instance_2_at,
            )
            instance.inference_snapshot()

        # Confirm zero false kitchen OFF edges throughout the entire continuously
        # occupied kitchen span [03:29:58.076092Z, 03:38:40.817345Z].
        replay_kitchen_edges = [
            edge for edge in replay.edges_for("kitchen")
            if _DINING_BRIDGE_AT <= edge.at <= _ts(38, 40, 817345)
        ]
        assert [edge.active for edge in replay_kitchen_edges] == [True], (
            "Kitchen dropped active during continuous occupancy",
            replay_kitchen_edges,
        )
        restored_kitchen_edges = [
            edge for edge in restored.edges_for("kitchen")
            if _DINING_BRIDGE_AT <= edge.at <= _ts(38, 40, 817345)
        ]
        assert all(edge.active for edge in restored_kitchen_edges), (
            "Restored replay dropped kitchen active during continuous occupancy",
            restored_kitchen_edges,
        )

        # Exit sequence: kitchen mmWave clears at 03:38:40.817345Z -> clean release
        # after stay_presence cleared_with_outward decay (3m half-life) + dwell.
        for at, entity_id, state in _EXIT_EVENTS:
            for instance in (replay, restored):
                instance.send(entity_id, state, at)

        for instance in (replay, restored):
            instance.advance(_ts(38, 56, 88100) + timedelta(minutes=10))
            assert not instance.view().active("kitchen"), (
                "Kitchen failed to release cleanly after sensor cleared",
                instance.attributes["kitchen"],
            )
            instance.inference_snapshot()
