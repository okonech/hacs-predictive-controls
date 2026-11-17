from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

OCCUPANCY_BEHAVIORS = ("transient", "sustained", "sticky", "ambiguous")
INTERACTION_SIGNAL_PREFIX = "interaction"


def is_interaction_signal_type(signal_type: str) -> bool:
    """Return whether a map binding represents a physical interaction pulse."""

    return signal_type == INTERACTION_SIGNAL_PREFIX or signal_type.startswith(
        f"{INTERACTION_SIGNAL_PREFIX}_"
    )


class PredictiveMapError(ValueError):
    """Raised when a predictive map is invalid."""


@dataclass(frozen=True)
class EntityBinding:
    """Resolved entity binding from one predictive node."""

    node_id: str
    signal_type: str


def default_occupancy_behavior(role: str) -> str:
    if role == "transition_gate":
        return "transient"
    if role == "ambiguous_open_plan":
        return "ambiguous"
    if role == "anchor_sensor":
        return "sticky"
    return "sustained"


@dataclass(frozen=True)
class ZoneConfig:
    """Display and inference metadata for one occupancy zone."""

    zone_id: str
    role: str | None = None
    occupancy_behavior: str | None = None
    manual_off_entity: str | None = None

    @classmethod
    def from_mapping(cls, zone_id: str, raw: Any) -> ZoneConfig:
        if not isinstance(raw, dict):
            raise PredictiveMapError(f"Zone {zone_id!r} must be a mapping")

        role = raw.get("role")
        if role is not None and (not isinstance(role, str) or not role):
            raise PredictiveMapError(f"Zone {zone_id!r} role must be a string")

        occupancy_behavior = raw.get("occupancy_behavior")
        if occupancy_behavior is not None:
            if occupancy_behavior not in OCCUPANCY_BEHAVIORS:
                joined = ", ".join(OCCUPANCY_BEHAVIORS)
                raise PredictiveMapError(
                    f"Zone {zone_id!r} occupancy_behavior must be one of: {joined}"
                )

        manual_off_entity = raw.get("manual_off_entity")
        if manual_off_entity is not None and (
            not isinstance(manual_off_entity, str)
            or re.fullmatch(r"event\.[a-z0-9_]+", manual_off_entity) is None
        ):
            raise PredictiveMapError(
                f"Zone {zone_id!r} manual_off_entity must be an event entity"
            )
        return cls(
            zone_id=zone_id,
            role=role,
            occupancy_behavior=occupancy_behavior,
            manual_off_entity=manual_off_entity,
        )


@dataclass(frozen=True)
class NodeConfig:
    """Configuration for one predictive node."""

    node_id: str
    label: str
    entities: dict[str, str] = field(default_factory=dict)
    adjacent: tuple[str, ...] = ()
    transition_seconds: dict[str, float] = field(default_factory=dict)
    reliability: float = 1.0
    route_prior_weight: float = 1.0
    floor: str | None = None
    zone: str | None = None
    role: str = "room_occupancy"
    occupancy_behavior: str | None = None
    review_required: bool = False
    unique_forward_prediction: bool = False

    @classmethod
    def from_mapping(cls, node_id: str, raw: Any) -> NodeConfig:
        if not isinstance(raw, dict):
            raise PredictiveMapError(f"Node {node_id!r} must be a mapping")

        label = raw.get("label", node_id)
        if not isinstance(label, str) or not label:
            raise PredictiveMapError(
                f"Node {node_id!r} label must be a non-empty string"
            )

        entities = raw.get("entities", {})
        if not isinstance(entities, dict):
            raise PredictiveMapError(f"Node {node_id!r} entities must be a mapping")
        parsed_entities = {str(key): str(value) for key, value in entities.items()}
        interaction_signals = {
            signal_type
            for signal_type in parsed_entities
            if is_interaction_signal_type(signal_type)
        }
        if interaction_signals and len(interaction_signals) != len(parsed_entities):
            raise PredictiveMapError(
                f"Node {node_id!r} cannot mix interaction and state entities"
            )
        if any(
            not parsed_entities[signal_type].startswith("event.")
            for signal_type in interaction_signals
        ):
            raise PredictiveMapError(
                f"Node {node_id!r} interaction entities must use the event domain"
            )

        adjacent = raw.get("adjacent", [])
        if not isinstance(adjacent, list):
            raise PredictiveMapError(f"Node {node_id!r} adjacent must be a list")
        parsed_adjacent = tuple(str(target) for target in adjacent)

        transition_seconds = raw.get("transition_seconds", {})
        if not isinstance(transition_seconds, dict):
            raise PredictiveMapError(
                f"Node {node_id!r} transition_seconds must be a mapping"
            )
        parsed_transition_seconds: dict[str, float] = {}
        for target, seconds in transition_seconds.items():
            target_id = str(target)
            try:
                parsed_seconds = float(seconds)
            except (TypeError, ValueError) as exc:
                raise PredictiveMapError(
                    f"Node {node_id!r} transition_seconds for {target_id!r} "
                    "must be numeric"
                ) from exc
            if not math.isfinite(parsed_seconds) or parsed_seconds <= 0:
                raise PredictiveMapError(
                    f"Node {node_id!r} transition_seconds for {target_id!r} "
                    "must be finite and positive"
                )
            parsed_transition_seconds[target_id] = parsed_seconds

        reliability_values = [
            raw[key]
            for key in ("reliability", "initial_reliability", "initial_weight")
            if key in raw
        ]
        reliability = reliability_values[0] if reliability_values else 1.0
        if any(value != reliability for value in reliability_values[1:]):
            raise PredictiveMapError(
                f"Node {node_id!r} reliability aliases must agree"
            )
        try:
            parsed_reliability = float(reliability)
        except (TypeError, ValueError) as exc:
            raise PredictiveMapError(
                f"Node {node_id!r} reliability must be numeric"
            ) from exc
        if not math.isfinite(parsed_reliability) or not 0 < parsed_reliability <= 1:
            raise PredictiveMapError(
                f"Node {node_id!r} reliability must be finite and in (0, 1]"
            )
        if interaction_signals and parsed_reliability != 1.0:
            raise PredictiveMapError(
                f"Node {node_id!r} interaction reliability must be exactly 1.0"
            )

        route_prior_weight = raw.get("route_prior_weight", 1.0)
        try:
            parsed_route_prior = float(route_prior_weight)
        except (TypeError, ValueError) as exc:
            raise PredictiveMapError(
                f"Node {node_id!r} route_prior_weight must be numeric"
            ) from exc
        if not math.isfinite(parsed_route_prior) or parsed_route_prior <= 0:
            raise PredictiveMapError(
                f"Node {node_id!r} route_prior_weight must be finite and positive"
            )

        floor = raw.get("floor")
        if floor is not None and not isinstance(floor, str):
            raise PredictiveMapError(f"Node {node_id!r} floor must be a string")

        zone = raw.get("zone")
        if zone is not None and not isinstance(zone, str):
            raise PredictiveMapError(f"Node {node_id!r} zone must be a string")

        role = raw.get("role", "room_occupancy")
        if not isinstance(role, str) or not role:
            raise PredictiveMapError(f"Node {node_id!r} role must be a string")

        occupancy_behavior = raw.get("occupancy_behavior")
        if occupancy_behavior is not None:
            if occupancy_behavior not in OCCUPANCY_BEHAVIORS:
                joined = ", ".join(OCCUPANCY_BEHAVIORS)
                raise PredictiveMapError(
                    f"Node {node_id!r} occupancy_behavior must be one of: {joined}"
                )

        review_required = raw.get("review_required", False)
        if not isinstance(review_required, bool):
            raise PredictiveMapError(
                f"Node {node_id!r} review_required must be a boolean"
            )
        unique_forward_prediction = raw.get("unique_forward_prediction", False)
        if not isinstance(unique_forward_prediction, bool):
            raise PredictiveMapError(
                f"Node {node_id!r} unique_forward_prediction must be a boolean"
            )

        return cls(
            node_id=node_id,
            label=label,
            entities=parsed_entities,
            adjacent=parsed_adjacent,
            transition_seconds=parsed_transition_seconds,
            reliability=parsed_reliability,
            route_prior_weight=parsed_route_prior,
            floor=floor,
            zone=zone,
            role=role,
            occupancy_behavior=occupancy_behavior,
            review_required=review_required,
            unique_forward_prediction=unique_forward_prediction,
        )

    @property
    def occupancy_zone(self) -> str:
        return self.zone or self.node_id

    @property
    def initial_weight(self) -> float:
        """Deprecated one-release alias for sensor reliability."""

        return self.reliability


@dataclass(frozen=True)
class PredictiveMap:
    """Validated graph and entity mapping for predictive controls."""

    nodes: dict[str, NodeConfig]
    zone_configs: dict[str, ZoneConfig] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, raw: Any) -> PredictiveMap:
        if not isinstance(raw, dict):
            raise PredictiveMapError("Predictive map must be a mapping")

        raw_nodes = raw.get("nodes")
        if not isinstance(raw_nodes, dict) or not raw_nodes:
            raise PredictiveMapError("Predictive map must define at least one node")

        raw_zones = raw.get("zones", {})
        if raw_zones is None:
            raw_zones = {}
        if not isinstance(raw_zones, dict):
            raise PredictiveMapError("Predictive map zones must be a mapping")

        zone_configs = {
            str(zone_id): ZoneConfig.from_mapping(str(zone_id), zone_raw)
            for zone_id, zone_raw in raw_zones.items()
        }

        nodes = {
            str(node_id): NodeConfig.from_mapping(str(node_id), node_raw)
            for node_id, node_raw in raw_nodes.items()
        }
        unknown_targets = sorted(
            {
                target
                for node in nodes.values()
                for target in node.adjacent
                if target not in nodes
            }
        )
        if unknown_targets:
            joined = ", ".join(unknown_targets)
            raise PredictiveMapError(f"Adjacent nodes are not defined: {joined}")

        nonreciprocal_edges = sorted(
            (node.node_id, target)
            for node in nodes.values()
            for target in node.adjacent
            if node.node_id not in nodes[target].adjacent
        )
        if nonreciprocal_edges:
            source, target = nonreciprocal_edges[0]
            raise PredictiveMapError(
                f"Physical adjacency must be reciprocal: {source} -> {target}"
            )

        unknown_timed_targets = sorted(
            {
                target
                for node in nodes.values()
                for target in node.transition_seconds
                if target not in nodes
            }
        )
        if unknown_timed_targets:
            joined = ", ".join(unknown_timed_targets)
            raise PredictiveMapError(
                f"Transition timing targets are not defined: {joined}"
            )

        timing_without_edges = sorted(
            (node.node_id, target)
            for node in nodes.values()
            for target in node.transition_seconds
            if target not in node.adjacent
        )
        if timing_without_edges:
            source, target = timing_without_edges[0]
            raise PredictiveMapError(
                f"Transition timing requires physical adjacency: {source} -> {target}"
            )

        binding_owners: dict[str, tuple[str, str]] = {}
        duplicate_bindings: set[str] = set()
        for node in nodes.values():
            for signal_type, entity_id in node.entities.items():
                owner = (node.node_id, signal_type)
                if entity_id in binding_owners and binding_owners[entity_id] != owner:
                    duplicate_bindings.add(entity_id)
                binding_owners[entity_id] = owner
        if duplicate_bindings:
            entity_id = sorted(duplicate_bindings)[0]
            raise PredictiveMapError(f"Entity binding must be unique: {entity_id}")

        manual_sources: set[str] = set()
        for zone, config in zone_configs.items():
            manual_source = config.manual_off_entity
            if manual_source is None:
                continue
            if not any(node.occupancy_zone == zone for node in nodes.values()):
                raise PredictiveMapError(
                    f"Manual OFF zone must have a physical node: {zone}"
                )
            if manual_source in manual_sources:
                raise PredictiveMapError(
                    f"Manual OFF source must be unique: {manual_source}"
                )
            manual_sources.add(manual_source)
            manual_owner = binding_owners.get(manual_source)
            if manual_owner is not None and (
                nodes[manual_owner[0]].occupancy_zone != zone
                or not is_interaction_signal_type(manual_owner[1])
            ):
                raise PredictiveMapError(
                    "Manual OFF source must belong to its zone's interaction: "
                    f"{manual_source}"
                )
        return cls(nodes=nodes, zone_configs=zone_configs)

    def node_for_entity(self, entity_id: str) -> str | None:
        binding = self.entity_binding_for_entity(entity_id)
        return binding.node_id if binding is not None else None

    def entity_binding_for_entity(self, entity_id: str) -> EntityBinding | None:
        for node in self.nodes.values():
            for signal_type, bound_entity_id in node.entities.items():
                if entity_id == bound_entity_id:
                    return EntityBinding(
                        node_id=node.node_id,
                        signal_type=signal_type,
                    )
        return None

    def entity_ids(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                entity_id
                for node in self.nodes.values()
                for entity_id in node.entities.values()
            )
        )

    def neighbors(self, node_id: str) -> tuple[str, ...]:
        node = self.nodes.get(node_id)
        return node.adjacent if node is not None else ()

    def transition_seconds_between_nodes(
        self, source_node_id: str, target_node_id: str
    ) -> float | None:
        source = self.nodes.get(source_node_id)
        return None if source is None else source.transition_seconds.get(target_node_id)

    def zone_neighbors(self, zone: str) -> tuple[str, ...]:
        neighbors: set[str] = set()
        for node in self.nodes.values():
            if node.occupancy_zone != zone:
                continue
            for target_id in node.adjacent:
                target = self.nodes.get(target_id)
                if target is not None and target.occupancy_zone != zone:
                    neighbors.add(target.occupancy_zone)
        return tuple(sorted(neighbors))

    def zones(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    *self.zone_configs,
                    *(node.occupancy_zone for node in self.nodes.values()),
                }
            )
        )

    def occupancy_behavior_for_node(self, node: NodeConfig) -> str:
        if node.occupancy_behavior is not None:
            return node.occupancy_behavior
        zone_config = self.zone_configs.get(node.occupancy_zone)
        if zone_config is not None and zone_config.occupancy_behavior is not None:
            return zone_config.occupancy_behavior
        role = (
            zone_config.role
            if zone_config is not None and zone_config.role
            else node.role
        )
        return default_occupancy_behavior(role)

    def zone_occupancy_behavior(self, zone: str) -> str:
        zone_config = self.zone_configs.get(zone)
        if zone_config is not None and zone_config.occupancy_behavior is not None:
            return zone_config.occupancy_behavior
        for node in self.nodes.values():
            if node.occupancy_zone == zone:
                return self.occupancy_behavior_for_node(node)
        return "sustained"
