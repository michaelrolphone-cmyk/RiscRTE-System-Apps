#!/usr/bin/env python3
"""Offline tests of the actual publication validator; never calls GitHub."""
import hashlib, importlib.util, json, os, tempfile
from unittest.mock import patch
import stage_home_upgrade_qualification
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('publisher',ROOT/'scripts/publish_home_shared.py')
publisher=importlib.util.module_from_spec(spec);spec.loader.exec_module(publisher)
COMMIT='a'*40
os.environ.update(GITHUB_REPOSITORY='michaelrolphone-cmyk/RiscRTE-System-Apps',GITHUB_SHA=COMMIT)
os.environ.pop('GITHUB_TOKEN',None)
def put(root,name,value):
 data=value if isinstance(value,bytes) else (json.dumps(value,sort_keys=True)+'\n').encode()
 path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
 return {'path':name,'sha256':hashlib.sha256(data).hexdigest(),'size':len(data)}
def make(root,fault):
 encoded=fault.startswith('encoded-')
 elf=put(root,'target/default.elf',b'\x7fELFfixture-not-a-target-proof')
 manifest=put(root,'target/default.json',{'name':'home'})
 packed_store=put(root,'store.bin',b'fixture store');packed_sd=put(root,'sd.zip',b'fixture sd')
 native_refs={};native_bindings={}
 for lane in ('watch','wave','x4'):
  firmware=put(root,lane+'/firmware.bin',b'fixture firmware');qualification=put(root,lane+'/qualification.json',{'fixture':True})
  native={key:{'path':Path(value['path']).name,'bytes':value['size'],'sha256':value['sha256']} for key,value in [('firmware',firmware),('qualification',qualification)]}
  if encoded:native.update(runtime_revision='712ecc3f894dba99d9c9638941778a82f5856b97',runtime_version='0.4.20')
  if fault=='encoded-wrong-runtime' and lane=='watch':native['runtime_version']='0.4.19'
  descriptor=put(root,lane+'/native.json',native)
  native_refs[lane]={'firmware':firmware,'qualification':qualification,'descriptor':descriptor}
  native_bindings[lane]={'native':native,'descriptor_sha256':descriptor['sha256'],'after_sha256':'6'*64}
 assembly={'packed':True,'byte_identical_home':elf['sha256'],'products':{}}
 for lane in ('watch','wave','x4'):
  assembly['products'][lane]={'home_sha256':elf['sha256'],'packed':True,'store_roundtrip':True,'sd_roundtrip':True,
    'store_sha256':packed_store['sha256'],'sd_archive_sha256':packed_sd['sha256'],'inventory_sha256':'3'*64,'native_metadata':native_bindings[lane],'routes':[['internal','app.elf']]}
 if encoded:
  mapping={'app.elf':elf['sha256'],'cohort.json':'6'*64};stored={**mapping,'app.elf':'a'*64}
  assembly['products']['watch']['image_storage']={'format':'RTEIMG1','canonical_recovery_verified':True,'canonical_files':mapping,'stored_files':stored,'images':{'app.elf':{'canonical_sha256':elf['sha256'],'stored_sha256':'a'*64,'canonical_bytes':4096,'stored_bytes':512,'codec':'lz4-block','header_bytes':32,'roundtrip_verified':True}}}
  if fault=='encoded-no-recovery':assembly['products']['watch']['image_storage']['canonical_recovery_verified']=False
  if fault=='encoded-wrong-codec':assembly['products']['watch']['image_storage']['images']['app.elf']['codec']='other'
 if fault=='missing-home-route':del assembly['products']['watch']['routes']
 if fault=='unpacked': assembly['packed']=False
 if fault=='different-elf':assembly['products']['wave']['home_sha256']='b'*64
 assembly_ref=put(root,'assembly.json',assembly)
 delivery={'source_commit':COMMIT,'application':{'elf':elf,'manifest':manifest,'build':put(root,'target/build.json',{'shared_elf':elf['sha256'],'manifest_sha256':manifest['sha256'],'size_bytes':elf['size'],'views':['native-faces','overview-retained-desk']})},
  'assembly':assembly_ref,'admissions':{},'dependencies':[],'native_firmware':native_refs}
 delivery['product_assets']={lane:{'store':packed_store,'sd':packed_sd} for lane in ('watch','wave','x4')}
 if fault=='wrong-native':delivery['native_firmware']['wave']['firmware']=put(root,'wrong-native.bin',b'wrong firmware')
 if fault=='missing-native':del delivery['native_firmware']['x4']
 if encoded:
  proofs={mode:put(root,'upgrade/'+mode+'.zip',b'fixture proof') for mode in ('normal','sanitized')}
  q={'status':'owning-upgrade-proofs-verified','baseline_runtime':'0052d1fc42e9cfc82d626c5a247d460919c87935','decoder_runtime':'712ecc3f894dba99d9c9638941778a82f5856b97','upgrade_order':['firmware-only-current-raw-clone','reboot-health-confirm','decoder-admits-final-cohort','reboot-health-confirm'],'proofs':{mode:{'sha256':item['sha256']} for mode,item in proofs.items()}}
  if fault=='encoded-wrong-order':q['upgrade_order'].reverse()
  delivery['upgrade']={'guide':put(root,'UPGRADE.md',b'fixture upgrade guide'),'receipt':put(root,'upgrade.json',q),'artifacts':proofs}
  if fault=='encoded-missing-guide':del delivery['upgrade']['guide']
  if fault=='encoded-missing-sanitized-proof':del delivery['upgrade']['artifacts']['sanitized']
 if fault=='missing-product-lane':del delivery['product_assets']['x4']
 if fault=='missing-product-assets':del delivery['product_assets']
 if fault=='wrong-product':delivery['product_assets']['wave']['store']=put(root,'wrong-store.bin',b'wrong')
 for mode in ('normal','sanitized'):
  binding={'source_commit':COMMIT,'assembly_sha256':assembly_ref['sha256'],'products':{}}
  receipt={'schema':1,'sanitized':mode=='sanitized','products':{},'product_binding':binding,'candidate_input_files':{}}
  for lane in ('watch','wave','x4'):
   mapping={'app.elf':elf['sha256'],'cohort.json':'6'*64}
   tree_hash=hashlib.sha256((json.dumps(mapping,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
   receipt['candidate_input_files'][lane]={which:dict(mapping) for which in ('before','after','stored','after-sd')}
   binding['products'][lane]={'inventory_sha256':'3'*64,'before_tree_sha256':tree_hash,'after_tree_sha256':tree_hash,'stored_tree_sha256':tree_hash,'after_sd_tree_sha256':tree_hash}
   receipt['products'][lane]={'inputs':{'fixture':'7'*64},'per_tu_dependencies':{'fixture':'8'*64},'results':[{'input':'after','result':{'prepared':True,'cohort_validated':True,'elf_count':1,'hardware_calls':0,'storage_calls':0,'retained_sd_serial_graph_bound':True}}]}
  if encoded:
   receipt['candidate_input_files']['watch']['stored']={'app.elf':'a'*64,'cohort.json':'6'*64}
   binding['products']['watch']['stored_tree_sha256']=hashlib.sha256((json.dumps(receipt['candidate_input_files']['watch']['stored'],sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
   receipt['products']['watch']['results'][0]['result']['encoded_image_count']=0 if fault=='encoded-no-reader' else 1
  if fault=='unrecorded-stored-change':receipt['candidate_input_files']['watch']['stored']['app.elf']='a'*64
  if fault=='missing-stored':del receipt['candidate_input_files']['watch']['stored']
  if fault=='unrecorded-decoding':receipt['products']['watch']['results'][0]['result']['encoded_image_count']=1
  if fault=='wrong-native-cohort':receipt['candidate_input_files']['wave']['after']['cohort.json']='7'*64
  if fault=='prepare-only':receipt['prepare_only']=True
  if fault=='null-binding':receipt['product_binding']=None
  if fault=='changed-input-map':receipt['candidate_input_files']['watch']['after']['app.elf']='5'*64
  if fault=='failed-admission':receipt['products']['x4']['results'][0]['result']['cohort_validated']=False
  if fault=='wrong-tree':binding['products']['wave']['inventory_sha256']='9'*64
  if fault=='wrong-assembly':binding['assembly_sha256']='9'*64
  if fault=='hardware':receipt['products']['watch']['results'][0]['result']['hardware_calls']=1
  delivery['admissions'][mode]=put(root,'admission-'+mode+'.json',receipt)
 if fault=='missing-sanitized':del delivery['admissions']['sanitized']
 dependency=put(root,'dependency.bin',b'dependency')
 delivery['dependencies']=[{'receipt':put(root,'dependency.json',{'owning':'receipt'}),'artifacts':[dependency],'sources':[dependency],'licenses':[dependency]}]
 # A shared driver can have the same name and digest in several packages.
 delivery['dependencies'][0]['artifacts'].insert(0,put(root,'second/dependency.bin',b'dependency'))
 for field in ('source_archive','provenance','licenses','qualification'):
  delivery[field]=put(root,field+'.bin',b'fixture')
 delivery['source_lock']=put(root,'source-lock.json',{'commits':{'system_apps':COMMIT}})
 if fault=='wrong-build':
  delivery['application']['build']=put(root,'target/build.json',{'shared_elf':'b'*64,'manifest_sha256':manifest['sha256'],'size_bytes':elf['size'],'views':['native-faces','overview-retained-desk']})
 if fault=='missing-view':
  delivery['application']['build']=put(root,'target/build.json',{'shared_elf':elf['sha256'],'manifest_sha256':manifest['sha256'],'size_bytes':elf['size'],'views':['native-faces']})
 if fault=='wrong-source':delivery['source_commit']='b'*40
 if fault in ('resident-symbols','resident-originals'):
  delivery['dependencies'][0]['artifacts']=[put(root,fault+'/sensitive.elf',b'original')]
 if fault=='symbol-link':
  source=root/'dependency.bin'
  source.rename(root/'private.bin')
  source.symlink_to(root/'private.bin')
 if fault=='traversal':delivery['application']['elf']['path']='../escape'
 (root/'home-delivery.json').write_text(json.dumps(delivery))
 if fault=='tampered':(root/'target/default.elf').write_bytes(b'changed')
for fault in ('resident-symbols','resident-originals','symbol-link','good','explicit-source','wrong-explicit-source','encoded-good','encoded-wrong-runtime','encoded-no-recovery','encoded-wrong-codec','encoded-no-reader','encoded-wrong-order','encoded-missing-guide','encoded-missing-sanitized-proof','missing-product-lane','missing-product-assets','missing-home-route','unrecorded-stored-change','missing-stored','unrecorded-decoding','wrong-native','missing-native','wrong-native-cohort','wrong-product','changed-input-map','null-binding','wrong-build','missing-view','unpacked','different-elf','prepare-only','failed-admission','wrong-tree','wrong-assembly','hardware','missing-sanitized','wrong-source','traversal','tampered'):
 with tempfile.TemporaryDirectory() as temporary:
  root=Path(temporary);make(root,fault)
  try:
   # This unit fixture mocks only the independently tested archive parser.
   # Owning CI supplies and verifies real bootloader/log archives end-to-end.
   with patch.object(stage_home_upgrade_qualification,'verify_archive',side_effect=lambda raw:None if raw==b'fixture proof' else (_ for _ in ()).throw(ValueError('fixture bytes'))) as verifier:
    if fault=='explicit-source':
     with patch.dict(os.environ,{'GITHUB_SHA':'b'*40}):publisher.run(root,False,COMMIT)
    elif fault=='wrong-explicit-source':publisher.run(root,False,'b'*40)
    else:publisher.run(root,False)
    if fault=='encoded-good':assert verifier.call_count==2
    if fault in ('good','encoded-good'):
     for path in ('packages/resident-originals/x4/one.elf','assembly/resident-symbols/two.elf',
                  'application/debug/default.elf','qualification/scratch.json','arbitrary-unreviewed.elf'):
      put(root,path,b'private')
     with tempfile.TemporaryDirectory() as scratch:
      transfer=Path(scratch)/'transfer'
      publisher.run(root,False,COMMIT,stage_delivery=transfer)
      assert not any(f.read_bytes()==b'private' for f in transfer.rglob('*') if f.is_file())
      assert (transfer/'dependency.bin').read_bytes()==(transfer/'second/dependency.bin').read_bytes()
      publisher.run(transfer,False,COMMIT)
      assert (transfer/'publication-plan.json').read_bytes()==(root/'publication-plan.json').read_bytes()
      try:publisher.run(root,False,COMMIT,stage_delivery=transfer)
      except FileExistsError:pass
      else:raise AssertionError('A previously populated transfer was reused')
  except (ValueError,TypeError,KeyError):
   assert fault not in ('good','explicit-source','encoded-good'),fault
  else:
   assert fault in ('good','explicit-source','encoded-good'),fault
   plan=json.loads((root/'publication-plan.json').read_text())['assets']
   for category in ('artifacts','sources','licenses'):assert any(name.startswith('dependency-0-'+category+'-') for name in plan)
   assert sum(name.startswith('dependency-0-artifacts-') for name in plan)==1
   for lane in ('watch','wave','x4'):
    for category in ('store','sd'):assert any(name.startswith('product-'+lane+'-'+category+'-') for name in plan)
print('Home publisher offline validator: raw and encoded complete fixtures accepted; partial/mismatched/unsafe closures rejected; no network or publication')
