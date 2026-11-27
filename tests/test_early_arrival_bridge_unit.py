"""Unit tests for Phase 1 early-arrival bridge types and selected-path reducer."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest

from custom_components.predictive_controls.model import PredictiveMap
from custom_components.predictive_controls.zone_model.episodes import PhysicalEpisodes
from custom_components.predictive_controls.zone_model.profiles import (
    build_physical_nodes,
)
from custom_components.predictive_controls.zone_model.selected_paths import (
    SELECTED_PATH_VERSION,
    SelectedPath,
    SelectedPaths,
    SelectedSource,
    SelectedVisit,
    decode_paths,
    decode_sources,
)
from custom_components.predictive_controls.zone_model.types import (
    ACTIVE_EVIDENCE_REASONS,
    EARLY_ARRIVAL_BRIDGE_WINDOW,
    AuthorizationUse,
    EpisodeEffect,
    EpisodeState,
    OccupancyEvidence,
    OccupancyObservation,
    SettledAdjacentHandoff,
    TraversalAuthorization,
    TraversalToken,
    ZonePolicyState,
)

pytestmark = pytest.mark.target_model
NOW = datetime(2026, 11, 27, 3, 29, 0, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


def _wire_json(obj: object) -> Any:
    return json.loads(
        json.dumps(
            obj,
            default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v),
        )
    )


def _corridor_map(
    edges: tuple[tuple[str, str], ...] = (
        ("s", "m"),
        ("m", "t"),
        ("t", "u"),
        ("u", "v"),
        ("v", "w"),
    ),
    *,
    zones: dict[str, str] | None = None,
    interaction_nodes: set[str] | None = None,
    multi_alias_nodes: set[str] | None = None,
) -> PredictiveMap:
    names = {name for edge in edges for name in edge}
    zones = zones or {}
    interaction_nodes = interaction_nodes or set()
    multi_alias_nodes = multi_alias_nodes or set()
    nodes_cfg: dict[str, object] = {}
    for name in sorted(names):
        if name in interaction_nodes:
            entities: dict[str, str] = {"interaction": f"event.{name}"}
        elif name in multi_alias_nodes:
            entities = {
                "mmwave": f"binary_sensor.{name}_target",
                "motion": f"binary_sensor.{name}_still",
            }
        else:
            entities = {"mmwave": f"binary_sensor.{name}"}
        nodes_cfg[name] = {
            "zone": zones.get(name, name),
            "role": "room_occupancy",
            "entities": entities,
            "adjacent": sorted(
                {b if a == name else a for a, b in edges if name in (a, b)}
            ),
        }
    return PredictiveMap.from_mapping({"nodes": nodes_cfg})


class _BridgeScene:
    def __init__(
        self,
        predictive_map: PredictiveMap | None = None,
        count: int = 2,
    ) -> None:
        self.map = predictive_map or _corridor_map()
        self.nodes = build_physical_nodes(self.map).nodes
        self.reducer = SelectedPaths(self.map, self.nodes, count)
        self.states = {s.node_id: s for s in PhysicalEpisodes(self.nodes).states}

    @property
    def current(self) -> tuple[EpisodeState, ...]:
        return tuple(self.states[k] for k in sorted(self.states))

    def fact(
        self,
        node: str,
        seconds: float,
        kind: str = "positive",
        *,
        health_warning: bool = False,
        cadence_warning: bool = False,
        valid_until: datetime | None = None,
    ) -> tuple[EpisodeEffect, EpisodeState]:
        previous = self.states[node]
        generation = previous.generation + 1
        ts = at(seconds)
        episode_id = f"{node}:{generation}:{ts.isoformat()}"
        state = replace(
            previous,
            generation=generation,
            episode_id=episode_id,
            started_at=ts,
            last_event_at=ts,
            advanced_at=ts,
            status="clearing" if kind == "interaction" else "asserted",
            alias_states=tuple(
                (alias, "unknown" if kind == "interaction" else "on")
                for alias, _ in previous.alias_states
            ),
            clear_emitted=False,
            health_warning=health_warning,
            cadence_warning=cadence_warning,
            cadence_correlated=kind == "correlated_positive",
            traversal_valid_until=(
                valid_until if valid_until is not None else ts + timedelta(seconds=60)
            ),
            cadence_run_started_at=ts if cadence_warning else None,
            cadence_last_transition_at=ts if cadence_warning else None,
            cadence_cycle_count=1 if cadence_warning else 0,
            cadence_warning_reason="sustained_flapping" if cadence_warning else None,
        )
        self.states[node] = state
        return EpisodeEffect(node, state.zone, episode_id, kind, ts), state

    def send_with_bridges(
        self,
        node: str,
        seconds: float,
        kind: str = "positive",
        *,
        health_warning: bool = False,
        cadence_warning: bool = False,
        valid_until: datetime | None = None,
        resident_nodes: frozenset[str] = frozenset(),
    ) -> tuple[
        TraversalAuthorization | None,
        tuple[tuple[TraversalAuthorization, str], ...],
    ]:
        before = self.current
        self.reducer.reconcile(before, at(seconds))
        effect, state = self.fact(
            node,
            seconds,
            kind,
            health_warning=health_warning,
            cadence_warning=cadence_warning,
            valid_until=valid_until,
        )
        result = self.reducer.observe_with_bridges(
            effect,
            state,
            self.current,
            before=before,
            resident_nodes=resident_nodes,
        )
        self.reducer.reconcile(self.current, at(seconds))
        return result


def test_types_early_arrival_bridge_constants_evidence_and_policy_state() -> None:
    assert EARLY_ARRIVAL_BRIDGE_WINDOW == timedelta(seconds=10)
    assert "early_arrival_bridge" in ACTIVE_EVIDENCE_REASONS
    assert SELECTED_PATH_VERSION == 3

    ep_t = f"t:1:{at(5).isoformat()}"
    obs = OccupancyObservation("t", ep_t, "positive", at(5))
    ev = OccupancyEvidence(obs, obs, "early_arrival_bridge", 0.9)
    assert ev.retains(at(5), ep_t, "early_arrival_bridge")
    assert ev.retains(at(10), ep_t, "early_arrival_bridge")
    assert ev.retains(at(15), ep_t, "early_arrival_bridge")
    assert not ev.retains(at(15.001), ep_t, "early_arrival_bridge")
    assert ev.retains(at(4.999), ep_t, "early_arrival_bridge")  # latest.at > activation
    assert not ev.retains(at(10), f"t:2:{at(5).isoformat()}", "early_arrival_bridge")
    assert not ev.retains(None, ep_t, "early_arrival_bridge")
    # Ordinary re-activation after an earlier bridge admission must not inherit
    # the 10-second bridge skew window.
    assert not ev.retains(at(10), ep_t, "selected_path")
    assert not ev.retains(at(10), ep_t)

    resolved = replace(ev, resolved_at=at(6), resolution_kind="direct_departure")
    assert not resolved.retains(at(10), ep_t, "early_arrival_bridge")

    # Repeated bridge re-acquisition on a zone originally admitted via selected_path
    # must retain hold using the current activation_reason.
    selected_ev = OccupancyEvidence(obs, obs, "selected_path", 0.9)
    assert selected_ev.retains(at(5), ep_t, "selected_path")
    assert not selected_ev.retains(at(10), ep_t, "selected_path")
    assert selected_ev.retains(at(10), ep_t, "early_arrival_bridge")
    assert selected_ev.retains(at(15), ep_t, "early_arrival_bridge")
    assert not selected_ev.retains(at(15.001), ep_t, "early_arrival_bridge")

    m_ep = f"m:1:{at(10).isoformat()}"
    policy = ZonePolicyState(
        zone="t",
        profile_name="stay_presence",
        active=True,
        last_evaluated_at=at(10),
        phase="active",
        activation_provenance="evidence",
        activation_episode_id=ep_t,
        activation_at=at(10),
        activation_reason="early_arrival_bridge",
        activation_track_confidence="confirmed",
        activation_path_node_ids=("s", "m", "t"),
        activation_provenance_kind="early_arrival_bridge",
        activation_source_episode_ids=(m_ep,),
    )
    assert policy.activation_reason == "early_arrival_bridge"

    # Negative: early_arrival_bridge requires valid source_episode_ids & path
    with pytest.raises(ValueError, match="Early-arrival bridge authorization shape"):
        replace(policy, activation_source_episode_ids=())
    with pytest.raises(ValueError, match="Early-arrival bridge authorization shape"):
        replace(policy, activation_path_node_ids=("t",))
    with pytest.raises(ValueError, match="Selected-path authorization shape"):
        replace(policy, activation_provenance_kind="selected_path")


def test_traversal_authorization_early_arrival_bridge_validation() -> None:
    t_ep = f"t:1:{at(1).isoformat()}"
    m_ep = f"m:1:{at(5).isoformat()}"
    valid_3 = TraversalAuthorization(
        target_node_id="t",
        target_zone="t",
        target_episode_id=t_ep,
        authorized_at=at(5),
        authorized=True,
        reason="early_arrival_bridge",
        track_confidence="confirmed",
        path_node_ids=("s", "m", "t"),
        provenance_kind="early_arrival_bridge",
        selected_source_episode_ids=(m_ep,),
    )
    assert valid_3.authorized

    # Exact 0s skew and 2-hop path
    t_same = f"t:1:{at(5).isoformat()}"
    valid_2 = replace(
        valid_3,
        target_episode_id=t_same,
        track_confidence="provisional",
        path_node_ids=("m", "t"),
    )
    assert valid_2.path_node_ids == ("m", "t")

    # Exact 10s skew
    m_10 = f"m:1:{at(11).isoformat()}"
    valid_10 = replace(
        valid_3, authorized_at=at(11), selected_source_episode_ids=(m_10,)
    )
    assert valid_10.authorized_at == at(11)

    dummy_token = TraversalToken(
        token_id="tok",
        node_id="m",
        zone="m",
        role="transition",
        profile_name="stay_presence",
        episode_id=m_ep,
        accepted_at=at(5),
        valid_until=at(65),
        track_confidence="provisional",
        path_node_ids=("m",),
        provenance_kind="selected_path",
    )
    dummy_use = AuthorizationUse("tok", t_ep, "early_arrival_bridge", at(5))
    dummy_handoff = SettledAdjacentHandoff(
        "support:1", "m", "m", m_ep, at(5), "t", t_ep, at(5)
    )

    bad_shapes: tuple[dict[str, object], ...] = (
        {
            "authorized": False,
            "track_confidence": None,
            "path_node_ids": (),
            "provenance_kind": None,
        },
        {"reason": "selected_path"},
        {"provenance_kind": "selected_path"},
        {"source_tokens": (dummy_token,)},
        {"new_uses": (dummy_use,)},
        {"settled_handoff": dummy_handoff},
        {"equivalent_confirmed_strength": True},
        {"track_confidence": "invalid"},
        {"path_node_ids": ("t",)},
        {"path_node_ids": ("a", "s", "m", "t")},
        {"path_node_ids": ("", "m", "t")},
        {"path_node_ids": ("s", "m", "other")},
        {"selected_source_episode_ids": ()},
        {"selected_source_episode_ids": (m_ep, m_ep)},
    )
    for changes in bad_shapes:
        with pytest.raises(ValueError):
            replace(valid_3, **cast(Any, changes))

    bad_witnesses: tuple[dict[str, object], ...] = (
        {"target_episode_id": f"other:1:{at(1).isoformat()}"},
        {"selected_source_episode_ids": (f"other:1:{at(5).isoformat()}",)},
        {
            "path_node_ids": ("s", "t", "t"),
            "selected_source_episode_ids": (f"t:2:{at(5).isoformat()}",),
        },
        {"authorized_at": at(6)},
        {"target_episode_id": f"t:1:{at(6).isoformat()}"},
        {
            "authorized_at": at(11.1),
            "selected_source_episode_ids": (f"m:1:{at(11.1).isoformat()}",),
        },
    )
    for changes in bad_witnesses:
        with pytest.raises(ValueError, match="witness or skew"):
            replace(valid_3, **cast(Any, changes))


def test_selected_visit_and_source_v3_invariants() -> None:
    t_ep = f"t:1:{at(1).isoformat()}"
    v_plain = SelectedVisit("t", "t", t_ep, at(1), "positive")
    assert v_plain.causal_at == at(1)

    v_bridged = SelectedVisit("t", "t", t_ep, at(1), "positive", bridged_at=at(5))
    assert v_bridged.causal_at == at(5)
    assert SelectedVisit(
        "t", "t", t_ep, at(1), "positive", bridged_at=at(1)
    ).causal_at == at(1)
    assert SelectedVisit(
        "t", "t", t_ep, at(1), "positive", bridged_at=at(11)
    ).causal_at == at(11)

    with pytest.raises(ValueError, match="UTC"):
        SelectedVisit(
            "t",
            "t",
            t_ep,
            at(1),
            "positive",
            bridged_at=datetime(2026, 11, 27, 3, 29, 5),
        )
    with pytest.raises(ValueError, match="bridge timestamp"):
        SelectedVisit("t", "t", t_ep, at(1), "interaction", bridged_at=at(5))
    with pytest.raises(ValueError, match="bridge timestamp"):
        SelectedVisit("t", "t", t_ep, at(1), "positive", bridged_at=at(0.9))
    with pytest.raises(ValueError, match="bridge timestamp"):
        SelectedVisit("t", "t", t_ep, at(1), "positive", bridged_at=at(11.1))

    # SelectedSource.bridge_eligible invariants
    assert SelectedSource("t", t_ep, at(1), "ordinary", False, True).bridge_eligible
    assert SelectedSource("t", t_ep, at(1), "correlated", True, True).bridge_eligible
    with pytest.raises(ValueError, match="class or consumption"):
        SelectedSource("t", None, None, "none", False, cast(Any, "yes"))
    with pytest.raises(ValueError, match="unobserved source"):
        SelectedSource("t", None, None, "none", False, True)
    with pytest.raises(ValueError, match="bridge eligibility"):
        SelectedSource("t", t_ep, at(1), "ordinary", True, True)
    with pytest.raises(ValueError, match="bridge eligibility"):
        SelectedSource("t", t_ep, at(1), "interaction", True, True)


def test_selected_path_v3_bridged_predecessor_and_chronology_invariants() -> None:
    s1 = SelectedVisit("s", "s", f"s:1:{at(0).isoformat()}", at(0), "positive")
    m1 = SelectedVisit("m", "m", f"m:1:{at(5).isoformat()}", at(5), "positive")
    t1 = SelectedVisit(
        "t", "t", f"t:1:{at(2).isoformat()}", at(2), "positive", bridged_at=at(5)
    )
    u1 = SelectedVisit("u", "u", f"u:1:{at(6).isoformat()}", at(6), "positive")
    v1 = SelectedVisit("v", "v", f"v:1:{at(7).isoformat()}", at(7), "positive")
    w1 = SelectedVisit("w", "w", f"w:1:{at(8).isoformat()}", at(8), "positive")

    # Valid path with bridged visit
    p_valid = SelectedPath((s1, m1, t1), (s1, m1, t1), at(5), "confirmed")
    assert p_valid.updated_at == at(5)

    # Valid evicted path where bridged visit opens both visits and route (len == 4)
    p_evicted = SelectedPath((t1, u1, v1, w1), (t1, u1, v1, w1), at(8), "confirmed")
    assert p_evicted.visits[0].bridged_at == at(5)

    # Bridged visit cannot open unevicted visits (len < 4)
    with pytest.raises(
        ValueError, match="Bridged visit cannot open an unevicted history"
    ):
        SelectedPath((t1, u1), (t1, u1), at(6))

    # Bridged visit in visits requires visits[index - 1].causal_at == bridged_at
    m_wrong = SelectedVisit("m", "m", f"m:1:{at(4).isoformat()}", at(4), "positive")
    with pytest.raises(ValueError, match="matching causal predecessor"):
        SelectedPath((s1, m_wrong, t1), (s1, m_wrong, t1), at(5))

    # Bridged visit cannot open an unevicted route when still inside visits[1:]
    with pytest.raises(
        ValueError, match="Bridged visit cannot open an unevicted route"
    ):
        SelectedPath((s1, m1, t1, u1), (t1, u1), at(6))

    # Bridged route visit requires unbridged predecessor (not another bridged visit)
    t_b2 = SelectedVisit(
        "t2", "t2", f"t2:1:{at(3).isoformat()}", at(3), "positive", bridged_at=at(5)
    )
    with pytest.raises(ValueError, match="unbridged cross-zone predecessor"):
        SelectedPath((s1, m1, t1, t_b2), (s1, m1, t1, t_b2), at(5))

    # Bridged route visit requires previous.at == bridged_at
    m_alt = SelectedVisit("m", "m", f"m:1:{at(4).isoformat()}", at(4), "positive")
    x_at5 = SelectedVisit("x", "x", f"x:1:{at(5).isoformat()}", at(5), "positive")
    with pytest.raises(ValueError, match="unbridged cross-zone predecessor"):
        SelectedPath(
            (s1, m_alt, x_at5, t1),
            (s1, m_alt, t1),
            at(5),
        )

    # Bridged route visit requires cross-zone predecessor
    t_same_zone = SelectedVisit(
        "t", "m", f"t:1:{at(2).isoformat()}", at(2), "positive", bridged_at=at(5)
    )
    with pytest.raises(ValueError, match="unbridged cross-zone predecessor"):
        SelectedPath((s1, m1, t_same_zone), (s1, m1, t_same_zone), at(5))

    # Dual (at, causal_at) chronology check on same node:
    # gen1 at=6 (causal_at=6), gen2 at=4 bridged_at=7 (causal_at=7) -> ats inverted
    t_gen1 = SelectedVisit(
        "t", "t", f"t:1:{at(6).isoformat()}", at(6), "positive", branch_active=False
    )
    m_7 = SelectedVisit("m", "m", f"m:1:{at(7).isoformat()}", at(7), "positive")
    t_gen2 = SelectedVisit(
        "t", "t", f"t:2:{at(4).isoformat()}", at(4), "positive", bridged_at=at(7)
    )
    with pytest.raises(ValueError, match="chronology is inconsistent"):
        SelectedPath((t_gen1, m_7, t_gen2), (t_gen1, m_7, t_gen2), at(7))


def test_observe_with_bridges_branch_a_branch_b_and_correlated() -> None:
    # Branch A: existing path S -> M bridges early T
    scene = _BridgeScene()
    assert scene.send_with_bridges("s", 0)[0] is None
    assert scene.send_with_bridges("m", 1)[0] is not None  # path (s, m)
    # Clear m so m(1) is no longer branch_active when walking back to s
    scene.states["m"] = replace(
        scene.states["m"],
        status="clear",
        clear_emitted=True,
        alias_states=(("binary_sensor.m", "off"),),
    )
    scene.reducer.reconcile(scene.current, at(1.5))
    # Walk back to s -> path (s, m, s) at t=2
    assert scene.send_with_bridges("s", 2)[0] is not None
    # Early arrival on t at t=3 (unlinked -> bridge_eligible=True)
    auth_t, bridged_t = scene.send_with_bridges("t", 3)
    assert auth_t is None and bridged_t == ()
    src_t = next(s for s in scene.reducer.sources if s.node_id == "t")
    assert src_t.bridge_eligible and not src_t.consumed
    # Now m arrives at t=7 -> continues (s, m, s) -> m AND bridges t!
    auth_m, bridged_m = scene.send_with_bridges("m", 7)
    assert auth_m is not None and auth_m.authorized
    assert len(bridged_m) == 1
    b_auth, b_kind = bridged_m[0]
    assert b_kind == "positive"
    assert b_auth.reason == "early_arrival_bridge"
    assert b_auth.provenance_kind == "early_arrival_bridge"
    assert b_auth.target_node_id == "t"
    assert b_auth.authorized_at == at(7)
    assert b_auth.track_confidence == "confirmed"
    assert b_auth.path_node_ids == ("s", "m", "t")
    assert b_auth.selected_source_episode_ids == (auth_m.target_episode_id,)
    src_t_after = next(s for s in scene.reducer.sources if s.node_id == "t")
    assert src_t_after.consumed and not src_t_after.bridge_eligible
    path = next(p for p in scene.reducer.paths if p is not None)
    assert path.endpoint.node_id == "t"
    assert path.endpoint.bridged_at == at(7)
    assert path.endpoint.at == at(3)

    # Branch B: fresh origin S -> M bridges early correlated T
    scene_b = _BridgeScene()
    assert scene_b.send_with_bridges("s", 0)[0] is None  # fresh origin S
    auth_corr, bridged_corr = scene_b.send_with_bridges(
        "t", 2, kind="correlated_positive"
    )
    assert auth_corr is None and bridged_corr == ()
    src_corr = next(s for s in scene_b.reducer.sources if s.node_id == "t")
    assert (
        src_corr.origin == "correlated"
        and src_corr.consumed
        and src_corr.bridge_eligible
    )

    auth_m2, bridged_m2 = scene_b.send_with_bridges("m", 6)
    assert auth_m2 is not None and auth_m2.authorized
    assert len(bridged_m2) == 1
    b2_auth, b2_kind = bridged_m2[0]
    assert b2_kind == "correlated_positive"
    assert b2_auth.track_confidence == "provisional"
    assert b2_auth.path_node_ids == ("s", "m", "t")
    src_corr_after = next(s for s in scene_b.reducer.sources if s.node_id == "t")
    assert src_corr_after.consumed and not src_corr_after.bridge_eligible

    # observe() wrapper returns authorization only
    eff_u, st_u = scene_b.fact("u", 8)
    auth_u = scene_b.reducer.observe(eff_u, st_u, scene_b.current)
    assert auth_u is not None and auth_u.target_node_id == "u"


def test_bridge_live_multi_alias_started_at_and_revocation_guards() -> None:
    pmap = _corridor_map(multi_alias_nodes={"t"})
    scene = _BridgeScene(pmap)
    scene.send_with_bridges("s", 0)
    scene.send_with_bridges("t", 2)
    src_t = next(s for s in scene.reducer.sources if s.node_id == "t")
    assert src_t.bridge_eligible

    # Sibling alias advances last_event_at without changing started_at -> stays eligible
    scene.states["t"] = replace(
        scene.states["t"], last_event_at=at(5), advanced_at=at(5)
    )
    scene.reducer.reconcile(scene.current, at(5))
    assert next(s for s in scene.reducer.sources if s.node_id == "t").bridge_eligible

    # Revoke explicitly via revoke_bridge_eligible
    scene.reducer.revoke_bridge_eligible("missing", "x")
    scene.reducer.revoke_bridge_eligible("t", "wrong:1:2026-11-27T03:29:02+00:00")
    assert next(s for s in scene.reducer.sources if s.node_id == "t").bridge_eligible
    scene.reducer.revoke_bridge_eligible("t", src_t.episode_id or "")
    assert not next(
        s for s in scene.reducer.sources if s.node_id == "t"
    ).bridge_eligible
    # Idempotent when already False
    scene.reducer.revoke_bridge_eligible("t", src_t.episode_id or "")

    # Health warning, cadence warning, expired valid_until, >10s window, and clear
    for label in ("health", "cadence", "valid_until", "window_expiry", "clear"):
        sc = _BridgeScene()
        sc.send_with_bridges("s", 0)
        if label == "health":
            sc.send_with_bridges("t", 2, health_warning=True)
            assert not next(
                s for s in sc.reducer.sources if s.node_id == "t"
            ).bridge_eligible
        elif label == "cadence":
            sc.send_with_bridges("t", 2, cadence_warning=True)
            assert not next(
                s for s in sc.reducer.sources if s.node_id == "t"
            ).bridge_eligible
        elif label == "valid_until":
            sc.send_with_bridges("t", 2, valid_until=at(4))
            assert next(
                s for s in sc.reducer.sources if s.node_id == "t"
            ).bridge_eligible
            auth_m, bridged_m = sc.send_with_bridges("m", 5)
            assert auth_m is not None and bridged_m == ()
        elif label == "window_expiry":
            sc.send_with_bridges("t", 2)
            assert next(
                s for s in sc.reducer.sources if s.node_id == "t"
            ).bridge_eligible
            # Pure clock advancement does not mutate bridge_eligible (HEALTH001)
            sc.reducer.reconcile(sc.current, at(12.1))
            assert next(
                s for s in sc.reducer.sources if s.node_id == "t"
            ).bridge_eligible
            # Yet M arriving past the 10s window refuses to bridge T
            auth_m, bridged_m = sc.send_with_bridges("m", 12.1)
            assert auth_m is not None and bridged_m == ()
        else:
            sc.send_with_bridges("t", 2)
            sc.states["t"] = replace(
                sc.states["t"],
                status="clear",
                clear_emitted=True,
                alias_states=(("binary_sensor.t", "off"),),
            )
            sc.reducer.reconcile(sc.current, at(4))
            assert not next(
                s for s in sc.reducer.sources if s.node_id == "t"
            ).bridge_eligible


def test_observe_with_bridges_exclusions_and_multi_target_cap() -> None:
    # Exclusions: direct neighbor of S (tri), same zone as M (same_m),
    # covered node (cov), older than S (old_t), and 5 targets (t1..t5 -> cap 4)
    edges = (
        ("s0", "s"),
        ("s", "m"),
        ("s", "tri"),
        ("m", "tri"),
        ("m", "same_m"),
        ("m", "cov"),
        ("cov", "cov0"),
        ("m", "old_t"),
        ("m", "t1"),
        ("m", "t2"),
        ("m", "t3"),
        ("m", "t4"),
        ("m", "t5"),
    )
    pmap = _corridor_map(edges, zones={"same_m": "m"})
    scene = _BridgeScene(pmap, count=2)

    # Cover "cov" on slot 1 via cov0 -> cov (at t=1)
    scene.send_with_bridges("cov0", 0)
    assert scene.send_with_bridges("cov", 1)[0] is not None

    # old_t arrives before s; s0 -> s establishes slot 2 at t=3
    scene.send_with_bridges("old_t", 2)
    scene.send_with_bridges("s0", 2.5)
    assert scene.send_with_bridges("s", 3)[0] is not None  # slot 2: s0 -> s (t=3)

    # Same-zone as M and 5 targets arrive in monotonic order between s (t=3) and m (t=9)
    # t2 arrives before t1 at the same timestamp t=5 -> sorted by (at, node_id)
    scene.send_with_bridges("same_m", 4)
    scene.send_with_bridges("t2", 5)
    scene.send_with_bridges("t1", 5)
    scene.send_with_bridges("t3", 6)
    scene.send_with_bridges("t4", 7)
    scene.send_with_bridges("t5", 8)

    auth_m, bridged = scene.send_with_bridges("m", 9)
    assert auth_m is not None and auth_m.authorized
    assert [a.target_node_id for a, _ in bridged] == ["t1", "t2", "t3", "t4"]
    # Excluded targets remain unbridged
    assert next(s for s in scene.reducer.sources if s.node_id == "t5").bridge_eligible
    assert next(
        s for s in scene.reducer.sources if s.node_id == "old_t"
    ).bridge_eligible
    assert next(
        s for s in scene.reducer.sources if s.node_id == "same_m"
    ).bridge_eligible

    # Triangle exclusion: tri adjacent to both S and M is never bridged via S -> M
    tri_map = _corridor_map((("s", "m"), ("s", "tri"), ("m", "tri")))
    tri_scene = _BridgeScene(tri_map, count=2)
    tri_scene.send_with_bridges("tri", 3, kind="correlated_positive")
    tri_scene.send_with_bridges("s", 3)
    auth_tm, bridged_tm = tri_scene.send_with_bridges("m", 5)
    assert auth_tm is not None and auth_tm.authorized
    assert bridged_tm == ()
    assert next(
        s for s in tri_scene.reducer.sources if s.node_id == "tri"
    ).bridge_eligible

    # Round-trip the 4-bridged evicted path through JSON encode/decode + restore
    raw_paths = _wire_json(
        [asdict(p) if p is not None else None for p in scene.reducer.paths]
    )
    raw_sources = _wire_json([asdict(s) for s in scene.reducer.sources])
    restored = SelectedPaths(scene.map, scene.nodes, 2)
    restored.restore(decode_paths(raw_paths), decode_sources(raw_sources), at(9))
    assert restored.paths == scene.reducer.paths
    assert restored.sources == scene.reducer.sources


def test_adopt_set_count_restore_and_decoder_v3_boundaries() -> None:
    scene = _BridgeScene()
    scene.send_with_bridges("s", 0)
    scene.send_with_bridges("t", 2)
    # set_count(2 -> 1) at t=5 and t=13 preserves lifecycle bridge_eligible
    scene.reducer.set_count(1, at(5))
    assert next(s for s in scene.reducer.sources if s.node_id == "t").bridge_eligible
    scene.reducer.set_count(1, at(13))
    assert next(s for s in scene.reducer.sources if s.node_id == "t").bridge_eligible

    # set_count(0) clears bridge_eligible
    scene2 = _BridgeScene()
    scene2.send_with_bridges("t", 2)
    assert next(s for s in scene2.reducer.sources if s.node_id == "t").bridge_eligible
    scene2.reducer.set_count(0, at(4))
    assert not next(
        s for s in scene2.reducer.sources if s.node_id == "t"
    ).bridge_eligible

    # adopt rejects early_arrival_bridge authorization
    scene3 = _BridgeScene()
    eff_t, st_t = scene3.fact("t", 2)
    scene3.reducer.observe(eff_t, st_t, scene3.current)
    bridge_auth = TraversalAuthorization(
        "t",
        "t",
        eff_t.episode_id,
        at(2),
        True,
        "early_arrival_bridge",
        track_confidence="provisional",
        path_node_ids=("m", "t"),
        provenance_kind="early_arrival_bridge",
        selected_source_episode_ids=(f"m:1:{at(2).isoformat()}",),
    )
    scene3.reducer.adopt(eff_t, st_t, bridge_auth)
    assert all(p is None for p in scene3.reducer.paths)

    # restore rejects count=0 with bridge_eligible=True (via correlated consumed source)
    zero_reducer = SelectedPaths(scene3.map, scene3.nodes, 0)
    corr_sources = tuple(
        SelectedSource("t", f"t:1:{at(2).isoformat()}", at(2), "correlated", True, True)
        if s.node_id == "t"
        else s
        for s in zero_reducer.sources
    )
    with pytest.raises(ValueError, match="Count zero cannot retain usable origins"):
        zero_reducer.restore((), corr_sources, at(5))

    # restore allows continuous healthy bridge_eligible source past 10s
    # (the 10-second bridge window is enforced at bridge time)
    non_zero = SelectedPaths(scene3.map, scene3.nodes, 1)
    non_zero.restore((None,), corr_sources, at(13))
    assert next(s for s in non_zero.sources if s.node_id == "t").bridge_eligible

    # restore rejects latest == generation with bridge_eligible=True when in path
    scene4 = _BridgeScene()
    scene4.send_with_bridges("s", 0)
    scene4.send_with_bridges("t", 2, kind="correlated_positive")
    _, bridged4 = scene4.send_with_bridges("m", 5)
    assert len(bridged4) == 1
    bad_sources = tuple(
        replace(s, origin="correlated", consumed=True, bridge_eligible=True)
        if s.node_id == "t"
        else s
        for s in scene4.reducer.sources
    )
    with pytest.raises(ValueError, match="not accounted by its ledger"):
        SelectedPaths(scene4.map, scene4.nodes, 2).restore(
            scene4.reducer.paths, bad_sources, at(5)
        )

    # restore rejects cross-path dual chronology inversion:
    # gen1 bridged at t=5 (at=2, causal_at=5), followed by u at t=6, then t clears
    # (so t gen1 is neither endpoint nor branch_active);
    # source has gen2 at t=3 (at=3, causal_at=3 < gen1.causal_at=5)
    assert scene4.send_with_bridges("u", 6)[0] is not None
    scene4.states["t"] = replace(
        scene4.states["t"],
        status="clear",
        clear_emitted=True,
        alias_states=(("binary_sensor.t", "off"),),
    )
    scene4.reducer.reconcile(scene4.current, at(6.5))
    bad_chrono_sources = tuple(
        SelectedSource("t", f"t:2:{at(3).isoformat()}", at(3), "ordinary", True, False)
        if s.node_id == "t"
        else s
        for s in scene4.reducer.sources
    )
    with pytest.raises(ValueError, match="chronology differs across paths"):
        SelectedPaths(scene4.map, scene4.nodes, 2).restore(
            scene4.reducer.paths,
            bad_chrono_sources,
            at(6.5),
        )

    # Decoders reject missing v3 fields and non-bool bridge_eligible
    raw_paths = _wire_json(
        [asdict(p) if p is not None else None for p in scene4.reducer.paths]
    )
    raw_sources = _wire_json([asdict(s) for s in scene4.reducer.sources])
    assert decode_paths(raw_paths) == scene4.reducer.paths
    assert decode_sources(raw_sources) == scene4.reducer.sources

    missing_bridged = _wire_json(raw_paths)
    del missing_bridged[0]["visits"][0]["bridged_at"]
    with pytest.raises(ValueError, match="missing or unexpected fields"):
        decode_paths(missing_bridged)

    missing_eligible = _wire_json(raw_sources)
    del missing_eligible[0]["bridge_eligible"]
    with pytest.raises(ValueError, match="missing or unexpected fields"):
        decode_sources(missing_eligible)

    bad_eligible = _wire_json(raw_sources)
    bad_eligible[0]["bridge_eligible"] = "true"
    with pytest.raises(ValueError, match="boolean"):
        decode_sources(bad_eligible)


def test_policy_predicted_to_active_via_early_arrival_bridge_and_rejections() -> None:
    from custom_components.predictive_controls.zone_model.policy import (
        POLICY_CALIBRATIONS,
        ZonePolicy,
    )
    from custom_components.predictive_controls.zone_model.types import (
        ZoneBeliefState,
    )

    predicted_state = ZonePolicyState(
        zone="t",
        profile_name="stay_presence",
        active=True,
        last_evaluated_at=at(3),
        phase="predicted",
        activation_provenance="prediction",
        prediction_expires_at=at(18),
        prediction_source_episode_id=f"u:1:{at(3).isoformat()}",
        prediction_probability=0.9,
        prediction_support=12,
    )
    policy = ZonePolicy(
        "t",
        POLICY_CALIBRATIONS["stay_presence"],
        at(3),
        state=predicted_state,
    )
    assert policy.state.phase == "predicted"
    assert policy.state.active

    belief_low = ZoneBeliefState(
        zone="t",
        profile_name="stay_presence",
        log_odds=-2.0,
        last_updated_at=at(3),
        context="cleared_without_outward",
    )

    # Promote directly from predicted -> active via early_arrival_bridge at t=5
    t_ep = f"t:1:{at(2).isoformat()}"
    m_ep = f"m:1:{at(5).isoformat()}"
    t_state = EpisodeState(
        node_id="t",
        zone="t",
        profile_name="stay_presence",
        generation=1,
        episode_id=t_ep,
        status="asserted",
        started_at=at(2),
        last_event_at=at(2),
        advanced_at=at(5),
        alias_states=(("mmwave", "on"),),
        traversal_valid_until=at(62),
    )
    b_effect = EpisodeEffect("t", "t", t_ep, "positive", at(5))
    b_auth = TraversalAuthorization(
        target_node_id="t",
        target_zone="t",
        target_episode_id=t_ep,
        authorized_at=at(5),
        authorized=True,
        reason="early_arrival_bridge",
        track_confidence="confirmed",
        path_node_ids=("s", "m", "t"),
        provenance_kind="early_arrival_bridge",
        selected_source_episode_ids=(m_ep,),
    )
    belief_high = ZoneBeliefState(
        zone="t",
        profile_name="stay_presence",
        log_odds=3.5,
        last_updated_at=at(5),
        context="asserted",
        generation_episode_id=t_ep,
    )
    update = policy.evaluate(
        at(5),
        belief_low,
        belief_high,
        local_state=t_state,
        local_effect=b_effect,
        authorization=b_auth,
    )
    assert update.decision.active_after
    assert update.decision.reason == "early_arrival_bridge"
    assert policy.state.phase == "active"
    assert policy.state.activation_reason == "early_arrival_bridge"
    assert policy.state.activation_provenance_kind == "early_arrival_bridge"
    assert policy.state.activation_source_episode_ids == (m_ep,)

    # Invalid early_arrival_bridge states rejected by _authorization_valid
    assert not policy._authorization_valid(
        at(5), replace(t_state, status="clear"), b_auth
    )
    assert not policy._authorization_valid(
        at(5), replace(t_state, last_event_at=at(6)), b_auth
    )
    assert not policy._authorization_valid(
        at(5), replace(t_state, started_at=at(-6), last_event_at=at(2)), b_auth
    )


def test_engine_same_zone_m_t_and_multi_sensor_t1_t2_and_direct_departure() -> None:
    from custom_components.predictive_controls.zone_model.engine import ZoneModelEngine
    from custom_components.predictive_controls.zone_model.persistence import (
        restore_target_state,
        serialize_target_state,
        target_map_fingerprint,
    )
    from custom_components.predictive_controls.zone_model.types import SensorInput

    # Case A: Multi-sensor zone "room" where t2 already established newer evidence
    # via b -> c -> t2 at t=3, while t1 fired earlier at t=2 and gets bridged via
    # a -> s -> m at t=5. Covers generation_episode_id != target_episode_id and
    # observation.at < evidence.latest.at without regressing evidence.latest.at.
    dual_entry_map = _corridor_map(
        edges=(("a", "s"), ("s", "m"), ("m", "t1"), ("b", "c"), ("c", "t2")),
        zones={
            "a": "a",
            "s": "s",
            "m": "m",
            "b": "b",
            "c": "c",
            "t1": "room",
            "t2": "room",
        },
    )
    engine = ZoneModelEngine(dual_entry_map, 2, at(0))
    engine.observe(SensorInput("binary_sensor.a", "on", at(0)))
    engine.observe(SensorInput("binary_sensor.s", "on", at(1)))
    engine.observe(SensorInput("binary_sensor.b", "on", at(1.2)))
    engine.observe(SensorInput("binary_sensor.c", "on", at(1.5)))
    # t1 fires early at t=2 (not adjacent to s or c -> jump, bridge_eligible=True)
    engine.observe(SensorInput("binary_sensor.t1", "on", at(2)))
    # t2 arrives via c at t=3 (sets room's evidence.latest.at = at(3) & gen = t2)
    engine.observe(SensorInput("binary_sensor.t2", "on", at(3)))
    # m arrives via s at t=5 -> bridges t1@2 without regressing evidence.latest.at
    engine.observe(SensorInput("binary_sensor.m", "on", at(5)))
    room_belief = next(
        b for b in engine.snapshot.belief_states if b.zone == "room"
    )
    assert room_belief.occupancy_evidence is not None
    assert room_belief.occupancy_evidence.latest.at == at(3)
    # Round-trip serialized v3 target state cleanly
    wire = serialize_target_state(dual_entry_map, engine)
    restored = restore_target_state(dual_entry_map, wire, at(5))
    assert restored.snapshot == engine.snapshot

    # Legacy v2 fingerprint is rejected before decoding
    stale_wire = dict(wire)
    stale_wire["map_fingerprint"] = target_map_fingerprint(dual_entry_map) + "0"
    with pytest.raises(ValueError, match="Target map fingerprint is incompatible"):
        restore_target_state(dual_entry_map, stale_wire, at(5))

    # Case B: T1 and T2 in distinct target zones (a -> s -> m -> t1, m -> t2, t2 -> u)
    # both fire early before m; m bridges both (t1 then t2), and u departs from t2.
    multi_t_map = _corridor_map(
        edges=(("a", "s"), ("s", "m"), ("m", "t1"), ("m", "t2"), ("t2", "u")),
    )
    engine2 = ZoneModelEngine(multi_t_map, 2, at(0))
    engine2.observe(SensorInput("binary_sensor.a", "on", at(0)))
    engine2.observe(SensorInput("binary_sensor.s", "on", at(1)))
    engine2.observe(SensorInput("binary_sensor.t1", "on", at(2)))
    engine2.observe(SensorInput("binary_sensor.t2", "on", at(4)))
    engine2.observe(SensorInput("binary_sensor.m", "on", at(6)))
    # Both t1 and t2 were bridged in order (t2 on main route, t1 on branch)
    active_paths = [p for p in engine2.snapshot.selected_paths if p is not None]
    assert len(active_paths) == 1
    assert tuple(v.node_id for v in active_paths[0].route) == ("a", "s", "m", "t2")
    assert tuple(
        tuple(v.node_id for v in b) for b in active_paths[0].branch_routes
    ) == (("a", "s", "m", "t1"),)
    t1_policy = next(p for p in engine2.snapshot.policy_states if p.zone == "t1")
    t2_policy = next(p for p in engine2.snapshot.policy_states if p.zone == "t2")
    assert t1_policy.active and t1_policy.activation_reason == "early_arrival_bridge"
    assert t2_policy.active and t2_policy.activation_reason == "early_arrival_bridge"
    assert t2_policy.activation_episode_id == f"t2:1:{at(4).isoformat()}"
    # Direct departure from bridged t2 -> u marks t2's evidence resolved
    engine2.observe(SensorInput("binary_sensor.u", "on", at(8)))
    t2_belief = next(b for b in engine2.snapshot.belief_states if b.zone == "t2")
    assert t2_belief.occupancy_evidence is not None
    assert t2_belief.occupancy_evidence.resolution_kind == "direct_departure"
    # Round-trip snapshot cleanly
    restored2 = restore_target_state(
        multi_t_map, serialize_target_state(multi_t_map, engine2), at(8)
    )
    assert restored2.snapshot == engine2.snapshot


def test_engine_prediction_confirmed_revokes_bridge_and_restore_rejects() -> None:
    from custom_components.predictive_controls.zone_model.engine import ZoneModelEngine
    from custom_components.predictive_controls.zone_model.types import SensorInput

    # Runtime path: e0 -> entry -> a (confirmed track) predicts "room" via t1;
    # t2 (also in "room", not adjacent to a) fires -> prediction_confirmed
    # revokes t2.bridge_eligible so m arriving later does NOT bridge t2.
    pmap = _corridor_map(
        edges=(("e0", "entry"), ("entry", "a"), ("a", "t1"), ("s", "m"), ("m", "t2")),
        zones={
            "e0": "e0",
            "entry": "entry",
            "a": "a",
            "s": "s",
            "m": "m",
            "t1": "room",
            "t2": "room",
        },
    )
    engine = ZoneModelEngine(pmap, 2, at(0))
    for _ in range(10):
        assert engine.prediction_manager.chain.observe("a", "t1")
    engine.observe(SensorInput("binary_sensor.e0", "on", at(0)))
    engine.observe(SensorInput("binary_sensor.entry", "on", at(0.5)))
    engine.observe(SensorInput("binary_sensor.a", "on", at(1)))
    assert (
        next(p for p in engine.snapshot.policy_states if p.zone == "room").phase
        == "predicted"
    )
    engine.observe(SensorInput("binary_sensor.t2", "on", at(2)))
    room_pol = next(p for p in engine.snapshot.policy_states if p.zone == "room")
    assert room_pol.activation_reason == "prediction_confirmed"
    t2_src = next(s for s in engine.snapshot.selected_sources if s.node_id == "t2")
    assert not t2_src.bridge_eligible

    # Snapshot restore rejects tampered prediction_confirmed with bridge_eligible=True
    tampered_sources = tuple(
        replace(s, bridge_eligible=True) if s.node_id == "t2" else s
        for s in engine.snapshot.selected_sources
    )
    with pytest.raises(
        ValueError,
        match="Evidence-active policy is not bound to its acquisition episode",
    ):
        ZoneModelEngine.restore(
            pmap,
            replace(engine.snapshot, selected_sources=tampered_sources),
            (),
            at(2),
            prediction_state=engine.prediction_manager.serialize(),
        )


def test_engine_audit_and_snapshot_restore_reject_invalid_early_arrival_bridge() -> (
    None
):
    from custom_components.predictive_controls.zone_model.engine import ZoneModelEngine
    from custom_components.predictive_controls.zone_model.types import (
        PolicyDecision,
        SensorInput,
    )

    pmap = _corridor_map(
        edges=(("a", "s"), ("s", "m"), ("m", "t"), ("t", "u")),
        interaction_nodes={"u"},
    )
    engine = ZoneModelEngine(pmap, 2, at(0))
    engine.observe(SensorInput("binary_sensor.a", "on", at(0)))
    engine.observe(SensorInput("binary_sensor.s", "on", at(1)))
    engine.observe(SensorInput("binary_sensor.t", "on", at(2)))
    engine.observe(SensorInput("binary_sensor.m", "on", at(5)))
    snap = engine.snapshot
    audit_rows = engine.audit_rows
    t_pol = next(p for p in snap.policy_states if p.zone == "t")
    assert t_pol.activation_reason == "early_arrival_bridge"
    # Valid restore succeeds
    restored = ZoneModelEngine.restore(pmap, snap, audit_rows, at(5))
    assert restored.snapshot == snap

    # 1. Restore rejects early_arrival_bridge when path step (a, m) is non-adjacent
    bad_path_pol = tuple(
        replace(p, activation_path_node_ids=("a", "m", "t")) if p.zone == "t" else p
        for p in snap.policy_states
    )
    with pytest.raises(
        ValueError, match="Early-arrival bridge activation is not episode-derived"
    ):
        ZoneModelEngine.restore(
            pmap, replace(snap, policy_states=bad_path_pol), (), at(5)
        )

    # 2. ZonePolicyState rejects activation_at != source_at; restore rejects bad node
    with pytest.raises(
        ValueError, match="Early-arrival bridge witness or skew is invalid"
    ):
        replace(t_pol, activation_at=at(4))
    bad_node_pol = tuple(
        replace(p, activation_path_node_ids=("missing", "m", "t"))
        if p.zone == "t"
        else p
        for p in snap.policy_states
    )
    with pytest.raises(
        ValueError, match="Early-arrival bridge activation is not episode-derived"
    ):
        ZoneModelEngine.restore(
            pmap, replace(snap, policy_states=bad_node_pol), (), at(5)
        )

    # 3. Audit validation rejects incomplete identity (health_warning=True)
    valid_audit = next(
        row for row in audit_rows if row.traversal_reason == "early_arrival_bridge"
    )
    bad_identity_audit = replace(valid_audit, health_warning=True)
    with pytest.raises(
        ValueError, match="Early-arrival bridge audit identity is incomplete"
    ):
        ZoneModelEngine.restore(pmap, snap, (bad_identity_audit,), at(5))

    # 4. Audit validation rejects incompatible target/source (non-adjacent source)
    s_ep = next(ep for ep in snap.episode_states if ep.node_id == "s").episode_id
    assert s_ep is not None
    bad_target_audit: PolicyDecision = replace(
        valid_audit,
        evidence_ids=(s_ep, cast(str, valid_audit.episode_id)),
    )
    with pytest.raises(
        ValueError, match="Early-arrival bridge audit target is incompatible"
    ):
        ZoneModelEngine.restore(pmap, snap, (bad_target_audit,), at(5))


def test_branching_from_evicted_bridged_prefix_and_unevicted_rejections() -> None:
    """Branching from an evicted bridged prefix must succeed; forgeries must fail."""
    from custom_components.predictive_controls.zone_model.engine import ZoneModelEngine
    from custom_components.predictive_controls.zone_model.types import SensorInput

    pmap = _corridor_map(
        edges=(
            ("a", "s"),
            ("s", "m"),
            ("m", "t"),
            ("t", "u"),
            ("u", "v"),
            ("v", "w"),
            ("t", "x"),
        )
    )
    engine = ZoneModelEngine(pmap, 1, at(0))
    # Establish a confirmed track at s via a -> s so t@2 is rejected as an
    # unsupported jump and then retroactively bridged when m@5 arrives.
    engine.observe(SensorInput("binary_sensor.a", "on", at(0)))
    engine.observe(SensorInput("binary_sensor.s", "on", at(1)))
    engine.observe(SensorInput("binary_sensor.t", "on", at(2)))
    engine.observe(SensorInput("binary_sensor.m", "on", at(5)))
    # Advance three hops u -> v -> w while t remains ON (branch_active=True)
    # so m is evicted and t* becomes index 0 of both route and visits.
    engine.observe(SensorInput("binary_sensor.u", "on", at(10)))
    engine.observe(SensorInput("binary_sensor.v", "on", at(15)))
    engine.observe(SensorInput("binary_sensor.w", "on", at(20)))
    path_before = engine.snapshot.selected_paths[0]
    assert path_before is not None
    assert tuple(v.node_id for v in path_before.route) == ("t", "u", "v", "w")
    assert path_before.route[0].bridged_at == at(5)
    assert path_before.route[0].branch_active

    # Branching from evicted bridged prefix t* -> x produces route=(t*, x) (len 2)
    # while visits=(u, v, w, x) (len 4); must succeed and round-trip restore.
    engine.observe(SensorInput("binary_sensor.x", "on", at(25)))
    snap = engine.snapshot
    path_after = snap.selected_paths[0]
    assert path_after is not None
    assert tuple(v.node_id for v in path_after.route) == ("t", "x")
    assert tuple(v.node_id for v in path_after.visits) == ("u", "v", "w", "x")
    assert path_after.route[0].bridged_at == at(5)
    assert (
        ZoneModelEngine.restore(pmap, snap, engine.audit_rows, at(25)).snapshot == snap
    )

    # Negative forgery checks on SelectedPath.__post_init__:
    # 1) Bridged visit at route[0] when visits is unevicted (len < 4)
    v_s = SelectedVisit("s", "s", f"s:1:{at(0).isoformat()}", at(0), "positive")
    v_m = SelectedVisit("m", "m", f"m:1:{at(5).isoformat()}", at(5), "positive")
    v_t = SelectedVisit(
        "t", "t", f"t:1:{at(2).isoformat()}", at(2), "positive", bridged_at=at(5)
    )
    v_u = SelectedVisit("u", "u", f"u:1:{at(10).isoformat()}", at(10), "positive")
    v_x = SelectedVisit("x", "x", f"x:1:{at(12).isoformat()}", at(12), "positive")
    with pytest.raises(
        ValueError, match="Bridged visit cannot open an unevicted route"
    ):
        SelectedPath(
            visits=(v_s, v_m, v_t),
            route=(v_t,),
            spatial_at=at(5),
            track_confidence="confirmed",
        )
    # 2) Bridged visit at route[0] when len(visits) == 4 but visit is in visits[1:]
    with pytest.raises(
        ValueError, match="Bridged visit cannot open an unevicted route"
    ):
        SelectedPath(
            visits=(v_s, v_m, v_t, v_u),
            route=(v_t, v_u),
            spatial_at=at(10),
            track_confidence="confirmed",
        )
    # 3) Bridged visit at route[0] not in visits but causal_at > visits[0].causal_at
    v_a = SelectedVisit("a", "a", f"a:1:{at(1).isoformat()}", at(1), "positive")
    v_b = SelectedVisit("b", "b", f"b:1:{at(3).isoformat()}", at(3), "positive")
    v_c = SelectedVisit("c", "c", f"c:1:{at(4).isoformat()}", at(4), "positive")
    with pytest.raises(
        ValueError, match="Bridged visit cannot open an unevicted route"
    ):
        SelectedPath(
            visits=(v_a, v_b, v_c, v_x),
            route=(v_t, v_x),
            spatial_at=at(12),
            track_confidence="confirmed",
        )


def test_repeated_bridge_acquisition_retains_occupancy_hold() -> None:
    """Stay-zone re-acquired via early_arrival_bridge after ordinary admission holds."""
    from custom_components.predictive_controls.zone_model.engine import ZoneModelEngine
    from custom_components.predictive_controls.zone_model.types import SensorInput

    pmap = _corridor_map(
        edges=(("a", "s"), ("s", "m"), ("m", "t"), ("m", "x"))
    )
    engine = ZoneModelEngine(pmap, 2, at(0))
    # Slot 0 stays at a (old timestamp t=0); slot 1 visits t via ordinary selected_path.
    engine.observe(SensorInput("binary_sensor.a", "on", at(0)))
    engine.observe(SensorInput("binary_sensor.s", "on", at(1)))
    engine.observe(SensorInput("binary_sensor.m", "on", at(2)))
    engine.observe(SensorInput("binary_sensor.t", "on", at(3)))
    t_belief_1 = next(b for b in engine.snapshot.belief_states if b.zone == "t")
    assert t_belief_1.occupancy_evidence is not None
    assert t_belief_1.occupancy_evidence.authorization_reason == "selected_path"

    # Slot 1 leaves t via m -> s (direct departure resolves t's occupancy_evidence)
    # and t clears and releases.
    engine.observe(SensorInput("binary_sensor.t", "off", at(4)))
    engine.observe(SensorInput("binary_sensor.m", "off", at(4)))
    engine.observe(SensorInput("binary_sensor.s", "off", at(4)))
    engine.observe(SensorInput("binary_sensor.m", "on", at(10)))
    engine.observe(SensorInput("binary_sensor.s", "on", at(12)))
    engine.observe(SensorInput("binary_sensor.m", "off", at(13)))
    engine.advance(at(1200))
    t_pol_released = next(p for p in engine.snapshot.policy_states if p.zone == "t")
    assert not t_pol_released.active
    t_belief_released = next(b for b in engine.snapshot.belief_states if b.zone == "t")
    assert t_belief_released.occupancy_evidence is not None
    assert t_belief_released.occupancy_evidence.resolved_at is not None
    assert t_belief_released.occupancy_evidence.authorization_reason == "selected_path"

    # Visit 2: out-of-order re-acquisition via early_arrival_bridge (t@1230, m@1234).
    engine.observe(SensorInput("binary_sensor.t", "on", at(1230)))
    assert not next(p for p in engine.snapshot.policy_states if p.zone == "t").active
    engine.observe(SensorInput("binary_sensor.m", "on", at(1234)))
    t_pol_bridged = next(p for p in engine.snapshot.policy_states if p.zone == "t")
    t_belief_bridged = next(b for b in engine.snapshot.belief_states if b.zone == "t")
    assert t_pol_bridged.active
    assert t_pol_bridged.activation_reason == "early_arrival_bridge"
    assert t_pol_bridged.retained_endpoint_hold
    assert t_belief_bridged.occupancy_evidence is not None
    assert t_belief_bridged.occupancy_evidence.authorization_reason == "selected_path"
    assert t_belief_bridged.occupancy_evidence.resolved_at is None

    # Now m branches to x (removing t from selected_paths.covered_zones) and t clears.
    # Because slot 0 at a is older than t@1230 (no count_complete), unresolved occupancy
    # evidence MUST keep retained_endpoint_hold active across decay and restore.
    engine.observe(SensorInput("binary_sensor.x", "on", at(1236)))
    engine.observe(SensorInput("binary_sensor.t", "off", at(1237)))
    engine.advance(at(2400))
    t_pol_held = next(p for p in engine.snapshot.policy_states if p.zone == "t")
    assert t_pol_held.active
    assert t_pol_held.retained_endpoint_hold
    assert (
        ZoneModelEngine.restore(pmap, engine.snapshot, engine.audit_rows, at(2400))
        .snapshot
        == engine.snapshot
    )


