"""One final Reader relink from two independently observable input positions.

This consumes unchanged compiled objects. It neither compiles/patches source nor
normalizes the resulting ELF, and it never updates the accepted original map.
"""
from pathlib import Path
import copy
import datetime
import hashlib
import io
import json
import struct
import sys

from elftools.elf.elffile import ELFFile

ROOT = Path('/workspace/scratch/54ebd8356555')
WORK = ROOT / 'validation/x4-original-provenance'
PRIOR = WORK / 'reader-producer-group-order'
OUTPUT = WORK / 'reader-evidence-derived-two-positions'
RUNTIME = WORK / 'reader-source/Runtime'
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
prior = json.loads((PRIOR / 'receipt.json').read_text())
selected_path = Path(prior['selected_path'])
selected = selected_path.read_bytes()
assert sha(selected_path) == '395eb0ad04b1c86b26f713b2c82e7d3f2a7a26dd802778bf4d355a5b55b351b2'
assert sha(PRIOR / 'receipt.json') == '9caa968f427e9acb90c46af7a8a218e7f25400c6e6e1ac6c826d0abdacffb46e'
assert sha(PRIOR / 'ebook_reader.elf') == 'faff7e316f395bae21ec1e435eed11509f546e866f59da8b8ba107bb146672de'
groups = copy.deepcopy(prior['groups'])
original_objects = [p for g in groups for p in g['chosen_objects']]
assert len(original_objects) == len(set(original_objects)) == 97
assert prior['object_sha256'] == {p: sha(p) for p in original_objects}
selected_elf = ELFFile(io.BytesIO(selected))

def selected_symbol(name):
    matches = [s for s in selected_elf.get_section_by_name('.symtab').iter_symbols()
               if s.name == name and isinstance(s['st_shndx'], int)]
    assert len(matches) == 1, (name, len(matches))
    s = matches[0]
    return {'name': name, 'address': s['st_value'], 'bytes': s['st_size'],
            'section': selected_elf.get_section(s['st_shndx']).name}

def find_object(group, suffix):
    matches = [p for p in group['chosen_objects'] if Path(p).name.endswith(suffix)]
    assert len(matches) == 1
    return matches[0]

def definition(path, name):
    elf = ELFFile(io.BytesIO(Path(path).read_bytes()))
    matches = [s for s in elf.get_section_by_name('.symtab').iter_symbols()
               if s.name == name and isinstance(s['st_shndx'], int)]
    assert len(matches) == 1, (path, name)
    s = matches[0]
    return {'object': path, 'object_sha256': sha(path), 'name': name,
            'section': elf.get_section(s['st_shndx']).name,
            'offset': s['st_value'], 'bytes': s['st_size'],
            'binding': s['st_info']['bind']}

port = next(g for g in groups if g['group'] == 'Reader port C++')
ft = next(g for g in groups if g['group'] == 'FreeType wrappers C')
offscreen = find_object(port, '-Offscreen.o')
reader_port = find_object(port, '-ReaderPort.o')
debug = find_object(ft, '-ft_ftdebug.o')
bitmap = find_object(ft, '-ft_ftbitmap.o')
mm = find_object(ft, '-ft_ftmm.o')

# Offscreen has one retained BSS contribution, immediately before the first
# existing port object. Keeping every other object's order makes this one slot.
display = selected_symbol('display')
port_first = selected_symbol('_ZZN10HalStorage11getInstanceEvE1s')
assert display == {'name': 'display', 'address': 1329388, 'bytes': 12, 'section': '.bss'}
assert port_first['section'] == '.bss' and port_first['address'] == 1329400
assert display['address'] + display['bytes'] == port_first['address']
offscreen_def = definition(offscreen, 'display')
port_def = definition(reader_port, port_first['name'])
assert offscreen_def['section'] == '.bss.display' and offscreen_def['bytes'] == 12
assert port['chosen_objects'][0] == reader_port
port_before = list(port['chosen_objects'])
port['chosen_objects'].remove(offscreen)
port['chosen_objects'].insert(0, offscreen)

# Numeric code addresses alone are insufficient: Xtensa places some literal-
# free code after literal-bearing code. The retained .xt.prop records carry
# those exact symbol addresses, in the input order preserved by module.ld.
module_text = (RUNTIME / 'sdk/cxx/module.ld').read_text()
assert '.xt.prop      0 : { KEEP (*(.xt.prop .xt.prop.* .gnu.linkonce.prop.*)) }' in module_text
disable = selected_symbol('FT_Trace_Disable')
enable = selected_symbol('FT_Trace_Enable')
bitmap_last = selected_symbol('FT_Bitmap_Convert')
mm_first = selected_symbol('ft_face_get_mm_service')
assert (disable['address'], enable['address']) == (649024, 649032)
assert disable['bytes'] == enable['bytes'] == 5
assert bitmap_last['address'] + bitmap_last['bytes'] == 580374
assert mm_first['address'] == 580380
props = list(struct.iter_unpack('<III', selected_elf.get_section_by_name('.xt.prop').data()))
trace_records = [(649024, 0, 10244), (649024, 5, 2), (649029, 0, 8),
                 (649032, 0, 10244), (649032, 5, 2), (649037, 0, 8)]
matches = [i for i in range(len(props) - len(trace_records) + 1)
           if props[i:i + len(trace_records)] == trace_records]
assert len(matches) == 1
index = matches[0]
assert props[index - 1] == (580374, 0, 8)
assert props[index + 6:index + 9] == [(580376, 0, 10244), (580376, 4, 10241), (580380, 16, 2)]
definitions = [definition(debug, disable['name']), definition(debug, enable['name']),
               definition(bitmap, bitmap_last['name']), definition(mm, mm_first['name'])]
ft_before = list(ft['chosen_objects'])
ft['chosen_objects'].remove(debug)
insert = ft['chosen_objects'].index(bitmap) + 1
assert ft['chosen_objects'][insert] == mm
ft['chosen_objects'].insert(insert, debug)

corrected = [p for g in groups for p in g['chosen_objects']]
assert set(corrected) == set(original_objects)
assert [p for p in corrected if p not in (offscreen, debug)] == [
    p for p in original_objects if p not in (offscreen, debug)]
assert sha(RUNTIME / 'scripts/link_cpp_module.py') == prior['linker_script_sha256']
assert sha(RUNTIME / 'sdk/cxx/module.ld') == prior['module_script_sha256']
assert not OUTPUT.exists()
OUTPUT.mkdir()
derivation = {
    'scope': 'One final evidence-derived two-position relink; no permutation search.',
    'prior_receipt_sha256': sha(PRIOR / 'receipt.json'),
    'selected_sha256': sha(selected_path),
    'offscreen': {'selected_symbols': [display, port_first],
                  'definitions': [offscreen_def, port_def],
                  'before': port_before, 'after': port['chosen_objects'],
                  'unique_slot': 'Before ReaderPort; all remaining port objects keep their order.'},
    'ft_debug': {'selected_symbols': [bitmap_last, disable, enable, mm_first],
                 'definitions': definitions, 'property_record_index': index,
                 'selected_property_records': props[index - 1:index + 9],
                 'before': ft_before, 'after': ft['chosen_objects'],
                 'unique_slot': 'After ft_ftbitmap and before ft_ftmm, which are adjacent after removing only ft_ftdebug.',
                 'limitation': 'Numeric text addresses alone are ambiguous; the unchanged linker script retains input property-record order.'},
    'module_script_sha256': sha(RUNTIME / 'sdk/cxx/module.ld'),
    'all_other_order_unchanged': True,
    'compiled_objects_sha256': prior['object_sha256'],
}
(OUTPUT / 'derivation.json').write_text(json.dumps(derivation, indent=2) + '\n')

sys.path.insert(0, str(RUNTIME / 'scripts'))
from link_cpp_module import link
sys.path.insert(0, str(WORK / 'gate-source/System/scripts'))
from compact_current_elf import evidence
from check_resident_ui_cohort import elf_file, resident_descriptor, quick_ownership
compiler = ROOT / 'home-target-build/platformio/packages/toolchain-xtensa-esp32s3/bin/xtensa-esp32s3-elf-g++'
assert sha(compiler) == prior['compiler_sha256']
start = datetime.datetime.now(datetime.timezone.utc).isoformat()
receipt = link(compiler, corrected, OUTPUT / 'ebook_reader.elf',
               {'app_main', 'app_module_init', 'app_module_fini', 'risc_resident_app_descriptor_v1'})
assert prior['object_sha256'] == {p: sha(p) for p in original_objects}
rebuilt = (OUTPUT / 'ebook_reader.elf').read_bytes()
equal = evidence(selected) == evidence(rebuilt)
receipt.update(start=start, end=datetime.datetime.now(datetime.timezone.utc).isoformat(),
               scope=derivation['scope'], derivation_sha256=sha(OUTPUT / 'derivation.json'),
               helper_sha256=sha(__file__), ordered_objects=corrected,
               compiler_sha256=sha(compiler), linker_script_sha256=sha(RUNTIME / 'scripts/link_cpp_module.py'),
               module_script_sha256=sha(RUNTIME / 'sdk/cxx/module.ld'),
               selected_sha256=sha(selected_path), selected_bytes=len(selected),
               whole_file_identical=selected == rebuilt, loaded_semantics_identical=equal,
               original_mapping_changed=False)
right = ELFFile(io.BytesIO(rebuilt))
a = {s.name:s for s in selected_elf.iter_sections()}
b = {s.name:s for s in right.iter_sections()}
differences = []
for name in sorted(a.keys() | b.keys()):
    if name not in a or name not in b:
        differences.append({'section':name, 'missing':True})
        continue
    x, y = a[name], b[name]
    headers = {k:[x.header[k],y.header[k]] for k in x.header if x.header[k] != y.header[k]}
    if headers or x.data() != y.data():
        offsets = [i for i,(xx,yy) in enumerate(zip(x.data(),y.data())) if xx != yy]
        differences.append({'section':name, 'selected_bytes':len(x.data()), 'rebuilt_bytes':len(y.data()),
                            'header_diff':headers, 'differing_bytes':len(offsets), 'first_offsets':offsets[:20]})
try:
    role = resident_descriptor(elf_file(rebuilt, 'Reader evidence-derived reconstruction'),
                               'Reader evidence-derived reconstruction', required=True)
    ownership = quick_ownership(selected, role, 'Reader evidence-derived reconstruction',
                                {sha(selected_path):rebuilt})
except ValueError as exc:
    ownership = {'error':str(exc)}
comparison = {'sections':differences, 'loaded_semantics_identical':equal, 'ownership':ownership}
(OUTPUT / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
(OUTPUT / 'comparison.json').write_text(json.dumps(comparison, indent=2) + '\n')
print(json.dumps({k:receipt[k] for k in ('bytes','sha256','whole_file_identical','loaded_semantics_identical')}, indent=2))
print(json.dumps(comparison, indent=2))
