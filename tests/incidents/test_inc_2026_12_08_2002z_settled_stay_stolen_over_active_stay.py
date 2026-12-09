"""User-reported issue: Shaila's office light turned off while she sat quietly
working in her office and Alex walked from his office into the upstairs
hallway and bathroom (2:54 PM - 3:09 PM EST, December 8, 2026).

User expected: when two occupants are upstairs — one settled quietly in a stay
room (shaila_office, sensor cleared) and the other actively detected in an
adjacent stay room (alex_office, sensor continuously ON) — hallway motion
(top_of_staircase) and subsequent upstairs_bathroom motion must advance the
active room's slot rather than stealing the settled quiet stay room and
dropping shaila_office_active to OFF.

Observed in production (and reproduced here on the corrected Floor 3 corridor
subgraph without solid-wall adjacencies): at 20:02:35.946915Z top_of_staircase
fired while alex_office was known_on (resident-protected) and shaila_office
was settled quiet (known_on=False). Selected-path continuation penalized
resident_nodes (alex_office) and stole shaila_office, resolving direct_departure
and turning shaila_office_active OFF at 20:07:28Z while Shaila remained inside
and had to manually press scene_002 at 20:08:25Z.

Source: December 8, 2026 report and approved read-only Homelab evidence cached
in homelab/tmp/{dec8-afternoon-upper,shaila-light-logbook}.json.

Test scope: real runtime and public active outputs, no mocked inference.
Retains the corrected Floor 3 corridor subgraph (without the bogus solid-wall
shaila_office <-> upstairs_bathroom edge) and verbatim microsecond sensor
transitions from 19:47:00Z through 20:09:00Z, starting cold at 19:47:00Z.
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


def _ts(hour: int, minute: int, second: int, microsecond: int = 0) -> datetime:
    return datetime(2026, 12, 8, hour, minute, second, microsecond, tzinfo=UTC)


_EVENTS: tuple[tuple[datetime, str, str], ...] = (
    # Shaila walks upstairs and settles in shaila_office (19:42:47Z-19:45:04Z).
    (_ts(19, 42, 47, 649328), _BOTTOM, "on"),
    (_ts(19, 42, 54, 292243), _TOP, "on"),
    (_ts(19, 43, 7, 287088), _SHAILA, "on"),
    (_ts(19, 43, 7, 512100), _BOTTOM, "off"),
    (_ts(19, 43, 11, 696781), _TOP, "off"),
    (_ts(19, 45, 4, 335164), _SHAILA, "off"),
    # Alex walks upstairs to bathroom and alex_office while Shaila remains in office.
    (_ts(19, 47, 7, 551042), _BOTTOM, "on"),
    (_ts(19, 47, 11, 782496), _TOP, "on"),
    (_ts(19, 47, 23, 995770), _BATH, "on"),
    (_ts(19, 47, 24, 778445), _BOTTOM, "off"),
    (_ts(19, 47, 26, 499045), _SHAILA, "on"),
    (_ts(19, 47, 26, 661493), _TOP, "off"),
    (_ts(19, 47, 44, 800104), _BATH, "off"),
    (_ts(19, 48, 3, 486793), _SHAILA, "off"),
    (_ts(19, 48, 6, 572286), _BATH, "on"),
    (_ts(19, 48, 23, 948161), _TOP, "on"),
    (_ts(19, 48, 27, 821447), _ALEX, "on"),
    (_ts(19, 48, 34, 198140), _TOP, "off"),
    (_ts(19, 48, 37, 458138), _SHAILA, "on"),
    (_ts(19, 48, 40, 206781), _BATH, "off"),
    (_ts(19, 48, 41, 902796), _TOP, "on"),
    (_ts(19, 48, 57, 368268), _TOP, "off"),
    (_ts(19, 49, 32, 141877), _SHAILA, "off"),
    (_ts(19, 49, 38, 803416), _SHAILA, "on"),
    (_ts(19, 51, 21, 895047), _SHAILA, "off"),
    (_ts(19, 52, 10, 541946), _SHAILA, "on"),
    (_ts(19, 52, 54, 991802), _SHAILA, "off"),
    (_ts(19, 53, 4, 31814), _SHAILA, "on"),
    (_ts(19, 53, 34, 420206), _SHAILA, "off"),
    (_ts(19, 55, 24, 550332), _SHAILA, "on"),
    (_ts(19, 55, 59, 417559), _SHAILA, "off"),
    (_ts(19, 56, 3, 32743), _SHAILA, "on"),
    (_ts(19, 56, 37, 41617), _SHAILA, "off"),
    # Alex walks out of alex_office into hallway and upstairs_bathroom while
    # shaila_office is settled quiet (sensor OFF since 19:56:37Z).
    (_ts(20, 2, 35, 946915), _TOP, "on"),
    (_ts(20, 2, 39, 790369), _BATH, "on"),
    (_ts(20, 2, 43, 538166), _TOP, "off"),
    (_ts(20, 2, 48, 929172), _TOP, "on"),
    (_ts(20, 2, 57, 867396), _TOP, "off"),
    (_ts(20, 3, 6, 412743), _BATH, "off"),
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
def test_inc_2026_12_08_2002z_settled_stay_stolen_over_active_stay() -> None:
    """Hallway trip must not steal a settled quiet stay room over an active one."""
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    with RuntimeScenario(_ts(19, 42, 40)) as scenario:
        replay = scenario.create(
            predictive_map, 2, initial_states=_initial_levels(),
        )
        for at, entity_id, state in _EVENTS:
            replay.send(entity_id, state, at)

        assert replay.view().active("shaila_office")
        assert replay.view().active("upstairs_bathroom")

        # Advance past the 20:07:28Z false-off window through 20:09:00Z.
        replay.advance(_ts(20, 9, 0))
        assert replay.view().active("shaila_office"), (
            "Incident A regression: shaila_office turned off after hallway/bathroom "
            "activity stole its settled quiet slot instead of active alex_office",
            replay.attributes["shaila_office"],
        )
        assert not any(
            not edge.active
            for edge in replay.edges_for("shaila_office")
            if edge.at >= _ts(19, 43, 7)
        )
