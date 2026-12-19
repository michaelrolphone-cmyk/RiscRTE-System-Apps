# Resident Home and foreground canvas ownership

The shared canvas provider preserves one logical view per resident invocation
while allowing only one view to own physical presentation and input. Home and a
foreground app can therefore use the same `ui.canvas.raster@1` and
`ui.canvas-input@1` instances, suspend at a checked boundary, and resume their
existing sessions after Controls. Quick Controls remain in the resident Home
host. The provider contains no app controller or Quick implementation.

## Reproduced boundary

The historical post-Calculator candidate selects one raster provider and one
input companion, both at software instance zero, for Home. The new resident
Waterfall component requires that same capability pair. The separate historical
`viewer-canvas` provider exports `ui.canvas`, which is a different capability;
its presence does not give a raster foreground a second provider.

| Historical lane | Raster display binding | Companion input bindings |
| --- | --- | --- |
| Watch | `display.output@1`, instance 5 | `input.touch.raw@1`, instance 6 |
| Wave | `display.output@1`, instance 5 | `input.touch.raw@1`, instance 6 |
| X4 | `display.output@1`, instance 3 | touch instance 4 and navigation instance 6 |

At System `0f537a5fc407e47dbf0f5b5fb6f32fb8fe2c3ba6`, canvas stored a
single session. Quiescing it released physical input but retained its logical
identity; a second `open` still returned BUSY. The overview adapter also kept its
physical view active when launching a foreground. A fixture with the actual
Runtime `712ecc3f894dba99d9c9638941778a82f5856b97`, ProviderGraph, production
Home overview adapter, and production canvas providers reproduced the failure
at the foreground's canvas open. A separate Power review reproduced inactive
Home attempting input preparation while a child still owned the provider.

These are software composition observations about pinned historical inputs.
They do not select a current device firmware version or authorize installation.

## Lifecycle contract

`Services/canvas_host/canvas_sessions.h` wraps the existing renderer and
presentation extension. It assigns stable session identities and keeps each
view's geometry, orientation, lease and receipt bookkeeping separate. Closed
slots can be reused, but the session identifier is never reused during that
provider lifetime. Old callbacks therefore cannot reopen a different view.

A competing open, resume, or input bind returns BUSY until every other live
view is quiesced, has no outstanding lease or seeded frame, has released its
physical input subscription/navigation claim, and has no unsettled presentation
receipt. Quiescing does not discard any of those resources. A caller must finish
or cancel its own frame and drain presentation before transferring ownership.
The ordinary canvas API and its application-facing table size remain unchanged.

The input companion holds session-scoped logical bindings. This supports both
existing client styles: a foreground may explicitly deactivate its binding
after quiescing, while native Home can retain its binding for a later resume.
Only the canvas arbiter acquires physical input. Closing a canvas with a live
companion binding is BUSY until that binding has been deactivated.

An uncertain result or loss of Runtime authority seals the whole registry.
No other session may open, resume, present, or clear this state by closing.
Retained allocations and lower-provider resources stay owned; they are not
freed after an unconfirmed cleanup. Slots are reclaimed only at a clean provider
stop. Allocation uses the existing `malloc`/`free` import contract.

### Power reservation

The provider-to-provider `risc_canvas_binding_v1` has an optional appended
`reserve_sleep`/`finish_sleep` suffix. The existing binding prefix remains valid
for ordinary activation; a companion paired with that old prefix reports sleep
as unsupported before any physical power call.

Reservation first checks that no other view owns the provider, then drains and
quiesces the requesting session. Every prepare/resume retry validates the same
reservation. The reservation excludes other opens/resumes and direct input
rebinds. The input companion restores its saved canonical input dependencies
through a controlled rebind only after physical resume succeeds. A known BUSY
or UNAVAILABLE result retains the reservation for retry. An unknown or RETAINED
result seals both companion and canvas, using local state without further lower
I/O. A stale or zero session cannot seal or release another session's reservation.

This is checked provider ownership, not physical sleep qualification. The host
tests use deterministic touch power callbacks; actual device sleep remains a
separate hardware acceptance step.

## Home integration

The overview adapter now quiesces its view after closing its local input facade
for a launch, after a settled loading frame, and after each clean modal/policy
return. It resumes before taking the completed foreground image for Controls.
Refused snapshots release ownership before returning BUSY. Pure POLL callbacks
leave an already-quiesced Home untouched, preserving the foreground's input
continuity. No provider call is made after an uncertain resident callback result.

The frozen native faces controller already pauses and wakes its canvas while
retaining its logical companion binding. The new provider supports that
contract without rewriting the frozen Watch recipe. RGB565 and MONO1 provider
ownership are tested; the production Home Runtime fixture uses the overview
MONO1 path. It does not claim native-faces RGB handoff or target instruction
execution on hardware.

Changed native identities are Home `1.0.1`, canvas host/raster `0.4.1`, and
canvas input `0.1.1`. The Home builder reads its version from the manifest.
Product composition must use packages built from the same current System
source as Home. Retained `0.4.0`/`0.1.0` provider receipts cannot qualify this
correction. No application role, grant, route, or legacy exception is silently
changed by the provider implementation.

## Repeatable qualification

`scripts/test_canvas_provider.py` compiles the actual provider and companion
with deterministic lower capabilities. Its 38 normal/sanitized executions
include the previous provider suite, RGB565/MONO1 session isolation, pending
receipt and lease refusal, stale identity rejection, logical binding retention,
single physical input ownership, and eight power scenarios. The power cases
cover conflicting owners, navigation-only input, known retries, old binding
prefixes, stale reservation calls, Runtime authority loss, and uncertain physical
prepare/resume. The retained cases assert no later lower-provider I/O.

`scripts/test_resident_canvas_runtime.py` builds the actual selected Runtime,
ProviderGraph, canvas, input companion, production Home overview adapter and
Quick implementation as host-loadable modules. A small canvas foreground keeps
its session and model across the handoff. Display, navigation and alarm are
deterministic physical fixtures. Each normal/sanitized run executes:

1. Home → foreground → Controls → the same foreground session/model → Home.
2. A refused Controls snapshot returning BUSY with the foreground image intact.
3. Unknown snapshot custody retaining both invocations with no later lower I/O.
4. An owned lease and pending presentation that must drain before handoff.
5. Home during Controls causing a clean foreground EXIT and Home resume.

The actual Runtime exit-safety callback is enabled. After a clean Controls
return, a foreground POLL and another frame verify that Home has not stolen its
input or presentation ownership. The runner records commands, logs, compiled
dependency hashes, Runtime/System commits, dirty-source state and binary hashes.
Intentional retained resources are left owned; sanitizer runs disable leak
reporting for those terminal fixtures.

From a checkout with the existing complete Home SDK staged:

```sh
python3 scripts/test_canvas_provider.py --output evidence/provider
python3 scripts/test_resident_canvas_runtime.py \
  --runtime /path/to/Runtime-712ecc3 \
  --display-sdk /path/to/home/overview-stage/paper-sdk/include \
  --output evidence/resident-normal
python3 scripts/test_resident_canvas_runtime.py \
  --runtime /path/to/Runtime-712ecc3 \
  --display-sdk /path/to/home/overview-stage/paper-sdk/include \
  --output evidence/resident-sanitized --sanitize
```

The Canvas provider workflow runs the provider/reservation suite alongside its
existing ordinary Runtime and native build checks. The Complete shared Home
workflow checks out Runtime `712ecc3f894dba99d9c9638941778a82f5856b97`
separately from the frozen native owning recipe and runs both real Home handoff
modes against the SDK staged by that recipe. Both workflows include the registry,
companion, Home lifecycle, SDK and fixture sources in their path filters and
retain the generated receipts. Native Home and dependency builds remain exact
repeat checks with original ELF metadata retained by the owning builders.

Component tests do not establish complete product admission. The full resident
inventory, original-symbol provenance, Runtime admission, fixed-store capacity,
and an explicit candidate selection still govern adoption. Hardware is untested.

## Recorded qualification, 14 December 2026 UTC

The [qualification receipt](resident-canvas-20261214/qualification.json) binds
the production correction, native builds and real Runtime tests to clean source
`dee5b48411dd296a6fd7a108224f4d85d32cc7a5`. The
[independent review](resident-canvas-20261214/independent-review.json) accepts
that exact source and identifies the small checked allocation substitutions
after its own 38 provider and five Runtime executions. The final owner runs
include all 38 provider executions and ten real Runtime/Home scenarios from the
committed source. The
[baseline reproduction](resident-canvas-20261214/baseline-reproduction.json)
uses the same final fixture with every tracked production file unchanged at
`0f537a5f`; foreground canvas open fails as expected.

| Native identity | Compact bytes | SHA-256 |
| --- | ---: | --- |
| Home 1.0.1 | 1,003,928 | `f31d8d8ccf973b3be579fffa3da901ded9a31394a4026373357f5e940ea7683b` |
| Canvas raster 0.4.1 | 20,084 | `7639d07d37c4972238c54fc07877dc771d2538502dda4dcf8ac9f0e3dc734327` |
| Canvas input 0.1.1 | 4,852 | `d2432a737e2289f016c9ea8b23da827122602c6a5aa03b9019c4d8fdbd74359a` |

[Native artifact identities](resident-canvas-20261214/native-artifacts.json)
retain the original Home and provider images, both repeated Home outputs, all
ten repeated dependency packages and their manifests. The input, touch-only and
navigation-only packages use the same ELF. Twelve
[selected Runtime admission sets](resident-canvas-20261214/native-admission.json)
check the actual compact/original Home, raster and input images normally and
with sanitizers, including missing-import, unsafe-state and corrupt-header
refusals. These are static loader/import checks; target instructions are not
executed.

The [combined plan](resident-canvas-20261214/combined-plan.json) is generated
with the reviewed combined tool source
`ca6ba36ed6c054a90264c34edc1d60fc374e94c5`. It preserves the completed
Calculator/Stopwatch selections and 23 explicit original mappings, including
the 18 recovered additions, while selecting the new Home and providers.
[Preservation checks](resident-canvas-20261214/combined-selection.json) verify
that only six internal files per lane differ from the prior Stopwatch candidate:
Home ELF/manifest, raster ELF/manifest, and input ELF/manifest. Boot bytes, app
roles, grants, storage namespaces, routes, every SD byte and all other files are
unchanged.

The [partial structural check](resident-canvas-20261214/partial-composition.json)
passes Watch and Wave with identical Home and all five declared shared
foregrounds: Files, Lists, Contexts, Calculator and Stopwatch. Their explicit
legacy counts remain 20 and 21; `all_applications_resident` is false. The
[unchanged complete assembler](resident-canvas-20261214/complete-assembly.json)
stops at missing original-symbol evidence for X4 Settings and creates no
delivery. X4, full product admission, physical behavior and current-device
installation remain unqualified. Actual Home integration with the complete
Stopwatch and Waterfall controllers is tracked separately from this provider
and synthetic-foreground boundary proof.
