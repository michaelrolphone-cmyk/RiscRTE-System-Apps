"""USB commissioning must bind the hardware-reported firmware to the selected release."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch


source = Path(__file__).resolve().parents[2] / "firmware/rover-usb/install.py"
spec = importlib.util.spec_from_file_location("rover_installer", source)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class DriveCommissioning(unittest.TestCase):
    def run_installer(self, observed, expected, folder):
        import serial

        device = MagicMock()
        device.readline.side_effect = [
            f"STEP_INFO {observed} 192.0.2.2 rover-step-280f94 app1\n".encode(),
            (f"STEP_SOCKET phase=awaiting-control-session resource={installer.DRIVE_RESOURCE} "
             f"actor={'1'*64} connected=0 clock=1\n").encode(),
        ]
        with patch.object(serial, "Serial") as port, patch.object(installer.Path, "home", return_value=folder), \
                patch.object(installer, "PROFILE", folder / "provision.json"), patch.object(installer.time, "sleep"):
            port.return_value.__enter__.return_value = device
            return installer.commission_drive("USB", expected)

    def test_usb_receipt_records_the_selected_running_build(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            self.assertTrue(self.run_installer("rover-drive.2", "rover-drive.2", folder))
            receipt = json.loads((folder / "drive-commissioning.json").read_text())
            self.assertEqual(receipt["firmware"], "rover-drive.2")
            self.assertEqual(receipt["resource"], installer.DRIVE_RESOURCE)
            self.assertEqual(receipt["fingerprint"], "1"*64)

    def test_prior_build_cannot_satisfy_a_new_installer(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with self.assertRaisesRegex(ValueError, "this installer expects rover-drive.2"):
                self.run_installer("rover-drive.1", "rover-drive.2", folder)
            self.assertFalse((folder / "drive-commissioning.json").exists())


if __name__ == "__main__":
    unittest.main()
