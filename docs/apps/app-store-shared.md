# Shared App Store scene and Context integration

## Source reconciliation on 2026-12-13

The App Store scene source from
[`8a52d47dbc634bc0bf112a46872e12670a15767c`](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/commit/8a52d47dbc634bc0bf112a46872e12670a15767c)
is preserved by an ancestry merge into the shared Home/application integration.
The original branch is `work/shared-app-store-core-20261031`. Its Contexts and
Files interface gap is now addressed in source using the later published
Files background controller and resident settings-effects protocol. This work
belongs to the existing shared application integration, PR 255; it does not
create a competing App Store implementation or a new product release.

The earlier task's draft-PR audience blocker is historical. It does not describe
the current source state or a missing technical dependency. The owning task is
`782562f6-2dc7-424b-8474-01d2fc489672`; this reconciliation preserves that task's
history rather than replacing it with a new estimate.

This is a source and candidate qualification result. Complete current product
admission still needs the real boot inventories, grants, provider bindings,
resident policies and original-symbol evidence for every converted application.
The recovered historical Watch/Wave inventories do not have resident policies.
No historical application has been relabeled to make that gap disappear.

## Candidate version and later private source

The successor manifest is **1.7.2**. The initial reconciliation retained the
older branch's 1.7.0 while proving the code. That package identity is now
superseded; its exact qualification remains in
`app-store-shared-qualification.json` without rewriting the prior receipt.
`app-store-shared-qualification-1.7.2.json` records the current candidate.

The packaging task `e566941b-146b-4c94-b38e-d861c817fcb4` records a later private
App Store 1.7.1 candidate, reported as 117,012 bytes with SHA256 prefix
`99b8d873`, seal prefix `f6691aa5`, and later projection/receipt prefixes
`4239ff8b` / `fa02f7c5`. Only prefixes are present in that record. The owning
session's explicit-controller discovery returned HTTP 503
`authority_socket/not_connected`; a heartbeat did not establish source access.
No complete hashes, source equivalence or feature parity with that candidate are
inferred. Comparison against that later source remains required before claiming
complete preservation and product adoption.

The current repository's allocated-version guidance, live named App Store
refs/tags, repository docs/builders and exact GitHub issue/PR searches exposed no
1.7.2 reservation. `app-store-version-reservation-20261213.json` records that
bounded check, the known private identity and the successor decision. No release,
product manifest or historical receipt is silently replaced.

## Shared ownership

| Concern | Implementation and owner |
| --- | --- |
| Catalog, installed/staged actions, update custody | `Apps/app_store_controller.h` and `Apps/app_store_inventory.c`; one App Store model/controller |
| App Store semantic view | `Apps/app_store_presenter.inc`; the same scene document source for every modality |
| Pixels, layout and input | Loaded `ui.scene` and presentation-profile providers |
| Context audio/RF, fingerprints, rules, automatic preferences and BLE | Published Utilities `files_background.h`, used by the shared semantic adapter |
| Shared foreground background adapter | `Apps/shared_scene_background.inc`, included by the App Store and Firmware Update frontends |
| Applied settings effects | `Apps/files_scene_effects.h`; QUERY/APPLY/RESULT/PROGRESS calls to the resident host |
| Quick Controls and idle policy | Resident base UI; App Store contains the foreground descriptor and client protocol, without Quick rendering code |
| Context message | Root-owned copy, presented through the semantic scene; dismissal consumes the input |
| Context launch, including Files | A copied route from a stable, available `app.catalog` entry; all App Store/background/scene custody closes before `request_launch` |

The shared adapter's `SCENE_BACKGROUND(name)` macro selects exported C function
names only. It does not select a product, display size, modality, view variant,
or background policy. The Firmware Update adapter retains the same algorithm
and callbacks after extraction; its unsafe-boundary regression runs in the
App Store workflow as well as its owning workflow.

The original read-only Battery/BLE adapter remains as a focused compatibility
fixture. The integrated App Store root uses the canonical Files Context/BLE
controller, so it does not run a second foreground broadcaster.

## Preserved application behavior and custody

Default **Check** still uses the release-bank catalog. Discovering an optional
package-feed suffix does not silently switch sources. Installed/staged selection
continues to bind the catalog generation, id, version and complete route.
Storage volume ownership begins only for a confirmed mutation. Staged package
descriptors do not become executable launch authority.

Wi-Fi policy and saved credentials retain namespace 1 and 6 encodings. A Check
or install starts the connection explicitly, with the existing 30-second bound.
An already active foreign Wi-Fi owner is not disconnected. App Store does not
write saved credentials.

The root discovers update custody before acquiring Contexts. It defers background
initialization, including fingerprint/rule reads, until that custody is safe. A copied state
predicate excludes connection, owned radio, active release-bank work, inventory
mutation/drain, uncertain cleanup and restart custody. The shared adapter makes
no provider calls in those states; it requires a previously confirmed pause.
Normal idle turns preserve Context capture rather than repeatedly stepping an
idle update service and interrupting capture. Input cancellation is still consumed
before VERIFYING can advance to READY. Radio cleanup precedes activation, and
uncertain activation requires restart.

A settled background turn may queue a copied message, authorized launch, or
settings effect. A message is published and dismissed before its accompanying
effect takes scene custody. A queued launch cannot authorize another action from
the old document. Effects settle the scene and background before contacting the
resident host; a pending effect advances PROGRESS without replaying APPLY.
Malformed resident output or failed capture retains the invocation before any
later provider call. Runtime applies its native exit barrier even to inhibited
POLL, so the root skips that checkpoint while capture or foreground update/network
custody is live and latches input activity locally. Shutdown settles the update
domain before closing the background; bounded unresolved cleanup retains custody. Missing host effect support leaves the effect pending and
shows that the host service is unavailable.

Local-hour observations use the installed `time.civil` provider's policy.
App Store contains no hard-coded time zone. The shared Context controller retains
its published fingerprint/rule persistence and claim/write/result ordering.
Additional capability declarations remain optional; they do not grant themselves
in a product's boot policy.

## Exact source dependencies

- Runtime: `13eca114cb58469cf6004fafc3da84fbd9d29beb`.
- Utilities Context/background integration:
  `e817612532beb613376d69a502cd1e11b94ac8c4`, already selected by the current
  Firmware Update scene workflow.
- The original Battery/BLE inputs still match the published
  `bf1117910f6d0f0e9fd48bc2a28bc03b1f8ad61e` Git blobs.
- `test/app_store_background/source-origin.json` and
  `context-source-origin.json` pin the imported include bytes. Staging rejects
  a changed input and records the resolved SDK header origins. Runtime's
  canonical SDK headers take precedence over repository-local copies.

No frozen Home, Files, or product replay receipt is changed by this integration.
The new source builds separately from those historical evidence packages.

## Qualification and limits

The workflow runs the controller/presenter (57), inventory (43), original BLE
adapter (18), existing production main loop (11), and new Context root scenarios
(18) in normal and ASan/UBSan modes. The Context root fixture compiles the actual
App Store root, shared background adapter, canonical Files controller and settings
controller. It checks capture continuity, copied modal state, dismissal, stable
Files launch authority, stale/unavailable route rejection, safe update exclusion,
settings completion, pending progress without a second APPLY, missing host support,
retained capture failure, simultaneous message/effect sequencing and malformed
resident replies, initial status/open failures, bounded permanent cleanup failure,
and checkpoint suppression during capture, Wi-Fi cleanup and active downloads.

Context, catalog, storage and resident service endpoints in those focused tests
are deterministic. Injected pending settings bits represent a preference already
committed by the controller. The separate canonical Utilities suite checks the
persistence/workflow ordering, including its 67 custody/UTC/capture cases, semantic
automatic-setting scenarios and 15 civil-time cases. The Firmware Update adapter's
normal and sanitized regression verifies that the shared extraction preserves its
pause and zero-I/O behavior across unsafe ownership states.

The actual Runtime test loads one host-native App Store ELF and the published
scene presenter at 800×480 MONO1, 240×240 RGB, and 410×502 RGB. Both demand and
demand-retained activation run cancel, begin/cancel, and absent-UI cases: 18 cases
per mode. This exercises real Runtime/app/scene composition with doubled
update/Wi-Fi/physical endpoints. Contexts and installed inventory remain absent in
that matrix; their focused suites are narrower evidence. Host-native execution
is not Xtensa instruction execution or a current product admission result.

The target recipe builds one Xtensa ELF twice, checks byte identity, validates it
with the selected Runtime's structural ELF validator, and copies the same bytes
to Watch, Wave and X4 selections. It inspects the real exported resident descriptor
(role 2) and retains the unmodified original link output at
`debug/app_store.elf`. The resident gate checks that original symbol table for
compiled Quick implementation. `resident-ui.json` supplies an explicit
SHA256-bound symbol-evidence mapping for later composition; it does not synthesize
product policy. `receipt.json` records source revisions, dirty-state disclosure,
compiled input hashes, original ownership evidence and each selection hash.

## Reproduce

Use the exact Runtime and Utilities revisions above. The existing App Store
target recipe uses the explicit ESP32-S3 GCC 8.4.0 package selected in its workflow;
`NATIVE_APP_CC` selects that compiler when it is not already on the configured
path. The resident-symbol check needs `pyelftools==0.32`.

```sh
python3 scripts/test_app_store_contexts.py \
  --runtime ../RiscRTE --utilities ../RiscRTE-Utilities \
  --output evidence/app-store-contexts
python3 scripts/test_app_store_contexts.py \
  --runtime ../RiscRTE --utilities ../RiscRTE-Utilities \
  --output evidence/app-store-contexts-sanitized --sanitize
python3 scripts/test_ota_update_scene_background.py \
  --runtime ../RiscRTE --utilities ../RiscRTE-Utilities \
  --output evidence/shared-background
python3 scripts/test_app_store_runtime.py \
  --runtime ../RiscRTE --utilities ../RiscRTE-Utilities \
  --output evidence/app-store-runtime
python3 scripts/build_app_store_scene.py \
  --runtime ../RiscRTE --utilities ../RiscRTE-Utilities \
  --output evidence/app-store-target
```

The complete normal/sanitized command sequence is in
`.github/workflows/app-store-scene.yml`. Current local result identities and
portable replay paths for the successor are recorded in
`app-store-shared-qualification-1.7.2.json`.

## Earlier evidence retained in history

The original October 31 app-local candidate was 43,832 bytes with SHA256
`4ee320b80ade15e8b17242f20a864bb34a895f3be403a2abc82597d247190025`.
It did not acquire Contexts or consume the then-unpublished Files effects
interfaces. Those limitations describe that earlier source, not the integrated
root above. Its existing `update_portable.inc` and Firmware Update consumers were
preserved. The unrelated legacy installed test's prior unused-variable `-Werror`
is not counted as a passing regression here.
