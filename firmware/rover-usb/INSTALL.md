# Install on the rover's Mac

The accompanying BOARD.md identifies the module and its pinout. Extract each board's ZIP to a separate directory. The Riverhouse and device credentials are already staged in the Mac account under `~/Library/Application Support/BiomeRTE/rover-replacement/provision.json`. Use the Mac's existing Python at `~/miniconda3/bin/python3`; it has esptool, pyserial and esp-idf-nvs-partition-gen.

1. Connect the selected board through a data-capable USB cable. Identify its serial port with `~/miniconda3/bin/python3 -m serial.tools.list_ports -v`.
2. In the extracted directory run `~/miniconda3/bin/python3 install.py --prepare` to verify the images and private provisioning.
3. Run `~/miniconda3/bin/python3 install.py --port /dev/cu.YOUR_PORT` to flash and provision the connected board. For boards requiring manual download mode, hold BOOT, tap RESET and release BOOT, then repeat the command.
4. On the C3 the installer checks the commissioned MAC before writing. It keeps the existing identity and fence in NVS, provisions over the USB console and matches the physically observed fingerprint to the controller candidate. If enrollment is pending after installation, run `~/miniconda3/bin/python3 install.py --commission --port /dev/cu.YOUR_PORT` after the drive joins Riverhouse. Exit code 3 means USB firmware is present and enrollment is pending. If the Mac owner login is unavailable, the installer writes the physically observed public fingerprint and exact approval arguments to `~/Library/Application Support/BiomeRTE/rover-replacement/drive-commissioning.json` for an authenticated BiomeRTE operator.
5. The S3 installer writes the station credentials, admin credential, authenticated receiver and OTA recovery key to NVS at 0x9000. The receiver ID is rover-gimbal-s3. After restart, check increasing front JPEG and 8×8 samples in the Rover GUI.

The release includes firmware.bin as the application-only OTA image. The manifest records all USB component hashes and the source revision. Use the updater for that board in BOARD.md. Later OTA uploads preserve the provisioned network and device identity.
