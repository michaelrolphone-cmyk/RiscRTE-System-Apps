#!/usr/bin/env python3
"""Execute production resident Home, Scene, Stopwatch and Runtime together.

The selected controller sources are unchanged. Thin witnesses observe dispatch
and module lifetime; display, touch, navigation, storage and clocks are physical
doubles. This is host integration evidence, not target execution or admission.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess

from scene_sdk import stage_sdk
from shared_home_sdk import stage_home_headers

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('runtime', 'utilities', 'display-sdk', 'watch', 'faces-sdk', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    runtime, utilities = args.runtime.resolve(), args.utilities.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    include = stage_sdk(runtime, ROOT, output / 'sdk')
    for header in (ROOT / 'lib/PortableApps/include').glob('*.h'):
        if not (include / header.name).exists():
            shutil.copyfile(header, include / header.name)
    for name in ('RiscDisplayOutputV1.h', 'RiscDisplayOutputPowerV1.h',
                 'RiscDisplayOutputMetricsV1.h', 'RiscDisplayOutputSnapshotV1.h'):
        shutil.copyfile(args.display_sdk / name, include / name)
    for header in args.display_sdk.glob('*.h'):
        if not (include / header.name).exists():
            shutil.copyfile(header, include / header.name)
    stage_home_headers(ROOT, include)
    shutil.copytree(ROOT / 'lib/PortableApps/time', include.parent / 'time')
    inc = ['-I' + str(include), '-I' + str(ROOT / 'sdk/app'),
           '-I' + str(ROOT / 'lib/NativeApps/include')]
    sanitize = (['-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                 '-fno-omit-frame-pointer'] if args.sanitize else [])
    flags = ['-O1', '-g', '-Wall', '-Wextra', '-Werror',
             '-Wno-unused-function', '-Wno-unused-variable', *sanitize]
    record = {'schema': 1, 'scope': __doc__, 'sanitized': args.sanitize,
              'commands': [], 'runs': [], 'status': 'running',
              'hardware_tested': False, 'product_selection_qualified': False,
              'full_boot_executed': False,
              'physical_doubles': ['display', 'touch', 'navigation', 'KV2', 'monotonic clock', 'realtime'],
              'excluded_paths': ['physical sleep and wake', 'optional alarm/radio/context features',
                                 'complete product admission', 'private candidate parity'],
              'existing_records': {'namespace': 2, 'selected': 'stopwatch_utc',
                  'utc_elapsed_ms': 456000, 'raw_elapsed_ms': 123000,
                  'raw_record_preserved': True, 'expected_writes': 1},
              'home_profiles': {}}
    dependencies = set()

    def save():
        (output / 'receipt.json').write_text(json.dumps(record, indent=2) + '\n')

    def run(command, name):
        result = subprocess.run(list(map(str, command)), capture_output=True,
                                text=True, timeout=90, env={**os.environ,
                                'ASAN_OPTIONS': 'detect_leaks=0:halt_on_error=1',
                                'UBSAN_OPTIONS': 'halt_on_error=1'})
        log = output / (name + '.log')
        log.write_text(result.stdout + result.stderr)
        record['commands'].append({'argv': list(map(str, command)),
                                   'returncode': result.returncode,
                                   'log': str(log),
                                   'sha256': hashlib.sha256(log.read_bytes()).hexdigest()})
        save()
        if result.returncode:
            record['status'] = 'failed'
            save()
            raise RuntimeError(str(log))
        return result.stdout

    def collect(path):
        text = path.read_text().replace('\\\n', ' ')
        dependencies.update(Path(n).resolve() for n in shlex.split(text.split(':', 1)[1]))

    def shared(sources, name, defines=(), includes=()):
        objects = []
        for index, source in enumerate(sources):
            obj = output / (name + '-' + str(index) + '.o')
            dep = obj.with_suffix('.d')
            cxx = Path(source).suffix == '.cpp'
            run(['c++' if cxx else 'cc', '-std=c++17' if cxx else '-std=c11', *flags, *inc, *includes, '-fPIC',
                 '-fvisibility=hidden', *defines, '-MMD', '-MF', dep,
                 '-c', source, '-o', obj], name + '-compile-' + str(index))
            collect(dep)
            objects.append(obj)
        run(['c++' if any(Path(s).suffix == '.cpp' for s in sources) else 'cc', *sanitize, '-shared', '-Wl,-Bsymbolic', *objects,
             '-o', output / (name + '.elf')], name + '-link')

    fixture = ROOT / 'test/resident_app_delta'
    shared([ROOT / 'Services/canvas_host/host.c'], 'raster', ['-DRISC_CANVAS_RASTER_PROVIDER'])
    shared([ROOT / 'Services/canvas_input/input.c'], 'input')
    shared([ROOT / 'Services/scene_host/host.c'], 'scene')
    shared([fixture / 'stopwatch_home_client.c'], 'client',
           ['-DSTOPWATCH_SOURCE="' + str(utilities / 'Apps/stopwatch_scene.c') + '"'])
    for index, (name, capability) in enumerate((('display', 'display.output'),
                                               ('touch', 'input.touch.raw'),
                                               ('navigation', 'input.navigation'))):
        shared([fixture / 'stopwatch_home_provider.c'], name,
               [f'-DPROVIDER_INDEX={index}', f'-DPROVIDER_ID="{name}"',
                f'-DPROVIDER_CAP="{capability}"'])
    shared([ROOT / 'test/canvas_runtime/resident_alarm.c'], 'alarm')
    home_flags = ['PORTABLE_SHARED_HOME_CANVAS', 'PORTABLE_RESIDENT_SHELL_HOST',
                  'PORTABLE_RESIDENT_LOADING', 'PORTABLE_QUICK_ACTIONS',
                  'PORTABLE_QUICK_ATOMIC_PREFERENCES', 'PORTABLE_PAPER_TRANSITIONS',
                  'PORTABLE_PAPER_PREFERENCES', 'PORTABLE_INPUT_NAVIGATION',
                  'PORTABLE_APP_SLEEP_LOCAL', 'PORTABLE_ALARM_CLIENT',
                  'ALARM_SERVICE_TAGGED_V2', 'PORTABLE_ALARM_TERMINAL_RETENTION',
                  'PORTABLE_APP_OWNS_TOUCH_CHROME']
    quick = [ROOT / 'lib/PortableApps/src' / name for name in
             ('quick_actions.c', 'quick_session.c', 'quick_render.c')]
    shared([ROOT / 'test/canvas_runtime/resident_home.c', *quick], 'paper-home',
           ['-D' + flag for flag in home_flags])
    record['home_profiles']['paper'] = {
        'source': str(ROOT / 'lib/PortableApps/src/adapter.c'),
        'fixture': str(ROOT / 'test/canvas_runtime/resident_home.c'),
        'defines': home_flags, 'entry': 'focused startup; actual resident launch and callback'}
    if args.watch:
        watch = args.watch.resolve()
        assert args.faces_sdk, '--faces-sdk is required with --watch'
        for header in args.faces_sdk.glob('*.h'):
            if not (include / header.name).exists():
                shutil.copyfile(header, include / header.name)
        face_flags = ['WATCH_HOME_CANVAS', 'WATCH_HOME_CANVAS_INPUT',
                      'WATCH_SHARED_HOME_BOOT', 'WATCH_SHARED_HOME_RETAINED', 'WATCH_RUNTIME_FEATURES',
                      'PORTABLE_DESK_POINTS_SNAPSHOT',
                      'WATCH_RESIDENT_HOST', 'WATCH_CLOCK_LAUNCHER',
                      'WATCH_QUICK_ACTIONS', 'WATCH_SHARED_PREFERENCE_HEADERS',
                      'WATCH_COMPACT_NOVA_ASSETS', 'WATCH_COMPRESSED_CALENDAR_ALPHA',
                      'WATCH_COMPRESSED_FACE_ALPHA', 'PORTABLE_WATCH_NATIVE_HEIGHT']
        record['home_profiles']['color'] = {
            'source': str(watch / 'apps/clock/crown.c'),
            'fixture': str(fixture / 'stopwatch_home_faces.c'),
            'defines': face_flags,
            'entry': 'focused startup; actual guarded canvas, native-faces draw, resident launch and callback',
            'selected_ownership_guards': ['WATCH_SHARED_HOME_BOOT', 'WATCH_SHARED_HOME_RETAINED',
                                          'WATCH_RUNTIME_FEATURES', 'WATCH_HOME_CANVAS_INPUT']}
        shared([fixture / 'stopwatch_home_faces.c', watch / 'apps/clock/viewport.c',
                watch / 'apps/clock/capability_clients.c', watch / 'apps/clock/nova/nova.c',
                watch / 'apps/clock/effects/boot.cpp',
                ROOT / 'lib/PortableApps/src/PortableHomeBoot.c',
                *quick], 'color-home',
               ['-D' + flag for flag in face_flags] +
               ['-DWATCH_CROWN_SOURCE="' + str(watch / 'apps/clock/crown.c') + '"'],
               ['-I' + str(watch / 'include')])

    sources = ['bootstrap/Json.cpp', 'bootstrap/Board.cpp', 'bootstrap/Runtime.cpp',
               'runtime/streams/AppStreamSessions.cpp', 'runtime/streams/ProviderQueueHost.cpp',
               'runtime/drivers/ProviderGraphV2.cpp', 'runtime/drivers/ProviderModuleV2.cpp',
               'runtime/storage/AppDataFiles.cpp']
    objects = []
    for index, source in enumerate([*[runtime / 'src' / n for n in sources],
                                    fixture / 'stopwatch_home_runtime.cpp']):
        obj = output / ('runtime-' + str(index) + '.o')
        dep = obj.with_suffix('.d')
        run(['c++', '-std=c++20', *flags, '-O0', '-Wno-missing-field-initializers',
             '-fno-pie', *inc, *['-I' + str(runtime / n) for n in
             ('src', 'test', 'lib/ArduinoJson/src', 'test/drivers/stubs')],
             '-MMD', '-MF', dep, '-c', source, '-o', obj], 'runtime-compile-' + str(index))
        collect(dep)
        objects.append(obj)
    run(['c++', *sanitize, '-no-pie', '-rdynamic', *objects, '-ldl',
         '-o', output / 'runtime-test'], 'runtime-link')

    def req(cap):
        return {'capability': cap, 'api': 2 if cap == 'alarm.service' else 1}

    def configure(stage, paper):
        def write(name, value):
            (stage / name).write_text(json.dumps(value, indent=2) + '\n')
        providers = {
            'raster': ('canvas-raster', 'ui.canvas.raster', ['display.output', 'ui.presentation-profile']),
            'input': ('canvas-input', 'ui.canvas-input', ['ui.canvas.raster', 'input.navigation'] + ([] if paper else ['input.touch.raw'])),
            'scene': ('scene-host', 'ui.scene', ['display.output', 'input.touch.raw', 'input.navigation', 'platform.clock', 'ui.presentation-profile']),
            'profile': ('scene-presentation-profile', 'ui.presentation-profile', []),
            'display': ('display', 'display.output', []),
            'touch': ('touch', 'input.touch.raw', []),
            'navigation': ('navigation', 'input.navigation', []),
            'alarm': ('alarm', 'alarm.service', []),
        }
        for name, (identity, cap, deps) in providers.items():
            write(name + '.json', {'type': 'driver', 'id': identity, 'version': '0.1.0',
                'driver_abi': 2, 'architecture': 'xtensa-esp32s3', 'file_name': name + '.elf',
                'requires': [req(c) for c in deps], 'provides': [req(cap)]})
        policies = []
        for name, caps in (
            ('default', ['ui.canvas.raster', 'ui.canvas-input', 'display.output', 'alarm.service'] + ([] if paper else ['runtime.realtime-control'])),
            ('client', ['ui.scene', 'storage.key-value', 'runtime.realtime']),
        ):
            write(name + '.json', {'type': 'application', 'id': name, 'version': '0.2.0',
                  'architecture': 'xtensa-esp32s3', 'file_name': name + '.elf',
                  'entry': 'app_main', 'requires': [req(c) for c in caps]})
            policies.append({'manifest': name + '.json', 'grants':
                             [{**req(c), 'instance_id': 2 if c == 'storage.key-value' else 0} for c in caps]})
        write('board.json', {'schema': 'riscrte.board-hardware', 'schema_version': 1,
              'board_id': 'test', 'revision': 'unspecified', 'buses': [], 'devices': []})
        write('boot.json', {'board': 'board.json', 'default_app': 'default.elf',
              'provider_activation': 'demand', 'drivers': [{'manifest': n + '.json'} for n in providers],
              'app_capabilities': policies, 'resident_shell': {'api': 1, 'host': 'default.elf',
              'foreground': ['client.elf']}})

    profiles = [('paper', 480, 800, 1), ('color-240', 240, 240, 5), ('color-466', 466, 466, 5)]
    for name, width, height, fmt in profiles:
        stage = output / name
        stage.mkdir()
        for provider in ('raster', 'input', 'scene', 'client', 'display', 'touch', 'navigation', 'alarm'):
            shutil.copyfile(output / (provider + '.elf'), stage / (provider + '.elf'))
        shared([ROOT / 'Services/scene_profile/profile.c'], name + '-profile',
               ['-DSCENE_PROFILE_PAPER=1'] if fmt == 1 else [])
        shutil.copyfile(output / (name + '-profile.elf'), stage / 'profile.elf')
        shutil.copyfile(output / ('paper-home.elf' if fmt == 1 else 'color-home.elf'), stage / 'default.elf')
        configure(stage, fmt == 1)
        stdout = run([output / 'runtime-test', stage, width, height, fmt], name + '-roundtrip')
        assert 'same running Stopwatch -> Home PASS' in stdout
        record['runs'].append({'profile': name, 'width': width, 'height': height,
                               'format': fmt, 'stdout': stdout})
        print(stdout, end='')
    record['compiled_dependencies'] = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                                        for p in sorted(dependencies)}
    critical = [utilities / 'Apps/stopwatch_scene.c', ROOT / 'Services/scene_host/host.c',
                ROOT / 'Services/canvas_host/host.c', ROOT / 'Services/canvas_input/input.c',
                ROOT / 'lib/PortableApps/src/adapter.c', *quick,
                *[args.watch / 'apps/clock' / n for n in
                  ('crown.c', 'clock_resident.inc', 'clock_canvas.inc', 'launcher_touch.h')]]
    record['owning_source_sha256'] = {str(p.resolve()): hashlib.sha256(p.read_bytes()).hexdigest()
                                     for p in critical}
    record['sdk_sha256'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted(include.glob('*.h'))}
    record['source_commits'] = {name: subprocess.check_output(
        ['git', '-C', str(path), 'rev-parse', 'HEAD'], text=True).strip()
        for name, path in [('System', ROOT), ('Runtime', runtime), ('Utilities', utilities)]}
    if args.watch:
        record['source_commits']['Watch'] = subprocess.check_output(
            ['git', '-C', str(args.watch), 'rev-parse', 'HEAD'], text=True).strip()
    record['source_dirty'] = bool(subprocess.check_output(['git', '-C', str(ROOT), 'status', '--porcelain'], text=True))
    record['binaries'] = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(output.rglob('*.elf'))}
    record['status'] = 'passed'
    save()


if __name__ == '__main__':
    main()
