# C3 differential-drive rover

The ESP32-C3 SuperMini drives the front and rear wheels together on each side. The Rover GUI sends motion through the authenticated BiomeRTE `device.outputs.stream:1` lease for `stepper.c3.146393940f28`. Firmware build `rover-drive.2` uses 250 Hz PWM at 95% duty.

| Wheels | Signal pin |
| --- | --- |
| Left forward | GPIO0 |
| Right forward | GPIO1 |
| Left reverse | GPIO3 |
| Right reverse | GPIO10 |

The C3 starts with all four outputs low. Before USB provisioning its radio stays off. After provisioning it joins the configured network in station mode and only a current authenticated BiomeRTE stream can enable an output. Losing the stream or reaching the command deadline stops the drive. Opposite directions have at least 4 ms of neutral time. The HTTP listener exposes read-only diagnostics on `/version`, `/socket-status`, and the authenticated `/api/drive-state`. The local demo access point, browser controls and sequence recorder have been removed.

## Build, USB install and provision

Run `pio run -d firmware/esp32c3-rover-drive` from the repository root. The pinned environment produces two OTA app slots, a C3 bootloader, the default 4 MB partition table and the app. A normal PlatformIO USB upload (`pio run -d firmware/esp32c3-rover-drive -t upload --upload-port PORT`) preserves the network settings, device key and placement fence in NVS. Never erase the board as part of an upgrade. USB installer bundles can also flash the separate images at the offsets recorded in their manifest.

Open USB serial at 115200 baud. Provision using `PROVISION<TAB>SSID<TAB>Wi-Fi password<TAB>OTA password<newline>`. The OTA password is 24–32 characters. The board confirms with `STEP_PROVISION_OK` and reboots. It reuses those settings across OTA and USB upgrades. The `INFO` command returns the release, LAN address and mDNS hostname. For subsequent OTA updates, run `ota.py --check` and then `ota.py` from the extracted C3 USB package on the provisioned Mac. The updater authenticates the board and confirms the newly booted application. OTA suspends the drivetrain.

## BiomeRTE enrollment and stream

The module creates its own RSA identity in NVS and submits a provider pairing request. `SOCKET` on USB returns the phase, resource and public fingerprint. Compare that fingerprint with the pending commissioning candidate before approving its provider scopes: cap.offer, provider.poll, cap.fenced, stream.attach, offer:device.outputs.stream:1 and resource:stepper.c3.146393940f28. The provider advertises a control lane, receives a leased TLS WebSocket grant, and accepts the managed server's neutral placement challenge before motion. Disconnect, reboot and OTA reset the active drive intent. Each authenticated frame has a UTC issue and expiry time, a strictly increasing sequence and a maximum one-second lifetime.

The managed stream's `outputs.fenced_mask` uses four logical bits. Combinations describe chassis yaw while translating. The physical executor checks its applied GPIO mask before acknowledging the corresponding logical mask. Before managed adoption the commissioning field `outputs.mask` uses the same logical inputs. A zero mask stops either path. Conflicting directions are rejected.

| Managed input | Wire mask | Applied GPIO mask (GPIO0/1/3/10) |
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

The surveyed stationary-scan workflow brackets acquisitions with signed reads of `/api/drive-state` on the board’s mDNS hostname. Each fresh response attests the boot nonce, current physical outputs and a counter that increments at every electrical transition including command expiry and reversal. Opposing or expired inputs, a new boot, and incomplete reads cannot establish a continuous idle window. This describes motor commands, not wheel encoder feedback.
