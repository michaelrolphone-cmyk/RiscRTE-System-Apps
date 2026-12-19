# Current-source shared Home qualification

System source: `6fb0f63944541b0c744de21de1c54b81042d0bbf` (clean detached checkout).

**Build passed; product composition blocked at the explicit Watch resident policy gate.**

Home was rebuilt twice from this source using the workflow-pinned dependencies and native compiler. The two target ELFs are byte-identical. The original ELF was retained and independently passed the resident host descriptor and Quick ownership check.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Home deployed | 1003928 | `caff6c3cfde080baaeadfc9e8d13b1ef8e3eff7dc4c49a19f01aaf235494e145` |
| Home original | 1348736 | `732f839fe2cca8fed4af4f6a4e33b9676bf023253ffc1550fb1e9966419529c1` |

| Stage | Exit | Result |
| --- | ---: | --- |
| target | 0 | Passed |
| repeat | 0 | Passed |
| overview-adapter-compile | 0 | Passed |
| dependencies | 0 | Passed |
| join | 0 | Passed |
| compact | 0 | Passed |
| prepare-plan | 0 | Passed |
| assemble | 1 | Watch explicit resident policy missing |

Ten current-source provider packages were built and verified by repeat builds. The join assembled twenty package families; compaction processed sixteen ELF images with originals retained and loaded semantics preserved. The prepared plan retained the existing authority inventory. Original input archive and Bootfs hashes and decoded original stores were verified before the resident gate.

The exact first failure was:

```text
ValueError: watch: missing explicit resident_shell boot policy
```

No assembled product directory or packed candidate was written. Later lane checks, native dependency closure, owning CI qualification, and hardware execution are not claimed.

The complete commands, dependency hashes, source pins, log hashes and input record hashes are in `qualification.json`, `build-result.json`, `assembly-result.json` and `executed-commands.txt`. Existing historical qualification records were not changed.

The root checkout remained clean. Any continuation of first-adoption role policy is a separate decision requiring exact native Runtime capability, current application role evidence, and original ELF custody.
