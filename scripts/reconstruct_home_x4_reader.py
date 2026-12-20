#!/usr/bin/env python3
"""Rebuild the reviewed Reader symbol input from its pinned public sources.

The selected product image is read only. Every compiled object and the final
link must match the already reviewed digests; no ELF bytes are normalized.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

RECORDS = (Path(__file__).resolve().parents[1] /
           'docs/shared-home/unification-20261213/x4-originals-reader/records')
OLD_SOURCES = '/workspace/scratch/54ebd8356555/validation/x4-original-provenance/reader-source'
OLD_TARGET = '/workspace/shared/x4-reader-regressions-evidence/target'
REPOSITORIES = {
    'Productivity': 'michaelrolphone-cmyk/RiscRTE-Productivity',
    'System': 'michaelrolphone-cmyk/RiscRTE-System-Apps',
    'Runtime': 'michaelrolphone-cmyk/RiscRTE',
    'CrossPoint': 'crosspoint-reader/crosspoint-reader',
    'CrossPoint/freeink-sdk': 'Free-Ink/freeink-sdk',
    'png': 'bitbank2/PNGdec', 'jpeg': 'bitbank2/JPEGDEC',
}
SELECTED = '395eb0ad04b1c86b26f713b2c82e7d3f2a7a26dd802778bf4d355a5b55b351b2'
ORIGINAL = '4bb62c0a4d5ae63c41168ff9ec8ae233f782d918414d3ff861cde3342b7b228f'


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def record(name):
    return json.loads((RECORDS / name).read_text())


def run(command, **kwargs):
    if 'env' not in kwargs:
        environment = os.environ.copy()
        if environment.get('SSL_CERT_FILE'):
            environment.setdefault('GIT_SSL_CAINFO', environment['SSL_CERT_FILE'])
        kwargs['env'] = environment
    return subprocess.run(list(map(str, command)), check=True, **kwargs)


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).strip()


def json_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def checkout(root, name, expected):
    path = root / name
    url = 'https://github.com/' + REPOSITORIES[name] + '.git'
    if not (path / '.git').is_dir():
        require(not path.exists() or not any(path.iterdir()), 'Nonempty Reader checkout: ' + str(path))
        path.mkdir(parents=True, exist_ok=True)
        run(['git', 'init', '--quiet', path])
        run(['git', '-C', path, 'remote', 'add', 'origin', url])
    has_head = subprocess.run(['git', '-C', str(path), 'rev-parse', '--verify', 'HEAD'],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if not has_head:
        require(git(path, 'remote', 'get-url', 'origin') == url and
                not any(child.name != '.git' for child in path.iterdir()),
                'Unexpected interrupted Reader checkout: ' + str(path))
        run(['git', '-C', path, 'fetch', '--quiet', '--depth=1', 'origin', expected['revision']])
        run(['git', '-C', path, 'checkout', '--quiet', '--detach', 'FETCH_HEAD'])
    require(git(path, 'rev-parse', 'HEAD') == expected['revision'] and
            git(path, 'rev-parse', 'HEAD^{tree}') == expected['tree'],
            'Reader source revision/tree differs: ' + name)
    require(not git(path, 'status', '--porcelain', '--untracked-files=no'),
            'Reader source is modified: ' + name)
    rows, links = [], []
    entries = subprocess.check_output(['git', '-C', str(path), 'ls-files', '--stage', '-z'])
    for entry in entries.split(b'\0'):
        if not entry:
            continue
        prefix, rel = entry.split(b'\t', 1)
        mode, sha, stage = prefix.decode().split()
        relative = os.fsdecode(rel)
        require(stage == '0', 'Unmerged Reader source: ' + relative)
        if mode == '160000':
            links.append({'path': relative, 'commit': sha})
            continue
        file = path / relative
        data = os.fsencode(os.readlink(file)) if mode == '120000' else file.read_bytes()
        actual = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        require(actual == sha, 'Reader Git blob differs: ' + name + '/' + relative)
        rows.append({'path': relative, 'git_blob': sha,
                     'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)})
    require(len(rows) == expected['verified_blob_count'] and
            json_digest(rows) == expected['verified_manifest_sha256'] and links == expected['gitlinks'],
            'Reader source inventory differs: ' + name)
    return name, {'revision': expected['revision'], 'tree': expected['tree'], 'verified_blobs': len(rows)}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def file_map(path):
    return {p.relative_to(path).as_posix(): digest(p) for p in sorted(path.rglob('*')) if p.is_file()}


def reconstruct_reader(work, compiler, selected_path, output_path):
    work, compiler = Path(work).resolve(), Path(compiler).resolve()
    selected_path, output_path = Path(selected_path).resolve(), Path(output_path).resolve()
    require(digest(selected_path) == SELECTED, 'Reader selected image differs')
    require(not output_path.exists(), 'Reader output already exists')
    verification = record('reader-source-verification.json')
    cxx = compiler.with_name(compiler.name.removesuffix('gcc') + 'g++')
    require(digest(compiler) == verification['compiler_sha256']['gcc'] and
            digest(cxx) == verification['compiler_sha256']['g++'], 'Reader compiler differs')
    sources, target = work / 'sources', work / 'target'
    sources.mkdir(parents=True, exist_ok=True)
    pins = verification['repositories']
    primary = [name for name in REPOSITORIES if '/' not in name]
    with ThreadPoolExecutor(max_workers=4) as pool:
        result = dict(pool.map(lambda name: checkout(sources, name, pins[name]), primary))
    name = 'CrossPoint/freeink-sdk'
    key, value = checkout(sources, name, pins[name])
    result[key] = value
    recipe = verification['owning_recipe']
    for path, expected in (
        (sources / 'Productivity/scripts/build_reader.py', recipe['sha256']),
        (sources / 'Productivity/scripts/compile_reader.py', recipe['compiler_recipe_sha256']),
        (sources / 'Productivity/scripts/reader_sources.py', recipe['upstream_staging_sha256']),
        (sources / 'System/scripts/scene_sdk.py', recipe['sdk_staging_sha256']),
    ):
        require(digest(path) == expected, 'Reader owning recipe differs: ' + str(path))
    target.mkdir(exist_ok=True)
    staging = load_module('home_x4_reader_sources', sources / 'Productivity/scripts/reader_sources.py')
    upstream = staging.stage(sources / 'CrossPoint', target / 'upstream')
    sdk_module = load_module('home_x4_reader_sdk', sources / 'System/scripts/scene_sdk.py')
    include = sdk_module.stage_sdk(sources / 'Runtime', sources / 'System', target / 'objects/sdk')
    staged = record('reader-staged-inputs.json')
    require(file_map(upstream) == staged['upstream'] and file_map(include) == staged['sdk'],
            'Reader staged upstream/SDK differs')
    inputs = record('reader-compile-inputs.json')
    final = record('reader-final-receipt.json')
    require(len(inputs) == 97 and len(final['ordered_objects']) == 97 and
            set(final['ordered_objects']) == {row['object'] for row in inputs},
            'Reader reviewed object inventory differs')

    def translate(value):
        return value.replace(OLD_SOURCES, str(sources)).replace(OLD_TARGET, str(target))

    # Preserve original __FILE__/__BASE_FILE__ spellings without requiring a
    # runner-specific absolute directory. Full object hashes prove that the
    # prefix mapping changes no compiled bytes from the reviewed inputs.
    maps = ['-fmacro-prefix-map=' + str(sources) + '=' + OLD_SOURCES,
            '-fmacro-prefix-map=' + str(target) + '=' + OLD_TARGET]
    objects = {}
    for number, row in enumerate(inputs, 1):
        source = Path(translate(row['source']))
        require(digest(source) == row['source_sha256'], 'Reader source input differs: ' + str(source))
        command = [translate(arg) for arg in row['command']]
        command[0] = str(cxx if row['command'][0].endswith('g++') else compiler)
        command[1:1] = maps
        obj = Path(translate(row['object']))
        obj.parent.mkdir(parents=True, exist_ok=True)
        completed = subprocess.run(command, capture_output=True, text=True)
        if completed.returncode:
            raise RuntimeError('Reader compile failed: ' + str(source) + '\n' + completed.stderr)
        require(digest(obj) == row['object_sha256'], 'Reader compiled object differs: ' + str(source))
        objects[row['object']] = str(obj)
        if number % 20 == 0 or number == len(inputs):
            print('Reader exact objects: ' + str(number) + '/97', flush=True)
    runtime = sources / 'Runtime'
    require(digest(runtime / 'scripts/link_cpp_module.py') == final['linker_script_sha256'] and
            digest(runtime / 'sdk/cxx/module.ld') == final['module_script_sha256'],
            'Reader owning linker recipe differs')
    linker = load_module('home_x4_reader_link', runtime / 'scripts/link_cpp_module.py')
    linked = target / 'reader-reviewed.elf'
    link = linker.link(cxx, [objects[name] for name in final['ordered_objects']], linked,
                       {'app_main', 'app_module_init', 'app_module_fini', 'risc_resident_app_descriptor_v1'})
    require(linked.stat().st_size == 1918724 and digest(linked) == ORIGINAL,
            'Reader final original differs from reviewed evidence')
    from check_resident_ui_cohort import elf_file, resident_descriptor, quick_ownership
    role = resident_descriptor(elf_file(linked.read_bytes(), 'Reconstructed Reader'), 'Reconstructed Reader')
    require(role == 2, 'Reader resident role differs')
    ownership = quick_ownership(selected_path.read_bytes(), role, 'Reconstructed Reader',
                                {SELECTED: linked.read_bytes()})
    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(linked, output_path)
    receipt = {'schema': 1, 'selected_sha256': SELECTED, 'original_sha256': ORIGINAL,
               'original_bytes': 1918724, 'sources': result, 'objects_verified': len(objects),
               'upstream_files_verified': len(staged['upstream']), 'sdk_files_verified': len(staged['sdk']),
               'compiler_sha256': verification['compiler_sha256'], 'link': link,
               'resident_role': role, 'quick_ownership': ownership, 'loaded_semantics_identical': True,
               'selected_image_changed': False, 'whole_file_identical_to_selected': False,
               'hardware_tested': False}
    (work / 'reconstruction.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('work', 'compiler', 'selected', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(reconstruct_reader(args.work, args.compiler, args.selected, args.output), indent=2))


if __name__ == '__main__':
    main()
