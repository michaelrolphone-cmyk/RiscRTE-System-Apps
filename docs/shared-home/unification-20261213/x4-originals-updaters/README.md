# Exact OTA Update and App Store original inputs

This addendum adds two full original symbol inputs to the earlier 14-app checkpoint and Timecard/Buttons addendum. It changes no selected ELF, manifest, route, grant, resident role, storage reserve or firmware. It brings the verified new inputs to 18.

| App | Version | Exact full/selected bytes | SHA256 |
| --- | --- | ---: | --- |
| ota_update | 1.2.15 | 214692 | ae943c75f793aa4fef91c04c85eb5dab8aeb68fea824beb4d18509d4d9da0175 |
| app_store | 1.5.1 | 220588 | c31b5f76ce8a098952234e0e0ac45b61bab8905dc1389c28790853aac46b97d1 |

Both complete link outputs match the historical selected files byte for byte. The build uses the public System c3d3aad standard updates builder, Runtime f541fdf resident SDK, its pinned native-time 274bc66 SDK and tagged alarm e801723 headers, and the already qualified GCC 8.4 compiler. No new application or product build is selected.

The historical CLI was reconstructed from the public owning recipe and selected-symbol evidence. Its first pass used a newer Runtime SDK with a 72-byte API. The selected binaries retain a 68-byte custody object; switching only to the unmodified earlier public SDK exactly reproduces both files. The failed first comparison remains in records, so a near match is never substituted for custody.

Every recorded System source hash and all native-time, resident and tagged-alarm SDK hashes were checked against their exact Git objects. The unchanged resident checker reports role 2 and no embedded Quick renderer for both explicit originals.

Settings 1.3.29, Battery 1.1.19 and Reader 0.1.9 still lack accepted original input evidence. The strict full assembly still stops at Settings before later checks. Full product admission and hardware acceptance remain unproven.
