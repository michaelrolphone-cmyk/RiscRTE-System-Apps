#!/usr/bin/env python3
"""Build a per-board USB installer from the exact PlatformIO release outputs."""
import argparse
import hashlib
import json
import re
import shutil
import struct
import tempfile
import zipfile
from pathlib import Path

def package(args):
    here = Path(__file__).resolve().parent
    chip_id, capacity = {"esp32c3": (5, 4<<20), "esp32s3": (9, 16<<20)}[args.chip]
    app = (args.build / "firmware.bin").read_bytes()
    boot = (args.build / "bootloader.bin").read_bytes()
    for image in (app, boot):
        if (len(image) < 56 or image[0] != 0xe9 or int.from_bytes(image[12:14], "little") != chip_id or
                image[23] != 1 or hashlib.sha256(image[:-32]).digest() != image[-32:]):
            raise ValueError("Bad ESP executable or wrong chip")
    version_pattern = rb"rover-drive\.[0-9]+(?:[.-][a-z0-9]+)*" if args.chip == "esp32c3" else rb"[0-9]+\.[0-9]+-front-gimbal\.[0-9]+(?:[.-][a-z0-9]+)*"
    releases = set(re.findall(rb"(?<![a-zA-Z0-9._-])(" + version_pattern + rb")\x00", app))
    if len(releases) != 1:
        raise ValueError("No unambiguous rover release identity in application")
    release = releases.pop().decode("ascii")
    if len(boot) > 0x8000 or args.boot_app0.stat().st_size != 0x2000:
        raise ValueError("Boot images exceed release layout")
    table = (args.build / "partitions.bin").read_bytes()
    entries = {}
    for i in range(0,len(table),32):
        entry=table[i:i+32]
        if entry[:2] == b"\xeb\xeb":
            if hashlib.md5(table[:i]).digest() != entry[16:]:
                raise ValueError("Bad partition table checksum")
            break
        magic, kind, sub, start, size, _, _ = struct.unpack("<HBBII16sI",entry)
        if magic != 0x50aa or not size or start+size>capacity:
            raise ValueError("Invalid partition table")
        entries[kind,sub]=(start,size)
    else:
        raise ValueError("Partition checksum missing")
    if (entries[1,2] != (0x9000,0x5000) or entries[1,0] != (0xe000,0x2000) or
            entries[0,16][0]!=0x10000 or min(entries[0,16][1],entries[0,17][1])<len(app)):
        raise ValueError("Release images do not fit the required USB and OTA layout")
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        for name in ("bootloader.bin","partitions.bin","firmware.bin"):
            shutil.copyfile(args.build/name,d/name)
        shutil.copyfile(args.boot_app0,d/"boot_app0.bin")
        for name in ("install.py", "ota.py"):
            shutil.copyfile(here/name, d/name)
        ota_source = here.parent/"esp32cam-rear-lidar"
        for name in ("upload_ota.py", "check_ota_image.py", "rear_udp_ota.py"):
            shutil.copyfile(ota_source/name, d/name)
        shutil.copyfile(here/"INSTALL.md",d/"INSTALL.md")
        shutil.copyfile(args.board_notes,d/"BOARD.md")
        hashes={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(d.glob("*.bin"))}
        (d/"manifest.json").write_text(json.dumps(dict(chip=args.chip, source=args.revision, release=release, sha256=hashes),indent=2)+"\n")
        (d/"SHA256SUMS").write_text("".join(f"{v}  {k}\n" for k,v in hashes.items()))
        args.archive.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(args.archive, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(d.iterdir()):
                info=zipfile.ZipInfo(f.name,(2026,1,1,0,0,0))
                info.external_attr=(0o100755 if f.suffix==".py" else 0o100644)<<16
                z.writestr(info, f.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    print(args.archive,hashlib.sha256(args.archive.read_bytes()).hexdigest())

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chip",choices=("esp32c3","esp32s3"),required=True)
    p.add_argument("--revision",required=True)
    for name in ("build","boot-app0","board-notes","archive"):
        p.add_argument("--"+name,required=True,type=Path)
    package(p.parse_args())
