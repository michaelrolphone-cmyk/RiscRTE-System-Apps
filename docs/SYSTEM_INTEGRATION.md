# System Apps integration

The source catalog in [source-reviews.json](../profiles/source-reviews.json)
records the 56 original review commits and trees. The integration commit
retains every history, including superseded revisions, binaries, build recipes
and tests. Use a full checkout to verify the graph and open a detached profile.

```sh
python3 scripts/system_profile.py --check
python3 scripts/system_profile.py 108 ../wifi-candidate
python3 scripts/system_profile.py 256 ../ftm-survey --exact
```

A new destination is required. The tool applies any tracked profile edits over
the matching original repository, including its SDK, build tools and test
fixtures. Use `--exact` to open the original revision alone. No device is
contacted. Remove a clean checkout with `git worktree remove ../wifi-candidate`.

## Product choices

* **Paper and Watch** — The shared Home, ordered input, resident shell,
  renderer and clock remain the active implementations. The earlier paper,
  timezone, settings, scanner, pointer, alarm and Contexts stacks are retained
  through #77, #90, #91, #92, #111–113, #231 and #232. This integration carries
  forward Paper Space (#22), recoverable input and terminal fault coverage
  (#82), exact Watch checkpoints and source-bound firmware routes (#86),
  layout evidence, and the alarm storage retry. A failed touch poll cannot
  authorize snapshot adoption. Recovery requires a successful poll and
  neutral contact before another tap. The old Watch fixture set can be opened
  with profile 86.
* **Apps and tools** — The serial monitor, mouse, battery and storage
  qualification tools from #160–161 run against explicit SDK pins. An
  unselected battery build keeps its ordinary version. #164–165 add contract
  examples and provider checks. #182 remains an independent C6 target.
* **Wi-Fi** — Profile 108 contains the native manager, foreground alarm,
  keyboard integration, modal scene provider, and telemetry work from #106.
  Its component IDs conflict with the current hold and pointer extensions.
  The app and its provider must be built together. The source tests do not
  qualify any installed Watch, Wave or X4 replacement. The original product
  admission workflow and [parity requirements](../profiles/shared-wifi/docs/shared-wifi/product-gate.md)
  are retained in that profile. A failed product gate still precludes deployment.
* **Infrastructure** — #169 is the recorded, unprovisioned v1 delivery.
  #224 and #228 add optional still capture and camera refresh. Hardware
  custody, provider batching, durable intent, native-only setup and locked
  targets remain in place. Relay policy generation omits the camera entirely.
  #215 moves receipt acknowledgments out of the input callback. The current
  placement fence, neutral OTA boundary and retry rules still apply. Its
  separate IDF transport patches belong to profile 215.
* **Rover** — The commissioned radio keeps coexistence, ordered delivery
  and backpressure handling. #222, #227 and #256 contribute calibration,
  capture-bound IMU samples and survey tooling. Profile 256 is the separate
  FTM-only sensor-push and rear SPI build, incorporating the alternate radio
  choice from #233. #289 adds the rear-from-front builder. The active ToF
  container retains its reviewed source lock, host I/O boundary and expired
  request recovery (#262–263). Anchor firmware, provisioning, geometry,
  ground, survey, packet and persistence tests from #230, #239 and #256–257
  accompany it. A historical image or profile does not establish that a
  hardware target was flashed or qualified.
