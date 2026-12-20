#!/usr/bin/env python3
"""Publish the qualified shared Home closure. No component-only publication."""
import argparse, hashlib, json, os, re, urllib.error, urllib.parse, urllib.request
from pathlib import Path
def digest(data): return hashlib.sha256(data).hexdigest()
def require(ok, message):
 if not ok: raise ValueError(message)
def run(root, publish, expected_source=None, stage_delivery=None):
 require(not (publish and stage_delivery is not None),'Stage and publish are separate operations')
 repo=os.environ['GITHUB_REPOSITORY']; commit=expected_source if expected_source is not None else os.environ['GITHUB_SHA']
 require(repo=='michaelrolphone-cmyk/RiscRTE-System-Apps','Owning repository required')
 require(re.fullmatch('[0-9a-f]{40}',commit),'Exact source commit required')
 root=root.resolve()
 def artifact(item):
  relative=Path(item['path'])
  require(not relative.is_absolute() and '..' not in relative.parts,'Unsafe artifact path')
  path=(root/relative).resolve()
  require(path.is_relative_to(root) and path.is_file(),'Artifact must be in the joined closure')
  require(path == root/relative and not {'resident-originals','resident-symbols'}.intersection(relative.parts),
          'Symbol inputs and symlinked paths cannot be delivered')
  data=path.read_bytes()
  require(digest(data)==item['sha256'] and len(data)==item['size'],'Artifact hash/size mismatch: '+str(relative))
  return path
 require(not (root/'home-delivery.json').is_symlink(),'Delivery manifest must be a regular file')
 delivery=json.loads((root/'home-delivery.json').read_text())
 print('Delivery source binding: receipt='+str(delivery.get('source_commit'))+' expected='+str(commit),flush=True)
 require(delivery['source_commit']==commit,'Exact delivery source required: receipt='+str(delivery.get('source_commit'))+' expected='+str(commit))
 elf=artifact(delivery['application']['elf']); manifest=artifact(delivery['application']['manifest'])
 require(elf.read_bytes()[:4]==b'\x7fELF','Actual ELF required')
 elf_hash=delivery['application']['elf']['sha256']
 files={'default.elf':elf,'default.json':manifest,'home-delivery.json':root/'home-delivery.json',
        'build.json':artifact(delivery['application']['build'])}
 build=json.loads(files['build.json'].read_text())
 require(build['shared_elf']==elf_hash and build['size_bytes']==delivery['application']['elf']['size'],'Build ELF binding mismatch')
 require(build['manifest_sha256']==delivery['application']['manifest']['sha256'],'Build manifest binding mismatch')
 require(build['views']==['native-faces','overview-retained-desk'],'Both owning semantic views required')
 assembly_path=artifact(delivery['assembly']); assembly=json.loads(assembly_path.read_text())
 require(assembly['packed'] is True and assembly['byte_identical_home']==elf_hash,'Complete packed common-ELF assembly required')
 require(set(assembly['products'])=={'watch','wave','x4'},'All three actual product lanes required')
 files['assembly.json']=assembly_path
 for lane,product in assembly['products'].items():
  require(product['home_sha256']==elf_hash and product['packed'] is True,'Per-product common ELF/packing missing')
  require(product['store_roundtrip'] and product['sd_roundtrip'],'Full store and SD roundtrip required')
  for field in ('store_sha256','sd_archive_sha256','inventory_sha256'):
   require(re.fullmatch('[0-9a-f]{64}',product[field]),'Missing product digest: '+lane+'/'+field)
 require(set(delivery['native_firmware'])=={'watch','wave','x4'},'All three exact native firmware dependencies required')
 for lane,refs in delivery['native_firmware'].items():
  binding=assembly['products'][lane]['native_metadata'];native=binding['native']
  descriptor=artifact(refs['descriptor'])
  require(refs['descriptor']['sha256']==binding['descriptor_sha256'] and json.loads(descriptor.read_text())==native,'Native descriptor not bound to assembly')
  for category in ('firmware','qualification'):
   path=artifact(refs[category]);expected=native[category]
   require(refs[category]['sha256']==expected['sha256'] and refs[category]['size']==expected['bytes'],'Native dependency bytes differ: '+lane+'/'+category)
   files['native-'+lane+'-'+category+path.suffix]=path
  files['native-'+lane+'-descriptor.json']=descriptor
 require(set(delivery['admissions'])=={'normal','sanitized'},'Both actual admission modes required')
 for mode,reference in delivery['admissions'].items():
  path=artifact(reference); receipt=json.loads(path.read_text())
  require(receipt.get('prepare_only',False) is False,'Prepare-only receipt cannot qualify delivery')
  require(receipt['schema']==1 and receipt['sanitized']==(mode=='sanitized'),'Admission mode/schema mismatch')
  require(set(receipt['products'])=={'watch','wave','x4'},'Missing admission lane')
  # These binding fields must be recorded by the invocation that prepared
  # the actual after trees. They cannot be inferred from compiler inputs.
  binding=receipt['product_binding']
  require(binding['assembly_sha256']==delivery['assembly']['sha256'],'Admission not bound to this assembly')
  require(binding['source_commit']==commit,'Admission source mismatch')
  require(set(receipt['candidate_input_files'])=={'watch','wave','x4'},'Exact candidate input binding required')
  for lane,product in receipt['products'].items():
   require(binding['products'][lane]['inventory_sha256']==assembly['products'][lane]['inventory_sha256'],'Admission inventory mismatch')
   inputs=receipt['candidate_input_files'][lane]
   require(set(inputs)=={'before','after','stored','after-sd'},'Missing exact canonical and physical tree input map')
   require(inputs['after'].get('cohort.json')==assembly['products'][lane]['native_metadata']['after_sha256'],'Admitted cohort metadata differs from native firmware binding')
   for which,field in (('before','before_tree_sha256'),('after','after_tree_sha256'),('stored','stored_tree_sha256'),('after-sd','after_sd_tree_sha256')):
    mapping=inputs[which]
    require(isinstance(mapping,dict),'Tree input map required')
    for tree_path,file_sha in mapping.items():
     require(not Path(tree_path).is_absolute() and '..' not in Path(tree_path).parts and re.fullmatch('[0-9a-f]{64}',file_sha),'Unsafe tree receipt')
    actual=digest((json.dumps(mapping,sort_keys=True,separators=(',',':'))+'\n').encode())
    require(actual==binding['products'][lane][field],'Actual tree input digest mismatch')
   encoding=assembly['products'][lane].get('image_storage')
   if encoding:
    require(encoding.get('format')=='RTEIMG1' and encoding.get('canonical_recovery_verified') is True,'Canonical recovery missing')
    require(encoding['canonical_files']==inputs['after'] and encoding['stored_files']==inputs['stored'],'Storage representation not bound to admitted bytes')
    changed={n for n in inputs['after'] if inputs['after'][n]!=inputs['stored'].get(n)}
    require(set(inputs['after'])==set(inputs['stored']) and changed==set(encoding['images']) and changed,'Unexplained stored tree changes')
    for name,image in encoding['images'].items():
     require(image['canonical_sha256']==inputs['after'][name] and image['stored_sha256']==inputs['stored'][name] and image['roundtrip_verified'] is True,'Encoded image identity differs')
     require(image['stored_bytes']<image['canonical_bytes'] and image['codec']=='lz4-block' and image['header_bytes']==32,'Encoding does not preserve qualified contract')
    native=assembly['products'][lane]['native_metadata']['native']
    require(native['runtime_revision']=='712ecc3f894dba99d9c9638941778a82f5856b97' and native['runtime_version']=='0.4.20','Encoded store lacks exact decoder firmware')
   else:
    require(inputs['stored']==inputs['after'],'Raw store differs from canonical tree')
   routes=assembly['products'][lane].get('routes')
   require(isinstance(routes,list) and routes,'Complete Home routes missing')
   for storage,route in routes:
    require(storage in ('internal','sd'),'Unknown Home storage route')
    require(inputs['after' if storage=='internal' else 'after-sd'].get(route)==elf_hash,'Canonical Home route is not the complete shared ELF')
   require(product['inputs'] and product['per_tu_dependencies'],'Exact compiled source closure missing')
   after=[entry['result'] for entry in product['results'] if entry['input']=='after']
   require(len(after)==1,'Exactly one actual after-product result required')
   result=after[0]
   require(result.get('encoded_image_count',0)==(len(encoding['images']) if encoding else 0),'Actual Runtime decoded-image count differs')
   require(result['prepared'] and result['cohort_validated'] and result['elf_count']>0,'Actual broker/cohort admission failed')
   require(result['hardware_calls']==0 and result['storage_calls']==0,'Admission unexpectedly touched hardware/storage')
   if lane=='x4': require(result['retained_sd_serial_graph_bound'],'X4 retained SD/serial dependency closure missing')
  files['admission-'+mode+'.json']=path
 require(delivery['dependencies'],'Dependency artifact receipts required')
 dependency_paths=[]
 for index,dependency in enumerate(delivery['dependencies']):
  # Preserve owning receipts verbatim; do not invent a replacement pass status.
  files['dependency-'+str(index)+'.json']=artifact(dependency['receipt'])
  require(dependency['artifacts'] and dependency['sources'] and dependency['licenses'],'Incomplete dependency closure')
  for category in ('artifacts','sources','licenses'):
   for item in dependency[category]:
    path=artifact(item)
    name='dependency-'+str(index)+'-'+category+'-'+item['sha256']+'-'+path.name
    # Multiple products can reference identical drivers by different paths.
    # The release uses one digest-named asset, but replay needs every path.
    dependency_paths.append((name,path))
    files[name]=path
 require(set(delivery.get('product_assets',{}))=={'watch','wave','x4'},'All three packed product assets required')
 for lane,assets in delivery['product_assets'].items():
  require(lane in assembly['products'],'Unknown product asset lane')
  for category,digest_field in (('store','store_sha256'),('sd','sd_archive_sha256')):
   item=assets[category]
   require(item['sha256']==assembly['products'][lane][digest_field],'Packed product asset differs: '+lane+'/'+category)
   files['product-'+lane+'-'+category+'-'+Path(item['path']).name]=artifact(item)
 if any(product.get('image_storage') for product in assembly['products'].values()):
  upgrade=delivery['upgrade'];guide=artifact(upgrade['guide']);proof=artifact(upgrade['receipt'])
  require(guide.stat().st_size>0,'Upgrade guide missing')
  q=json.loads(proof.read_text())
  require(q['status']=='owning-upgrade-proofs-verified' and q['baseline_runtime']=='0052d1fc42e9cfc82d626c5a247d460919c87935' and q['decoder_runtime']=='712ecc3f894dba99d9c9638941778a82f5856b97','Upgrade source binding differs')
  require(q['upgrade_order']==['firmware-only-current-raw-clone','reboot-health-confirm','decoder-admits-final-cohort','reboot-health-confirm'],'Unsafe upgrade ordering')
  require(set(upgrade['artifacts'])==set(q['proofs'])=={'normal','sanitized'},'Both upgrade modes required')
  for mode,item in upgrade['artifacts'].items():
   path=artifact(item);require(item['sha256']==q['proofs'][mode]['sha256'],'Upgrade proof bytes differ')
   from stage_home_upgrade_qualification import verify_archive
   verify_archive(path.read_bytes())
   files['upgrade-'+mode+'.zip']=path
  files['UPGRADE.md']=guide;files['upgrade-qualification.json']=proof
 for field in ('source_archive','source_lock','provenance','licenses','qualification'):
  files[field+Path(delivery[field]['path']).suffix]=artifact(delivery[field])
 source=json.loads(artifact(delivery['source_lock']).read_text())
 require(source['commits']['system_apps']==commit,'Source lock mismatch')
 names=list(files)
 require(len(names)==len(set(names)),'Duplicate assets')
 plan={name:{'sha256':digest(path.read_bytes()),'size':path.stat().st_size} for name,path in files.items()}
 (root/'publication-plan.json').write_text(json.dumps({'source_commit':commit,'assets':plan,'physical_testing':'not performed'},indent=2)+'\n')
 if stage_delivery is not None:
  # Transfer the exact validated asset set. The assembly working directory
  # also contains original ELFs, before/after trees and compiler scratch.
  output=stage_delivery.resolve()
  require(not output.is_relative_to(root) and not stage_delivery.is_symlink(),
          'Use a separate fresh transfer directory')
  output.mkdir(parents=True,exist_ok=False)
  for name,path in [*files.items(),*dependency_paths]:
   target=output/path.relative_to(root)
   if target.exists():continue  # Reused license/source references.
   target.parent.mkdir(parents=True,exist_ok=True)
   data=path.read_bytes()
   require(digest(data)==plan[name]['sha256'],'Asset changed during transfer')
   with target.open('xb') as handle:handle.write(data)
 if not publish: return
 token=os.environ['GITHUB_TOKEN']; base='https://api.github.com/repos/'+repo
 def request(url,body=None,method=None,binary=False,raw=False):
  headers={'Authorization':'Bearer '+token,'Accept':'application/octet-stream' if raw else 'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'}
  if body is not None: headers['Content-Type']='application/octet-stream' if binary else 'application/json'
  data=body if binary else None if body is None else json.dumps(body).encode()
  with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=headers,method=method),timeout=120) as response:
   result=response.read(); return result if raw else json.loads(result) if result else None
 def release_assets(release_id):
  result={};page=1
  while True:
   batch=request(base+'/releases/'+str(release_id)+'/assets?per_page=100&page='+str(page))
   for asset in batch:
    require(asset['name'] not in result,'Duplicate release asset name');result[asset['name']]=asset
   if len(batch)<100:return result
   page+=1
 tag='home-shared-'+commit
 try: release=request(base+'/releases/tags/'+tag)
 except urllib.error.HTTPError as error:
  if error.code!=404: raise
  release=request(base+'/releases',{'tag_name':tag,'target_commitish':commit,'name':'Shared Home '+commit[:12],'draft':True,'prerelease':True,'body':'One byte-identical Home/Clock ELF with three-product store roundtrip and ELF/graph admission. Source, dependencies, admission, provenance and licenses included. Physical testing not performed.'})
 assets=release_assets(release['id'])
 require(set(assets).issubset(files),'Unexpected assets on immutable release')
 bindings=[]
 for name,path in files.items():
  data=path.read_bytes(); wanted=plan[name]
  asset=assets.get(name)
  if asset is None:
   require(release['draft'],'Never append to an already public release')
   asset=request(release['upload_url'].split('{')[0]+'?name='+urllib.parse.quote(name),data,binary=True)
  require(asset['size']==wanted['size'] and asset.get('digest')=='sha256:'+wanted['sha256'],'Immutable asset differs: '+name)
  require(digest(request(asset['url'],raw=True))==wanted['sha256'],'Authenticated asset bytes differ')
  bindings.append(dict(name=name,**wanted))
 if release['draft']: release=request(base+'/releases/'+str(release['id']),{'draft':False,'prerelease':True},method='PATCH')
 public=release_assets(release['id'])
 require(set(public)==set(files),'Public release asset set differs')
 for item in bindings:
  asset=public[item['name']]
  with urllib.request.urlopen(asset['browser_download_url'],timeout=120) as response: data=response.read()
  require(len(data)==item['size'] and digest(data)==item['sha256'],'Public bytes differ: '+item['name'])
  item['url']=asset['browser_download_url']
 receipt={'qualification_scope':'Store roundtrip and ELF/graph admission; no target instruction execution or live heap allocation proof','status':'public-bytes-verified','source_commit':commit,'release_url':release['html_url'],'assets':bindings,'physical_testing':'not performed'}
 (root/'publication.json').write_text(json.dumps(receipt,indent=2)+'\n')
 print(json.dumps(receipt,indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--build',type=Path,required=True);p.add_argument('--publish',action='store_true');p.add_argument('--expected-source')
 p.add_argument('--stage-delivery',type=Path,help='Copy only verified delivery assets to this fresh directory')
 a=p.parse_args();run(a.build,a.publish,a.expected_source,a.stage_delivery)
