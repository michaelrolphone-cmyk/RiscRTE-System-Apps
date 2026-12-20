"""Read-only qualification of Reader source/object custody; no build or relink."""
from pathlib import Path
import collections
import datetime
import hashlib
import io
import json
import os
import subprocess
import sys

from elftools.elf.elffile import ELFFile

ROOT = Path('/workspace/scratch/54ebd8356555')
WORK = ROOT / 'validation/x4-original-provenance'
SOURCES = WORK / 'reader-source'
PRODUCTIVITY = SOURCES / 'Productivity'
RUNTIME = SOURCES / 'Runtime'
SYSTEM = SOURCES / 'System'
TARGET = Path('/workspace/shared/x4-reader-regressions-evidence/target')
OUTPUT = WORK / 'reader-evidence-derived-two-positions/source-validation'
assert not OUTPUT.exists()
OUTPUT.mkdir()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
json_sha = lambda value: hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
run = lambda args: subprocess.check_output(list(map(str, args)), text=True).strip()
original = json.loads((WORK / 'reader-reconstruction.json').read_text())
native = json.loads((TARGET / 'ebook-reader/build.json').read_text())
prior = json.loads((WORK / 'reader-producer-group-order/receipt.json').read_text())
linked = json.loads((OUTPUT.parent / 'receipt.json').read_text())

# Verify immutable repository identities and every tracked source blob. Gitlinks
# are recorded separately and the materialized FreeInk checkout is verified too.
repositories = {}
blob_indexes = {}
for name, expected in original['sources'].items():
    path = SOURCES / name
    revision = run(['git', '-C', path, 'rev-parse', 'HEAD'])
    tree = run(['git', '-C', path, 'rev-parse', 'HEAD^{tree}'])
    dirty = run(['git', '-C', path, 'status', '--porcelain', '--untracked-files=no'])
    assert revision == expected['revision'] and tree == expected['tree'] and not dirty
    entries = subprocess.check_output(['git', '-C', str(path), 'ls-files', '--stage', '-z']).split(b'\0')
    verified = []
    gitlinks = []
    index = {}
    for raw in entries:
        if not raw:
            continue
        prefix, rel = raw.split(b'\t', 1)
        mode, object_id, stage = prefix.decode().split()
        relative = os.fsdecode(rel)
        assert stage == '0'
        if mode == '160000':
            gitlinks.append({'path': relative, 'commit': object_id})
            continue
        file = path / relative
        data = os.fsencode(os.readlink(file)) if mode == '120000' else file.read_bytes()
        blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        assert blob == object_id, (name, relative, blob, object_id)
        row = {'path': relative, 'git_blob': blob, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
        verified.append(row)
        index[str(file.resolve())] = row
    repositories[name] = {'revision': revision, 'tree': tree, 'tracked_source_dirty': False,
                          'verified_blob_count': len(verified), 'verified_manifest_sha256': json_sha(verified),
                          'gitlinks': gitlinks}
    blob_indexes.update(index)

sys.path.insert(0, str(PRODUCTIVITY / 'scripts'))
import reader_sources
sys.path.insert(0, str(SYSTEM / 'scripts'))
from scene_sdk import stage_sdk
restaged = reader_sources.stage(SOURCES / 'CrossPoint', OUTPUT / 'upstream')
sdk = stage_sdk(RUNTIME, SYSTEM, OUTPUT / 'sdk')

def file_map(path):
    return {str(p.relative_to(path)): sha(p) for p in sorted(path.rglob('*')) if p.is_file()}

actual_upstream = file_map(TARGET / 'upstream')
expected_upstream = file_map(restaged)
assert actual_upstream == expected_upstream
actual_sdk = file_map(TARGET / 'objects/sdk/include')
expected_sdk = file_map(sdk)
assert actual_sdk == expected_sdk

# Reproduce all cached compiler command/input keys exactly, using the unchanged
# owning compile_reader.py recipe and the original absolute source/output paths.
# This verifies the 97-object inventory without invoking either compiler.
upstream = TARGET / 'upstream'
include = TARGET / 'objects/sdk/include'
cpp, cc, inc = reader_sources.inputs(upstream)
cpp += list((PRODUCTIVITY / 'reader/port').glob('*.cpp')) + list((PRODUCTIVITY / 'reader').glob('*.cpp'))
cpp += [RUNTIME / 'sdk/cxx/RiscCppRuntime.cpp', RUNTIME / 'sdk/cxx/upstream/tree.cc', RUNTIME / 'sdk/cxx/upstream/hash_bytes.cc']
cpp += [SOURCES / 'png/src/PNGdec.cpp', SOURCES / 'jpeg/src/JPEGDEC.cpp']
inc = [PRODUCTIVITY / 'reader/port', include, RUNTIME / 'sdk/cxx'] + inc + [SOURCES / 'png/src', SOURCES / 'jpeg/src', upstream / 'lib/uzlib/src']
cc += list((upstream / 'lib/uzlib/src').glob('*.c')) + list((SOURCES / 'png/src').glob('*.c'))
headers = [p for d in [PRODUCTIVITY / 'reader', include, upstream, RUNTIME / 'sdk/cxx'] for p in sorted(d.rglob('*.h'))]
dep_hash = hashlib.sha256(b''.join(p.read_bytes() for p in headers)).digest()
common = ['-Os', '-fno-ivopts', '-fPIC', '-ffunction-sections', '-fdata-sections', '-fstack-usage',
          '-DRISC_READER_VECTOR_FONTS', '-DXML_DTD', '-DXML_GE=1', '-DXML_NS', '-DHAVE_MEMMOVE',
          '-DBYTEORDER=1234', '-DXML_CONTEXT_BYTES=1024', '-DXML_STATIC', '-DFT_CONFIG_OPTION_DISABLE_FILE_SYSTEM',
          '-DPNG_NO_LOGGING', '-include', str(PRODUCTIVITY / 'reader/port/Arduino.h'),
          '-mtext-section-literals', '-mlongcalls', '-fvisibility=hidden']
toolbase = ROOT / 'home-target-build/platformio/packages/toolchain-xtensa-esp32s3/bin/xtensa-esp32s3-elf-'
cxx, c = str(toolbase) + 'g++', str(toolbase) + 'gcc'
assert sha(cxx) == linked['compiler_sha256'] and sha(c) == original['compiler_sha256']
commands = []
ordered_objects = []
for source in cpp + cc:
    name = hashlib.sha256(str(source.resolve()).encode()).hexdigest()[:12] + '-' + source.stem + '.o'
    obj = TARGET / 'objects' / name
    flags = common[:]
    cxx_source = source.suffix in ('.cpp', '.cc')
    if cxx_source:
        flags = ['-include', str(RUNTIME / 'sdk/cxx/TemplateConfig.h')] + flags
    if source.suffix == '.c':
        flags[flags.index('-include') + 1] = str(PRODUCTIVITY / 'reader/port/CCompat.h')
    cmd = [cxx if cxx_source else c, *flags,
           *(['-std=c++17', '-fno-exceptions', '-fno-rtti', '-fno-threadsafe-statics'] if cxx_source else ['-std=c99']),
           *['-I' + str(i) for i in inc], '-c', str(source), '-o', str(obj)]
    key = hashlib.sha256((' '.join(cmd)).encode() + source.read_bytes() + dep_hash).hexdigest()
    assert obj.with_suffix('.key').read_text() == key, source
    assert sha(obj) == prior['object_sha256'][str(obj)]
    if source.is_relative_to(upstream):
        authority = {'staged_path': str(source.relative_to(upstream)), 'staged_sha256': expected_upstream[str(source.relative_to(upstream))]}
    else:
        authority = blob_indexes[str(source.resolve())]
    commands.append({'source': str(source), 'source_sha256': sha(source), 'source_authority': authority,
                     'object': str(obj), 'object_sha256': sha(obj), 'cache_key': key, 'command': cmd})
    ordered_objects.append(str(obj))
assert ordered_objects == json.loads((TARGET / 'objects/objects.json').read_text())
assert len(commands) == 97
assert all(sha(p) == digest for p, digest in native['input_sha256'].items())
assert all(sha(TARGET / 'ebook-reader' / p) == digest for p, digest in native['asset_sha256'].items())

# The historical Runtime validator and unchanged System ownership implementation
# must accept the reconstructed symbol input and its selected loaded image.
validator = TARGET / 'validate-elf'
validation = []
selected_path = Path(prior['selected_path'])
rebuilt_path = OUTPUT.parent / 'ebook_reader.elf'
for label, path in [('selected', selected_path), ('source-reconstruction', rebuilt_path)]:
    proc = subprocess.run([str(validator), str(path)], capture_output=True, text=True)
    (OUTPUT / (label + '-native-validation.log')).write_text(proc.stdout + proc.stderr)
    assert proc.returncode == 0, (label, proc.stdout, proc.stderr)
    validation.append({'label': label, 'elf_sha256': sha(path), 'exit_code': proc.returncode,
                       'log_sha256': sha(OUTPUT / (label + '-native-validation.log'))})
sys.path.insert(0, str(WORK / 'gate-source/System/scripts'))
from compact_current_elf import evidence
from check_resident_ui_cohort import elf_file, resident_descriptor, quick_ownership
selected, rebuilt = selected_path.read_bytes(), rebuilt_path.read_bytes()
assert evidence(selected) == evidence(rebuilt)
role = resident_descriptor(elf_file(rebuilt, 'Reader source custody'), 'Reader source custody', required=True)
assert role == 2
ownership = quick_ownership(selected, role, 'Reader source custody', {sha(selected_path): rebuilt})
assert ownership['quick_renderers'] == []
symtab = ELFFile(io.BytesIO(rebuilt)).get_section_by_name('.symtab')
types = collections.Counter(s['st_info']['type'] for s in symtab.iter_symbols())
locals_count = sum(1 for s in symtab.iter_symbols() if s['st_info']['bind'] == 'STB_LOCAL' and s['st_info']['type'] in ('STT_FUNC', 'STT_OBJECT'))
section = ELFFile(io.BytesIO(rebuilt)).get_section_by_name('.xt.prop')
assert section['sh_flags'] & 2 == 0
record = {
    'schema': 'reader-source-custody-v1',
    'scope': 'Pinned source and staging verification plus unchanged native/loaded-symbol/Quick-ownership validation. No additional build, link, source change, or ELF normalization.',
    'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'helper_sha256': sha(__file__),
    'repositories': repositories,
    'owning_recipe': {'repository': 'michaelrolphone-cmyk/RiscRTE-Productivity', 'commit': original['sources']['Productivity']['revision'],
                      'path': 'scripts/build_reader.py', 'sha256': sha(PRODUCTIVITY / 'scripts/build_reader.py'),
                      'compiler_recipe_sha256': sha(PRODUCTIVITY / 'scripts/compile_reader.py'),
                      'upstream_staging_sha256': sha(PRODUCTIVITY / 'scripts/reader_sources.py'),
                      'sdk_staging_sha256': sha(SYSTEM / 'scripts/scene_sdk.py')},
    'staged_upstream': {'files': len(actual_upstream), 'unchanged_recipe_restage_equal': True, 'manifest_sha256': json_sha(actual_upstream)},
    'staged_sdk': {'files': len(actual_sdk), 'unchanged_recipe_restage_equal': True, 'manifest_sha256': json_sha(actual_sdk)},
    'compiler_input_header_count': len(headers), 'compiler_input_header_aggregate_sha256': dep_hash.hex(),
    'compiler_cache_keys_verified': len(commands), 'object_bytes_unchanged': True,
    'native_record_input_hashes_verified': len(native['input_sha256']),
    'native_record_asset_hashes_verified': len(native['asset_sha256']),
    'compiler_sha256': {'gcc': sha(c), 'g++': sha(cxx)},
    'native_validator': {'sha256': sha(validator), 'runtime_revision': original['sources']['Runtime']['revision'], 'results': validation},
    'selected_sha256': sha(selected_path), 'source_reconstruction_sha256': sha(rebuilt_path),
    'selected_bytes': len(selected), 'source_reconstruction_bytes': len(rebuilt),
    'whole_file_identical': selected == rebuilt, 'loaded_semantics_identical': True,
    'remaining_section_difference': {'name': '.xt.prop', 'flags': section['sh_flags'], 'allocated': False, 'differing_bytes': 1310},
    'resident_role': role, 'quick_ownership': ownership,
    'symbol_table': {'types': dict(types), 'local_function_object_count': locals_count},
    'gate_revision': run(['git', '-C', WORK / 'gate-source/System', 'rev-parse', 'HEAD']),
    'gate_files': {p: sha(WORK / 'gate-source/System/scripts' / p) for p in ('compact_current_elf.py', 'check_resident_ui_cohort.py')},
    'original_map_changed': False, 'candidate_bytes_changed': False, 'hardware_tested': False,
}
(OUTPUT / 'compile-inputs.json').write_text(json.dumps(commands, indent=2) + '\n')
(OUTPUT / 'staged-inputs.json').write_text(json.dumps({'upstream': actual_upstream, 'sdk': actual_sdk}, indent=2) + '\n')
record['compile_inputs_sha256'] = sha(OUTPUT / 'compile-inputs.json')
record['staged_inputs_sha256'] = sha(OUTPUT / 'staged-inputs.json')
(OUTPUT / 'receipt.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps(record, indent=2))
