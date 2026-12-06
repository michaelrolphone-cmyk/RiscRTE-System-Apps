# C3 differential-drive rover

This ESP32-C3 SuperMini is the driving rover's traction controller. Each side drives its front and rear wheels together. It runs the original four-channel captive portal, local sequence recorder, ArduinoOTA, and the authenticated BiomeRTE device.outputs.stream:1 provider. The MAC-derived resource for the commissioned board is `stepper.c3.146393940f28`. Firmware build ID is `rover-drive.1`.

| Portal position | Wheels | Signal pin |
| --- | --- | --- |
| Top left | Left forward | GPIO0 |
| Top right | Right forward | GPIO1 |
| Bottom left | Left reverse | GPIO3 |
| Bottom right | Right reverse | GPIO10 |

The portal and managed drive both default to 250 Hz and 95% duty. The portal lets the operator adjust PWM on the next press. Release stops the channel, and a missing browser renewal stops it within 600 ms. The output executor breaks opposite directions for at least 4 ms before reversal. It rejects a second direction on an active side and gives fresh socket commands precedence over local holds.

## Build, USB install and provision

Run `pio run -d firmware/esp32c3-rover-drive` from the repository root. The pinned environment produces two OTA app slots, a C3 bootloader, the default 4 MB partition table and the app. A normal PlatformIO USB upload (`pio run -d firmware/esp32c3-rover-drive -t upload --upload-port PORT`) preserves the network settings, device key and placement fence in NVS. Never erase the board as part of an upgrade. USB installer bundles can also flash the separate images at the offsets recorded in their manifest.

Open USB serial at 115200 baud. Provision using `PROVISION<TAB>SSID<TAB>Wi-Fi password<TAB>OTA password<newline>`. The OTA password is 24–32 characters. The board confirms with `STEP_PROVISION_OK` and reboots. It reuses those settings across OTA and USB upgrades. The `INFO` command returns the release, LAN address and mDNS hostname. For subsequent OTA uploads, use Arduino espota.py with that hostname, port 3232, the private OTA password and the application-only firmware.bin. OTA pauses all motor output.

The recovery access point is named Rover-Step. Send `PORTAL` over USB for its device-specific password. Connect to the AP and visit 192.168.4.1. The AP credential and Wi-Fi credentials are stored on the device and excluded from version control.

## BiomeRTE enrollment and stream

The module creates its own RSA identity in NVS and submits a provider pairing request. `SOCKET` on USB returns the phase, resource and public fingerprint. Compare that fingerprint with the pending commissioning candidate before approving its provider scopes: cap.offer, provider.poll, cap.fenced, stream.attach, offer:device.outputs.stream:1 and resource:stepper.c3.146393940f28. The provider advertises a control lane, receives a leased TLS WebSocket grant, and accepts the managed server's neutral placement challenge before motion. Disconnect, reboot and OTA reset the active drive intent. Each authenticated frame has a UTC issue and expiry time, a strictly increasing sequence and a maximum one-second lifetime.

The managed stream's `outputs.fenced_mask` uses four logical bits. Combinations describe chassis yaw while translating. The physical executor checks its applied GPIO mask before acknowledging the corresponding logical mask. Before managed adoption the commissioning field `outputs.mask` uses the same logical inputs. A zero mask stops either path. Conflicting directions are rejected.

| Managed input | Wire mask | Applied GPIO mask in portal order |
| --- | ---: | ---: |
| Stop | 0 | 0 |
| Forward | 1 | 3 |
| Reverse | 2 | 12 |
| Left | 4 | 6 |
| Right | 8 | 9 |
| Forward and left | 5 | 2 |
| Forward and right | 9 | 1 |
| Reverse and left | 6 | 4 |
| Reverse and right | 10 | 8 |

Run `BIOMERTE_REPO=/path/to/BiomeRTE python3 test/rover_c3_drive/check_protocol.py` with the host dependencies, a C++ compiler and libcjson. This covers every four-bit input, direction-change deadtime and the actual server's fence exchange against the firmware codec. The firmware began with the owner's step-ota.9 source archive.

The surveyed stationary-scan workflow brackets acquisitions with signed reads of `/api/drive-state` on the board’s mDNS hostname. Each fresh response attests the boot nonce, current physical outputs and a counter that increments at every electrical transition including local portal input. Opposing or expired inputs, a new boot, and incomplete reads cannot establish a continuous idle window. This describes motor commands, not wheel encoder feedback.
