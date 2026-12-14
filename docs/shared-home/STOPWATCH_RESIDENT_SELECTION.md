# Shared Stopwatch selection with existing storage

This increment selects the existing public Stopwatch 0.2.0 scene application
through the reviewed per-application update mechanism. Its controller, semantic
document and two record codecs are unchanged. The application requests
`ui.scene`; the selected base UI owns rendering, input and resident controls.
The foreground ELF contains no Quick renderer.

The new `storage_contract` recipe field binds the selected application and ELF
to the owning source and behavioral receipts, existing private namespace, and
reviewed record keys. The helper requires this field when the new manifest
declares `storage.key-value`. It preserves the exact set of old key-value
grants, irrespective of ordering, and rejects additions, removals, duplicates or
API changes. A contract cannot authorize a migration. This structural check
does not interpret device data or establish arbitrary codec compatibility:
that remains an owning source and behavior qualification obligation. An old
manifest containing a storage grant alone does not identify which records its
application actually owns.

## Storage and authority

Stopwatch explicitly acquires private `storage.key-value` API 1, instance 2.
The `stopwatch` key stores the 20-byte `SW01` raw-calendar record; the separate
`stopwatch_utc` key stores the 20-byte `SWU1` UTC record. The application keeps
these domains separate, exposes malformed records, and acknowledges a write
only after exact readback. Loading either record or updating the live display
does not write it. An unconfirmed save fences domain changes, Reset, exit and
resident controls until resolved.

The exact historical selections preserve these existing authorities:

| Product | Stopwatch image route | Existing key-value instances | Clock authority |
| --- | --- | --- | --- |
| Watch | Internal `stopwatch.elf` | 2, 1, 3 | `rtc.clock` API 2, instance 8 |
| Wave | SD `Apps/stopwatch/stopwatch.elf`, volume 12 | 2, 1 | `rtc.clock` API 2, instance 8 |
| X4 | SD `Apps/stopwatch/stopwatch.elf`, volume 9, catalog authority retained | 1, 2 | `runtime.realtime` API 1, instance 0 |

The app asks for clock instance 0, which actual Runtime 712 resolves to the
unique authorized matching provider; it explicitly asks for storage instance 2
because multiple key-value grants remain. The delta adds the existing scene
provider selection and explicitly retires authority absent from the new app
manifest. Existing key-value authority, non-grant policy fields and unrelated
inventory bytes are unchanged. The two SD manifest mirrors are updated with
the selected Stopwatch declaration. Unrelated pre-existing catalog mirror
differences remain visible in the qualification record.

This is an opt-in selection over the existing Calculator/Home plan and the
retained product inventories. It does not select a current firmware version,
install anything, or establish parity with inaccessible private candidates.

## Qualification

The full link output is 16,956 bytes, SHA-256
`3efa24cda8ce071fa8ce4345052d26a13d3180c24647e7b1b7d43aa6627d3384`.
The current SDK build, independent repeat and original public Scene recipe
produce identical bytes. No compaction occurs; the original contains 50 local
definitions, its compiled resident descriptor has foreground role 2, and the
unchanged original-symbol Quick ownership gate passes.

The measured local checks include:

- 30 per-application delta regressions, including a consistent authority ledger
  that tries to add KV99, and acceptance of reordered unchanged KV grants.
- 23 overlay and 44 resident cohort regressions.
- 33 unique owning controller/lifecycle scenarios, normally and with sanitizers.
  The owning lifecycle executable repeats the 31 original cases before its two
  additional cases; those repeated cases are not counted twice.
- Ten fixed-byte record scenarios, normally and with sanitizers. Their legacy
  records are literal independent bytes rather than values encoded by the
  production function under test.
- Actual scene-provider rendering and input checks at 240×240, 466×466 and
  480×800, normally and with sanitizers.
- Actual host Runtime 712, ELF loader and owning application with selected
  Scene 309 on paper, Watch and AMOLED profiles in demand, retained-provider
  and absent-UI modes: nine cases per build, normally and with sanitizers.
  Physical devices are doubles. This owning Runtime fixture exercises the UTC
  backend; raw-calendar compatibility is established by the controller tests
  and exact preserved policy, not a claim of physical RTC testing.

The Watch/Wave structural composition checks pass with five resident
foregrounds and 20/21 remaining legacy applications respectively. The complete
assembler, with the 18 subsequently recovered X4 original inputs, stops at
`x4/settings.elf` because its explicit original-symbol evidence is missing.
It writes no assembly. The complete product, whole catalog, native execution,
actual Home-to-Stopwatch controls cycle and physical hardware remain unqualified.

Receipts, exact recipe, inventory preservation results, source pins and failure
log are retained in `stopwatch-resident-delta-20261214/` beside this document.

## Reproduction

Build the existing owning app with
`RiscRTE-Utilities/scripts/build_shared_scene_apps.py --app stopwatch`, using
the exact source pins recorded in the qualification. Retain the full ELF and
`build.json`. Prepare a new plan with `scripts/prepare_resident_app_delta.py`
using the exact reviewed recipe, package root, parent plan and historical
cohort. Existing plan or receipt files cannot be overwritten by that CLI.
The unchanged `scripts/assemble_shared_home_cohort.py` remains the complete
admission gate.

The fixed-record test can be run against an owning Utilities checkout and its
staged SDK:

```sh
python3 scripts/test_resident_stopwatch_storage.py \
  --utilities /absolute/path/to/RiscRTE-Utilities \
  --include /absolute/path/to/staged-sdk/include \
  --output /absolute/path/to/new-storage-results
```

The app-unification workflow pins the exact public Utilities, selected Runtime
and Scene commits, then runs the storage, owning controller, provider and
actual Runtime suites. Native repeat/original qualification remains separately
recorded; a passing host workflow is not a device-execution claim.
