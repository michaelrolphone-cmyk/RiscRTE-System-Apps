#!/usr/bin/env python3
"""Replay the public Settings 1.3.29 producer without changing the selected ELF."""
import argparse
import hashlib
import json
import os
from pathlib import Path

from reconstruct_home_x4_originals import Sources, RECIPE, checked, require, run

OWNER = 'michaelrolphone-cmyk/RiscRTE'
SOURCES = {
    'receipt': {'repository': OWNER + '-System-Apps', 'revision': 'cb093157dcddae07165d130d6117d4aef9f59dc0'},
    'system': {'repository': OWNER + '-System-Apps', 'revision': '5b28172e979b5f008da19e9a00a3b98e35937974'},
    'time': {'repository': OWNER, 'revision': '274bc66f193cbe29018d2a85c9400cb0dce8aacc'},
    'resident': {'repository': OWNER, 'revision': 'a91edf3fada6a559ec107186dd163d0c8da10d29'},
    'alarm': {'repository': OWNER + '-Utilities', 'revision': 'e80172353fcb9e6519ca9d9b2a4d43c69c1bc91d'},
}
RECEIPT = 'receipts/x4-settings129-exact-retained-20261016'
RECIPE_FILES = {
    'reconstruction-and-tests.patch': 'dd3ee0896a28d18790c0db94cda719697eb76e01773aeff67d8530bed6ec841b',
    'build.sh': '684630608614f5df7efff741cf91da63b2ae157d150fa6a6860091ea6aeb54d1',
    'reproduce.py': '4a9d8125acbd8ba2f42e889e4c890d9aef2df52a77a4cecc63550effa01b5526',
    'settings-build-record.json': '42a6889ed71d13ab7cecb79bf69ef24f22c22c0e3c512ee6fb220383313cc5ec',
}
SELECTED = '1c4914ed12749cb076019dd255c40939d73a6be10f1eda069c4e5d68b48148b7'
ORIGINAL = '950c0b9554d571e7d7e89ca25aa5e8dc2e137f3712691e7f91874224d0c2a5fa'
SELECTED_SIZE, ORIGINAL_SIZE = 153132, 238676


def verify_inputs(root, pins, count):
    require(len(pins) == count, 'Settings source inventory changed')
    for name, digest in pins.items():
        checked(root / name, digest)


def verify_pair(selected, original):
    from check_resident_ui_cohort import elf_file, quick_ownership, resident_descriptor
    label = 'x4/settings.elf'
    require(len(selected) == SELECTED_SIZE and hashlib.sha256(selected).hexdigest() == SELECTED,
            'Selected Settings image differs')
    require(len(original) == ORIGINAL_SIZE and hashlib.sha256(original).hexdigest() == ORIGINAL,
            'Settings original differs')
    require(resident_descriptor(elf_file(selected, label), label) == 2,
            'Settings must be a foreground client')
    # Includes loaded-semantics equivalence, local symbols and Quick exclusion.
    return quick_ownership(selected, 2, label, {SELECTED: original})


def reconstruct(work, compiler):
    work = work.resolve()
    compiler = compiler.absolute()
    checked(compiler, json.loads(RECIPE.read_text())['compiler_sha256'])
    work.mkdir(parents=True, exist_ok=False)
    sources = Sources(work / 'sources', SOURCES)
    sources.prepare()
    recipe = sources.paths['receipt'] / RECEIPT
    for name, pin in RECIPE_FILES.items():
        checked(recipe / name, pin)
    system = sources.paths['system']
    run(['git', 'apply', recipe / 'reconstruction-and-tests.patch'], cwd=system)
    record = json.loads((recipe / 'settings-build-record.json').read_text())
    verify_inputs(system, record['source_sha256'], 258)
    output = work / 'build'
    env = dict(os.environ, NATIVE_APP_CC=str(compiler), OUTPUT=str(output),
               SYSTEM_SOURCE=str(system), NATIVE_TIME_RUNTIME_REPO=str(sources.paths['time']),
               RESIDENT_RUNTIME_REPO=str(sources.paths['resident']),
               UTILITIES_REPO=str(sources.paths['alarm']), EXTRA_CC_FLAGS='', DUMP_CC='',
               RETAINED_ELF='')
    run(['sh', recipe / 'build.sh'], env=env, cwd=system)
    sdk = json.loads((system / 'test/native_apps/retained_rtc_sdk_hashes.json').read_text())
    verify_inputs(output / 'native-time-sdk', sdk, 110)
    result = verify_pair((output / 'settings-discard.elf').read_bytes(),
                         (output / 'settings.elf').read_bytes())
    return {'sources': SOURCES, 'inputs': RECIPE_FILES, 'selected_sha256': SELECTED,
            'original_sha256': ORIGINAL, 'version': '1.3.29', 'ownership': result,
            'source_files': 258, 'sdk_files': 110, 'hardware_tested': False}


def bind_settings(build, images, packages):
    require(SELECTED in images, 'Selected Settings image absent from X4 cohort')
    for name in ('settings.elf', 'settings-discard.elf'):
        require(not build.is_symlink() and (build / name).is_file()
                and not (build / name).is_symlink(), 'Expected regular Settings ELF')
    selected = images[SELECTED]
    require((build / 'settings-discard.elf').read_bytes() == selected,
            'Reconstructed Settings differs from cohort')
    original = (build / 'settings.elf').read_bytes()
    verify_pair(selected, original)
    path = 'resident-originals/x4/settings.elf'
    with (packages / path).open('xb') as handle:
        handle.write(original)
    return {SELECTED: {'sha256': ORIGINAL, 'path': path}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('work', 'compiler', 'receipt'):
        parser.add_argument('--' + arg, type=Path, required=True)
    args = parser.parse_args()
    result = reconstruct(args.work, args.compiler)
    with args.receipt.open('x') as handle:
        json.dump(result, handle, sort_keys=True, indent=2)
