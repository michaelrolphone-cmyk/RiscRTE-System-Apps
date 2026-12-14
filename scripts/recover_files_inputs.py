#!/usr/bin/env python3
"""Restore six byte-pinned original Files inputs from a successful owning run.

The frozen Files build, current-source regression, authority derivation and all
product admission steps still run. No archived built product is substituted.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import zipfile

from derive_files_product_authority import INPUTS, TOOLS
from recover_delivered_app_cohort import check_identity, file_digest, member_name, require

DEFAULT_LOCK = Path(__file__).resolve().parents[1] / 'docs/files-retained-inputs.json'
RECORDS = {'original-product-authority.json', 'products/assembly.json', 'target/link-receipt.json'}


def recover(archive_path, output, lock, artifact, run):
    archive_path, output = Path(archive_path), Path(output)
    require(not output.exists() and not output.is_symlink(), 'Output already exists')
    check_identity(lock, artifact, run)
    expected = lock['artifact']
    require(set(lock['inputs']) == set(INPUTS) and all(
        item['member'] == 'inputs/' + name and item['sha256'] == INPUTS[name] and
        type(item['bytes']) is int and item['bytes'] > 0 for name, item in lock['inputs'].items()),
        'Original six-input contract differs')
    require(archive_path.stat().st_size == expected['bytes'] and
            file_digest(archive_path) == expected['sha256'], 'Retained archive bytes differ')
    with zipfile.ZipFile(archive_path) as archive:
        members = {}
        for info in archive.infolist():
            name = member_name(info)
            require(name not in members, 'Duplicate ZIP path: ' + name)
            members[name] = info
        for name in members:
            require(not any(str(parent) in members and not members[str(parent)].is_dir()
                            for parent in PurePosixPath(name).parents),
                    'ZIP file/directory collision: ' + name)
        for name, item in lock['inputs'].items():
            member = members.get(item['member'])
            require(member is not None and not member.is_dir() and member.file_size == item['bytes'],
                    'Original input missing or size differs: ' + name)
            with archive.open(member) as source:
                actual = hashlib.file_digest(source, 'sha256').hexdigest()
            require(actual == INPUTS[name], 'Original input bytes differ: ' + name)
        require(lock['source_heads'].get('CurrentSystem') == expected['head_sha'],
                'CurrentSystem source does not match owning run')
        for name, revision in lock['source_heads'].items():
            member = 'source/' + name + '.head'
            require(member in members and archive.read(member) == (revision + '\n').encode(),
                    'Retained source head differs: ' + name)
        require(set(lock['records']) == RECORDS, 'Retained Files record contract differs')
        records = {}
        for name, expected_hash in lock['records'].items():
            require(name in members, 'Retained Files record missing: ' + name)
            data = archive.read(name)
            require(hashlib.sha256(data).hexdigest() == expected_hash,
                    'Retained Files record bytes differ: ' + name)
            records[name] = json.loads(data)
        authority = records['original-product-authority.json']
        require(authority.get('provenance', {}).get('inputs') == INPUTS and
                authority['provenance'].get('bootfs_tools') == TOOLS and
                set(authority['results']['record']['payload']['inline']['products']) == {'watch', 'wave', 'x4'},
                'Original product authority lineage differs')
        require(set(records['products/assembly.json']) == {'watch', 'wave', 'x4'},
                'Retained product lane inventory differs')
        # Every byte and custody record is checked before publishing any input.
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.files-inputs-', dir=output.parent) as temporary:
            staged = Path(temporary) / 'inputs'
            staged.mkdir()
            for name, item in lock['inputs'].items():
                target = staged / name
                with archive.open(members[item['member']]) as source, target.open('xb') as destination:
                    shutil.copyfileobj(source, destination)
                require(file_digest(target) == INPUTS[name], 'Extracted input differs: ' + name)
            require(not output.exists() and not output.is_symlink(), 'Output appeared during recovery')
            staged.rename(output)
    return {'schema': 1, 'artifact': expected, 'inputs': lock['inputs'],
            'source_heads': lock['source_heads'], 'records': lock['records'],
            'scope': 'Exact original six input files only; frozen and current qualification gates still run.',
            'current_source_qualified': False, 'product_admission_verified': False,
            'target_instructions_executed': False, 'hardware_tested': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--artifact-metadata', type=Path, required=True)
    parser.add_argument('--run-metadata', type=Path, required=True)
    parser.add_argument('--lock', type=Path, default=DEFAULT_LOCK)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    documents = [json.loads(path.read_bytes())
                 for path in (args.lock, args.artifact_metadata, args.run_metadata)]
    print(json.dumps(recover(args.archive, args.output, *documents), sort_keys=True, indent=2))
