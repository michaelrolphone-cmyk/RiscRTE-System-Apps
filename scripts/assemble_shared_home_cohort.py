#!/usr/bin/env python3
"""Apply an explicitly reviewed Home overlay to the cumulative delivered cohort.
No product defaults, inferred bindings, store resizing, or alias shim generation.
This writes unpacked candidates; owning qualification must pack and validate them.
"""
import argparse, copy, hashlib, json, re, sys, zipfile
from pathlib import Path, PurePosixPath
from compose_shared_app_cohort import tree, safe, encode, digest, write_tree, resident_roles

def inventory(entries, sd):
 boot=json.loads(entries['boot.json'])
 manifests={}
 for row in boot.get('drivers',[])+boot.get('app_capabilities',[]):
  name=safe(row['manifest'])
  if name not in entries:raise ValueError('Missing installed manifest '+name)
  manifests[name]=json.loads(entries[name])
 return {'files':{n:digest(b) for n,b in sorted(entries.items())},
         'sd_files':{n:digest(b) for n,b in sorted(sd.items())},
         'boot':boot,'manifests':manifests,
         'deployment_metadata':{n:json.loads(entries[n]) for n in ('cohort.json',) if n in entries}}

def read_lane(cohort,lane):
 entries=tree(cohort/lane/'after')
 path=cohort/lane/'after-sd'
 if path.is_dir():sd=tree(path)
 else:
  receipt=json.loads((cohort/'composition.json').read_text())
  if receipt['products'][lane]['sd_files']!={}:raise ValueError('Missing SD inventory')
  sd={}
 return entries,sd

def fingerprint(record):
 return digest(encode(record))

def same_json(a,b):
 # Python equality aliases bool/int/float; Runtime authority comparison does not.
 return json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False)

def external_target(path,sha256):
 """Keep stable routes stable; content-addressed routes name their actual bytes."""
 path=safe(path)
 if not re.fullmatch(r'[0-9a-f]{64}',sha256):raise ValueError('Invalid executable digest')
 name=PurePosixPath(path).name
 if re.fullmatch(r'image-[0-9a-f]{64}\.elf',name):
  return str(PurePosixPath(path).with_name('image-'+sha256+'.elf'))
 return path

def write_external(sd,boot,route,data,selected):
 """Apply a reviewed destination without overwriting another route's bytes.
 Old content-addressed objects are retained. This overlay does not own deletion
 of prior releases, rollback objects, or other applications' external objects.
 """
 path=safe(route['path']);target=safe(route.get('target_path',path))
 if target!=external_target(path,digest(data)):
  raise ValueError('Explicit content-addressed destination required')
 if path not in sd:raise ValueError('Installed external executable missing')
 addressed=bool(re.fullmatch(r'image-[0-9a-f]{64}\.elf',PurePosixPath(target).name))
 if target!=path or addressed:
  if target in sd and sd[target]!=data:raise ValueError('External destination collision')
 elif sd[path]!=data:
  for section in ('drivers','app_capabilities'):
   for row in boot.get(section,[]):
    if row.get('image_source',{}).get('path')==path and (section,row) not in selected:
     raise ValueError('External overwrite would change an unselected route')
 sd[target]=data
 return target

def write_internal(entries,boot,path,data,selected):
 """A selected executable never aliases an unselected manifest's image."""
 if entries.get(path)!=data:
  for section in ('drivers','app_capabilities'):
   for row in boot.get(section,[]):
    manifest=safe(row['manifest'])
    if manifest in selected:continue
    declaration=json.loads(entries[manifest]);filename=declaration.get('file_name')
    if filename and safe(str(PurePosixPath(manifest).parent/filename))==path:
     raise ValueError('Internal overwrite would change an unselected route')
 entries[path]=data

def declarations(manifest,field):
 rows=manifest.get(field,[])
 if not isinstance(rows,list):raise ValueError('Invalid '+field)
 seen=set()
 for r in rows:
  key=(r['capability'],r['api'])
  if key in seen:raise ValueError('Duplicate declaration '+repr(key))
  seen.add(key)
 return seen

def providers(entries,boot):
 result={}
 seen=set()
 for row in boot.get('drivers',[]):
  path=safe(row['manifest']);instance=row.get('instance_id',0)
  ident=(path,instance)
  if ident in seen:raise ValueError('Duplicate driver instance '+repr(ident))
  seen.add(ident)
  m=json.loads(entries[path])
  for cap,api in declarations(m,'provides'):
   key=(cap,api,instance)
   if key in result:raise ValueError('Duplicate capability provider '+repr(key))
   result[key]=path
 return result

def checked_native(packages,package,descriptor_sha256):
 root=packages/safe(package)
 raw=(root/'native.json').read_bytes()
 if digest(raw)!=descriptor_sha256:raise ValueError('Native descriptor differs')
 native=json.loads(raw)
 for key in ('source_revision','runtime_revision'):
  value=native.get(key)
  if not isinstance(value,str) or len(value)!=40 or any(c not in '0123456789abcdef' for c in value):
   raise ValueError('Invalid native source revision')
 if not isinstance(native.get('runtime_version'),str) or not native['runtime_version']:
  raise ValueError('Missing native runtime version')
 for key in ('firmware','qualification'):
  item=native[key];data=(root/safe(item['path'])).read_bytes()
  if type(item['bytes']) is not int or item['bytes']<=0 or len(data)!=item['bytes'] or digest(data)!=item['sha256']:
   raise ValueError('Native '+key+' bytes differ')
  if key=='firmware' and ('RISC_RUNTIME_VERSION:'+native['runtime_version']).encode()+b'\0' not in data:
   raise ValueError('Native firmware runtime marker differs')
  if key=='qualification':json.loads(data)
 return native

def replace_native_metadata(entries,spec,packages):
 if spec['path']!='cohort.json':raise ValueError('Only existing cohort deployment metadata may be replaced')
 oldbytes=entries['cohort.json']
 if digest(oldbytes)!=spec['before_sha256']:raise ValueError('Native metadata baseline differs')
 native=checked_native(packages,spec['package'],spec['descriptor_sha256'])
 values={'firmware_size':native['firmware']['bytes'],'firmware_sha256':native['firmware']['sha256'],
         'runtime_version':native['runtime_version'],'version':spec['product_version'],
         'source_revision':native['source_revision'],'runtime_revision':native['runtime_revision']}
 fields=spec['fields']
 if not {'firmware_size','firmware_sha256','runtime_version','version'}<=set(fields) or not set(fields)<=set(values):
  raise ValueError('Incomplete or unknown native metadata binding')
 if not isinstance(spec['product_version'],str) or not spec['product_version']:raise ValueError('Missing candidate product version')
 old=json.loads(oldbytes);new=copy.deepcopy(old);seen=set()
 for semantic,binding in fields.items():
  path=binding['path']
  if not isinstance(path,list) or not path or any(not isinstance(k,str) or not k for k in path):
   raise ValueError('Invalid existing metadata field path')
  key=tuple(path)
  if key in seen or any(key[:len(p)]==p or p[:len(key)]==key for p in seen):raise ValueError('Overlapping metadata field bindings')
  seen.add(key);node=new
  for part in path[:-1]:
   if not isinstance(node,dict) or part not in node:raise ValueError('Metadata field absent')
   node=node[part]
  if not isinstance(node,dict) or path[-1] not in node or node[path[-1]]!=binding['before']:
   raise ValueError('Metadata field baseline differs')
  node[path[-1]]=values[semantic]
 entries['cohort.json']=encode(new)
 return {'path':'cohort.json','before_sha256':digest(oldbytes),'after_sha256':digest(entries['cohort.json']),
         'descriptor_sha256':spec['descriptor_sha256'],'native':native,'product_version':spec['product_version']}

def validate_grant_substitutions(oldgrants,newgrants,substitutions,manifest,available,bindings):
 declared=declarations(manifest,'requires')|declarations(manifest,'optional')
 removed=[]
 for item in substitutions:
  if set(item)!={'from','to'}:raise ValueError('Invalid explicit capability substitution')
  old=item['from'];new=item['to']
  if set(old)!={'capability','api','instance_id'} or set(new)!=set(old):raise ValueError('Namespace-bearing grants cannot be substituted')
  if old not in oldgrants or old in newgrants or new not in newgrants or old in removed:raise ValueError('Substitution differs from authority rows')
  if (old['capability'],old['api']) in declared or (new['capability'],new['api']) not in declared:raise ValueError('Substitution does not match new declarations')
  for grant in (old,new):
   if (grant['capability'],grant['api'],grant['instance_id']) not in available:raise ValueError('Substitution provider absent')
  if old not in bindings.get(available[(new['capability'],new['api'],new['instance_id'])],[]):raise ValueError('Facade does not retain original provider binding')
  removed.append(old)
 if any(g not in newgrants and g not in removed for g in oldgrants):raise ValueError('Existing grant removed without explicit substitution')
 return removed


PERSISTENT_RESIDENT_AUTHORITIES=frozenset({
 'storage.key-value','storage.app-data','storage.preferences','storage.files',
})

def retained_optional_declarations(installed, package, before, after, retained):
 """Carry only exact installed storage grants into the product declaration.

 The canonical package and ELF stay byte-for-byte unchanged. Keeping the
 installed owner's declaration prevents the preserving Runtime from dropping
 its namespace merely because the replacement app no longer opens it.
 """
 if not isinstance(retained,list) or not retained:
  raise ValueError('Explicit retained storage declarations required')
 if not isinstance(after,list) or len(before)!=len(after):
  raise ValueError('Retained storage policy row count changed')
 installed_keys=declarations(installed,'requires')|declarations(installed,'optional')
 package_keys=declarations(package,'requires')|declarations(package,'optional')
 selected=set()
 for row in retained:
  if (not isinstance(row,dict) or set(row)!={'capability','api'} or
      not isinstance(row['capability'],str) or row['capability'] not in PERSISTENT_RESIDENT_AUTHORITIES or
      type(row['api']) is not int or row['api']<=0):
   raise ValueError('Only explicit persistent storage declarations may be retained')
  key=(row['capability'],row['api'])
  if key in selected or key not in installed_keys or key in package_keys:
   raise ValueError('Retained storage declaration differs from installed or package declarations')
  witnessed=False
  for oldrow,newrow in zip(before,after):
   def matching(policy):
    return sorted(encode(grant) for grant in policy.get('grants',[])
                  if (grant.get('capability'),grant.get('api'))==key)
   oldgrants=matching(oldrow)
   if oldgrants!=matching(newrow):
    raise ValueError('Retained storage grant differs from installed policy')
   witnessed|=bool(oldgrants)
  if not witnessed:raise ValueError('Retained storage declaration has no installed grant')
  selected.add(key)
 return copy.deepcopy(package.get('optional',[]))+copy.deepcopy(retained)

def validate_resident_authority_delta(oldgrants,newgrants,delta,manifest,available,elf):
 """Retire a converted foreground's obsolete authority without inventing a facade.

 This is deliberately separate from provider substitutions: the new resident
 application no longer implements the retired capabilities. Namespace maps and
 stored data remain untouched. New namespace-bearing authority needs a separate
 owning migration; this transition only adds existing provider selections.
 """
 from check_resident_ui_cohort import elf_file,resident_descriptor
 if not isinstance(delta,dict) or set(delta)!={'retired','added'}:
  raise ValueError('Explicit retired/added resident authority required')
 if resident_descriptor(elf_file(elf,'Resident authority update'),'Resident authority update')!=2:
  raise ValueError('Resident authority update requires a compiled foreground')
 def keys(rows):
  if not isinstance(rows,list) or any(not isinstance(row,dict) for row in rows):
   raise ValueError('Invalid resident authority ledger')
  result=[encode(row) for row in rows]
  if len(result)!=len(set(result)):raise ValueError('Duplicate resident authority grant')
  return set(result)
 oldkeys,newkeys=keys(oldgrants),keys(newgrants)
 if keys(delta['retired'])!=oldkeys-newkeys or keys(delta['added'])!=newkeys-oldkeys:
  raise ValueError('Resident authority ledger differs from exact grant delta')
 declared=declarations(manifest,'requires')|declarations(manifest,'optional')
 for grant in delta['retired']:
  if grant.get('capability') in PERSISTENT_RESIDENT_AUTHORITIES:
   raise ValueError('Resident authority cannot retire persistent storage ownership')
  if (grant.get('capability'),grant.get('api')) in declared:
   raise ValueError('Resident authority cannot retire a still-declared capability')
 for grant in delta['added']:
  if grant.get('capability') in PERSISTENT_RESIDENT_AUTHORITIES:
   raise ValueError('New persistent storage authority needs an owning migration')
  if set(grant)!={'capability','api','instance_id'}:
   raise ValueError('New namespace-bearing resident authority needs an owning migration')
  if (not isinstance(grant['capability'],str) or not grant['capability'] or
      type(grant['api']) is not int or grant['api']<=0 or
      type(grant['instance_id']) is not int or grant['instance_id']<0):
   raise ValueError('Invalid added resident authority grant')
  key=(grant['capability'],grant['api'])
  if key not in declared:raise ValueError('Added resident authority is not declared')
  if (*key,grant['instance_id']) not in available:
   raise ValueError('Added resident authority provider absent')
 for grant in newgrants:
  if grant.get('capability') in PERSISTENT_RESIDENT_AUTHORITIES and (grant.get('capability'),grant.get('api')) not in declared:
   raise ValueError('Preserved storage authority is not declared')
 return copy.deepcopy(delta)

def project_optional_declarations(manifest, policy_rows, projection):
 # This is opt-in and bound to the reviewed package. Policy rows have already
 # been matched against installed routes; never trim those authority rows.
 if (not isinstance(projection,dict) or
     set(projection)!={'manifest_sha256','max_declarations'} or
     projection['manifest_sha256']!=fingerprint(manifest) or
     type(projection['max_declarations']) is not int or projection['max_declarations']<=0):
  raise ValueError('Invalid reviewed declaration projection')
 required=declarations(manifest,'requires')
 optional=declarations(manifest,'optional')
 selected=set()
 for row in policy_rows:
  grants={(g['capability'],g['api']) for g in row.get('grants',[])}
  if not required<=grants:raise ValueError('Projection lacks a required grant')
  if not grants<=required|optional:raise ValueError('Projection contains an undeclared grant')
  selected|=grants
 if len(required|selected)>projection['max_declarations']:
  raise ValueError('Projected declarations exceed reviewed runtime limit')
 return [copy.deepcopy(r) for r in manifest.get('optional',[])
         if (r['capability'],r['api']) in selected]

def overlay(before, before_sd, plan, elf, common, packages, *, foreground_update=False):
 original=inventory(before,before_sd)
 if plan['inventory_sha256']!=fingerprint(original):raise ValueError('Reviewed inventory differs')
 if not elf.startswith(b'\x7fELF'):raise ValueError('Home is not an ELF')
 if common.get('entry')!='app_main' or common.get('type')!='application':raise ValueError('Invalid complete Home manifest')
 declarations(common,'requires');declarations(common,'optional')
 if declarations(common,'requires')&declarations(common,'optional'):raise ValueError('Overlapping Home declarations')
 out=dict(before);sd=dict(before_sd);boot=copy.deepcopy(original['boot'])
 aliases=plan['aliases']
 if not aliases:raise ValueError('No reviewed Home aliases')
 names=set();routes=set();grant_checks=[];external_routes=[]
 selected_aliases={safe(a['manifest']) for a in aliases}
 for alias in aliases:
  name=safe(alias['manifest'])
  if name in names:raise ValueError('Duplicate alias')
  names.add(name)
  old=json.loads(before[name])
  if alias.get('role')!='controller':raise ValueError('Only reviewed controller routes may receive Home ELF')
  if old.get('id')=='twatch-clock-return':raise ValueError('Clock return trampoline must remain unchanged')
  if old.get('type')!='application':raise ValueError('Alias is not an installed application')
  authority_delta=alias.get('resident_authority_delta')
  if 'resident_authority_delta' in alias:
   if not foreground_update:raise ValueError('Resident authority delta is only valid for an independent application update')
   if alias.get('grant_substitutions'):raise ValueError('Resident authority delta cannot be combined with facade substitutions')
   if not isinstance(authority_delta,dict):raise ValueError('Explicit retired/added resident authority required')
  effective=common
  if 'retained_optional_declarations' in alias:
   if authority_delta is None or 'declaration_projection' in alias:
    raise ValueError('Retained storage needs a resident authority delta without projection')
   effective={**common,'optional':retained_optional_declarations(
       old,common,alias['original_policy_rows'],alias['policy_rows'],alias['retained_optional_declarations'])}
  # Preserve installed IDs, labels, icons, launch paths and all unrelated metadata.
  new=copy.deepcopy(old)
  for key in ('requires','optional','entry','architecture','version'):
   if key in effective:new[key]=copy.deepcopy(effective[key])
  if not old.get('file_name'):raise ValueError('Alias lacks executable filename')
  route=alias['route'];path=safe(route['path']);storage=route['storage']
  if storage not in ('internal','sd'):raise ValueError('Unknown executable storage')
  rows=[r for r in boot.get('app_capabilities',[]) if r.get('manifest')==name]
  if not same_json(rows,alias['original_policy_rows']):raise ValueError('Alias authority differs')
  if not rows:raise ValueError('Alias has no explicit authority')
  internal=str(PurePosixPath(name).parent/old['file_name'])
  if storage=='internal' and path!=internal:raise ValueError('Executable differs from installed manifest')
  if storage=='sd' and any(r.get('image_source',{}).get('path')!=path for r in rows):
   raise ValueError('SD route differs from installed authority')
  target=out if storage=='internal' else sd
  if path not in target:raise ValueError('Installed executable missing')
  destination=path
  if storage=='sd':
   if route.get('target_path',path)!=path and any(r.get('image_source',{}).get('internal_fallback') is not True for r in rows):
    raise ValueError('External application retargeting requires installed internal fallback')
   destination=write_external(sd,boot,route,elf,[('app_capabilities',r) for r in rows])
   if any(r.get('image_source',{}).get('internal_fallback') is True for r in rows):
    if internal not in out:raise ValueError('Installed application fallback missing')
    write_internal(out,boot,internal,elf,selected_aliases);routes.add(('internal',internal))
   external_routes.append({'manifest':name,'path':path,'target_path':destination,'elf_sha256':digest(elf)})
  else:
   if route.get('target_path',path)!=path:raise ValueError('Internal route cannot be retargeted')
   write_internal(out,boot,path,elf,selected_aliases)
  routes.add((storage,destination));out[name]=encode(new)
  proposed=alias['policy_rows']
  if len(proposed)!=len(rows):raise ValueError('Alias authority row count changed')
  for oldrow,newrow in zip(rows,proposed):
   a=copy.deepcopy(oldrow);b=copy.deepcopy(newrow)
   oldgrants=a.pop('grants',[]);newgrants=b.pop('grants',[])
   if storage=='sd':a['image_source']['path']=destination
   if not same_json(a,b):raise ValueError('Only explicit grant and external destination changes are permitted')
   grant_checks.append((oldgrants,newgrants,alias.get('grant_substitutions',[]),authority_delta,effective))
   if len({encode(g) for g in newgrants})!=len(newgrants):raise ValueError('Duplicate grant')
   boot['app_capabilities'][boot['app_capabilities'].index(oldrow)]=copy.deepcopy(newrow)
  if 'declaration_projection' in alias:
   new['optional']=project_optional_declarations(common,proposed,alias['declaration_projection'])
   out[name]=encode(new)
 # Provider packages and exact binding rows come only from the reviewed plan.
 # Existing provider bytes/rows cannot be silently replaced.
 provider_paths=set();provider_sd_paths=set()
 for item in plan.get('providers',[]):
  package=packages/safe(item['package'])
  mbytes=(package/'manifest.json').read_bytes();pbytes=(package/'driver.elf').read_bytes()
  if digest(mbytes)!=item['manifest_sha256'] or digest(pbytes)!=item['elf_sha256']:
   raise ValueError('Provider package differs')
  m=json.loads(mbytes)
  if m.get('type')!='driver' or m.get('file_name')!='driver.elf' or not pbytes.startswith(b'\x7fELF'):
   raise ValueError('Invalid provider package')
  path=safe(item['row']['manifest']);binary=str(PurePosixPath(path).parent/'driver.elf')
  replacement=item.get('replace')
  if replacement is None:
   if item['row'].get('image_source'):raise ValueError('New external provider routes require a separate reviewed installation')
   if path in out or binary in out:raise ValueError('Provider would overwrite installed files')
   boot.setdefault('drivers',[]).append(copy.deepcopy(item['row']))
  else:
   if path not in out or binary not in out:raise ValueError('Replacement provider missing')
   if digest(out[path])!=replacement['manifest_sha256'] or digest(out[binary])!=replacement['elf_sha256']:
    raise ValueError('Replacement provider baseline differs')
   existing=[r for r in boot.get('drivers',[]) if r.get('manifest')==path]
   if not existing or any(not same_json(r,item['row']) for r in existing):
    raise ValueError('Replacement provider authority differs')
   source=item['row'].get('image_source')
   external=replacement.get('external_route')
   if source:
    if not isinstance(source,dict) or source.get('internal_fallback') is not True:
     raise ValueError('Replacement requires the installed internal fallback contract')
    if not isinstance(external,dict) or not {'path','elf_sha256'}<=set(external) or not set(external)<={'path','elf_sha256','target_path'}:
     raise ValueError('Explicit external provider baseline required')
    external_path=safe(external['path'])
    if external_path!=source.get('path'):raise ValueError('External provider route differs')
    if external_path not in sd or digest(sd[external_path])!=external['elf_sha256']:
     raise ValueError('External provider baseline differs')
    if external_path in provider_sd_paths or ('sd',external_path) in routes:
     raise ValueError('External provider route collision')
    destination=write_external(sd,boot,external,pbytes,[('drivers',r) for r in existing])
    provider_sd_paths.add(destination)
    for row in existing:row['image_source']['path']=destination
    external_routes.append({'manifest':path,'path':external_path,'target_path':destination,'elf_sha256':digest(pbytes)})
   elif external is not None:
    raise ValueError('External route supplied for internal-only provider')
   previous=json.loads(out[path])
   if not same_json({k:v for k,v in previous.items() if k!='version'},{k:v for k,v in m.items() if k!='version'}):
    raise ValueError('Replacement provider changes selected profile or contract')
  write_internal(out,boot,binary,pbytes,{path})
  out[path]=mbytes;provider_paths.update((path,binary))
 available=providers(out,boot)
 binding_rows={row['manifest']:row.get('bindings',[]) for row in boot.get('drivers',[])}
 for oldgrants,newgrants,substitutions,authority_delta,effective in grant_checks:
  if authority_delta is not None:
   validate_resident_authority_delta(oldgrants,newgrants,authority_delta,effective,available,elf)
  else:
   validate_grant_substitutions(oldgrants,newgrants,substitutions,common,available,binding_rows)
 # Top-level namespace maps and every unrelated app/driver field are unchanged.
 out['boot.json']=encode(boot)
 for name in before:
  if name not in names|provider_paths|{'boot.json'} and ('internal',name) not in routes and out[name]!=before[name]:
   raise ValueError('Unrelated internal bytes changed')
 for name in before_sd:
  if name not in provider_sd_paths and ('sd',name) not in routes and sd[name]!=before_sd[name]:raise ValueError('Unrelated SD bytes changed')
 updates=[]
 for item in plan.get('app_updates',[]):
  name=safe(item['manifest'])
  if name in names:raise ValueError('Independent app must not be a Home controller alias')
  package=packages/safe(item['package'])
  mbytes=(package/safe(item['manifest_file'])).read_bytes()
  abytes=(package/safe(item['elf_file'])).read_bytes()
  if digest(mbytes)!=item['manifest_sha256'] or digest(abytes)!=item['elf_sha256']:
   raise ValueError('Independent application package differs')
  old=json.loads(out[name]);new=json.loads(mbytes)
  if old.get('id')!=new.get('id'):raise ValueError('Installed application identity changed')
  route=item['route'];target=out if route['storage']=='internal' else sd
  if digest(out[name])!=item['replace']['manifest_sha256'] or digest(target[safe(route['path'])])!=item['replace']['elf_sha256']:
   raise ValueError('Independent application baseline differs')
  alias={key:copy.deepcopy(item[key]) for key in ('manifest','route','original_policy_rows','policy_rows')}
  alias['role']='controller'
  alias['grant_substitutions']=copy.deepcopy(item.get('grant_substitutions',[]))
  if 'declaration_projection' in item:
   alias['declaration_projection']=copy.deepcopy(item['declaration_projection'])
  if 'resident_authority_delta' in item:
   alias['resident_authority_delta']=copy.deepcopy(item['resident_authority_delta'])
  if 'retained_optional_declarations' in item:
   alias['retained_optional_declarations']=copy.deepcopy(item['retained_optional_declarations'])
  subplan={'inventory_sha256':fingerprint(inventory(out,sd)),'aliases':[alias]}
  out,sd,subreceipt=overlay(out,sd,subplan,abytes,new,packages,foreground_update=True)
  mirror=item.get('external_manifest')
  if mirror is not None:
   if not isinstance(mirror,dict) or set(mirror)!={'path','before_sha256'} or route['storage']!='sd':
    raise ValueError('Explicit installed external manifest baseline required')
   path=safe(mirror['path'])
   if path!=str(PurePosixPath(route['path']).parent/'manifest.json'):
    raise ValueError('External application manifest is outside its selected directory')
   for row in json.loads(out['boot.json']).get('app_capabilities',[]):
    other=row.get('image_source',{}).get('path')
    if row.get('manifest')!=name and other and PurePosixPath(other).parent==PurePosixPath(path).parent:
     raise ValueError('External application directory is shared by another route')
   if path not in sd or digest(sd[path])!=mirror['before_sha256']:
    raise ValueError('External application manifest baseline differs')
   if not same_json(json.loads(sd[path]),old):
    raise ValueError('External application manifest differs from installed declaration')
   sd[path]=out[name]
  external_routes.extend(subreceipt['external_routes'])
  updates.append({'manifest':name,'elf_sha256':digest(abytes),'package_manifest_sha256':digest(mbytes),
                  'installed_manifest_sha256':digest(out[name]),
                  **({'resident_authority_delta':copy.deepcopy(item['resident_authority_delta'])} if 'resident_authority_delta' in item else {}),
                  **({'retained_optional_declarations':copy.deepcopy(item['retained_optional_declarations'])} if 'retained_optional_declarations' in item else {}),
                  **({'external_manifest':{**mirror,'after_sha256':digest(out[name])}} if mirror is not None else {})})
 resident_policy=None
 if 'resident_policy' in plan:
  resident_policy=plan['resident_policy']
  if not isinstance(resident_policy,dict) or set(resident_policy)!={'before','after'}:
   raise ValueError('Explicit before/after resident policy required')
  boot=json.loads(out['boot.json'])
  if not same_json(boot.get('resident_shell'),resident_policy['before']):
   raise ValueError('Resident policy baseline differs')
  selected=resident_roles(resident_policy['after'])
  if resident_policy['after']['host']!=boot.get('default_app'):
   raise ValueError('Resident policy must preserve configured default')
  if resident_policy['before'] is not None:
   previous=resident_roles(resident_policy['before'])
   if any(role=='legacy' and previous.get(path)!='legacy' for path,role in selected.items()):
    raise ValueError('Resident policy cannot grow legacy membership or demote a resident application')
  boot['resident_shell']=copy.deepcopy(resident_policy['after'])
  out['boot.json']=encode(boot)
 native_metadata=replace_native_metadata(out,plan['native_metadata'],packages) if 'native_metadata' in plan else None
 receipt={'inventory_sha256':fingerprint(original),'home_sha256':digest(elf),
          'resident_policy':resident_policy,
          'native_metadata':native_metadata,'aliases':sorted(names),'application_updates':updates,'routes':[list(r) for r in sorted(routes)],
          'external_routes':external_routes,
          'changed_internal':[n for n in sorted(out) if out[n]!=before.get(n)],
          'changed_sd':[n for n in sorted(sd) if sd[n]!=before_sd.get(n)],
          'packed':False,'dependency_closure_verified':False,'target_execution':False}
 return out,sd,receipt

def packing_inputs(inputs,tools,cohort):
 # Reuse the already delivered Files store decoder/packer and exact inputs.
 from derive_files_product_authority import INPUTS,TOOLS,digest as file_digest,read_member
 for name in ('watch.zip','wave.zip','x4-store.bin'):
  if file_digest(inputs/name)!=INPUTS[name]:raise ValueError('Original product input differs '+name)
 for name,expected in TOOLS.items():
  if file_digest(tools/name)!=expected:raise ValueError('Owning bootfs tool differs '+name)
 sys.path.insert(0,str(tools.resolve()))
 from read_only_spiffs import read_image
 from current_bootfs import build
 sizes={}
 for lane in ('watch','wave','x4'):
  raw=(inputs/'x4-store.bin').read_bytes() if lane=='x4' else read_member(inputs/(lane+'.zip'),'candidate/store.bin')
  if read_image(raw,len(raw))!=tree(cohort/lane/'before'):raise ValueError('Original inventory differs '+lane)
  sizes[lane]=len(raw)
 return sizes,build,read_image

def validate_bootfs_names(names):
 # Existing owning SPIFFS ABI: 32 bytes includes leading slash and NUL.
 for name in names:
  safe(name)
  if not name.isascii() or len(('/'+name).encode())>=32:raise ValueError('Installed bootfs path exceeds existing name field: '+name)

def payload_inventory(entries,before,size):
 return {'store_bytes':size,'payload_bytes':sum(map(len,entries.values())),
         'before_payload_bytes':sum(map(len,before.values())),
         'files':[{'path':n,'bytes':len(b),'before_bytes':len(before[n]) if n in before else None,
                   'delta_bytes':len(b)-len(before.get(n,b'')),'sha256':digest(b)}
                  for n,b in sorted(entries.items(),key=lambda item:(-len(item[1]),item[0]))]}

def pack_candidate(directory,entries,sd,size,build,read_image):
 validate_bootfs_names(entries)
 image,packing=build(entries,size)
 if len(image)!=size or read_image(image,size)!=entries:raise ValueError('Store roundtrip differs')
 (directory/'store.bin').write_bytes(image)
 # Canonical ZIP metadata; stored member bytes must remain exactly the candidate.
 path=directory/'sd-apps.zip'
 with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
  for name,data in sorted(sd.items()):
   info=zipfile.ZipInfo(safe(name),(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
   info.external_attr=0o100644<<16;z.writestr(info,data)
 with zipfile.ZipFile(path) as z:
  if {n:z.read(n) for n in z.namelist()}!=sd:raise ValueError('SD roundtrip differs')
 return {'packed':True,'store_bytes':size,'store_sha256':digest(image),
         'sd_archive_sha256':digest(path.read_bytes()),'packing':packing,
         'store_roundtrip':True,'sd_roundtrip':True}

def read_home_package(home):
 """Use the same complete Home receipt for planning and final assembly."""
 elf=(home/'default.elf').read_bytes();common=json.loads((home/'default.json').read_text())
 build=json.loads((home/'build.json').read_text())
 if build.get('shared_elf')!=digest(elf) or set(build.get('views',[]))!={'native-faces','overview-retained-desk'}:
  raise ValueError('Missing complete dual-view Home build receipt; alias shims are not Home')
 if build.get('manifest_sha256')!=digest((home/'default.json').read_bytes()):raise ValueError('Home manifest receipt differs')
 return elf,common,build

def add_home_symbol_evidence(home,build,elf,symbol_evidence):
 symbol_evidence=dict(symbol_evidence)
 original_home=home/'debug/default.elf'
 if original_home.is_file():
  original=original_home.read_bytes()
  if build.get('compaction',{}).get('before_sha256')!=digest(original):
   raise ValueError('Original Home symbol evidence receipt differs')
  if digest(elf) in symbol_evidence and symbol_evidence[digest(elf)]!=original:
   raise ValueError('Conflicting Home symbol evidence')
  symbol_evidence[digest(elf)]=original
 return symbol_evidence

def run(cohort,plan_path,home,packages,output,inputs=None,bootfs_tools=None,encoded_storage=False):
 if output.exists():raise ValueError('Output exists')
 plan=json.loads(plan_path.read_text())
 elf,common,build=read_home_package(home)
 if bool(inputs)!=bool(bootfs_tools):raise ValueError('Both original inputs and pinned bootfs tools required')
 packing=packing_inputs(inputs,bootfs_tools,cohort) if inputs else None
 results={};prepared={};resident_products={}
 for lane in ('watch','wave','x4'):
  before,sd=read_lane(cohort,lane)
  prepared[lane]=overlay(before,sd,plan[lane],elf,common,packages)
  after,after_sd,_=prepared[lane]
  resident_products[lane]={'before':before,'before_sd':sd,'after':after,'after_sd':after_sd}
 # Qualify the entire installed resident composition before writing candidates.
 # Historical Watch/Wave provider-only plans need explicit first-adoption
 # policies, converted foreground packages and original symbol evidence here.
 from check_resident_ui_cohort import check_cohort,load_symbol_evidence
 resident_spec=plan.get('resident_ui',{})
 if not isinstance(resident_spec,dict) or not set(resident_spec)<={'symbol_evidence','shared_apps'}:
  raise ValueError('Invalid resident_ui plan')
 symbol_evidence=add_home_symbol_evidence(home,build,elf,
  load_symbol_evidence(resident_spec.get('symbol_evidence',{}),packages))
 resident_ui=check_cohort(resident_products,resident_spec.get('shared_apps'),symbol_evidence)
 output.mkdir(parents=True)
 # Retain exact gate inputs so offline replay does not mistake the cumulative
 # three-way baseline for this overlay's immediate baseline.
 retained_evidence={}
 used_images={route['sha256'] for product in resident_ui['products'].values()
              for app in product['applications'].values() if app['role']!='preserved-legacy'
              for route in app['routes']}
 for sha256 in sorted(used_images):
  path='resident-symbols/'+sha256+'.elf';original=symbol_evidence[sha256]
  write_tree(output,{path:original})
  retained_evidence[sha256]={'path':path,'sha256':digest(original)}
 (output/'resident-ui-plan.json').write_bytes(encode({'resident_ui':{
  'symbol_evidence':retained_evidence,'shared_apps':resident_spec.get('shared_apps',{})}}))
 errors={}
 for lane,(after,sd,receipt) in prepared.items():
  receipt['resident_ui']=resident_ui['products'][lane]
  for directory in ('resident-baseline','resident-baseline-sd','after-sd'):
   (output/lane/directory).mkdir(parents=True,exist_ok=True)
  write_tree(output/lane/'resident-baseline',resident_products[lane]['before'])
  write_tree(output/lane/'resident-baseline-sd',resident_products[lane]['before_sd'])
  write_tree(output/lane/'before',tree(cohort/lane/'before'))
  write_tree(output/lane/'after',after);write_tree(output/lane/'after-sd',sd)
  stored=after
  if packing:
   sizes,build,read_image=packing
   baseline=tree(cohort/lane/'after')
   stats=payload_inventory(after,baseline,sizes[lane])
   (output/lane/'payload.json').write_bytes(encode(stats))
   print('PACKING INPUT '+lane+' '+json.dumps(stats),flush=True)
   try:
    if encoded_storage and lane=='watch':
     native=receipt['native_metadata']['native']
     if native['runtime_revision']!='712ecc3f894dba99d9c9638941778a82f5856b97' or native['runtime_version']!='0.4.20':
      raise ValueError('Encoded storage requires exact qualified decoder native dependency')
     from image_storage import fit
     stored,encoding=fit(after,sizes[lane],build)
     receipt['image_storage']=encoding
    write_tree(output/lane/'stored',stored)
    receipt.update(pack_candidate(output/lane,stored,sd,sizes[lane],build,read_image))
   except Exception as error:
    errors[lane]={'type':type(error).__name__,'message':str(error)}
    receipt['packing_error']=errors[lane]
    print('PACKING FAILED '+lane+' '+json.dumps(errors[lane]),flush=True)
  results[lane]=receipt
 (output/'assembly.json').write_bytes(encode({'products':results,'byte_identical_home':digest(elf),
  'resident_ui':{key:value for key,value in resident_ui.items() if key!='products'},
  'packed':bool(packing) and not errors}))
 if errors:raise ValueError('Fixed-size product packing failed: '+json.dumps(errors))
 return results

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--cohort',type=Path,required=True);p.add_argument('--inventory-output',type=Path)
 p.add_argument('--encoded-storage',action='store_true')
 p.add_argument('--inputs',type=Path);p.add_argument('--bootfs-tools',type=Path)
 for name in ('plan','home','packages','output'):p.add_argument('--'+name,type=Path)
 a=p.parse_args()
 if a.inventory_output:
  records={lane:inventory(*read_lane(a.cohort,lane)) for lane in ('watch','wave','x4')}
  a.inventory_output.write_bytes(encode({lane:{'sha256':fingerprint(v),'inventory':v} for lane,v in records.items()}))
 else:
  if not all((a.plan,a.home,a.packages,a.output)):p.error('--plan, --home, --packages and --output required for overlay')
  run(a.cohort,a.plan,a.home,a.packages,a.output,a.inputs,a.bootfs_tools,a.encoded_storage)

