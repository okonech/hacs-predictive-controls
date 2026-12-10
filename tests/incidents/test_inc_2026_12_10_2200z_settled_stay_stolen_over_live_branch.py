"""Incident 2026-12-10 22:00Z: settled stay stolen over live higher-tier branch.

Provenance:
- Live Home Assistant history for 2026-12-10T21:07:47Z through
  2026-12-10T22:02:20Z (`4:07 PM`–`5:02 PM EST`), plus Predictive Controls
  status/diagnostics showing an active `unsupported_jump` warning on
  `shaila_office_fan_light` at `22:01:23.598Z` (`5:01:23 PM EST`) right after
  `shaila_office` falsely turned off at `22:00:30Z` (`5:00:30 PM EST`) and
  before the occupant manually tapped the light switch at `22:01:38Z`.

Behavioral shape:
- Two occupants are home (`count = 2`). Occupant A is seated in `shaila_office`
  and settles quietly after `21:09:50Z` (Tier 0 settled quiet stay), while
  Occupant B is downstairs (`bottom_of_staircase_motion -> guest_bedroom_motion`
  at `21:08:34Z–21:08:36Z`, re-detected at `21:26:57Z`).
- At `21:29:17Z`, Occupant B enters `staircase_bottom`, momentarily bleeds
  into adjacent `guest_bedroom` at `21:29:22.295Z` (Tier 1 active stay with a
  live `branch_active` prefix at `staircase_bottom`), and reaches
  `upstairs_hallway` (`top_of_staircase_motion`) 0.68s later at `21:29:22.975Z`.
- Because `_continuation` unconditionally preferred any endpoint over any
  branch regardless of `_continuation_tier`, `top_of_staircase_motion` stole
  Occupant A's Tier 0 settled `shaila_office` endpoint instead of taking the
  Tier 1 live branch from `staircase_bottom` on Occupant B's path.
- That single wrong choice stranded slot 1 downstairs in `guest_bedroom_motion`,
  causing `alex_office_motion` to lose its slot at `21:32:18Z` and raise a
  false `assertion_timeout` warning at `21:43:30Z`, causing `shaila_office` to
  falsely turn OFF at `22:00:30Z` after Occupant B visited and returned to
  `alex_office` (`21:50:51Z–21:54:36Z`), and causing `shaila_office_fan_light`
  at `22:01:23.598Z` to be rejected as an `unsupported_jump`.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import yaml

from custom_components.predictive_controls.model import PredictiveMap
from tests.runtime_replay import RuntimeScenario

_BOTTOM = "binary_sensor.bottom_of_staircase_motion_motion_detection"
_GUEST = "binary_sensor.guest_bedroom_guest_bedroom_motion_motion_detection"
_TOP = "binary_sensor.top_of_staircase_motion_motion_detection"
_ALEX = "binary_sensor.alex_office_alex_office_motion_motion_detection"
_SHAILA = "binary_sensor.shaila_office_fan_light_motion_detection"
_MASTER_ENT = "binary_sensor.master_bedroom_entrance_pir_motion_motion_detection"
_MASTER_CLOSET = "binary_sensor.master_bedroom_closet_motion_motion_detection"
_MASTER_BATH = (
    "binary_sensor.master_bathroom_master_bathroom_light_motion_motion_detection"
)

_MAP = f"""
version: 1
zones:
  staircase_bottom:
    label: Bottom of Staircase
    floor: first_floor
    role: transition_gate
    occupancy_behavior: transient
  guest_bedroom:
    label: Guest Bedroom
    floor: first_floor
    role: room_occupancy
    occupancy_behavior: sustained
  upstairs_hallway:
    label: Upstairs Hallway
    floor: second_floor
    role: transition_gate
    occupancy_behavior: transient
  alex_office:
    label: Alex Office
    floor: second_floor
    role: room_occupancy
    occupancy_behavior: sustained
  shaila_office:
    label: Shaila Office
    floor: second_floor
    role: room_occupancy
    occupancy_behavior: sustained
  master_bedroom_entrance:
    label: Master Bedroom Entrance
    floor: second_floor
    role: transition_gate
    occupancy_behavior: transient
  master_bedroom_closet:
    label: Master Bedroom Closet
    floor: second_floor
    role: subzone_occupancy
    occupancy_behavior: sustained
  master_bathroom:
    label: Master Bathroom
    floor: second_floor
    role: room_occupancy
    occupancy_behavior: sticky
nodes:
  bottom_of_staircase_motion:
    label: Bottom of Staircase Motion
    floor: first_floor
    zone: staircase_bottom
    role: transition_gate
    entities:
      mmwave: {_BOTTOM}
    adjacent:
      - guest_bedroom_motion
      - top_of_staircase_motion
    initial_weight: 0.85
  guest_bedroom_motion:
    label: Guest Bedroom Motion
    floor: first_floor
    zone: guest_bedroom
    role: room_occupancy
    entities:
      mmwave: {_GUEST}
    adjacent:
      - bottom_of_staircase_motion
    initial_weight: 0.75
  top_of_staircase_motion:
    label: Top of Staircase Motion
    floor: second_floor
    zone: upstairs_hallway
    role: transition_gate
    entities:
      mmwave: {_TOP}
    adjacent:
      - bottom_of_staircase_motion
      - alex_office_motion
      - master_bedroom_entrance
      - shaila_office_fan_light
    initial_weight: 0.85
  alex_office_motion:
    label: Alex Office Motion
    floor: second_floor
    zone: alex_office
    role: room_occupancy
    entities:
      mmwave: {_ALEX}
    adjacent:
      - top_of_staircase_motion
    initial_weight: 0.75
  shaila_office_fan_light:
    label: Shaila Office Fan Light
    floor: second_floor
    zone: shaila_office
    role: room_occupancy
    entities:
      mmwave: {_SHAILA}
    adjacent:
      - top_of_staircase_motion
    initial_weight: 0.75
  master_bedroom_entrance:
    label: Master Bedroom Entrance PIR Motion
    floor: second_floor
    zone: master_bedroom_entrance
    role: transition_gate
    entities:
      motion: {_MASTER_ENT}
    adjacent:
      - top_of_staircase_motion
      - master_bedroom_closet
    initial_weight: 0.8
  master_bedroom_closet:
    label: Master Bedroom Closet Motion
    floor: second_floor
    zone: master_bedroom_closet
    role: subzone_occupancy
    entities:
      mmwave: {_MASTER_CLOSET}
    adjacent:
      - master_bedroom_entrance
      - master_bathroom_light_motion
    initial_weight: 0.8
  master_bathroom_light_motion:
    label: Master Bathroom Light Motion
    floor: second_floor
    zone: master_bathroom
    role: room_occupancy
    entities:
      mmwave: {_MASTER_BATH}
    adjacent:
      - master_bedroom_closet
    initial_weight: 0.7
"""


def _ts(hour: int, minute: int, second: int, microsecond: int = 0) -> datetime:
    return datetime(2026, 12, 10, hour, minute, second, microsecond, tzinfo=UTC)


# Two-occupant setup anchor at 21:07:42Z (Occupant A already upstairs in
# shaila_office) followed by verbatim Home Assistant sensor transitions from
# 2026-12-10T21:07:47.139957Z through 2026-12-10T22:02:20.620608Z (UTC).
_EVENTS: tuple[tuple[datetime, str, str], ...] = (
    # Seat Occupant A in shaila_office (corridor entry -> verbatim 21:07:47Z
    # shaila_office motion) before Occupant B triggers bottom -> guest_bedroom
    # at 21:08:34Z-21:08:36Z, establishing ['shaila_office_fan_light',
    # 'guest_bedroom_motion'] with zero unrelated warnings.
    (_ts(21, 7, 42), _TOP, "on"),
    (_ts(21, 7, 47, 139957), _SHAILA, "on"),
    (_ts(21, 7, 48), _TOP, "off"),
    (_ts(21, 8, 34, 578758), _BOTTOM, "on"),
    (_ts(21, 8, 36, 251076), _GUEST, "on"),
    (_ts(21, 8, 38, 912458), _SHAILA, "off"),
    (_ts(21, 8, 44, 448566), _BOTTOM, "off"),
    (_ts(21, 8, 48, 142216), _GUEST, "off"),
    (_ts(21, 9, 11, 792717), _SHAILA, "on"),
    (_ts(21, 9, 50, 814802), _SHAILA, "off"),
    (_ts(21, 26, 57, 803768), _GUEST, "on"),
    (_ts(21, 27, 8, 183517), _GUEST, "off"),
    # 21:29:17Z: Occupant B climbs stairs with guest_bedroom doorway bleed
    # while Occupant A is settled quiet in shaila_office.
    (_ts(21, 29, 17, 806688), _BOTTOM, "on"),
    (_ts(21, 29, 22, 295117), _GUEST, "on"),
    (_ts(21, 29, 22, 975735), _TOP, "on"),
    (_ts(21, 29, 32, 666827), _GUEST, "off"),
    (_ts(21, 29, 36, 508517), _BOTTOM, "off"),
    (_ts(21, 29, 38, 154458), _ALEX, "on"),
    (_ts(21, 29, 44, 107262), _TOP, "off"),
    # 21:32:15Z-21:38:21Z: Occupant A walks to master suite and returns.
    (_ts(21, 32, 15, 318785), _SHAILA, "on"),
    (_ts(21, 32, 18, 511230), _TOP, "on"),
    (_ts(21, 32, 28, 440966), _TOP, "off"),
    (_ts(21, 32, 48, 245689), _SHAILA, "off"),
    (_ts(21, 33, 1, 760571), _TOP, "on"),
    (_ts(21, 33, 5, 779327), _MASTER_ENT, "on"),
    (_ts(21, 33, 7, 411797), _MASTER_CLOSET, "on"),
    (_ts(21, 33, 13, 214526), _TOP, "off"),
    (_ts(21, 33, 15, 822207), _GUEST, "on"),
    (_ts(21, 33, 15, 944304), _MASTER_BATH, "on"),
    (_ts(21, 33, 16, 222999), _TOP, "on"),
    (_ts(21, 33, 20, 753415), _MASTER_ENT, "off"),
    (_ts(21, 33, 27, 454482), _GUEST, "off"),
    (_ts(21, 33, 30, 402591), _TOP, "off"),
    (_ts(21, 33, 44, 966276), _MASTER_CLOSET, "off"),
    (_ts(21, 37, 3, 986726), _MASTER_CLOSET, "on"),
    (_ts(21, 37, 9, 170011), _MASTER_ENT, "on"),
    (_ts(21, 37, 10, 793857), _TOP, "on"),
    (_ts(21, 37, 14, 944120), _MASTER_BATH, "off"),
    (_ts(21, 37, 21, 165459), _MASTER_ENT, "off"),
    (_ts(21, 37, 23, 236554), _TOP, "off"),
    (_ts(21, 37, 43, 825860), _MASTER_CLOSET, "off"),
    (_ts(21, 38, 13, 800913), _TOP, "on"),
    (_ts(21, 38, 21, 933374), _SHAILA, "on"),
    (_ts(21, 38, 23, 560611), _TOP, "off"),
    (_ts(21, 39, 8, 637130), _SHAILA, "off"),
    (_ts(21, 39, 47, 946591), _SHAILA, "on"),
    (_ts(21, 40, 20, 800180), _SHAILA, "off"),
    (_ts(21, 40, 46, 487205), _SHAILA, "on"),
    (_ts(21, 41, 38, 973133), _SHAILA, "off"),
    (_ts(21, 41, 41, 91765), _SHAILA, "on"),
    (_ts(21, 42, 14, 674979), _SHAILA, "off"),
    # 21:50:51Z-21:54:36Z: Occupant B visits shaila_office and returns to alex_office.
    (_ts(21, 50, 51, 313540), _TOP, "on"),
    (_ts(21, 50, 56, 309700), _SHAILA, "on"),
    (_ts(21, 50, 59, 143353), _TOP, "off"),
    (_ts(21, 51, 12, 76629), _ALEX, "off"),
    (_ts(21, 52, 25, 519325), _SHAILA, "off"),
    (_ts(21, 54, 24, 884617), _SHAILA, "on"),
    (_ts(21, 54, 30, 306309), _TOP, "on"),
    (_ts(21, 54, 36, 183041), _ALEX, "on"),
    (_ts(21, 54, 42, 712389), _TOP, "off"),
    (_ts(21, 55, 6, 59504), _SHAILA, "off"),
    # 22:01:23Z: Occupant A moves in shaila_office (previously rejected as jump).
    (_ts(22, 1, 23, 598683), _SHAILA, "on"),
    (_ts(22, 2, 20, 620608), _SHAILA, "off"),
)


def _initial_levels() -> dict[str, str]:
    return {
        _BOTTOM: "off",
        _GUEST: "off",
        _TOP: "off",
        _ALEX: "off",
        _SHAILA: "off",
        _MASTER_ENT: "off",
        _MASTER_CLOSET: "off",
        _MASTER_BATH: "off",
    }


def _active_warning_reasons(
    replay_writes: tuple[object, ...],
    node_id: str,
) -> set[str]:
    reasons: set[str] = set()
    for write in replay_writes:
        warnings = write.attributes.get("warnings", ())  # type: ignore[attr-defined]
        for row in warnings:
            if row["node_id"] == node_id and row["active"]:
                reasons.update(row["reasons"])
    return reasons


@pytest.mark.scenario
def test_inc_2026_12_10_2200z_stair_bleed_preserves_settled_stay_off_edge() -> None:
    """Stair climb with doorway bleed must not emit an OFF edge in shaila_office."""
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    with RuntimeScenario(_ts(21, 7, 30)) as scenario:
        replay = scenario.create(
            predictive_map, 2, initial_states=_initial_levels(),
        ).watch_reliability()

        for at, entity_id, state in _EVENTS:
            if at >= _ts(21, 32, 15):
                break
            replay.send(entity_id, state, at)

        assert replay.view().active("shaila_office")
        replay.advance(_ts(21, 36, 0))

        # Without the branch-over-endpoint tier fix, stealing shaila_office at
        # 21:29:22.975Z puts it into release_pending and publishes an OFF edge
        # before 21:36:00Z while Occupant A remains quietly inside.
        assert replay.view().active("shaila_office"), (
            "shaila_office falsely turned off after stair climb with doorway bleed",
            replay.attributes["shaila_office"],
        )
        assert not any(
            not edge.active for edge in replay.edges_for("shaila_office")
        ), (
            "Premature shaila_office OFF edge during quiet stay after stair climb",
            replay.edges_for("shaila_office"),
        )


@pytest.mark.scenario
def test_inc_2026_12_10_2200z_settled_stay_stolen_over_live_branch() -> None:
    """Live higher-tier stair branch must beat stealing a settled quiet stay."""
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    with RuntimeScenario(_ts(21, 7, 30)) as scenario:
        replay = scenario.create(
            predictive_map, 2, initial_states=_initial_levels(),
        ).watch_reliability()

        final_motion_at = _ts(22, 1, 23, 598683)
        saw_final_motion = False
        for at, entity_id, state in _EVENTS:
            if at == _ts(21, 32, 15, 318785):
                # 1. Occupant B climbing stairs via bottom -> guest bleed -> top
                #    must not steal settled shaila_office into release_pending.
                replay.advance(_ts(21, 32, 5))
                assert replay.view().active("shaila_office")
                assert (
                    replay.attributes["shaila_office"]["explanation"]
                    != "release_pending"
                ), (
                    "shaila_office entered release_pending after stair climb",
                    replay.attributes["shaila_office"],
                )
            if at == final_motion_at:
                replay.advance(_ts(22, 1, 20))
                writes_before = len(replay.writes_for("shaila_office"))
                replay.send(entity_id, state, at)
                # 4a. Occupant A moving in shaila_office at 22:01:23.598Z must
                #     produce an active public zone write with that event in
                #     evidence_ids (not be silently dropped or rejected).
                new_writes = replay.writes_for("shaila_office")[writes_before:]
                assert new_writes, (
                    "Expected public shaila_office write for 22:01:23.598683Z"
                )
                assert new_writes[-1].active is True
                evidence_ids = new_writes[-1].attributes.get("evidence_ids")
                assert isinstance(evidence_ids, list)
                assert any(
                    isinstance(ev_id, str)
                    and "shaila_office_fan_light:" in ev_id
                    and final_motion_at.isoformat() in ev_id
                    for ev_id in evidence_ids
                ), (
                    "22:01:23.598683Z shaila_office motion missing from evidence_ids",
                    new_writes[-1].attributes,
                )
                saw_final_motion = True
                continue
            replay.send(entity_id, state, at)

        assert saw_final_motion
        replay.advance(_ts(22, 2, 30))

        # 2. Occupant B's real stay in alex_office must stay anchored and never
        #    surface a false suspected_stuck / assertion_timeout warning.
        alex_reasons = _active_warning_reasons(
            replay.reliability_writes, "alex_office_motion",
        )
        assert "suspected_stuck" not in alex_reasons
        assert "assertion_timeout" not in alex_reasons

        # 3. After Occupant A returns at 21:38:21Z and Occupant B visits and
        #    returns to alex_office (21:50:51Z-21:54:36Z), shaila_office must
        #    stay active through the 22:00:30Z false-off window and 22:02:30Z.
        assert replay.view().active("shaila_office"), (
            "shaila_office dropped after visitor returned to alex_office",
            replay.attributes["shaila_office"],
        )
        assert not any(
            not edge.active
            for edge in replay.edges_for("shaila_office")
            if edge.at >= _ts(21, 38, 22)
        ), (
            "shaila_office falsely released after Occupant A returned",
            replay.edges_for("shaila_office"),
        )

        # 4b. Occupant A moving in shaila_office at 22:01:23.598Z must never
        #     raise an unsupported_jump warning.
        shaila_reasons = _active_warning_reasons(
            replay.reliability_writes, "shaila_office_fan_light",
        )
        assert "unsupported_jump" not in shaila_reasons, (
            "shaila_office_fan_light raised false unsupported_jump warning",
            replay.reliability_attributes,
        )


@pytest.mark.scenario
def test_inc_2026_12_10_2200z_inverse_solo_exit_from_settled_stay_releases() -> None:
    """Without a higher-tier branch, a settled occupant exiting still releases."""
    predictive_map = PredictiveMap.from_mapping(yaml.safe_load(_MAP))
    with RuntimeScenario(_ts(20, 47, 0)) as scenario:
        replay = scenario.create(
            predictive_map, 1, initial_states=_initial_levels(),
        ).watch_reliability()

        # Occupant A enters shaila_office and settles quiet.
        replay.send(_BOTTOM, "on", _ts(20, 47, 18))
        replay.send(_TOP, "on", _ts(20, 47, 22))
        replay.send(_BOTTOM, "off", _ts(20, 47, 36))
        replay.send(_SHAILA, "on", _ts(20, 47, 37))
        replay.send(_TOP, "off", _ts(20, 47, 41))
        replay.send(_SHAILA, "off", _ts(20, 48, 30))

        # Confirm settled occupancy is publicly active immediately before exit.
        replay.advance(_ts(21, 4, 55))
        assert replay.view().active("shaila_office")
        assert any(edge.active for edge in replay.edges_for("shaila_office"))

        # Walk out to master_bedroom_entrance and master_bathroom without
        # re-triggering shaila_office first.
        replay.send(_TOP, "on", _ts(21, 5, 0))
        replay.send(_MASTER_ENT, "on", _ts(21, 5, 4))
        replay.send(_MASTER_CLOSET, "on", _ts(21, 5, 8))
        replay.send(_TOP, "off", _ts(21, 5, 10))
        replay.send(_MASTER_BATH, "on", _ts(21, 5, 14))
        replay.send(_MASTER_ENT, "off", _ts(21, 5, 20))
        replay.send(_MASTER_CLOSET, "off", _ts(21, 5, 30))

        replay.advance(_ts(21, 12, 0))
        assert not replay.view().active("shaila_office")
        assert any(
            not edge.active and edge.at >= _ts(21, 5, 0)
            for edge in replay.edges_for("shaila_office")
        )
        assert replay.view().active("master_bathroom")
        assert not _active_warning_reasons(
            replay.reliability_writes, "top_of_staircase_motion",
        )
