# Hosted recovery of reviewed X4 original-symbol inputs

## Failure and current baseline

The hosted assembly at `844475b78f1d180c779d3c4c6f8f38cfc9283733`
staged seven direct-link originals and left twelve reviewed files pending. Its
staging invocation omitted `--x4-bundle`, so the unchanged resident checker
refused BLE Scanner's missing original-symbol evidence.

The nine subsequent commits through
`f5cf1a835bda6cf46b070bc2b136808f1fc3b076` did not repair that input path.
Run `50139077036`, job `154612298757`, reproduced the same refusal. The newer
success-only upload condition for qualified products is preserved.

The saved nineteen-original archive and cohort artifact `16845298685` are
different inputs. The cohort contains the selected applications. Seven of those
are already reviewed full links; twelve need separate original-symbol files.
The saved archive's SHA-256 is
`16c69877aeb5cabc58efddbc574e862186ca57ee3ecf274b3d58b7a1d1d50d5b`.
Its availability in a private file library does not make it available to a
GitHub runner.

## Hosted input path

The product-assembly job now performs these steps before resident adoption:

1. `reconstruct_home_x4_originals.py` reconstructs the missing public inputs
   using the already reviewed owning recipes, exact Git revisions, and pinned
   GCC 8.4 toolchain. Eleven files are source reconstructions, USB Transfer's
   full original comes from its pinned public qualification archive, and seven
   independently reviewed direct links come from the selected cohort.
2. `recover_home_x4_originals.py --bundle` validates the complete nineteen-file
   inventory against the existing custody records and symbol map. It checks
   every size and SHA-256 and writes a fresh bundle only after all checks pass.
   Extra files, missing files, links, and changed identities are refused.
3. `stage_home_resident_originals.py` receives that exact recovered directory
   through `--x4-bundle`, with `--require-complete-x4`. An incomplete reviewed
   set is now a staging failure and cannot produce a successful symbol receipt.

The public reconstruction occurs in the runner's temporary directory. Only the
nineteen permitted ELF files enter recovery; a new Settings or Battery original
cannot be admitted by placing it beside them. The saved binary archive is not
committed or used as a hosted download dependency. `--archive` remains an
offline recovery option that requires the exact retained archive length and
digest, its expected member inventory, and the independently reviewed map.

The source-recovery recipe is recorded in
`unification-20261213/x4-originals-public-recovery.json`. Reader additionally
uses its existing seven-repository source inventory, staged upstream and SDK
maps, 97 compiler-input records, and reviewed final link order. Portable
`-fmacro-prefix-map` arguments preserve historical source-path strings; every
object must still match its original SHA-256. No ELF normalization is used to
make Reader match. Its selected ELF remains distinct from the reviewed symbol
input only in the already documented nonallocated metadata.

## Qualification and retained diagnostics

The selected application images, original-symbol maps, roles, capability grants,
boot policies, and qualification criteria are unchanged. Recovery is followed by
the existing resident adoption, complete assembly, fixed-store packing, actual
Runtime admission in normal and sanitized modes, X4 power-graph checks, and
delivery validation. None is skipped on the strength of successful staging.

Qualified products still upload only after job success. A separate diagnostic
artifact always attempts to retain four explicitly named JSON receipts:
public reconstruction, verified recovery, first-adoption originals, and
Watch/Waveshare resident qualification. It does not upload the temporary
source/build trees, original bundle, or working closure on failure.

The existing downstream publication job remains contingent on full product
assembly. The committed evidence set still excludes Settings and Battery, so
the staging correction does not close their producer-evidence gate.

## Actual local validation on December 19, 2026

The evidence directory `hosted-originals-20261219/` contains the baseline
observation, regression results, public reconstruction receipt, and actual
nineteen-image resident checks.

| Check | Actual result |
| --- | --- |
| Existing staging baseline | Six tests passed before the repair. |
| New staging tests against the old head | 18 run: eight passed, two failed, eight errored because the new strict APIs were absent. |
| Recovery and staging regressions | 21 recovery plus 18 staging/workflow tests passed. |
| Existing resident and cohort regressions | 44 resident UI, 13 adoption, 30 application delta, 31 shared Home cohort, and 21 shared application cohort tests passed. |
| Total local regressions | 178 passed. |
| Complete public-source reconstruction | All nineteen outputs match the preserved offline originals byte for byte. |
| Reader reconstruction | Seven repositories, 5,703 Git blobs, 595 staged upstream files, 81 SDK files, and all 97 object hashes verified; final reviewed ELF digest matches. |
| Public reconstruction → recovery → actual cohort staging | Nineteen originals staged, zero pending. |
| Actual resident checks | All nineteen descriptors and Quick ownership checks pass; compacted inputs retain equal loaded semantics. |
| Selected cohort mutation | None; the input trees compare equal after staging. |

The first aggregate public replay recovered eighteen files and then stopped at
a local proxy-certificate configuration problem in Reader's Git fetch. The
checkout wrapper now honors the environment's existing trusted CA bundle,
without disabling TLS verification. A complete fresh-build replay passed
after that correction. The separate Reader reconstruction also passed.

These local results do not claim that a hosted run has passed. Hosted CI must
execute the updated path on the committed revision and preserve its own
receipts. Settings/Battery admission, complete product admission, installation,
physical lifecycle checks, and hardware qualification remain separate. No
release publication, merge, or flashing is part of this repair.

## Subsequent hosted result and Settings recovery

[Run 50521783906, job 155890837138](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/actions/runs/50521783906/job/155890837138)
passed the nineteen-original public recovery and strict staging steps at
`95ef261f`. Assembly stopped at the X4 Settings original-symbol check.

The historical [Settings 1.3.29 producer receipt](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/tree/cb093157dcddae07165d130d6117d4aef9f59dc0/receipts/x4-settings129-exact-retained-20261016)
identifies the full link and its exact retained output. The hosted job now
replays this separate public recipe using the pinned System, Runtime, and
Utilities inputs. The nineteen-file set and its offline archive stay unchanged.
The Settings check requires all 258 source hashes, 110 staged SDK hashes, both
ELF hashes and sizes, byte equality with the selected cohort file, foreground
role, loaded equivalence and the existing Quick ownership checks. The build
occurs in temporary storage. The selected application remains untouched.

Battery 1.1.19 uses the public Utilities resident client, the X4 atomic preference
profile and the same three pinned public checkouts as the recovered Scanner.
Two clean target builds produced the same full link. The existing compactor
reproduced the retained executable. Its manifest matches the deployed 794 bytes.
The public Settings generator emits the same capability declarations in a
different order. Its generated manifest is never selected. Neither recipe
changes the cohort, package versions, requested grants or original evidence
for the other nineteen applications.

The assembly job transfers only the files selected and validated by the
publisher. The downstream job repeats validation on that set. Neither the
working directory nor the original-symbol copies in `packages/resident-originals`
or `assembly/resident-symbols` are uploaded. Failure diagnostics contain the
four previous JSON receipts plus Settings and Battery results, as available.

The exact source checkouts and SDK inputs were verified locally. The retained
RTC/save suite passed 33 host cases normally and 33 under ASan/UBSan with
provider doubles. Local target builds with the pinned GCC 8.4.0 produced
both review inputs below. Against retained cohort artifact `15304622067`, both
selected ELFs matched byte for byte and passed loaded semantics, descriptor and
Quick ownership checks. These checks establish software evidence only. Hosted
product assembly, product admission and physical hardware remain separate.

| Input | Size | SHA-256 |
| --- | ---: | --- |
| Settings full link | 238,676 | `950c0b9554d571e7d7e89ca25aa5e8dc2e137f3712691e7f91874224d0c2a5fa` |
| Settings selected | 153,132 | `1c4914ed12749cb076019dd255c40939d73a6be10f1eda069c4e5d68b48148b7` |
| Battery full link | 219,760 | `848e104a729f7b0c51c83fe126c32582d564940529f74748845a0e2cd19ab38a` |
| Battery selected | 147,036 | `321ab1330e5850f697d615f6e505b0821ce6ccd2cc6cd070cb47241b6cbc188f` |

The nineteen-file recovery receipts describe their own frozen input set.
The combined staging receipt records the final X4 count and outstanding
producers. In the hosted path both additional producers are required.

## Local fixed-store and admission replay

A local replay paired the owning Home build and pinned dependency receipts
from `95ef261f` with the updated public staging and Watch storage planner.
The Watch packer can finish placing files and still reject a candidate
because fewer than two free SPIFFS blocks remain. The planner now retries
that exact reserve error, as it already does for `SpiffsFullError`. Every
candidate must pass the original packer. Other failures propagate.

Two builds produced the same 1,003,928-byte Home ELF, SHA-256
`f31d8d8ccf973b3be579fffa3da901ded9a31394a4026373357f5e940ea7683b`.
All three stores and SD archives passed independent round trips. The owning
Runtime admitted each candidate in normal and sanitized host runs. X4 also
passed the power graph and physical-owner collision tests in both modes.

| Product | Store bytes | Files | Free blocks | Decoded images | Admitted ELFs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Watch | 5,570,560 | 135 | 14 | 7 | 66 |
| Waveshare | 5,570,560 | 121 | 643 | 0 | 48 |
| X4 | 5,308,416 | 121 | 75 | 0 | 50 |

The replay used the earlier source receipts to preserve their exact bindings.
Hosted CI must reproduce these results on the current revision. Physical
devices and upgrade installation remain untested by this replay.

A local dry run revalidated the transferred files and reproduced the same
180-asset publication plan. Seventeen duplicate dependency paths were needed
for that replay. The transfer preserves those validated paths, while the
release map still uses one asset for identical names and digests within each
dependency category. The only staged executable also matching a symbol input
by digest was the already published Utilities Contexts application. No original
symbol directories, private inputs or working trees entered the transfer.
