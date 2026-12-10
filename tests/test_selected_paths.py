"""Synthetic pure-reducer proofs for REQ-PATH-001..004/PATH-STATE-001.

These are not incident captures or public-light assertions. Effects explicitly
represent deduplicated real observations; bootstrap tests deliberately omit
observe. The frozen September 10 runtime replay remains a separate integration
gate. No engine, policy, token, persistence, or shared-type behavior is patched.
"""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from itertools import permutations
from typing import Any

import pytest

from custom_components.predictive_controls.model import PredictiveMap
from custom_components.predictive_controls.zone_model.episodes import PhysicalEpisodes
from custom_components.predictive_controls.zone_model.profiles import (
    build_physical_nodes,
)
from custom_components.predictive_controls.zone_model.selected_paths import (
    SelectedPath,
    SelectedPaths,
    SelectedSource,
    SelectedVisit,
    decode_paths,
    decode_sources,
)
from custom_components.predictive_controls.zone_model.types import (
    EpisodeEffect,
    EpisodeState,
    SensorInput,
    TraversalAuthorization,
)

pytestmark = pytest.mark.target_model
NOW = datetime(2026, 9, 12, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


def graph(
    edges: tuple[tuple[str, str], ...] = (
        ("a", "b"), ("b", "c"), ("c", "d"), ("d", "e"),
        ("a", "x"), ("x", "y"), ("y", "z"),
    ),
) -> PredictiveMap:
    names = {name for edge in edges for name in edge} | {"presence", "press"}
    return PredictiveMap.from_mapping({"nodes": {
        name: {
            "zone": "c" if name in {"presence", "press"} else name,
            "role": "room_occupancy",
            "entities": {"interaction": "event.press"} if name == "press"
            else {"mmwave": f"binary_sensor.{name}"},
            "adjacent": sorted({b if a == name else a for a, b in edges
                                if name in (a, b)}),
        } for name in sorted(names)
    }})


class Scene:
    """Explicit synthetic deduplicated effects, independent of elapsed profiles."""

    def __init__(
        self, count: int = 2, predictive_map: PredictiveMap | None = None,
    ) -> None:
        self.map = predictive_map or graph()
        self.nodes = build_physical_nodes(self.map).nodes
        self.reducer = SelectedPaths(self.map, self.nodes, count)
        self.states = {s.node_id: s for s in PhysicalEpisodes(self.nodes).states}

    @property
    def current(self) -> tuple[EpisodeState, ...]:
        return tuple(self.states[key] for key in sorted(self.states))

    @property
    def located(self) -> tuple[SelectedPath, ...]:
        return tuple(p for p in self.reducer.paths if p is not None)

    def fact(
        self, node: str, seconds: float, kind: str = "positive",
        *, traversal_seconds: float | None = 180.0,
    ) -> tuple[EpisodeEffect, EpisodeState]:
        previous = self.states[node]
        generation = previous.generation + 1
        episode_id = f"{node}:{generation}:{at(seconds).isoformat()}"
        state = replace(
            previous, generation=generation, episode_id=episode_id,
            started_at=at(seconds), last_event_at=at(seconds), advanced_at=at(seconds),
            traversal_valid_until=(
                None if traversal_seconds is None
                else at(seconds + traversal_seconds)
            ),
            status="clearing" if kind == "interaction" else "asserted",
            alias_states=tuple((alias, "unknown" if kind == "interaction" else "on")
                               for alias, _ in previous.alias_states),
            clear_emitted=False, cadence_correlated=kind == "correlated_positive",
        )
        self.states[node] = state
        return EpisodeEffect(node, state.zone, episode_id, kind, at(seconds)), state

    def send(
        self, node: str, seconds: float, kind: str = "positive",
        *, resident_nodes: frozenset[str] = frozenset(),
        settled_stay_nodes: frozenset[str] = frozenset(),
        quiet_stay_nodes: frozenset[str] = frozenset(),
        traversal_seconds: float | None = 180.0,
    ) -> TraversalAuthorization | None:
        effect, state = self.fact(
            node, seconds, kind, traversal_seconds=traversal_seconds,
        )
        return self.reducer.observe(
            effect, state, self.current, resident_nodes=resident_nodes,
            settled_stay_nodes=settled_stay_nodes,
            quiet_stay_nodes=quiet_stay_nodes,
        )

    def clear(self, node: str, seconds: float, status: str = "clear") -> None:
        self.states[node] = replace(
            self.states[node], status=status, clear_emitted=status == "clear",
            last_event_at=at(seconds), advanced_at=at(seconds),
            alias_states=tuple(
                (alias, "unavailable" if status == "unavailable" else "off")
                for alias, _ in self.states[node].alias_states
            ),
        )
        self.reducer.reconcile(self.current, at(seconds))

    def restart(self, seconds: float) -> None:
        raw_paths, raw_sources = wire(self.reducer)
        restored = SelectedPaths(self.map, self.nodes, len(self.reducer.paths))
        restored.restore(
            decode_paths(raw_paths), decode_sources(raw_sources), at(seconds),
        )
        assert restored.paths == self.reducer.paths
        assert restored.sources == self.reducer.sources
        self.reducer = restored
        self.reducer.reconcile(self.current, at(seconds))


def wire(reducer: SelectedPaths) -> tuple[list[Any], list[Any]]:
    raw = json.loads(json.dumps([
        [None if p is None else asdict(p) for p in reducer.paths],
        [asdict(s) for s in reducer.sources],
    ], default=lambda value: value.isoformat()))
    return raw[0], raw[1]


@pytest.mark.parametrize("protected,source", (
    (frozenset(), "z"), (frozenset({"z"}), "c"), (frozenset({"c", "z"}), "z"),
))
def test_resident_preference_only_ranks_compatible_paths_without_new_slots(
    protected: frozenset[str], source: str,
) -> None:
    scene = Scene(predictive_map=graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"),
        ("c", "t"), ("z", "t"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds)
    authorization = scene.send("t", 6, resident_nodes=protected)
    assert authorization is not None
    assert authorization.path_node_ids[-2:] == (source, "t")
    assert len(scene.located) == 2
    assert sum(path.endpoint.node_id == "t" for path in scene.located) == 1


def test_resident_preference_preserves_existing_incoming_priority() -> None:
    model = graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"),
        ("c", "t"), ("z", "t"),
    ))
    model.nodes["t"] = replace(model.nodes["t"], zone="c")
    scene = Scene(predictive_map=model)
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds)
    authorization = scene.send("t", 6, resident_nodes=frozenset({"z"}))
    assert authorization is not None
    assert authorization.path_node_ids[-2:] == ("z", "t")


@pytest.mark.parametrize("adoption", (False, True))
def test_resident_preference_protects_independent_installation(adoption: bool) -> None:
    scene = Scene(predictive_map=graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"), ("r", "s"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds)
    protected = frozenset({"c"})
    if adoption:
        effect, state = scene.fact("r", 6)
        assert scene.reducer.observe(effect, state, scene.current) is None
        scene.reducer.adopt(effect, state, TraversalAuthorization(
            "r", "r", effect.episode_id, at(6), True, "adjacent",
            track_confidence="provisional", path_node_ids=("r",),
            provenance_kind="adjacent",
        ), resident_nodes=protected)
    else:
        scene.send("r", 6)
        scene.send("s", 7, resident_nodes=protected)
    assert len(scene.located) == 2
    assert any(path.endpoint.node_id == "c" for path in scene.located)
    assert not any(path.endpoint.node_id == "z" for path in scene.located)


def test_resident_preference_does_not_change_count_reduction() -> None:
    scene = Scene(predictive_map=graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds, resident_nodes=frozenset({"c"}))
    scene.reducer.set_count(1, at(8))
    assert len(scene.located) == 1 and scene.located[0].endpoint.node_id == "z"


@pytest.mark.parametrize("count", (0, 1, 2))
def test_exact_slot_and_per_node_ledger_cardinality(count: int) -> None:
    scene = Scene(count)
    assert scene.reducer.paths == (None,) * count
    assert tuple(s.node_id for s in scene.reducer.sources) == tuple(sorted(
        scene.states,
    ))
    assert all(s.origin == "none" for s in scene.reducer.sources)
    assert scene.reducer.covered_nodes == scene.reducer.covered_zones == frozenset()
    scene.restart(0)


@pytest.mark.parametrize("count", (1, 2))
@pytest.mark.parametrize("age", (180, 300, 7200, 86400))
@pytest.mark.parametrize("restart", (False, True))
def test_ordinary_live_origin_pairs_without_ttl(
    count: int, age: int, restart: bool,
) -> None:
    scene = Scene(count)
    assert scene.send("a", 0) is None
    if restart:
        scene.restart(age)
    auth = scene.send("b", age, "correlated_positive")
    assert auth is not None and auth.authorized
    assert auth.reason == auth.provenance_kind == "selected_path"
    assert not auth.source_tokens and not auth.new_uses
    assert not auth.equivalent_confirmed_strength
    assert auth.path_node_ids == ("a", "b")
    assert auth.track_confidence == "provisional"
    assert auth.selected_source_episode_ids == (scene.states["a"].episode_id,)
    assert auth.target_episode_id == scene.states["b"].episode_id
    assert len(scene.located) == 1
    assert scene.reducer.covered_zones == frozenset({"a", "b"})
    # Coverage does not constitute retroactive source acquisition: only B gets auth.
    assert auth.target_zone == "b"
    scene.restart(age)


@pytest.mark.parametrize("count", (1, 2))
@pytest.mark.parametrize("order", tuple(permutations(("a", "b", "c"))))
def test_all_clear_orders_retain_endpoint_not_prior_branches(
    count: int, order: tuple[str, ...],
) -> None:
    scene = Scene(count)
    scene.send("a", 0)
    scene.send("b", 1)
    scene.send("c", 2)
    cleared: set[str] = set()
    for index, node in enumerate(order):
        scene.clear(node, 10 + 2 * index, "clearing")
        expected = frozenset(({"a", "b", "c"} - cleared) | {"c"})
        assert scene.reducer.covered_nodes == expected
        scene.clear(node, 11 + 2 * index)
        cleared.add(node)
        expected = frozenset(({"a", "b", "c"} - cleared) | {"c"})
        assert scene.reducer.covered_nodes == expected
        assert tuple(v.node_id for v in scene.located[0].route) == ("a", "b", "c")
    scene.restart(86400)
    assert scene.reducer.covered_nodes == frozenset({"c"})
    auth = scene.send("d", 86401)
    assert auth is not None and auth.path_node_ids == ("b", "c", "d")
    assert scene.reducer.covered_nodes == frozenset({"d"})


def test_middle_clear_does_not_invent_an_a_to_c_edge() -> None:
    scene = Scene(1)
    for seconds, node in enumerate(("a", "b", "c")):
        scene.send(node, seconds)
    scene.clear("b", 3)
    assert scene.reducer.covered_nodes == frozenset({"a", "c"})
    assert tuple(v.node_id for v in scene.located[0].route) == ("a", "b", "c")
    scene.restart(4)
    assert scene.send("x", 5) is not None
    assert tuple(v.node_id for v in scene.located[0].route) == ("a", "x")
    assert scene.reducer.covered_nodes == frozenset({"a", "c", "x"})
    witness, = scene.located[0].branch_routes
    assert tuple(v.node_id for v in witness) == ("a", "b", "c")
    assert not witness[1].branch_active


def test_branch_truncation_retires_suffix_and_keeps_self_contained_route() -> None:
    scene = Scene(2)
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds)
    path = scene.located[0]
    assert tuple(v.node_id for v in path.visits) == ("c", "x", "y", "z")
    assert tuple(v.node_id for v in path.route) == ("a", "x", "y", "z")
    assert path.visits[0].branch_active
    scene.restart(6)
    # C is still retained pre-input; D may use it even as appending D evicts C.
    auth = scene.send("d", 7)
    assert auth is not None and auth.path_node_ids == ("b", "c", "d")
    assert auth.selected_source_episode_ids == (scene.states["c"].episode_id,)
    assert tuple(v.node_id for v in scene.located[0].route) == ("a", "b", "c", "d")
    assert len(scene.located) == 1
    scene.restart(7)
    # Independent control: the newly valid D changes the main route above.
    scene = Scene(2)
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds)
    scene.clear("c", 6)  # Otherwise the newer supported C correctly wins B.
    scene.restart(6)
    # A's original occurrence remains an eligible self-contained route source.
    auth = scene.send("b", 8)
    assert auth is not None and auth.path_node_ids == ("a", "b")
    assert tuple(v.node_id for v in scene.located[0].route) == ("a", "b")
    assert scene.located[0].route[0].at == at(0)
    scene.restart(9)


@pytest.mark.parametrize("retirement", ("history", "clear", "superseded"))
def test_retired_saved_tip_cannot_reseed_from_raw_on(retirement: str) -> None:
    scene = Scene(2)
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds)
    original = scene.states["c"]
    assert scene.located[0].branch_routes[-1][-1].episode_id == original.episode_id
    if retirement == "history":
        assert scene.send("y", 6) is not None
    elif retirement == "clear":
        scene.clear("c", 6)
    else:
        scene.fact("c", 6)  # New physical generation, not a selected observation.
        scene.reducer.reconcile(scene.current, at(6))
    assert all(witness[-1].node_id != "c" for witness
               in scene.located[0].branch_routes)
    assert scene.states["c"].known_on is (retirement != "clear")
    scene.restart(7)
    assert scene.send("d", 8) is None
    assert len(scene.located) == 1


def test_bounded_prefix_cannot_reseed_from_still_on_generation() -> None:
    scene = Scene(2)
    for seconds, node in enumerate(("a", "b", "c", "d", "e")):
        scene.send(node, seconds)
    assert tuple(v.node_id for v in scene.located[0].route) == ("b", "c", "d", "e")
    scene.restart(86400)
    assert scene.states["a"].known_on
    assert scene.send("x", 86401) is None
    assert len(scene.located) == 1


def test_endpoint_continuation_precedes_older_compatible_branch() -> None:
    scene = Scene(1, graph((("a", "b"), ("b", "c"), ("c", "d"), ("a", "d"))))
    for seconds, node in enumerate(("a", "b", "c", "d")):
        scene.send(node, seconds)
    assert tuple(v.node_id for v in scene.located[0].route) == ("a", "b", "c", "d")


@pytest.mark.parametrize("count", (1, 2))
def test_independent_paths_overlap_converge_then_only_one_splits(count: int) -> None:
    scene = Scene(count, graph((
        ("a", "b"), ("b", "c"), ("b", "f"), ("f", "g"), ("g", "c"),
        ("x", "y"), ("y", "c"), ("c", "d"),
    )))
    for seconds, node in enumerate(("a", "b", "x", "y", "c")):
        scene.send(node, seconds)
    assert len(scene.located) == count
    if count == 2:
        assert {p.endpoint.node_id for p in scene.located} == {"b", "c"}
    # Resident evidence must not manufacture another occupant in C.
    scene.send("presence", 5)
    assert len(scene.located) == count
    assert sum(p.endpoint.zone == "c" for p in scene.located) == 1
    # Independently newer movement approaches C from the other path at count2.
    scene.send("f", 6)
    scene.send("g", 7)
    scene.send("c", 8)
    assert sum(p.endpoint.zone == "c" for p in scene.located) == count
    scene.restart(8)
    before = scene.reducer.paths
    scene.send("d", 9)
    assert sum(p.endpoint.zone == "c" for p in scene.located) == count - 1
    assert sum(p.endpoint.zone == "d" for p in scene.located) == 1
    if count == 2:
        assert sum(p in before for p in scene.reducer.paths) == 1


def test_same_zone_interaction_and_presence_do_not_fill_unlocated_slot() -> None:
    scene = Scene(2)
    assert scene.send("press", 0, "interaction") is not None
    assert scene.send("presence", 1) is not None
    assert scene.send("c", 2) is not None
    assert len(scene.located) == 1 and scene.reducer.paths[-1] is None
    assert scene.located[0].track_confidence == "provisional"
    assert scene.located[0].spatial_at == at(0)
    assert scene.located[0].updated_at == at(2)
    assert all(s.consumed for s in scene.reducer.sources if s.origin != "none")


def test_distinct_same_zone_sensors_can_pair_but_not_confirm() -> None:
    scene = Scene(2)
    assert scene.send("presence", 0) is None
    auth = scene.send("c", 1)
    assert auth is not None and auth.path_node_ids == ("presence", "c")
    assert len(scene.located) == 1
    assert scene.send("press", 2, "interaction") is not None
    assert scene.located[0].track_confidence == "provisional"


def test_correlated_origins_never_seed_and_targets_never_promote() -> None:
    scene = Scene(2)
    assert scene.send("a", 0, "correlated_positive") is None
    assert scene.send("b", 1) is None
    assert not scene.located
    assert scene.send("c", 2, "correlated_positive") is not None
    auth = scene.send("d", 3, "correlated_positive")
    assert auth is not None and auth.track_confidence == "provisional"
    auth = scene.send("e", 4)
    assert auth is not None and auth.track_confidence == "confirmed"


def test_backtracking_duplicates_preserve_real_edges_without_confirmation() -> None:
    scene = Scene(1)
    for seconds in range(30):
        scene.send("a" if seconds % 2 == 0 else "b", seconds)
        if seconds:
            path = scene.located[0]
            assert path.track_confidence == "provisional"
            assert len(path.visits) <= 4 and len(path.route) <= 4
            assert path.endpoint.node_id == ("a" if seconds % 2 == 0 else "b")
            assert len({v.episode_id for v in path.route}) == len(path.route)
    assert tuple(v.node_id for v in scene.located[0].route) == ("a", "b", "a", "b")
    scene.restart(30)


@pytest.mark.parametrize("status", ("clear", "unavailable"))
def test_revoked_origin_cannot_recover_from_alias_or_timer(status: str) -> None:
    scene = Scene()
    scene.send("a", 0)
    original = scene.states["a"]
    scene.clear("a", 1, status)
    scene.states["a"] = replace(original, last_event_at=at(2))
    scene.reducer.reconcile(scene.current, at(2))
    scene.restart(3)
    assert scene.send("b", 4) is None
    assert not scene.located


def test_unknown_endpoint_stays_covered_but_cannot_authorize_neighbor() -> None:
    scene = Scene(1)
    scene.send("a", 0)
    scene.send("b", 1)
    scene.clear("a", 2)
    scene.clear("b", 3, "unavailable")
    assert scene.reducer.covered_nodes == frozenset({"b"})
    assert scene.send("c", 4) is None
    assert scene.send("b", 5) is not None  # Real new exact endpoint occurrence.
    assert scene.located[0].endpoint.at == at(5)


def test_mismatched_aliases_revoke_branches_but_preserve_endpoint() -> None:
    scene = Scene(1)
    scene.send("a", 0)
    scene.send("b", 1)
    for node in ("a", "b"):
        scene.states[node] = replace(
            scene.states[node], alias_states=(("binary_sensor.wrong", "on"),),
        )
    scene.reducer.reconcile(scene.current, at(2))
    assert scene.reducer.covered_nodes == frozenset({"b"})
    assert scene.send("c", 3) is None
    scene.restart(3)


@pytest.mark.parametrize("count", (1, 2))
def test_bootstrap_without_observe_never_creates_origin(count: int) -> None:
    scene = Scene(count)
    scene.fact("a", 0)  # Raw startup level is not sent to the reducer.
    scene.reducer.reconcile(scene.current, at(0))
    scene.restart(86400)
    assert all(s.origin == "none" for s in scene.reducer.sources)
    assert scene.send("b", 86401) is None
    assert not scene.located


def test_alias_flap_timer_duplicate_and_stale_inputs_cannot_add_visits() -> None:
    scene = Scene()
    effect, state = scene.fact("a", 0)
    assert scene.reducer.observe(effect, state, scene.current) is None
    before = scene.reducer.sources
    for kind in (
        "positive", "correlated_flap_ignored", "correlated_continuity_authorized",
    ):
        result = scene.reducer.observe(replace(effect, kind=kind), state, scene.current)
        assert result is None
    assert scene.reducer.sources == before
    scene.send("b", 1)
    before_paths = scene.reducer.paths
    before_sources = scene.reducer.sources
    scene.reducer.observe(effect, state, scene.current)
    scene.reducer.reconcile(scene.current, at(86400))
    assert scene.reducer.paths == before_paths
    assert scene.reducer.sources == before_sources


def test_real_episode_alias_callbacks_do_not_seed_an_extra_path() -> None:
    mapping = PredictiveMap.from_mapping({"nodes": {
        "a": {"entities": {"mmwave": "binary_sensor.a",
                   "presence": "binary_sensor.alias"},
              "adjacent": ["b"]},
        "b": {"entities": {"mmwave": "binary_sensor.b"}, "adjacent": ["a"]},
    }})
    nodes = build_physical_nodes(mapping).nodes
    episodes = PhysicalEpisodes(nodes)
    selected = SelectedPaths(mapping, nodes, 2)
    for seconds, alias in enumerate(("a", "alias", "b")):
        update = episodes.observe(SensorInput(
            f"binary_sensor.{alias}", "on", at(seconds),
        ))
        for effect in update.effects:
            selected.observe(effect, update.state, episodes.states)
    assert len([p for p in selected.paths if p is not None]) == 1
    assert selected.paths[-1] is None


def test_count_changes_add_u_remove_u_then_weakest_and_never_bank_zero() -> None:
    scene = Scene(1)
    scene.send("a", 0)
    scene.send("b", 1)
    path = scene.located[0]
    scene.reducer.set_count(2, at(2))
    assert tuple(scene.reducer.paths) == (path, None)
    scene.reducer.set_count(1, at(3))
    assert tuple(scene.reducer.paths) == (path,)
    for bad in (True, False, -1, 3, 1.5, None, "2"):
        scene.reducer.set_count(bad, at(4))  # type: ignore[arg-type]
        assert tuple(scene.reducer.paths) == (path,)
    scene.reducer.set_count(0, at(5))
    assert not scene.reducer.paths and not scene.reducer.covered_zones
    assert scene.send("c", 6) is None
    scene.restart(7)
    scene.reducer.set_count(2, at(8))
    assert tuple(scene.reducer.paths) == (None, None)
    assert scene.send("d", 9) is None  # Neither consumed B nor count0 C can seed.
    assert scene.send("e", 10) is not None
    assert len(scene.located) == 1


def test_independent_pair_replaces_weakest_oldest_not_lone_remote_ping() -> None:
    scene = Scene(2, graph((("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"))))
    scene.send("a", 0)
    scene.send("b", 1)
    scene.send("c", 2)  # Confirmed, older slot.
    scene.send("x", 3)
    scene.send("y", 4)  # Provisional, newer slot.
    scene.reducer.set_count(1, at(5))
    assert scene.located[0].endpoint.node_id == "c"  # Strength before recency.
    # Retiring X/Y cannot rearm their still-on generations.
    assert scene.send("z", 6) is None
    assert scene.located[0].endpoint.node_id == "c"
    assert scene.send("y", 7) is not None  # A new independent pair Z->Y replaces it.
    assert scene.located[0].endpoint.node_id == "y"


def legacy(effect: EpisodeEffect, **changes: Any) -> TraversalAuthorization:
    return TraversalAuthorization(**{
        "target_node_id": effect.node_id, "target_zone": effect.zone,
        "target_episode_id": effect.episode_id, "authorized_at": effect.at,
        "authorized": True, "reason": "boundary_authorized",
        "track_confidence": "confirmed", "path_node_ids": ("x", "y", effect.node_id),
        "provenance_kind": "boundary", **changes,
    })


def test_adopt_records_only_actual_independently_authorized_target_once() -> None:
    scene = Scene()
    effect, state = scene.fact("a", 0)
    auth = legacy(effect)
    scene.reducer.adopt(effect, state, auth)
    assert not scene.located  # Observe must precede fallback.
    assert scene.reducer.observe(effect, state, scene.current) is None
    scene.reducer.adopt(effect, state, auth)
    assert tuple(v.node_id for v in scene.located[0].route) == ("a",)
    assert scene.located[0].track_confidence == "provisional"
    before = scene.reducer.paths, scene.reducer.sources
    scene.reducer.adopt(effect, state, auth)
    assert (scene.reducer.paths, scene.reducer.sources) == before
    scene.restart(1)
    scene.reducer.adopt(effect, state, auth)
    assert (scene.reducer.paths, scene.reducer.sources) == before


@pytest.mark.parametrize("kind", ("positive", "correlated_positive"))
def test_adoption_never_uses_prediction_or_correlated_seed(kind: str) -> None:
    scene = Scene()
    effect, state = scene.fact("a", 0, kind)
    scene.reducer.observe(effect, state, scene.current)
    auth = legacy(effect, reason="prediction_authorized", provenance_kind="prediction")
    scene.reducer.adopt(effect, state, auth)
    assert not scene.located
    if kind == "correlated_positive":
        scene.reducer.adopt(effect, state, legacy(effect))
        assert not scene.located


def populated() -> SelectedPaths:
    """Construct valid persistence proof without relying on auth integration."""
    scene = Scene()
    first = SelectedVisit("a", "a", f"a:1:{at(0).isoformat()}", at(0), "positive")
    last = SelectedVisit("b", "b", f"b:1:{at(1).isoformat()}", at(1), "positive")
    path = SelectedPath((first, last), (first, last), at(1))
    sources = tuple(
        SelectedSource(s.node_id, first.episode_id, first.at, "ordinary", True)
        if s.node_id == "a" else
        SelectedSource(s.node_id, last.episode_id, last.at, "ordinary", True)
        if s.node_id == "b" else s for s in scene.reducer.sources
    )
    scene.reducer.restore((path, None), sources, at(2))
    return scene.reducer


def test_json_roundtrip_is_byte_stable_and_reads_are_pure() -> None:
    original = populated()
    before = original.paths, original.sources
    raw_paths, raw_sources = wire(original)
    other = populated()
    other.restore(decode_paths(raw_paths), decode_sources(raw_sources), at(86400))
    assert wire(other) == (raw_paths, raw_sources)
    assert (original.paths, original.sources) == before
    assert other.paths == original.paths and other.sources == original.sources


@pytest.mark.parametrize("defect", (
    "path_count", "path_order", "duplicate_path", "source_missing", "source_duplicate",
    "source_order", "unknown_node", "wrong_zone", "disconnected", "missing_field",
    "extra_field", "naive", "non_utc", "datetime_leaf", "numeric_timestamp",
    "future", "generation_zero", "generation_bool", "generation_mismatch",
    "boolean_int", "consumption_int", "unconsumed", "origin_bootstrap",
    "source_future", "source_older", "source_unobserved", "correlated_unconsumed",
    "history_endpoint", "route_empty", "route_overlong", "history_overlong",
    "invalid_confidence", "history_route_disagree", "source_extra", "path_tuple",
))
def test_malformed_json_or_restore_is_atomic(defect: str) -> None:
    reducer = populated()
    before = reducer.paths, reducer.sources
    paths, sources = wire(reducer)
    match defect:
        case "path_count":
            paths.pop()
        case "path_order":
            paths.reverse()
        case "duplicate_path":
            paths[1] = paths[0]
        case "source_missing":
            sources.pop()
        case "source_duplicate":
            sources.insert(0, sources[0])
        case "source_order":
            sources.reverse()
        case "unknown_node" | "wrong_zone" | "disconnected":
            for key in ("visits", "route"):
                visit = paths[0][key][0]
                if defect == "wrong_zone":
                    visit["zone"] = "wrong"
                else:
                    name = "missing" if defect == "unknown_node" else "z"
                    visit.update(node_id=name, zone=name,
                                 episode_id=f"{name}:1:{at(0).isoformat()}")
            if defect == "disconnected":
                sources[-1].update(
                    episode_id=f"z:1:{at(0).isoformat()}",
                    at=at(0).isoformat(), origin="ordinary", consumed=True,
                )
        case "missing_field":
            del paths[0]["route"]
        case "extra_field":
            paths[0]["invented"] = True
        case "naive" | "non_utc" | "datetime_leaf" | "numeric_timestamp" | "future":
            paths[0]["spatial_at"] = {
                "naive": "2026-09-12T00:00:00", "non_utc": "2026-09-12T01:00:00+01:00",
                "datetime_leaf": at(1), "numeric_timestamp": 1,
                "future": at(20).isoformat(),
            }[defect]
        case "generation_zero" | "generation_bool" | "generation_mismatch":
            paths[0]["route"][0]["episode_id"] = {
                "generation_zero": f"a:0:{at(0).isoformat()}",
                "generation_bool": f"a:True:{at(0).isoformat()}",
                "generation_mismatch": f"a:1:{at(1).isoformat()}",
            }[defect]
        case "boolean_int":
            paths[0]["route"][0]["branch_active"] = 1
        case "consumption_int":
            sources[0]["consumed"] = 1
        case "unconsumed":
            sources[0]["consumed"] = False
        case "origin_bootstrap":
            sources[0]["origin"] = "bootstrap"
        case "source_future" | "source_older":
            seconds = 20 if defect == "source_future" else -1
            sources[0].update(at=at(seconds).isoformat(),
                              episode_id=f"a:1:{at(seconds).isoformat()}")
        case "source_unobserved":
            sources[0].update(episode_id=None, at=None, origin="none", consumed=False)
        case "correlated_unconsumed":
            sources[0].update(origin="correlated", consumed=False)
        case "history_endpoint":
            paths[0]["visits"].reverse()
        case "route_empty":
            paths[0]["route"] = []
        case "route_overlong" | "history_overlong":
            paths[0]["route" if defect == "route_overlong" else "visits"] *= 3
        case "invalid_confidence":
            paths[0]["track_confidence"] = "certain"
        case "history_route_disagree":
            paths[0]["visits"][0]["branch_active"] = False
        case "source_extra":
            sources[0]["bootstrap"] = False
        case "path_tuple":
            paths[0]["route"] = tuple(paths[0]["route"])
    with pytest.raises(ValueError):
        reducer.restore(decode_paths(paths), decode_sources(sources), at(10))
    assert (reducer.paths, reducer.sources) == before

@pytest.mark.parametrize("raw", (None, {}, "[]", (), 0, False))
def test_decoders_require_json_arrays(raw: object) -> None:
    with pytest.raises(ValueError):
        decode_paths(raw)
    with pytest.raises(ValueError):
        decode_sources(raw)


def test_map_count_and_future_restore_reject_atomically() -> None:
    reducer = populated()
    before = reducer.paths, reducer.sources
    with pytest.raises(ValueError):
        reducer.restore(reducer.paths, reducer.sources, at(0))
    assert (reducer.paths, reducer.sources) == before
    empty = Scene(0).reducer
    pending = replace(reducer.sources[0], consumed=False)
    with pytest.raises(ValueError):
        empty.restore((), (pending, *reducer.sources[1:]), at(10))
    assert not empty.paths and all(s.origin == "none" for s in empty.sources)


def test_equal_time_causal_order_survives_canonical_slot_order_and_restore() -> None:
    scene = Scene(2)
    scene.send("b", 0)
    scene.send("a", 0)
    assert tuple(v.node_id for v in scene.located[0].route) == ("b", "a")
    scene.restart(0)
    assert tuple(v.node_id for v in scene.located[0].route) == ("b", "a")
    # Actual input order is retained; lexical ordering is only a selection tie break.
    other = Scene(2)
    other.send("a", 0)
    other.send("b", 0)
    assert tuple(v.node_id for v in other.located[0].route) == ("a", "b")
    assert wire(other.reducer) != wire(scene.reducer)


def test_reconcile_unavailability_cannot_resurrect_endpoint_authority() -> None:
    scene = Scene(2)
    scene.reducer = populated()
    for node, seconds in (("a", 0), ("b", 1)):
        scene.fact(node, seconds)
    original = scene.states["b"]
    scene.clear("a", 3)
    scene.clear("b", 4, "unavailable")
    assert not scene.located[0].endpoint_eligible
    scene.states["b"] = replace(original, last_event_at=at(5), advanced_at=at(5))
    scene.reducer.reconcile(scene.current, at(5))
    scene.restart(6)
    assert scene.reducer.covered_nodes == frozenset({"b"})
    assert not scene.located[0].endpoint_eligible
    assert scene.send("c", 7) is None


def test_restore_rejects_reversed_same_node_generations_at_equal_time() -> None:
    first = SelectedVisit("a", "a", f"a:2:{NOW.isoformat()}", NOW, "positive")
    second = SelectedVisit("a", "a", f"a:1:{NOW.isoformat()}", NOW, "positive")
    with pytest.raises(ValueError, match="generations"):
        SelectedPath((first, second), (first, second), NOW)


def test_restore_rejects_disagreeing_equal_time_history_route_order() -> None:
    a, b, c = tuple(SelectedVisit(n, n, f"{n}:1:{NOW.isoformat()}", NOW, "positive")
                    for n in ("a", "b", "c"))
    with pytest.raises(ValueError, match="causal order"):
        SelectedPath((a, b, c), (b, a, c), NOW)


def test_restore_rejects_noninteraction_source_with_interaction_class() -> None:
    reducer = populated()
    before = reducer.paths, reducer.sources
    sources = tuple(replace(s, origin="interaction") if s.node_id == "a" else s
                    for s in reducer.sources)
    with pytest.raises(ValueError, match="physical class"):
        reducer.restore(reducer.paths, sources, at(10))
    assert (reducer.paths, reducer.sources) == before


def test_endpoint_off_retains_authority_but_removed_ordinary_origin_does_not() -> None:
    scene = Scene(2)
    scene.reducer = populated()
    for node, seconds in (("a", 0), ("b", 1)):
        scene.fact(node, seconds)
    scene.clear("b", 3)
    assert not scene.located[0].endpoint.branch_active
    assert scene.located[0].endpoint_eligible
    scene.restart(86400)
    assert scene.located[0].endpoint_eligible
    assert scene.reducer.covered_nodes == frozenset({"a", "b"})


def test_pure_path_transition_does_not_promote_from_older_correlated_triple() -> None:
    scene = Scene(1)
    visits = tuple(SelectedVisit(
        n, n, f"{n}:1:{at(i).isoformat()}", at(i),
        "positive" if i == 0 else "correlated_positive",
    ) for i, n in enumerate(("a", "b", "c")))
    path = SelectedPath(visits, visits, at(2))
    resident = SelectedVisit(
        "presence", "c", f"presence:1:{at(3).isoformat()}", at(3), "positive",
    )
    next_path = scene.reducer._advance_path(path, 2, resident)
    assert next_path.track_confidence == "provisional"
    assert next_path.spatial_at == at(2)


def test_pure_branch_relocation_updates_spatial_frontier_without_fake_visit() -> None:
    scene = Scene(1)
    visits = tuple(SelectedVisit(n, n, f"{n}:1:{at(i).isoformat()}", at(i), "positive")
                   for i, n in enumerate(("a", "b", "c")))
    path = SelectedPath(visits, visits, at(2), "confirmed")
    resident = SelectedVisit("a", "a", f"a:2:{at(3).isoformat()}", at(3), "positive")
    next_path = scene.reducer._advance_path(path, 0, resident)
    assert next_path.spatial_at == at(3)
    assert tuple(v.node_id for v in next_path.route) == ("a", "a")
    assert tuple(v.at for v in next_path.route) == (at(0), at(3))
    assert all(v.branch_active for v in next_path.visits[1:3])
    assert tuple(tuple(v.node_id for v in witness)
                 for witness in next_path.branch_routes) == (
        ("a", "b"), ("a", "b", "c"),
    )


def test_pure_transition_keeps_both_bounds_over_long_observed_route() -> None:
    scene = Scene(1)
    first = SelectedVisit("a", "a", f"a:1:{NOW.isoformat()}", NOW, "positive")
    path = SelectedPath((first,), (first,), NOW)
    for seconds in range(1, 100):
        node = "a" if seconds % 2 == 0 else "b"
        generation = seconds // 2 + 1
        visit = SelectedVisit(
            node, node, f"{node}:{generation}:{at(seconds).isoformat()}",
            at(seconds), "positive",
        )
        path = scene.reducer._advance_path(path, len(path.route) - 1, visit)
        assert 1 <= len(path.visits) <= 4 and 1 <= len(path.route) <= 4
        assert path.endpoint == visit
        assert path.track_confidence == "provisional"


@pytest.mark.parametrize("defect", (
    "unobserved_spatial", "correlated_admission", "confirmed_singleton",
    "revoked_active_endpoint", "split_generation_chronology",
))
def test_restore_rejects_impossible_admission_and_frontiers(defect: str) -> None:
    reducer = populated()
    before = reducer.paths, reducer.sources
    paths, sources = wire(reducer)
    path = paths[0]
    match defect:
        case "unobserved_spatial":
            path["spatial_at"] = at(-1).isoformat()
        case "correlated_admission":
            for key in ("visits", "route"):
                path[key] = [path[key][-1]]
                path[key][0]["kind"] = "correlated_positive"
            sources[1]["origin"] = "correlated"
        case "confirmed_singleton":
            for key in ("visits", "route"):
                path[key] = [path[key][-1]]
            path["track_confidence"] = "confirmed"
        case "revoked_active_endpoint":
            path["endpoint_eligible"] = False
        case "split_generation_chronology":
            path["visits"][0].update(
                episode_id=f"a:2:{at(0).isoformat()}", branch_active=False,
            )
            path["route"][0].update(
                episode_id=f"a:1:{at(1).isoformat()}", at=at(1).isoformat(),
                branch_active=False,
            )
            sources[0].update(episode_id=f"a:3:{at(3).isoformat()}",
                              at=at(3).isoformat())
    with pytest.raises(ValueError):
        reducer.restore(decode_paths(paths), decode_sources(sources), at(10))
    assert (reducer.paths, reducer.sources) == before


def test_settled_stay_continuation_tiers_prefer_active_over_settled_and_keep_same_zone(
) -> None:
    scene = Scene(predictive_map=graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"),
        ("c", "t"), ("z", "t"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds)
    # Active resident c (Tier 1) beats newer settled quiet stay z (Tier 0).
    auth = scene.send(
        "t", 6, resident_nodes=frozenset({"c"}),
        settled_stay_nodes=frozenset({"z"}),
    )
    assert auth is not None and auth.path_node_ids[-2:] == ("c", "t")
    assert any(p.endpoint.node_id == "z" for p in scene.located)

    # Same-zone continuation stays Tier 2 even when the source is settled quiet.
    same_zone = Scene(predictive_map=graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "presence"), ("presence", "c"),
    )))
    for seconds, node in enumerate(("a", "b", "x", "y", "presence")):
        same_zone.send(node, seconds)
    # Both b (ordinary, Tier 2, older) and presence (same zone c, Tier 2, newer).
    auth_same = same_zone.send(
        "c", 5, settled_stay_nodes=frozenset({"presence"}),
    )
    assert auth_same is not None and auth_same.path_node_ids[-2:] == ("presence", "c")


def test_settled_stay_eviction_tiers_evict_ordinary_before_settled_before_active(
) -> None:
    # Ordinary (Tier 0, newer) evicted before settled quiet stay (Tier 1, older).
    scene = Scene(2, graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"), ("m", "n"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene.send(node, seconds)
    scene.send("m", 6)
    auth = scene.send("n", 7, settled_stay_nodes=frozenset({"c"}))
    assert auth is not None
    assert {p.endpoint.node_id for p in scene.located} == {"c", "n"}

    # Settled quiet stay (Tier 1, newer) evicted before active resident (Tier 2, older).
    scene2 = Scene(2, graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"), ("m", "n"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene2.send(node, seconds)
    scene2.send("m", 6)
    auth2 = scene2.send(
        "n", 7, resident_nodes=frozenset({"c"}),
        settled_stay_nodes=frozenset({"z"}),
    )
    assert auth2 is not None
    assert {p.endpoint.node_id for p in scene2.located} == {"c", "n"}

    # adopt() also respects settled_stay_nodes eviction tiers.
    scene3 = Scene(2, graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"), ("m", "n"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z")):
        scene3.send(node, seconds)
    effect, state = scene3.fact("m", 6)
    scene3.reducer.observe(effect, state, scene3.current)
    scene3.reducer.adopt(
        effect, state, legacy(effect), settled_stay_nodes=frozenset({"c"}),
    )
    assert {p.endpoint.node_id for p in scene3.located} == {"c", "m"}


def test_fresh_ordinary_origin_preferred_over_cross_zone_settled_stay_only() -> None:
    # Positive case: fresh ordinary origin m -> t creates slot 1 instead of
    # stealing cross-zone settled quiet stay c in slot 0.
    scene = Scene(2, graph((("a", "b"), ("b", "c"), ("c", "t"), ("m", "t"))))
    for seconds, node in enumerate(("a", "b", "c", "m")):
        scene.send(node, seconds)
    auth = scene.send("t", 4, settled_stay_nodes=frozenset({"c"}))
    assert auth is not None and auth.path_node_ids == ("m", "t")
    assert {p.endpoint.node_id for p in scene.located} == {"c", "t"}

    # Inverse 1 (solo quiet exit): without a fresh ordinary origin, t continues
    # from the settled quiet stay c so solo exits still track normally.
    solo = Scene(2, graph((("a", "b"), ("b", "c"), ("c", "t"), ("m", "t"))))
    for seconds, node in enumerate(("a", "b", "c")):
        solo.send(node, seconds)
    auth_solo = solo.send("t", 3, settled_stay_nodes=frozenset({"c"}))
    assert auth_solo is not None and auth_solo.path_node_ids[-2:] == ("c", "t")
    assert {p.endpoint.node_id for p in solo.located} == {"t"}

    # Inverse 2 (same-zone target): same-zone continuation from settled stay
    # does NOT defer to an adjacent ordinary origin.
    same = Scene(
        2, graph((("x", "y"), ("y", "presence"), ("presence", "c"), ("b", "c"))),
    )
    for seconds, node in enumerate(("x", "y", "presence", "b")):
        same.send(node, seconds)
    auth_same = same.send("c", 4, settled_stay_nodes=frozenset({"presence"}))
    assert auth_same is not None and auth_same.path_node_ids[-2:] == ("presence", "c")
    assert len(same.located) == 1

    # Inverse 3 (no slot to preserve cand_old): with count=1, installing a fresh
    # origin path would immediately evict cand_old, so continue cand_old instead.
    single = Scene(1, graph((("a", "b"), ("b", "c"), ("c", "t"), ("m", "t"))))
    for seconds, node in enumerate(("a", "b", "c", "m")):
        single.send(node, seconds)
    auth_single = single.send("t", 4, settled_stay_nodes=frozenset({"c"}))
    assert auth_single is not None and auth_single.path_node_ids[-2:] == ("c", "t")
    assert [v.node_id for v in single.located[0].route[-3:]] == ["c", "t", "m"]

    # Inverse 4 (expired unconsumed origin): an old unconsumed origin past its
    # traversal_valid_until must not hijack a genuine quiet stay-room exit.
    expired = Scene(2, graph((("a", "b"), ("b", "c"), ("c", "t"), ("m", "t"))))
    for seconds, node in enumerate(("a", "b", "c")):
        expired.send(node, seconds)
    expired.send("m", 3, traversal_seconds=45.0)
    auth_exp = expired.send("t", 60, settled_stay_nodes=frozenset({"c"}))
    assert auth_exp is not None and auth_exp.path_node_ids[-2:] == ("c", "t")
    assert [p.endpoint.node_id for p in expired.located] == ["t"]

    # Inverse 5 (origin without traversal_valid_until): degraded/windowless
    # origin must not hijack a genuine quiet stay-room exit.
    no_window = Scene(2, graph((("a", "b"), ("b", "c"), ("c", "t"), ("m", "t"))))
    for seconds, node in enumerate(("a", "b", "c")):
        no_window.send(node, seconds)
    no_window.send("m", 3, traversal_seconds=None)
    auth_nw = no_window.send("t", 4, settled_stay_nodes=frozenset({"c"}))
    assert auth_nw is not None and auth_nw.path_node_ids[-2:] == ("c", "t")
    assert [p.endpoint.node_id for p in no_window.located] == ["t"]

    # Positive 2 (clearing quiet stay + free slot): quiet_stay_nodes without
    # settled_stay_nodes still prefers fresh origin m -> t when a slot is free.
    clearing = Scene(2, graph((("a", "b"), ("b", "c"), ("c", "t"), ("m", "t"))))
    for seconds, node in enumerate(("a", "b", "c", "m")):
        clearing.send(node, seconds)
    auth_clearing = clearing.send("t", 4, quiet_stay_nodes=frozenset({"c"}))
    assert auth_clearing is not None and auth_clearing.path_node_ids == ("m", "t")
    assert {p.endpoint.node_id for p in clearing.located} == {"c", "t"}

    # Positive 3 (full slots, Tier 0 ordinary victim): evicts ordinary slot z
    # to install m -> t while keeping quiet stay c intact.
    ordinary_victim = Scene(2, graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"), ("c", "t"), ("m", "t"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z", "m")):
        ordinary_victim.send(node, seconds)
    auth_ov = ordinary_victim.send("t", 7, settled_stay_nodes=frozenset({"c"}))
    assert auth_ov is not None and auth_ov.path_node_ids == ("m", "t")
    assert {p.endpoint.node_id for p in ordinary_victim.located} == {"c", "t"}

    # Positive 4 (full slots, all protected stays): still prefers fresh
    # ordinary origin m -> t rather than fabricating a false departure from c;
    # _install_slot() evicts the oldest Tier-1 slot instead of leaving c.
    protected_victim = Scene(2, graph((
        ("a", "b"), ("b", "c"), ("x", "y"), ("y", "z"), ("c", "t"), ("m", "t"),
    )))
    for seconds, node in enumerate(("a", "b", "c", "x", "y", "z", "m")):
        protected_victim.send(node, seconds)
    auth_pv = protected_victim.send(
        "t", 7, settled_stay_nodes=frozenset({"c", "z"}),
    )
    assert auth_pv is not None and auth_pv.path_node_ids == ("m", "t")
    assert {p.endpoint.node_id for p in protected_victim.located} == {"z", "t"}


def test_settled_stay_zone_rebind_ignores_stale_clear_incoming_only() -> None:
    # Resident in c (t=2), visitor enters a -> b -> c (t=5..7) and exits c -> b
    # (t=8), then b clears (t=9). When the resident moves inside settled stay c
    # (t=10), stale clear incoming slot at b must not hijack c's rebind.
    scene = Scene(2, graph((("a", "b"), ("b", "c"))))
    for seconds, node in enumerate(("a", "b", "c")):
        scene.send(node, seconds)
    for node in ("a", "b", "c"):
        scene.clear(node, 4)
    scene.send("a", 5)
    scene.send("b", 6, settled_stay_nodes=frozenset({"c"}))
    scene.send("c", 7, settled_stay_nodes=frozenset({"c"}))
    scene.send("b", 8)
    for node in ("a", "b", "c"):
        scene.clear(node, 9)
    assert {p.endpoint.node_id for p in scene.located} == {"b", "c"}
    auth = scene.send("c", 10, settled_stay_nodes=frozenset({"c"}))
    assert auth is not None and auth.path_node_ids[-2:] == ("c", "c")
    assert {p.endpoint.node_id for p in scene.located} == {"b", "c"}

    # Positive 2 (clearing incoming slot): when b has already turned OFF and is
    # still in its clearing debounce window (not yet clear-confirmed), resident
    # activity in settled c must still rebind c rather than pulling b back in.
    clearing = Scene(2, graph((("a", "b"), ("b", "c"))))
    for seconds, node in enumerate(("a", "b", "c")):
        clearing.send(node, seconds)
    for node in ("a", "b", "c"):
        clearing.clear(node, 4)
    clearing.send("a", 5)
    clearing.send("b", 6, settled_stay_nodes=frozenset({"c"}))
    clearing.send("c", 7, settled_stay_nodes=frozenset({"c"}))
    clearing.send("b", 8)
    clearing.clear("a", 9)
    clearing.clear("c", 9)
    clearing.clear("b", 9, status="clearing")
    assert {p.endpoint.node_id for p in clearing.located} == {"b", "c"}
    auth_clearing = clearing.send("c", 10, settled_stay_nodes=frozenset({"c"}))
    assert auth_clearing is not None and auth_clearing.path_node_ids[-2:] == ("c", "c")
    assert {p.endpoint.node_id for p in clearing.located} == {"b", "c"}

    # Positive 3 (multi-sensor same-zone rebind): after visitor entered and
    # advanced c's episode past slot 0's c:1, resident triggering a second
    # sensor (`presence`, same zone "c") must rebind slot 0 instead of pulling
    # stale clear b back into zone "c".
    multi = Scene(2, graph((("a", "b"), ("b", "c"), ("b", "presence"))))
    for seconds, node in enumerate(("a", "b", "c")):
        multi.send(node, seconds)
    for node in ("a", "b", "c"):
        multi.clear(node, 4)
    multi.send("a", 5)
    multi.send("b", 6, settled_stay_nodes=frozenset({"c"}))
    multi.send("c", 7, settled_stay_nodes=frozenset({"c"}))
    multi.send("b", 8)
    for node in ("a", "b", "c"):
        multi.clear(node, 9)
    assert {p.endpoint.node_id for p in multi.located} == {"b", "c"}
    auth_multi = multi.send("presence", 10, settled_stay_nodes=frozenset({"c"}))
    assert auth_multi is not None and auth_multi.path_node_ids[-2:] == ("c", "presence")
    assert {p.endpoint.node_id for p in multi.located} == {"b", "presence"}

    # Inverse 1 (active incoming into settled stay): if b is still asserted
    # (not clear) at t=10, the visitor at b still converges into c.
    active = Scene(2, graph((("a", "b"), ("b", "c"))))
    for seconds, node in enumerate(("a", "b", "c")):
        active.send(node, seconds)
    for node in ("a", "b", "c"):
        active.clear(node, 4)
    active.send("a", 5)
    active.send("b", 6, settled_stay_nodes=frozenset({"c"}))
    active.send("c", 7, settled_stay_nodes=frozenset({"c"}))
    active.send("b", 8)
    active.clear("a", 9)
    active.clear("c", 9)
    assert {p.endpoint.node_id for p in active.located} == {"b", "c"}
    auth_active = active.send("c", 10, settled_stay_nodes=frozenset({"c"}))
    assert auth_active is not None and auth_active.path_node_ids[-2:] == ("b", "c")
    assert [p.endpoint.node_id for p in active.located] == ["c", "c"]

    # Inverse 2 (non-settled target zone): when target c is NOT settled, a
    # clear incoming path with newer spatial_at still enters c normally.
    ordinary = Scene(2, graph((("a", "b"), ("b", "c"))))
    for seconds, node in enumerate(("a", "b", "c")):
        ordinary.send(node, seconds)
    for node in ("a", "b", "c"):
        ordinary.clear(node, 4)
    ordinary.send("a", 5)
    ordinary.send("b", 6, settled_stay_nodes=frozenset({"c"}))
    ordinary.send("c", 7, settled_stay_nodes=frozenset({"c"}))
    ordinary.send("b", 8)
    for node in ("a", "b", "c"):
        ordinary.clear(node, 9)
    assert {p.endpoint.node_id for p in ordinary.located} == {"b", "c"}
    auth_ord = ordinary.send("c", 10)
    assert auth_ord is not None and auth_ord.path_node_ids[-2:] == ("b", "c")
    assert [p.endpoint.node_id for p in ordinary.located] == ["c", "c"]


def test_continuation_branch_beats_lower_tier_endpoint_with_confidence_guard() -> None:
    # 1. Quiet settled endpoint (Tier 0, confirmed) vs live active-resident
    # branch (Tier 1, confirmed): branch wins and preserves the settled stay.
    settled_vs_resident = Scene(2, graph((
        ("a", "b"), ("b", "s"), ("s", "t"),
        ("x", "h"), ("h", "g"), ("h", "t"),
    )))
    for sec, node in enumerate(("a", "b", "s")):
        settled_vs_resident.send(node, sec)
    for node in ("a", "b", "s"):
        settled_vs_resident.clear(node, 4)
    for sec, node in ((5, "x"), (6, "h"), (7, "g")):
        settled_vs_resident.send(node, sec)
    auth = settled_vs_resident.send(
        "t", 8,
        resident_nodes=frozenset({"g"}),
        settled_stay_nodes=frozenset({"s"}),
    )
    assert auth is not None and auth.path_node_ids[-2:] == ("h", "t")
    assert {p.endpoint.node_id for p in settled_vs_resident.located} == {"s", "t"}

    # 2. Quiet settled endpoint (Tier 0, confirmed) vs provisional Tier 2
    # branch: ep_tier == 0 allows the live branch so quiet stays are not stolen.
    settled_vs_prov = Scene(2, graph((
        ("a", "b"), ("b", "s"), ("s", "t"),
        ("m", "h"), ("m", "t"),
    )))
    for sec, node in enumerate(("a", "b", "s")):
        settled_vs_prov.send(node, sec)
    for node in ("a", "b", "s"):
        settled_vs_prov.clear(node, 4)
    settled_vs_prov.send("m", 5)
    settled_vs_prov.send("h", 6)
    assert any(
        p.endpoint.node_id == "h" and p.track_confidence == "provisional"
        for p in settled_vs_prov.located
    )
    auth_sp = settled_vs_prov.send(
        "t", 7, settled_stay_nodes=frozenset({"s"}),
    )
    assert auth_sp is not None and auth_sp.path_node_ids == ("m", "t")
    assert {p.endpoint.node_id for p in settled_vs_prov.located} == {"s", "t"}

    # 3. Confirmed active-resident endpoint (Tier 1) vs provisional Tier 2
    # branch (Nov 4 boundary): provisional branch must NOT preempt confirmed
    # active resident; direct endpoint s -> t wins.
    active_vs_prov = Scene(2, graph((
        ("a", "b"), ("b", "s"), ("s", "t"),
        ("m", "h"), ("m", "t"),
    )))
    for sec, node in enumerate(("a", "b", "s")):
        active_vs_prov.send(node, sec)
    active_vs_prov.send("m", 5)
    active_vs_prov.send("h", 6)
    auth_ap = active_vs_prov.send(
        "t", 7, resident_nodes=frozenset({"s"}),
    )
    assert auth_ap is not None and auth_ap.path_node_ids[-2:] == ("s", "t")
    assert {p.endpoint.node_id for p in active_vs_prov.located} == {"t", "h"}

    # 4. Confirmed active-resident endpoint (Tier 1) vs confirmed Tier 2
    # branch: confirmed branch beats Tier 1 active resident and preserves s.
    active_vs_conf = Scene(2, graph((
        ("a", "b"), ("b", "s"), ("s", "t"),
        ("x", "m"), ("m", "h"), ("m", "t"),
    )))
    for sec, node in enumerate(("a", "b", "s")):
        active_vs_conf.send(node, sec)
    for sec, node in ((5, "x"), (6, "m"), (7, "h")):
        active_vs_conf.send(node, sec)
    auth_ac = active_vs_conf.send(
        "t", 8, resident_nodes=frozenset({"s"}),
    )
    assert auth_ac is not None and auth_ac.path_node_ids[-2:] == ("m", "t")
    assert {p.endpoint.node_id for p in active_vs_conf.located} == {"s", "t"}

    # 5. Multi-branch filtering with 2 slots: confirmed Tier 1 endpoint at s
    # (whose own prefix node b is also adjacent to t, giving a Tier 1 branch)
    # alongside a newer provisional Tier 2 branch at n -> k: neither branch is
    # eligible to beat confirmed Tier 1 endpoint s, so s -> t wins.
    multi_branch = Scene(2, graph((
        ("a", "b"), ("b", "s"), ("s", "t"), ("b", "t"),
        ("n", "k"), ("n", "t"),
    )))
    for sec, node in enumerate(("a", "b", "s")):
        multi_branch.send(node, sec)
    multi_branch.send("n", 5)
    multi_branch.send("k", 6)
    auth_mb = multi_branch.send(
        "t", 7, resident_nodes=frozenset({"s"}),
    )
    assert auth_mb is not None and auth_mb.path_node_ids[-2:] == ("s", "t")
    assert {p.endpoint.node_id for p in multi_branch.located} == {"t", "k"}

    # 6. Provisional Tier 1 endpoint vs provisional Tier 2 branch: when the
    # endpoint itself is provisional, higher-tier branch wins.
    prov_vs_prov = Scene(2, graph((
        ("b", "s"), ("s", "t"),
        ("m", "h"), ("m", "t"),
    )))
    prov_vs_prov.send("b", 1)
    prov_vs_prov.send("s", 2)
    prov_vs_prov.send("m", 3)
    prov_vs_prov.send("h", 4)
    assert all(p.track_confidence == "provisional" for p in prov_vs_prov.located)
    auth_pp = prov_vs_prov.send("t", 5, resident_nodes=frozenset({"s"}))
    assert auth_pp is not None and auth_pp.path_node_ids == ("m", "t")
    assert {p.endpoint.node_id for p in prov_vs_prov.located} == {"s", "t"}

    # 7. Inverse (equal tier): when both endpoint and branch are Tier 1 active
    # residents, direct endpoint still beats prefix-rewinding branch.
    equal_tier = Scene(2, graph((
        ("a", "b"), ("b", "s"), ("s", "t"),
        ("x", "h"), ("h", "g"), ("h", "t"),
    )))
    for sec, node in enumerate(("a", "b", "s")):
        equal_tier.send(node, sec)
    for sec, node in ((5, "x"), (6, "h"), (7, "g")):
        equal_tier.send(node, sec)
    auth_eq = equal_tier.send(
        "t", 8, resident_nodes=frozenset({"s", "g"}),
    )
    assert auth_eq is not None and auth_eq.path_node_ids[-2:] == ("s", "t")
    assert {p.endpoint.node_id for p in equal_tier.located} == {"t", "g"}

    # 8. Active incoming into a settled stay zone excludes same-zone branches:
    # Slot 0 is settled at c with its own still-ON prefix node h adjacent to c
    # (which would otherwise form a Tier-2 same-zone branch), while Slot 1 is an
    # active resident incoming at b (Tier 1). Because incoming replaces
    # endpoints, same-zone branches are excluded so b -> c converges.
    incoming_excl = Scene(2, graph((
        ("a", "h"), ("h", "c"), ("x", "y"), ("y", "b"), ("b", "c"),
    )))
    for sec, node in enumerate(("a", "h", "c")):
        incoming_excl.send(node, sec)
    incoming_excl.clear("c", 3)
    incoming_excl.send("x", 4)
    incoming_excl.send("y", 5)
    incoming_excl.send("b", 6, settled_stay_nodes=frozenset({"c"}))
    auth_inc = incoming_excl.send(
        "c", 7,
        resident_nodes=frozenset({"b"}),
        settled_stay_nodes=frozenset({"c"}),
    )
    assert auth_inc is not None and auth_inc.path_node_ids[-2:] == ("b", "c")
    assert [p.endpoint.node_id for p in incoming_excl.located] == ["c", "c"]

    # 9. Confirmed Tier 0 settled endpoint vs provisional Tier 1 branch:
    # ep_tier == 0 permits even a provisional Tier 1 branch so quiet stays are
    # not stolen regardless of branch tier or confidence.
    settled_vs_prov_t1 = Scene(2, graph((
        ("a", "b"), ("b", "s"), ("s", "t"),
        ("h", "g"), ("h", "t"),
    )))
    for sec, node in enumerate(("a", "b", "s")):
        settled_vs_prov_t1.send(node, sec)
    for node in ("a", "b", "s"):
        settled_vs_prov_t1.clear(node, 4)
    settled_vs_prov_t1.send("h", 5)
    settled_vs_prov_t1.send("g", 6)
    assert any(
        p.endpoint.node_id == "g" and p.track_confidence == "provisional"
        for p in settled_vs_prov_t1.located
    )
    auth_sp1 = settled_vs_prov_t1.send(
        "t", 7,
        resident_nodes=frozenset({"g"}),
        settled_stay_nodes=frozenset({"s"}),
    )
    assert auth_sp1 is not None and auth_sp1.path_node_ids == ("h", "t")
    assert {p.endpoint.node_id for p in settled_vs_prov_t1.located} == {"s", "t"}

    # 10. Multiple qualifying branches on one slot: when two still-ON prefixes
    # (p1 and newer p2) both beat a Tier 0 settled endpoint, max(..., _branch_key)
    # selects the newer prefix p2 -> t and preserves settled s.
    multi_winning = Scene(2, graph((
        ("a", "b"), ("b", "s"), ("s", "t"),
        ("p1", "p2"), ("p2", "h"), ("p1", "t"), ("p2", "t"),
    )))
    for sec, node in enumerate(("a", "b", "s")):
        multi_winning.send(node, sec)
    for node in ("a", "b", "s"):
        multi_winning.clear(node, 4)
    for sec, node in ((5, "p1"), (6, "p2"), (7, "h")):
        multi_winning.send(node, sec)
    auth_mw = multi_winning.send(
        "t", 8, settled_stay_nodes=frozenset({"s"}),
    )
    assert auth_mw is not None and auth_mw.path_node_ids[-2:] == ("p2", "t")
    assert {p.endpoint.node_id for p in multi_winning.located} == {"s", "t"}



