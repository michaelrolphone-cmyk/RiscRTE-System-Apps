# Actual Home and Stopwatch Controls integration

This extends the accepted shared Stopwatch selection with a joined host test of the real resident Home, Runtime, semantic Scene provider, and unchanged Stopwatch controller. All three geometries pass normally and under AddressSanitizer/UndefinedBehaviorSanitizer. These are host builds of the production C/C++ sources; native target byte identity remains covered by the preceding Stopwatch and Home receipts.

## Exact boundary

The test starts the production Home presentation and resident host, launches the unchanged shared Stopwatch through actual Runtime `run_foreground`, starts a timer through physical navigation, opens Controls with a physical top swipe, dismisses it with physical Back, resumes the same foreground state, and exits with physical Home. The actual Runtime/ProviderGraph, module loader, role enforcement, Home registration and dispatch, Scene lifecycle, shared canvas and input providers, Quick controller and renderer all execute.

The paper fixture uses the existing production overview adapter fixture. RGB uses a focused startup fixture around the exact owning `crown.c`: `clock_resident_init`, `clock_resident_run`, `clock_resident_dispatch`, `clock_resident_controls`, native face drawing, guarded canvas open, pause/wake, and owning cleanup execute unchanged. `WATCH_SHARED_HOME_BOOT`, `WATCH_SHARED_HOME_RETAINED`, `WATCH_RUNTIME_FEATURES`, and `WATCH_HOME_CANVAS_INPUT` are enabled. The receipt records every define, compiled dependency, selected SDK header, and critical source hash. This fixture does not execute the full native boot sequence, optional alarm/radio/context feature paths, or physical sleep/wake.

Display, touch, navigation, KV2, monotonic time, and realtime are deterministic physical endpoints. Their display implementation asserts one owner per lease and pending transfer, retained guard bytes, completion before handoff, and clean release. A separate synchronous provider/storage fence follows the selected Runtime port contract: a settled input subscription is allowed for observational POLL, while modal transfer is checked only after the foreground closes its Scene and input subscription.

The Stopwatch observer wraps its existing inline resident bridge, then calls the original implementation and actual Runtime callback. It does not supply a mock host callback or replace controller decisions. It compares the complete live model, navigation, and domain before/after Controls, then allows the unchanged controller to tick and reopen its Scene.

## Results

All six joined scenarios passed from clean System source `ede5436f42b111c7096f5fbca18f107dc484b969`, tree `3b64179bba05cb27146332835f48066c5c3b3910`. The unchanged Utilities source is local `0f4a337eac4dbfce8613d889c680c8b67d9063e9`, published as `3326ee2c762e726edf5a7439139a68d6a910d35c`. Resident Runtime is `712ecc3f894dba99d9c9638941778a82f5856b97`; native-faces ownership comes from Watch `c4f4927a6a45790a3326e00eead406a9f17654e2`.

| Presentation | Physical geometry | Controls duration | Final UTC elapsed | Normal | ASan/UBSan |
|---|---:|---:|---:|---|---|
| Overview / MONO1 | 480 × 800 | 818 ms | 482,118 ms | Pass | Pass |
| Native faces / RGB565 | 240 × 240 | 840 ms | 459,090 ms | Pass | Pass |
| Native faces / RGB565 | 466 × 466 | 816 ms | 460,766 ms | Pass | Pass |

Each scenario begins with the exact existing paused `stopwatch_utc` SWU1 record at 456,000 ms and the separate `stopwatch` SW01 record at 123,000 ms in namespace 2. It proves one start write, no extra write for ticks or the modal, no raw-record mutation, the same running model/navigation across the callback, elapsed advancement after return, one app initialization/finalization/unload, a rendered Controls image different from the foreground, and a clean Home redraw. Home’s Back dismisses Controls without requesting foreground exit; the later Home event exits Stopwatch. RGB also exercises actual periodic policy callbacks without restarting the app.

The prior exact 16,956-byte target ELF, full original, namespace/grant/routing preservation, and product delta receipts remain unchanged. This test increments integration evidence; it does not establish complete catalog adoption, hardware operation, private feature parity, or full product admission.

Independent review reproduced all six scenarios and accepted the bounded increment. It checked 2,408 unchanged source hashes and exact equality of the compiled Stopwatch inputs to the published Utilities pin. The acceptance receipt is `independent-review/acceptance-ede5436f.json`, SHA-256 `7cbbb9f47729f059e7332aabb2b4b2700ff8ee691f770fc38ace32f4e6a831bb`. LeakSanitizer was not enabled; the sanitizer claim is ASan/UBSan.

## Reproduction and CI

Run `scripts/test_resident_stopwatch_home.py` with the exact Runtime and Utilities checkouts, owning Watch source, and the overview/faces SDK directories produced by `build_shared_home.py`. Required arguments are `--runtime`, `--utilities`, `--watch`, `--display-sdk`, `--faces-sdk`, and a fresh `--output`; repeat with `--sanitize`. Complete command lines are retained in each receipt.

The existing `shared-home-complete.yml` workflow executes both modes after its native Home build. It checks out `StopwatchUtilities` at the exact published current source separately from the unchanged historical `WatchUtilities` native build dependency. The added path filters cover the runner and fixtures.

## Evidence and development history

The sibling `stopwatch-home-integration-20261214` directory retains original normal/sanitized receipts, command logs, independent review, and an indexed hash inventory. The owning receipt SHA-256 values are `d317ee99e0d6920b5af14f54c91bfc37ff6f5cc01f54d9072d741406c49c5e52` (normal) and `40524d1b5af78e9d43482a021fb5d2d6a9a43de8923886097bb0048da99521ce` (sanitized).

Earlier development failures remain separately labeled as unqualified fixture diagnostics. They identified a loader-scope expectation, an overbroad POLL subscription fence, an omitted separate provider/storage fence, an incorrect realtime capability spelling, a missing owning boot-effect object, and an artificial unbounded stream of pressed Back edges. The diagnostic-only backtrace used an instrumented temporary copy to locate the realtime-context refusal; that copy was never the qualified controller. The final runs compile the original owning source unchanged and use a physical Back down/held/release sequence. None of those development results is a production pass or a production defect claim.
