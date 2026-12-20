# Explicit first resident adoption for the preserved cohort

`prepare_home_cohort_plan.py --resident-first-adoption` adds a reviewed resident
policy to the exact retained Watch and Waveshare inventories. It qualifies a
historical software composition. It does not select a current device upgrade.
The Complete shared Home workflow explicitly selects this mode. It stages
Files from the hash-pinned owning archive, Contexts from the joined package
and Lists from the current source reproduction. The workflow saves the
partial report in `closure/qualification/watch-wave-resident.json` before
running the unchanged full gate. It cannot infer original symbols for X4
from a compact image. Missing inputs stop assembly.

The default CLI still requires the explicit adoption option. This first
adoption is the base for subsequent Calculator and Stopwatch selections.
Those additional selections have their own recipes and receipts.

The input is the retained cohort from System Apps artifact `15304622067`, SHA-256
`059af73cb89fad7ea2106c3c9833b5f245e4418285ec7ac7a7fea3e48f2edbce`.
[The committed baseline](resident-first-adoption-baseline.json) pins the complete
internal and SD inventories, explicit executable roles, and the two native
Runtime descriptors. The CLI accepts no replacement first-adoption baseline.

| Historical lane | Installed apps | Resident host | Resident clients | Preserved legacy |
| --- | ---: | --- | --- | ---: |
| Watch | 26 | `default.elf` | Contexts, Files, Lists | 22 |
| Waveshare | 27 | `default.elf` | Contexts, Files, Lists | 23 |
| X4 | 28 | Existing policy retained | Existing 24-member policy retained | Existing 3-member policy retained |

The first-adoption qualification covers Watch and Waveshare only. It reports
`all_applications_resident: false`, `product_admission: false`, and
`complete_cohort_gate_required: true`. It verifies shared binary identity for
Home and all three selected clients across those two lanes. X4 is explicitly
unqualified until the full assembler verifies its existing complete inventory.

## Selection and preservation

Every complete input inventory must match its pinned fingerprint. The Watch and
Waveshare boot policies must have no existing resident selection. Each listed
application must already contain the expected compiled descriptor: host role 1,
client role 2, or no descriptor for a legacy exception. The first adoption cannot
turn an existing resident client into legacy or make an unconverted application
a resident client.

The helper applies the existing reviewed Home/provider/Contexts overlay in
memory, then runs the same resident composition checks used by the final
assembler. Legacy ELF routes, manifests, grants, and installed policy rows remain
exactly preserved. UI capabilities must resolve through the actual installed
registry and physical bindings. The policy contains no grants synthesized from
an app name. The three client identities are explicit groups, rather than an
inference that matching names imply matching view or controller code.

The native packages are pinned to recovered Runtime
`712ecc3f894dba99d9c9638941778a82f5856b97`, version `0.4.20`, with the firmware,
qualification, and descriptor hashes checked by the existing native package
validator. The historical plan carries Watch `1.1.48` and X4 `0.1.124`. These are
pinned qualification identities. This mode performs no current product version
selection or installation, and does not authorize replacing any later live
product with the historical candidate.

## Original ELF custody

Quick Controls ownership is checked against explicitly supplied original ELF
files. A deployed file with a few remaining local symbols does not prove that
its symbol table is complete. The owning producer and its retained receipts must
establish the original's provenance. The existing gate checks the pinned mapping,
loaded-image semantic equality, resident descriptor, and Quick implementation
symbols; it cannot independently authenticate a caller's provenance assertion.

The qualified Watch/Waveshare inputs use these exact original relationships:

| App | Deployed bytes | Deployed SHA-256 | Original relationship |
| --- | ---: | --- | --- |
| Files 1.6.1 | 250,020 | `8d19aa1d7f5115c8a21cc293d14178d9e0b2c3edb2b42f9f85ed1f8022f16d94` | Original 391,232 bytes, SHA `8f9860dc07c65345a9bb20ac7686e4d4eca39694f00345b6f87e44e2a89692d9`; retained owning link receipt binds both. |
| Contexts 0.5.0 | 98,884 | `9c7629d91f3c27233ab2c06275567e82ddac80662a49feeaef924007ff5546c4` | Same bytes: the pinned owning producer publishes its direct link output, without a strip or metadata compaction stage. |
| Lists 0.1.3 | 41,524 | `8bdbc1a3c500a43bb59a115736b0e263d433f840195e5da5b34dd122ab87ba4c` | Same bytes: the owning packager preserves the complete X4 ELF. A separate exact-source reconstruction now reproduces it, including the shared text-input implementation and selected resident helper. |

Files was freshly reproduced from System `db47bebca498e1eb44559fdbf69002b935f42dac`
and Utilities `8f690e51b8c5f2a1756066879c40636469023639`, then independently
compared with retained System artifact `15304741273`: both the full original and
compact image match exactly. Its `target/link-receipt.json` has SHA-256
`c0a55fd8ace4d2f1fba51acabfddabf785ca9e65dad256db8e9094b6573dd92c`.

Contexts' owning producer is
[`build_contexts_shared.py` at Utilities aa8b601a](https://github.com/michaelrolphone-cmyk/RiscRTE-Utilities/blob/aa8b601a91367d65c06028d8dddfa79048191268/scripts/build_contexts_shared.py).
Its retained `source-lock.json` pins System
`30923eed576cd8d8caf3bbec131e6675ce029a06` and Runtime
`13eca114cb58469cf6004fafc3da84fbd9d29beb`; the build and delivery receipts bind
the same ELF to all three product references.

Lists' owning producer is
[`package_shared_lists.py` at Productivity 13a0363d](https://github.com/michaelrolphone-cmyk/RiscRTE-Productivity/blob/13a0363d1e9c701d24b76edb80041c803abb71f5/scripts/package_shared_lists.py),
with its [delivery declaration](https://github.com/michaelrolphone-cmyk/RiscRTE-Productivity/blob/13a0363d1e9c701d24b76edb80041c803abb71f5/docs/LISTS_SHARED_DELIVERY.md).
It pins the four original product inputs, checks loaded-image equivalence, and
writes the unchanged complete 41,524-byte image to both `lists.elf` and
`lists.full.elf`. The original Lists qualification archive was unavailable during
this work; the declaration is corroborated by the retained exact product bytes,
not described as a recovered original ZIP. Two optional reconstructions produced
different 33,192-byte historical images; those attempts remain retained as
mismatches. The recovered published recipe instead selects Productivity
`f83d79a0753c2a451730000d2f553aa21fda7830`, System
`f4b30f8ebcc6d8cb905c8e90c91b1691acbe8165`, Runtime
`1c1ed8661ea30d47e7e9707c41d492ce3a2b4d70`, GCC 8.4, and
`--shared-text-input`. It reproduces the exact complete 41,524-byte image and
passes its built-in independent repeat and native structural check. The build
retains the original resident helper from System `eec748ca`; it does not substitute
the current SDK wrapper. See the [reproduction evidence](unification-20261213/lists-source-reproduction/README.md).
The Complete shared Home workflow repeats this reconstruction independently and
checks the actual foreground descriptor and absence of app-owned Quick UI. This
closes source provenance for the selected Lists ELF, not complete product
admission or hardware qualification.

## Running the opt-in plan

Use a complete freshly built Home package, the joined dependency packages, and
the restored exact cohort. Put reviewed original files beneath the packages
directory and supply a JSON mapping of deployed digest to original path/digest:

```json
{
  "8d19aa1d7f5115c8a21cc293d14178d9e0b2c3edb2b42f9f85ed1f8022f16d94": {
    "path": "resident-originals/file_browser.full.elf",
    "sha256": "8f9860dc07c65345a9bb20ac7686e4d4eca39694f00345b6f87e44e2a89692d9"
  }
}
```

The example shows one entry; the actual mapping must include Contexts and Lists
as well. Home's original is obtained from `debug/default.elf` and checked against
its build receipt. The complete assembler may require more originals for X4.

```sh
python scripts/prepare_home_cohort_plan.py \
  --cohort recovered/cohort/composed \
  --packages joined/packages \
  --output reviewed/first-adoption-plan.json \
  --resident-first-adoption \
  --home built/application \
  --resident-symbols reviewed/original-symbols.json \
  --resident-qualification reviewed/watch-wave-qualification.json

python scripts/assemble_shared_home_cohort.py \
  --cohort recovered/cohort/composed \
  --plan reviewed/first-adoption-plan.json \
  --home built/application \
  --packages joined/packages \
  --inputs recovered/cohort/inputs \
  --bootfs-tools pinned-bootfs/scripts \
  --encoded-storage \
  --output reviewed/complete-assembly
```

The plan and partial qualification outputs must be fresh and distinct. The
assembler still checks all three complete product inventories before creating
its output directory. Its cumulative `before`/`after` custody and separate
immediate resident-gate replay inputs are unchanged.

## Validation and remaining barrier

The 13 first-adoption regressions use real compiled ELF fixtures. Together with
the 44 resident-gate, 23 Home-overlay, and 21 composer regressions, 101 tests pass.
They cover exact inventory matching, compiled role mismatch, missing originals,
compiled Quick in a client, wrong native pins, attempted X4 policy mutation, and
continued full-gate refusal after a partial qualification. The ordinary plan
output was also reproduced byte for byte.

The real preserved Watch/Waveshare inventories pass the partial qualification.
The complete assembly then refuses `x4/springboard.elf` because its explicit
owning original-symbol evidence has not been supplied. No assembled product is
written. The other X4 resident applications remain subject to the same check;
the first reported failure is not an assertion that all remaining ones qualify.

Separate bounded host tests run the recovered actual Runtime 712ecc with owning
Home, scene, and Stopwatch source at 240×240 and 410×502. Eight normal and eight
ASan/UBSan cases pass, including demand/retained providers and navigation/power
exit. Physical APIs are doubles and Home uses the fixture's explicit minimal
feature subset. An additional older production-flags fixture failed at its
raw-touch-only capability assertion after Canvas was selected. That failed
attempt is retained separately and is not counted as a passing production Home
qualification. No target instructions or physical devices were exercised.
