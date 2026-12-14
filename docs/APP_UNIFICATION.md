# Shared applications and the base UI

This is the architecture and completion contract for the resumed RiscRTE app
unification work. The owner task is
[universal resident system UI](https://tasker-workboard.cantikash.chatgpt.site/?task=0f11708f-5e6c-4020-8bd9-af18042d7ce3).
Individual application outcomes remain in their existing Rhizome tasks.

## Ownership

An application supplies its model, controller, semantic views, routes, and
intents once. The loaded presentation services turn those views into the
selected modality. The resident base UI owns system controls independently of
the application. Product composition binds those services to the hardware.

| Layer | Owns | Existing implementation |
| --- | --- | --- |
| Shared application | State, commands, validation, semantic view composition, navigation routes | App scene controllers and `sdk/app/RiscScene*V1.h` |
| Scene session | Copied documents, focus and navigation state, input epochs, pause/resume and teardown | `Services/scene_host`, scene lifecycle contracts |
| Presentation | Native layout, typography, hit targets, raster and modality policy | `Services/scene_profile`, `Services/canvas_host`, `Services/canvas_input` |
| Base UI | Home, global Quick controls, system overlays and foreground lifecycle | `Apps/shared_home.c`, resident Home host and `RiscResidentShellV1` |
| Device services | Display transfers, input devices, clocks, radios, storage and power | Explicit capability providers and product bindings |
| Runtime | Module loading, capability admission, invocation and resource lifetime | Headless RiscRTE runtime |

UI implementations remain loadable app/provider modules. They are not firmware
UI and are not copied into every foreground application. Host ownership must
be present in the actual boot and package configuration; sharing a header or
library in source does not establish that ownership.

## Views, controllers and modality

The application declaration describes what the user can see and do: a value,
list, editor, action, chart, document, or custom canvas. It does not select a
Watch, X4, display resolution, color backend, or physical input device. The
same logical action reaches the same controller in every supported modality.

The presenter uses the admitted display/input capabilities and loaded policy
to choose native layout, focus traversal, gestures, pagination, typography,
color/monochrome rendering, and refresh cadence. Different dimensions require
reflow; they do not justify scaling a completed low-resolution application
frame. E-paper transfer policy belongs to the display provider. Touch, buttons,
and crown input must converge on the same semantic intents where supported.

Home has two existing semantic views, faces and overview. A shared front
controller chooses them through `ui.home-presentation` and saved `home_view`.
Both are included in the canonical Home ELF built by
`scripts/build_shared_home.py`. Its interface accepts no product, device, or
display-resolution selector. Distinct views are retained because they expose
existing behavior; they are not separate per-device applications.

The architectural inspiration is the separation between a scene description,
its renderer, and its lifecycle. Apple's
[SceneKit scene graph](https://developer.apple.com/documentation/scenekit/organizing-a-scene-with-nodes)
and [UIKit scene lifecycle](https://developer.apple.com/documentation/uikit/scenes)
illustrate those different responsibilities. RiscRTE uses its own capability
contracts and does not depend on Apple's frameworks.

Custom canvas applications keep their existing specialized rendering. They
still use capability-backed surfaces, input, lifecycle, and the base UI; moving
them onto generic form widgets is not a prerequisite for unification.

## System controls and foreground lifetime

The resident host owns the Quick controls model, presentation, subscriptions,
and system actions. Foregrounds contain the small resident/scene client bridge,
not the Quick renderer, assets, radio controls, or an independent sleep loop.
Opening controls does not restart the application or discard its editor/model.

The foreground reaches a settled checkpoint, relinquishes its presentation and
input ownership, and requests the host. The host presents controls and completes
its system work. On return the foreground resumes the same logical scene and
model, with inherited input neutralized and any changed settings applied.

The current presentation strategies differ deliberately:

- The paper resident adapter preserves/restores a completed display snapshot.
- The native RGB host closes or pauses the scene and returns `REDRAW` so the
  scene provider reconstructs the foreground at its current geometry.

These strategies must have the same user-visible state and action semantics.
RGB display providers without the snapshot suffix must not be assigned the
paper host merely by changing build flags. A failed admission/snapshot leaves
foreground ownership intact. An uncertain cleanup or retained invocation stops
all subsequent provider, input, and rendering calls.

## Product composition and evidence

Each product selects exactly one resident host, explicit foreground client
roles, presentation providers, and the required capability bindings. Apps are
identified by their installed manifest and stable executable route. Existing
IDs, private namespaces, content, grants, and saved state remain preserved
through a successor composition.

`compose_shared_app_cohort.py` composes independently qualified app deltas
against the same baseline. Resident ownership is merged by executable identity:
converting two different legacy applications to foreground clients preserves
both conversions. Installed list order is retained; a reorder is not an
application ownership change. Competing roles for one executable, incompatible deletion,
multiple hosts, or malformed policy are refused. This does not infer authority
or replace final Runtime/ELF/provider admission.

The complete product gate must inspect the actual installed executable bytes,
not just a build flag or a manifest claim. In particular it checks resident role
descriptors, host/client ownership, installed-route coverage, providers, and the
absence of Quick implementation code in clients. A stripped symbol table is
not proof that code is absent: retained pre-compaction symbol evidence must be
bound to the exact delivered executable.

For every app claimed unified, the complete canonical ELF must be identical
across the participating products of the same instruction architecture.
Product-specific drivers, provider policies and physical storage envelopes may
differ. Hashes of canonical executable bytes and of stored envelopes are
recorded separately.

Explicit legacy exceptions remain visible. A product that still unloads the
base UI for a legacy app has not completed universal base UI ownership, even
if its converted foreground cohort passes. Exception lists cannot silently
grow to make a failing product pass.

## What completion requires

1. Each catalog app has one canonical controller/view implementation and a
   complete feature-preservation record. No device/backend branches remain in
   that application's logic. Missing optional hardware is represented honestly.
2. The current product source selects those exact app bytes and compatible
   loaded scene/canvas/presentation providers. Archived or open-PR source alone
   is not active product integration.
3. Every adopted foreground calls the resident base UI. Its executable contains
   no compiled Quick implementation. The system UI survives scene changes and
   recoverable app failures with one active owner.
4. Host/client tests cover repeated controls entry/exit, editor/model retention,
   stale input and callbacks, focus, navigation, sleep/wake handoff, refused
   launch, partial presentation, and retained cleanup.
5. Equivalent semantic scenarios run against the supported color, monochrome,
   geometry and input profiles. Same state transitions and actions are checked
   independently of screenshot differences.
6. Complete product inventory, required/optional bindings, executable admission,
   memory/capacity and installation are checked on the actual candidate.
7. Source tests, native target builds, emulator results, publication, installation
   and physical acceptance are recorded separately. An unexecuted stage remains
   unexecuted; a passing source suite does not complete device qualification.

## Integration state at resumption

On December 13, 2026 (America/Boise), the existing System-Apps PR255 source
`8980029779021aa0acde4a2113b212389204a3c0` was reconciled with main
`cb521316d48dc9d1dcc3a9911e43436c8bc8f206`. Their changes since their common
ancestor do not overlap; the merge preserves both source histories. The owning
PR remains the integration location rather than a new stacked migration.

This restores the existing shared Home, scene/canvas services, content routes,
and composition tools to current source. It does not by itself migrate the
remaining installed app catalog. T-Watch's current successor changes only Home
and cohort metadata; Waveshare still retains substantial shared-native work as
archives; X4 has a resident cohort with disclosed legacy exceptions. Product
activation must use current complete inventories and the gates above.

The shared Home builder now selects the canonical System Quick action, render,
and session sources for both views. It records the actual selected source hashes
and verifies both compilation receipts before the final link. The ordinary
frozen Watch builds retain their own pinned recipe and are unchanged by that
shared-only selection.

One internal implementation debt remains explicit: the complete Home contains
two namespaced compiled Quick adapters and per-view state, with the same common
sources compiled under each view's existing feature flags. They live in the
single base UI artifact. This is common source ownership, not a claim that the
two internal adapters or compiled machine-code copies have already become one.

## Current measured adoption work

The [catalog checkpoint](shared-home/unification-20261213/catalog-knowledge-20261214.json)
records the published Calculator selection, exact Lists source reconstruction,
and current resident-only Waterfall component. Its frozen observations remain
separate from the later qualifications below.

The [resident canvas correction](shared-home/RESIDENT_CANVAS_OWNERSHIP.md)
now gives Home and foregrounds separate logical sessions with one active physical
display/input owner. Quiescence preserves each view while relinquishing physical
ownership. Sleep preparation reserves that ownership for one session, stale
completion cannot release another reservation, and an uncertain lower-provider
outcome prevents further shared I/O. The exact former production source fails
the new handoff regression before the correction. The corrected source passes
38 normal/sanitized provider programs and ten actual Runtime/production overview
Home scenarios. Physical endpoints are controlled doubles.

The [combined qualification](shared-home/resident-canvas-20261214/qualification.json)
records two identical Home 1.0.1 target builds, ten provider repeat builds, twelve
original/compact Runtime ELF admission sets, and independent review. Its combined
historical selection uses the new Home/raster/input with Contexts, Files, Lists,
Calculator and Stopwatch. Watch/Wave structural checks pass while preserving
their 20/21 explicit legacy apps. The full assembler still refuses missing X4
Settings original evidence before creating delivery output. The production Home
test uses an actual foreground canvas client. The separate actual Waterfall
application-to-Home cycle remains an unqualified boundary.

[Stopwatch selection](shared-home/STOPWATCH_RESIDENT_SELECTION.md) reuses the
unchanged shared controller and semantic view. Every participating route selects
the same full 16,956-byte executable. The preservation-only storage contract
requires exactly the existing key-value namespace permissions, preserving the
separate 20-byte raw-clock and UTC records. Thirty selection regressions and
fixed historical-record cases cover namespace additions/removals, malformed
records, ambiguous writes and handoff fencing. The owning actual Runtime/scene
tests cover paper, Watch and AMOLED; these are host executions, not target
instruction or device tests.

The [joined Home/Stopwatch integration](shared-home/STOPWATCH_HOME_INTEGRATION.md)
now executes the actual Runtime, unchanged Stopwatch and Scene, production
overview Home at 480x800 MONO1, and native-faces Home at 240x240 and 466x466
RGB565. All three profiles pass normally and with ASan/UBSan, including an
independent replay. A physical top swipe opens the base Controls; Back dismisses
it into the same running model/navigation, and a later Home event exits the
foreground. Exactly one intended saved-state write occurs, with the separate raw
record unchanged. The fixture uses deterministic physical endpoints and focused
Home startup, so full boot, optional service paths and physical sleep/wake remain
separate. The native target binaries and product selection are unchanged.

[Hosted qualification at e8eaa4cc](shared-home/hosted-e8eaa4cc-20261214/README.md)
independently passes the provider suite, 166 source contracts, Stopwatch's
existing-state Runtime cases, repeated native Home and ten production
Home/Runtime cases. Its default product assembly still fails explicit Watch
resident-shell policy before later original checks. The later joined
Home/Stopwatch fixture is not retroactively attributed to that hosted run.

The [fourteen-original custody record](shared-home/unification-20261213/x4-originals-14/README.md),
[Timecard/Buttons addendum](shared-home/unification-20261213/x4-originals-timecard-buttons/README.md),
and [Firmware Update/App Store addendum](shared-home/unification-20261213/x4-originals-updaters/README.md)
bind retained full symbols to eighteen unchanged X4 application images. Root
independently checked the selected files, original relationship, resident roles
and Quick ownership. The two updater rebuilds reproduce their entire selected
files exactly; their original public source and SDK blobs were also independently
verified. The separate [Reader addendum](shared-home/unification-20261213/x4-originals-reader/README.md)
supplies a nineteenth qualified symbol input. Its public-source reconstruction
passes the unchanged loaded-image and ownership checks; every section except
nonallocated `.xt.prop` is identical, including the full symbol table. The 1,310
differing metadata bytes remain intact, so this is not a claim of whole-file
historical reproduction. Independent root review verifies all 5,703 source blobs
and nineteen indexed records. The selected Reader image is unchanged.
Settings and Battery still lack required original evidence. The most recent
complete assembler execution refused Settings before output creation; Reader's
separate custody addendum does not claim a new complete-product execution.

## Reproducible source checks

The `App unification contracts` workflow runs independent migration composition,
complete overlay preservation, actual ELF ownership, and shared Quick source
selection checks without relying on old product build archives. The complete
Home workflow runs the same new checks before its target build.

```sh
python3 -m pip install pyelftools==0.32
python3 scripts/test_shared_app_cohort.py
python3 scripts/test_shared_home_cohort.py
python3 scripts/test_resident_ui_cohort.py
python3 scripts/test_home_resident_adoption.py
python3 scripts/test_shared_home_quick_sources.py
python3 scripts/test_recover_delivered_app_cohort.py
python3 scripts/test_recover_home_dependency_inputs.py
```

These checks compile real host ELF fixtures and exercise the actual shared-view
materialization path. They are source/host tests, not emulator or device tests.
The [reconciliation baseline](shared-home/unification-20261213/baseline/source-reconciliation-validation.json)
records the separately tested merge tree, dependency identity, commands and
retained logs for the existing scene/input/Home/canvas suites. Subsequent changes
have their own test receipts; they do not inherit that earlier source identity.

The [current host regression receipt](shared-home/unification-20261213/current/regression-results.json)
records 123 passing cases, including exact retained-input recovery. The
[native Home receipt](shared-home/unification-20261213/current/native-home-qualification.json)
records two complete Xtensa builds with identical 1,003,928-byte output, and
the [native provider receipt](shared-home/unification-20261213/current/native-provider-qualification.json)
records ten provider packages and exact-repeat checks. Those native builds use
the source tree at the canonical Quick source change, before the later
composition and recovery tooling changes. They do not claim current catalog
adoption, emulator execution, installation or physical acceptance.

## Recovering qualification inputs

Seven original Actions artifact URLs used by the existing pipeline return HTTP
404. The successful owning System workflow retained exact copies of the
delivered cohort, X4 bridge providers and native firmware/upgrade inputs.
Recovery verifies the enclosing artifact/run identity, whole-archive hash,
member inventory and every retained payload hash against committed locks. It
also checks the original owning source locks and qualification records. No
application or provider bytes are regenerated or silently substituted.

The native recovery keeps its old CI receipt as `historical-owning-ci.json`.
The current workflow separately rereads the owning runs and jobs to produce
`owning-ci.json`. Historical success does not qualify the current source.
Metadata and recovery receipts travel with the resulting composition evidence.

The retained Actions inputs expire on February 27, 2027. This repairs the
currently broken input path, but durable preservation remains required. The
published Home release does not contain the complete pre-Home cohort or all
original qualification inputs. The exact
[release coverage audit](shared-home/unification-20261213/current/published-dependency-coverage.json)
found all 20 bridge members and 39 of 41 native members; the two omitted native
checksum files and the complete delivered cohort still require preservation.
Large standalone release assets were compared by published digest/size; the
provenance and qualification archive members were downloaded and verified. It must not be treated as an interchangeable
baseline. The recovered Watch/Waveshare resident-policy and original-ELF gaps
remain explicit in the [composition qualification record](shared-home/unification-20261213/RESIDENT_COMPOSITION.md).

## Current joined source and app increments

The current System integration at
[`b1ea58592cbf6730538fec052f50785e5bd5cce4`](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/commit/b1ea58592cbf6730538fec052f50785e5bd5cce4)
has the exact tree of local merge `6fb0f63944541b0c744de21de1c54b81042d0bbf`.
It preserves the original App Store branch as a merge parent. The
[App Store 1.7.2 qualification](apps/app-store-shared-qualification-1.7.2.json)
records the shared Context/BLE controller, common Firmware Update background
adapter, resident settings effects, bounded cleanup and stable catalog launches.
Its [current hosted qualification](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/actions/runs/49230979328)
passes, including the repeated 86,992-byte native ELF. Its native and host
Runtime results do not establish complete parity with the later private 1.7.1
source, which remains inaccessible through the owning controller.

The [joined current-source record](shared-home/unification-20261213/joined-current/index.json)
retains a fresh build of Home twice, ten provider repeat builds, source pins,
commands and logs. Both Home builds are 1,003,928 bytes and hash to
`caff6c3cfde080baaeadfc9e8d13b1ef8e3eff7dc4c49a19f01aaf235494e145`.
Twenty package families join successfully, provider metadata compaction
preserves the loader contract, and plan preparation succeeds. The actual
assembler then fails with `watch: missing explicit resident_shell boot policy`.
It writes no admitted product assembly; later lane checks are not counted as
executed. A separate fresh readback verifies all nine historical owning CI
runs and 26 jobs at their exact locked revisions. Those historical successes
do not change the current admission failure.

The [123-case source-contract workflow](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/actions/runs/49230979423)
passes at that published integration head. Utilities
[PR126](https://github.com/michaelrolphone-cmyk/RiscRTE-Utilities/pull/126)
contains the independently qualified resident Viewer: 672 normal/sanitized
cases over seven geometries, repeated 65,924-byte native output, retained model
and camera state, and no Quick implementation in the foreground. Its ordinary
legacy build remains unchanged. Exact historical input retrieval has also
been repaired without replacing the original products. Product capacity and
native firmware compatibility remain distinct admission requirements.

These are implemented and published source increments, not a completed catalog
migration. Existing Watch/Wave descriptor-less applications, product boot
policy, original ELF custody, later private-source reconciliation, installed
lifecycle and hardware checks remain explicit work.

## Explicit first resident adoption and repaired Files qualification

The [first-adoption implementation](shared-home/RESIDENT_FIRST_ADOPTION.md)
now qualifies an explicit resident policy for the exact retained Watch and
Waveshare inventories. It preserves their 22 and 23 legacy applications and
selects only the already converted Contexts, Files and Lists foregrounds.
The normal generator output is unchanged. The opt-in plan passes the actual
Watch/Waveshare ownership gate with reviewed original-ELF custody; the complete
three-product assembler then refuses X4 Springboard's missing original-symbol
evidence and writes no product output.

The [first-adoption evidence index](shared-home/unification-20261213/first-adoption/index.json)
retains the exact plan, partial qualification, commands, failed full-assembly
log, original custody, bounded RGB Runtime results and independent review.
The 13 new regression cases join the source-contract and complete Home CI
workflows. All 101 focused ownership/composition/adoption cases passed locally.
The policy is a historical software qualification, not current device version
selection or a completed migration of the remaining catalog.

The separate [Files workflow at `efb76696`](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/actions/runs/49235375540)
now passes, including exact recovery of all six original product inputs, native
repeat builds and its complete three-product admission. The
[App Store qualification](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/actions/runs/49235375679)
and [123-case source contracts](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/actions/runs/49235375132)
also pass at that published head. Files' successful product composition is
separate from the complete shared Home assembly still awaiting X4 originals.
