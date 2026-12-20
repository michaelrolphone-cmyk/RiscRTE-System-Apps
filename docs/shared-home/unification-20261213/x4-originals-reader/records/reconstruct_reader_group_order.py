from pathlib import Path
import datetime,hashlib,io,json,subprocess,sys
from elftools.elf.elffile import ELFFile
root=Path('/workspace/scratch/54ebd8356555');work=root/'validation/x4-original-provenance';sources=work/'reader-source';productivity=sources/'Productivity';runtime=sources/'Runtime';target=Path('/workspace/shared/x4-reader-regressions-evidence/target');upstream=target/'upstream';objects_dir=target/'objects';output=work/'reader-producer-group-order';assert not output.exists();output.mkdir()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
sys.path.insert(0,str(productivity/'scripts'));import reader_sources
sys.path.insert(0,str(runtime/'scripts'));from link_cpp_module import link
sys.path.insert(0,str(work/'gate-source/System/scripts'));from compact_current_elf import evidence
from check_resident_ui_cohort import elf_file,resident_descriptor,quick_ownership
selected_path=root/'validation/shared-home-recovery/cohort/composed/x4/after-sd/Apps/ebook-reader/ebook_reader.elf';selected=selected_path.read_bytes();assert sha(selected_path)=='395eb0ad04b1c86b26f713b2c82e7d3f2a7a26dd802778bf4d355a5b55b351b2'
mapping=json.loads((work/'reader-object-file-map.json').read_text());selected_order=mapping['selected_file_order'];ranks={name:i for i,name in enumerate(selected_order) if selected_order.count(name)==1};original_objects=json.loads((objects_dir/'objects.json').read_text());assert len(original_objects)==97
known={row['object']:row['file'] for row in mapping['compiled_objects']};assert set(known)==set(original_objects)
def obj(source):return str(objects_dir/(hashlib.sha256(str(source.resolve()).encode()).hexdigest()[:12]+'-'+source.stem+'.o'))
excluded={'ContentProtection.cpp','BookKey.cpp','ObfuscationUtils.cpp','PersistableStore.cpp'};groups=[]
def add(label,paths,mutable=False):
 paths=[Path(p) for p in paths]
 if not paths:return
 old=[obj(p) for p in paths]
 for p,o in zip(paths,old):assert o in known and known[o]==p.name,(label,p,o,known.get(o))
 ordered=sorted(old,key=lambda p:ranks.get(known[p],len(selected_order))) if mutable else old
 groups.append({'group':label,'glob_order_inferred':mutable,'producer_sources':list(map(str,paths)),'producer_objects':old,'chosen_objects':ordered,'chosen_names':[known[o] for o in ordered],'selected_symbol_ranks':[ranks.get(known[o]) for o in ordered]})
for lib in reader_sources.LIBS:add('C++ library '+lib,[p for p in (upstream/'lib'/lib).rglob('*.cpp') if p.name not in excluded],True)
add('Fixed ReaderFontSizes',[upstream/'src/ReaderFontSizes.cpp'])
add('Fixed FreeInk C++',[upstream/'freeink-font/src'/n for n in ('FtFont.cpp','Gpos.cpp','Gsub.cpp')])
add('Reader port C++',(productivity/'reader/port').glob('*.cpp'),True)
add('Reader application C++',(productivity/'reader').glob('*.cpp'),True)
add('Fixed Runtime C++',[runtime/'sdk/cxx/RiscCppRuntime.cpp',runtime/'sdk/cxx/upstream/tree.cc',runtime/'sdk/cxx/upstream/hash_bytes.cc'])
add('Fixed PNG and JPEG C++',[sources/'png/src/PNGdec.cpp',sources/'jpeg/src/JPEGDEC.cpp'])
for lib in reader_sources.LIBS:
 if lib in ('uzlib','MiniBidi'):add('C library '+lib,(upstream/'lib'/lib).glob('*.c'),True)
add('Fixed expat C',[upstream/'lib/expat'/n for n in ('xmlparse.c','xmlrole.c','xmltok.c')])
add('Fixed miniz C',[upstream/'lib/miniz/src/miniz_impl.c'])
add('FreeType wrappers C',(upstream/'freeink-font/src/freetype').glob('*.c'),True)
add('Fixed FreeInk FontAlloc C',[upstream/'freeink-font/src/FontAlloc.c'])
add('uzlib C',(upstream/'lib/uzlib/src').glob('*.c'),True)
add('PNG C',(sources/'png/src').glob('*.c'),True)
flattened=[o for g in groups for o in g['producer_objects']];assert flattened==original_objects,'Exact original producer group order not reconstructed'
ordered=[o for g in groups for o in g['chosen_objects']];assert len(ordered)==97 and set(ordered)==set(original_objects)
original_hashes={o:sha(Path(o)) for o in original_objects};compiler=root/'home-target-build/platformio/packages/toolchain-xtensa-esp32s3/bin/xtensa-esp32s3-elf-g++';start=datetime.datetime.now(datetime.timezone.utc).isoformat()
receipt=link(compiler,ordered,output/'ebook_reader.elf',{'app_main','app_module_init','app_module_fini','risc_resident_app_descriptor_v1'})
assert original_hashes=={o:sha(Path(o)) for o in original_objects};rebuilt=(output/'ebook_reader.elf').read_bytes();equal=evidence(selected)==evidence(rebuilt)
receipt.update(start=start,end=datetime.datetime.now(datetime.timezone.utc).isoformat(),scope='One producer-group-constrained order reconstruction. Fixed source lists and phase order unchanged; only unsorted glob groups ordered by selected STT_FILE rank. All 97 compiled object bytes unchanged. Unmodified owning Runtime linker and flags; no source or ELF modification.',groups=groups,object_sha256=original_hashes,compiler_sha256=sha(compiler),linker_script_sha256=sha(runtime/'scripts/link_cpp_module.py'),module_script_sha256=sha(runtime/'sdk/cxx/module.ld'),reader_sources_script_sha256=sha(productivity/'scripts/reader_sources.py'),compile_reader_script_sha256=sha(productivity/'scripts/compile_reader.py'),original_compile_receipt='reader-reconstruction.json',original_compile_receipt_sha256=sha(work/'reader-reconstruction.json'),selected_path=str(selected_path),selected_sha256=sha(selected_path),selected_bytes=len(selected),whole_file_identical=selected==rebuilt,loaded_semantics_identical=equal,original_mapping_changed=False)
left=ELFFile(io.BytesIO(selected));right=ELFFile(io.BytesIO(rebuilt));a={s.name:s for s in left.iter_sections()};b={s.name:s for s in right.iter_sections()};differences=[]
for name in sorted(a.keys()|b.keys()):
 if name not in a or name not in b:differences.append({'section':name,'missing':True});continue
 x,y=a[name],b[name];header={k:[x.header[k],y.header[k]] for k in x.header if x.header[k]!=y.header[k]};data_equal=x.data()==y.data()
 if header or not data_equal:
  offsets=[i for i,(xx,yy) in enumerate(zip(x.data(),y.data())) if xx!=yy]
  differences.append({'section':name,'selected_bytes':len(x.data()),'rebuilt_bytes':len(y.data()),'data_equal':data_equal,'header_diff':header,'differing_bytes':len(offsets),'first_offsets':offsets[:20]})
try:
 role=resident_descriptor(elf_file(rebuilt,'Reader group reconstruction'),'Reader group reconstruction',required=True)
 ownership=quick_ownership(selected,role,'Reader group reconstruction',{sha(selected_path):rebuilt})
except ValueError as e:ownership={'error':str(e)}
comparison={'sections':differences,'loaded_semantics_identical':equal,'ownership':ownership}
(output/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');(output/'comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
print(json.dumps({k:receipt[k] for k in ('bytes','sha256','whole_file_identical','loaded_semantics_identical')},indent=2));print(json.dumps(comparison,indent=2)[:6500])
