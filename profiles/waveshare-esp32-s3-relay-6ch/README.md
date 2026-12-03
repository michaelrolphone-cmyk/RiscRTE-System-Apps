# BiomeRTE Wi-Fi firmware for Waveshare ESP32-S3-Relay-6CH — 2.2.1

This firmware registers the board's physical relays and locally timed output
batches directly with BiomeRTE over Wi-Fi and HTTPS. The board can move between
networks; its device identity and resource name remain stable. It does not need
a USB connection to a Raspberry Pi, a Pi-side serial bridge, or a controller on
the same LAN.

The native provider uses the board's existing relay, RS-485, buzzer and RGB
drivers. Previously configured infrastructure roles keep their existing
credentials and service bindings. The legacy Channel Bus path no longer
advertises or executes this board's physical capabilities. A BiomeRTE-only
installation can use the Wi-Fi setup portal without legacy enrollment.

## Native capabilities

The five capabilities share one board resource, with capacity one. BiomeRTE
fences the resource before granting a lease; individual relays and batches
cannot execute concurrently through separate capability leases. Contract
names describe the operation, while the provider identity describes this board.

| Contract | Inputs | Physical outputs |
| --- | --- | --- |
| `relay.bank:1` | `channel`: 1–6; `on`: boolean | CH1–6 on GPIO1, 2, 41, 42, 45, 46 |
| `device.outputs.batch:1` | `steps`: array of frames | Relay bank, RGB and buzzer |
| `serial.rs485:1` | `baud, parity, stop_bits, tx_hex, rx_max, timeout_ms` | UART1, TX17/RX18 |
| `sound.buzzer:1` | `frequency_hz, duration_ms` | Buzzer on GPIO21 |
| `light.rgb:1` | `red, green, blue`: 0–255 | WS2812 on GPIO38 |

The native contract definitions are in `biomerte-capabilities.json`. Their
outputs are the board driver's direct result fields; there is no legacy
`output` wrapper. Relay results report commanded state and
`contact_feedback: false`: the board does not measure physical contacts.
Channels are numbered by the board. RC-car directions must be assigned from
the actual controller wiring; firmware does not guess that mapping.

### Batches

Each frame may contain `on` and `off` arrays of relay channels, `rgb`
as three bytes, `tone_hz` (zero stops the buzzer), and `wait_ms` after
applying the frame. Omitted outputs retain their state. The runner validates
the entire batch before I/O and applies requested off transitions before on
transitions. Timing runs on the ESP32 after one claimed BiomeRTE operation.

Existing bounds are 1–32 frames, 3,072 input bytes and 60,000 ms total waits.
On successful completion, final output states persist. Results include
`steps_completed`, `elapsed_ms`, per-frame `applied_at_ms` and
`relay_masks`, and final output state. A fence cancels an active batch and
clears its touched outputs before acknowledging new ownership. It does not
change unrelated channels.

A command to release all six relays and stop the buzzer has this input:

```json
{"steps":[{"off":[1,2,3,4,5,6],"tone_hz":0}]}
```

RS-485 retains its 1,200–115,200 baud range, none/even/odd parity, one or two
stop bits, 256-byte transmit and receive bounds, and 10–2,000 ms exchange
budget. It returns raw hexadecimal bytes. Buzzer bounds remain 100–10,000 Hz
and 1–5,000 ms. All relays and the buzzer start off on boot.

## Wi-Fi configuration and pairing

Use a 2.4 GHz Wi-Fi network with DNS and HTTPS access to the public gateway.
The first TLS connection also needs SNTP time sampling; the firmware uses
`pool.ntp.org` while UTC is unknown. A network that blocks time sampling can
prevent the initial pairing connection.

The existing captive setup portal remains at http://192.168.4.1 on the
`RiscRTE-Setup` access point (password `RiscRTE-Setup`). For an already configured board, release BOOT after normal startup, then hold
BOOT for three seconds to request setup. The firmware waits for active HTTP
and physical output work to quiesce before starting the portal. Holding BOOT
during reset selects the chip's ROM download mode instead.

Enter the Wi-Fi network and password. Choose the setup document for the
installation that is actually on the board:

### Preserving an existing 1.0.4 installation

For an already enrolled board, make a **private** setup document using the
current service credential from its existing private pairing file:

```json
{
  "format": "riscrte-setup/1",
  "credentials": {
    "<existing service credential_ref>": "<current private service credential>"
  },
  "biomerte": {
    "url": "https://biomerte-controller.cantikash.chatgpt.site/api/provider/call",
    "site": "f45540bf9910412680734d0613e84460",
    "realm": "site"
  }
}
```

Replace the two placeholders with the existing service credential reference
and its current value. Import this document through the local portal and
leave the existing role selection unchanged. Omit `policy` and relay
configuration: the board retains its saved infrastructure bindings, identity,
credentials and execution custody. Reimporting an old full policy can invoke
relay reconfiguration, which is unnecessary for this migration.

If legacy enrollment has not finished, use its full current private
`riscrte-setup/1` pairing document and add the same top-level `biomerte`
object. The existing bootstrap and custody checks still apply.

Keep either private document private; only the `biomerte` object is public.
The public native-only file is rejected when an existing participant, legacy
credentials, bootstrap data or pending custody are present. Existing
authorization checks for changing paired settings remain in force.

### Fresh BiomeRTE-only installation

For a board with no legacy enrollment or pending custody, import
`biomerte-controller-setup.json`. It is filled in for the existing public
controller and pinned to its site ID. To use another controller, start with
`biomerte-setup.example.json`:

```json
{
  "format": "biomerte-relay-setup/1",
  "biomerte": {
    "url": "https://your-controller.example/api/provider/call",
    "realm": "site"
  }
}
```

Optional `site` pins a specific controller site and optional `resource` names
the board resource. When omitted, enrollment supplies the site and the
resource defaults to `relay6ch.<device-MAC>`. These public setup documents
contain no owner token or private device key. Wi-Fi credentials remain in the
existing local setup journal. Both setup forms save that journal durably
before the native client adopts the configuration.

### Verify the device identity and approve pairing

After Wi-Fi connects, the board generates an RSA-2048 identity and stores it
in its own NVS namespace. It exports only the public key and fingerprint.
The gateway pairing endpoints create a candidate and accept proof of private
key possession; an owner must approve that exact fingerprint through
BiomeRTE's existing `pair.approve` operation. An unapproved candidate never
registers ready capability offers.

To read the generated identity over Wi-Fi, first let the saved setup connect
to the network and create its pairing candidate. Then hold BOOT for three
seconds after normal startup, reconnect to `RiscRTE-Setup`, open
http://192.168.4.1 and expand **BiomeRTE device identity**. Copy its exact
fingerprint and resource. Opening the portal before the first network
connection may show that key generation has not happened yet.

Inspect the identity without resubmitting credentials. The physical recovery
portal exits after 120 seconds with no active client, then rejoins the saved
network. Switch to an internet-connected owner session and approve only the
fingerprint you read from that board. The firmware retries pairing finish
automatically; its backoff can approach five minutes.

Grant the verified device only these scopes, substituting its exact resource:

```text
cap.offer
provider.poll
cap.fenced
provider.claim
provider.result
cap.status
offer:relay.bank:1
offer:device.outputs.batch:1
offer:serial.rs485:1
offer:sound.buzzer:1
offer:light.rgb:1
resource:relay6ch.<device-MAC>
```

An owner registers the five versioned contracts from
`biomerte-capabilities.json` with `cap.define`. The firmware then publishes
its own five offers after enrollment. Keep registration and physical readiness
separate: defining contracts alone does not make a board available.

## Execution and recovery

Signed native requests use RSA PKCS#1 v1.5 with SHA-256. The actor is the
SHA-256 fingerprint of the public key's DER SubjectPublicKeyInfo. Requests
contain the exact site, realm, request ID, operation and arguments; the native
controller validates signatures, current trust and scoped authority.

Before physical I/O, the firmware validates the capability inputs, persists
the resource fence and operation intent, and obtains `provider.claim`.
It persists the result before sending `provider.result`. A reset with
an unfinished durable intent yields an uncertain outcome instead of replaying
the effect. Lost claim or result acknowledgments are reconciled by operation
identity. Reconnection cannot restart an already attempted batch.

The firmware shares the existing HTTPS driver with the infrastructure agent
through explicit scheduling. Each HTTP owner finishes cleanup before the other
opens a request. Pairing, connection retries and native result reporting do
not depend on a serial link.

Configuration, identity and execution state are stored in native NVS.
Corrupt existing state fails closed; boot does not erase or format NVS.
The existing brownout detector and watchdog remain enabled.

## Controller gateway

The companion BiomeRTE change adds:

- `POST /api/provider/call` for signed provider operations;
- `POST /api/provider/pair/begin` and `/finish` for candidate enrollment;
- a controller-side adapter that forwards the original signed JSON without
  substituting owner authorization;
- optional `provider.poll limit` for the ESP32's bounded response buffer.

Pair approval and contract definition remain owner operations. The gateway
does not cache a successful authorization across revocation: every forwarded
provider request passes through current native signature and scope checks.

## Build, update and qualification

Pinned runtime:
`michaelrolphone-cmyk/RiscRTE@2747b5907b1af06882e90a5a8d7ca355b34a7abf`.

Pinned toolchain:
`espressif/idf:v6.1@sha256:81893c71bb5e570088901f21def8684c25cd2a9020281bd01b843a7655edb18c`.

Set `RISC_RUNTIME_ROOT` to that runtime checkout, source ESP-IDF 6.1, run
`python scripts/generate_relay6ch.py`, then configure and build:

```sh
idf.py -C firmware/waveshare-relay6ch -B relay-build \
  -D RISC_RUNTIME_ROOT="$RISC_RUNTIME_ROOT" -D RELAY6CH_USB_BOOTSTRAP=ON reconfigure
cmake --build relay-build -- -j2
cp relay-build/riscrte_relay6ch.bin relay-bootstrap.bin
idf.py -C firmware/waveshare-relay6ch -B relay-build \
  -D RISC_RUNTIME_ROOT="$RISC_RUNTIME_ROOT" -D RELAY6CH_USB_BOOTSTRAP=OFF reconfigure
cmake --build relay-build -- -j2
python scripts/package_relay6ch.py --build relay-build --usb-image relay-bootstrap.bin \
  --runtime "$RISC_RUNTIME_ROOT" --output delivery
```

Host gates are `scripts/test_infrastructure.sh`,
`scripts/test_biome_integration.sh`, `scripts/test_relay6ch.sh` and
`scripts/test_biome_node.sh`; run the latter two with and without `SANITIZE=1`. CI also verifies that regenerated factory
policy and provider pins match the committed files before compiling the
ESP32-S3 target.

The firmware uses an 8 MiB flash layout, DIO at 40 MHz, internal RAM and no PSRAM. The preserving USB updater detects 8 or 16 MiB of physical flash, backs up the entire device, and verifies that bytes above the 8 MiB layout stay unchanged.
The release package contains a factory bootstrap (2.2.1-usb), an OTA release
application (2.2.1), both host tools and a digest manifest. The distinct
image descriptors identify the serial and wireless installations independently.

### Migrate an enrolled factory-only board once

Keep the qualified package on the maintenance host. Pin its manifest from the
qualified build, match the serial device to the board MAC, and use a private
directory for the original flash backup and the per-board OTA key. A full
flash backup contains Wi-Fi credentials and controller identity.

```sh
umask 077
python3 bootstrap_relay6ch_ota.py --port "$BOARD_PORT" --mac "$EXPECTED_MAC" \
  --package "$PACKAGE" --manifest-sha256 "$MANIFEST_SHA256" \
  --backup-dir "$PRIVATE_BACKUP_DIR" --key-file "$PRIVATE_RELAY_KEY"
```

The preserving migration retains NVS at `0x9000` and PHY at `0x49000`.
The upgraded bootloader and partition table boot the factory application at
`0x50000`. Two additional 2 MiB application slots start at `0x350000` and
`0x550000`. OTA selection metadata and a per-device 32-byte secret occupy
their own sectors between PHY and the factory application. Keep the key and
protected backup on the maintenance host. The 8 MiB `*-initial.bin` image
is exclusively for a blank board and replaces saved data.

### Update an enrolled 2.2.0 or later board over station Wi-Fi

A board already running 2.2.0 or 2.2.0-usb has the OTA partitions and the
per-device key. Use its retained key directly with the 2.2.1 release
application. During maintenance, the 2.2.0 receiver needs its output stream
to close before accepting an update. A 2.2.1 receiver also accepts an idle,
neutral stream and still refuses active physical work. An HTTP 409 leaves the
original image running. Reconcile the original receipt and board state before
making a new transfer attempt.

For a previously migrated board still running the 2.2.0-usb factory slot
that cannot release its idle stream, the targeted USB refresh installs
2.2.1-usb in the same factory slot. Use the original 2.2.0 release package
and migration backup, the same device key, and a new private recovery directory.

```sh
python3 refresh_relay6ch_ota.py --original-package "$PREVIOUS_PACKAGE" \
  --original-manifest-sha256 "$PREVIOUS_MANIFEST_SHA256" --migration-dir "$PRIVATE_BACKUP_DIR" \
  --package "$PACKAGE" --manifest-sha256 "$MANIFEST_SHA256" --port "$BOARD_PORT" \
  --mac "$EXPECTED_MAC" --host "$BOARD_IP" --key-file "$PRIVATE_RELAY_KEY" \
  --recovery-dir "$PRIVATE_REFRESH_DIR"
```

The refresh checks the current Wi-Fi receiver, USB identity, installed factory
image and OTA selection before writing. It preserves the bootloader, partition
table, NVS, PHY, OTA selector, device key, and both application slots used by
Wi-Fi updates. Use its `--verify-only` option to resume postboot observation.
Then install the 2.2.1 production image over Wi-Fi using the command below.

Use `ota_application.asset` and its full-file `sha256` from the verified
release manifest. The receiver ID is `relay6ch.` followed by its twelve
lowercase MAC digits. The updater uses the board's station address and
port 3233. The relay status endpoint stays on port 80.

```sh
python3 upload_relay6ch_ota.py install "$BOARD_IP" --device "$DEVICE" \
  --key-file "$PRIVATE_RELAY_KEY" --image "$RELEASE_APP" --sha256 "$APP_SHA256" \
  --receipt "$NEW_RECEIPT"
python3 upload_relay6ch_ota.py verify --receipt "$NEW_RECEIPT"
```

The host authenticates the receiver-specific upload request with HMAC-SHA256
over the current nonce, recipient, image size and SHA-256. The host records its
intent before the first network write. After a restart or a lost response,
`verify` observes the original attempt without uploading again. Exit code 0
requires a fresh boot ID, the expected alternate slot, the expected version
and ESP application digest, and a confirmed trial. Exit code 3 retains a
pending observation that can be checked again using the same receipt.

Compiled images and host tests provide software evidence. Physical relay
motion, RS-485, waveform timing, memory under load and power-interruption
behavior require qualification on the actual board. Release manifests report
`hardware_tested: false` until such evidence is recorded.

Hardware reference: https://docs.waveshare.com/ESP32-S3-Relay-6CH
