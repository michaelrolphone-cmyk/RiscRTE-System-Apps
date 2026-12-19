#!/usr/bin/env python3
"""Recover only the nineteen reviewed X4 original-symbol inputs.

Hosted jobs reproduce the public owning sources into a temporary bundle. Offline
replay may instead use the exact retained nineteen-original archive. Neither
route admits a new original, changes a selected image, or qualifies a product.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat
import tempfile
from zipfile import ZipFile

from stage_home_resident_originals import PINS, x4_evidence

HISTORICAL_ARCHIVE = {
    'name': 'RiscRTE-X4-Verified-Originals-19.zip',
    'bytes': 2836270,
    'sha256': '16c69877aeb5cabc58efddbc574e862186ca57ee3ecf274b3d58b7a1d1d50d5b',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def reviewed_files():
    """Join size/hash records to the independent, already reviewed image map."""
    sizes = {}
    for group, field in (('14', 'closed_originals'),
                         ('timecard-buttons', 'additional_originals'),
                         ('updaters', 'additional_originals'),
                         ('reader', 'additional_original_symbol_inputs')):
        path = PINS.parent / ('x4-originals-' + group) / 'custody.json'
        for row in json.loads(path.read_text())[field]:
            original = row.get('original')
            size = original['bytes'] if original else row['original_bytes']
            sha = original['sha256'] if original else row['original_sha256']
            require(sha not in sizes, 'Duplicate original in custody records')
            sizes[sha] = size
    records = {}
    for selected, entry in x4_evidence().items():
        name = entry['path']
        require(name not in records and entry['sha256'] in sizes,
                'Original custody and reviewed map differ')
        records[name] = {'bytes': sizes[entry['sha256']], 'sha256': entry['sha256'],
                         'selected_sha256': selected}
    require(len(records) == len(sizes) == 19, 'Incomplete reviewed X4 custody')
    require({record['sha256'] for record in records.values()} == set(sizes),
            'Original custody and reviewed map differ')
    return records


def verify(blobs, reviewed):
    require(set(blobs) == set(reviewed), 'Missing or unexpected reviewed X4 originals')
    for name, expected in reviewed.items():
        path = PurePosixPath(name)
        require(len(path.parts) == 2 and path.parts[0] == 'originals' and
                path.name.endswith('.elf') and '\\' not in name and
                name == path.as_posix(), 'Unsafe reviewed original path: ' + name)
        data = blobs[name]
        require(len(data) == expected['bytes'] and digest(data) == expected['sha256'],
                'Reviewed X4 original bytes differ: ' + name)


def write_bundle(output, blobs, reviewed, source):
    output = Path(output)
    require(not output.exists() and not output.is_symlink(), 'Fresh recovery output required')
    verify(blobs, reviewed)
    receipt = {
        'schema': 1, 'source': source, 'original_count': len(reviewed),
        'originals': reviewed,
        'scope': 'Reviewed original-symbol inputs only; product qualification remains required.',
        'unresolved_producers': ['settings.elf', 'battery.elf'],
        'product_qualified': False, 'hardware_tested': False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.' + output.name + '-', dir=output.parent) as temporary:
        staged = Path(temporary) / 'bundle'
        (staged / 'originals').mkdir(parents=True)
        for name, data in blobs.items():
            (staged / name).write_bytes(data)
        (staged / 'recovery.json').write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
        require(not output.exists() and not output.is_symlink(), 'Recovery output appeared')
        staged.rename(output)
    return receipt


def recover_directory(bundle, output, reviewed=None):
    bundle = Path(bundle)
    reviewed = reviewed_files() if reviewed is None else reviewed
    directory = bundle / 'originals'
    require(not bundle.is_symlink() and not directory.is_symlink() and directory.is_dir(),
            'Original bundle directory missing or symlinked')
    paths = list(directory.iterdir())
    require(all(path.is_file() and not path.is_symlink() for path in paths),
            'Original bundle must contain regular ELF files only')
    require({'originals/' + path.name for path in paths} == set(reviewed),
            'Missing or unexpected reviewed X4 originals')
    for path in paths:
        require(path.stat().st_size == reviewed['originals/' + path.name]['bytes'],
                'Reviewed X4 original size differs: ' + path.name)
    blobs = {'originals/' + path.name: path.read_bytes() for path in paths}
    return write_bundle(output, blobs, reviewed, {'kind': 'owning-source-output'})


def recover_archive(archive, output, reviewed=None, pin=None):
    archive = Path(archive)
    reviewed = reviewed_files() if reviewed is None else reviewed
    pin = HISTORICAL_ARCHIVE if pin is None else pin
    require(archive.is_file() and not archive.is_symlink(), 'Regular original archive required')
    require(archive.stat().st_size == pin['bytes'], 'Original archive length differs')
    with archive.open('rb') as handle:
        require(hashlib.file_digest(handle, 'sha256').hexdigest() == pin['sha256'],
                'Original archive digest differs')
    with ZipFile(archive) as source:
        infos = source.infolist()
        names = [info.filename for info in infos]
        expected_names = set(reviewed) | {'symbol-evidence.json', 'inputs.json', 'README.md'}
        require(len(names) == len(set(names)) and set(names) == expected_names,
                'Missing, duplicate or unexpected original archive member')
        for info in infos:
            mode = info.external_attr >> 16
            require(not info.is_dir() and not stat.S_ISLNK(mode) and
                    stat.S_IFMT(mode) in (0, stat.S_IFREG),
                    'Nonregular original archive member')
            if info.filename in reviewed:
                require(info.file_size == reviewed[info.filename]['bytes'],
                        'Resized original archive member: ' + info.filename)
        expected_map = {record['selected_sha256']: {'path': name, 'sha256': record['sha256']}
                        for name, record in reviewed.items()}
        require(json.loads(source.read('symbol-evidence.json')) == expected_map,
                'Archived original map differs from reviewed custody')
        blobs = {name: source.read(name) for name in reviewed}
    return write_bundle(output, blobs, reviewed,
                        {'kind': 'retained-archive', 'name': pin.get('name', archive.name),
                         'bytes': pin['bytes'], 'sha256': pin['sha256']})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--bundle', type=Path)
    source.add_argument('--archive', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    receipt = (recover_directory(args.bundle, args.output) if args.bundle is not None
               else recover_archive(args.archive, args.output))
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
