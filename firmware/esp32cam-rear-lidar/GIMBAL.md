# Driving rover front gimbal

Use the FORIOT ESP32-S3-CAM N16R8 target from the previous front camera, with 16 MB flash and 8 MB octal PSRAM. The XiaoR Geek B0DG8QCP58 pan/tilt assembly has two SG90-class servos. Center both horns with the camera facing forward and level. Aim the VL53L5CX straight ahead immediately below the camera. Keep the microSD slot empty because compatible boards connect its clock to GPIO39.

| Connection | ESP32-S3 GPIO or rail |
|---|---|
| VL53L5CX SDA | GPIO41 |
| VL53L5CX SCL | GPIO42 |
| VL53L5CX LPn / LP | GPIO21 |
| VL53L5CX power and ground | 3V3 and GND on a 3.3 V carrier |
| VL53L5CX INT | Unconnected; firmware polls data-ready |
| Pan servo signal | GPIO1 |
| Tilt servo signal | GPIO39 |
| Both servo red power leads | Regulated external 5 V servo rail |
| Both servo brown/black ground leads | Servo rail ground, connected to ESP32 ground |

The servo power rail must supply both servos under load. Use 3.3 V I²C levels. Follow the breakout schematic for I2C_RST (the SparkFun board has a pulldown). Camera SCCB uses its own hardware I²C controller. The ToF starts at 0x29 after power-on and moves to 0x2b. The program samples an 8×8 grid at 5 Hz. The camera requests 1280×720 JPEG at 5 fps. Video and range data have independent bounded outgoing sockets.

## AHRS expansion

Leave the following wiring unpopulated until the AHRS is selected. Mount a future body AHRS on the chassis. An AHRS on the moving bracket would measure both chassis and gimbal rotation.

| Option | Future connections |
|---|---|
| Stratux AHRS v1.1 | Share GPIO41 SDA and GPIO42 SCL with ToF. Pi physical pin 3 = SDA, pin 5 = SCL. Power/ground follow the existing [Stratux board guide](../esp32cam-rtsp-radio/AHRS.md). Expected sensor addresses 0x68/69, 0x0c, 0x76/77. |
| BNO08x SPI | Reserve SCK 14, MOSI/SA0 2, MISO/SDA 47, CS 40, INT 3, RST 38. Supply 3V3, GND, PS0 and PS1 high on the GY-BNO08x. GPIO3 is a strapping pin. Use the previously qualified GPIO38 reset wiring with the SD slot empty. |

This image leaves the AHRS pins idle. Native USB GPIO19/20 and programming UART GPIO43/44 remain available.

## Build, enrollment and update

Install `platformio==6.1.19` and `intelhex==2.3.0` in the build environment. Run `python firmware/esp32cam-rear-lidar/prepare.py --rover-gimbal --output /tmp/rover-camera-build --build` from the repository. Verify it with `python firmware/esp32cam-rear-lidar/check_ota_image.py /tmp/rover-camera-build --rover-gimbal`.

The firmware image contains no per-unit secrets. The USB installer writes an ESP NVS partition at 0x9000, size 0x5000. The following names are literal NVS namespaces and keys.

| Namespace | Keys |
|---|---|
| rover-factory | ssid and password for the Wi-Fi station, admin for the HTTP user admin. Use a 12–31 byte admin secret. All three are strings. |
| rover-push | host and token strings, port as u16. The sensor and JPEG workers authenticate to the Rover receiver on /sensors and /camera using the same token. |
| rear-ota | key, a 64-character lowercase hex string used by the authenticated OTA recovery service. |

Program the bootloader at 0x0, partition table at 0x8000, private NVS at 0x9000, OTA initialization image at 0xe000 and application at 0x10000. Keep per-unit NVS images private. Later updates use the app alone with the enrolled recovery key. Run `python firmware/esp32cam-rear-lidar/upload_ota.py HOST rover-gimbal-s3 BUILD_DIR IMAGE_SHA256 --rover-gimbal --recovery-key-file KEYFILE`. Successful verification requires the expected image, changed boot/partition and confirmed camera/sensor stream progress.

## Gimbal operation and mapping

The authenticated HTTP interface provides GET and POST at /api/gimbal. The sensor WebSocket accepts the same fields plus type=gimbal and a request id. Send pan_deg and tilt_deg together (whole degrees) for a manual aim, enabled=true to start a scan, or enabled=false to hold the current aim.

With the commissioned rover facing forward, positive commanded pan turns the head toward the rover’s left. Positive commanded tilt points it down. The Rover GUI’s live camera view shows physical left and right. It mirrors the native JPEG horizontally for this mounting, so a landmark on the rover’s right appears on the left in the native JPEG.

The VL53L5CX sends zones in native order. For zone `z`, the column is `z % 8` and the row is `z // 8`. With the head level and centered, increasing column points toward the rover’s left and increasing row points up. Use these directions when placing native ranges in the chassis frame. The GUI’s camera mirror applies only to image display.

Release 1.0-front-gimbal.2 starts its scan at neutral and covers 169 distinct aims. Pan runs from −60° to +60° in 10° steps and tilt from −30° to +30° in 5° steps. The head sweeps back and forth along rows and returns along the boundary. Each of the 170 stops differs from its neighbor by one step on one axis, including the transition between cycles. A boundary pose is visited twice. Each position allows 1.2 s of settled dwell after the travel, settling and exposure guard. A complete cycle takes about 4½ minutes.

The authenticated gimbal status and command receipts include a raster object with the planned geometry and dwell. During a scan, step is the zero-based stop number starting at neutral. The mapper counts actual distinct settled LiDAR views independently. Repeating Start retains scan progress. A manual aim stops the scan.

### Watchdog diagnostics

Release `1.0-front-gimbal.3-diag1` preserves the `.2` raster, servo timing, watchdog settings, partitions and private enrollment. Authenticated `GET /api/rear` adds `diagnostics` (`rover.gimbal.diagnostics/1`). Its current identity includes the same stream boot ID, source revision/dirty flag and exact ELF SHA-256. After a qualifying reset, the immutable previous snapshot includes its own boot/build identity and independently checked gimbal, ToF and camera operation markers. The first diagnostic boot normally has no qualified previous record.

Markers use fixed RTC words with checksums and commit barriers. Gimbal markers run under the existing servo mutex; ToF and capture each have a separate single task owner. Marker writes allocate nothing, add no locks or I/O, and do not read a clock. Unwritten, torn or corrupted records remain unavailable. Power-on, brownout, external and unknown resets do not qualify retained data.

A marker identifies the last entered instrumented operation; `idle` means the last instrumented call returned. Neither proves the faulting program counter or that the task/system was idle: an interrupt or another core may be responsible. Preserve the exact ELF and capture the existing 115200-baud panic/backtrace output when available. The current partition table has no core-dump partition. Do not treat a phase alone as a causal diagnosis or disable the interrupt watchdog.

### Optional interrupted-context capture (`.3-diag2`)

This candidate adds an IWDT-only RTC record at the guarded IDF 4.4.7 `esp_panic_handler` boundary. The SDK has already selected the offending core and stalled its peer. An IRAM wrapper validates aligned internal-RAM spans for the panic description and Xtensa exception frame, checks that the IWDT pseudo cause agrees with the core, and stores PC, PS, A0–A15, SAR, EXCCAUSE, EXCVADDR and loop registers. It does not walk the stack or dereference saved register values. The SDK leaves `panic_info_t.addr` unset for this pseudo exception, so the captured PC comes from `XtExcFrame.pc`.

The 124-byte RTC record commits last, carries a checksum bound to the existing exact boot/source/ELF header, and preserves the first panic entry. `/api/rear` reports it only after an interrupt-watchdog reset with a valid matching prior header. Unwritten, torn, corrupt, mismatched and cold-boot records remain unavailable. A fault before initialization, before this SDK boundary, or during the copy can still produce no usable record. The captured PC identifies the interrupted context, not necessarily the origin of a lock dependency or the complete causal backtrace.

The wrapper always delegates to the original handler with the original argument and preserves its reset/debug-return behavior; the Xtensa windowed ABI can express that final delegation as call plus return. No watchdog, partition, GPIO, scan or normal streaming policy changes are made. All panic-path operations are fixed loads, arithmetic and stores without clocks, allocation, I/O or locks.

`check_panic_capture.py` binds the private ABI to exact SDK/archive bytes and checks the **finished firmware ELF**, including the SDK-to-wrapper call, the sole wrapper-to-original call, IRAM code and literal pools, and RTC/DRAM storage. It rejects additional undefined helper dependencies. It writes `panic-capture-link.json` after a successful link. Keep this receipt with the exact ELF/map/disassembly.

`test_gimbal_diagnostics.py` exercises the actual hook with controlled panic inputs and confirms original-handler delegation, frame validation, first-entry retention, integrity and boot separation. `test_panic_link.py --reference-elf <verified-ELF> --reference-sha256 <hash>` additionally compiles for the real S3 and links the actual pinned SDK panic objects in a **non-runnable boundary fixture**, rejecting unwrapped calls, wrong storage and extra helpers. That fixture is not an application or a substitute for the finished firmware gate or an observed hardware panic.

The firmware publishes the commanded angle, source, timestamp and settled state with each range sample. Settling includes movement time and one 200 ms integration period. A moving or temporally ambiguous exposure carries settled=false. Screw positions, horn indexing and gear backlash affect actual pointing. The sensors provide no gimbal angle feedback. Chassis-relative mounting offsets and angle calibration must come from the physical assembly.

- [VL53L5CX breakout wiring](https://learn.sparkfun.com/tutorials/qwiic-tof-imager---vl53l5cx-hookup-guide/hardware-overview)
- [Gimbal listing](https://www.amazon.com/dp/B0DG8QCP58)
