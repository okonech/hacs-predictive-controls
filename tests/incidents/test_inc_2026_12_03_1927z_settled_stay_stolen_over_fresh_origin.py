"""User-reported issue: Shaila's office light turned off twice while she sat
quietly working in her office and Alex walked repeatedly between the master
bedroom entrance, upstairs hallway, and his office (2:22 PM - 2:38 PM EST,
December 3, 2026).

User expected: while Shaila is settled quietly in shaila_office, hallway motion
preceded by a fresh adjacent ordinary transition (master_bedroom_entrance ->
top_of_staircase) or coming from actively detected alex_office must not steal
shaila_office's settled quiet slot or turn shaila_office_active OFF.

Observed in production (and reproduced here on the corrected Floor 3 corridor
subgraph): shaila_office turned OFF twice during Alex's hallway/bedroom/office
movement — first at 19:29:47Z (2:29:47 PM EST) after 19:24:32Z top_of_staircase
stole settled shaila_office over active alex_office, and again at 19:36:35Z
(2:36:35 PM EST) after 19:32:11.999Z master_bedroom_entrance -> 19:32:12.006Z
top_of_staircase and 19:32:29Z top_of_staircase stole settled shaila_office
instead of starting from the fresh ordinary origin or active alex_office.

Source: December 3, 2026 report and approved read-only Homelab evidence cached
in homelab/tmp/dec3-afternoon-upper.json.

Test scope: real runtime and public active outputs, no mocked inference.
Retains the corrected Floor 3 corridor subgraph and verbatim microsecond sensor
transitions from 19:22:00Z through 19:38:00Z, starting cold at 19:22:00Z with
observed initial level alex_office=on.
"""

from datetime import UTC, datetime

import pytest
import yaml

from custom_components.predictive_controls.model import PredictiveMap
from tests.runtime_replay import RuntimeScenario

_MAP = """
zones:
  staircase_bottom:
    role: transition_gate
    occupancy_behavior: transient
  upstairs_hallway:
    role: transition_gate
    occupancy_behavior: transient
  upstairs_bathroom:
    role: room_occupancy
    occupancy_behavior: sticky
  alex_office:
    role: room_occupancy
    occupancy_behavior: sustained
  master_bedroom_entrance:
    role: transition_gate
    occupancy_behavior: transient
  shaila_office:
    role: room_occupancy
    occupancy_behavior: sustained

nodes:
  bottom_of_staircase_motion:
    zone: staircase_bottom
    role: transition_gate
    entities:
      mmwave: binary_sensor.bottom_of_staircase_motion_motion_detection
    adjacent: [top_of_staircase_motion, top_of_staircase_motion_interaction]
    initial_weight: 0.85
  top_of_staircase_motion:
    zone: upstairs_hallway
    role: transition_gate
    entities:
      mmwave: binary_sensor.top_of_staircase_motion_motion_detection
    adjacent:
      - bottom_of_staircase_motion
      - upstairs_bathroom_motion
      - alex_office_motion
      - master_bedroom_entrance
      - shaila_office_fan_light
      - shaila_office_fan_light_interaction
    initial_weight: 0.85
  top_of_staircase_motion_interaction:
    zone: upstairs_hallway
    role: transition_gate
    entities:
      interaction_scene_001: event.top_of_staircase_motion_scene_001
    adjacent:
      - bottom_of_staircase_motion
      - upstairs_bathroom_motion
      - alex_office_motion
      - master_bedroom_entrance
      - shaila_office_fan_light
    initial_weight: 1.0
  upstairs_bathroom_motion:
    zone: upstairs_bathroom
    role: room_occupancy
    entities:
      mmwave: binary_sensor.upstairs_bathroom_motion_motion_detection
    adjacent: [top_of_staircase_motion, top_of_staircase_motion_interaction]
    initial_weight: 0.7
  alex_office_motion:
    zone: alex_office
    role: room_occupancy
    entities:
      mmwave: binary_sensor.alex_office_alex_office_motion_motion_detection
    adjacent: [top_of_staircase_motion, top_of_staircase_motion_interaction]
    initial_weight: 0.75
  master_bedroom_entrance:
    zone: master_bedroom_entrance
    role: transition_gate
    entities:
      motion: binary_sensor.master_bedroom_entrance_pir_motion_motion_detection
    adjacent: [top_of_staircase_motion, top_of_staircase_motion_interaction]
    initial_weight: 0.8
  shaila_office_fan_light:
    zone: shaila_office
    role: room_occupancy
    entities:
      mmwave: binary_sensor.shaila_office_fan_light_motion_detection
    adjacent: [top_of_staircase_motion, top_of_staircase_motion_interaction]
    initial_weight: 0.75
  shaila_office_fan_light_interaction:
    zone: shaila_office
    role: room_occupancy
    occupancy_behavior: sticky
    entities:
      interaction_scene_001: event.shaila_office_fan_light_scene_001
    adjacent: [top_of_staircase_motion]
    initial_weight: 1.0
"""

_BOTTOM = "binary_sensor.bottom_of_staircase_motion_motion_detection"
_TOP = "binary_sensor.top_of_staircase_motion_motion_detection"
_BATH = "binary_sensor.upstairs_bathroom_motion_motion_detection"
_ALEX = "binary_sensor.alex_office_alex_office_motion_motion_detection"
_MASTER = "binary_sensor.master_bedroom_entrance_pir_motion_motion_detection"
_SHAILA = "binary_sensor.shaila_office_fan_light_motion_detection"


def _ts(minute: int, second: int, microsecond: int = 0) -> datetime:
    return datetime(2026, 12, 3, 19, minute, second, microsecond, tzinfo=UTC)


_EVENTS: tuple[tuple[datetime, str, str], ...] = (
    # Verbatim Dec 3 19:30:37Z -> 19:31:22Z: Shaila enters shaila_office and
    # settles quiet (motion OFF at 19:31:22Z).
    (_ts(30, 37, 659328), _TOP, "on"),
    (_ts(30, 42, 206064), _SHAILA, "on"),
    (_ts(30, 44, 570940), _TOP, "off"),
    (_ts(31, 22, 561764), _SHAILA, "off"),
    # Verbatim Dec 3 19:31:26Z -> 19:32:39Z: Alex walks from master bedroom
    # into hallway (0.71s and 7ms fresh ordinary origins) and alex_office while
    # shaila_office is settled quiet.
    (_ts(31, 26, 359988), _MASTER, "on"),
    (_ts(31, 27, 71131), _TOP, "on"),
    (_ts(31, 35, 460144), _ALEX, "on"),
    (_ts(31, 42, 739243), _MASTER, "off"),
    (_ts(31, 48, 121383), _MASTER, "on"),
    (_ts(31, 56, 808435), _TOP, "off"),
    (_ts(31, 57, 212815), _ALEX, "off"),
    (_ts(32, 3, 776752), _MASTER, "off"),
    (_ts(32, 11, 999825), _MASTER, "on"),
    (_ts(32, 12, 6892), _TOP, "on"),
    (_ts(32, 18, 230485), _ALEX, "on"),
    (_ts(32, 24, 138865), _TOP, "off"),
    (_ts(32, 24, 811092), _MASTER, "off"),
    (_ts(32, 29, 569789), _TOP, "on"),
    (_ts(32, 39, 776379), _TOP, "off"),
)


def _initial_levels() -> dict[str, str]:
    return {
        _BOTTOM: "off",
        _TOP: "off",
        _BATH: "off",
        _ALEX: "off",
        _MASTER: "off",
        _SHAILA: "off",
    }


@pytest.mark.scenario
def test_inc_2026_12_03_1927z_settled_stay_stolen_over_fresh_origin() -> None:
    """Hallway/master-bedroom movement must not steal a settled quiet stay room."""
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    with RuntimeScenario(_ts(30, 30)) as scenario:
        replay = scenario.create(
            predictive_map, 2, initial_states=_initial_levels(),
        )
        for at, entity_id, state in _EVENTS:
            replay.send(entity_id, state, at)
            if at >= _ts(30, 42, 206064):
                assert replay.view().active("shaila_office"), (
                    f"Incident B regression: shaila_office dropped at {at.isoformat()}",
                    replay.attributes["shaila_office"],
                )

        # Advance past the 19:36:35Z second false-off window through 19:38:00Z.
        replay.advance(_ts(38, 0))
        assert replay.view().active("shaila_office"), (
            "Incident B regression: shaila_office turned off after fresh ordinary "
            "origin master_bedroom_entrance -> top_of_staircase stole its settled slot",
            replay.attributes["shaila_office"],
        )
        assert not any(
            not edge.active
            for edge in replay.edges_for("shaila_office")
            if edge.at >= _ts(30, 42, 206064)
        )
