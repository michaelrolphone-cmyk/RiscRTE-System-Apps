"""Independent root review of the frozen Reader symbol-custody increment."""
import hashlib, io, json, os, subprocess, sys
from pathlib import Path
from elftools.elf.elffile import ELFFile

ROOT=Path('/workspace/scratch/54ebd8356555')
ADD=ROOT/'validation/x4-original-provenance/publication-addendum-reader'
SYSTEM=ROOT/'system-app-unification'
SOURCES=ROOT/'validation/x4-original-provenance/reader-source'
SELECTED=ROOT/'validation/shared-home-recovery/cohort/composed/x4/before-sd/Apps/ebook-reader/ebook_reader.elf'
BASE='0f537a5fc407e47dbf0f5b5fb6f32fb8fe2c3ba6'
sha=lambda b:hashlib.sha256(b).hexdigest()
custody=json.loads((ADD/'custody.json').read_text())
row=custody['additional_original_symbol_inputs'][0]
for entry in custody['records'].values():
    assert sha((ADD/entry['path']).read_bytes())==entry['sha256'],entry
for rel in ('scripts/check_resident_ui_cohort.py','scripts/compact_current_elf.py'):
    original=subprocess.check_output(['git','-C',str(SYSTEM),'show',BASE+':'+rel])
    assert (SYSTEM/rel).read_bytes()==original,rel
sys.path.insert(0,str(SYSTEM/'scripts'))
from check_resident_ui_cohort import quick_ownership,elf_file,resident_descriptor
from compact_current_elf import evidence
selected=SELECTED.read_bytes()
original=(ADD/row['original_file']).read_bytes()
assert (len(selected),sha(selected))==(row['selected_bytes'],row['selected_sha256'])
assert (len(original),sha(original))==(row['original_bytes'],row['original_sha256'])
assert selected!=original and evidence(selected)==evidence(original)
role=resident_descriptor(elf_file(original,'Reader original'),'Reader original')
assert role==2
ownership=quick_ownership(selected,role,'Root Reader independent review',{sha(selected):original})
a,b=ELFFile(io.BytesIO(selected)),ELFFile(io.BytesIO(original))
assert a.header==b.header and a.num_sections()==b.num_sections()
assert [dict(s.header) for s in a.iter_segments()]==[dict(s.header) for s in b.iter_segments()]
differences=[]
for x,y in zip(a.iter_sections(),b.iter_sections()):
    assert x.name==y.name and x.header==y.header
    if x.data()!=y.data():
        assert x.name=='.xt.prop' and not (x['sh_flags']&2)
        differences.append({'section':x.name,'allocated':False,'differing_bytes':sum(l!=r for l,r in zip(x.data(),y.data()))})
assert differences==[{'section':'.xt.prop','allocated':False,'differing_bytes':1310}]
source_checks={}
for name,pin in row['sources'].items():
    repo=SOURCES/name
    git=lambda *args:subprocess.check_output(['git','-C',str(repo),*args])
    assert git('rev-parse','HEAD').decode().strip()==pin['revision']
    assert git('rev-parse','HEAD^{tree}').decode().strip()==pin['tree']
    assert not git('status','--porcelain','--untracked-files=no').strip()
    entries=git('ls-tree','-r','-z','HEAD').split(b'\0')
    count=0
    for entry in entries:
        if not entry:continue
        meta,path=entry.split(b'\t',1)
        mode,typ,oid=meta.split()
        if typ!=b'blob':continue
        file=repo/os.fsdecode(path)
        data=os.fsencode(os.readlink(file)) if mode==b'120000' else file.read_bytes()
        actual=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        assert actual==oid.decode(),(name,path)
        count+=1
    assert count==pin['verified_blob_count'],(name,count)
    source_checks[name]={'revision':pin['revision'],'tree':pin['tree'],'verified_git_blobs':count}
assert sum(x['verified_git_blobs'] for x in source_checks.values())==5703
result={'schema':1,'reviewer':'root','status':'passed','checker_source':BASE,
        'custody_sha256':sha((ADD/'custody.json').read_bytes()),'records_hashes_verified':len(custody['records']),
        'selected_bytes':len(selected),'selected_sha256':sha(selected),'symbol_input_bytes':len(original),'symbol_input_sha256':sha(original),
        'whole_file_identical':False,'loaded_semantics_identical':True,'selected_image_changed':False,
        'resident_role':role,'quick_ownership':ownership,'remaining_differences':differences,'source_checks':source_checks,
        'full_product_admission':False,'hardware_tested':False}
target=ADD/'root-review.json'
assert not target.exists()
target.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'status':'passed','receipt':str(target),'sha256':sha(target.read_bytes()),'records':len(custody['records']),'source_blobs':5703}))
