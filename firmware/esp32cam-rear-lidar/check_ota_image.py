"""Check that the built rear update is a complete ESP image for both application slots."""

import argparse
import csv
import hashlib
import json
import struct
from pathlib import Path


def rear_release(reset_gpio38=False, spider_front_lidar=False, rover_gimbal=False):
    if rover_gimbal:
        return '1.0-front-gimbal.3-diag1'
    variant = json.loads(Path(__file__).with_name("manifest.json").read_text())["variant"]
    return variant + ("-rst38" if reset_gpio38 else "") + ("-spider" if spider_front_lidar else "")


def check_image(build_dir, release, factory=False):
    packaged = (build_dir / "firmware.bin").is_file() and (build_dir / "manifest.json").is_file()
    binary = "firmware.bin" if packaged else ".pio/build/esp32cam_s3_wroom_n16r8/firmware.bin"
    image = (build_dir / binary).read_bytes()
    version = release + ("-factory" if factory else "")
    if len(image) < 56 or image[0] != 0xE9 or version.encode() + b"\0" not in image:
        raise ValueError(f"Missing ESP application header or rear version {version}")
    if b"rear-ota-enter-v1 \0" not in image or b"rear-ota-status-v1\0" not in image:
        raise ValueError("The image is missing the rear OTA recovery control paths")
    if b'"ota_datagrams":' not in image:
        raise ValueError("The image is missing resumable rear OTA support")
    # Arduino's upload image ends with its ESP image SHA-256, enabled by the
    # hash-appended flag in the extended image header.
    if image[23] != 1 or hashlib.sha256(image[:-32]).digest() != image[-32:]:
        raise ValueError("Incomplete or corrupt ESP application image")

    if packaged:
        slots = {}
        table = (build_dir / "partitions.bin").read_bytes()
        for offset in range(0, len(table), 32):
            magic, kind, subtype, start, size = struct.unpack_from("<HBBII", table, offset)
            if magic == 0xEBEB and table[offset+16:offset+32] == hashlib.md5(table[:offset]).digest():
                break
            if magic != 0x50AA:
                raise ValueError("Invalid packaged ESP partition table")
            if kind == 0 and subtype in (16, 17):
                slots[f"ota_{subtype-16}"] = (start, size)
        else:
            raise ValueError("Packaged ESP partition checksum missing")
    else:
        partition_path = build_dir / "partitions/rear-ota.csv"
        with partition_path.open() as source:
            rows = [r for r in csv.reader(source) if r and not r[0].startswith("#")]
        slots = {row[2]: (int(row[3], 0), int(row[4], 0)) for row in rows if row[1] == "app"}
    if set(slots) != {"ota_0", "ota_1"}:
        raise ValueError("The rear device requires two OTA slots")
    first, second = sorted(slots.values())
    if first[0] + first[1] > second[0] or len(image) > min(first[1], second[1]):
        raise ValueError("Update cannot be stored independently in either OTA slot")
    return image


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--factory", action="store_true")
    parser.add_argument("--reset-gpio38", action="store_true", help="Check the GPIO38 reset profile")
    parser.add_argument("--spider-front-lidar", action="store_true")
    parser.add_argument("--require-bno-trial", action="store_true")
    parser.add_argument("--rover-gimbal", action="store_true")
    args = parser.parse_args()
    version = rear_release(args.reset_gpio38, args.spider_front_lidar, args.rover_gimbal) + ("-factory" if args.factory else "")
    check_image(args.build, version + ("-imu-trial" if args.require_bno_trial else ""))
