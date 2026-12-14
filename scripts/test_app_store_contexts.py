#!/usr/bin/env python3
"""Actual App Store/Files background and resident effects with checked endpoints."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from app_store_scene_support import stage

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('runtime', 'utilities', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    output = args.output.resolve()
    include = stage(args.runtime, ROOT, output, args.utilities)
    flags = ['cc', '-std=c11', '-O0', '-g0', '-Wall', '-Wextra', '-Werror',
             '-Wno-unused-function', '-Wno-missing-field-initializers',
             '-Wno-misleading-indentation', '-I' + str(include), '-I' + str(ROOT / 'Apps')]
    if args.sanitize:
        flags += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                  '-fno-omit-frame-pointer', '-no-pie']
    commands, objects, dependencies = [], [], {}
    environment = {**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0', 'UBSAN_OPTIONS': 'halt_on_error=1'}

    def run(command, label):
        commands.append(list(map(str, command)))
        result = subprocess.run(commands[-1], capture_output=True, text=True, env=environment)
        (output / (label + '.log')).write_text(result.stdout + result.stderr)
        result.check_returncode()
        return result.stdout

    for index, source in enumerate((ROOT / 'test/app_store_scene/context_root_test.c', ROOT / 'Apps/app_store_inventory.c')):
        obj = output / f'{index}.o'
        dep = output / f'{index}.d'
        run([*flags, '-MMD', '-MF', dep, '-c', source, '-o', obj], f'build-{index}')
        objects.append(obj)
        for name in dep.read_text().replace('\\\n', ' ').split(':', 1)[1].split():
            path = Path(name).resolve()
            dependencies[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    binary = output / 'test'
    run([*flags, *objects, '-o', binary], 'link')
    results = [run([binary, str(case)], f'case-{case}').strip() for case in range(18)]
    for path, digest in dependencies.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
    (output / 'receipt.json').write_text(json.dumps({
        'schema': 1, 'sanitize': args.sanitize, 'results': results, 'commands': commands,
        'compiled_inputs': dependencies,
        'scope': 'Production App Store main loop, canonical Files background controller and resident settings effects; deterministic Context/catalog/KV/resident endpoints. Effect bits model previously committed settings; canonical persistence/workflow ordering has its own Utilities suite. No hardware or product admission.',
        'hardware_tested': False, 'product_admission': False,
    }, indent=2) + '\n')
    print('\n'.join(results))


if __name__ == '__main__':
    main()
