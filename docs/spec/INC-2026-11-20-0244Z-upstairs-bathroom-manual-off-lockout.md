# INC-2026-11-20-0244Z: Upstairs Bathroom Did Not Relight After Manual OFF

Status: Hardened; Manual OFF map change validated offline, pending operator
deployment and live verification. Model work remains blocked on departure
qualification.

Hardening: factual/architectural, failure/operations, and implementation/proof
passes complete.

Affected layers: `PUBLICATION` (confirmed live mismatch); `TRAVERSAL`,
`ZONE_BELIEF`, and `POLICY` (approved departure behavior, incident mechanism
not yet proved).

## Objective and authority

Keep the existing `binary_sensor.upstairs_bathroom_active` as the only lighting
input. A certified physical OFF must immediately publish OFF. Leave it OFF
until an accepted fresh local detection after the existing three-second
minimum. Keep occupancy independent of the lighting decision; a verified
outbound path must remove the departing occupancy without erasing any
independently supported remaining occupant.

Authority: [SPECIFICATION.md](../../SPECIFICATION.md), `REQ-PUBLIC-003/008`,
`REQ-POLICY-002/003/013/015/016`, `REQ-PATH-005/009/010`, `REQ-STATE-014/015`,
and `REQ-GOV-001/002/004/005`. On November 20 the user selected "Write the
incident spec and implement Manual OFF plus occupancy release on a verified
exit (recommended)" after being told that current policy can retain an old
sensor assertion. The proposal is scoped to an accepted configured OFF
followed by independently verified departure, not a change to ordinary
departure or permission to rewrite older incident expectations.

## Evidence and diagnosis

Original report: "I just walked from alex offoce to upstairs bathroom and the
light did not turn on. Why not". The expected automatic relight is inferred from
the report. Submitted November 19 at 23:47:34.020 EST. The follow-up explicitly
requests a brief presence allowance, release on path detection out, and holding
the light control entity OFF until a new detection.

All times below are UTC on November 20. Source: approved Homelab history,
live automation configuration and traces, and Predictive Controls status
captured during the original diagnosis. The incident name uses the initiating
OFF minute, not the later symptom or report minute.

| Time | Recorded signal |
| --- | --- |
| `02:37:20.082000` | Upstairs bathroom light Scene002 interaction acquired the zone (`active false -> true`); HA published ON at `02:37:20.087755`. Trace `33396cbaff357fd69e89dcdd3ae2327c` sent `light.turn_on`; light reported ON at `02:37:20.177252`. |
| `02:37:20.843000` | Bathroom fan Scene002 `KeyPressed`; subsequent occupancy refresh. |
| `02:40:31.848567` / `02:43:41.332564` | Bathroom raw motion ON then OFF. |
| `02:44:05.388501` | Bathroom raw motion ON, generation `upstairs_bathroom_motion:62:2026-11-20T02:44:05.388501+00:00`. |
| `02:44:07.550000` | Bathroom light Scene001 `KeyPressed`; processed at `02:44:07.550590`, reason `refreshed`, active true before and after. |
| `02:44:07.556000` | Bathroom fan Scene001 `KeyPressed`; processed at `02:44:07.556636`, also `refreshed`. |
| `02:44:07.563858` | Bathroom light reported OFF with no automation attribution. |
| `02:44:11.229662` / `02:44:19.939985` | Top and bottom staircase sensors, respectively, reported ON. They cleared at `02:44:29.342300` and `02:44:32.980220`. This is consistent with a trip downstairs; recorder alone does not establish a model-qualified departure from the bathroom. |
| `04:45:06.749004` | Hall sensor ON; bathroom stayed active (`asserted_stay_hold`, belief `0.9501179724097072`, no health warning, processed at `04:45:06.750806`). No fresh bathroom ON recorded. |
| `04:45:16.307000` / `04:45:16.580862` | Bathroom light Scene002 press then light ON; no automation run. |
| `04:46:48.559303` | Bathroom raw motion finally reported OFF. Active remained ON; later audit at `04:47:31.128486` reported `retained_endpoint_hold`. |

Deployed automation `control_upstairs_bathroom_light_by_motion` was enabled,
triggers only on the active entity's ON/OFF edges, and issued no command on
the return. The lowest confirmed cause is a deployment/policy mismatch:
the switch's OFF scene was handled as a positive interaction, so an already
ON lighting control signal remained ON while the light was physically OFF.
The prolonged raw ON contributed to the later missing fresh detection; no
hardware fault is established. The cheapest disconfirmation would be a
retained public OFF edge after Scene001 (or proof that a certified source was
intercepted rather than refreshed); neither appears in the original capture.

Original status showed configured count 2 available, shared `stay_presence`
bathroom profile, reliability 0.70, ON/OFF thresholds 0.70/0.30; the hall
is a `transition_fast` gate with reliability 0.85. The Homelab map places the
sticky bathroom next to the top-stair gate; the latter also links to the bottom
stair and office. Live registry confirms the switch scenes are Z-Wave entities.
Current paddle-direction certification and the switch's relevant live
configuration values have not been independently confirmed. The first
diagnostic capture showed the OFF refreshes but did not retain the selected
source/episode, alternative track, or decision for the staircase edges. A
later live status read confirmed audit retention no longer reaches that window.
Do not treat absence from the later audit as proof of rejection.

### Unchanged-code diagnostic replay

Ran an offline nine-input probe using the Homelab map and
[`RuntimeScenario`](../../tests/runtime_replay.py), with configured count 2,
an empty replay initial-state map (not a claim about production), and known
OFF processing time. Other receipt times were approximated as occurrence
times. Without a binding, the existing binary sensor emitted ON on the
initial acquisition and no OFF at the recorded press. With
`manual_off_entity` set **only in memory** to the light Scene001, it emitted
OFF at `02:44:07.550590`, and stayed OFF through the stairs; normal occupancy
stayed active in both runs. The fan Scene001 became the selected path head
before the stair positives. The staircase path grew, but the bathroom's
physical occupancy record did not resolve: the observed route's selected
source was not proved to be the latest raw bathroom episode. This is a
discriminator, not proof of the live inference frontier or of failure on a
qualified physical departure. Verify that distinction in a fresh capture
before designing a substitute source rule. Do not remove the fan input or
seed a direct-source authorization solely to claim an exact incident red.

### User-assisted confirmation walk

The user deliberately walked from the office into the bathroom, pressed the
light OFF paddle, walked downstairs into the kitchen, and returned to the
office. Approved Homelab recorder, trace and runtime status reads preserved
the following UTC sequence on November 20 (accepted count 2):

| Time | Recorded signal |
| --- | --- |
| `09:43:03.087633` | Top staircase ON. |
| `09:43:08.570809` | Bathroom raw ON, physical generation 63; selected-path acquisition, belief `0.77842423425732`. Public ON at `09:43:08.576365`, light ON at `09:43:08.757389`. |
| `09:43:11.230199` / `09:43:11.751000` | Load reported OFF, then light Scene001 reported `KeyPressed`; processed at `09:43:11.751463` as `refreshed`, active true before and after, belief nearly 1. No fan input. The only automation trace for this walk (`0a50d73bf9b01174e39e2168641a4b94`) was the earlier ON; logbook context on the load's OFF is not evidence that an automation issued OFF. |
| `09:43:13.465088` / `09:43:13.470211` | Top staircase OFF/ON approximately 5 ms apart; no staircase acquisition or refresh at that reassertion. |
| `09:43:19.085361` / `09:43:21.429146` | Bottom staircase and foyer ON, respectively. Office raw OFF at `09:43:21.584471`. |
| `09:43:27.213875` / `09:43:27.309151` | Top staircase OFF, then bathroom raw OFF. Bathroom retained internal and public ON, `asserted_stay_hold` on raw clear. |
| `09:43:27.801920` / `09:43:33.009531` | Dining and kitchen ON, respectively. |
| `09:43:44.387825` / `09:43:46.105286` / `09:43:47.879321` | Bottom staircase, foyer, and top staircase ON during return. |
| `09:43:54.263638` | Office raw ON. |

The snapshot at `09:44:37.850314` still had bathroom active (`active_hold`,
belief `0.7659889268289692`, no health warning); the raw sensor and physical
light were both OFF. A confirmed retained track included bathroom raw ON,
light Scene001 interaction, top staircase at `09:43:47.879321`, and office
ON. The other retained track was bottom staircase -> foyer -> bottom
staircase -> foyer. This proves there was motion along the route, but not
that a qualified direct departure from physical generation 63 was accepted.
In particular, the wall press became a distinct route node even with no fan
input, and the 5 ms staircase reassertion did not produce fresh policy
activity. Do not equate either the separate downstairs track or the later
office track with independent proof of the required source transfer.

The physical test confirms an intentional OFF paddle produced light Scene001
on the dimmer. On November 20, the user-approved read-only Z-Wave integration
diagnostics confirmed cached settings on Inovelli VZW32-SN firmware `2.4.0`:
Invert Switch `0` (disabled), Single-Tap Behavior `0` (up ON, down OFF), Light
On Presence Behavior `0` (disabled), Auto Off Timer `0`, mmWave Stay Life
`300` (50 ms units), and Detection Timeout `15` (seconds). No device settings
were changed. The read does not explain the earlier two-hour assertion.

Replayed all 25 retained events from the status snapshot against unchanged
local code using an empty initial state (not the original production
frontier). This again produced no public OFF under the unbound map, and
produced public OFF at `09:43:11.751463` under the hypothetical bound map.
No further public edge occurred through the return to the office in the
bound replay. Internal occupancy still did not resolve; this replay still
does not establish the premise of an independently qualified departure.

## Design and invariants

- Keep the existing lighting projection and publication acknowledgment in
  [manual_off.py](../../custom_components/predictive_controls/manual_off.py)
  and [runtime.py](../../custom_components/predictive_controls/runtime.py).
  Intercept certified `KeyPressed` OFF as neither positive nor negative
  sensor evidence. A valid ON detection strictly after the press and at or
  after acknowledged OFF publication plus three seconds may recover; expiry,
  replay, same generation, boot, switches, and nonlocal activity may not.
- Leave occupancy intact on the press. Use existing selected-path qualification
  and exact source-episode identity, anchored to the last trustworthy physical
  generation at or before OFF. A strictly later, independently accepted
  noninteraction outbound path must directly depart that source; a later
  qualifying local generation supersedes the anchor. Do not equate every
  outward-context update with committed departure:
  `_register_confirmed_departure` is stable-clear gated and can register
  belief context without resolving occupancy; `_update_occupancy_evidence`
  recognizes direct source from selected authorization. Observe those seams
  in [engine.py](../../custom_components/predictive_controls/zone_model/engine.py)
  before choosing the narrow commit point. Existing count-complete proof is
  unchanged, not a way to make arbitrary outside motion consume the anchor.
- Exception to `REQ-POLICY-002/003/013/015`: once that departure is proved,
  retire the departing generation's retained presence and release normal
  occupancy on that decision, without waiting for the retired assertion to
  clear, decay, or complete its ordinary dwell. Keep independent same-zone
  evidence and continuations. Do not synthesize OFF for the physical sensor,
  rewrite its episode or health, turn a wall press into a traversal signal,
  or add a new likelihood constant. Normal occupancy release must not create
  a second public OFF edge while the manual suppression already projects OFF.
- Light Scene001 and fan Scene001 were different physical signals. Preserve
  both in recorded order. Do not automatically treat the fan scene as a
  certified light OFF alias or ignore fan presses to make the replay pass.
  If the fan interaction displaces the candidate and prevents qualification,
  stop and isolate that behavior before changing treatment of another device.
- Exclude light state, prediction, and policy output as occupancy inputs.
  Leave count-zero behavior, defaults for unconfigured zones, learning,
  calibration and independent arrivals unchanged. Do not patch the automation
  or add another actuator input. Path evidence must remain bounded; no
  unbounded history or extra callback scans.

Alternatives: deploying only the existing manual-OFF projection solves the
output mismatch but not the requested occupancy change. Clearing all occupancy
at the paddle or timer loses real presence in count one and same-room count
two. Clearing on hallway motion alone would misread another person's walk,
backtracking or a flap. Use the existing qualified path proof or retain
occupancy until it can be resolved.

## Ordering, failure, and storage

The three-second floor applies to re-lighting, not to the evidence clock:
occupancy may survive that floor if the occupant has not left, or may resolve
sooner on qualified evidence. A valid press first commits suppression; only
the exact successful OFF publication sets the recovery deadline. A newer
press replaces the pending command, a duplicate never moves the deadline,
and absence of acknowledgment keeps the lighting inhibition in force. If
departure and re-entry both arrive, handle accepted event-time order; reject
a stale or equal-to-command departure as satisfying the new exception.
Commit any proved departure before notifying subscribers. A timer may not
replay proof or re-arm the departing generation.

Bound the proposed anchor to one physical generation per configured
stay-zone and the matching accepted OFF occurrence; no anchor is required to
suppress lighting. Clear or invalidate it on superseding local evidence,
source mismatch or removal, count zero, or consumption. Do not retain it
beyond validity under existing traversal qualification. If a valid anchor
survives restart, its source generation and command must match validated
restored state. Reject a missing, invalid, or incompatible anchor conservatively:
no accelerated departure, without discarding independently valid lighting
suppression. If the proof shows that a new field is unavoidable, version the
component that owns it and test both restored and uninterrupted timelines.
Never save fabricated departure or restore a second public OFF edge as an
arrival/release event.

For evidence collection, start with the bathroom sensor genuinely clear;
capture status before entering, after the physical OFF, and immediately
after an ordinary outbound route via the stairs. Record which paddle was
pressed and whether the fan was touched, as well as local test time. Capture
history for the raw motion, both paddle scenes, the light, public active,
and path sensors, and capture status before policy-audit rollover. Read
device settings in the existing UI if approved scripts do not expose them;
do not add a new script or change settings as part of the probe. Stop if the
initial detection is missing: an already-high sensor cannot establish a fresh
entry and would exercise a different test. Treat the new walk as corroboration,
not as a replacement for the original incident's retained event record.

## Phases and acceptance gates

| Phase | Status | Completed evidence | Next executable step |
| --- | --- | --- | --- |
| Regression proof | Blocked for model departure; lighting proof complete | The live walk confirms Scene001 leaves public ON. The retained replay fails the OFF assertion with the deployed unbound input and passes with the fixture binding, including the requested five-minute return. Neither establishes the qualified physical departure premise. | Determine whether the accepted departure can be linked to the exact physical episode without relying on the unbound OFF or correlated stair assertion. If the proper contract cannot be reproduced with proved inputs, stop before model edits. |
| Manual OFF configuration | Complete | Direction/settings confirmed; Homelab map adds `manual_off_entity: event.upstairs_bathroom_motion_scene_001`. Actual-map offline replay fails at the OFF press without the binding and passes exactly ON -> OFF -> fresh room motion ON with it; YAML validation and 53 focused tests passed. | Operator loads the map on a Manual-OFF-capable backend. |
| Model departure implementation | Blocked | No proved physical source transfer. | Prove qualified departure and review the proposed specification exception before changing the model. |
| Validation and operational handoff | Blocked | No live mutation or actuation claimed. | After the operator loads the map, use read-only history/status to verify OFF on the paddle, no timer relight, and ON on the next fresh detection. Run the broader gates if Predictive Controls code changes. |

The [retained incident file](../../tests/incidents/test_inc_2026_11_20_0244z_upstairs_bathroom_manual_off_lockout.py)
replays the 25 recorded confirmation-walk inputs with a reduced graph and
configured count 2. At the user's request, a synthetic return begins with
hallway motion two seconds before the five-minute mark from the press. The
test asserts that the entity stays OFF through the hallway event and changes
to ON only on fresh bathroom motion at the five-minute mark. Run
`.venv/bin/pytest -n 0 --no-cov -q tests/incidents/test_inc_2026_11_20_0244z_upstairs_bathroom_manual_off_lockout.py`.
It passes with the fixture binding. Removing only that binding in memory
reproduced `AssertionError: The paddle must clear the light signal` at
`09:43:11.751463Z`. The 54 focused manual-OFF tests and the complete 91-case
incident corpus passed; Ruff passed on the new file. Neither result certifies
the hardware or proves lamp
actuation. For the new model behavior, first prove that an independently
qualified physical departure exists; its expected red is retention of normal
occupancy despite that proof while public OFF is already in force. Prove the
occupancy result via published diagnostics as well as a public recovery
timeline that cannot borrow eligibility from the retired generation. The
lack of a second public OFF is a separate required assertion. A stair
or hallway pulse alone, a failing internal assertion without public
coverage, and a passing manual-OFF-only replay are not model red proof.
Existing local proof:
`.venv/bin/pytest --no-cov -q tests/incidents/test_inc_2026_11_07_1902z_manual_off_prevents_motion_recovery.py`
passed (1 test); it is not evidence that the new incident or departure has
been reproduced. Add inverse cases for count 0/1/2, another person remaining,
a brief turn in the hall, missed or unavailable source, stuck and flapping
sensor, boundary time, delayed/duplicate OFF, and restart.

Final gates: `.venv/bin/pytest --no-cov -q tests -k 'test_inc_'`,
`.venv/bin/pytest -q`, `.venv/bin/ruff check .`, `.venv/bin/mypy`,
`npm run test:frontend`, `npm run check:frontend` if applicable, the
[100-event benchmark](../../README.md#repository-quality-gates), and
`git diff --check`. Compare benchmark results to the existing budgets on the
same host and sample size. Require an independent read-only review before
implementation and at final validation.

Rollout: verify paddle direction/current settings and the expected OFF/ON
classification before enabling any map binding. Operator deploys a compatible
backend before enabling the certified map binding, with pre-change backups of
both and of inference, learning and suppression stores; the agent performs
only approved read-only observation. Verify OFF on the existing entity, no
timer relight, a clean new detection, and the absence of a false release when
someone stays. Rollback disables the changed binding and restores the
matching previous backend, map and compatible store backups without importing
an incompatible snapshot or silently dropping learning. Once completed,
reconcile the governing requirements and Section 19, retain the exact incident
test, and delete this working spec.
