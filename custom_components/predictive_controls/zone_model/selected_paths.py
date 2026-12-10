"""Bounded selected anonymous paths, independent of belief, policy and storage.

REQ-PATH-001..008 and REQ-PATH-STATE-001..002. Only live episode effects enter
``observe``; startup levels enter ``reconcile`` and cannot establish origins.
Records are immutable and serializable with dataclasses.asdict. Observation
identity is (node, episode, UTC occurrence), not a slot or an unbounded counter.
Equal-time observations retain their actual order in the bounded visit tuples.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import cast

from ..model import PredictiveMap
from .types import (
    EARLY_ARRIVAL_BRIDGE_WINDOW,
    EpisodeEffect,
    EpisodeState,
    PhysicalNode,
    TraversalAuthorization,
)

SELECTED_PATH_VERSION = 3
_KINDS = frozenset({"positive", "correlated_positive", "interaction"})
_ORIGINS = frozenset({"none", "ordinary", "correlated", "interaction"})
_LIMIT = 4


def _utc(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("Selected occurrence must be an aware UTC datetime")
    offset = value.utcoffset()
    if offset is None or offset.total_seconds() != 0:
        raise ValueError("Selected occurrence must be UTC")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Selected identity must be a nonempty string")
    return value


def _generation(node_id: str, episode_id: str, at: datetime) -> int:
    _text(node_id)
    _text(episode_id)
    _utc(at)
    prefix = f"{node_id}:"
    if not episode_id.startswith(prefix):
        raise ValueError("Selected episode belongs to another node")
    generation, separator, timestamp = episode_id[len(prefix):].partition(":")
    if not separator or not generation.isascii() or not generation.isdecimal():
        raise ValueError("Selected episode generation is invalid")
    number = int(generation)
    if number < 1 or generation != str(number) or timestamp != at.isoformat():
        raise ValueError("Selected episode identity and occurrence disagree")
    return number


@dataclass(frozen=True)
class SelectedVisit:
    """One real physical observation; inactive history never regains authority."""

    node_id: str
    zone: str
    episode_id: str
    at: datetime
    kind: str
    branch_active: bool = True
    bridged_at: datetime | None = None

    def __post_init__(self) -> None:
        _text(self.zone)
        _generation(self.node_id, self.episode_id, self.at)
        if (type(self.kind) is not str or self.kind not in _KINDS
            or type(self.branch_active) is not bool):
            raise ValueError("Selected visit kind or branch flag is invalid")
        if self.bridged_at is not None:
            _utc(self.bridged_at)
            if (
                self.kind == "interaction"
                or not timedelta(0)
                <= self.bridged_at - self.at
                <= EARLY_ARRIVAL_BRIDGE_WINDOW
            ):
                raise ValueError("Selected visit bridge timestamp is invalid")

    @property
    def causal_at(self) -> datetime:
        return self.at if self.bridged_at is None else self.bridged_at


_VisitKey = tuple[datetime, datetime, str, str, str, str, bool, bool]


def _visit_key(visit: SelectedVisit) -> _VisitKey:
    return (
        visit.causal_at, visit.at, visit.node_id, visit.zone, visit.episode_id,
        visit.kind, visit.branch_active, visit.bridged_at is not None,
    )


def _validate_causal_order(
    sequences: tuple[tuple[SelectedVisit, ...], ...],
) -> None:
    """Combine input, witnessed geometry and generation order, including ties."""
    copies = {visit.episode_id: visit for records in sequences for visit in records}
    order: dict[str, set[str]] = {key: set() for key in copies}
    for records in sequences:
        for a, b in zip(records, records[1:], strict=False):
            order[a.episode_id].add(b.episode_id)
    by_node: dict[str, list[SelectedVisit]] = {}
    for visit in copies.values():
        by_node.setdefault(visit.node_id, []).append(visit)
    for visits in by_node.values():
        ordered = sorted(
            visits, key=lambda v: _generation(v.node_id, v.episode_id, v.at),
        )
        for a, b in zip(ordered, ordered[1:], strict=False):
            order[a.episode_id].add(b.episode_id)
    incoming = dict.fromkeys(order, 0)
    for successors in order.values():
        for key in successors:
            incoming[key] += 1
    ready = [key for key, count in incoming.items() if not count]
    seen = 0
    while ready:
        key = ready.pop()
        seen += 1
        for successor in order[key]:
            incoming[successor] -= 1
            if not incoming[successor]:
                ready.append(successor)
    if seen != len(order):
        raise ValueError("Selected combined causal order contains a cycle")


@dataclass(frozen=True)
class SelectedPath:
    """One located anonymous slot with independent history and connected route.

    ``spatial_at`` changes on a different-zone move, not on resident aliases or
    interaction. ``updated_at`` includes every assigned physical observation.
    Neither confidence nor a timestamp is an occupancy-expiry deadline.
    """

    visits: tuple[SelectedVisit, ...]
    route: tuple[SelectedVisit, ...]
    spatial_at: datetime
    track_confidence: str = "provisional"
    endpoint_eligible: bool = True
    branch_routes: tuple[tuple[SelectedVisit, ...], ...] = ()

    def __post_init__(self) -> None:
        _utc(self.spatial_at)
        if (type(self.track_confidence) is not str
                or self.track_confidence not in {"provisional", "confirmed"}):
            raise ValueError("Selected track confidence is invalid")
        if type(self.endpoint_eligible) is not bool:
            raise ValueError("Selected endpoint eligibility must be boolean")
        if type(self.branch_routes) is not tuple or len(self.branch_routes) > 3:
            raise ValueError("Selected overlap requires at most three witnesses")
        for records in (self.visits, self.route, *self.branch_routes):
            if type(records) is not tuple or not 1 <= len(records) <= _LIMIT:
                raise ValueError("Selected history and route require 1..4 visits")
            if any(not isinstance(item, SelectedVisit) for item in records):
                raise ValueError("Selected path contains an invalid visit")
        for records in (self.visits, self.route, *self.branch_routes):
            for item in records:
                item.__post_init__()
            if len({item.episode_id for item in records}) != len(records):
                raise ValueError("Selected path repeats an observation")
            if any(
                a.causal_at > b.causal_at
                for a, b in zip(records, records[1:], strict=False)
            ):
                raise ValueError("Selected observations are out of order")
            generations: dict[str, int] = {}
            for visit in records:
                generation = _generation(visit.node_id, visit.episode_id, visit.at)
                if generation <= generations.get(visit.node_id, 0):
                    raise ValueError("Selected same-node generations are out of order")
                generations[visit.node_id] = generation
        for index, item in enumerate(self.visits):
            if item.bridged_at is None:
                continue
            if index == 0:
                if len(self.visits) < _LIMIT:
                    raise ValueError("Bridged visit cannot open an unevicted history")
            elif item.bridged_at != self.visits[index - 1].causal_at:
                raise ValueError("Bridged visit lacks matching causal predecessor")
        for records in (self.route, *self.branch_routes):
            for index, item in enumerate(records):
                if item.bridged_at is None:
                    continue
                if index == 0:
                    if (
                        len(self.visits) < _LIMIT
                        or item in self.visits[1:]
                        or item.causal_at > self.visits[0].causal_at
                    ):
                        raise ValueError(
                            "Bridged visit cannot open an unevicted route"
                        )
                else:
                    previous = records[index - 1]
                    if (
                        previous.bridged_at is not None
                        or previous.at != item.bridged_at
                        or previous.zone == item.zone
                    ):
                        raise ValueError(
                            "Bridged route visit requires an unbridged cross-zone "
                            "predecessor"
                        )
        if self.visits[-1] != self.route[-1] or self.spatial_at > self.updated_at:
            raise ValueError("Selected endpoint or spatial frontier is inconsistent")
        if not self.endpoint_eligible and self.endpoint.branch_active:
            raise ValueError("Revoked endpoint cannot retain branch authority")
        # Before the first eviction, admission and every spatial frontier are
        # still observable. Once four visits are retained, an older origin may
        # legitimately be gone; never pretend bounded history proves that past.
        if len(self.visits) < _LIMIT:
            if self.visits[0].kind == "correlated_positive":
                raise ValueError("Correlation cannot admit a selected path")
        if len(self.visits) < _LIMIT or self.spatial_at >= self.visits[0].causal_at:
            if self.spatial_at not in {visit.causal_at for visit in self.visits}:
                raise ValueError("Selected spatial frontier was not observed")
        if self.track_confidence == "confirmed" and len(self.visits) < 3:
            raise ValueError("Confirmed selection requires three observed visits")
        by_node: dict[str, dict[int, tuple[datetime, datetime]]] = {}
        for visit in self.occurrences:
            generation = _generation(visit.node_id, visit.episode_id, visit.at)
            times = by_node.setdefault(visit.node_id, {})
            pair = (visit.at, visit.causal_at)
            if times.setdefault(generation, pair) != pair:
                raise ValueError("Selected generation has conflicting occurrences")
        for times in by_node.values():
            ordered_pairs = [times[generation] for generation in sorted(times)]
            ats = [pair[0] for pair in ordered_pairs]
            causals = [pair[1] for pair in ordered_pairs]
            if ats != sorted(ats) or causals != sorted(causals):
                raise ValueError("Selected generation chronology is inconsistent")
        history = {visit.episode_id: visit for visit in self.visits}
        route = {visit.episode_id: visit for visit in self.route}
        if any(history[key] != route[key] for key in history.keys() & route.keys()):
            raise ValueError("Selected history and route disagree on a visit")
        if tuple(v.episode_id for v in self.visits if v.episode_id in route) != tuple(
            v.episode_id for v in self.route if v.episode_id in history
        ):
            raise ValueError("Selected history and route disagree on causal order")
        tips = tuple(witness[-1] for witness in self.branch_routes)
        tip_ids = {tip.episode_id for tip in tips}
        if len(tip_ids) != len(tips) or tips != tuple(sorted(tips, key=_visit_key)):
            raise ValueError("Selected overlap tips must be unique and canonical")
        if any(
            tip.kind not in {"positive", "correlated_positive"}
            or not tip.branch_active or tip.episode_id not in history
            or tip.episode_id in route for tip in tips
        ):
            raise ValueError("Selected overlap tip lacks retained active history")
        if any(v.branch_active and v.episode_id not in route.keys() | tip_ids
               for v in self.visits):
            raise ValueError("Retired history cannot retain branch authority")
        copies: dict[str, SelectedVisit] = {}
        for records in (self.visits, self.route, *self.branch_routes):
            for visit in records:
                if copies.setdefault(visit.episode_id, visit) != visit:
                    raise ValueError("Selected occurrence copies disagree")
                if (visit.branch_active
                        and visit.episode_id not in route.keys() | tip_ids):
                    raise ValueError("Retired history cannot retain branch authority")
        # A fork records multiple successors, never multiple parents of one input.
        parents: dict[str, str] = {}
        for records in (self.route, *self.branch_routes):
            for a, b in zip(records, records[1:], strict=False):
                if parents.setdefault(b.episode_id, a.episode_id) != a.episode_id:
                    raise ValueError("Selected occurrence has conflicting predecessors")
        _validate_causal_order((self.visits, self.route, *self.branch_routes))

    @property
    def occurrences(self) -> tuple[SelectedVisit, ...]:
        """All stored positions, including copies and prefix-only history."""
        return (*self.visits, *self.route,
                *(visit for witness in self.branch_routes for visit in witness))

    @property
    def authoritative_visits(self) -> tuple[SelectedVisit, ...]:
        """Potential authority positions, not historical prefix ancestors."""
        return (*self.route, *(witness[-1] for witness in self.branch_routes))

    @property
    def coverage(self) -> tuple[SelectedVisit, ...]:
        return tuple(v for v in self.authoritative_visits
                     if v.branch_active or v == self.endpoint)

    @property
    def eligible_visits(self) -> tuple[SelectedVisit, ...]:
        return tuple(v for v in self.authoritative_visits if v.branch_active
                     or (v == self.endpoint and self.endpoint_eligible))

    def causal_rank(self, visit: SelectedVisit) -> int:
        """Retained input order wins equal times, not canonical tip names."""
        for index, item in enumerate(self.visits):
            if item.episode_id == visit.episode_id:
                return _LIMIT + index
        return self.route.index(visit)

    @property
    def endpoint(self) -> SelectedVisit:
        return self.route[-1]

    @property
    def updated_at(self) -> datetime:
        return self.visits[-1].causal_at


def _path_key(path: SelectedPath) -> tuple[
    tuple[_VisitKey, ...],
    tuple[_VisitKey, ...], datetime, str, bool,
    tuple[tuple[_VisitKey, ...], ...],
]:
    # Full causal records, including duplicate nodes, define canonical order.
    return (tuple(map(_visit_key, path.route)), tuple(map(_visit_key, path.visits)),
            path.spatial_at, path.track_confidence, path.endpoint_eligible,
            tuple(tuple(map(_visit_key, witness)) for witness in path.branch_routes))


def _normalized_path(
    visits: tuple[SelectedVisit, ...], route: tuple[SelectedVisit, ...],
    witnesses: tuple[tuple[SelectedVisit, ...], ...], spatial_at: datetime,
    confidence: str, endpoint_eligible: bool = True,
) -> SelectedPath:
    """Revoke all copies BEFORE constructing a valid immutable live transition.

    Never used by decoding/restore: malformed input must reject, not be repaired.
    Promotion cannot restore an ancestor's withdrawn branch flag.
    """
    active: dict[str, bool] = {}
    for records in (visits, route, *witnesses):
        for visit in records:
            active[visit.episode_id] = (
                active.get(visit.episode_id, True) and visit.branch_active
            )
    if not endpoint_eligible:
        active[route[-1].episode_id] = False
    main = {v.episode_id for v in route}
    history = {v.episode_id for v in visits}
    retained = {
        witness[-1].episode_id: witness for witness in witnesses
        if witness[-1].episode_id in history - main
        and active[witness[-1].episode_id]
        and witness[-1].kind in {"positive", "correlated_positive"}
    }
    authority = main | retained.keys()

    def normalize(visit: SelectedVisit) -> SelectedVisit:
        return visit if not visit.branch_active or (
            active[visit.episode_id] and visit.episode_id in authority
        ) else replace(visit, branch_active=False)

    branches = tuple(
        tuple(map(normalize, witness))
        for witness in sorted(retained.values(), key=lambda w: _visit_key(w[-1]))
    )
    return SelectedPath(tuple(map(normalize, visits)), tuple(map(normalize, route)),
                        spatial_at, confidence, endpoint_eligible, branches)


def _canonical(
    paths: tuple[SelectedPath | None, ...],
) -> tuple[SelectedPath | None, ...]:
    located = tuple(sorted((p for p in paths if p is not None), key=_path_key))
    return located + (None,) * (len(paths) - len(located))


@dataclass(frozen=True)
class SelectedSource:
    """Latest observed generation per node, including irrevocable consumption.

    ``ordinary`` and not consumed is the only pending-origin class. The other
    classes record accounted generations but never bootstrap a pair. A count0
    observation is recorded consumed, so count increases cannot bank it.
    """

    node_id: str
    episode_id: str | None = None
    at: datetime | None = None
    origin: str = "none"
    consumed: bool = False
    bridge_eligible: bool = False

    def __post_init__(self) -> None:
        _text(self.node_id)
        if (
            type(self.origin) is not str or self.origin not in _ORIGINS
            or type(self.consumed) is not bool
            or type(self.bridge_eligible) is not bool
        ):
            raise ValueError("Selected source class or consumption is invalid")
        if self.origin == "none":
            if (
                self.episode_id is not None or self.at is not None
                or self.consumed or self.bridge_eligible
            ):
                raise ValueError("An unobserved source cannot carry provenance")
        else:
            if self.episode_id is None or self.at is None:
                raise ValueError("Observed source requires its episode and occurrence")
            _generation(self.node_id, self.episode_id, self.at)
            if self.origin != "ordinary" and not self.consumed:
                raise ValueError("Only ordinary observations can seed a path")
            if self.bridge_eligible and (
                self.origin not in {"ordinary", "correlated"}
                or (self.origin == "ordinary" and self.consumed)
            ):
                raise ValueError("Selected source bridge eligibility is invalid")


class SelectedPaths:
    """Event-driven reducer selecting at most one slot per physical positive."""

    def __init__(
        self, predictive_map: PredictiveMap,
        nodes: tuple[PhysicalNode, ...], count: int,
    ) -> None:
        if not self._valid_count(count):
            raise ValueError("Selected count must be an integer in [0, 2]")
        self._nodes = {node.node_id: node for node in nodes}
        if (len(self._nodes) != len(nodes)
            or set(self._nodes) != set(predictive_map.nodes)):
            raise ValueError("Selected nodes must exactly match the physical map")
        for node in nodes:
            configured = predictive_map.nodes[node.node_id]
            if (node.zone != configured.occupancy_zone
                    or set(node.aliases) != set(configured.entities.values())):
                raise ValueError("Selected physical node disagrees with its map")
        self._neighbors = {
            node_id: frozenset(predictive_map.neighbors(node_id))
            for node_id in self._nodes
        }
        self._count = count
        self._paths: tuple[SelectedPath | None, ...] = (None,) * count
        self._sources = {key: SelectedSource(key) for key in sorted(self._nodes)}
        self._at: datetime | None = None

    @property
    def paths(self) -> tuple[SelectedPath | None, ...]:
        return self._paths

    @property
    def sources(self) -> tuple[SelectedSource, ...]:
        return tuple(self._sources.values())

    @property
    def covered_nodes(self) -> frozenset[str]:
        return frozenset(
            visit.node_id for path in self._paths if path is not None
            for visit in path.coverage
        )

    @property
    def covered_zones(self) -> frozenset[str]:
        return frozenset(self._nodes[node_id].zone for node_id in self.covered_nodes)

    @staticmethod
    def _valid_count(count: object) -> bool:
        return type(count) is int and 0 <= count <= 2

    def _matches(self, state: EpisodeState | None, node_id: str) -> bool:
        node = self._nodes[node_id]
        return bool(
            state is not None and state.node_id == node_id and state.zone == node.zone
            and state.profile_name == node.profile_name
            and len(state.alias_states) == len(node.aliases)
            and {alias for alias, _ in state.alias_states} == set(node.aliases)
        )

    def _adjacent(self, source: SelectedVisit, target: SelectedVisit) -> bool:
        return source.zone == target.zone or target.node_id in self._neighbors[
            source.node_id
        ]

    def reconcile(self, states: tuple[EpisodeState, ...], at: datetime) -> None:
        """Revoke branch/origin authority only; never infer visits from raw levels.

        Clear withdraws branch coverage even at an endpoint, but that endpoint
        remains covered and can continue after OFF. Unknown/mismatched endpoints
        stay located without supplying neighboring authority until fresh evidence.
        Revoked flags never become true again on a timer or an alias callback.
        """
        _utc(at)
        if self._at is not None and at < self._at:
            return
        current = {state.node_id: state for state in states}
        if len(current) != len(states):
            raise ValueError("Selected reconciliation repeats a physical node")
        if any(
            frontier is not None and _utc(frontier) > at for state in states
            for frontier in (state.started_at, state.last_event_at, state.advanced_at)
        ):
            raise ValueError("Selected reconciliation cannot use future episode state")

        def eligible(node_id: str, episode_id: str | None, *, live: bool) -> bool:
            state = current.get(node_id)
            return bool(
                self._matches(state, node_id) and state is not None
                and state.episode_id == episode_id
                and state.status not in {"baseline", "clear", "unavailable"}
                and (not live or state.known_on)
            )

        def prune(visit: SelectedVisit) -> SelectedVisit:
            if visit.branch_active and not eligible(
                visit.node_id, visit.episode_id, live=False,
            ):
                return replace(visit, branch_active=False)
            return visit

        def endpoint_eligible(path: SelectedPath) -> bool:
            endpoint = path.endpoint
            state = current.get(endpoint.node_id)
            return bool(
                path.endpoint_eligible and self._matches(state, endpoint.node_id)
                and state is not None and state.episode_id == endpoint.episode_id
                and state.status not in {"baseline", "unavailable"}
            )

        def bridge_live(node_id: str, source: SelectedSource) -> bool:
            if not source.bridge_eligible:
                return False
            assert source.at is not None and source.episode_id is not None
            state = current.get(node_id)
            return bool(
                self._matches(state, node_id) and state is not None
                and state.episode_id == source.episode_id
                and state.status == "asserted" and state.known_on
                and not state.health_warning and not state.cadence_warning
                and state.started_at == source.at
                and state.traversal_valid_until is not None
            )

        self._paths = _canonical(tuple(
            None if path is None else _normalized_path(
                tuple(map(prune, path.visits)), tuple(map(prune, path.route)),
                tuple(tuple(map(prune, witness)) for witness in path.branch_routes),
                path.spatial_at, path.track_confidence, endpoint_eligible(path),
            ) for path in self._paths
        ))
        updated_sources: dict[str, SelectedSource] = {}
        for node_id, source in self._sources.items():
            consumed = source.consumed or (
                source.origin == "ordinary"
                and not eligible(node_id, source.episode_id, live=True)
            )
            bridge_eligible = bridge_live(node_id, source)
            updated_sources[node_id] = (
                source
                if consumed == source.consumed
                and bridge_eligible == source.bridge_eligible
                else replace(
                    source, consumed=consumed, bridge_eligible=bridge_eligible,
                )
            )
        self._sources = updated_sources
        self._at = at

    def revoke_bridge_eligible(self, node_id: str, episode_id: str) -> None:
        """Revoke bridge eligibility for an episode authorized outside bridging."""
        source = self._sources.get(node_id)
        if (
            source is not None
            and source.episode_id == episode_id
            and source.bridge_eligible
        ):
            self._sources[node_id] = replace(source, bridge_eligible=False)

    def _fresh(self, effect: EpisodeEffect, state: EpisodeState) -> bool:
        if effect.kind not in _KINDS or effect.node_id not in self._nodes:
            return False
        if (not self._matches(state, effect.node_id)
                or effect.zone != state.zone or effect.episode_id != state.episode_id
                or state.started_at != effect.at or state.last_event_at != effect.at
                or (self._at is not None and effect.at < self._at)):
            return False
        generation = _generation(effect.node_id, effect.episode_id, effect.at)
        if generation != state.generation:
            return False
        if effect.kind == "interaction":
            return bool(self._nodes[effect.node_id].interaction_aliases
                        and state.status == "clearing")
        return bool(not self._nodes[effect.node_id].interaction_aliases
                    and state.known_on and state.status == "asserted"
                    and state.cadence_correlated
                    == (effect.kind == "correlated_positive"))

    def _accounted(self, effect: EpisodeEffect) -> bool:
        previous = self._sources[effect.node_id]
        if previous.at is None or previous.episode_id is None:
            return False
        return (effect.at < previous.at or _generation(
            effect.node_id, effect.episode_id, effect.at,
        ) <= _generation(previous.node_id, previous.episode_id, previous.at))

    @staticmethod
    def _visit(effect: EpisodeEffect) -> SelectedVisit:
        return SelectedVisit(effect.node_id, effect.zone, effect.episode_id,
                             effect.at, effect.kind)

    def _eligible_sources(
        self, target: SelectedVisit, states: dict[str, EpisodeState],
    ) -> tuple[tuple[SelectedPath, tuple[SelectedVisit, ...]], ...]:
        """Movement and diagnosis share actual witnessed source prefixes."""
        sources: list[tuple[SelectedPath, tuple[SelectedVisit, ...]]] = []
        for path in self._paths:
            if path is None:
                continue
            endpoint = path.endpoint
            state = states.get(endpoint.node_id)
            # Fresh same-zone evidence may rebind a retained OFF/unknown endpoint.
            usable = endpoint.zone == target.zone or bool(
                path.endpoint_eligible
                and self._matches(state, endpoint.node_id) and state is not None
                and state.episode_id == endpoint.episode_id
                and state.status not in {"baseline", "unavailable"}
            )
            if usable:
                sources.append((path, path.route))
            for index, visit in enumerate(path.route[:-1]):
                if visit.branch_active:
                    sources.append((path, path.route[:index + 1]))
            sources.extend((path, witness) for witness in path.branch_routes)
        return tuple(sources)

    def unsupported_jump(
        self, effect: EpisodeEffect, state: EpisodeState,
        before: tuple[EpisodeState, ...],
    ) -> bool:
        """Read-only candidate, captured before observe consumes this generation.

        No reconstructed route or intermediate visit is returned. The caller must
        still reject this candidate when any legitimate authorization succeeds.
        """
        if (not self._count or effect.kind not in {"positive", "correlated_positive"}
                or not self._fresh(effect, state) or self._accounted(effect)):
            return False
        target = self._visit(effect)
        states = {item.node_id: item for item in before}
        for _path, prefix in self._eligible_sources(target, states):
            source = prefix[-1]
            if self._adjacent(source, target):
                continue
            if any(target.node_id in self._neighbors[middle]
                   for middle in self._neighbors[source.node_id]):
                return True
        return False

    @staticmethod
    def _continuation_tier(
        path: SelectedPath,
        target_zone: str,
        resident_nodes: frozenset[str],
        settled_stay_nodes: frozenset[str],
    ) -> int:
        if path.endpoint.zone == target_zone:
            return 2
        if path.endpoint.node_id in settled_stay_nodes:
            return 0
        if path.endpoint.node_id in resident_nodes:
            return 1
        return 2

    @staticmethod
    def _eviction_tier(
        path: SelectedPath,
        resident_nodes: frozenset[str],
        settled_stay_nodes: frozenset[str],
    ) -> int:
        if path.endpoint.node_id in resident_nodes:
            return 2
        if path.endpoint.node_id in settled_stay_nodes:
            return 1
        return 0

    @staticmethod
    def _branch_beats_endpoint(
        endpoint: SelectedPath,
        ep_tier: int,
        branch: SelectedPath,
        br_tier: int,
    ) -> bool:
        return br_tier > ep_tier and (
            ep_tier == 0
            or branch.track_confidence == "confirmed"
            or endpoint.track_confidence != "confirmed"
        )

    def _continuation(
        self, target: SelectedVisit, states: dict[str, EpisodeState],
        resident_nodes: frozenset[str] = frozenset(),
        settled_stay_nodes: frozenset[str] = frozenset(),
    ) -> tuple[SelectedPath, tuple[SelectedVisit, ...]] | None:
        endpoints: list[SelectedPath] = []
        branches: list[tuple[SelectedPath, tuple[SelectedVisit, ...]]] = []
        for path, prefix in self._eligible_sources(target, states):
            if not self._adjacent(prefix[-1], target):
                continue
            if prefix == path.route:
                endpoints.append(path)
            else:
                branches.append((path, prefix))
        if endpoints:
            residents = [p for p in endpoints if p.endpoint.zone == target.zone]
            if residents:
                latest_resident = max(p.updated_at for p in residents)
                settled_zone = any(
                    self._nodes[node_id].zone == target.zone
                    for node_id in settled_stay_nodes
                )
                incoming = [
                    p for p in endpoints
                    if p.endpoint.zone != target.zone
                    and p.spatial_at > latest_resident
                    and (
                        not settled_zone
                        or states[p.endpoint.node_id].status == "asserted"
                    )
                ]
                if incoming:
                    endpoints = incoming
                    branches = [
                        item for item in branches
                        if item[0].endpoint.zone != target.zone
                    ]
                else:
                    endpoints = residents

        def _branch_key(
            item: tuple[SelectedPath, tuple[SelectedVisit, ...]],
        ) -> tuple[object, ...]:
            return (
                self._continuation_tier(
                    item[0], target.zone, resident_nodes, settled_stay_nodes,
                ),
                item[1][-1].causal_at, item[0].updated_at,
                _path_key(item[0]), item[0].causal_rank(item[1][-1]),
            )

        best_endpoint = max(endpoints, key=lambda path: (
            self._continuation_tier(
                path, target.zone, resident_nodes, settled_stay_nodes,
            ),
            path.updated_at, _path_key(path),
        ), default=None)
        if best_endpoint is not None:
            ep_tier = self._continuation_tier(
                best_endpoint, target.zone, resident_nodes, settled_stay_nodes,
            )
            winning_branches = [
                item for item in branches
                if self._branch_beats_endpoint(
                    best_endpoint,
                    ep_tier,
                    item[0],
                    self._continuation_tier(
                        item[0], target.zone, resident_nodes, settled_stay_nodes,
                    ),
                )
            ]
            if winning_branches:
                return max(winning_branches, key=_branch_key)
            return best_endpoint, best_endpoint.route
        return max(branches, key=_branch_key, default=None)

    def _origin(
        self, target: SelectedVisit, states: dict[str, EpisodeState],
        *, require_fresh: bool = False,
    ) -> SelectedVisit | None:
        candidates: list[SelectedVisit] = []
        for source in self._sources.values():
            if (source.origin != "ordinary" or source.consumed
                    or source.node_id == target.node_id):
                continue
            state = states.get(source.node_id)
            # Same-basis reconciliation already consumed every ineligible origin.
            assert state is not None
            assert source.episode_id is not None and source.at is not None
            if require_fresh and (
                state.traversal_valid_until is None
                or target.at >= state.traversal_valid_until
            ):
                continue
            visit = SelectedVisit(source.node_id, state.zone, source.episode_id,
                                  source.at, "positive")
            if self._adjacent(visit, target):
                candidates.append(visit)
        return max(candidates, key=_visit_key, default=None)

    def _advance_path(
        self, old: SelectedPath, index: int | tuple[SelectedVisit, ...],
        target: SelectedVisit,
    ) -> SelectedPath:
        # Select before history eviction. Only branch exclusion, NOT capacity
        # trimming, banks a main prefix. Saved geometry is never reconstructed.
        prefix = old.route[:index + 1] if isinstance(index, int) else index
        chosen = {v.episode_id for v in prefix}
        route = (*prefix, target)[-_LIMIT:]
        visits = (*old.visits, target)[-_LIMIT:]
        witnesses = (*old.branch_routes, *(
            old.route[:position + 1] for position, visit in enumerate(old.route)
            if visit.episode_id not in chosen and visit.branch_active
            and visit.kind in {"positive", "correlated_positive"}
        ))
        confidence = old.track_confidence
        if target.kind == "positive" and len(route) >= 3:
            a, b, c = route[-3:]
            if (len({a.node_id, b.node_id, c.node_id}) == 3
                    and a.zone != b.zone and b.zone != c.zone):
                confidence = "confirmed"
        spatial_at = (target.causal_at if target.zone != old.endpoint.zone
                      else old.spatial_at)
        return _normalized_path(visits, route, witnesses, spatial_at, confidence)

    def _install_slot(
        self,
        resident_nodes: frozenset[str] = frozenset(),
        settled_stay_nodes: frozenset[str] = frozenset(),
    ) -> int:
        if None in self._paths:
            return self._paths.index(None)
        filled = cast(tuple[SelectedPath, ...], self._paths)
        return min(enumerate(filled), key=lambda item: (
            self._eviction_tier(item[1], resident_nodes, settled_stay_nodes),
            self._weakness(item[1]),
        ))[0]

    def _install(
        self, path: SelectedPath, old: SelectedPath | None = None,
        resident_nodes: frozenset[str] = frozenset(),
        settled_stay_nodes: frozenset[str] = frozenset(),
    ) -> None:
        slots = list(self._paths)
        if old is not None:
            index = slots.index(old)
        else:
            index = self._install_slot(resident_nodes, settled_stay_nodes)
        slots[index] = path
        self._paths = _canonical(tuple(slots))

    @staticmethod
    def _weakness(path: SelectedPath | None) -> tuple[object, ...]:
        if path is None:
            return (0,)
        return (1, path.track_confidence == "confirmed",
            path.spatial_at, _path_key(path))

    def _record(
        self, effect: EpisodeEffect, *, consumed: bool,
        bridge_eligible: bool = False,
    ) -> None:
        origin = {"positive": "ordinary", "correlated_positive": "correlated",
                  "interaction": "interaction"}[effect.kind]
        self._sources[effect.node_id] = SelectedSource(
            effect.node_id, effect.episode_id, effect.at, origin,
            consumed or origin != "ordinary",
            bridge_eligible=bridge_eligible,
        )

    def observe(
        self, effect: EpisodeEffect, state: EpisodeState,
        states: tuple[EpisodeState, ...],
        *, before: tuple[EpisodeState, ...] | None = None,
        resident_nodes: frozenset[str] = frozenset(),
        settled_stay_nodes: frozenset[str] = frozenset(),
        quiet_stay_nodes: frozenset[str] = frozenset(),
    ) -> TraversalAuthorization | None:
        """Select from PRE-event ledger before recording the new target origin.

        The caller must not supply bootstrap observations as live effects. A
        nonmatching/duplicate/flap effect cannot assign a slot or rearm a source.
        Legacy authorization runs only after this returns None, then may be adopted.
        """
        authorization, _ = self.observe_with_bridges(
            effect, state, states, before=before,
            resident_nodes=resident_nodes,
            settled_stay_nodes=settled_stay_nodes,
            quiet_stay_nodes=quiet_stay_nodes,
        )
        return authorization

    def observe_with_bridges(
        self, effect: EpisodeEffect, state: EpisodeState,
        states: tuple[EpisodeState, ...],
        *, before: tuple[EpisodeState, ...] | None = None,
        resident_nodes: frozenset[str] = frozenset(),
        settled_stay_nodes: frozenset[str] = frozenset(),
        quiet_stay_nodes: frozenset[str] = frozenset(),
    ) -> tuple[
        TraversalAuthorization | None,
        tuple[tuple[TraversalAuthorization, str], ...],
    ]:
        """Select M and bridge any eligible live early arrivals T around M."""
        if not self._fresh(effect, state) or self._accounted(effect):
            return None, ()
        current = {item.node_id: item for item in states}
        if len(current) != len(states) or current.get(state.node_id) != state:
            raise ValueError("Selected observation requires the current target state")
        # The engine supplies deadline-reconciled physical states immediately
        # before this input. They preserve only operation-local prior-generation
        # eligibility; final current-state reconciliation occurs before return.
        basis = states if before is None else before
        self.reconcile(basis, effect.at)
        current = {item.node_id: item for item in basis}
        if not self._count:
            self._record(effect, consumed=True)
            self.reconcile(states, effect.at)
            return None, ()
        target = self._visit(effect)
        continuation = self._continuation(
            target, current, resident_nodes, settled_stay_nodes,
        )
        old: SelectedPath | None = None
        source: SelectedVisit | None = None
        if continuation is not None:
            cand_old, cand_prefix = continuation
            fresh_origin: SelectedVisit | None = None
            if (
                self._count >= 2
                and cand_old.endpoint.zone != target.zone
                and cand_old.endpoint.node_id in (
                    quiet_stay_nodes | settled_stay_nodes
                )
            ):
                fresh_origin = self._origin(target, current, require_fresh=True)
            if fresh_origin is not None:
                source = fresh_origin
                path = SelectedPath(
                    (fresh_origin, target), (fresh_origin, target), target.at,
                )
            else:
                old, prefix = cand_old, cand_prefix
                source = prefix[-1]
                path = self._advance_path(old, prefix, target)
        else:
            source = self._origin(target, current)
            if source is not None:
                path = SelectedPath((source, target), (source, target), target.at)
            elif effect.kind == "interaction":
                path = SelectedPath((target,), (target,), target.at)
            else:
                can_bridge = bool(
                    not state.health_warning
                    and not state.cadence_warning
                    and state.traversal_valid_until is not None
                    and effect.at < state.traversal_valid_until
                )
                self._record(
                    effect, consumed=False, bridge_eligible=can_bridge,
                )
                self.reconcile(states, effect.at)
                return None, ()
        authorization = TraversalAuthorization(
            effect.node_id, effect.zone, effect.episode_id, effect.at,
            True, "selected_path", track_confidence=path.track_confidence,
            path_node_ids=tuple(v.node_id for v in path.route[-3:]),
            provenance_kind="selected_path",
            selected_source_episode_ids=() if source is None else (source.episode_id,),
        )
        self._install(path, old, resident_nodes, settled_stay_nodes)
        if source is not None:
            record = self._sources[source.node_id]
            if record.episode_id == source.episode_id:
                self._sources[source.node_id] = replace(
                    record, consumed=True, bridge_eligible=False,
                )
        self._record(effect, consumed=True)
        self.reconcile(states, effect.at)
        bridged: list[tuple[TraversalAuthorization, str]] = []
        if effect.kind in {"positive", "correlated_positive"} and source is not None:
            m_path = next(
                candidate for candidate in self._paths
                if candidate is not None
                and candidate.endpoint.episode_id == effect.episode_id
            )
            m_prefix = m_path.route
            covered = self.covered_nodes
            final_states = {item.node_id: item for item in states}
            candidates: list[tuple[datetime, str, SelectedSource]] = []
            for neighbor_id in self._neighbors[effect.node_id]:
                if (
                    neighbor_id in covered
                    or neighbor_id in self._neighbors[source.node_id]
                    or self._nodes[neighbor_id].zone in {effect.zone, source.zone}
                ):
                    continue
                src = self._sources[neighbor_id]
                if not src.bridge_eligible:
                    continue
                assert src.episode_id is not None and src.at is not None
                cand_state = final_states[neighbor_id]
                assert cand_state.traversal_valid_until is not None
                if (
                    not source.causal_at <= src.at <= effect.at
                    or effect.at - src.at > EARLY_ARRIVAL_BRIDGE_WINDOW
                    or effect.at >= cand_state.traversal_valid_until
                ):
                    continue
                candidates.append((src.at, neighbor_id, src))
            candidates.sort(key=lambda item: (item[0], item[1]))
            for src_at, neighbor_id, src in candidates[:_LIMIT]:
                assert src.episode_id is not None
                visit_kind = (
                    "positive" if src.origin == "ordinary"
                    else "correlated_positive"
                )
                bridged_visit = SelectedVisit(
                    neighbor_id, self._nodes[neighbor_id].zone, src.episode_id,
                    src_at, visit_kind, branch_active=True,
                    bridged_at=effect.at,
                )
                next_path = self._advance_path(m_path, m_prefix, bridged_visit)
                self._install(
                    next_path, m_path, resident_nodes, settled_stay_nodes,
                )
                m_path = next_path
                self._sources[neighbor_id] = replace(
                    src, consumed=True, bridge_eligible=False,
                )
                bridged.append((
                    TraversalAuthorization(
                        neighbor_id, bridged_visit.zone,
                        bridged_visit.episode_id, effect.at, True,
                        "early_arrival_bridge",
                        track_confidence=next_path.track_confidence,
                        path_node_ids=tuple(v.node_id for v in next_path.route[-3:]),
                        provenance_kind="early_arrival_bridge",
                        selected_source_episode_ids=(effect.episode_id,),
                    ),
                    visit_kind,
                ))
        return authorization, tuple(bridged)

    def adopt(
        self, effect: EpisodeEffect, state: EpisodeState,
        authorization: TraversalAuthorization,
        *, resident_nodes: frozenset[str] = frozenset(),
        settled_stay_nodes: frozenset[str] = frozenset(),
    ) -> None:
        """Record an independently authorized ordinary target, not its token past.

        Correlation/prediction cannot create a new selected slot. The just-recorded
        ordinary pending origin proves observe ran first and returned None. Its
        consumption also makes adoption idempotent after replacement or restart.
        """
        if (not self._count or not self._fresh(effect, state)
            or effect.kind != "positive"):
            return
        source = self._sources[effect.node_id]
        if (source.episode_id != effect.episode_id or source.consumed
                or source.origin != "ordinary" or self._at != effect.at
                or not authorization.authorized
                or authorization.reason in {
                    "selected_path", "prediction_authorized",
                    "early_arrival_bridge",
                }
                or authorization.provenance_kind in {
                    "selected_path", "prediction", "early_arrival_bridge",
                }
                or authorization.target_node_id != effect.node_id
                or authorization.target_zone != effect.zone
                or authorization.target_episode_id != effect.episode_id
                or authorization.authorized_at != effect.at):
            return
        target = self._visit(effect)
        self._install(
            SelectedPath((target,), (target,), target.at),
            resident_nodes=resident_nodes,
            settled_stay_nodes=settled_stay_nodes,
        )
        self._record(effect, consumed=True, bridge_eligible=False)

    def set_count(self, count: int, at: datetime) -> None:
        """Invalid counts retain N; reduction is not an observed departure."""
        _utc(at)
        if not self._valid_count(count) or (self._at is not None and at < self._at):
            return
        slots = list(self._paths)
        while len(slots) > count:
            index = min(range(len(slots)), key=lambda i: self._weakness(slots[i]))
            slots.pop(index)
        slots.extend([None] * (count - len(slots)))
        self._paths = _canonical(tuple(slots))
        self._count = count
        self._at = at
        if not count:
            self._sources = {
                key: replace(source, consumed=True, bridge_eligible=False)
                if source.origin != "none" else source
                for key, source in self._sources.items()
            }

    def restore(
        self, paths: tuple[SelectedPath | None, ...],
        sources: tuple[SelectedSource, ...], at: datetime,
    ) -> None:
        """Validate the entire snapshot before replacing any reducer state.

        Episode-state reconciliation is a separate revoke-only step, so map/raw
        mismatches cannot manufacture a visit while restoring held endpoints.
        """
        _utc(at)
        if (type(paths) is not tuple or len(paths) != self._count
                or any(p is not None and not isinstance(p, SelectedPath) for p in paths)
                or type(sources) is not tuple
                or any(not isinstance(s, SelectedSource) for s in sources)):
            raise ValueError("Selected snapshot cardinality or record type is invalid")
        if (tuple(s.node_id for s in sources) != tuple(sorted(self._nodes))
                or paths != _canonical(paths)):
            raise ValueError("Selected snapshot node set or ordering is invalid")
        records = {s.node_id: s for s in sources}
        for source in sources:
            source.__post_init__()
            if source.origin != "none" and (
                (source.origin == "interaction")
                != bool(self._nodes[source.node_id].interaction_aliases)
            ):
                raise ValueError("Selected source physical class disagrees with map")
            if source.at is not None and source.at > at:
                raise ValueError("Selected source occurs after restore")
            if not self._count and source.origin != "none" and (
                not source.consumed or source.bridge_eligible
            ):
                raise ValueError("Count zero cannot retain usable origins")
        accounted: set[str] = set()
        occurrences: dict[tuple[str, int], str] = {}
        chronology: dict[str, dict[int, tuple[datetime, datetime]]] = {
            source.node_id: {
                _generation(source.node_id, source.episode_id, source.at): (
                    source.at, source.at,
                ),
            } for source in sources
            if source.episode_id is not None and source.at is not None
        }
        for path in paths:
            if path is None:
                continue
            path.__post_init__()
            if path.updated_at > at:
                raise ValueError("Selected path occurs after restore")
            local: set[str] = set()
            for visit in path.occurrences:
                visit.__post_init__()
                node = self._nodes.get(visit.node_id)
                if node is None or node.zone != visit.zone:
                    raise ValueError("Selected visit is incompatible with map")
                if (visit.kind == "interaction") != bool(node.interaction_aliases):
                    raise ValueError("Selected visit physical class disagrees with map")
                if visit.episode_id in accounted:
                    raise ValueError("One observation cannot belong to multiple paths")
                local.add(visit.episode_id)
                source = records[visit.node_id]
                if source.episode_id is None or source.at is None:
                    raise ValueError("Selected visit lacks its consumption ledger")
                generation = _generation(visit.node_id, visit.episode_id, visit.at)
                latest = _generation(source.node_id, source.episode_id, source.at)
                chronology[visit.node_id][generation] = (visit.at, visit.causal_at)
                identity = visit.node_id, generation
                if (occurrences.setdefault(identity, visit.episode_id)
                    != visit.episode_id):
                    raise ValueError("Selected generation has conflicting occurrences")
                if latest < generation or source.at < visit.at:
                    raise ValueError("Selected visit is newer than its source ledger")
                if latest > generation and (
                    visit.branch_active
                    or (visit == path.endpoint and path.endpoint_eligible)
                ):
                    raise ValueError("Superseded generation cannot supply authority")
                if latest == generation and (
                    source.episode_id != visit.episode_id or not source.consumed
                    or source.bridge_eligible
                    or source.origin != {"positive": "ordinary",
                                         "correlated_positive": "correlated",
                                         "interaction": "interaction"}[visit.kind]
                ):
                    raise ValueError("Selected visit is not accounted by its ledger")
            accounted.update(local)
            if any(not self._adjacent(a, b)
                   for witness in (path.route, *path.branch_routes)
                   for a, b in zip(witness, witness[1:], strict=False)):
                raise ValueError("Selected route contains an unobserved graph edge")
        for times in chronology.values():
            ordered_pairs = [times[generation] for generation in sorted(times)]
            ats = [pair[0] for pair in ordered_pairs]
            causals = [pair[1] for pair in ordered_pairs]
            if ats != sorted(ats) or causals != sorted(causals):
                raise ValueError("Selected generation chronology differs across paths")
        _validate_causal_order(tuple(
            sequence for path in paths if path is not None
            for sequence in (path.visits, path.route, *path.branch_routes)
        ))
        self._paths = paths
        self._sources = records
        self._at = at


def _object(value: object, keys: set[str]) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError("Selected JSON record has missing or unexpected fields")
    return cast(dict[str, object], value)


def _array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("Selected JSON collection must be a list")
    return value


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Selected JSON timestamp must be an ISO string")
    try:
        return _utc(datetime.fromisoformat(value))
    except ValueError as exc:
        raise ValueError("Selected JSON timestamp must be aware UTC") from exc


def _boolean(value: object) -> bool:
    if type(value) is not bool:
        raise ValueError("Selected JSON flag must be boolean")
    return value


def _decode_visit(value: object) -> SelectedVisit:
    data = _object(value, {
        "node_id", "zone", "episode_id", "at", "kind", "branch_active",
        "bridged_at",
    })
    return SelectedVisit(
        _text(data["node_id"]), _text(data["zone"]),
        _text(data["episode_id"]), _timestamp(data["at"]),
        _text(data["kind"]), _boolean(data["branch_active"]),
        None if data["bridged_at"] is None else _timestamp(data["bridged_at"]),
    )


def decode_paths(value: object) -> tuple[SelectedPath | None, ...]:
    """Strict JSON leaves; map/count/ledger validation belongs to restore."""
    raw = _array(value)
    if len(raw) > 2:
        raise ValueError("Selected JSON paths are not bounded and canonical")
    # Preflight EVERY raw cardinality before decoding even the first leaf.
    for item in raw:
        if item is None:
            continue
        data = _object(item, {
            "visits", "route", "spatial_at", "track_confidence", "endpoint_eligible",
            "branch_routes",
        })
        branches = _array(data["branch_routes"])
        if len(branches) > 3:
            raise ValueError("Selected overlap requires at most three witnesses")
        for records in (data["visits"], data["route"], *branches):
            if not 1 <= len(_array(records)) <= _LIMIT:
                raise ValueError("Selected history and route require 1..4 visits")
    result: list[SelectedPath | None] = []
    for item in raw:
        if item is None:
            result.append(None)
            continue
        data = _object(item, {
            "visits", "route", "spatial_at", "track_confidence", "endpoint_eligible",
            "branch_routes",
        })
        result.append(SelectedPath(
            tuple(_decode_visit(v) for v in _array(data["visits"])),
            tuple(_decode_visit(v) for v in _array(data["route"])),
            _timestamp(data["spatial_at"]), _text(data["track_confidence"]),
            _boolean(data["endpoint_eligible"]),
            tuple(tuple(_decode_visit(v) for v in _array(witness))
                for witness in _array(data["branch_routes"])),
        ))
    paths = tuple(result)
    if len(paths) > 2 or paths != _canonical(paths):
        raise ValueError("Selected JSON paths are not bounded and canonical")
    return paths


def decode_sources(value: object) -> tuple[SelectedSource, ...]:
    """Decode one canonical consumption record per node, never infer an origin."""
    result: list[SelectedSource] = []
    for item in _array(value):
        data = _object(item, {
            "node_id", "episode_id", "at", "origin", "consumed",
            "bridge_eligible",
        })
        result.append(SelectedSource(
            _text(data["node_id"]),
            None if data["episode_id"] is None else _text(data["episode_id"]),
            None if data["at"] is None else _timestamp(data["at"]),
            _text(data["origin"]), _boolean(data["consumed"]),
            _boolean(data["bridge_eligible"]),
        ))
    ids = tuple(item.node_id for item in result)
    if ids != tuple(sorted(set(ids))):
        raise ValueError("Selected JSON sources must have unique canonical node order")
    return tuple(result)
