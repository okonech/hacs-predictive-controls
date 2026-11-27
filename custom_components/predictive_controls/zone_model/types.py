"""Immutable target-model profile and episode types."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .path_health import PathHealthState
    from .selected_paths import SelectedPath, SelectedSource

PROFILE_NAMES = frozenset(
    {"entry_boundary", "stay_pir", "stay_presence", "transition_fast"}
)
SENSOR_STATES = frozenset({"off", "on", "pressed", "unavailable", "unknown"})
EPISODE_STATUSES = frozenset(
    {"asserted", "baseline", "clear", "clearing", "degraded", "unavailable"}
)
BELIEF_CONTEXTS = frozenset(
    {
        "asserted",
        "cleared_with_outward",
        "cleared_without_outward",
        "degraded_asserted",
        "unavailable",
    }
)
BELIEF_CONTRIBUTION_KINDS = frozenset(
    {
        "arrival_transition",
        "availability_clear",
        "count_zero",
        "context_expired",
        "elapsed_decay",
        "health_degraded",
        "health_recovered",
        "local_interaction",
        "local_positive",
        "outward_superseded",
        "stable_clear",
        "unavailable",
        "correlated_positive",
    }
)
CADENCE_WARNING_REASONS = frozenset(
    {"impossible_cadence", "sustained_flapping"}
)
HEALTH_WARNING_REASONS = frozenset({"assertion_timeout", "count_conflict"})
SPATIAL_WARNING_REASONS = frozenset({"unsupported_jump"})
RELIABILITY_WARNING_KINDS = frozenset(
    {"flapping", "suspected_stuck", "unsupported_jump"}
)
RELIABILITY_WARNING_REASONS = (
    CADENCE_WARNING_REASONS | HEALTH_WARNING_REASONS | SPATIAL_WARNING_REASONS
)
EPISODE_EFFECT_KINDS = frozenset(
    {
        "cadence_warning_cleared",
        "correlated_continuity_authorized",
        "correlated_flap_ignored",
        "correlated_positive",
        "health_degraded",
        "health_recovered",
        "impossible_cadence",
        "interaction",
        "positive",
        "stable_clear",
        "sustained_flapping",
    }
)
TRACK_CONFIDENCES = frozenset({"provisional", "confirmed"})
SUPPORT_STATES = frozenset({"moving", "settled"})
SUPPORT_TRANSITIONS = frozenset({"advanced", "coalesced", "created", "settled"})
POLICY_PHASES = frozenset({"inactive", "pending", "predicted", "active"})
ACTIVE_PROVENANCES = frozenset({"evidence", "restored_seed"})
ACTIVE_EVIDENCE_REASONS = frozenset(
    {
        "adjacent_authorized",
        "boundary_authorized",
        "early_arrival_bridge",
        "local_interaction",
        "missed_edge_authorized",
        "prediction_confirmed",
        "provisional_track_acquired",
        "same_zone_authorized",
        "selected_path",
        "settled_endpoint_reacquired",
        "settled_adjacent_transfer",
        "supported_gap_acquisition",
        "track_confirmed",
    }
)
EARLY_ARRIVAL_BRIDGE_WINDOW = timedelta(seconds=10)
PREDICTION_MATURITY_PROBABILITY = 0.85
PREDICTION_MATURITY_SUPPORT = 5.0


def require_utc(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field} must be timezone-aware UTC")


def _physical_episode_reference(episode_id: str) -> tuple[str, int, datetime]:
    """Read a canonical physical occurrence without importing either reducer."""

    if not isinstance(episode_id, str):
        raise ValueError("Physical episode reference must be a string")
    match = re.fullmatch(r"(.+):([1-9][0-9]*):(\d{4}-\d{2}-\d{2}T.+)", episode_id)
    if match is None:
        raise ValueError("Physical episode reference is malformed")
    node_id, generation, timestamp = match.groups()
    origin = datetime.fromisoformat(timestamp)
    require_utc(origin, "Physical episode origin")
    if timestamp != origin.isoformat():
        raise ValueError("Physical episode reference must be canonical")
    return node_id, int(generation), origin


def _finite_duration(value: timedelta) -> bool:
    return math.isfinite(value.total_seconds()) and value >= timedelta(0)


@dataclass(frozen=True)
class DecayCalibration:
    """One finite probability baseline and continuous-time constant."""

    baseline_probability: float
    time_constant: timedelta

    def __post_init__(self) -> None:
        if not math.isfinite(self.baseline_probability) or not (
            0.0 < self.baseline_probability < 1.0
        ):
            raise ValueError("Decay baseline probability must be finite and in (0, 1)")
        if not _finite_duration(self.time_constant) or self.time_constant == timedelta(
            0
        ):
            raise ValueError("Decay time constant must be finite and positive")


@dataclass(frozen=True)
class BeliefProfile:
    """Shared binary likelihoods and context decay calibration."""

    profile_id: str
    prior_probability: float
    positive_empty_likelihood: float
    positive_occupied_likelihood: float
    clear_empty_likelihood: float
    clear_occupied_likelihood: float
    asserted: DecayCalibration
    cleared_without_outward: DecayCalibration
    cleared_with_outward: DecayCalibration
    degraded_asserted: DecayCalibration
    unavailable: DecayCalibration

    def __post_init__(self) -> None:
        if self.profile_id not in PROFILE_NAMES:
            raise ValueError(f"Unknown belief profile: {self.profile_id}")
        if not math.isfinite(self.prior_probability) or not (
            0.0 < self.prior_probability < 1.0
        ):
            raise ValueError("Belief prior probability must be finite and in (0, 1)")
        likelihoods = (
            self.positive_empty_likelihood,
            self.positive_occupied_likelihood,
            self.clear_empty_likelihood,
            self.clear_occupied_likelihood,
        )
        if any(
            not math.isfinite(value) or not 0.0 < value <= 1.0 for value in likelihoods
        ):
            raise ValueError("Belief likelihoods must be finite and in (0, 1]")
        if self.positive_occupied_likelihood <= self.positive_empty_likelihood:
            raise ValueError("Positive evidence must favor occupied belief")
        if self.clear_occupied_likelihood >= self.clear_empty_likelihood:
            raise ValueError("Stable clear evidence must favor empty belief")

    def decay_for(self, context: str) -> DecayCalibration:
        match context:
            case "asserted":
                return self.asserted
            case "cleared_without_outward":
                return self.cleared_without_outward
            case "cleared_with_outward":
                return self.cleared_with_outward
            case "degraded_asserted":
                return self.degraded_asserted
            case "unavailable":
                return self.unavailable
            case _:
                raise ValueError(f"Unknown belief context: {context}")


@dataclass(frozen=True)
class OutwardContext:
    """OR-composed outward frontier for one source episode generation."""

    source_episode_id: str
    valid_until: datetime
    qualified_until: datetime | None = None

    def __post_init__(self) -> None:
        if not self.source_episode_id:
            raise ValueError("Outward context episode ID must be non-empty")
        require_utc(self.valid_until, "Outward context expiry")
        if self.qualified_until is not None:
            require_utc(self.qualified_until, "Qualified outward expiry")
            if self.qualified_until > self.valid_until:
                raise ValueError("Qualified outward expiry exceeds outward validity")


@dataclass(frozen=True)
class BeliefContribution:
    """One bounded explanation of a local belief or context change."""

    at: datetime
    kind: str
    context_before: str
    context_after: str
    log_odds_delta: float
    episode_id: str | None = None

    def __post_init__(self) -> None:
        require_utc(self.at, "Belief contribution time")
        if self.kind not in BELIEF_CONTRIBUTION_KINDS:
            raise ValueError(f"Unknown belief contribution kind: {self.kind}")
        if (
            self.context_before not in BELIEF_CONTEXTS
            or self.context_after not in BELIEF_CONTEXTS
        ):
            raise ValueError("Belief contribution context is invalid")
        if not math.isfinite(self.log_odds_delta):
            raise ValueError("Belief contribution delta must be finite")


@dataclass(frozen=True)
class OccupancyObservation:
    """One real physical occurrence, independent of bounded movement history."""

    node_id: str
    episode_id: str
    kind: str
    at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.at, datetime):
            raise ValueError("Occupancy observation time must be a datetime")
        require_utc(self.at, "Occupancy observation time")
        if self.kind not in {"positive", "correlated_positive"}:
            raise ValueError("Occupancy observation kind is invalid")
        node_id, _, origin = _physical_episode_reference(self.episode_id)
        if self.node_id != node_id or self.at != origin:
            raise ValueError("Occupancy observation identity is inconsistent")


@dataclass(frozen=True)
class OccupancyEvidence:
    """Qualified room admission and its latest unresolved local observation."""

    admission: OccupancyObservation
    latest: OccupancyObservation
    authorization_reason: str
    admission_probability: float
    resolved_at: datetime | None = None
    resolution_kind: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.admission, OccupancyObservation) or not isinstance(
            self.latest, OccupancyObservation,
        ):
            raise ValueError("Occupancy evidence requires physical observations")
        self.admission.__post_init__()
        self.latest.__post_init__()
        if self.admission.node_id == self.latest.node_id:
            _, admitted, _ = _physical_episode_reference(self.admission.episode_id)
            _, latest, _ = _physical_episode_reference(self.latest.episode_id)
            if latest < admitted or (
                latest == admitted and self.latest != self.admission
            ):
                raise ValueError("Occupancy physical generation is inconsistent")
        if self.authorization_reason not in ACTIVE_EVIDENCE_REASONS - {
            "local_interaction", "prediction_confirmed",
        }:
            raise ValueError("Occupancy admission authorization is invalid")
        if (
            isinstance(self.admission_probability, bool)
            or not isinstance(self.admission_probability, (int, float))
            or not math.isfinite(self.admission_probability)
            or not 0 < self.admission_probability < 1
            or self.latest.at < self.admission.at
        ):
            raise ValueError("Occupancy admission probability or chronology is invalid")
        if (self.resolved_at is None) != (self.resolution_kind is None):
            raise ValueError("Occupancy resolution fields must be paired")
        if self.resolved_at is not None:
            if not isinstance(self.resolved_at, datetime):
                raise ValueError("Occupancy resolution time must be a datetime")
            require_utc(self.resolved_at, "Occupancy resolution time")
            if self.resolved_at < self.latest.at or self.resolution_kind not in {
                "direct_departure", "count_complete",
            }:
                raise ValueError("Occupancy resolution is invalid")

    def retains(
        self,
        activation_at: datetime | None,
        episode_id: str | None,
        activation_reason: str | None = None,
    ) -> bool:
        return bool(
            self.resolved_at is None and activation_at is not None
            and (
                self.latest.at > activation_at
                or (
                    self.latest.episode_id == episode_id
                    and (
                        self.latest.at == activation_at
                        or (
                            activation_reason == "early_arrival_bridge"
                            and timedelta(0)
                            <= activation_at - self.latest.at
                            <= EARLY_ARRIVAL_BRIDGE_WINDOW
                        )
                    )
                )
            )
        )


@dataclass(frozen=True)
class ZoneBeliefState:
    """Complete immutable state for one graph-local zone belief."""

    zone: str
    profile_name: str
    log_odds: float
    last_updated_at: datetime
    context: str
    generation_episode_id: str | None = None
    asserted_episode_id: str | None = None
    outward_context: OutwardContext | None = None
    health_warning: bool = False
    contributions: tuple[BeliefContribution, ...] = ()
    qualified_departure_at: datetime | None = None
    path_displaced_at: datetime | None = None
    physical_hold: bool = False
    occupancy_evidence: OccupancyEvidence | None = None

    def __post_init__(self) -> None:
        if type(self.physical_hold) is not bool:
            raise ValueError("Physical hold must be boolean")
        if not self.zone:
            raise ValueError("Zone belief zone must be non-empty")
        if self.profile_name not in PROFILE_NAMES:
            raise ValueError(f"Unknown belief profile: {self.profile_name}")
        if not math.isfinite(self.log_odds):
            raise ValueError("Zone belief log odds must be finite")
        require_utc(self.last_updated_at, "Zone belief update time")
        if self.context not in BELIEF_CONTEXTS:
            raise ValueError(f"Unknown belief context: {self.context}")
        if self.occupancy_evidence is not None:
            evidence = self.occupancy_evidence
            if not isinstance(evidence, OccupancyEvidence):
                raise ValueError("Occupancy evidence has invalid type")
            evidence.__post_init__()
            if (
                self.profile_name not in {"stay_pir", "stay_presence"}
                or self.generation_episode_id is None
                or evidence.latest.at > self.last_updated_at
                or (evidence.resolved_at is not None
                    and evidence.resolved_at > self.last_updated_at)
            ):
                raise ValueError("Occupancy evidence is inconsistent with belief")
        if self.qualified_departure_at is not None:
            require_utc(self.qualified_departure_at, "Qualified departure time")
            if (
                self.qualified_departure_at > self.last_updated_at
                or not self.generation_episode_id
                or self.context != "cleared_with_outward"
                or self.asserted_episode_id is not None
                or self.outward_context is not None
            ):
                raise ValueError("Qualified departure is inconsistent with belief")
        if self.path_displaced_at is not None:
            if not isinstance(self.path_displaced_at, datetime):
                raise ValueError("Path displacement time must be a UTC datetime")
            require_utc(self.path_displaced_at, "Path displacement time")
            if not self.generation_episode_id:
                raise ValueError("Path displacement requires a belief generation")
            _, _, origin = _physical_episode_reference(self.generation_episode_id)
            if not origin <= self.path_displaced_at <= self.last_updated_at:
                raise ValueError("Path displacement is outside its generation")

    @property
    def probability(self) -> float:
        if self.log_odds >= 0.0:
            return 1.0 / (1.0 + math.exp(-self.log_odds))
        exponential = math.exp(self.log_odds)
        return exponential / (1.0 + exponential)


@dataclass(frozen=True)
class SensorProfile:
    """Shared physical timing and residual calibration."""

    profile_id: str
    role: str
    burst_correlation_window: timedelta
    stable_clear_window: timedelta
    hardware_hold_interval: timedelta
    assertion_trust_horizon: timedelta
    post_clear_residual: float
    traversal_context_window: timedelta
    track_bootstrap_window: timedelta
    cycle_correlation_window: timedelta = timedelta(0)
    sustained_cadence_warning_window: timedelta = timedelta(0)

    def __post_init__(self) -> None:
        if not self.profile_id or not self.role:
            raise ValueError("Profile identifiers must be non-empty")
        durations = (
            self.burst_correlation_window,
            self.stable_clear_window,
            self.hardware_hold_interval,
            self.assertion_trust_horizon,
            self.traversal_context_window,
            self.track_bootstrap_window,
            self.cycle_correlation_window,
            self.sustained_cadence_warning_window,
        )
        if any(not _finite_duration(value) for value in durations):
            raise ValueError("Profile durations must be finite and non-negative")
        if self.stable_clear_window == timedelta(
            0
        ) or self.assertion_trust_horizon == timedelta(0):
            raise ValueError("Clear and trust durations must be positive")
        if self.burst_correlation_window >= self.stable_clear_window:
            raise ValueError(
                "Burst correlation window must be shorter than stable clear window"
            )
        if not math.isfinite(self.post_clear_residual) or not (
            0.0 <= self.post_clear_residual <= 1.0
        ):
            raise ValueError("Profile post-clear residual must be finite and in [0, 1]")
        if self.track_bootstrap_window == timedelta(0):
            raise ValueError("Track-bootstrap window must be positive")
        if (
            self.sustained_cadence_warning_window > timedelta(0)
            and self.cycle_correlation_window == timedelta(0)
        ):
            raise ValueError("Cadence warning requires cycle correlation")
        if (
            self.sustained_cadence_warning_window > timedelta(0)
            and self.sustained_cadence_warning_window
            <= self.cycle_correlation_window
        ):
            raise ValueError("Cadence warning must exceed cycle correlation")

    @property
    def single_node_reacquisition(self) -> bool:
        """Deprecated v2 behavior retained only until the atomic v3 cutover."""

        return self.role == "stay"


@dataclass(frozen=True)
class PhysicalNode:
    """One target physical sensor process and all of its entity aliases."""

    node_id: str
    zone: str
    aliases: tuple[str, ...]
    profile_name: str
    reliability: float = 1.0
    route_prior_weight: float = 1.0
    interaction_aliases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.node_id or not self.zone:
            raise ValueError("Physical-node identifiers must be non-empty")
        if not self.aliases or len(self.aliases) != len(set(self.aliases)):
            raise ValueError("Physical node must define at least one unique alias")
        if any(not alias for alias in self.aliases):
            raise ValueError("Physical-node aliases must be non-empty")
        if (
            len(self.interaction_aliases) != len(set(self.interaction_aliases))
            or not set(self.interaction_aliases) <= set(self.aliases)
        ):
            raise ValueError("Interaction aliases must be unique physical aliases")
        if self.profile_name not in PROFILE_NAMES:
            raise ValueError(f"Unknown sensor profile: {self.profile_name}")
        if not math.isfinite(self.reliability) or not 0 < self.reliability <= 1:
            raise ValueError("Physical-node reliability must be finite and in (0, 1]")
        if not math.isfinite(self.route_prior_weight) or self.route_prior_weight <= 0:
            raise ValueError("Physical-node route prior must be finite and positive")


@dataclass(frozen=True)
class SensorInput:
    """One normalized physical alias state input."""

    entity_id: str
    state: str
    event_at: datetime
    reliability: float = 1.0

    def __post_init__(self) -> None:
        if not self.entity_id:
            raise ValueError("Sensor entity ID must be non-empty")
        if self.state not in SENSOR_STATES:
            raise ValueError(
                "Sensor state must be on, off, pressed, unknown, or unavailable"
            )
        require_utc(self.event_at, "Sensor event time")
        if not math.isfinite(self.reliability) or not 0 < self.reliability <= 1:
            raise ValueError("Sensor reliability must be finite and in (0, 1]")


@dataclass(frozen=True)
class EpisodeEffect:
    """One deduplicated episode fact for a later target-model phase."""

    node_id: str
    zone: str
    episode_id: str
    kind: str
    at: datetime
    reliability: float = 1.0
    warning_reason: str | None = None

    def __post_init__(self) -> None:
        if not self.node_id or not self.zone or not self.episode_id:
            raise ValueError("Episode effect identifiers must be non-empty")
        if self.kind not in EPISODE_EFFECT_KINDS:
            raise ValueError(f"Unknown episode effect: {self.kind}")
        require_utc(self.at, "Episode effect time")
        if not math.isfinite(self.reliability) or not 0 < self.reliability <= 1:
            raise ValueError("Episode reliability must be finite and in (0, 1]")
        if self.kind in CADENCE_WARNING_REASONS:
            if self.warning_reason != self.kind:
                raise ValueError("Cadence warning effect requires its warning reason")
        elif self.kind == "cadence_warning_cleared":
            if self.warning_reason not in CADENCE_WARNING_REASONS:
                raise ValueError("Cadence warning clear requires a cadence reason")
        elif self.kind in {"health_degraded", "health_recovered"}:
            if self.warning_reason not in HEALTH_WARNING_REASONS:
                raise ValueError("Health effect requires a health warning reason")
        elif self.warning_reason is not None:
            raise ValueError("Non-warning episode effect cannot carry a warning reason")


@dataclass(frozen=True)
class EpisodeState:
    """Complete immutable state for one physical-node episode process."""

    node_id: str
    zone: str
    profile_name: str
    alias_states: tuple[tuple[str, str], ...]
    generation: int = 0
    episode_id: str | None = None
    status: str = "baseline"
    started_at: datetime | None = None
    last_event_at: datetime | None = None
    advanced_at: datetime | None = None
    clear_started_at: datetime | None = None
    clear_deadline: datetime | None = None
    hold_until: datetime | None = None
    assertion_trust_until: datetime | None = None
    traversal_valid_until: datetime | None = None
    degraded_at: datetime | None = None
    degradation_reason: str | None = None
    clear_emitted: bool = False
    health_warning: bool = False
    cadence_warning: bool = False
    cadence_run_started_at: datetime | None = None
    cadence_last_transition_at: datetime | None = None
    cadence_cycle_count: int = 0
    cadence_correlated: bool = False
    cadence_warning_reason: str | None = None

    def __post_init__(self) -> None:
        run_started = self.cadence_run_started_at
        last_transition = self.cadence_last_transition_at
        if (run_started is None) != (last_transition is None):
            raise ValueError("Cadence run timestamps must be both present or absent")
        if run_started is not None and last_transition is not None:
            require_utc(run_started, "Cadence run start")
            require_utc(last_transition, "Cadence last transition")
            if run_started > last_transition:
                raise ValueError("Cadence run start cannot follow its last transition")
            frontiers = tuple(
                value
                for value in (self.last_event_at, self.advanced_at)
                if value is not None
            )
            if not frontiers or last_transition > max(frontiers):
                raise ValueError("Cadence transition cannot follow episode frontier")
        if (
            not isinstance(self.cadence_cycle_count, int)
            or isinstance(self.cadence_cycle_count, bool)
            or not 0 <= self.cadence_cycle_count <= 65535
        ):
            raise ValueError("Cadence cycle count must be an integer in [0, 65535]")
        if run_started is None and self.cadence_cycle_count != 0:
            raise ValueError("Cadence cycle count requires an open run")
        if self.cadence_warning != (self.cadence_warning_reason is not None):
            raise ValueError("Cadence warning and reason must agree")
        if (
            self.cadence_warning_reason is not None
            and self.cadence_warning_reason not in CADENCE_WARNING_REASONS
        ):
            raise ValueError("Cadence warning reason is invalid")
        if self.cadence_correlated and (
            self.episode_id is None or self.generation <= 0
        ):
            raise ValueError("Cadence-correlated state requires a current generation")
        if self.profile_name != "stay_presence" and any(
            (
                run_started is not None,
                self.cadence_cycle_count != 0,
                self.cadence_correlated,
                self.cadence_warning_reason == "sustained_flapping",
            )
        ):
            raise ValueError("Profile does not enable cross-generation cadence")
        if self.cadence_warning_reason == "sustained_flapping" and (
            run_started is None or self.cadence_cycle_count == 0
        ):
            raise ValueError("Sustained cadence warning requires a completed cycle")

    @property
    def known_on(self) -> bool:
        return any(state == "on" for _, state in self.alias_states)


@dataclass(frozen=True)
class ReliabilityWarningOccurrence:
    """One bounded latest warning occurrence for a physical node and reason."""

    node_id: str
    zone: str
    kind: str
    reason: str
    first_observed_at: datetime
    last_observed_at: datetime
    cleared_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.node_id or not self.zone:
            raise ValueError("Reliability warning identifiers must be non-empty")
        if (not isinstance(self.kind, str) or not isinstance(self.reason, str)
                or self.kind not in RELIABILITY_WARNING_KINDS):
            raise ValueError("Reliability warning kind is invalid")
        expected_kind = (
            "unsupported_jump" if self.reason in SPATIAL_WARNING_REASONS else "flapping"
            if self.reason in CADENCE_WARNING_REASONS
            else "suspected_stuck"
        )
        if (
            self.reason not in RELIABILITY_WARNING_REASONS
            or self.kind != expected_kind
        ):
            raise ValueError("Reliability warning kind and reason do not match")
        require_utc(self.first_observed_at, "Reliability warning first observation")
        require_utc(self.last_observed_at, "Reliability warning last observation")
        if self.first_observed_at > self.last_observed_at:
            raise ValueError("Reliability warning observations are out of order")
        if self.cleared_at is not None:
            require_utc(self.cleared_at, "Reliability warning clear")
            if self.cleared_at != self.last_observed_at:
                raise ValueError(
                    "Reliability warning clear must be its last observation"
                )


@dataclass(frozen=True)
class EpisodeUpdate:
    """Result of one event or deterministic time-frontier advancement."""

    disposition: str
    state: EpisodeState
    effects: tuple[EpisodeEffect, ...] = ()


@dataclass(frozen=True)
class TraversalToken:
    """One finite anonymous physical-episode traversal frontier."""

    token_id: str
    node_id: str
    zone: str
    role: str
    profile_name: str
    episode_id: str
    accepted_at: datetime
    valid_until: datetime
    track_confidence: str = "provisional"
    path_node_ids: tuple[str, ...] = ()
    provenance_kind: str = "adjacent"
    equivalent_confirmed_strength: bool = False
    continuity_reopened_at: datetime | None = None

    def __post_init__(self) -> None:
        if not all(
            (
                self.token_id,
                self.node_id,
                self.zone,
                self.role,
                self.profile_name,
                self.episode_id,
            )
        ):
            raise ValueError("Traversal token identifiers must be non-empty")
        require_utc(self.accepted_at, "Traversal token acceptance time")
        require_utc(self.valid_until, "Traversal token expiry")
        if self.continuity_reopened_at is not None:
            require_utc(
                self.continuity_reopened_at,
                "Traversal token continuity reopening",
            )
        if self.valid_until <= self.accepted_at:
            raise ValueError("Traversal token expiry must follow acceptance")
        if self.continuity_reopened_at is not None and not (
            self.accepted_at < self.continuity_reopened_at < self.valid_until
        ):
            raise ValueError("Traversal continuity reopening must be within token time")
        if self.track_confidence not in TRACK_CONFIDENCES:
            raise ValueError("Traversal token track confidence is invalid")
        if not self.path_node_ids or len(self.path_node_ids) > 3:
            raise ValueError("Traversal token path must contain one to three nodes")
        if any(not node_id for node_id in self.path_node_ids):
            raise ValueError("Traversal token path nodes must be non-empty")
        if not self.provenance_kind:
            raise ValueError("Traversal token provenance must be non-empty")
        if not isinstance(self.equivalent_confirmed_strength, bool):
            raise ValueError("Traversal equivalent-strength flag must be boolean")


@dataclass(frozen=True)
class PendingAcquisitionCandidate:
    """One finite unsupported physical episode retained per zone."""

    node_id: str
    zone: str
    profile_name: str
    episode_id: str
    created_at: datetime
    expires_at: datetime
    traversal_valid_until: datetime
    reliability: float

    def __post_init__(self) -> None:
        if not all((self.node_id, self.zone, self.profile_name, self.episode_id)):
            raise ValueError("Pending candidate identifiers must be non-empty")
        if self.profile_name not in PROFILE_NAMES:
            raise ValueError("Pending candidate profile is invalid")
        for value, field in (
            (self.created_at, "Pending candidate creation"),
            (self.expires_at, "Pending candidate expiry"),
            (self.traversal_valid_until, "Pending traversal expiry"),
        ):
            require_utc(value, field)
        if self.expires_at <= self.created_at:
            raise ValueError("Pending candidate expiry must follow creation")
        if self.traversal_valid_until <= self.created_at:
            raise ValueError("Pending traversal expiry must follow creation")
        if not math.isfinite(self.reliability) or not 0 < self.reliability <= 1:
            raise ValueError("Pending candidate reliability must be in (0, 1]")


@dataclass(frozen=True)
class AuthorizationUse:
    """One deduplicated token use by a target episode."""

    token_id: str
    target_episode_id: str
    reason: str
    authorized_at: datetime

    def __post_init__(self) -> None:
        if not self.token_id or not self.target_episode_id or not self.reason:
            raise ValueError("Traversal use identifiers must be non-empty")
        require_utc(self.authorized_at, "Traversal authorization time")


@dataclass(frozen=True)
class SettledAdjacentHandoff:
    """Operation-local consumable source selection; never persisted as identity."""

    support_id: str
    source_node_id: str
    source_zone: str
    source_episode_id: str
    source_updated_at: datetime
    target_node_id: str
    target_episode_id: str
    authorized_at: datetime

    def __post_init__(self) -> None:
        if not self.support_id.startswith("support:") or not all(
            (self.source_node_id, self.source_zone, self.source_episode_id,
             self.target_node_id, self.target_episode_id)
        ):
            raise ValueError("Settled handoff identities are invalid")
        require_utc(self.source_updated_at, "Settled handoff source frontier")
        require_utc(self.authorized_at, "Settled handoff authorization frontier")
        if (
            self.source_updated_at > self.authorized_at
            or self.source_node_id == self.target_node_id
            or self.source_episode_id == self.target_episode_id
        ):
            raise ValueError("Settled handoff source and target are inconsistent")


@dataclass(frozen=True)
class TraversalAuthorization:
    """Deterministic graph authorization result for one target episode."""

    target_node_id: str
    target_zone: str
    target_episode_id: str
    authorized_at: datetime
    authorized: bool
    reason: str
    source_tokens: tuple[TraversalToken, ...] = ()
    new_uses: tuple[AuthorizationUse, ...] = ()
    track_confidence: str | None = None
    path_node_ids: tuple[str, ...] = ()
    provenance_kind: str | None = None
    equivalent_confirmed_strength: bool = False
    settled_handoff: SettledAdjacentHandoff | None = None
    selected_source_episode_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not (self.target_node_id and self.target_zone and self.target_episode_id):
            raise ValueError("Traversal target identifiers must be non-empty")
        require_utc(self.authorized_at, "Traversal authorization frontier")
        if not isinstance(self.authorized, bool) or not self.reason:
            raise ValueError("Traversal authorization result is invalid")
        if type(self.selected_source_episode_ids) is not tuple or any(
            not isinstance(episode_id, str) or not episode_id
            for episode_id in self.selected_source_episode_ids
        ):
            raise ValueError(
                "Selected source episode IDs must be a tuple of identities"
            )
        if self.reason == "selected_path" or self.provenance_kind == "selected_path":
            self._validate_selected_path()
        elif (
            self.reason == "early_arrival_bridge"
            or self.provenance_kind == "early_arrival_bridge"
        ):
            self._validate_early_arrival_bridge()
        elif self.selected_source_episode_ids:
            raise ValueError(
                "Selected source witnesses require selected-path authority"
            )
        handoff = self.settled_handoff
        if (self.reason == "settled_adjacent_transfer") != (handoff is not None):
            raise ValueError("Settled handoff requires its dedicated authorization")
        if handoff is not None and (
            not self.authorized
            or self.source_tokens
            or self.new_uses
            or self.target_node_id != handoff.target_node_id
            or self.target_episode_id != handoff.target_episode_id
            or self.target_zone == handoff.source_zone
            or self.authorized_at != handoff.authorized_at
            or self.path_node_ids != (handoff.source_node_id, handoff.target_node_id)
            or self.provenance_kind != "settled_adjacent_transfer"
            or self.track_confidence != "provisional"
            or not self.equivalent_confirmed_strength
        ):
            raise ValueError("Settled handoff authorization is inconsistent")
        if (
            self.reason == "supported_gap_acquisition"
            or self.provenance_kind == "supported_gap_acquisition"
        ):
            if (
                not self.authorized
                or self.reason != "supported_gap_acquisition"
                or self.provenance_kind != "supported_gap_acquisition"
                or self.track_confidence != "provisional"
                or self.equivalent_confirmed_strength
                or self.path_node_ids != (self.target_node_id,)
                or len(self.source_tokens) != 1
                or len(self.new_uses) > 1
                or handoff is not None
            ):
                raise ValueError("Supported-gap authorization shape is invalid")
            source = self.source_tokens[0]
            if (
                source.node_id == self.target_node_id
                or source.zone == self.target_zone
                or source.episode_id == self.target_episode_id
                or source.role != "transition"
                or source.provenance_kind != "settled_adjacent_transfer"
                or source.track_confidence != "provisional"
                or not source.equivalent_confirmed_strength
                or len(source.path_node_ids) != 2
                or source.path_node_ids[-1] != source.node_id
                or source.continuity_reopened_at is not None
                or not source.accepted_at < self.authorized_at < source.valid_until
                or any(
                    use.token_id != source.token_id
                    or use.target_episode_id != self.target_episode_id
                    or use.authorized_at != self.authorized_at
                    or use.reason != self.reason
                    for use in self.new_uses
                )
            ):
                raise ValueError("Supported-gap source/use is invalid")
        if self.authorized:
            if self.track_confidence not in TRACK_CONFIDENCES:
                raise ValueError("Authorized traversal requires track confidence")
            if not self.path_node_ids or len(self.path_node_ids) > 3:
                raise ValueError("Authorized traversal path is invalid")
            if not self.provenance_kind:
                raise ValueError("Authorized traversal provenance is required")
        elif any(
            (
                self.track_confidence is not None,
                bool(self.path_node_ids),
                self.provenance_kind is not None,
                self.equivalent_confirmed_strength,
            )
        ):
            raise ValueError("Rejected traversal cannot carry track provenance")


    def _validate_selected_path(self) -> None:
        if (
            not self.authorized
            or any(not isinstance(value, str) or not value for value in (
                self.target_node_id, self.target_zone, self.target_episode_id,
            ))
            or self.reason != "selected_path"
            or self.provenance_kind != "selected_path"
            or type(self.source_tokens) is not tuple or self.source_tokens
            or type(self.new_uses) is not tuple or self.new_uses
            or self.settled_handoff is not None
            or self.equivalent_confirmed_strength is not False
            or type(self.path_node_ids) is not tuple
            or not 1 <= len(self.path_node_ids) <= 3
            or any(not isinstance(node, str) or not node for node in self.path_node_ids)
            or self.path_node_ids[-1] != self.target_node_id
            or len(self.selected_source_episode_ids) > 1
        ):
            raise ValueError("Selected-path authorization shape is invalid")
        target_node, target_generation, target_at = _physical_episode_reference(
            self.target_episode_id
        )
        if target_node != self.target_node_id or target_at != self.authorized_at:
            raise ValueError("Selected-path target must match its observation frontier")
        if not self.selected_source_episode_ids:
            # Only an independently observed interaction may admit this singleton;
            # policy validates its physical effect, since this type has no map.
            if (
                self.path_node_ids != (self.target_node_id,)
                or self.track_confidence != "provisional"
            ):
                raise ValueError("Selected-path continuation requires a source witness")
            return
        source_node, source_generation, source_at = _physical_episode_reference(
            self.selected_source_episode_ids[0]
        )
        if (
            len(self.path_node_ids) < 2
            or source_node != self.path_node_ids[-2]
            or source_at > target_at
            or (source_node == target_node and source_generation >= target_generation)
        ):
            raise ValueError("Selected-path source witness is inconsistent")

    def _validate_early_arrival_bridge(self) -> None:
        if (
            not self.authorized
            or self.reason != "early_arrival_bridge"
            or self.provenance_kind != "early_arrival_bridge"
            or type(self.source_tokens) is not tuple or self.source_tokens
            or type(self.new_uses) is not tuple or self.new_uses
            or self.settled_handoff is not None
            or self.equivalent_confirmed_strength is not False
            or self.track_confidence not in TRACK_CONFIDENCES
            or type(self.path_node_ids) is not tuple
            or not 2 <= len(self.path_node_ids) <= 3
            or any(not isinstance(node, str) or not node for node in self.path_node_ids)
            or self.path_node_ids[-1] != self.target_node_id
            or len(self.selected_source_episode_ids) != 1
        ):
            raise ValueError("Early-arrival bridge authorization shape is invalid")
        target_node, _, target_at = _physical_episode_reference(
            self.target_episode_id
        )
        source_node, _, source_at = _physical_episode_reference(
            self.selected_source_episode_ids[0]
        )
        if (
            target_node != self.target_node_id
            or source_node != self.path_node_ids[-2]
            or source_node == target_node
            or source_at != self.authorized_at
            or not timedelta(0) <= source_at - target_at <= EARLY_ARRIVAL_BRIDGE_WINDOW
        ):
            raise ValueError("Early-arrival bridge witness or skew is invalid")


@dataclass(frozen=True)
class SelectedPredictionGrant:
    """Independent, bounded issuance proof; never occupancy or learning input."""

    authorization: TraversalAuthorization
    effect_kind: str
    prediction_target_node_id: str
    expires_at: datetime

    def __post_init__(self) -> None:
        authorization = self.authorization
        if not isinstance(authorization, TraversalAuthorization):
            raise ValueError("Selected prediction requires an authorization")
        require_utc(self.expires_at, "Selected prediction grant expiry")
        if (
            self.effect_kind != "positive"
            or authorization.reason != "selected_path"
            or authorization.provenance_kind != "selected_path"
            or authorization.track_confidence != "confirmed"
            or len(authorization.path_node_ids) < 2
            or len(authorization.selected_source_episode_ids) != 1
            or not isinstance(self.prediction_target_node_id, str)
            or not self.prediction_target_node_id
            or self.prediction_target_node_id in authorization.path_node_ids[-2:]
            or self.expires_at != authorization.authorized_at + timedelta(seconds=10)
        ):
            raise ValueError("Selected prediction grant is invalid")

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (
            self.authorization.path_node_ids[-2],
            self.authorization.target_node_id,
            self.prediction_target_node_id,
            self.authorization.target_episode_id,
        )


@dataclass(frozen=True)
class CountInput:
    """One normalized authoritative occupant-count input."""

    event_id: str
    value: int | None
    available: bool
    event_at: datetime

    def __post_init__(self) -> None:
        if not self.event_id:
            raise ValueError("Count event ID must be non-empty")
        if not isinstance(self.available, bool):
            raise ValueError("Count availability must be boolean")
        require_utc(self.event_at, "Count event time")


@dataclass(frozen=True)
class CountState:
    """Last valid count and bounded input diagnostics."""

    expected_count: int
    last_event_at: datetime | None = None
    last_event_id: str | None = None
    positive_transition_at: datetime | None = None
    positive_transition_until: datetime | None = None
    seen_event_ids: tuple[str, ...] = ()
    diagnostics: tuple[int, int, int, int, int] = (0, 0, 0, 0, 0)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.expected_count, int)
            or isinstance(self.expected_count, bool)
            or not 0 <= self.expected_count <= 2
        ):
            raise ValueError("Expected count is outside the supported range")
        for value in (
            self.last_event_at,
            self.positive_transition_at,
            self.positive_transition_until,
        ):
            if value is not None:
                require_utc(value, "Count state time")
        transition_times = (
            self.positive_transition_at,
            self.positive_transition_until,
        )
        if (transition_times[0] is None) != (transition_times[1] is None):
            raise ValueError("Count positive transition must have two frontiers")
        if (
            transition_times[0] is not None
            and transition_times[1] is not None
            and transition_times[1] <= transition_times[0]
        ):
            raise ValueError("Count positive transition expiry must follow its event")
        if len(self.seen_event_ids) != len(set(self.seen_event_ids)) or any(
            not event_id for event_id in self.seen_event_ids
        ):
            raise ValueError("Count event IDs must be unique and non-empty")
        if len(self.diagnostics) != 5 or any(
            not isinstance(value, int) or isinstance(value, bool) or value < 0
            for value in self.diagnostics
        ):
            raise ValueError(
                "Count diagnostics must contain five non-negative integers"
            )


@dataclass(frozen=True)
class CountUpdate:
    disposition: str
    state: CountState
    categorical_zero: bool = False


@dataclass(frozen=True)
class CountDiagnostics:
    expected_count: int
    evidence_cluster_count: int
    cluster_delta: int


@dataclass(frozen=True)
class AnonymousOccupancySupport:
    """One bounded anonymous count-support lineage and current endpoint."""

    support_id: str
    state: str
    created_at: datetime
    updated_at: datetime
    current_episode_id: str
    current_node_id: str
    current_zone: str
    path_node_ids: tuple[str, ...]
    provenance_kind: str
    valid_until: datetime | None
    last_transition: str

    def __post_init__(self) -> None:
        if not all(
            (
                self.support_id,
                self.current_episode_id,
                self.current_node_id,
                self.current_zone,
                self.provenance_kind,
            )
        ):
            raise ValueError("Anonymous-support identifiers must be non-empty")
        if not self.support_id.startswith("support:"):
            raise ValueError("Anonymous-support ID must derive from a token")
        if self.state not in SUPPORT_STATES:
            raise ValueError("Anonymous-support state is invalid")
        if self.provenance_kind not in {
            "adjacent",
            "boundary",
            "local_interaction",
            "missed_edge",
            "settled_adjacent_transfer",
        }:
            raise ValueError("Anonymous-support provenance is invalid")
        if self.last_transition not in SUPPORT_TRANSITIONS:
            raise ValueError("Anonymous-support transition is invalid")
        require_utc(self.created_at, "Anonymous-support creation")
        require_utc(self.updated_at, "Anonymous-support update")
        if self.updated_at < self.created_at:
            raise ValueError("Anonymous-support update predates creation")
        if (
            not 1 <= len(self.path_node_ids) <= 3
            or any(not node_id for node_id in self.path_node_ids)
            or self.path_node_ids[-1] != self.current_node_id
        ):
            raise ValueError("Anonymous-support path is inconsistent")
        if self.state == "moving":
            if self.valid_until is None:
                raise ValueError("Moving support requires an expiry")
            require_utc(self.valid_until, "Anonymous-support expiry")
            if self.valid_until <= self.updated_at:
                raise ValueError("Moving-support expiry must follow its update")
        elif self.valid_until is not None:
            raise ValueError("Settled support cannot retain an expiry")


@dataclass(frozen=True)
class SupportTokenBinding:
    """Map one active or retained traversal token to one support."""

    token_id: str
    support_id: str

    def __post_init__(self) -> None:
        if not self.token_id or not self.support_id.startswith("support:"):
            raise ValueError("Support-token binding identifiers are invalid")


@dataclass(frozen=True)
class CountSupport:
    """Immutable support projection consumed by count-conflict evaluation."""

    support_id: str
    endpoint_node_id: str
    endpoint_zone: str
    path_node_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not all((self.support_id, self.endpoint_node_id, self.endpoint_zone)):
            raise ValueError("Count-support identifiers must be non-empty")
        if not self.support_id.startswith("support:"):
            raise ValueError("Count-support ID is invalid")
        if (
            not 1 <= len(self.path_node_ids) <= 3
            or self.path_node_ids[-1] != self.endpoint_node_id
        ):
            raise ValueError("Count-support path is inconsistent")


@dataclass(frozen=True)
class SupportTransitionEvent:
    """Latest bounded support transition diagnostic."""

    support_id: str
    at: datetime
    transition: str
    reason: str
    coalesced_support_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.support_id or not self.reason:
            raise ValueError("Support-transition identifiers must be non-empty")
        require_utc(self.at, "Support-transition time")
        if self.transition not in {*SUPPORT_TRANSITIONS, "removed"}:
            raise ValueError("Support-transition kind is invalid")
        if self.coalesced_support_ids != tuple(
            sorted(set(self.coalesced_support_ids))
        ) or any(not value for value in self.coalesced_support_ids):
            raise ValueError("Coalesced support IDs must be unique and sorted")


@dataclass(frozen=True)
class SupportTransition:
    """Complete atomic next support state returned by the tracker."""

    supports: tuple[AnonymousOccupancySupport, ...]
    bindings: tuple[SupportTokenBinding, ...]
    latest_transition: SupportTransitionEvent | None = None

    def __post_init__(self) -> None:
        support_ids = tuple(item.support_id for item in self.supports)
        if support_ids != tuple(sorted(set(support_ids))):
            raise ValueError("Anonymous supports must be unique and sorted")
        token_ids = tuple(item.token_id for item in self.bindings)
        if token_ids != tuple(sorted(set(token_ids))):
            raise ValueError("Support-token bindings must be unique and sorted")
        known_support_ids = set(support_ids)
        if any(item.support_id not in known_support_ids for item in self.bindings):
            raise ValueError("Support-token binding references an absent support")


@dataclass(frozen=True)
class CountConflictState:
    """One continuous count contradiction for an asserted stay episode."""

    target_node_id: str
    target_zone: str
    target_episode_id: str
    started_at: datetime
    last_evaluated_at: datetime
    deadline: datetime
    support_ids: tuple[str, ...]
    degraded_at: datetime | None = None

    def __post_init__(self) -> None:
        if not all((self.target_node_id, self.target_zone, self.target_episode_id)):
            raise ValueError("Count-conflict identifiers must be non-empty")
        for value, label in (
            (self.started_at, "Count-conflict start"),
            (self.last_evaluated_at, "Count-conflict evaluation"),
            (self.deadline, "Count-conflict deadline"),
        ):
            require_utc(value, label)
        if not self.started_at <= self.last_evaluated_at <= self.deadline:
            if self.degraded_at is None or self.last_evaluated_at < self.started_at:
                raise ValueError("Count-conflict frontiers are inconsistent")
        if self.deadline <= self.started_at:
            raise ValueError("Count-conflict deadline must follow its start")
        if self.support_ids != tuple(sorted(set(self.support_ids))):
            raise ValueError("Count-conflict support IDs must be unique and sorted")
        if not self.support_ids:
            raise ValueError("Count conflict requires anonymous supports")
        if self.degraded_at is not None:
            require_utc(self.degraded_at, "Count-conflict degradation")
            if self.degraded_at < self.deadline:
                raise ValueError("Count-conflict degradation predates its deadline")


@dataclass(frozen=True)
class PolicyCalibration:
    """Shared Schmitt thresholds and release dwell for one profile."""

    profile_name: str
    on_threshold: float
    off_threshold: float
    release_dwell: timedelta

    def __post_init__(self) -> None:
        if self.profile_name not in PROFILE_NAMES:
            raise ValueError(f"Unknown policy profile: {self.profile_name}")
        if not 0.0 < self.off_threshold < self.on_threshold < 1.0:
            raise ValueError("Policy thresholds must satisfy 0 < off < on < 1")
        if not _finite_duration(self.release_dwell) or self.release_dwell == timedelta(
            0
        ):
            raise ValueError("Policy release dwell must be finite and positive")


@dataclass(frozen=True)
class RefreshDedupEntry:
    """One finite acquired or refreshed episode publication guard."""

    episode_id: str
    published_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        if not self.episode_id:
            raise ValueError("Refresh episode ID must be non-empty")
        require_utc(self.published_at, "Refresh publication time")
        require_utc(self.expires_at, "Refresh deduplication expiry")
        if self.expires_at <= self.published_at:
            raise ValueError("Refresh expiry must follow publication")


@dataclass(frozen=True)
class ZonePolicyState:
    """Immutable active projection and pending release state for one zone."""

    zone: str
    profile_name: str
    active: bool
    last_evaluated_at: datetime
    pending_release_since: datetime | None = None
    refresh_dedup: tuple[RefreshDedupEntry, ...] = ()
    phase: str = "inactive"
    activation_provenance: str | None = None
    prediction_expires_at: datetime | None = None
    prediction_source_episode_id: str | None = None
    prediction_probability: float | None = None
    prediction_support: float | None = None
    activation_episode_id: str | None = None
    activation_at: datetime | None = None
    activation_reason: str | None = None
    activation_track_confidence: str | None = None
    activation_path_node_ids: tuple[str, ...] = ()
    activation_provenance_kind: str | None = None
    activation_source_episode_ids: tuple[str, ...] = ()
    retained_endpoint_hold: bool = False

    def __post_init__(self) -> None:
        if not self.zone or self.profile_name not in PROFILE_NAMES:
            raise ValueError("Policy state zone and profile must be valid")
        if not isinstance(self.active, bool):
            raise ValueError("Policy active state must be boolean")
        if not isinstance(self.retained_endpoint_hold, bool):
            raise ValueError("Retained-endpoint hold must be boolean")
        if self.retained_endpoint_hold and (
            not self.active
            or self.phase != "active"
            or self.activation_provenance != "evidence"
            or self.pending_release_since is not None
        ):
            raise ValueError("Retained-endpoint hold requires evidence-active policy")
        if self.phase not in POLICY_PHASES:
            raise ValueError("Policy phase is invalid")
        require_utc(self.last_evaluated_at, "Policy evaluation time")
        if self.pending_release_since is not None:
            require_utc(self.pending_release_since, "Pending release time")
            if not self.active or self.pending_release_since > self.last_evaluated_at:
                raise ValueError("Pending release requires current active state")
        if self.prediction_expires_at is not None:
            require_utc(self.prediction_expires_at, "Prediction policy expiry")
        if self.prediction_source_episode_id == "":
            raise ValueError("Prediction source episode ID must be non-empty")
        if self.activation_episode_id == "" or self.activation_reason == "":
            raise ValueError("Policy activation evidence must be non-empty")
        if self.activation_provenance_kind == "":
            raise ValueError("Policy activation provenance must be non-empty")
        if self.activation_track_confidence is not None and (
            self.activation_track_confidence not in TRACK_CONFIDENCES
        ):
            raise ValueError("Policy activation track confidence is invalid")
        if (
            len(self.activation_path_node_ids) > 3
            or any(not node_id for node_id in self.activation_path_node_ids)
            or len(self.activation_source_episode_ids)
            != len(set(self.activation_source_episode_ids))
            or any(not episode_id for episode_id in self.activation_source_episode_ids)
        ):
            raise ValueError("Policy activation evidence references are invalid")
        if self.activation_at is not None:
            require_utc(self.activation_at, "Policy activation time")
        for value in (self.prediction_probability, self.prediction_support):
            if value is not None and (not math.isfinite(value) or value < 0):
                raise ValueError(
                    "Prediction policy metrics must be finite and non-negative"
                )
        prediction_fields = (
            self.prediction_expires_at,
            self.prediction_source_episode_id,
            self.prediction_probability,
            self.prediction_support,
        )
        if self.phase == "predicted":
            if (
                not self.active
                or self.activation_provenance not in {
                    "prediction", "unique_forward_prediction",
                }
                or any(value is None for value in prediction_fields)
                or self.prediction_expires_at is None
                or self.prediction_expires_at <= self.last_evaluated_at
                or self.prediction_probability is None
                or not (
                    (PREDICTION_MATURITY_PROBABILITY
                     if self.activation_provenance == "prediction" else 0.0)
                    <= self.prediction_probability
                    <= 1.0
                )
                or self.prediction_support is None
                or (
                    self.activation_provenance == "prediction"
                    and self.prediction_support < PREDICTION_MATURITY_SUPPORT
                )
            ):
                raise ValueError("Predicted policy state is inconsistent")
        elif any(value is not None for value in prediction_fields):
            raise ValueError("Non-predicted policy retains prediction state")
        if self.phase in {"inactive", "pending"} and self.active:
            raise ValueError("Inactive policy phase cannot be active")
        if self.phase == "active" and not self.active:
            raise ValueError("Active policy phase must be active")
        if (
            self.phase in {"inactive", "pending"}
            and self.activation_provenance is not None
        ):
            raise ValueError("Inactive policy phase retains activation provenance")
        if (
            self.phase == "active"
            and self.activation_provenance not in ACTIVE_PROVENANCES
        ):
            raise ValueError("Active policy provenance is invalid")
        activation_fields = (
            self.activation_episode_id,
            self.activation_at,
            self.activation_reason,
            self.activation_track_confidence,
            self.activation_provenance_kind,
        )
        if self.phase == "active" and self.activation_provenance == "evidence":
            if (
                any(value is None for value in activation_fields[:3])
                or self.activation_at is None
                or self.activation_at > self.last_evaluated_at
                or self.activation_reason not in ACTIVE_EVIDENCE_REASONS
                or not self.activation_path_node_ids
                or (
                    self.activation_reason == "prediction_confirmed"
                    and (
                        self.activation_track_confidence is not None
                        or self.activation_provenance_kind
                        != "prediction_confirmation"
                        or len(self.activation_path_node_ids) != 1
                        or self.activation_source_episode_ids
                    )
                )
                or (
                    self.activation_reason != "prediction_confirmed"
                    and (
                        self.activation_track_confidence is None
                        or self.activation_provenance_kind is None
                    )
                )
            ):
                raise ValueError("Evidence-active policy lacks acquisition evidence")
            if (
                self.activation_reason in {"selected_path", "early_arrival_bridge"}
                or self.activation_provenance_kind
                in {"selected_path", "early_arrival_bridge"}
            ):
                assert self.activation_episode_id is not None
                assert self.activation_at is not None
                assert self.activation_reason is not None
                TraversalAuthorization(
                    self.activation_path_node_ids[-1], self.zone,
                    self.activation_episode_id, self.activation_at, True,
                    self.activation_reason,
                    track_confidence=self.activation_track_confidence,
                    path_node_ids=self.activation_path_node_ids,
                    provenance_kind=self.activation_provenance_kind,
                    selected_source_episode_ids=self.activation_source_episode_ids,
                )
        elif (
            any(value is not None for value in activation_fields)
            or self.activation_path_node_ids
            or self.activation_source_episode_ids
        ):
            raise ValueError("Policy retains incompatible activation evidence")
        if len(self.refresh_dedup) > 256:
            raise ValueError("Refresh deduplication state exceeds its bound")
        episode_ids = tuple(item.episode_id for item in self.refresh_dedup)
        if len(episode_ids) != len(set(episode_ids)):
            raise ValueError("Refresh deduplication episode IDs must be unique")
        publication_times = tuple(item.published_at for item in self.refresh_dedup)
        if publication_times != tuple(sorted(publication_times)):
            raise ValueError("Refresh deduplication entries must be time ordered")
        if any(
            item.published_at > self.last_evaluated_at
            or item.expires_at <= self.last_evaluated_at
            for item in self.refresh_dedup
        ):
            raise ValueError(
                "Refresh deduplication entry is outside the state frontier"
            )


@dataclass(frozen=True)
class PolicyEvent:
    """One target active edge or optional arrival publication."""

    kind: str
    event_at: datetime
    zone: str
    episode_id: str | None
    belief: float
    authorization_reason: str | None
    policy_reason: str

    def __post_init__(self) -> None:
        if self.kind not in {"acquired", "refreshed", "released"}:
            raise ValueError(f"Unknown policy event: {self.kind}")
        require_utc(self.event_at, "Policy event time")
        if not self.zone or self.episode_id == "":
            raise ValueError("Policy event identifiers must be non-empty")
        if self.kind in {"acquired", "refreshed"} and self.episode_id is None:
            raise ValueError("Arrival policy events require an episode ID")
        if not math.isfinite(self.belief) or not 0.0 <= self.belief <= 1.0:
            raise ValueError("Policy event belief must be finite and in [0, 1]")
        if self.authorization_reason == "" or not self.policy_reason:
            raise ValueError("Policy event reasons must be non-empty")


@dataclass(frozen=True)
class PolicyDecision:
    """One compact zone-local policy explanation row."""

    event_at: datetime
    processing_at: datetime
    zone: str
    node_id: str | None
    episode_id: str | None
    profile_name: str
    belief_before: float
    belief_after: float
    active_before: bool
    active_after: bool
    local_evidence_kind: str | None
    local_trustworthy: bool
    authorization_authorized: bool
    traversal_reason: str | None
    evidence_ids: tuple[str, ...]
    count_zero: bool
    health_warning: bool
    on_threshold: float
    off_threshold: float
    release_dwell: timedelta
    pending_release_since: datetime | None
    event_kind: str | None
    reason: str
    count_conflict_support_ids: tuple[str, ...] = ()
    reliability_result: str | None = None

    def __post_init__(self) -> None:
        require_utc(self.event_at, "Policy decision event time")
        require_utc(self.processing_at, "Policy decision processing time")
        if self.processing_at < self.event_at:
            raise ValueError("Policy decision processing cannot precede event time")
        if not self.zone or self.profile_name not in PROFILE_NAMES:
            raise ValueError("Policy decision zone and profile must be valid")
        if self.node_id == "" or self.episode_id == "":
            raise ValueError("Policy decision evidence identifiers must be non-empty")
        if any(
            not math.isfinite(value) or not 0.0 <= value <= 1.0
            for value in (self.belief_before, self.belief_after)
        ):
            raise ValueError("Policy decision beliefs must be finite and in [0, 1]")
        if not all(
            isinstance(value, bool)
            for value in (
                self.active_before,
                self.active_after,
                self.local_trustworthy,
                self.authorization_authorized,
                self.count_zero,
                self.health_warning,
            )
        ):
            raise ValueError("Policy decision flags must be boolean")
        if self.local_evidence_kind not in {
            None,
            "cadence_warning_cleared",
            "correlated_continuity_authorized",
            "correlated_flap_ignored",
            "correlated_positive",
            "health_degraded",
            "health_recovered",
            "impossible_cadence",
            "interaction",
            "positive",
            "stable_clear",
            "sustained_flapping",
        }:
            raise ValueError("Policy decision local evidence kind is invalid")
        if self.traversal_reason == "":
            raise ValueError("Policy decision traversal reason must be non-empty")
        if len(self.evidence_ids) != len(set(self.evidence_ids)) or any(
            not evidence_id for evidence_id in self.evidence_ids
        ):
            raise ValueError(
                "Policy decision evidence IDs must be unique and non-empty"
            )
        if not 0.0 < self.off_threshold < self.on_threshold < 1.0:
            raise ValueError("Policy decision thresholds must satisfy 0 < off < on < 1")
        if not _finite_duration(self.release_dwell) or self.release_dwell == timedelta(
            0
        ):
            raise ValueError(
                "Policy decision release dwell must be finite and positive"
            )
        if self.pending_release_since is not None:
            require_utc(self.pending_release_since, "Policy pending release time")
            if not self.active_after or self.pending_release_since > self.event_at:
                raise ValueError("Policy pending release requires current active state")
        if self.event_kind not in {None, "acquired", "refreshed", "released"}:
            raise ValueError("Policy decision event kind is invalid")
        expected_edge = {
            "acquired": (False, True),
            "refreshed": (True, True),
            "released": (True, False),
        }
        if self.event_kind is not None and expected_edge[self.event_kind] != (
            self.active_before,
            self.active_after,
        ):
            raise ValueError("Policy decision event contradicts its active edge")
        if not self.reason:
            raise ValueError("Policy decision reason must be non-empty")
        if self.count_conflict_support_ids != tuple(
            sorted(set(self.count_conflict_support_ids))
        ) or any(not support_id for support_id in self.count_conflict_support_ids):
            raise ValueError(
                "Policy decision count-conflict support IDs must be unique and sorted"
            )
        if self.reliability_result not in {None, "degraded", "recovered"}:
            raise ValueError("Policy decision reliability result is invalid")
        if bool(self.count_conflict_support_ids) != bool(self.reliability_result):
            raise ValueError(
                "Policy decision count-conflict diagnostics must be complete"
            )


@dataclass(frozen=True)
class PolicyUpdate:
    state: ZonePolicyState
    event: PolicyEvent | None
    decision: PolicyDecision


@dataclass(frozen=True)
class ZoneModelSnapshot:
    """Complete bounded target state at one event-time frontier."""

    updated_at: datetime
    episode_states: tuple[EpisodeState, ...]
    belief_states: tuple[ZoneBeliefState, ...]
    traversal_tokens: tuple[TraversalToken, ...]
    current_token_ids: tuple[str, ...]
    authorization_uses: tuple[AuthorizationUse, ...]
    count_state: CountState
    policy_states: tuple[ZonePolicyState, ...]
    pending_candidates: tuple[PendingAcquisitionCandidate, ...] = ()
    count_conflicts: tuple[CountConflictState, ...] = ()
    retained_traversal_tokens: tuple[TraversalToken, ...] = ()
    anonymous_supports: tuple[AnonymousOccupancySupport, ...] = ()
    support_token_bindings: tuple[SupportTokenBinding, ...] = ()
    reliability_warning_occurrences: tuple[ReliabilityWarningOccurrence, ...] = ()
    selected_paths: tuple[SelectedPath | None, ...] = ()
    selected_sources: tuple[SelectedSource, ...] = ()
    path_health: tuple[PathHealthState, ...] = ()
    selected_prediction_grants: tuple[SelectedPredictionGrant, ...] = ()

    def __post_init__(self) -> None:
        require_utc(self.updated_at, "Zone-model snapshot time")
        grant_keys = tuple(grant.key for grant in self.selected_prediction_grants)
        if (
            type(self.selected_prediction_grants) is not tuple
            or len(grant_keys) > 64
            or grant_keys != tuple(sorted(set(grant_keys)))
            or any(not grant.authorization.authorized_at <= self.updated_at
                   < grant.expires_at for grant in self.selected_prediction_grants)
        ):
            raise ValueError("Selected prediction grants are not bounded live proofs")
        for states, label in (
            (self.episode_states, "episode node"),
            (self.belief_states, "belief zone"),
            (self.policy_states, "policy zone"),
        ):
            identifiers = tuple(
                getattr(state, "node_id", getattr(state, "zone", ""))
                for state in states
            )
            if identifiers != tuple(sorted(identifiers)) or len(identifiers) != len(
                set(identifiers)
            ):
                raise ValueError(f"Zone-model {label} state must be unique and sorted")
        if self.current_token_ids != tuple(sorted(set(self.current_token_ids))):
            raise ValueError(
                "Zone-model current traversal tokens must be unique and sorted"
            )
        retained_ids = tuple(item.token_id for item in self.retained_traversal_tokens)
        if retained_ids != tuple(sorted(set(retained_ids))):
            raise ValueError("Retained traversal tokens must be unique and sorted")
        pending_zones = tuple(item.zone for item in self.pending_candidates)
        if pending_zones != tuple(sorted(set(pending_zones))):
            raise ValueError("Pending candidates must be unique and sorted by zone")
        SupportTransition(self.anonymous_supports, self.support_token_bindings)
        conflict_nodes = tuple(item.target_node_id for item in self.count_conflicts)
        if conflict_nodes != tuple(sorted(set(conflict_nodes))):
            raise ValueError("Count conflicts must be unique and sorted")
        occurrence_ids = tuple(
            (item.node_id, item.reason)
            for item in self.reliability_warning_occurrences
        )
        if occurrence_ids != tuple(sorted(set(occurrence_ids))):
            raise ValueError(
                "Reliability warning occurrences must be unique and sorted"
            )


@dataclass(frozen=True)
class ZoneModelResult:
    """One ordered target operation result without public side effects."""

    disposition: str
    snapshot: ZoneModelSnapshot
    policy_events: tuple[PolicyEvent, ...] = ()
    policy_decisions: tuple[PolicyDecision, ...] = ()
    authorizations: tuple[TraversalAuthorization, ...] = ()
