#!/usr/bin/env python3
"""Restore byte-pinned delivered inputs retained by an earlier owning workflow.

The original qualification ZIPs may no longer be downloadable. This restores
the exact already-composed input cohort, not replacement application packages.
It preserves historical gaps and policy verbatim; the current resident gate,
packing, Runtime admission and target qualification still have to run.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import zipfile

from compose_shared_app_cohort import encode
from derive_files_product_authority import INPUTS
from prepare_delivered_app_cohort import ARTIFACTS

DEFAULT_LOCK = Path(__file__).resolve().parents[1] / 'docs/shared-home/delivered-cohort-retained-input.json'
LANES = ('watch', 'wave', 'x4')
TREES = ('before', 'before-sd', 'after', 'after-sd')
RECORDS = frozenset(('sources.json', 'inventory.json', 'baseline-inventory.json',
                     'home-authority-inventory.json', 'composed/composition.json'))
ORIGINAL_INPUTS = ('watch.zip', 'wave.zip', 'x4-store.bin')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def read_json(data, label):
    try:
        return json.loads(data)
    except (ValueError, UnicodeError) as error:
        raise ValueError('Invalid JSON: ' + label) from error


def check_identity(lock, artifact, run):
    """Bind the downloaded archive to the named completed owning run."""
    require(isinstance(lock, dict) and type(lock.get('schema')) is int and lock['schema'] == 1,
            'Invalid retained input lock')
    expected = lock['artifact']
    require(re.fullmatch(r'michaelrolphone-cmyk/[A-Za-z0-9_.-]+', expected['repository']) and
            re.fullmatch(r'[0-9a-f]{40}', expected['head_sha']) and
            re.fullmatch(r'[0-9a-f]{64}', expected['sha256']), 'Invalid retained artifact identity')
    require(isinstance(artifact, dict) and isinstance(run, dict), 'Missing GitHub artifact/run metadata')
    checks = {'id': expected['id'], 'name': expected['name'], 'size_in_bytes': expected['bytes'],
              'digest': 'sha256:' + expected['sha256'], 'expired': False,
              'url': 'https://api.github.com/repos/' + expected['repository'] +
                     '/actions/artifacts/' + str(expected['id'])}
    require(all(encode(artifact.get(key)) == encode(value) for key, value in checks.items()),
            'Retained artifact metadata differs or is expired')
    workflow = artifact.get('workflow_run', {})
    checks = {'id': expected['run_id'], 'repository_id': expected['repository_id'],
              'head_repository_id': expected['repository_id'], 'head_sha': expected['head_sha'],
              'head_branch': expected['head_branch']}
    require(all(encode(workflow.get(key)) == encode(value) for key, value in checks.items()),
            'Retained artifact owning run differs')
    checks = {'id': expected['run_id'], 'workflow_id': expected['workflow_id'],
              'path': expected['workflow_path'], 'head_sha': expected['head_sha'],
              'head_branch': expected['head_branch'], 'status': 'completed', 'conclusion': 'success'}
    require(all(encode(run.get(key)) == encode(value) for key, value in checks.items()) and
            run.get('repository', {}).get('full_name') == expected['repository'],
            'Retained owning workflow is not successful at the pinned source')


def member_name(info):
    """Reject aliases and special files before any member reaches the filesystem."""
    name = info.filename
    raw = name[:-1] if info.is_dir() else name
    require(info.orig_filename == name and raw and '\\' not in raw and
            not any(ord(c) < 32 or ord(c) == 127 for c in raw) and
            not PurePosixPath(raw).is_absolute() and ':' not in raw.split('/')[0] and
            all(part not in ('', '.', '..') for part in raw.split('/')),
            'Unsafe ZIP path: ' + repr(name))
    kind = stat.S_IFMT(info.external_attr >> 16)
    require(kind in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG) and not info.flag_bits & 1,
            'Unsupported ZIP member: ' + name)
    return raw


def retained_files(archive, lock):
    infos = archive.infolist()
    require(len(infos) == lock['content']['members'] and
            sum(info.file_size for info in infos) == lock['content']['expanded_bytes'],
            'Retained archive member inventory differs')
    names, files = {}, {}
    for info in infos:
        name = member_name(info)
        require(name not in names, 'Duplicate ZIP path: ' + name)
        names[name] = info
        if not info.is_dir():
            files[name] = info
    for name in names:
        require(not any(str(parent) in files for parent in PurePosixPath(name).parents),
                'ZIP file/directory collision: ' + name)
    allowed = RECORDS | {'inputs/' + name for name in ORIGINAL_INPUTS}
    for name in files:
        require(name in allowed or re.fullmatch(
            r'composed/(?:watch|wave|x4)/(?:before|before-sd|after|after-sd)/.+', name),
            'Unexpected retained cohort member: ' + name)
    require(allowed <= set(files), 'Incomplete retained cohort records or original inputs')
    hashes = {}
    for name, info in files.items():
        with archive.open(info) as source:
            hashes[name] = hashlib.file_digest(source, 'sha256').hexdigest()
    require(digest(encode(hashes)) == lock['content']['file_inventory_sha256'],
            'Retained complete file inventory differs')
    require(set(lock['content']['records']) == RECORDS and
            all(hashes[name] == value for name, value in lock['content']['records'].items()),
            'Retained inventory record bytes differ')
    sources = read_json(archive.read('sources.json'), 'sources.json')
    expected_sources = [{'label': name, 'repository': repo, 'artifact_id': ident, 'sha256': sha}
                        for name, (repo, ident, sha) in ARTIFACTS.items()]
    require(encode(sources) == encode(expected_sources), 'Original qualification source lineage differs')
    require(all(hashes['inputs/' + name] == INPUTS[name] for name in ORIGINAL_INPUTS),
            'Original product input bytes differ')
    composition = read_json(archive.read('composed/composition.json'), 'composition.json')
    authority = read_json(archive.read('home-authority-inventory.json'), 'home-authority-inventory.json')
    require(set(composition.get('products', {})) == set(LANES) and set(authority) == set(LANES),
            'Retained modality lane inventory differs')
    summaries = {}
    for lane in LANES:
        trees = {}
        for directory in TREES:
            prefix = 'composed/' + lane + '/' + directory + '/'
            trees[directory] = {name[len(prefix):]: sha for name, sha in hashes.items() if name.startswith(prefix)}
        require(all('boot.json' in trees[directory] for directory in ('before', 'after')),
                'Missing retained boot inventory: ' + lane)
        for key, directory in (('files', 'after'), ('sd_files', 'after-sd')):
            require(composition['products'][lane].get(key) == trees[directory] and
                    authority[lane].get('inventory', {}).get(key) == trees[directory],
                    'Retained composed file hashes differ: ' + lane + '/' + directory)
        prefix = 'composed/' + lane + '/after/'
        boot = read_json(archive.read(prefix + 'boot.json'), lane + '/boot.json')
        manifests = {}
        for row in boot.get('drivers', []) + boot.get('app_capabilities', []):
            name = row['manifest']
            require(name in trees['after'], 'Missing retained admitted manifest: ' + lane + '/' + name)
            manifests[name] = read_json(archive.read(prefix + name), lane + '/' + name)
        observed = {'files': trees['after'], 'sd_files': trees['after-sd'], 'boot': boot,
                    'manifests': manifests, 'deployment_metadata': {
                        name: read_json(archive.read(prefix + name), lane + '/' + name)
                        for name in ('cohort.json',) if name in trees['after']}}
        require(encode(authority[lane].get('inventory')) == encode(observed) and
                authority[lane].get('sha256') == digest(encode(observed)),
                'Retained Home authority inventory differs: ' + lane)
        summaries[lane] = {directory: {'files': len(rows), 'sha256': digest(encode(rows))}
                           for directory, rows in trees.items()}
    return files, summaries, hashes


def recover(archive_path, output, lock, artifact, run):
    """Validate all evidence before creating the restored cohort directory."""
    archive_path, output = Path(archive_path), Path(output)
    require(not output.exists() and not output.is_symlink(), 'Output already exists')
    check_identity(lock, artifact, run)
    expected = lock['artifact']
    require(archive_path.stat().st_size == expected['bytes'] and
            file_digest(archive_path) == expected['sha256'], 'Retained archive bytes differ')
    with zipfile.ZipFile(archive_path) as archive:
        files, summaries, hashes = retained_files(archive, lock)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.' + output.name + '-recovery-', dir=output.parent) as temporary:
            staged = Path(temporary) / 'cohort'
            staged.mkdir()
            for name, info in files.items():
                target = staged / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, target.open('xb') as destination:
                    shutil.copyfileobj(source, destination)
                require(file_digest(target) == hashes[name], 'Extracted bytes differ: ' + name)
            # GitHub ZIPs omit empty directories. The checked file maps establish
            # empty SD inventories explicitly without creating or changing files.
            for lane in LANES:
                for directory in TREES:
                    (staged / 'composed' / lane / directory).mkdir(parents=True, exist_ok=True)
            require(not output.exists() and not output.is_symlink(), 'Output appeared during recovery')
            staged.rename(output)
    return {'schema': 1, 'source': expected, 'files_restored': len(files), 'products': summaries,
            'scope': 'Exact retained delivered inputs only; historical gaps and policy preserved.',
            'current_source_qualified': False, 'resident_ui_verified': False,
            'native_dependency_closure_verified': False, 'target_execution': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--artifact-metadata', type=Path, required=True)
    parser.add_argument('--run-metadata', type=Path, required=True)
    parser.add_argument('--lock', type=Path, default=DEFAULT_LOCK)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    documents = [read_json(path.read_bytes(), str(path))
                 for path in (args.lock, args.artifact_metadata, args.run_metadata)]
    print(json.dumps(recover(args.archive, args.output, *documents), sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
