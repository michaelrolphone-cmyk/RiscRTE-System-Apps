#!/usr/bin/env python3
"""Verify fixed legacy Stopwatch records through the owning shared controller."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(utilities, include, output):
    output.mkdir(parents=True, exist_ok=False)
    fixture = ROOT / 'test/resident_app_delta/stopwatch_storage.c'
    owning = utilities / 'test/scene/stopwatch_test.c'
    sources = [utilities / name for name in ('Apps/stopwatch_scene.c',
        'Apps/stopwatch_core.h', 'Apps/stopwatch_native_utc_core.h',
        'test/scene/stopwatch_test.c')]
    env = dict(os.environ)
    env.setdefault('ASAN_OPTIONS', 'detect_leaks=0:halt_on_error=1')
    env.setdefault('UBSAN_OPTIONS', 'halt_on_error=1')
    results = []
    for mode in ('normal', 'sanitized'):
        executable = output / ('stopwatch-storage-' + mode)
        command = [os.environ.get('CC', 'cc'), '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror',
                   '-I' + str(include), '-DSTOPWATCH_SCENE_FIXTURE="' + str(owning) + '"',
                   str(fixture), '-o', str(executable)]
        if mode == 'sanitized':
            command += ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-no-pie']
        compiled = subprocess.run(command, capture_output=True, text=True)
        (output / (mode + '-build.log')).write_text(compiled.stdout + compiled.stderr)
        compiled.check_returncode()
        tested = subprocess.run([str(executable)], env=env, capture_output=True, text=True)
        (output / (mode + '.log')).write_text(tested.stdout + tested.stderr)
        tested.check_returncode()
        cases = [line[5:] for line in tested.stdout.splitlines() if line.startswith('PASS ')]
        if len(cases) != 10 or len(set(cases)) != len(cases):
            raise ValueError('Incomplete or duplicate storage scenarios')
        results.append({'mode': mode, 'command': command, 'cases': cases, 'passed': True,
                        'executable_sha256': sha(executable)})
    receipt = {'schema': 1, 'scope': 'Unchanged owning shared controller, storage and clock doubles',
               'sources': {str(path): sha(path) for path in [*sources, fixture, Path(__file__)]},
               'private_namespace': 2, 'records': [
                   {'key': 'stopwatch', 'encoding': 'SW01', 'bytes': 20,
                    'golden': '535730310000000078e001000000000065e9938e'},
                   {'key': 'stopwatch_utc', 'encoding': 'SWU1', 'bytes': 20,
                    'golden': '535755310000000040f5060000000000f06bf0c8'}],
               'results': results, 'device_data_read_or_written': False,
               'hardware_tested': False, 'home_integration_qualified': False}
    (output / 'results.json').write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
    print('Stopwatch existing storage: 10 scenarios passed normally and with sanitizers')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('utilities', 'include', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    run(args.utilities.resolve(), args.include.resolve(), args.output.resolve())
