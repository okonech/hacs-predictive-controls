# Predictive Controls

Predictive Controls is a Home Assistant custom integration that turns a graph of
motion and presence sensors into stable zone-level automation entities. Its
first use case is fast, accurate lighting through one `active` entity per zone.

## Design and Current Model

[SPECIFICATION.md](SPECIFICATION.md) is the sole source of product and model
requirements. Code, tests, documentation, and historical changelog entries must
remain consistent with it.

The local implementation combines per-zone probability filters with one selected
set of exactly N anonymous slots, including unlocated slots. Each located path
retains at most four observed visits and four connected route occurrences;
up to three witnessed prefixes preserve still-supported overlap tips in the same
slot. Prefix-only history gives no movement authority. Same-zone overlap is
allowed. One real positive advances at most one slot, and an actual adjacent
target detection is required; raw ON sensors are not a global union of locations.
Selected coverage retains only already evidence-active zones: endpoint OFF or
elapsed time alone does not evict them, and rejected alternatives cannot hold
every possible room on. Movement can displace old coverage, but genuine
noninteraction presence separately protects local confidence through stable clear;
qualified local occupancy evidence also survives movement-history retirement.
It resolves only on departure from its latest local observation, or once every
accepted occupant's confirmed path ends outside the room after that observation
(settled or pacing occupants count). Then ordinary decay and full release dwell
follow after all protections end. Count zero clears normal retention immediately.
Without either proof a room can remain ON; there is no timeout, acquisition bonus
or person identity.

Exact qualified unresolved known-ON residency retains verification after movement
history retirement, without granting new movement authority. Within existing
selection classes, prefer unprotected compatible slots before displacing a
qualified resident; this never creates extra slots or person assignments.

Warnings are diagnostic, not occupancy or hardware-control gates. A missing,
unobserved intermediate does not authorize a target: it can produce a distinct
`unsupported_jump` warning, while later independent adjacent evidence remains valid.
Mature selected-path prediction uses independent bounded grants and ten-second
leases; selected-only transitions never train the route model. Already-qualified
adjacent learning is retained as bounded statistical debt after publication and
across compatible saves. A row commits only after its live prediction leases end;
unsaved operations are not claimed crash-durable.

Flapping warnings require **10 completed short ON→OFF cycles within a rolling
20 minutes**, with each ON lasting at most60seconds. Nine cycles do not warn;
the warning clears when fewer than ten remain. Aliases, duplicates and timers do
not add cycles. This diagnostic-only rule replaces the former six-cycles/hour rule.

**Optional unique-forward prelighting:** set `unique_forward_prediction: true`
on a circulation node in map YAML to authorize its sole forward physical zone
after a confirmed three-zone approach. The option defaults off. Return/current
zones and interaction-only destinations do not count as onward choices; an
unavailable alternative does not make an ambiguous graph unique. This uses the
same public `active` entity and ten-second nonrenewing prediction lifetime, not
the diagnostic next-zone sensor. Raw learned probability/support and maturity
remain unchanged; topology authorization has distinct
`unique_forward_prediction` provenance. See
[REQ-PRED-010](SPECIFICATION.md#12-prediction-and-learning).

Compatible restarts restore saved prediction statistics. Map/model fingerprint
changes reject the full inference snapshot, including embedded learning; no
independent history salvage is implemented. Selected-only movement remains
nonlearning. Deploy matching backend/bundle before loading a map using this
option, then verify real lighting and alternate guest routes. The November16
Homelab map removal of the reciprocal Foyer/Guest motion edge is a user-accepted
sensor-route assumption, not a claim that the physical doorway is absent.

**Historical guest-bedroom incident (resolved by configuration):** the
[recorded scenario](tests/incidents/test_inc_2026_11_02_2356z_guest_bedroom_missed_activation.py)
retains the November3-approved Foyer/Guest edge and passes unchanged. The new
Homelab graph removal does not rewrite that historical fixture. See
[current conformance](SPECIFICATION.md#current-local-conformance).

**Current local validation, 2026-11-16: PASS.** **3,568 Python tests** pass with
**100% statement and branch coverage** (8,534 statements/3,308 branches), in
**1,061.87 seconds** using two workers on the shared VM. Separate runs pass all
**90 incident tests** and **309 frontend tests**. Ruff, strict mypy185 files,
TypeScript, shipped build
freshness and independent source review pass. No frozen incident oracle changed.

The standalone100-event benchmark passes all qualification/timer gates: worst
positive p99 **2.811ms**, rejected-jump p99 **2.425ms**, below the unchanged
**5ms** limit. A separate synthetic four-node unique-forward probe produces
**100/100 public ON** with zero learned support, p99/max **3.147/3.393ms**;
it is not a whole-house or physical-actuation measurement.
The permanent [dining replay](tests/incidents/test_inc_2026_11_16_2319z_dining_missed_prelight.py)
proved the missing early ON before implementation and now authorizes dining at
the retained foyer event, about eight seconds before local dining motion.
Compatible restore and real-target confirmation preserve that single ON.
The default-off Visitors toggle adds a persisted manual lighting
hold without changing inference or occupant limits. Its permanent
[acceptance regression](tests/incidents/test_inc_2026_10_31_0000z_visitors_motion_hold.py)
proves synthetic public output behavior, not the cause of the historical cycling
report or physical actuation. The permanent [office-arrival regression](tests/incidents/test_inc_2026_09_16_2054z_office_overlap_arrival.py)
preserves all46 recorded inputs and now activates at office motion rather than
the later manual press. Synthetic qualification repairs preserve independent
learning, true retirement and strict producer-to-panel contracts; no selected-only
learning or weaker coverage gate was introduced.

The permanent [living-room regression](tests/incidents/test_inc_2026_11_01_0030z_living_room_missed_reacquisition.py)
retains194 recorded inputs and requires uninterrupted occupied-room activity,
not recovery after a false OFF. Qualified occupancy and revoked movement
authority remain separate; strict restore and48 boundary controls cover release,
rearming, count changes, trust expiry and malformed-state rejection.

The new [Guest verification regression](tests/incidents/test_inc_2026_11_07_1926z_guest_occupancy_verification_lost.py)
preserves its31-node/68-input capture. The separate [manual-OFF recovery regression](tests/incidents/test_inc_2026_11_07_1902z_manual_off_prevents_motion_recovery.py)
retains bathroom motion times and explicitly marks certified OFF direction as a
synthetic policy boundary. Both proved their diagnosed failure before the fix.
Real switch OFF-direction certification and backend deployment remain separate.

Completed November7, living-room, Visitors and office/qualification plans are reconciled and removed; permanent
regressions and unresolved external operational work remain. The completed
November16 dining working spec is likewise reconciled and removed. See
[current conformance and evidence](SPECIFICATION.md#current-local-conformance)
for exact results and historical failures. Matching backend/assets still need
deployment and browser reload. No live Home Assistant restart or physical-light
verification is claimed.

### Persistence compatibility

- Current inference uses Home Assistant Store version `7` and `zone-belief-v4`.
  Restore requires the **exact current semantic fingerprint** and complete strict
  selected, physical, policy and prediction/deferred-learning records. Old v4
  fingerprints, all v3 inference and v1 inference are rejected; a schema label
  or edited fingerprint cannot supply missing authority.
- The warning calibration, selected overlap version2 and occupancy-evidence
  version3 (November7 qualified residency) change that fingerprint. Deploying
  them rejects old full inference and cold-reconstructs from subsequent evidence;
  configuration is retained. Preserve original stored inference/learning backups:
  old-fingerprint learning is not automatically imported into cold inference.
  No live deployment, storage overwrite or restart was performed here.
- The separate schema-6 and v2 import paths retain only validated count/Boolean
  active seeds; v2 requires a retained allowed non-source-free acquisition edge.
  Both cold-build from current raw sensors and prefer the valid authoritative
  count. They do not import old filters, episodes, tokens, supports, selected
  paths or prediction state. See `decode_schema6_seed`/`migrate_schema6_seed` and
  `decode_v2_seed`/`migrate_v2_seed` in
  [persistence](custom_components/predictive_controls/zone_model/persistence.py),
  routed by [the facade](custom_components/predictive_controls/occupancy_tracker.py).
- Historical v3/pre-feature component decoders remain isolated qualification
  boundaries, not public migration paths. The retained accepted-v3 rollback branch
  in [setup](custom_components/predictive_controls/__init__.py) requires successful
  v3 restore, which the current reader rejects. Existing rollback copies remain
  separate; current rollout needs a matching inference backup or conservative
  cold bootstrap, never rewritten fingerprints.

Historical changelog entries describe earlier architectures, not current
deployment instructions. Completed migration and intermediate-stage documents
have been removed; current contracts, validation and outstanding operational
obligations are maintained in [SPECIFICATION.md](SPECIFICATION.md).

## Installation

### HACS custom repository

1. In HACS, open Integrations -> Custom repositories.
2. Add this repository URL as an Integration.
3. Install Predictive Controls.
4. Restart Home Assistant.
5. Add the integration from Settings -> Devices & services.

## Configuration

### Visitors Mode

The integration provides a **Visitors** switch, off by default. Add it to a Home
Assistant dashboard or use it from the integration's entities. While enabled,
local mapped motion/presence turns on that zone's existing `active` output without
requiring a predictive path, then holds it on until the mode is disabled. Already
asserted sensors and normal-active zones are included. Unvisited inactive zones
stay off; no extra occupant count needs to be configured.

Turning Visitors off gives held zones a **30-second grace period**, then explicitly
returns them to normal predictive control. The mode and holds survive restart;
restarting does not renew the grace period. Visitors has no automatic expiry.
Count zero does not clear a manual hold, but normal inference continues unchanged.
Manual switch control, safety automations and existing brightness/sleep restrictions
are not overridden. The integration controls its public signals, not devices
directly. Inspect `visitors_override` and `normal_policy_active` on zone entities
to distinguish manual lighting holds from inferred occupancy.

Toggle changes await storage; motion additions use the existing one-second
coalesced save, so an abrupt crash can lose pending additions. Turn Visitors off
before rolling back to a release without this feature.

### Optional Manual OFF

A zone may configure `manual_off_entity` with an EventEntity proven to represent
manual OFF, not merely a generic button press or observed light OFF. Only valid
advancing `KeyPressed` occurrences qualify. It suppresses the existing `active`
binary sensor, including a Visitors hold, without changing occupancy confidence,
paths, count, learning or inference events. Home Active uses the same projection.

After the zone's successful OFF write, suppression lasts at least **3 seconds**
and requires a later fresh physical detection to recover. Timers, duplicate ON,
aliases and bootstrap levels cannot turn it back on. State persists independently
through compatible restore; restart never renews an acknowledged deadline.
Inspect `manual_off_suppressed` and `manual_off_at` on configured zones.
Existing one-binary-sensor automations need no change. Real Upstairs Scene001
is not configured by this task because its OFF direction remains uncertified.

### Panel and current paths

The panel retains Occupancy, Reliability, Activity, Map, YAML and Settings.
Current anonymous paths appear above the occupancy graph. Strong teal indicates
currently ON selected observations; blue marks retained path history; subtle
dashed highlights mark one-hop possible destinations. History takes precedence
over adjacency. Clearing A/B in A→B→C keeps A/B as history and C as current
presence; it does not erase the retained route or endpoint. These are evidence
views, not identified people. Warnings remain red without changing path roles.
Supported overlapping prefixes are labeled separately within their original slot;
prefix-only ancestors remain history, never new candidates. Invalid selection is
unavailable without hiding fresh belief/policy data. Strict projection uses the
actual configured map, and valid recovery restores the selected routes and edges.

An unsupported continuously-ON observation is labeled **Continuous presence
detected; path unverified**. Diagnostic timing, machine reason and occupancy
decisions are unchanged; the notice does not necessarily clear with time alone.

### Map and settings

The integration stores its node map in config-entry options. Use the Predictive
Controls sidebar panel or Configure on the integration entry to edit it.

The map groups raw entity aliases into physical nodes, assigns nodes to zones,
and declares physical adjacency. Current maps may use role names such as
`transition_gate`, `room_occupancy`, `subzone_occupancy`, and `anchor_sensor`,
plus occupancy behaviors `transient`, `sustained`, `sticky`, and `ambiguous`.
Profile assignment is capability-based: transient gates use `transition_fast`;
room and subzone motion/PIR sensors use `stay_pir` even when their zone is
sticky; true presence/mmWave sensors and reviewed sticky non-motion nodes use
`stay_presence`; and configured household boundaries use `entry_boundary`.
Runtime logic must not infer a profile from a room name.

Example map:

```yaml
nodes:
  entry:
    label: Entry
    zone: entry
    role: transition_gate
    occupancy_behavior: transient
    reliability: 0.98
    route_prior_weight: 1
    entities:
      motion: binary_sensor.example_entry_motion
    adjacent:
      - hallway
  hallway:
    label: Hallway
    zone: hallway
    role: transition_gate
    occupancy_behavior: transient
    entities:
      motion: binary_sensor.example_hallway_motion
    adjacent:
      - entry
      - kitchen
  kitchen:
    label: Kitchen
    zone: kitchen
    role: room_occupancy
    occupancy_behavior: sustained
    entities:
      motion: binary_sensor.example_kitchen_motion
    adjacent:
      - hallway
```

Physical adjacency is undirected and should be declared reciprocally. Directed
`transition_seconds` values may override timing for an existing edge; a missing
override uses the shared default rather than the reverse edge's value.

The authoritative occupant count supports 0 through 2. Count 0 is categorical
nobody-home. Positive count supplies anonymous context and never identifies a
person.

## Public Entities

The normal automation surface is intentionally small:

| Entity                                      | Meaning                                                  |
| ------------------------------------------- | -------------------------------------------------------- |
| `binary_sensor.<zone>_active`               | Desired normal-output state for the zone                 |
| `binary_sensor.home_active`                 | Logical OR of per-zone `active` states                   |
| `binary_sensor.predictive_controls_problem` | Diagnostic integration problem state; never policy input |

Optional probability and path diagnostics are disabled by default. The current
surface keeps the stable `active` and `home_active` IDs, adds a
deduplicated `refreshed` type on optional `event.<zone>_arrival` for accepted
evidence while already active, and exposes zone belief, authorization reason,
release dwell, sensor health, and bounded policy audit diagnostics.

`active` is policy intent, not actual light state. A controlled light or switch
must never feed occupancy inference.

## Automation Example

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.living_room_active
    to: "on"
    id: active
  - trigger: state
    entity_id: binary_sensor.living_room_active
    to: "off"
    id: inactive
actions:
  - choose:
      - conditions: [{ condition: trigger, id: active }]
        sequence:
          - action: light.turn_on
            target: { entity_id: light.living_room }
      - conditions: [{ condition: trigger, id: inactive }]
        sequence:
          - action: light.turn_off
            target: { entity_id: light.living_room }
mode: restart
```

Mature predictions are internal authorization for this same `active` entity;
there is no separate prelight control or prediction-driven service action.
Automations should consume public desired-state edges rather than duplicate map,
probability, authorization, or timing logic.

## Sensor Timing

Transition sensors should generally use the shortest reliable hardware reset,
initially 5-15 seconds when supported. Stay-room PIRs should start around 30
seconds and be adjusted only from measured false-clear behavior. True-presence
sensors should report stable absence promptly. A continuously asserted stay
sensor is one bounded correlated observation, not repeated motion. Ordinary
component tokens retain their finite expiry, but a matching unconsumed ordinary
live origin can pair with a fresh adjacent target without a token-age deadline.
Selected endpoints likewise do not expire from OFF or time alone. Startup ON,
aliases and timers cannot create or replenish that authority.

Hardware timing and software profiles are calibrated together. A long-open
hallway can remain an observed branch of the selected route. Clearing an
intermediate removes its branch authority, not the recorded connection or final
endpoint. Per-device timing discovery/adaptation is deferred, not required for
correct path retention. See [SPECIFICATION.md](SPECIFICATION.md) for behavior,
calibration, rollout and measurement requirements.

## Development

### Frontend authoring and distribution

Editable strict TypeScript lives in [frontend/panel.ts](frontend/panel.ts) and
its typed components/helpers. [frontend/types.ts](frontend/types.ts) defines
contracts; [frontend/decoders.ts](frontend/decoders.ts) validates unknown websocket
data; [frontend/paths.ts](frontend/paths.ts) projects selected paths without
changing the model. Unknown map extensions and YAML scalar/alias types survive
editing. Polling handles disconnects, stale responses and dirty edits.

Install locked development dependencies with `npm ci`. Run
`npm run typecheck:frontend`, `npm run test:frontend`, and
`npm run build:frontend`. Before committing, `npm run check:frontend` verifies
strict typing and compares generated bytes without rewriting stale assets.
CI checks the same contract. Unit tests cover pure modules; real DOM tests load
the shipped bundle, and artifact tests enforce strict flags and reproducibility.

[scripts/build_frontend.mjs](scripts/build_frontend.mjs) emits the self-contained
[versioned panel](custom_components/predictive_controls/frontend/panel-v0.2.6.js)
and generated compatibility assets inside the integration. Commit these outputs
together with sources and [package-lock.json](package-lock.json). HACS installs
runtime files; it does **not** run npm or compile TypeScript. Home Assistant still
loads the native `predictive-controls-panel` custom element through the existing
module URL, without a CDN, source-tree dependency or runtime Node installation.
The [local preview](tests/frontend/occupancy_preview.html) uses mock data only.

### Repository quality gates

Create the Python environment and install the development dependencies declared
in [pyproject.toml](pyproject.toml), and run `npm ci` for the locked frontend
dependencies before these quality gates. Python's producer-to-panel/incident
tests also invoke Node and JSDOM; missing frontend prerequisites fail rather than
silently skipping wire-contract coverage:

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy
npm run test:frontend
.venv/bin/python benchmarks/occupancy_performance.py \
  --events 100 \
  --output /tmp/predictive-controls-performance.json
```

The Python suite enforces 100% branch coverage and uses `pytest-xdist` by default:
automatic worker selection capped at 16 processes, item-level `load` scheduling
with small chunks, no worker-crash retries, and the 20 slowest durations reported.
Install the full test extra when updating an existing environment. Use `-n 0`
for focused serial debugging, or `-n 4`/`-n 8` to limit CPU use. Each worker retains
normal test execution; no scenarios, callbacks or assertions are skipped.

On the 16-core Ryzen 9 7950X3D reference host, the first fresh parallel coverage
run took **4m20s**, versus **28m32s** serial (about **6.6× faster**). This is not a
cache hit or a five-minute guarantee on smaller CI runners. All 3217 testcase
identities and measured lines/branches were preserved exactly. Qualification was
supervised with a 300-second process deadline; ordinary pytest does not itself
enforce that deadline. For measurement, use a fresh attempt-specific
`COVERAGE_FILE`, retain JUnit/coverage JSON and outer elapsed time, and never append
prior coverage or accept artifacts from a canceled run. The complete set including
the separate incident/scenario reruns and other checks took **6m23s** in summed
command time; the five-minute result is for the full coverage command.

Run standalone performance qualification after coverage workers exit, not under
coverage or concurrent heavy tests. Routine benchmarks use 100 events, and every
benchmark entry point must reject more than 1,000 events. Turborepo/result caching
is not required; it would not reduce the uncached work measured here.

Reported behavior failures follow
[the regression-review workflow](.github/skills/predictive-controls-regression-review/SKILL.md): preserve the
observed public failure with exact timestamps, prove it against unchanged
behavior, review the generic proposal independently, then implement and run all
quality gates.

## Repository Documents

- [SPECIFICATION.md](SPECIFICATION.md): sole normative design authority and current
  local-conformance evidence.
- [CHANGELOG.md](CHANGELOG.md): unreleased changes and historical release records;
  neither overrides the current specification.
- [Outstanding operational obligations](SPECIFICATION.md#deferred-operational-obligations):
  deferred device research, live rollout verification and the unresolved external
  office-device incident. These are not completed migration stages.
- [PERFORMANCE_RESULTS.json](PERFORMANCE_RESULTS.json): checked-in performance
  artifact retained as historical evidence; the latest standalone benchmark is
  recorded in [current local conformance](SPECIFICATION.md#current-local-conformance).
