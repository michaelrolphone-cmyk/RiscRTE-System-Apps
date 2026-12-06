#!/usr/bin/env python3
"""
GitHub Actions artifact-retention job: split verified archive into parts with receipts.
Usage: python3 split_verified_archive.py ZIP OUTPUT_DIR EXPECTED_SHA256
- Stream input in 384MB chunks.
- Create subfolders part-N for each nonempty chunk.
- Write raw bytes to part-N/chunk.bin.
- Compute per-part sizes and SHA-256.
- Verify total size and SHA-256 match expected.
- Re-read written chunks, verify combined digest/length.
- Write receipt.json in each part-N folder.
- Fail on errors or overwrite attempts.
"""

import hashlib
import json
import os
import sys


CHUNK_SIZE = 384 * 1024 * 1024  # 384 MiB




def sha256_bytes(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def main():
    if len(sys.argv) != 4:
        print("Usage: python3 split_verified_archive.py ZIP OUTPUT_DIR EXPECTED_SHA256", file=sys.stderr)
        sys.exit(1)

    zip_path = sys.argv[1]
    output_dir = sys.argv[2]
    expected_sha_hex = sys.argv[3].lower()

    if not os.path.isfile(zip_path):
        print(f"Error: ZIP file not found: {zip_path}", file=sys.stderr)
        sys.exit(1)

    with open(zip_path, "rb") as f_in:
        total_bytes = 0
        part_num = 0
        parts_info = []  # list of (part_dir, chunk_file, size, sha_hex)

        while True:
            data = f_in.read(CHUNK_SIZE)
            if not data:
                break
            total_bytes += len(data)
            part_num += 1
            part_dir = os.path.join(output_dir, f"part-{part_num}")
            chunk_file = os.path.join(part_dir, "chunk.bin")

            # Refuse overwrite of existing part dir or chunk file
            if os.path.isdir(part_dir):
                print(f"Error: Part directory already exists and will not be overwritten: {part_dir}", file=sys.stderr)
                sys.exit(1)
            if os.path.isfile(chunk_file):
                print(f"Error: Chunk file already exists and will not be overwritten: {chunk_file}", file=sys.stderr)
                sys.exit(1)

            os.makedirs(part_dir, exist_ok=False)  # fail if exists
            with open(chunk_file, "wb") as f_out:
                f_out.write(data)

            part_sha = sha256_bytes(data)
            parts_info.append((part_dir, chunk_file, len(data), part_sha.hex()))

        if not parts_info:
            print("Error: Input ZIP is empty", file=sys.stderr)
            sys.exit(1)

        # Check number of parts (1 to 4)
        num_parts = len(parts_info)
        if num_parts < 1 or num_parts > 4:
            print(f"Error: Number of parts ({num_parts}) must be between 1 and 4", file=sys.stderr)
            sys.exit(1)

        # Compute combined SHA-256 from written chunks by re-reading them in order
        combined_h = hashlib.sha256()
        for part_dir, chunk_file, _, _ in parts_info:
            with open(chunk_file, "rb") as f:
                while True:
                    data = f.read(CHUNK_SIZE)
                    if not data:
                        break
                    combined_h.update(data)

        computed_sha_hex = combined_h.hexdigest()
        expected_sha_bytes = bytes.fromhex(expected_sha_hex)
        computed_sha_bytes = combined_h.digest()

        if computed_sha_bytes != expected_sha_bytes:
            print(f"Error: SHA-256 mismatch. Expected {expected_sha_hex}, got {computed_sha_hex}", file=sys.stderr)
            sys.exit(1)

        # Build receipt data for each part
        ordered_part_numbers = [i + 1 for i in range(num_parts)]
        byte_lengths = [info[2] for info in parts_info]
        sha_hexs = [info[3] for info in parts_info]

        basename = os.path.basename(zip_path)

        receipt_data = {
            "input_basename": basename,
            "total_bytes": total_bytes,
            "original_sha256": expected_sha_hex.upper(),
            "chunk_size": CHUNK_SIZE,
            "ordered_part_numbers": ordered_part_numbers,
            "byte_lengths": byte_lengths,
            "sha256s": sha_hexs,
        }

        # Write receipt.json in each part-N folder
        for i, (part_dir, _, _, _) in enumerate(parts_info):
            receipt_path = os.path.join(part_dir, "receipt.json")
            with open(receipt_path, "w", encoding="utf-8") as f:
                json.dump(receipt_data, f, separators=(",", ":"))

        # Print compact final digest and size
        print(f"{total_bytes} {computed_sha_hex}")


if __name__ == "__main__":
    main()

