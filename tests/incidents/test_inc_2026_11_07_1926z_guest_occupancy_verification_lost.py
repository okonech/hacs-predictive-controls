"""User-reported issue: Guest is occupied but marked path unverified (paraphrase).
User expected: "Make that loss a scenario test and make code changes to make
sure it does not lose occupancy." Observed: acquired Guest remains sensor/public
ON but loses path coverage19:31:57Z and warns19:41:57Z on November7.
Source: November7 conversation; approved read-only Homelab
tmp/bathrooms-20261107/{guest-integration-diagnostics,guest-coverage-history}.json.
Test scope: retain qualified occupancy and public verification, not person
identity or physical light actuation. Cold19:24 replay retains all68 changes and
the31-node graph; historical receipt delays/latent assignments are unavailable.
Unchanging old scene levels are unobserved, not replayed as new button presses.
"""

from datetime import UTC, datetime

import pytest

from custom_components.predictive_controls.model import PredictiveMap
from tests.runtime_replay import ActiveEdge, RuntimeScenario

_ZONES = {
    "entrance_hallway": ("first_floor", "transition_gate", "transient"),
    "first_floor_bathroom_laundry_room": (
        "first_floor", "room_occupancy", "sustained",
    ),
    "dining_room": ("first_floor", "transition_gate", "transient"),
    "kitchen": ("first_floor", "room_occupancy", "sustained"),
    "foyer": ("first_floor", "transition_gate", "transient"),
    "living_room_right": ("first_floor", "anchor_sensor", "sticky"),
    "living_room_left": ("first_floor", "anchor_sensor", "sticky"),
    "staircase_bottom": ("first_floor", "transition_gate", "transient"),
    "guest_bedroom": ("first_floor", "room_occupancy", "sustained"),
    "upstairs_hallway": ("second_floor", "transition_gate", "transient"),
    "upstairs_bathroom": ("second_floor", "room_occupancy", "sticky"),
    "alex_office": ("second_floor", "room_occupancy", "sustained"),
    "master_bedroom_entrance": ("second_floor", "transition_gate", "transient"),
    "master_bedroom_closet": ("second_floor", "subzone_occupancy", "sustained"),
    "master_bathroom": ("second_floor", "room_occupancy", "sticky"),
    "shaila_office": ("second_floor", "room_occupancy", "sustained"),
    "gym": ("basement", "room_occupancy", "sustained"),
}

_BINARY = {
    "entrance_mmwave_dimmer": (
        "mmwave", "binary_sensor.entrance_mmwave_dimmer_motion_detection",
    ),
    "ground_floor_bathroom_laundry_room": (
        "motion", "binary_sensor.ground_floor_bathroom_laundry_room_motion_detection",
    ),
    "dining_room_motion": (
        "mmwave", "binary_sensor.dining_room_motion_motion_detection",
    ),
    "kitchen_overhead_mmwave_dimmer": (
        "mmwave", "binary_sensor.mmwave_dimmer_motion_detection_2",
    ),
    "foyer_pir_motion": (
        "motion", "binary_sensor.foyer_pir_motion_motion_detection",
    ),
    "bottom_of_staircase_motion": (
        "mmwave", "binary_sensor.bottom_of_staircase_motion_motion_detection",
    ),
    "guest_bedroom_motion": (
        "mmwave", "binary_sensor.guest_bedroom_guest_bedroom_motion_motion_detection",
    ),
    "top_of_staircase_motion": (
        "mmwave", "binary_sensor.top_of_staircase_motion_motion_detection",
    ),
    "upstairs_bathroom_motion": (
        "mmwave", "binary_sensor.upstairs_bathroom_motion_motion_detection",
    ),
    "alex_office_motion": (
        "mmwave", "binary_sensor.alex_office_alex_office_motion_motion_detection",
    ),
    "master_bedroom_entrance": (
        "motion", "binary_sensor.master_bedroom_entrance_pir_motion_motion_detection",
    ),
    "master_bedroom_closet": (
        "mmwave", "binary_sensor.master_bedroom_closet_motion_motion_detection",
    ),
    "master_bathroom_light_motion": (
        "mmwave",
        "binary_sensor.master_bathroom_master_bathroom_light_motion_motion_detection",
    ),
    "shaila_office_fan_light": (
        "mmwave", "binary_sensor.shaila_office_fan_light_motion_detection",
    ),
    "gym_lights_motion": (
        "mmwave", "binary_sensor.gym_lights_motion_motion_detection",
    ),
}

_SCENES = {
    "entrance_mmwave_dimmer_interaction": "entrance_mmwave_dimmer",
    "dining_room_motion_interaction": "dining_room_motion",
    "kitchen_overhead_mmwave_dimmer_interaction": "mmwave_dimmer",
    "bottom_of_staircase_motion_interaction": "bottom_of_staircase_motion",
    "guest_bedroom_motion_interaction": "guest_bedroom_guest_bedroom_motion",
    "top_of_staircase_motion_interaction": "top_of_staircase_motion",
    "upstairs_bathroom_light_interaction": "upstairs_bathroom_motion",
    "upstairs_bathroom_fan_interaction": "upstairs_bathroom_fan",
    "alex_office_motion_interaction": "alex_office_alex_office_motion",
    "master_bedroom_closet_motion_interaction": "master_bedroom_closet_motion",
    "master_bathroom_fan_interaction": "master_bathroom_master_bathroom_fan",
    "master_bathroom_light_interaction": "master_bathroom_master_bathroom_light_motion",
    "shaila_office_fan_light_interaction": "shaila_office_fan_light",
    "gym_lights_motion_interaction": "gym_lights_motion",
}

_SCENE_LEVELS = (
    "2026-10-26T21:44:29.860", "2026-10-26T21:44:31.673",
    "2026-04-24T20:33:47.060", "2026-08-07T20:43:16.044",
    "2026-10-16T20:35:29.549", "unknown", "2026-07-24T15:38:10.587",
    "2026-09-12T07:18:44.898", "2026-06-13T15:50:58.102",
    "2026-11-03T16:14:29.165", "2026-11-03T16:14:31.843", "unknown",
    "2026-11-04T03:42:59.761", "2026-11-07T07:06:31.602",
    "2026-09-15T04:52:40.942", "2026-06-08T17:59:43.841",
    "2026-09-04T20:16:08.318", "2026-06-08T18:00:47.653",
    "2026-11-07T19:07:13.818", "2026-11-04T17:05:01.143",
    "2026-09-14T19:01:07.455", "2026-11-07T19:07:13.869",
    "2026-11-07T19:02:49.740", "2026-09-10T18:22:49.333",
    "2026-11-06T16:45:19.778", "2026-11-06T16:45:17.773", "unknown",
    "2026-09-18T19:15:59.616", "2026-11-02T00:08:29.888", "unknown",
    "2026-11-02T00:09:42.695", "2026-11-07T03:21:38.252",
    "2026-10-30T20:05:28.492", "2026-11-03T06:24:28.669",
    "2026-11-05T06:21:53.846", "2026-06-27T16:08:10.212",
    "2026-10-08T22:39:51.513", "2026-10-22T22:20:35.139",
    "2026-06-03T02:49:10.471", "2026-10-24T21:39:13.361",
)

_CONFIG = {
    "entrance_mmwave_dimmer": ("entrance_hallway", .75, (
        "ground_floor_bathroom_laundry_room", "dining_room_motion",
        "dining_room_motion_interaction", "kitchen_overhead_mmwave_dimmer",
        "kitchen_overhead_mmwave_dimmer_interaction",
    )),
    "entrance_mmwave_dimmer_interaction": ("entrance_hallway", 1., (
        "ground_floor_bathroom_laundry_room", "dining_room_motion",
        "kitchen_overhead_mmwave_dimmer",
    )),
    "ground_floor_bathroom_laundry_room": (
        "first_floor_bathroom_laundry_room", .8,
        ("entrance_mmwave_dimmer", "entrance_mmwave_dimmer_interaction"),
    ),
    "dining_room_motion": ("dining_room", .75, (
        "entrance_mmwave_dimmer", "entrance_mmwave_dimmer_interaction",
        "kitchen_overhead_mmwave_dimmer", "kitchen_overhead_mmwave_dimmer_interaction",
        "living_room_fireplace_right", "foyer_pir_motion", "gym_lights_motion",
        "gym_lights_motion_interaction",
    )),
    "dining_room_motion_interaction": ("dining_room", 1., (
        "entrance_mmwave_dimmer", "kitchen_overhead_mmwave_dimmer",
        "living_room_fireplace_right", "foyer_pir_motion", "gym_lights_motion",
    )),
    "kitchen_overhead_mmwave_dimmer": ("kitchen", .8, (
        "entrance_mmwave_dimmer", "entrance_mmwave_dimmer_interaction",
        "dining_room_motion", "dining_room_motion_interaction",
    )),
    "kitchen_overhead_mmwave_dimmer_interaction": (
        "kitchen", 1., ("entrance_mmwave_dimmer", "dining_room_motion"),
    ),
    "foyer_pir_motion": ("foyer", .85, (
        "dining_room_motion", "dining_room_motion_interaction",
        "bottom_of_staircase_motion", "bottom_of_staircase_motion_interaction",
        "guest_bedroom_motion",
    )),
    "living_room_fireplace_left": ("living_room_left", .9, (
        "guest_bedroom_motion", "guest_bedroom_motion_interaction",
        "living_room_fireplace_right",
    )),
    "living_room_fireplace_right": ("living_room_right", .9, (
        "dining_room_motion", "dining_room_motion_interaction",
        "living_room_fireplace_left",
    )),
    "bottom_of_staircase_motion": ("staircase_bottom", .85, (
        "foyer_pir_motion", "guest_bedroom_motion", "guest_bedroom_motion_interaction",
        "top_of_staircase_motion", "top_of_staircase_motion_interaction",
    )),
    "bottom_of_staircase_motion_interaction": ("staircase_bottom", 1., (
        "foyer_pir_motion", "guest_bedroom_motion", "top_of_staircase_motion",
    )),
    "guest_bedroom_motion": ("guest_bedroom", .75, (
        "bottom_of_staircase_motion", "bottom_of_staircase_motion_interaction",
        "living_room_fireplace_left", "foyer_pir_motion",
    )),
    "guest_bedroom_motion_interaction": ("guest_bedroom", 1., (
        "bottom_of_staircase_motion", "living_room_fireplace_left",
    )),
    "top_of_staircase_motion": ("upstairs_hallway", .85, (
        "bottom_of_staircase_motion", "bottom_of_staircase_motion_interaction",
        "upstairs_bathroom_motion", "upstairs_bathroom_light_interaction",
        "upstairs_bathroom_fan_interaction", "alex_office_motion",
        "alex_office_motion_interaction", "master_bedroom_entrance",
        "shaila_office_fan_light", "shaila_office_fan_light_interaction",
    )),
    "top_of_staircase_motion_interaction": ("upstairs_hallway", 1., (
        "bottom_of_staircase_motion", "upstairs_bathroom_motion",
        "alex_office_motion", "master_bedroom_entrance", "shaila_office_fan_light",
    )),
    "upstairs_bathroom_motion": ("upstairs_bathroom", .7, (
        "top_of_staircase_motion", "top_of_staircase_motion_interaction",
        "shaila_office_fan_light", "shaila_office_fan_light_interaction",
    )),
    "upstairs_bathroom_light_interaction": (
        "upstairs_bathroom", 1., ("top_of_staircase_motion", "shaila_office_fan_light"),
    ),
    "upstairs_bathroom_fan_interaction": (
        "upstairs_bathroom", 1., ("top_of_staircase_motion", "shaila_office_fan_light"),
    ),
    "alex_office_motion": ("alex_office", .75, (
        "top_of_staircase_motion", "top_of_staircase_motion_interaction",
    )),
    "alex_office_motion_interaction": (
        "alex_office", 1., ("top_of_staircase_motion",),
    ),
    "master_bedroom_entrance": ("master_bedroom_entrance", .8, (
        "master_bedroom_closet", "master_bedroom_closet_motion_interaction",
        "top_of_staircase_motion", "top_of_staircase_motion_interaction",
    )),
    "master_bedroom_closet": ("master_bedroom_closet", .8, (
        "master_bedroom_entrance", "master_bathroom_fan_interaction",
        "master_bathroom_light_interaction", "master_bathroom_light_motion",
    )),
    "master_bedroom_closet_motion_interaction": ("master_bedroom_closet", 1., (
        "master_bedroom_entrance", "master_bathroom_fan_interaction",
        "master_bathroom_light_interaction", "master_bathroom_light_motion",
    )),
    "master_bathroom_fan_interaction": ("master_bathroom", 1., (
        "master_bedroom_closet", "master_bedroom_closet_motion_interaction",
    )),
    "master_bathroom_light_interaction": ("master_bathroom", 1., (
        "master_bedroom_closet", "master_bedroom_closet_motion_interaction",
    )),
    "master_bathroom_light_motion": ("master_bathroom", .7, (
        "master_bedroom_closet", "master_bedroom_closet_motion_interaction",
    )),
    "shaila_office_fan_light": ("shaila_office", .75, (
        "top_of_staircase_motion", "top_of_staircase_motion_interaction",
        "upstairs_bathroom_motion", "upstairs_bathroom_light_interaction",
        "upstairs_bathroom_fan_interaction",
    )),
    "shaila_office_fan_light_interaction": (
        "shaila_office", 1., ("top_of_staircase_motion", "upstairs_bathroom_motion"),
    ),
    "gym_lights_motion": ("gym", .75, (
        "dining_room_motion", "dining_room_motion_interaction",
    )),
    "gym_lights_motion_interaction": ("gym", 1., ("dining_room_motion",)),
}

_TIMES = {
    "entrance_mmwave_dimmer": (
        "19:26:23.057740", "19:28:35.087171", "19:29:28.039461",
        "19:29:59.680323", "19:33:34.505193", "19:34:09.426952",
    ),
    "dining_room_motion": (
        "19:26:16.618099", "19:26:34.300386", "19:27:58.346542",
        "19:28:08.209250", "19:28:20.070236", "19:28:40.739758",
        "19:28:52.864038", "19:29:38.363638", "19:29:43.219625",
        "19:30:22.579946", "19:33:30.773822", "19:33:49.791726",
        "19:33:51.420926", "19:34:21.985860",
    ),
    "kitchen_overhead_mmwave_dimmer": ("19:26:20.762970", "19:26:32.679129"),
    "foyer_pir_motion": (
        "19:26:12.821402", "19:26:29.198756", "19:28:24.301700",
        "19:28:37.419085", "19:29:23.816793", "19:29:39.978238",
        "19:29:45.205916", "19:29:57.556775", "19:30:11.087651",
        "19:30:26.913689", "19:31:59.302819", "19:32:12.791140",
        "19:33:26.716920", "19:33:42.945385", "19:33:59.243778",
        "19:34:11.995484", "19:34:17.616824", "19:34:34.032934",
    ),
    "bottom_of_staircase_motion": (
        "19:26:00.977266", "19:26:23.269471", "19:30:14.890997",
        "19:30:24.918210", "19:30:26.903369", "19:30:38.865705",
        "19:31:57.169458", "19:32:08.790319", "19:33:21.660713",
        "19:33:37.972020", "19:34:15.635309", "19:34:33.995969",
    ),
    "guest_bedroom_motion": (
        "19:26:07.306142", "19:26:26.738802", "19:30:19.092838",
    ),
    "top_of_staircase_motion": (
        "19:25:47.750924", "19:26:09.290365", "19:30:43.475631",
        "19:30:58.278980", "19:31:46.530944", "19:32:04.501085",
        "19:34:21.734684", "19:34:34.155573",
    ),
    "alex_office_motion": ("19:31:03.714204", "19:34:27.338960"),
    "shaila_office_fan_light": (
        "19:26:14.630818", "19:30:54.074805", "19:32:19.534566",
    ),
}


def _at(time: str) -> datetime:
    return datetime.fromisoformat(f"2026-11-07T{time}+00:00")


def _map() -> PredictiveMap:
    zones = {
        zone: {"floor": floor, "role": role, "occupancy_behavior": behavior}
        for zone, (floor, role, behavior) in _ZONES.items()
    }
    nodes: dict[str, dict[str, object]] = {}
    for node_id, (zone, weight, adjacent) in _CONFIG.items():
        entities: dict[str, str]
        if node_id in _BINARY:
            signal, entity = _BINARY[node_id]
            entities = {signal: entity}
        elif node_id in _SCENES:
            suffix = "_2" if node_id.startswith("kitchen_") else ""
            total = 1 if node_id == "gym_lights_motion_interaction" else 3
            entities = {
                f"interaction_scene_{index:03}":
                f"event.{_SCENES[node_id]}_scene_{index:03}{suffix}"
                for index in range(1, total + 1)
            }
        else:
            prefix = (
                "apollo_msr_2_2cb8b0" if node_id.endswith("left") else "island_monitor"
            )
            entities = {
                signal: f"binary_sensor.{prefix}_radar_{signal}"
                for signal in ("target", "moving_target", "still_target")
            }
            entities["zone_3_occupancy"] = (
                f"binary_sensor.{prefix}_radar_zone_3_occupancy"
            )
        nodes[node_id] = {
            "floor": _ZONES[zone][0], "role": _ZONES[zone][1], "zone": zone,
            "initial_weight": weight, "entities": entities,
            "adjacent": list(adjacent),
        }
        if node_id in {
            "kitchen_overhead_mmwave_dimmer_interaction",
            "guest_bedroom_motion_interaction", "alex_office_motion_interaction",
            "master_bedroom_closet_motion_interaction",
            "shaila_office_fan_light_interaction", "gym_lights_motion_interaction",
        }:
            nodes[node_id]["occupancy_behavior"] = "sticky"
    nodes["dining_room_motion"]["transition_seconds"] = {
        "kitchen_overhead_mmwave_dimmer": 15, "foyer_pir_motion": 15,
    }
    nodes["kitchen_overhead_mmwave_dimmer"]["transition_seconds"] = {
        "dining_room_motion": 15,
    }
    nodes["foyer_pir_motion"]["transition_seconds"] = {"dining_room_motion": 15}
    return PredictiveMap.from_mapping({"zones": zones, "nodes": nodes})


@pytest.mark.scenario
def test_inc_2026_11_07_1926z_guest_occupancy_verification_lost() -> None:
    model = _map()
    initial = {
        entity: "unknown" if entity.startswith("event.") else "off"
        for node in model.nodes.values() for entity in node.entities.values()
    }
    scene_entities = [
        entity for node_id in _SCENES
        for entity in model.nodes[node_id].entities.values()
    ]
    initial.update({
        entity: level if level == "unknown" else f"{level}+00:00"
        for entity, level in zip(scene_entities, _SCENE_LEVELS, strict=True)
    })
    for node_id in ("alex_office_motion", "shaila_office_fan_light"):
        initial[_BINARY[node_id][1]] = "on"
    changes = []
    for node_id, times in _TIMES.items():
        first = "off" if node_id in {
            "alex_office_motion", "shaila_office_fan_light",
        } else "on"
        for index, time in enumerate(times):
            state = first if index % 2 == 0 else ("off" if first == "on" else "on")
            changes.append((_at(time), _BINARY[node_id][1], state))
    assert len(model.nodes) == 31 and len(initial) == 63 and len(changes) == 68
    with RuntimeScenario(datetime(2026, 11, 7, 19, 24, tzinfo=UTC)) as scenario:
        replay = scenario.create(model, 2, initial_states=initial).watch_reliability()
        for timestamp, entity, state in sorted(changes):
            replay.send(entity, state, timestamp)
        replay.advance(_at("19:42:05"))
        assert len(replay.deliveries) == 68
        assert replay.edges_for("guest_bedroom") == (
            ActiveEdge(_at("19:26:07.306142"), "guest_bedroom", True),
        )
        snapshot = replay.inference_snapshot()
        belief = next(
            row for row in snapshot.belief_states if row.zone == "guest_bedroom"
        )
        assert belief.occupancy_evidence is not None
        assert belief.occupancy_evidence.resolved_at is None
        assert belief.occupancy_evidence.latest.at == _at("19:30:19.092838")
        assert next(
            row for row in snapshot.episode_states
            if row.node_id == "guest_bedroom_motion"
        ).known_on
        attributes = replay.reliability_attributes
        assert attributes is not None
        assert isinstance(attributes["warnings"], list)
        assert not any(
            row["node_id"] == "guest_bedroom_motion"
            and row["cleared_at"] is None
            and "assertion_timeout" in row["active_reasons"]
            for row in attributes["warnings"]
        ), "Qualified occupied Guest must not lose verification with movement history"
