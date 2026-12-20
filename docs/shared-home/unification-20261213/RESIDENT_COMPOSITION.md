# Resident composition qualification

`scripts/assemble_shared_home_cohort.py` now checks the complete installed resident UI composition before writing any candidate. The existing overlay still owns exact inventory fingerprints, reviewed grants, provider replacements, application updates and storage routes. `scripts/check_resident_ui_cohort.py` adds the missing role, ELF, UI binding and shared-binary checks at that boundary.

This is offline structural qualification. Runtime dependency admission, native firmware compatibility, capacity, live allocation behavior and physical execution remain separate owning gates. The receipt keeps `native_dependency_closure_verified` and `target_execution` false.

## Historical inputs and the migration path

`delivery-inventory.json` retains the exact parsed `HOME_COHORT_INVENTORY` record from [run 41435725969, job 125244893838](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/actions/runs/41435725969/job/125244893838), dated November 2, 2026. `delivery-baseline.json` records the source, counts, exact boot selections, locked boot hashes and conservative migration requirements. The boot and selected manifest hashes were checked against `docs/shared-home/cohort-authority-baseline.json`.

| Historical lane | Applications | Drivers | Boot resident selection |
| --- | ---: | ---: | --- |
| Watch | 26 | 37 | Absent |
| Waveshare | 27 | 39 | Absent |
| X4 | 28 | 34 | One host, 24 foreground clients, three legacy exceptions |

These are the pinned inputs to the existing shared Home composition, not the latest product branches or the user's current X4 installation. This audit inspected the logged boot/manifest inventory; it did not inspect those historical application ELF bytes. X4's selected legacy paths are `gameboy.elf`, `model_viewer.elf` and `hollow_trail.elf`.

The subsequent byte-verified preserved-cohort recovery allowed a separate real ELF audit, retained in `historical-elf-audit.json`. Watch and Waveshare each already contain one exported host descriptor (`default`) and three exported foreground descriptors (`contexts`, `file_browser`, `lists`); their other 22 and 23 application images respectively have no resident descriptor. X4's 25 selected resident descriptors match its boot policy, and its three legacy applications have no resident descriptor. Files and Lists are already byte-identical across the three lanes and carry foreground descriptors. Model Viewer is also byte-identical across the lanes but has no resident descriptor. These are concrete binary findings, not completed lifecycle/execution qualification.

That recovered X4 inventory omits the optional preferred SD `installed-apps` driver image, while its admitted internal fallback has the exact digest named by the external route. Runtime permits this fallback state; the checker preserves and records it. No historical file or route was repaired. No app ELF paths named debug, original or unstripped were found in the preserved archive or nested candidate-evidence archives. The three original app qualification artifact downloads returned HTTP 404; whether they expired or were deleted was not established. The absence of visible Quick symbols in compacted app images is therefore not used as evidence of complete Quick removal.

`prepare_home_cohort_plan.py` remains the historical provider/application overlay generator. Its output alone cannot qualify resident first adoption on Watch or Waveshare. A current owning composition must supply converted foreground application packages, exact original symbol evidence, and an explicit resident policy transition. An application being shared across devices does not establish that its resident lifecycle was converted.

The assembler supports that migration using existing `app_updates` plus an optional `resident_policy` entry in each lane plan. It applies the policy after the reviewed application updates. All app identity, executable hash, route and grant checks on those updates remain in force.

```json
{
  "watch": {
    "resident_policy": {
      "before": null,
      "after": {
        "api": 1,
        "host": "default.elf",
        "foreground": ["converted-client.elf"],
        "legacy": ["explicitly-preserved-app.elf"]
      }
    }
  }
}
```

The names above illustrate the format; they are not a product selection. The real `after` lists must account for every installed application in that exact inventory. `before` must equal the actual previous policy, or be `null` when the field was absent. The host must remain the configured `default_app`. Both policies use the same path/schema validation as the cohort composer and Runtime. The gate checks the actual exported role in every selected preferred and fallback ELF; changing a policy entry does not convert an application.

On first adoption, explicit legacy exceptions must preserve the previous manifest bytes, complete application policy and all launch-image bytes/routes. Once a resident policy exists, its legacy membership can shrink through qualified conversions, but cannot grow or receive a demoted host/foreground application. No legacy application is counted as resident or shared.

## What the checker validates

The checker reads every boot application and provider manifest and every selected executable route. Installed application manifests must match the admitted application inventory, the overlay must preserve that complete application inventory, and the resident role lists must cover it exactly. There must be one host matching `default_app`, at least one foreground client, and no duplicate or overlapping roles.

It reads the public `risc_resident_app_descriptor_v1` from the real ELF dynamic symbol table, which is the object Runtime resolves. The object must be global, default-visible, loaded non-executable data, with the exact 16-byte API 1 host or foreground value. A private debug symbol, missing export or different role is refused. A legacy exception cannot conceal another host.

Original symbol evidence must show Quick renderer ownership in the base UI host and no known loaded Quick implementation symbols or sheet-title assets in foreground clients. Shared preference validation/read/write helpers from `PortableQuickPreferences.h` are data contracts used by Contexts, radio policy and background controllers; they are not classified as Quick UI implementation. A complete Home ELF may contain both `home_faces_` and `home_overview_` renderer families: it remains one host artifact. The checker does not mistake the two semantic views for two resident hosts.

Required application declarations must have explicit grants. UI-related grants must resolve to installed providers; duplicate UI grants cannot select multiple instances for the same declaration. UI/display/input dependencies follow Runtime's selection rules, with cycle and ambiguity checks: hardware dependencies use the board's exact binding; explicit software bindings select exact instances, including zero; an unbound software dependency must have exactly one matching installed provider. The receipt records each resolved dependency as `hardware`, `explicit` or `unique`. External-volume selections are exact, and support the declared `storage.volume` or `storage.files` source. App grant instance zero retains Runtime's unique-provider matching semantics. Native brokers and non-UI dependency admission remain outside this check.

Every present preferred external executable and admitted internal fallback is inspected. Runtime explicitly permits an absent preferred image when `internal_fallback: true` selects a present internal image. The checker records this state in `unavailable_preferred_images` and validates the fallback. It does not synthesize the optional external file. An absent SD inventory, absent required external image without fallback, absent fallback, absent provider executable or wrong external volume binding is a failure. The existing overlay's stricter requirement for exact old external bytes when *replacing* a selected provider remains unchanged.

## Original symbol evidence

Every host/foreground image needs an explicitly selected original ELF from its owning link output, before local metadata compaction. The plan records the deployed digest and the original path/digest:

```json
{
  "resident_ui": {
    "symbol_evidence": {
      "<deployed-elf-sha256>": {
        "path": "client/debug/client.elf",
        "sha256": "<original-link-output-sha256>"
      }
    },
    "shared_apps": {
      "files": {
        "watch": "file_browser.json",
        "wave": "file_browser.json",
        "x4": "file_browser.json"
      }
    }
  }
}
```

Evidence paths are relative to `--packages`. Hashes bind the selected bytes. When the original and deployed bytes differ, the checker reuses `compact_current_elf.evidence()` to require unchanged loaded sections, entry point, global/dynamic symbols and retained relocations. Unstripped deployed bytes can also be explicitly selected as their own original evidence.

The common Home builder already retains `debug/default.elf`. The assembler supplies that original automatically when its digest matches `build.json`'s `compaction.before_sha256`, then performs the same ELF semantic comparison.

The original must come from the pinned owning build and its retained evidence. A symbol-table check cannot prove that an arbitrary supplied file was never selectively stripped or renamed. Consequently the checker does not infer originals from a remaining `.symtab`, and its receipt explicitly limits the claim to known loaded symbol/asset families in the supplied originals. Source provenance and symbol completeness remain owning-build obligations; a manually invented metadata wrapper would not prove them. Missing original evidence is refused.

## Resident ownership and shared binary identity are separate results

The base UI host must be byte-identical across all supplied lanes and every preferred/fallback route. Each additional `shared_apps` logical group must explicitly name a resident application manifest in every supplied lane. All its executable hashes must agree. The checker does not infer identity from similar app names, IDs or labels.

The receipt lists only the verified groups in `shared_binaries`. `shared_identity_coverage` names each lane's `verified_foreground_manifests` and `unclaimed_foreground_manifests`. Thus `all_applications_resident: true` means all installed apps have selected resident roles and valid structural evidence; it does not mean every controller/view binary is shared. Any unclaimed foreground manifests remain visible even when every resident-role check passes.

## Replaying a qualified assembly

The existing `before` and `after` directories retain their historical cumulative-composition meaning. The assembler additionally retains the exact immediate gate baseline under each lane's `resident-baseline` and `resident-baseline-sd`. It creates empty SD directories explicitly. Exact original ELF evidence is retained under `resident-symbols`, with a generated `resident-ui-plan.json` for replay.

```sh
python3 scripts/check_resident_ui_cohort.py \
  --cohort /path/to/candidate \
  --plan /path/to/candidate/resident-ui-plan.json \
  --packages /path/to/candidate \
  --output /path/to/resident-ui-replay.json
```

The replay output must be a fresh file. The checker receipts bind complete before/after internal and SD inventories by hash. Each product's result is in `assembly.json` under `products.<lane>.resident_ui`; shared identities and coverage are under `resident_ui`. This evidence is produced before optional packing; existing storage roundtrip and Runtime admission checks still apply to the final packed representation.

## Focused regression evidence

`scripts/test_resident_ui_cohort.py` compiles real local shared ELFs with `cc` and uses `objcopy` to exercise metadata stripping. It tests role exports, ABI mismatch, Quick leakage, selective stripping, exact sidecars, legacy demotion/preservation, complete inventories, UI binding instances, external fallbacks, explicit shared identity coverage, first adoption with an actual converted client package, refusal before any candidate writes, and replay using the emitted immediate baseline.

The suite uses the same `pyelftools` dependency as the existing compactor. Run it alongside the existing overlay and composition regressions:

```sh
python3 scripts/test_resident_ui_cohort.py
python3 scripts/test_shared_home_cohort.py
python3 scripts/test_shared_app_cohort.py
```

These fixtures qualify the checker and assembler behavior on local host ELFs. They do not constitute a target build, a native firmware admission result, a deployment or a hardware test.

On December 13, 2026, the 37 resident composition tests, 23 existing Home overlay tests and 21 composition tests passed (81 total), including an independent review rerun. The resident suite also passed with the workflow's pinned `pyelftools==0.32`; its initial local pass used 0.33. All three historical boot hashes and every selected manifest hash matched the existing authority lock. `git diff --check` passed.

Subsequent inspection of the byte-verified preserved cohort exercised Runtime fallback and provider-selection semantics against actual inputs. Seven additional regressions cover optional preferred images, shared preference helpers, unique software selection, exact hardware bindings and the alternate storage source. The resulting 44 resident tests plus the same 44 overlay/composer tests passed (88 total). Historical UI binding resolution also passed in all three lanes: Watch and Waveshare each have five unique and three explicit UI dependency edges; X4 has one hardware, five unique and four explicit edges. These checks do not grant the historical images new resident status or establish missing original-symbol provenance.
