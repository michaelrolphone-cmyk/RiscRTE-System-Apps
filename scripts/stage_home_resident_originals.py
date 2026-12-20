#!/usr/bin/env python3
"""Stage reviewed full link evidence for historical Home adoption."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

PINS = Path(__file__).resolve().parents[1] / 'docs/shared-home/unification-20261213/first-adoption'
FILES_ARTIFACT = 15304741273


def stage(archive, contexts, lists, packages, receipt, evidence):
    if archive.stat().st_size != receipt['archive_bytes']:
        raise ValueError('Files archive length differs')
    with archive.open('rb') as handle:
        if hashlib.file_digest(handle, 'sha256').hexdigest() != receipt['archive_sha256']:
            raise ValueError('Files archive digest differs')
    with ZipFile(archive) as source:
        members = {}
        for name, expected in receipt['members'].items():
            matches = [info for info in source.infolist() if info.filename == name]
            if len(matches) != 1 or matches[0].file_size != expected['bytes']:
                raise ValueError('Missing, duplicate or resized Files member ' + name)
            data = source.read(matches[0])
            if hashlib.sha256(data).hexdigest() != expected['sha256']:
                raise ValueError('Files member differs ' + name)
            members[name] = data

    # The Files deployment was compacted. Only its full producer output is
    # evidence. The other two owning builds already supply complete ELFs.
    deployed = members['target/file_browser.elf']
    inputs = [(deployed, members['target/file_browser.full.elf'], 'file_browser.full.elf'),
              (contexts, contexts, 'contexts.link.elf'), (lists, lists, 'lists.owner-full.elf')]
    staged = {}
    for image, original, filename in inputs:
        identity = hashlib.sha256(image).hexdigest()
        expected = {'path': 'resident-originals/' + filename,
                    'sha256': hashlib.sha256(original).hexdigest()}
        if not original or evidence.get(identity) != expected:
            raise ValueError('Unreviewed original or deployed image for ' + filename)
        staged[filename] = original
    if len(evidence) != len(staged):
        raise ValueError('Unexpected first-adoption evidence set')
    directory = packages / 'resident-originals'
    directory.mkdir(exist_ok=False)
    for filename, data in staged.items():
        (directory / filename).write_bytes(data)
    return {'files_artifact': FILES_ARTIFACT, 'archive_sha256': receipt['archive_sha256'],
            'symbol_evidence': evidence}


def x4_evidence():
    result = {}
    for group in ('14', 'timecard-buttons', 'updaters', 'reader'):
        path = PINS.parent / ('x4-originals-' + group) / 'symbol-evidence.json'
        mapping = json.loads(path.read_text())
        if result.keys() & mapping.keys():
            raise ValueError('Duplicate X4 evidence identity')
        result.update(mapping)
    if len(result) != 19 or sum(k == v['sha256'] for k, v in result.items()) != 7:
        raise ValueError('Review X4 custody changes before selecting new inputs')
    return result


def stage_x4(cohort, packages, reviewed, bundle=None, require_complete=False, settings=None, battery=None):
    # An installed ELF counts as its own original ONLY for a reviewed direct
    # link whose producer has independently established the full-file hash.
    from assemble_shared_home_cohort import read_lane
    from check_resident_ui_cohort import read_inventory
    entries, sd = read_lane(cohort, 'x4')
    _, apps, _ = read_inventory(entries, sd, 'x4 original custody')
    images = {hashlib.sha256(data).hexdigest(): data
              for app in apps.values() for _, _, data in app['routes']}
    bound, pending = bind_x4(images, packages, reviewed, bundle, require_complete=require_complete)
    if settings is not None:
        from reconstruct_home_x4_settings import bind_settings, SELECTED as settings_sha
        if settings_sha in reviewed:
            raise ValueError('Settings is already in the X4 evidence set')
        bound.update(bind_settings(settings, images, packages))
    if battery is not None:
        from reconstruct_home_x4_battery import bind_battery, SELECTED as battery_sha
        if battery_sha in reviewed or battery_sha in bound:
            raise ValueError('Battery is already in the X4 evidence set')
        bound.update(bind_battery(battery, images, packages))
    return bound, pending


def bind_x4(images, packages, reviewed, bundle=None, require_complete=False):
    evidence, pending, staged = {}, [], {}
    names = set()
    for image, record in reviewed.items():
        name = Path(record['path']).name
        if record['path'] != 'originals/' + name or not name.endswith('.elf') or name in names:
            raise ValueError('Unsafe or duplicate X4 evidence path')
        names.add(name)
        if image not in images:
            raise ValueError('X4 image differs from reviewed inventory: ' + name)
        digest = record['sha256']
        if image == digest:
            data = images[image]
        elif bundle is not None and (bundle / 'originals' / name).is_file():
            data = (bundle / 'originals' / name).read_bytes()
        else:
            pending.append(name)
            continue
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError('X4 original digest differs: ' + name)
        staged[name] = data
        evidence[image] = {'path': 'resident-originals/x4/' + name, 'sha256': digest}
    if require_complete and pending:
        raise ValueError('Missing reviewed X4 originals: ' + ', '.join(pending))
    target = packages / 'resident-originals' / 'x4'
    target.mkdir(exist_ok=False)
    for name, data in staged.items():
        (target / name).write_bytes(data)
    return evidence, pending


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('archive', 'lists', 'packages'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--cohort', type=Path, required=True)
    parser.add_argument('--symbols', type=Path, required=True)
    parser.add_argument('--x4-bundle', type=Path)
    parser.add_argument('--x4-settings', type=Path)
    parser.add_argument('--x4-battery', type=Path)
    parser.add_argument('--require-complete-x4', action='store_true',
                        help='Reject incomplete reviewed X4 evidence before publishing the symbol map')
    args = parser.parse_args(argv)
    if args.require_complete_x4 and args.x4_bundle is None:
        parser.error('--require-complete-x4 requires --x4-bundle')
    receipt = stage(args.archive, (args.packages / 'contexts/contexts.elf').read_bytes(),
                    args.lists.read_bytes(), args.packages,
                    json.loads((PINS / 'files-retained-original-verification.json').read_text()),
                    json.loads((PINS / 'original-symbols.json').read_text()))
    added, missing = stage_x4(args.cohort, args.packages, x4_evidence(), args.x4_bundle,
                              require_complete=args.require_complete_x4, settings=args.x4_settings,
                              battery=args.x4_battery)
    if added.keys() & receipt['symbol_evidence'].keys():
        raise ValueError('X4 evidence conflicts with the existing shared originals')
    receipt['symbol_evidence'].update(added)
    receipt['x4_staged_count'] = len(added)
    receipt['x4_reviewed_but_not_staged'] = missing
    receipt['x4_unresolved_producers'] = [
        name for name, supplied in (('settings.elf', args.x4_settings), ('battery.elf', args.x4_battery))
        if supplied is None]
    with args.symbols.open('x') as handle:
        json.dump(receipt['symbol_evidence'], handle, indent=2, sort_keys=True)
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()
