#!/usr/bin/env python3
"""Recover exact retained X4/native inputs without replacing their owning locks.

These Actions archives have a finite retention period recorded in the lock.
Their prior qualification does not qualify current application source. Restore
archived owning CI as historical-owning-ci.json; the workflow must still run
verify_home_owning_ci.py to produce a separate current owning-ci.json.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import zipfile

from compose_shared_app_cohort import encode
from recover_delivered_app_cohort import (
    check_identity, digest, file_digest, member_name, read_json, require,
)
from stage_home_upgrade_qualification import BASELINE, RUNTIME, verify_archive
from stage_home_x4_bridge import LOCK as X4_LOCK, PACKAGES as X4_PACKAGES

DOCUMENTS = Path(__file__).resolve().parents[1] / 'docs/shared-home'
DEFAULT_LOCK = DOCUMENTS / 'dependency-retained-inputs.json'
LANES = ('watch', 'wave', 'x4')
BINARIES = ('firmware.bin', 'firmware.elf', 'bootloader.bin', 'partitions.bin')
X4_SOURCES = tuple(name + suffix for name in ('x4', 'runtime', 'reader', 'watch', 'system', 'utilities')
                   for suffix in ('.tar.gz', '.head'))
NATIVE_SOURCES = {
    'watch': ('source-lock.json', 'sources.zip', 'SHA256SUMS'),
    'wave': ('source-lock.json', 'sources.zip', 'SHA256SUMS'),
    'x4': ('product-source.tar.gz', 'runtime-source.tar.gz', 'product-identity.txt',
           'runtime-identity.txt', 'sdk-identity.txt', 'sdk-submodules.txt'),
}
CAPACITY = {'Runtime.drivers_': 48, 'Runtime.providerStorage_': 48, 'Runtime.grants_': 48,
            'Runtime.platforms_': 32, 'GraphV2.nodes_': 48, 'Invocation.appGrants_': 16}
UPGRADE_ORDER = ['firmware-only-current-raw-clone', 'reboot-health-confirm',
                 'decoder-admits-final-cohort', 'reboot-health-confirm']


def expected_files(family):
    if family == 'x4-bridge':
        return {'x4/artifact-lock.json', 'x4/receipt.json'} | {
            'x4/packages/' + name + '/' + filename
            for name in X4_PACKAGES.values() for filename in ('driver.elf', 'manifest.json')
        } | {'x4/source/' + name for name in X4_SOURCES}
    require(family == 'native', 'Unknown retained dependency family')
    return {'native/artifact-lock.json', 'owning-ci.json', 'upgrade/receipt.json',
            'upgrade/normal.zip', 'upgrade/sanitized.zip'} | {
        'native/packages/native-' + lane + '/' + filename
        for lane in LANES for filename in ('firmware.bin', 'qualification.json', 'native.json')
    } | {'native/receipts/' + lane + '/' + filename for lane in LANES
         for filename in BINARIES + ('qualification.json',) + NATIVE_SOURCES[lane]}


def retained_files(archive, family, content):
    infos = archive.infolist()
    require(len(infos) == content['members'] and
            sum(info.file_size for info in infos) == content['expanded_bytes'],
            'Retained dependency member inventory differs')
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
    require(set(files) == expected_files(family), 'Incomplete or unexpected retained dependency files')
    records = {}
    for name, info in files.items():
        with archive.open(info) as source:
            records[name] = {'bytes': info.file_size,
                             'sha256': hashlib.file_digest(source, 'sha256').hexdigest()}
    require(encode(records) == encode(content['files']), 'Retained dependency payload bytes differ')
    return files, records


def document(archive, name):
    return read_json(archive.read(name), name)


def check_x4_bridge(archive, records):
    require(encode(document(archive, 'x4/artifact-lock.json')) == encode(X4_LOCK),
            'Current X4 bridge artifact lock differs')
    receipt = document(archive, 'x4/receipt.json')
    require(receipt['source'] == X4_LOCK['source'] and receipt['physical_hardware_tested'] is False,
            'Retained X4 source or qualification scope differs')
    products = receipt['products']
    require(len(products) == len(X4_PACKAGES) and {row['id'] for row in products} == set(X4_PACKAGES),
            'Incomplete retained X4 bridge products')
    required = {'enter-owner-deep', 'enter-owner-light', 'enter-owner-display', 'enter-owner-display-resume',
                'enter-take-deep', 'enter-take-light', 'enter-take-display', 'enter-take-display-resume',
                'enter-take-nested', 'enter-take-nested-unknown', 'enter-owner-display-unknown'}
    require({row['mode'] for row in receipt['runs']} == {'normal', 'sanitized'},
            'Missing retained X4 owning qualification mode')
    for mode in ('normal', 'sanitized'):
        require(required <= {row['case'] for row in receipt['runs'] if row['mode'] == mode},
                'Missing retained X4 terminal custody regressions')
    for product in products:
        prefix = 'x4/packages/' + X4_PACKAGES[product['id']] + '/'
        require(encode(records[prefix + 'driver.elf']) ==
                encode({key: product[key] for key in ('bytes', 'sha256')}),
                'Retained X4 provider differs from owning receipt: ' + product['id'])
        require(records[prefix + 'manifest.json']['sha256'] ==
                receipt['sha256']['minimal/drivers/' + product['id'] + '/manifest.json'],
                'Retained X4 manifest differs from owning receipt: ' + product['id'])
    require(archive.read('x4/source/x4.head').decode().strip() == X4_LOCK['source'],
            'Retained X4 archived source differs')


def current_contracts():
    return {name: read_json((DOCUMENTS / filename).read_bytes(), filename) for name, filename in (
        ('native', 'native-dependencies.json'), ('upgrade', 'upgrade-qualification.json'),
        ('owning', 'owning-qualification.json'))}


def check_native(archive, records, lock):
    require(set(lock) == set(LANES) and encode(document(archive, 'native/artifact-lock.json')) == encode(lock),
            'Current native artifact lock differs')
    for lane, item in lock.items():
        package = 'native/packages/native-' + lane + '/'
        retained = 'native/receipts/' + lane + '/'
        expected = {key: item[key] for key in ('source_revision', 'runtime_revision', 'runtime_version')}
        expected.update(artifact=item['artifact'],
                        firmware={'path': 'firmware.bin', **records[package + 'firmware.bin']},
                        qualification={'path': 'qualification.json', **records[package + 'qualification.json']})
        require(encode(document(archive, package + 'native.json')) == encode(expected),
                'Retained native descriptor differs: ' + lane)
        for name in ('firmware.bin', 'qualification.json'):
            require(records[package + name] == records[retained + name],
                    'Retained native package/receipt bytes differ: ' + lane + '/' + name)
        qualification = document(archive, package + 'qualification.json')
        if lane == 'x4':
            for name, key in (('product', 'source_revision'), ('runtime', 'runtime_revision')):
                require(qualification['sources'][name]['revision'] == item[key] and
                        archive.read(retained + name + '-identity.txt').decode().split()[0] == item[key],
                        'Retained X4 native source differs: ' + name)
            require(qualification['factory_image'] is False and qualification['hardware_tested'] is False,
                    'Retained X4 native scope differs')
            keys = ('firmware_bin', 'firmware_elf', 'bootloader', 'partitions')
        else:
            require(all(qualification[key] == item[key] for key in
                        ('source_revision', 'runtime_revision', 'runtime_version')),
                    'Retained native qualification source/version differs: ' + lane)
            require(all(qualification[key] is False for key in
                        ('hardware_tested', 'product_composed', 'device_accessed')),
                    'Retained native qualification scope differs: ' + lane)
            require(encode(qualification['linked_capacity']) == encode(CAPACITY) and
                    qualification['capacity_memory'] and qualification['native'],
                    'Retained native capacity evidence differs: ' + lane)
            sources = document(archive, retained + 'source-lock.json')['sources']
            require(sources['product']['revision'] == item['source_revision'] and
                    sources['runtime']['revision'] == item['runtime_revision'],
                    'Retained native archived source differs: ' + lane)
            keys = BINARIES
        for name, key in zip(BINARIES, keys):
            require(encode(records[retained + name]) == encode(qualification['artifacts'][key]),
                    'Retained native binary differs from owning receipt: ' + lane + '/' + name)
        versions = set(re.findall(rb'RISC_RUNTIME_VERSION:([^\x00]+)\x00', archive.read(package + 'firmware.bin')))
        require(versions == {item['runtime_version'].encode()}, 'Retained firmware Runtime marker differs: ' + lane)


def check_historical_ci(archive, lock):
    historical = document(archive, 'owning-ci.json')
    receipts = historical['receipts']
    require(type(historical.get('schema')) is int and historical['schema'] == 1 and lock and
            encode([row['expected'] for row in receipts]) == encode(lock),
            'Historical owning CI authority differs from current lock')
    by_run = {}
    for row, expected in zip(receipts, lock):
        run, jobs = row['run'], row['jobs']
        checks = {'id': expected['run_id'], 'head_sha': expected['head_sha'], 'name': expected['workflow'],
                  'status': 'completed', 'conclusion': 'success'}
        require(all(encode(run.get(key)) == encode(value) for key, value in checks.items()) and
                run.get('repository', {}).get('full_name') == expected['repository'],
                'Historical owning CI run differs or was not successful')
        require(jobs and len({job['id'] for job in jobs}) == len(jobs) and
                all(job.get('run_id') == expected['run_id'] and job.get('head_sha') == expected['head_sha'] and
                    job.get('status') == 'completed' and job.get('conclusion') == 'success' for job in jobs),
                'Historical owning CI jobs differ or were not successful')
        key = (expected['repository'], expected['run_id'])
        require(key not in by_run, 'Duplicate historical owning CI run')
        by_run[key] = row
    return by_run


def check_upgrade(archive, records, lock, historical):
    require(set(lock) == {'normal', 'sanitized'}, 'Incomplete current upgrade lock')
    receipt = document(archive, 'upgrade/receipt.json')
    checks = {'schema': 1, 'status': 'owning-upgrade-proofs-verified', 'baseline_runtime': BASELINE,
              'decoder_runtime': RUNTIME, 'upgrade_order': UPGRADE_ORDER, 'proofs': lock}
    require(all(encode(receipt.get(key)) == encode(value) for key, value in checks.items()),
            'Retained upgrade qualification differs from current lock')
    for mode, item in lock.items():
        name = 'upgrade/' + mode + '.zip'
        require(records[name]['sha256'] == item['sha256'], 'Retained upgrade archive bytes differ: ' + mode)
        row = historical.get(('michaelrolphone-cmyk/RiscRTE', item['run_id']), {})
        require(row.get('run', {}).get('head_sha') == RUNTIME and
                item['job_id'] in {job['id'] for job in row.get('jobs', [])},
                'Retained upgrade proof lacks exact historical owning job: ' + mode)
        verify_archive(archive.read(name))


def recover(family, archive_path, output, lock, artifact, run, contracts=None):
    archive_path, output = Path(archive_path), Path(output)
    require(not output.exists() and not output.is_symlink(), 'Output already exists')
    require(type(lock.get('schema')) is int and lock['schema'] == 1 and family in lock['families'],
            'Invalid dependency retained input lock')
    selected = lock['families'][family]
    check_identity({'schema': 1, **selected}, artifact, run)
    expected = selected['artifact']
    require(archive_path.stat().st_size == expected['bytes'] and
            file_digest(archive_path) == expected['sha256'], 'Retained dependency archive bytes differ')
    with zipfile.ZipFile(archive_path) as archive:
        files, records = retained_files(archive, family, selected['content'])
        if family == 'x4-bridge':
            check_x4_bridge(archive, records)
        else:
            contracts = current_contracts() if contracts is None else contracts
            check_native(archive, records, contracts['native'])
            historical = check_historical_ci(archive, contracts['owning'])
            check_upgrade(archive, records, contracts['upgrade'], historical)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.' + output.name + '-recovery-', dir=output.parent) as temporary:
            staged = Path(temporary) / 'dependencies'
            staged.mkdir()
            for name, info in files.items():
                target = staged / ('historical-owning-ci.json' if name == 'owning-ci.json' else name)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, target.open('xb') as destination:
                    shutil.copyfileobj(source, destination)
                require(file_digest(target) == records[name]['sha256'], 'Extracted dependency bytes differ: ' + name)
            require(not output.exists() and not output.is_symlink(), 'Output appeared during recovery')
            staged.rename(output)
    return {'schema': 1, 'family': family, 'source': expected, 'files_restored': len(files),
            'file_inventory_sha256': digest(encode(records)),
            'historical_owning_ci': ({'archive_member': 'owning-ci.json', 'restored_path': 'historical-owning-ci.json',
                                      **records['owning-ci.json']} if family == 'native' else None),
            'scope': 'Exact retained dependency inputs only; current owning CI and product qualification still required.',
            'current_source_qualified': False, 'current_owning_ci_verified': False, 'resident_ui_verified': False,
            'native_dependency_closure_verified': False, 'target_execution': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--family', choices=('x4-bridge', 'native'), required=True)
    for name in ('archive', 'artifact-metadata', 'run-metadata', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--lock', type=Path, default=DEFAULT_LOCK)
    args = parser.parse_args()
    documents = [read_json(path.read_bytes(), str(path))
                 for path in (args.lock, args.artifact_metadata, args.run_metadata)]
    print(json.dumps(recover(args.family, args.archive, args.output, *documents), sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
