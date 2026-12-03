#!/usr/bin/env python3
"""Package the preserving USB migration and subsequent network release together."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

from upload_relay6ch_ota import image_info

ROOT = Path(__file__).resolve().parents[1]
PROFILE = 'waveshare-esp32-s3-relay-6ch'
VERSION = '2.2.1'
PREFIX = 'biomerte-relay6ch-v' + VERSION


def digest(data):
    return hashlib.sha256(data).hexdigest()


def head(path):
    return subprocess.check_output(['git', '-C', str(path), 'rev-parse', 'HEAD'], text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--usb-image', type=Path, required=True)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    out = args.output
    out.mkdir(exist_ok=True, parents=True)
    if json.loads((args.build / 'project_description.json').read_text())['project_version'] != VERSION:
        raise ValueError('Unexpected relay release version')
    components = []
    initial = bytearray(b'\xff' * 0x800000)
    for source, name, offset, limit in [
            (args.build / 'bootloader/bootloader.bin', 'bootloader.bin', 0, 0x8000),
            (args.build / 'partition_table/partition-table.bin', 'partitions.bin', 0x8000, 0x1000),
            (args.usb_image, PREFIX + '-usb-application.bin', 0x50000, 0x300000)]:
        data = source.read_bytes()
        if not 0 < len(data) <= limit:
            raise ValueError(f'Unexpected {name} length')
        if name == 'bootloader.bin' and (data[0] != 0xe9 or data[12:14] != b'\x09\x00'):
            raise ValueError('Expected ESP32-S3 bootloader')
        (out / name).write_bytes(data)
        initial[offset:offset + len(data)] = data
        components.append({'asset': name, 'offset': offset, 'size_bytes': len(data), 'sha256': digest(data)})
    bootstrap = {**components[-1], **image_info(args.usb_image.read_bytes())}
    data = (args.build / 'riscrte_relay6ch.bin').read_bytes()
    release = {'asset': PREFIX + '-application.bin', **image_info(data)}
    if bootstrap['version'] != VERSION + '-usb' or release['version'] != VERSION:
        raise ValueError('Both distinct USB bootstrap and OTA release images are required')
    (out / release['asset']).write_bytes(data)
    initial_name = PREFIX + '-initial.bin'
    (out / initial_name).write_bytes(initial)
    profile = ROOT / 'profiles' / PROFILE
    for name in ('README.md', 'catalog.json', 'biomerte-capabilities.json', 'biomerte-setup.example.json',
                 'biomerte-controller-setup.json'):
        shutil.copy2(profile / name, out / name)
    for name in ('bootstrap_relay6ch_ota.py', 'upload_relay6ch_ota.py', 'refresh_relay6ch_ota.py'):
        shutil.copy2(ROOT / 'scripts' / name, out / name)
    shutil.copy2(ROOT / 'LICENSE', out / 'SYSTEM-APPS-LICENSE')
    shutil.copy2(args.runtime / 'LICENSE', out / 'RUNTIME-LICENSE')
    manifest = {
        'profile': PROFILE, 'version': VERSION, 'chip': 'esp32s3', 'flash_bytes': len(initial),
        'requires_psram': False, 'flash_mode': 'dio', 'flash_frequency_mhz': 40,
        'initial_image': {'asset': initial_name, 'offset': 0, 'first_install_only': True,
                          'replaces_saved_data': True, 'sha256': digest(initial)},
        'components': components, 'usb_bootstrap': bootstrap, 'ota_application': release,
        'sources': {'apps': head(ROOT), 'runtime': head(args.runtime)},
        'qualification': {'target_compiled': True, 'hardware_tested': False},
    }
    (out / 'flash-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    with zipfile.ZipFile(out / (PREFIX + '-install.zip'), 'w', zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(out.iterdir()):
            if file.is_file() and file.suffix != '.zip' and file.name != 'SHA256SUMS':
                archive.write(file, file.name)
    (out / 'SHA256SUMS').write_text(''.join(
        digest(file.read_bytes()) + '  ' + file.name + '\n'
        for file in sorted(out.iterdir()) if file.is_file() and file.name != 'SHA256SUMS'))


if __name__ == '__main__':
    main()
