"""User-reported issue: Alex briefly entered Shaila's office while she was
already inside and left to the upstairs bathroom, causing Shaila's office light
to turn off minutes later while she remained inside (10:34 PM - 10:45 PM EST,
December 7, 2026 / 03:34Z - 03:45Z, December 8, 2026).

User expected: when a second occupant briefly visits an already-occupied stay
room and exits to the hallway/bathroom, the stay room must remain occupied and
active because the original resident's slot is still in that zone; whereas when
Shaila genuinely leaves her office (Control D: 1:05 AM - 1:12 AM EST, December
8, 2026 / 06:05Z - 06:12Z), shaila_office_active must turn OFF while
alex_office remains active.

Observed in production (and reproduced here on the corrected Floor 3 corridor
subgraph): at 03:38:19.623007Z the visitor's slot entered shaila_office while
Shaila's slot was already in shaila_office, updating occupancy_evidence.latest
to the visitor's episode. When the visitor exited at 03:38:27.324108Z
(top_of_staircase) -> 03:38:31.076743Z (upstairs_bathroom), direct_departure
resolved shaila_office's occupancy_evidence despite Shaila's other slot still
ending in shaila_office, dropping shaila_office_active OFF before 03:45:00Z.

Source: December 7-8, 2026 report and approved read-only Homelab evidence
cached in homelab/tmp/{dec6-dec8-upper,dec8-0106-upper}.json.

Test scope: real runtime and public active outputs, no mocked inference.
Retains the corrected Floor 3 corridor subgraph and verbatim microsecond sensor
transitions for both Incident C (visitor entry + exit) and Control D (genuine
single-occupant motion exit).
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


_INCIDENT_C_EVENTS: tuple[tuple[datetime, str, str], ...] = (
    # Verbatim Dec 8 03:37:01Z -> 03:37:53Z: Shaila is established and settled
    # quiet in shaila_office (motion OFF at 03:37:53Z).
    (_ts(3, 37, 1, 44323), _TOP, "on"),
    (_ts(3, 37, 8, 131361), _SHAILA, "on"),
    (_ts(3, 37, 12, 606567), _TOP, "off"),
    (_ts(3, 37, 53, 844787), _SHAILA, "off"),
    # Verbatim Dec 8 03:38:02Z -> 03:39:29Z: Visitor walks up stairs, enters
    # shaila_office (03:38:19Z), and exits to top_of_staircase (03:38:27Z) ->
    # upstairs_bathroom (03:38:31Z) while Shaila remains inside.
    (_ts(3, 38, 2, 60437), _BOTTOM, "on"),
    (_ts(3, 38, 6, 58047), _TOP, "on"),
    (_ts(3, 38, 19, 569198), _BOTTOM, "off"),
    (_ts(3, 38, 19, 623007), _SHAILA, "on"),
    (_ts(3, 38, 22, 174937), _TOP, "off"),
    (_ts(3, 38, 27, 324108), _TOP, "on"),
    (_ts(3, 38, 31, 76743), _BATH, "on"),
    (_ts(3, 38, 34, 233907), _TOP, "off"),
    (_ts(3, 38, 59, 430855), _BATH, "off"),
    (_ts(3, 39, 29, 602657), _SHAILA, "off"),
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
def test_inc_2026_12_08_0338z_visitor_exit_clears_occupied_stay_room() -> None:
    """Visitor entering and leaving an occupied stay room must not clear it."""
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    with RuntimeScenario(_ts(3, 37, 0)) as scenario:
        replay = scenario.create(
            predictive_map, 2, initial_states=_initial_levels(),
        )
        for at, entity_id, state in _INCIDENT_C_EVENTS:
            replay.send(entity_id, state, at)

        assert replay.view().active("shaila_office")
        assert replay.view().active("upstairs_bathroom")

        # Advance past the 03:44:21Z false-off window through 03:45:00Z.
        replay.advance(_ts(3, 45, 0))
        assert replay.view().active("shaila_office"), (
            "Incident C regression: visitor exiting shaila_office cleared the "
            "stay room even though the original occupant slot stayed inside",
            replay.attributes["shaila_office"],
        )
        assert not any(
            not edge.active
            for edge in replay.edges_for("shaila_office")
            if edge.at >= _ts(3, 37, 8, 131361)
        )


@pytest.mark.scenario
def test_inc_2026_12_08_0606z_genuine_exit_control_still_releases() -> None:
    """Control D: genuine solo exit from shaila_office must still release.

    Shaila is settled in shaila_office, then gets up and leaves through
    top_of_staircase_motion into master_bedroom_entrance using the verbatim
    Dec 8 06:06Z-06:07Z motion timestamps. shaila_office MUST release cleanly.

    Note: The live wall-switch OFF paddle press (scene_001, sticky profile) is
    omitted because a sticky interaction 0.2s before hallway motion replaces
    the stay endpoint before direct_departure checks it even on baseline code.
    """
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    with RuntimeScenario(_ts(6, 4, 0)) as scenario:
        replay = scenario.create(
            predictive_map, 2, initial_states=_initial_levels(),
        )
        # Establish Shaila settled in shaila_office before the verbatim 06:06Z exit.
        replay.send(_BOTTOM, "on", _ts(6, 4, 1))
        replay.send(_TOP, "on", _ts(6, 4, 5))
        replay.send(_SHAILA, "on", _ts(6, 4, 10))
        replay.send(_BOTTOM, "off", _ts(6, 4, 15))
        replay.send(_TOP, "off", _ts(6, 4, 20))
        replay.send(_SHAILA, "off", _ts(6, 4, 45))

        assert replay.view().active("shaila_office")

        # Control D verbatim motion exit sequence (06:06:14Z -> 06:07:39Z):
        # Shaila stands up and walks out through top_of_staircase to master bedroom.
        replay.send(_SHAILA, "on", _ts(6, 6, 14, 367323))
        replay.send(_TOP, "on", _ts(6, 6, 23, 996344))
        replay.send(_TOP, "off", _ts(6, 6, 43, 565543))
        replay.send(_TOP, "on", _ts(6, 7, 0, 727454))
        replay.send(_SHAILA, "off", _ts(6, 7, 1, 120733))
        replay.send(_MASTER, "on", _ts(6, 7, 23, 49265))
        replay.send(_TOP, "off", _ts(6, 7, 33, 105995))
        replay.send(_MASTER, "off", _ts(6, 7, 39, 922048))

        replay.advance(_ts(6, 13, 0))
        assert not replay.view().active("shaila_office"), (
            "Control D regression: genuine exit from shaila_office failed to release",
            replay.attributes["shaila_office"],
        )
