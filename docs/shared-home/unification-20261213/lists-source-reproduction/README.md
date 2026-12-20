# Reproduced source for the selected Lists ELF

The published shared-text-input source reproduces the complete Lists ELF used by
the retained Watch, Waveshare and X4 delivery: **41,524 bytes**, SHA-256
`8bdbc1a3c500a43bb59a115736b0e263d433f840195e5da5b34dd122ab87ba4c`.
The owning builder compiles a second independent output, requires byte identity,
checks native ELF structure, and preserves the full symbol table. This is a source
reconstruction; no installed bytes, manifests, grants, or data are replaced.

## Exact recipe

| Input | Published revision |
| --- | --- |
| Productivity application and builder | [`f83d79a0753c2a451730000d2f553aa21fda7830`](https://github.com/michaelrolphone-cmyk/RiscRTE-Productivity/commit/f83d79a0753c2a451730000d2f553aa21fda7830) |
| System scene SDK and builder | [`f4b30f8ebcc6d8cb905c8e90c91b1691acbe8165`](https://github.com/michaelrolphone-cmyk/RiscRTE-System-Apps/commit/f4b30f8ebcc6d8cb905c8e90c91b1691acbe8165) |
| Runtime headers | [`1c1ed8661ea30d47e7e9707c41d492ce3a2b4d70`](https://github.com/michaelrolphone-cmyk/RiscRTE/commit/1c1ed8661ea30d47e7e9707c41d492ce3a2b4d70) |
| Compiler | `xtensa-esp32s3-elf-gcc`, esp-2021r2-patch5, GCC 8.4.0 |
| Selected resident helper | System `eec748ca081fe59346be03180600c65013cc7298`, SHA-256 `a657fcd906217fdbb03894c15b10009b352d6a5b7466868afa603a03236b8851` |
| Application option | `--shared-text-input`; no device or resolution selection |

With these exact clean checkouts named `Productivity`, `System`, and `Runtime`,
set `NATIVE_APP_CC` to the selected compiler and run:

```sh
python3 Productivity/scripts/build_lists_scene.py \
  --runtime Runtime --system-apps System \
  --output rebuilt-lists --shared-text-input
```

The builder stages the hash-checked resident helper kept in Productivity's
`sdk/lists-selected-profile`. That frozen bridge and the shared text-entry path
are both required to reproduce the selected binary. This avoids confusing the
33,192-byte earlier scene variant with the 41,524-byte delivered application.
Those earlier failed reconstruction attempts remain in the first-adoption
evidence; they have not been relabeled or deleted.

The reconstructed source manifest is version 0.1.2. The existing owning
Productivity packager at `13a0363d1e9c701d24b76edb80041c803abb71f5` advances
delivery metadata to 0.1.3 while retaining this same ELF. These are different
stages of the existing pipeline, not two newly selected app binaries.

## Retained evidence and CI

`index.json` hashes seven unchanged local records: the reconstruction invocation,
owning target receipt, build log, frozen-helper custody, and published source
selection, plus an actual replay of the new CI receipt/ownership check. The Complete shared Home workflow now has a separate
`lists-source-reproduction` job that checks these exact public source revisions,
builds and repeats the app, requires the selected hash and size, verifies the
compiled foreground role, and checks the full original for app-owned Quick UI.
Its artifact retains the sources, complete ELF, build receipt and log for 90 days.

Local source reconstruction and native structural validation passed. The first
hosted run of the new job is pending at the time these records were written.
This increment does not claim target execution, product admission, installation,
physical testing, or completion of the remaining app catalog.
