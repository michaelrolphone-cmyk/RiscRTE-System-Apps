# Reader original-symbol custody addendum

This addendum supplies qualified full symbol evidence for the existing X4
Reader 0.1.9 image. It leaves the retained product ELF unchanged.

| Item | Bytes | SHA-256 |
|---|---:|---|
| Retained selected Reader | 1,918,724 | `395eb0ad04b1c86b26f713b2c82e7d3f2a7a26dd802778bf4d355a5b55b351b2` |
| Public-source symbol input | 1,918,724 | `4bb62c0a4d5ae63c41168ff9ec8ae233f782d918414d3ff861cde3342b7b228f` |

## Qualification

The unmodified owning public builder compiled 97 objects. All seven source
checkouts and 5,703 Git blobs were independently verified. Restaging the recorded
CrossPoint patch and canonical SDK reproduced all 595 upstream and 81 SDK files.
All 97 compiler command/input keys, 436 cached input headers, 44 original build
input hashes and 10 font-asset hashes match. Both selected and reconstructed
images pass the owning Runtime native validator.

The first native build, naive global symbol-order attempt and constrained
producer-group attempt remain preserved and failed loaded equality. The final
link changes only two positions in the constrained order. `display` places
Offscreen before ReaderPort. Retained `.xt.prop` references to the exact text
symbols place ft_ftdebug between ft_ftbitmap and ft_ftmm. The unmodified linker
script preserves that property-record order. The derivation is recorded before
the single final link; this is not a permutation search.

The final output passes the unchanged loaded-evidence comparison and Quick
ownership checker at System 0f537a5. Every section except nonallocated `.xt.prop`
is byte-identical, including `.text`, `.data.rel.ro`, `.symtab`, relocation data,
and debug information. The remaining 1,310 metadata bytes are retained without
normalization. This is qualified symbol evidence, not a claim that the entire
historical original was reproduced. The full symbols contain 99 file entries
and 2,739 local function/object entries; the resident descriptor is role 2 and no
Quick renderer is present.

`custody.json` indexes the exact evidence and pins. `symbol-evidence.json` binds
the retained selected hash to the source-produced symbol input. Neither an
existing product plan nor the selected ELF has been changed by this addendum.

## Remaining boundary

There are 18 earlier exact original inputs plus this one qualified symbol input.
Settings and Battery still lack accepted owning originals. The prior complete
assembly stopped at Settings and no complete-assembly replay is claimed here.
This addendum makes no hardware-test or full-product-admission claim.

## Root acceptance and retained artifact

The independent [root review](root-review.json) rehashes all nineteen indexed
records, checks all 5,703 source blobs against their exact Git revisions, and
replays the unchanged ownership gate. It independently compares ELF headers,
segment metadata and every section, confirming the sole difference is the
1,310 nonallocated `.xt.prop` bytes. The review receipt SHA-256 is
`44e84462096de43de25ef186ef5c6f54fb5b3d09eb8b46831ee360563635e0f3`.

The five new full-symbol inputs (Timecard, Buttons, the two updaters and Reader)
and their custody records are retained in
`RiscRTE-X4-Originals-Addendum-20261214.zip`, 1,693,067 bytes, SHA-256
`740d94fff878934bc3dce098f20da04370f0b06ff14445b2d6f1ae9737d75dd5`.
The archive contains fifty indexed files and is evidence, not an installable
firmware or product package. Its internal portable mappings name the full ELFs;
the repository retains the metadata and reconstruction procedures.
