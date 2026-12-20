#!/usr/bin/env python3
"""Reproduce the retained X4 Battery payload from the public atomic client inputs."""
import argparse
import json
import os
from pathlib import Path
import sys

from reconstruct_home_x4_originals import Sources, RECIPE, checked, require, sha

SELECTED = '321ab1330e5850f697d615f6e505b0821ce6ccd2cc6cd070cb47241b6cbc188f'
ORIGINAL = '848e104a729f7b0c51c83fe126c32582d564940529f74748845a0e2cd19ab38a'
ORIGINAL_SIZE = 219760


def battery_profile(utilities):
    sys.path.insert(0, str(utilities / 'scripts'))
    from native_utility_build import PROFILE, flags
    atomic = json.loads((utilities / 'experimental/x4-atomic-preferences.json').read_text())
    # Match the pinned build_x4_resident_clients renderer selection, with
    # the same opt-in atomic preference contract as the .103 Scanner client.
    defines = [flag for flag in flags('battery') if flag != '-DPORTABLE_QUICK_ACTIONS']
    defines += ['-DPORTABLE_BLE_BROADCAST', '-DPORTABLE_BLE_BROADCAST_DEFAULT_OFF',
                '-DPORTABLE_PAPER_PREFERENCES', '-DPORTABLE_UNPADDED_HOURS']
    defines += ['-D' + name for name in atomic['defines']]
    grants = PROFILE['common_grants'] + PROFILE['app_grants']['battery'] + [
        dict(capability='telemetry.broadcast', api=1, instance_id=0), atomic['additional_grant']]
    return defines, grants


def verify_payload(output, original):
    from check_resident_ui_cohort import elf_file, resident_descriptor, quick_ownership
    baseline = RECIPE.parent / 'current-source-access/x4-125-receipt.json'
    expected = json.loads(baseline.read_text())['target_payloads_in_referenced_baseline']
    require(expected['battery.elf']['sha256'] == SELECTED, 'Battery baseline changed')
    checked(original, ORIGINAL)
    require(original.stat().st_size == ORIGINAL_SIZE, 'Original Battery length differs')
    for name in ('battery.json', 'battery.elf'):
        path = output / name
        checked(path, expected[name]['sha256'])
        require(path.stat().st_size == expected[name]['bytes'], 'Battery payload length differs')
    selected = (output / 'battery.elf').read_bytes()
    label = 'x4/battery.elf'
    require(resident_descriptor(elf_file(selected, label), label) == 2,
            'Battery must remain a foreground client')
    return quick_ownership(selected, 2, label,
                           {expected['battery.elf']['sha256']: original.read_bytes()})


def bind_battery(build, images, packages):
    require(SELECTED in images, 'Selected Battery image absent from X4 cohort')
    for name in ('battery.elf', 'battery.full.elf', 'battery.json'):
        require(not build.is_symlink() and (build / name).is_file()
                and not (build / name).is_symlink(), 'Expected regular Battery input')
    require((build / 'battery.elf').read_bytes() == images[SELECTED],
            'Reconstructed Battery differs from cohort')
    original = build / 'battery.full.elf'
    verify_payload(build, original)
    path = 'resident-originals/x4/battery.elf'
    with (packages / path).open('xb') as handle:
        handle.write(original.read_bytes())
    return {SELECTED: {'sha256': ORIGINAL, 'path': path}}


def reproduce(work, compiler):
    from compact_current_elf import compact
    recipe = json.loads(RECIPE.read_text())
    checked(compiler, recipe['compiler_sha256'])
    pins = {name: recipe['sources']['scanner-' + name] for name in ('runtime', 'system', 'utilities')}
    sources = Sources(work / 'source', pins)
    sources.prepare()
    utilities = sources.paths['utilities']
    defines, grants = battery_profile(utilities)
    import resident_client_build as resident
    os.environ['NATIVE_APP_CC'] = str(compiler)
    args = argparse.Namespace(
        system_apps=sources.paths['system'], system_revision=pins['system']['revision'],
        development_system=False, runtime=sources.paths['runtime'],
        runtime_revision=pins['runtime']['revision'], output=work / 'build',
        display_sdk=utilities / 'docs/recovery/x4-scanner-025/display-sdk', raster_snapshot=True)
    context = resident.prepare(args, argparse.ArgumentParser(), utilities)
    result = resident.build(context, utilities, 'battery', '1.1.19', defines,
                            [utilities / 'Apps/battery.c'], grants,
                            dict(native_time=True, telemetry_default='off', idle_policy='resident-host'))
    output = args.output / 'battery'
    original = output / 'battery.full.elf'
    compaction = compact(output / 'battery.elf', compiler, debug_path=original)
    checked(original, result['elf_sha256'])
    print('Battery full link', original.stat().st_size, sha(original), flush=True)
    ownership = verify_payload(output, original)
    return {'sources': pins, 'compiler_sha256': sha(compiler), 'compaction': compaction,
            'ownership': ownership, 'manifest_sha256': sha(output / 'battery.json'),
            'version': '1.1.19', 'hardware_tested': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--compiler', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=False)
    result = reproduce(args.work.resolve(), args.compiler.absolute())
    with args.receipt.open('x') as handle:
        json.dump(result, handle, sort_keys=True, indent=2)
