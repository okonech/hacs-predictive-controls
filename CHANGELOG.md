# Changelog

## Unreleased

The local implementation remains version `0.2.6`. November7 final validation
passes:3531 Python tests,100% statement/branch coverage (8495/3292),
separate89 incident and308 frontend cases. Frozen incident oracles remain.
Static/build/freshness, independent review and standalone100-event performance
gates pass; worst positive/rejected p99 is2.899/2.495ms
under the unchanged5ms limit.
This is not a published release,
deployment or physical-light verification. [SPECIFICATION.md](SPECIFICATION.md) owns current behavior and
[validation evidence](SPECIFICATION.md#current-local-conformance); versioned
entries below describe earlier releases and may contain superseded behavior.

### Added

- Optional certified `manual_off_entity`: suppress the existing public zone active
	state without changing inference, including when Visitors holds it. Require
	successful command-specific OFF publication plus3seconds and a later fresh
	detection to recover; never timer-only ON. Persist/reset manual state independently
	and retry failed writes without renewing deadlines. Real Scene001 enablement
	remains blocked pending OFF-direction certification; automations stay unchanged.

- Native **Visitors** toggle: mapped local motion/presence activates the existing
	per-zone output without predictive path gating and holds it until disabled.
	Preserve normal-active zones, independent persisted manual state, count-zero
	override, restart-safe30-second exit grace and explicit manual-hold diagnostics.
	Normal inference and occupant limits remain unchanged. Live deployment is
	separate; existing device brightness/sleep/safety restrictions still apply.

### Changed

- Retain qualified local room occupancy independently of bounded selected-path
	history. Resolve only on supported departure from latest local evidence or
	fresh disjoint outside confirmation for all accepted occupants, then apply
	normal decay/full dwell. Clear/count changes alone cannot prove departure;
	count0 clears normal retention immediately. No fallback timeout is added.
- Add an established-paths all-occupants proof alongside the strict live one:
	once the room's own sensors are quiet, every counted slot's confirmed path
	ending outside it after its latest detection releases the hold, even when an
	occupant has settled (head OFF/past trust) or paces between two nodes. Fixes
	the November4 master bathroom held ON at5% for hours. Stale, provisional or
	empty slots, shared endpoints and unavailable heads still cannot prove absence;
	no timeout is added. November4 introduced occupancy-evidence semantics2;
	November7 qualified verification supersedes it with semantics3. Older
	fingerprints reject before decoding and cold-reconstruct.
- Require strict occupancy admission/latest/resolution records and fingerprint
	current semantics3, with monotonic physical generations and atomic restore rejection.
	Keep selected-path v2 and historical readers; preserve configuration and old
	inference/learning backups, without automatically importing old learning.
- Preserve bounded, still-supported selected overlap tips as up to three witnessed
	prefixes in the same anonymous slot. Keep one main route/last four visits;
	prefix-only history never authorizes movement. Clear, generation mismatch,
	history eviction, replacement and count0 revoke authority in every copy.
- Require selected-path version2 and strict overlap provenance in the semantic
	fingerprint; Store7/v4 remains. Show main/overlapping routes separately and use
	actual configured geometry without hiding usable independent belief/policy.
- Require10 completed short physical ON/OFF cycles in20minutes for a flapping
	warning, rather than6 in an hour. Keep ON<=60seconds, aggregate-edge counting
	and diagnostic-only behavior. The health calibration fingerprint changes: old
	full inference rejects on deployment; configuration and rollback copies remain.
- Replace handwritten panel JavaScript with strict TypeScript modules and typed
	native components, retaining all six workspaces and shipping prebuilt HACS assets.
- List selected anonymous paths above the graph, distinguish current presence,
	retained history and one-hop candidates, and preserve endpoint/overlap semantics.
- Track exactly N selected anonymous slots, including unlocated and overlapping
	paths. Endpoint OFF or elapsed time alone does not retire selected occupancy;
	actual movement may displace coverage without inventing sensor observations.
- Preserve genuine physical presence through stable clear before departure decay
	and full release dwell. Ignored callbacks do not restart an eligible crossing.
- Keep unsupported-ON, quick-cycle and unsupported-jump warnings diagnostic only.
	An unobserved intermediate does not authorize target activation.
- Execute mature selected-path prediction through bounded ten-second grants and
	leases without learning selected-only transitions. Retain qualified adjacent
	learning as bounded debt until publication completes and row leases end.
- Require the exact current fingerprint and complete strict Store 7 / v4 state,
	including deferred learning. Older v4 fingerprints and v3 inference reject;
	schema-6/v2 seed import remains separate and conservative.

### Fixed

- Keep exact qualified unresolved known-ON residency verified after its selected
	movement history retires. Prefer unprotected compatible slots within existing
	priority classes; never add a slot/origin, split history or renew movement trust.
	The separately retained November7 Guest and bathroom scenarios prove their
	diagnosed red-to-green public outcomes; no existing incident expectation changes.

- Prevent living-room activity from turning OFF after unrelated movement retires
	its saved branch while occupancy remains unresolved. Retain the194-input
	regression and48 boundary cases. Preserve genuine-departure OFF behavior;
	only the named August28 0730Z missed-edge OFF expectation changes to retained
	ON with explicit approval and all inputs/count/timings preserved.
- Fix missed office arrival after foyer reactivation prematurely retired the
	still-supported upstairs branch. The frozen46-input incident now publishes
	office ON at motion20:56:10.437899UTC, without waiting for manual interaction.
- Reject revoked-active endpoints and contradictory combined generation chronology
	in the source decoder and shipped panel, preserving valid forks and recovery.
	Strict backend restore also rejects contradictory exact-current correlated
	provenance without rejecting legitimate physical cadence resets.
- Fix the panel showing every zone unavailable with “Expected a Boolean”:
	decode `unsupported_count` as the server's null-or-unsupported-integer value,
	not a Boolean. Retain the live-response regression, add real runtime-to-shipped
	panel tests and strict malformed-count/recovery checks; inference is unchanged.
- Avoid reconstructing unchanged immutable health records and deep-copying flat
	audit decisions during byte sizing. Preserve exact warning frontiers, canonical
	audit bytes, retention and model results; retain the computational regression.
	That pre-overlap benchmark measured2.095/2.188ms; the5ms limit is unchanged.
- Describe assertion-timeout-only diagnostics as “Continuous presence detected;
	path unverified” rather than a stuck-sensor fault. Machine fields,600s timing,
	recovery, inference and persistence are unchanged; retain the reported regression.
- Preserve dirty YAML/inspector edits, lossless map extensions, focus and scroll;
	reject stale asynchronous responses and duplicate destructive requests.
- Preserve independently authorized correlated tokens through support preparation
	without restoring retired selected authority or enabling gap acquisition.
- Publish committed metadata before callbacks, retry failed entity writes and
	reuse bounded summaries without repeated whole-map projection.
- Harden restore, count observation and benchmark qualification boundaries while
	retaining unchanged coverage and performance limits.

### Documentation

- Remove completed migration plans, phase inventories and intermediate conformance
	reports after reconciling permanent contracts, regression provenance and current
	evidence. Retain unresolved operational work and factual incident fixtures.
- The November2 guest-bedroom incident scenario now embeds the approved
	reciprocal Foyer/Guest map edge and passes with its unchanged138 inputs; the
	old-graph Left pairing qualification is dropped. No package behavior change.

### Development

- Repair synthetic learning/engine fixtures with actually observed selected-tip
	eviction/stable clear, not private authority injection or relaxed expectations.
	Preserve original callback/debt/token contracts and qualify real producer maps.
	Add inverse/provenance/prefix-only corruption tests; retain all3330 original
	Python IDs plus21 additive cases. Final3351pass182.02s,100%7980statements and
	3072branches. Reconcile and remove four completed office/qualification plans;
	keep the frozen incident and unresolved September5 external-office work.
- Retain the exact18-transition foyer warning regression; update approved synthetic
	threshold/expiry checks and add pre-warning restart/old-fingerprint rejection
	proofs. The pre-overlap September16 baseline passed3245Python tests with100%
	statement/branch coverage,82incident cases,110scenarios and231frontend tests.
	Original incident primaries remain.
- Add locked TypeScript/esbuild/YAML/DOM-test dependencies, strict typechecking,
	deterministic build and nonwriting asset-freshness CI gates. All308frontend
  tests pass, including the original31 and shipped-bundle interaction/race tests.
- Run pytest in isolated processes with automatic worker selection capped at16,
	small item-level scheduling chunks, no worker-crash retries and slow-test reports.
	The first full uncached coverage qualification took4m20s versus28m32s serial on
	the reference16-core host:3217unchanged tests,100% statement/branch coverage.
	No scenario, callback, assertion or production behavior was modified. Standalone
	latency benchmarks remain separate from coverage and concurrent test workers.

## 0.2.6

### Fixed

- Retain bounded anonymous count support after graph-confirmed occupants settle,
	allowing authoritative household count to health-degrade stale asserted stay
	sensors without extending traversal authority or fabricating policy edges.
- Persist support lineage in strict `zone-belief-v4` state, conservatively import
	v3 state without inventing supports, and preserve one immutable accepted-v3
	rollback payload before the first v4 write.

### Performance

- Remove retained policy-audit materialization from occupancy entity updates,
  arrival-event projection, and problem-state checks.
- Cache automation summaries once per runtime update and prediction threshold,
  eliminating duplicate work across Home Assistant entity subscribers.
- Maintain small current policy-reason and activation-time projections while
  preserving full bounded audit for startup restoration, diagnostics,
  persistence, and status APIs.

## 0.2.5

### Fixed

- Keep continuously asserted stay-room PIR and presence sensors as strong,
  bounded local occupancy evidence instead of degrading them to 5% solely due
  to elapsed time.
- Allow direct stay evidence and current startup assertions to activate their
  own zones without manufacturing traversal or public arrival events.
- Classify motion-only sensors as PIR even in sticky zones, preventing cleared
  bathroom motion from receiving true-presence persistence.
- Invalidate saved `zone-belief-v1` inference so previously degraded live
  assertions are rebuilt immediately from current Home Assistant sensor state.

## 0.2.4

### Changed

- Replace the standalone Zone Beliefs list on the Occupancy tab with belief,
  policy, profile, evidence, and anonymous traversal-frontier details embedded
  directly in the zone graph.
- Highlight possible next paths and recent directed traversal authorizations on
  graph edges without presenting anonymous evidence as persistent person tracks.

## 0.2.3

### Fixed

- Treat `review_required` as advisory once role, occupancy behavior, and signal
  type resolve a deterministic physical profile. This prevents reviewed legacy
  maps from failing integration startup.
- Bootstrap and validate the target model before registering runtime callbacks,
  so a setup error cannot leave orphaned event and timer subscriptions behind.
- Keep the panel usable when live status is unavailable, and report a clear
  integration setup error instead of rendering a config-entry ID.

## 0.2.2

### Fixed

- Register the Predictive Controls custom panel through Home Assistant's current
  `module_url` loader instead of the legacy `js_url` path. The new versioned
  bundle URL also invalidates stale or corrupted cached panel responses.
- Add a repeatable frontend build command and a real-browser smoke page that
  verifies a config-entry ULID cannot render as the panel body.

## 0.2.1

### Changed

- Replaced exact whole-home occupant assignment and support certificates with
  graph-local per-zone beliefs, finite physical episodes, anonymous traversal
  tokens, and probability-driven Schmitt policy hysteresis.
- Made the zone-belief engine the sole runtime, entity, WebSocket, diagnostics,
  automation-summary, and persistence authority. Store schema 7 retains a
  read-only schema-6 migration seed without executing legacy inference.
- Reworked the Activity and occupancy workspaces around target beliefs, policy
  edges, traversal authorization, prediction leases, and sensor-health warnings.
- Retained optional prediction as isolated 30-second graph-adjacent leases using
  bounded anonymous Markov counts. Prediction cancels on newer target evidence
  or count zero and never feeds occupancy or normal `active`.
- Replaced the performance artifact with the 100-event target benchmark and
  bounded token, audit, persistence, and callback-latency gates.

### Removed

- Removed the exact inference package, fixed-lag association, factor chain,
  global assignment/support state, legacy policy/route/dwell layers, shadow
  comparator, and their internal-only tests.
- Removed retired compatibility diagnostics/entities and unused historical panel
  bundles. Stable `active`, `prelight`, `home_active`, problem, and arrival event
  IDs remain on the public automation surface.

### Fixed

- Made decay, threshold crossing, release dwell, traversal expiry, stuck-sensor
  degradation, and restore advancement independent of timer callback cadence.
- Preserved atomic state on rejected restores, including malformed prediction
  state, and cancel prediction leases when newer physical target evidence
  contradicts or resolves them.
- Corrected schema-6 seeding, untouched-zone restore, traversal-token reuse,
  outward context, stale input, unavailable sensor, and manual-refresh behavior.

## 0.2.0 release candidate

### Changed

- Replaced production occupancy inference with the exact event-indexed anonymous
	count-vector model for every supported authoritative count from zero through
	two.
	Complete same-zone multiplicity is retained with zero probability pruning.
- Replaced removable current-state factors and capped directional contexts with
	physical-node episodes, incremental duration survival, and deterministic
	bounded fixed-lag movement/data association.
- Replaced legacy acquisition/release gate conjunctions with posterior-event
	`ArrivalSupported` and `ReleaseSafe` probabilities, asymmetric policy
	thresholds, durable `active`, and optional `prelight`.
- Made exact inference the sole production authority. The release-0.1.20 engine
	remains isolated as a replay comparator for retained tests and is not imported
	by runtime, tracker, status, entities, actions, or persistence dispatch.
- Upgraded Home Assistant Store persistence to version 6 with exact augmented
	state, deterministic unresolved-work restore, and bounded target policy audit.
	Schema-5 input has a one-way compatibility reader that preserves sanitized
	ownership and learned counts without translating legacy evidence into target
	posterior support.
- Extended static configuration, authoritative count entities, WebSocket
	settings, the panel, inference, diagnostics, and persistence to counts zero
	through two. Well-formed values above two enter the explicit unsupported-count
	state and are never approximated or coerced into a supported posterior.
- Made `active`, optional `prelight`, `home_active`, and the problem entity the
	default automation surface. Existing `activation_plausible`, `keep_on`,
	`prelight_plausible`, and `home_keep_on` IDs remain compatibility projections
	for the documented `ENT-010` release window.
- Changed production binary projections to publish only on native on/off edges,
	with a concise text explanation on each published state. Optional diagnostic
	entities now share one 30-second sampled runtime signal, while the
	authoritative occupant count remains immediate on value or availability edges.
- Kept exact inference and lightweight policy decisions event-complete while
	building full exact audit contexts lazily on durable latch edges and 30-second
	policy samples. Multi-row samples retain one context, every latch edge retains
	its context, and packing or out-of-order events cannot advance the sample
	frontier incorrectly.

### Added

- Added disabled-by-default per-zone occupancy, `ArrivalSupported`, and
	`ReleaseSafe` probability sensors plus the authoritative occupant-count sensor.
- Added disabled-by-default idempotent per-zone arrival events with immutable
	physical-node episode IDs and `acquired`/`refreshed` event types.
- Added target policy-audit persistence and diagnostics containing accepted and
	rejected decisions, threshold values, evidence IDs, and latch transitions.
- Added exact operator/oracle, count-transition, episode, fixed-lag,
	persistence/replay, policy, and supported-count regression coverage. Low-level
	state-space stress tests retain generalized coverage above the product limit.

### Fixed

- Preserved finite branch-local localization for a currently asserted sustained
	physical-node episode without extending that episode's movement endpoint to
	unrelated later events. Endpoint alternatives are now normalized as one
	categorical transition per predecessor, coherent graph-valid movement retains
	full multiplicity, and only the low-prior `missed_movement` branch is prevented
	from spending the final occupant supported by a sustained source. A single
	non-adjacent endpoint or correlated same-node flap still cannot authorize
	activation.
- Raised the shared sustained-duration evidence ceiling from `ln(4)` to `ln(24)`
	after the generic zero-, one-, and two-occupant replay corpus passed. In the
	frozen production incident, Guest Bedroom occupancy increased from `0.82405`
	to `0.96274`, Bedroom Entrance `ReleaseSafe` reached `0.95720`, and the
	unrelated held entrance released while the asserted bedroom remained occupied.

### Performance

- The checked-in 16-zone, 17-node, 23-entity benchmark covers 10,000 deterministic
	updates at the maximum supported count of two occupants (153 configurations),
	with exact normalization, zero pruning, deterministic restart, and measured
	startup, persistence, operator storage, and memory limits.
- Coalesced commuting zone-likelihood factors within each endpoint-delimited
	segment by summing their log-potentials and retaining the latest contributing
	event time. This preserves the sequential exact posterior and endpoint
	prefixes while bounding factor storage by unresolved endpoints and zones rather
	than raw event volume.

### Rollout status

Production migration implementation is complete. Independent conformance, all
repository quality gates, the final release benchmark, and the seven-day Home
Assistant target-contract observation remain release blockers until recorded.

## 0.1.20 release candidate

### Added

- Added a Reliability panel tab that ranks repeated policy-rejected motion
	captures and repeated short low-confidence pulses from the retained audit,
	including exact coverage, policy reasons, and peak occupied confidence.
- Restored Occupancy-tab tracks as deterministic anonymous projections of the
	exact posterior, including same-zone multiplicity and asserted source entities
	without claiming persistent person identity.

### Fixed

- Added a one-use `censored_graph_path` movement candidate for a quick return
	through a still-on transient gate whose PIR cannot emit a second positive
	edge. Eligibility follows configured graph timings, preserves the actual
	occupant source and intermediate gate provenance, survives compatible restart,
	and supports activation without changing thresholds or affecting release,
	prediction, or learning. The retained two-occupant regression uses the exact
	2026-07-14 production timestamps and verifies entrance, closet, and bathroom
	activation.
- Released `keep_on` for a supported intermediate-zone departure when anonymous
	route histories disagree about the older route origin but overwhelmingly agree
	on the immediate graph-valid segment. Release now audits both absolute segment
	mass and destination-normalized segment share while retaining low-origin,
	material-decrease, and occupied-destination gates. The retained regression uses
	the exact 2026-07-13 production event timestamps and policy probabilities.
- Preserved sustained origin evidence when graph-valid movement carries one of
	two occupants away but the exact posterior still supports another occupant in
	the origin. Interleaved activity can no longer erase a continuously asserted
	room episode unless final-occupant departure is also supported. When another
	occupant can explain an adjacent arrival, movement out of the asserted origin
	now pays the alias-safe calibrated observation likelihood instead of treating
	both source assignments as equally plausible.
- Collapsed correlated aliases from one physical map node into one effective
	observation and duration factor. Additional asserted aliases no longer
	multiply same-room occupancy or manufacture movement, and schema 3 posterior
	state rebuilds once from the current Home Assistant snapshot under schema 4.
- Stopped treating normalized coherent movement mass as an absolute activation
	gate. Fresh graph-valid arrivals now activate when the source prior and the
	existing `0.60` occupied-marginal and `0.20` increase gates pass, avoiding
	missed arrivals when valid joint alternatives dilute one path below `0.40`.
- Retained complete observation context with each policy audit event using
	lossless compressed JSON. Audit history is now FIFO-bounded to 12 hours, 8,192
	decisions, and 12 MiB of compressed context, with actual usage and coverage in
	integration diagnostics.
- Scheduled coalesced Store persistence for every processed observation,
	including duplicate, stale, and rejected events needed to explain no-action
	decisions.
- Canonicalized persisted audit probabilities to prevent floating-point
	roundoff such as `1.0000000000000002` from invalidating restart state produced
	by the integration itself.
- Added bounded, restart-safe sustained-duration evidence and explicit assertion
	validity intervals without rewriting movement timestamps. Sustained local
	evidence now survives unrelated activity while low-prior missed relocation
	remains possible.
- Removed timer and low-confidence release ownership. `keep_on` now releases
	only for supported departure or relocation, authoritative count or away state,
	or explicit reset. Recovery from legacy persisted provisional releases remains
	supported.
- Added bounded variable-order anonymous route learning with deterministic
	backoff, aging, persistence, and diagnostics. Route history only influences
	graph-valid prediction leases.
- Made callback latency degradation diagnostic-only; exceeding the hard budget
	no longer suppresses an otherwise valid activation.
- Required corroboration from distinct physical nodes before non-adjacent
	relocation can activate a destination or release sustained origin ownership.
	Correlated aliases from one flapping device no longer manufacture independent
	evidence, while genuinely independent destination sensors can still override a
	stale or stuck origin assertion.
- Kept each occupancy card's last-node attribution scoped to events from that
	zone instead of copying the latest whole-house observation onto every zone.

### Rollout status

This candidate replaces 0.1.19. The seven-day Home Assistant shadow/soak gate
remains uncollected and must restart on the exact 0.1.20 code revision.

## 0.1.19 release candidate

### Fixed

- Extended the Home Assistant `Store` migration hook to accept both version-1 and version-2 persistence wrappers. Version 1 was present in a deployed installation and still prevented config-entry setup in 0.1.18.

### Rollout status

This hotfix replaces the setup-broken 0.1.18 candidate. The seven-day Home Assistant shadow/soak gate remains uncollected and must restart on the exact 0.1.19 code revision.

## 0.1.18 release candidate

### Fixed

- Added the required Home Assistant `Store` migration hook so existing version-2 persistence wrappers load into schema 3 instead of aborting config-entry setup with `NotImplementedError`.
- Preserved legacy transition and policy data for the existing semantic migration and validation path.

### Rollout status

This hotfix replaces the setup-broken 0.1.17 candidate. The seven-day Home Assistant shadow/soak gate remains uncollected and must restart on the exact 0.1.18 code revision.

## 0.1.17 release candidate

### Changed

- Replaced ranked occupant tracks with exact anonymous zero-, one-, and two-occupant inference over a fixed configuration space.
- Added bounded directional contexts, sparse event-conditioned movement, path-specific evidence, deterministic replay ordering, and zero supported-count probability pruning.
- Made `activation_plausible`, `keep_on`, and optional `prelight_plausible` the canonical automation contract.
- Made `keep_on` conservative across local clears, elapsed time, restart, unsupported dynamic counts, and ambiguous movement.
- Added schema-3 persistence for posterior, contexts, policy, pending departures, evidence, leases, and transition counts, including schema-2 migration and safe map reconciliation.
- Added explicit unsupported-count diagnostics. Static counts above two are rejected; dynamic counts above two suspend inference while retaining established `keep_on` latches.
- Added a 100 ms hard runtime ceiling. An over-budget update completes atomically but suppresses activation and predictive actions.
- Added whole-package branch coverage, scenario-dominant coverage, strict typing, repository lint, frontend tests, portable benchmark fixtures, and CI quality gates.

### Verified evidence

- 364 Python tests pass with 100.00% whole-package branch coverage.
- 141 timestamped scenarios pass with 90% aggregate branch coverage across the replacement filter, policy, prediction, persistence, and runtime modules.
- Strict mypy passes all 64 Python source and test files.
- Ruff passes repository-wide; 24 frontend tests pass.
- The checked-in 16-zone, 17-node, 23-entity reference benchmark passes all PERF-001 through PERF-007 gates over 10,000 events. Core maximum is 15.389 ms; runtime maximum is 17.953 ms; zero occupancy probability is pruned.

### Rollout status

This is a release candidate, not a completed production cutover. Its required seven-day Home Assistant shadow/soak evidence was never collected. The checklist was later retired when `SPECIFICATION.md` replaced that model; current behavior and governance are defined solely by `SPECIFICATION.md`.
