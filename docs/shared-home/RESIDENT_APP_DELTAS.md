# Qualified shared foreground deltas

Calculator already has one public semantic view and controller in Utilities.
This increment selects those existing bytes in the preserved Watch, Wave and
X4 inventories. It introduces no new Calculator implementation, per-device
application switches or Quick renderer. The loaded `ui.scene@1` provider owns
the keypad presentation and input; the resident bridge hands controls to Home.

The reusable preparation tool is `scripts/prepare_resident_app_delta.py`. Its
first exact input is
[`calculator-resident-delta-20261214/recipe.json`](calculator-resident-delta-20261214/recipe.json).
The machine-readable
[qualification](calculator-resident-delta-20261214/qualification.json) and
[selection summary](calculator-resident-delta-20261214/selection-summary.json)
retain the actual source identities, target hash, changed-file lists, authority
ledger, test receipts and remaining admission failure.

## What was selected

| Lane | Previous Calculator | Selected Calculator | Resident foreground / legacy after this increment |
| --- | --- | --- | --- |
| Watch | 0.1.9, internal, legacy | 0.2.0, same internal route | 4 / 21 |
| Wave | 0.1.10, SD, legacy | 0.2.0, same SD route and volume 12 | 4 / 22 |
| X4 | 0.1.25, SD, foreground | 0.2.0, same SD route and volume 9 | 24 / 3 |

All three selections use the same 14,000-byte Xtensa ELF:

```text
6d45421d2a93312e1a4c1b1eb6e2922df2ba4b01f061d34571747e7be790f4a5
```

It is the full link output, with 30 local function/object definitions and the
exported resident descriptor `(1, 16, 2, 0)`. The original-symbol check finds no
compiled Quick implementation. It was built twice identically with the current
selected System SDK. Rebuilding with the original public keypad recipe also
produces the same bytes, so this selects the existing public 0.2.0 identity.

The app source is `Apps/calculator_scene.c`, SHA-256
`fbec11f984eca5e339d2e3d0766ae249d191c07da00d022735c0dd5b15cec963`,
from Utilities local commit `37676235ef252d6f2c3450c12193ecec0850c9ce`, tree
`c54e1bcffb3092d5b906e6a3870774d110af75c2`. Published PR126 commit
`3ce62827c50ad429ba54eee95a181997bc5475b1` has that same tree. The source reuses
`calculator_core.h`, retains the six-decimal arithmetic and error recovery,
declares semantic keys, and preserves the model and navigation around resident
controls. Calculator has no persisted records to migrate.

The packaging base is System `526d827a3e3f8900b07db18ee87cae714d73ea90`, tree
`ed46f611e8dc3eb2d583aeb44c94de11c1878a0f`. Native builds use Runtime
`13eca114cb58469cf6004fafc3da84fbd9d29beb` and GCC 15.2.0. The original public
scene recipe comparison uses System
`734f3171a743bbcefc90fb8d843981b77965bc12`.

These are historical cohort qualification inputs. This procedure selects no
current live-product firmware version and performs no installation. It does not
claim recovery of an inaccessible private candidate or parity with that candidate.

## Explicit authority and catalog changes

The legacy Calculator implementations requested direct display, input and
background system capabilities. The shared app declares only optional
`ui.scene@1`. The recipe retires exactly the previous 18 Watch, 15 Wave and
8 X4 grant objects and adds the existing `ui.scene@1`, instance 0 selection.
Retirement removes obsolete app access. The namespace maps, storage data and
providers remain byte-for-byte unchanged.

`resident_authority_delta` is allowed only on an independent `app_updates`
entry. Its `retired` and `added` lists must exactly equal the actual grant
difference. The new ELF must export the foreground descriptor. Retired
capabilities must be absent from the new required and optional declarations.
Added grants must be declared, name an already installed exact provider, and
contain only capability, API and instance. New namespace-bearing grants require
an owning migration outside this mechanism. A delta cannot be combined with
facade substitutions, and a Home alias cannot use it. The previous substitution
checks and default no-removal rule remain in force for existing recipes.

Wave and X4 also have `Apps/calculator/manifest.json`. The new explicit
`external_manifest` selection pins its previous bytes, requires its declaration
to match the installed one, and requires it to be in the selected executable's
directory. A directory shared by an unselected application is refused. The
mirror receives the same installed declaration as `calculator.json`, preserving
its existing identity, labels, icon and other unrelated fields. X4's
`catalog_authority: true` reservation remains intact.

Relative to the already qualified Home plan, the exact changed paths are:

| Lane | Internal changes | SD changes |
| --- | --- | --- |
| Watch | `boot.json`, `calculator.json`, `calculator.elf` | none |
| Wave | `boot.json`, `calculator.json` | `Apps/calculator/calculator.elf`, `Apps/calculator/manifest.json` |
| X4 | `boot.json`, `calculator.json` | `Apps/calculator/calculator.elf`, `Apps/calculator/manifest.json` |

The preparation tool checks these boundaries against the complete before and
after inventories. It retains all other app manifests, executable routes,
original-symbol mappings, shared identity groups and boot authority. It adds
the Calculator original and shared identity group. Watch and Wave move only the
explicitly named Calculator path from legacy to foreground; X4 preserves its
existing foreground classification. New and old compiled roles are checked
against the exact supplied ELF bytes.

## Preparation and replay

The schema-1 recipe contains these five fields besides `schema`:

- `base_plan_sha256`: digest of the existing complete plan's canonical JSON.
- `application`: package directory, manifest and ELF names, and their hashes.
- `original`: explicit symbol-bearing ELF path and hash under the package root.
- `build_receipt`: pinned owning build receipt with the selected identity, size,
  hash, no device defines and the two expected exports.
- `products`: exact post-Home inventory hash, previous resident role, and fully
  reviewed application update for each of Watch, Wave and X4.

Original symbol completeness and source provenance remain owning-build obligations.
Neither a nonempty symbol table nor a user-authored receipt alone proves that
the supplied original is complete. The target above is independently tied to
the unchanged public source, owning builder, compiler and repeated full output.

Use new output paths; prior qualifications are not overwritten:

```sh
python3 scripts/prepare_resident_app_delta.py \
  --cohort "$COHORT/composed" \
  --plan "$QUALIFIED_HOME/committed-plan.json" \
  --home "$HOME_PACKAGE" \
  --packages "$PACKAGES" \
  --recipe docs/shared-home/calculator-resident-delta-20261214/recipe.json \
  --output "$OUT/calculator-plan.json" \
  --receipt "$OUT/calculator-selection.json"

python3 scripts/assemble_shared_home_cohort.py \
  --cohort "$COHORT/composed" \
  --plan "$OUT/calculator-plan.json" \
  --home "$HOME_PACKAGE" \
  --packages "$PACKAGES" \
  --output "$OUT/complete-candidate"
```

`PACKAGES` retains all packages and originals referenced by the prior qualified
Home plan and adds `calculator/calculator.elf`, `calculator/calculator.json`
and the exact owning `calculator/build.json`. The committed recipe is an
immutable selection record, not an instruction to refresh hashes automatically.
Build receipts contain build-location paths; a newly generated receipt in a
different directory needs its own reviewed recipe even when ELF bytes agree.

The actual local replay used
`validation/shared-home-recovery/cohort/composed`,
`validation/home-joined-6fb0f639/adoption-inputs/committed-plan.json`,
`validation/home-joined-6fb0f639/closure/application`, and
`validation/calculator-resident-delta/packages`, all under
`/workspace/scratch/54ebd8356555`.

## Validation and remaining admission work

The 21 new actual-ELF regression cases cover successful shared identity and exact
preservation, stale plan/inventory refusal, false resident roles, compiled Quick,
missing original symbols, different build identity, incomplete grant ledgers,
undeclared or absent providers, namespace authority, Home misuse, stale or
unrelated SD manifests, catalog reservation preservation and the full gate's
continued refusal of another application's missing original. The complete
focused run passes 122 unique cases: these 21, 13 first-adoption, 44 resident
composition, 23 existing overlay and 21 cumulative composer tests.

```sh
cd scripts
python3 -m unittest -v test_resident_app_delta test_home_resident_adoption \
  test_resident_ui_cohort test_shared_home_cohort test_shared_app_cohort
```

Unchanged Utilities Calculator source passes its 27 semantic/lifecycle cases
normally and with ASan/UBSan. Each run also passes the arithmetic core's 60,000
arithmetic and 30,000 divider oracle cases. Controls handoff tests demonstrate
model retention, orderly scene close/reopen and retained/error paths.
Actual Runtime/ELF-loader/scene tests pass seven cases normally and sanitized at
800×480 MONO1, 240×240 RGB565 and 410×502 RGB565, including ordinary demand,
retained-provider and missing-UI behavior. The same seven-case matrix passes
against the selected historical Runtime
`712ecc3f894dba99d9c9638941778a82f5856b97` and published scene source
`30923eed576cd8d8caf3bbec131e6675ce029a06`. These are host executions with physical
doubles; the native target is structurally validated, not run on hardware.

The separate Watch/Wave resident composition check passes, with the legacy
counts above and `all_applications_resident: false`. The preparation receipt
qualifies the selected application and its UI bindings; it sets
`product_admission: false` and `complete_cohort_gate_required: true`.
The actual complete assembler still stops before creating its output:

```text
x4/springboard.elf internal: missing explicit original symbol evidence for Quick ownership
```

The supplied plan deliberately includes no newly inferred originals for
unrelated X4 applications. The receipt also records pre-existing SD catalog
manifest drift. In X4, Contexts, Lists and Viewer have catalog reservations with
SD versions 0.4.5, 0.1.2 and 1.3.0 while the internal declarations are 0.5.0,
0.1.3 and 1.4.0. Their exact old hashes and routes remain unchanged by this
Calculator delta. They need their own explicit selection/authority review;
the internal-manifest structural check does not prove runtime catalog admission.
No complete product, private catalog, hardware or full application-unification
completion is claimed by this increment.

## Independent integration review

The root review reproduced the exact selected plan and selection receipt, ran
all 21 new real-ELF cases and 23 existing overlay cases, and independently
checked the complete Watch/Wave inventories. It found no blocking source issue.
The full gate still refused the original input mapping at X4 Springboard and
created no candidate output. The separate X4 custody recovery is tracked outside
this frozen Calculator qualification. See
[the independent review](calculator-resident-delta-20261214/independent-review.json).
Both app-unification and Complete shared Home CI now run the new 21-case suite.
