#!/usr/bin/env python3
"""Recover the nineteen reviewed X4 symbol inputs from public owning sources.

The selected product remains the authority for seven reviewed direct links.
The other twelve inputs come from their pinned public recipes or the retained
USB qualification archive. These files are checker inputs, never replacements
for the selected applications. Settings and Battery are deliberately absent.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / 'docs/shared-home/unification-20261213'
RECIPE = PINS / 'x4-originals-public-recovery.json'
CATALOG = ('#include "PortableApps.h"\n'
           'const t5_app_manifest_t portable_catalog[1]={{.compatible=false}};\n'
           'const unsigned portable_catalog_count=0;\n')
EXPORTS = {'app_main', 'app_module_init', 'app_module_fini',
           'risc_resident_app_descriptor_v1'}


def sha(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked(path, expected):
    require(Path(path).is_file() and sha(path) == expected,
            'Pinned public input differs: ' + str(path))
    return Path(path)


def run(command, **kwargs):
    subprocess.run(list(map(str, command)), check=True, **kwargs)


class Sources:
    """One clean, exact checkout per declared public source revision."""
    def __init__(self, work, declarations):
        self.work = Path(work)
        self.declarations = declarations
        self.paths = {}
        self.env = os.environ.copy()
        if self.env.get('SSL_CERT_FILE') and not self.env.get('GIT_SSL_CAINFO'):
            self.env['GIT_SSL_CAINFO'] = self.env['SSL_CERT_FILE']

    def get(self, name):
        row = self.declarations[name]
        path = self.work / name
        if not path.exists():
            path.mkdir(parents=True)
            run(['git', 'init', '-q', path], env=self.env)
            run(['git', '-C', path, 'remote', 'add', 'origin',
                 'https://github.com/' + row['repository'] + '.git'], env=self.env)
            run(['git', '-C', path, 'fetch', '-q', '--depth=1', 'origin',
                 row['revision']], env=self.env)
            run(['git', '-C', path, 'checkout', '-q', '--detach', row['revision']],
                env=self.env)
        head = subprocess.check_output(['git', '-C', path, 'rev-parse', 'HEAD'],
                                       text=True, env=self.env).strip()
        dirty = subprocess.check_output(['git', '-C', path, 'status', '--porcelain',
                                         '--untracked-files=no'], text=True,
                                        env=self.env).strip()
        require(head == row['revision'] and not dirty,
                'Clean exact public checkout required: ' + name)
        self.paths[name] = path
        return path

    def prepare(self):
        # Independent immutable fetches can overlap; every result is observed.
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self.get, self.declarations))


def builder(path, arguments, compiler):
    env = os.environ.copy()
    env['NATIVE_APP_CC'] = str(compiler)
    run([sys.executable, path, *arguments], env=env)


def copy_original(source, name, output, reviewed):
    expected = next(record['sha256'] for record in reviewed.values()
                    if record['path'] == 'originals/' + name)
    checked(source, expected)
    shutil.copyfile(source, output / 'originals' / name)


def find_input(roots, name, digest):
    for root in roots:
        for path in root.rglob(name):
            if path.is_file() and '.git' not in path.parts and sha(path) == digest:
                return path
    raise ValueError('Public source for recorded header unavailable: ' + name)


def stage_recorded_file(target, digest, roots):
    source = find_input(roots, target.name, digest)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def recorded_command(command, replacements, compiler):
    result = []
    for argument in command:
        for old, new in sorted(replacements.items(), key=lambda item: -len(item[0])):
            argument = argument.replace(old, str(new))
        result.append(argument)
    result[0] = str(compiler)
    return result


def rebuild_timecard(work, sources, compiler):
    record = json.loads((PINS / 'x4-originals-timecard-buttons/records/'
                         'timecard-owning-record.json').read_text())
    output = work / 'timecard'
    output.mkdir(parents=True)
    roots = {'system-apps': sources.get('waterfall-system'),
             'utilities': sources.get('timecard-utilities'),
             'productivity': sources.get('timecard-productivity'),
             'runtime': sources.get('scanner-runtime'),
             'watch': sources.get('timecard-watch'), 'generated': output}
    candidates = [value for name, value in roots.items() if name != 'generated']
    candidates.append(sources.get('x4-recovery'))
    (output / 'catalog.c').write_text(CATALOG)
    (output / 'exports.map').write_text('{global:' + ';'.join(sorted(EXPORTS)) +
                                       ';local:*;};\n')
    for key, row in record['target_dependencies'].items():
        owner, relative = key.split(':', 1)
        target = roots[owner] / relative
        if owner == 'generated' and relative != 'catalog.c':
            stage_recorded_file(target, row['sha256'], candidates)
        checked(target, row['sha256'])
    command = recorded_command(record['command'],
                               {old: roots[name] for name, old in
                                record['source_roots'].items()}, compiler)
    run(command, cwd=output)
    # The reviewed producer's normalization made zero changes. Refuse a newly
    # necessary normalization rather than widening this exact-source recipe.
    require(record['relocation_normalization'] == 0,
            'Review changed Timecard normalization')
    return output / 'timecard.elf'


def rebuild_buttons(work, sources, compiler):
    record = json.loads((PINS / 'x4-originals-timecard-buttons/records/'
                         'ble_buttons-reconstruction.json').read_text())
    output = work / 'buttons'
    output.mkdir(parents=True)
    root = '/workspace/scratch/54ebd8356555/validation/x4-original-provenance/'
    replacements = {root + 'buttons-recorded-rebuild': output,
                    root + 'legacy62-source/System': sources.get('legacy-system'),
                    root + 'buttons-source/Utilities': sources.get('buttons-utilities')}
    candidates = [sources.get(name) for name in
                  ('legacy-system', 'buttons-utilities', 'x4-recovery')]
    for old, digest in record['verified_dependency_hashes'].items():
        absolute = '/workspace/scratch/54ebd8356555/' + old
        # recorded_command replaces the compiler only at argv[0]. This is a
        # path mapping, so retain the mapped argument in the second position.
        target = Path(recorded_command(['unused', absolute], replacements,
                                       compiler)[1])
        require(str(target) != absolute, 'Unmapped recorded Buttons dependency')
        if target.is_relative_to(output):
            stage_recorded_file(target, digest, candidates)
        checked(target, digest)
    app = output / 'ble_buttons'
    app.mkdir(exist_ok=True)
    (app / 'catalog.c').write_text(CATALOG)
    (app / 'exports.map').write_text('{ global: ' + '; '.join(sorted(EXPORTS)) +
                                    '; local: *; };\n')
    run(recorded_command(record['command'], replacements, compiler), cwd=app)
    return app / 'ble_buttons.elf'


def recover_usb(work, row):
    archive = work / 'usb-public-qualification.zip'
    if not archive.exists():
        with urllib.request.urlopen(row['url'], timeout=120) as response:
            with archive.open('xb') as target:
                shutil.copyfileobj(response, target)
    require(archive.stat().st_size == row['bytes'], 'USB archive length differs')
    checked(archive, row['sha256'])
    with ZipFile(archive) as source:
        # Full original identity is the selector; the compact installable ELF
        # cannot match it, even when both have the same basename.
        matches = [entry for entry in source.infolist()
                   if not entry.is_dir() and entry.file_size == row['original_bytes']
                   and hashlib.sha256(source.read(entry)).hexdigest() ==
                   row['original_sha256']]
        require(len(matches) == 1, 'Missing or duplicate USB full original')
        target = work / 'usb_sd_transfer.elf'
        target.write_bytes(source.read(matches[0]))
    return target


def reconstruct(cohort, work, compiler, output):
    from assemble_shared_home_cohort import read_lane
    from check_resident_ui_cohort import read_inventory
    from stage_home_resident_originals import x4_evidence
    recipe = json.loads(RECIPE.read_text())
    checked(compiler, recipe['compiler_sha256'])
    require(not output.exists(), 'Use a fresh reconstructed bundle directory')
    work.mkdir(parents=True, exist_ok=True)
    build = work / 'build'
    require(not build.exists(), 'Use a fresh reconstruction build directory')
    build.mkdir()
    output.mkdir(parents=True)
    (output / 'originals').mkdir()
    reviewed = x4_evidence()
    entries, sd = read_lane(cohort, 'x4')
    _, apps, _ = read_inventory(entries, sd, 'public original reconstruction')
    images = {hashlib.sha256(data).hexdigest(): data
              for app in apps.values() for _, _, data in app['routes']}
    for image, row in reviewed.items():
        require(image in images, 'Selected X4 cohort differs: ' + row['path'])
        if image == row['sha256']:
            (output / row['path']).write_bytes(images[image])

    sources = Sources(work / 'source', recipe['sources'])
    sources.prepare()
    for row in recipe['build_recipes']:
        checked(sources.get(row['source']) / row['path'], row['sha256'])
    for row in recipe['recorded_compiler_recipes']:
        checked(PINS / row['path'], row['sha256'])
    print('Pinned public sources ready; reconstructing reviewed X4 inputs', flush=True)
    scanner = build / 'scanner'
    builder(sources.get('scanner-utilities') / 'scripts/build_x4_scanner_policy.py',
            ['--system', sources.get('scanner-system'), '--utilities',
             sources.get('scanner-utilities'), '--runtime', sources.get('scanner-runtime'),
             '--output', scanner, '--policy'], compiler)
    copy_original(scanner / 'ble_scanner/ble_scanner.original.elf',
                  'ble_scanner.elf', output, reviewed)

    legacy = build / 'legacy'
    selected = ('calculator', 'stopwatch', 'countdown', 'alarms', 'ble_touchpad')
    arguments = ['--resident-shell-client', '--raster-snapshot', '--system-apps',
                 sources.get('legacy-system'), '--system-revision',
                 recipe['sources']['legacy-system']['revision'], '--runtime',
                 sources.get('legacy-runtime'), '--runtime-revision',
                 recipe['sources']['legacy-runtime']['revision'], '--display-sdk',
                 sources.get('scanner-utilities') / 'docs/recovery/x4-scanner-025/display-sdk',
                 '--output', legacy]
    for name in selected:
        arguments.extend(['--app', name])
    builder(sources.get('legacy-utilities') / 'scripts/build_x4_resident_clients.py',
            arguments, compiler)
    for name in selected:
        copy_original(legacy / name / (name + '.elf'), name + '.elf', output, reviewed)

    productivity = sources.get('points-productivity')
    fixture = productivity / 'docs/recovery/x4-points-0617'
    checked(fixture / 'baseline-profile.json', recipe['points_profile_sha256'])
    checked(fixture / 'baseline-sdk-source.tar.gz', recipe['points_sdk_sha256'])
    baseline = build / 'points-baseline'
    baseline.mkdir()
    shutil.copyfile(fixture / 'baseline-profile.json', baseline / 'x4-native-app.json')
    with tarfile.open(fixture / 'baseline-sdk-source.tar.gz') as source:
        source.extractall(baseline, filter='data')
    points = build / 'points'
    builder(productivity / 'scripts/build_x4_home_points.py',
            ['--common-system', '--raster-snapshot', '--modal-policy',
             '--baseline-target', baseline, '--baseline-sdk', baseline / 'sdk',
             '--system', sources.get('points-system'), '--runtime',
             sources.get('points-runtime'), '--utilities', sources.get('points-utilities'),
             '--output', points, '--reservation',
             productivity / 'docs/recovery/x4-057-version-reservation.json'], compiler)
    copy_original(points / 'points_in_time/points_in_time.elf', 'points_in_time.elf',
                  output, reviewed)

    waterfall = build / 'waterfall'
    builder(sources.get('x4-recovery') / 'minimal/recovery-108/build_rf.py',
            ['--system', sources.get('waterfall-system'), '--utilities',
             sources.get('waterfall-utilities'), '--runtime-sdk',
             sources.get('scanner-runtime'), '--compiler', compiler,
             '--output', waterfall], compiler)
    copy_original(waterfall / 'debug/waterfall.elf', 'waterfall.elf', output, reviewed)
    copy_original(rebuild_timecard(build, sources, compiler), 'timecard.elf',
                  output, reviewed)
    copy_original(rebuild_buttons(build, sources, compiler), 'ble_buttons.elf',
                  output, reviewed)
    copy_original(recover_usb(work, recipe['usb_archive']), 'usb_sd_transfer.elf',
                  output, reviewed)

    from reconstruct_home_x4_reader import reconstruct_reader
    reader_image = next(image for image, row in reviewed.items()
                        if row['path'] == 'originals/ebook_reader.elf')
    selected_reader = work / 'selected-reader.elf'
    selected_reader.write_bytes(images[reader_image])
    reconstructed_reader = work / 'reader-symbol-input.elf'
    reader_receipt = reconstruct_reader(work / 'reader', compiler, selected_reader,
                                        reconstructed_reader)
    copy_original(reconstructed_reader, 'ebook_reader.elf', output, reviewed)
    for row in reviewed.values():
        checked(output / row['path'], row['sha256'])
    require({path.name for path in (output / 'originals').iterdir()} ==
            {Path(row['path']).name for row in reviewed.values()},
            'Unexpected reconstructed original set')
    result = {'schema': 1, 'scope': 'Reviewed public original symbol inputs only',
              'source_recipe_sha256': sha(RECIPE), 'compiler_sha256': sha(compiler),
              'direct_links': 7, 'source_reconstructions': 11,
              'retained_public_originals': 1, 'original_count': len(reviewed),
              'sources': recipe['sources'], 'symbol_evidence': reviewed,
              'reader_reconstruction': reader_receipt,
              'reader_reconstruction_sha256': sha(work / 'reader/reconstruction.json'),
              'reader_compile_inputs_sha256': sha(PINS /
                  'x4-originals-reader/records/reader-compile-inputs.json'),
              'reader_final_link_receipt_sha256': sha(PINS /
                  'x4-originals-reader/records/reader-final-receipt.json'),
              'unresolved_producers': ['settings.elf', 'battery.elf'],
              'product_admission': False, 'hardware_tested': False}
    (output / 'reconstruction.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('cohort', 'work', 'compiler', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    result = reconstruct(*(getattr(args, name).resolve() for name in
                           ('cohort', 'work', 'compiler', 'output')))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
