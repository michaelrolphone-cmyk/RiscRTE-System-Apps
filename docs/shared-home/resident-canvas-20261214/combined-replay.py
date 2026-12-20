"""Join the reviewed Stopwatch plan to the qualified Home/provider successor.

Only the Home package and explicit raster/input package identities change.
Original plans, recipes, packages and their qualification receipts remain intact.
"""
import copy,datetime,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
BASE=Path('/workspace/scratch/54ebd8356555')
SYSTEM=BASE/'validation/resident-canvas-ownership/combined-source'
OUT=BASE/'validation/resident-canvas-ownership/qualified'
PREVIOUS=BASE/'validation/stopwatch-resident-delta'
COHORT=BASE/'validation/shared-home-recovery/cohort/composed'
HOME=OUT/'home-first';OLD_HOME=BASE/'validation/home-joined-6fb0f639/closure/application'
PACKAGES=OUT/'packages'
PIN='ca6ba36ed6c054a90264c34edc1d60fc374e94c5'
def git(*args):return subprocess.check_output(['git','-C',str(SYSTEM),*args],text=True).strip()
if git('rev-parse','HEAD')!=PIN or git('status','--porcelain'):raise ValueError('Combined owning tool source changed')
sys.path.insert(0,str(SYSTEM/'scripts'))
from assemble_shared_home_cohort import add_home_symbol_evidence,fingerprint,inventory,overlay,read_home_package,read_lane,write_tree
from check_resident_ui_cohort import check_cohort,load_symbol_evidence
from compose_shared_app_cohort import digest,encode
from prepare_home_cohort_plan import generate

def save(name,data):
 p=OUT/name
 if p.exists():raise ValueError('Existing immutable receipt '+name)
 p.write_bytes(encode(data))

copied={}
for name in ('calculator','stopwatch','resident-originals'):
 src=PREVIOUS/'packages'/name;dest=PACKAGES/name
 if dest.exists():raise ValueError('Unexpected successor package '+name)
 if any(p.is_symlink() for p in src.rglob('*')):raise ValueError('Package symlink')
 shutil.copytree(src,dest)
 copied[name]={p.relative_to(src).as_posix():digest(p.read_bytes()) for p in sorted(src.rglob('*')) if p.is_file()}
 for path,sha in copied[name].items():
  if digest((dest/path).read_bytes())!=sha:raise ValueError('Copied app evidence differs')

original=json.loads((PREVIOUS/'plan-final.json').read_text())
selected=copy.deepcopy(original)
generated=generate(COHORT,PACKAGES,json.loads((SYSTEM/'docs/shared-home/cohort-authority-baseline.json').read_text()))
changes={};expected_changes={'raster','input','input-touch'}
for lane in ('watch','wave','x4'):
 old=original[lane];fresh=generated[lane]
 for name in ('inventory_sha256','aliases','native_metadata'):
  if old[name]!=fresh[name]:raise ValueError('Unrelated generated authority differs '+lane+'/'+name)
 if old['app_updates'][0]!=fresh['app_updates'][0]:raise ValueError('Contexts selection changed')
 if len(old['providers'])!=len(fresh['providers']):raise ValueError('Provider inventory differs')
 changes[lane]=[]
 for before,after in zip(old['providers'],fresh['providers']):
  if before==after:continue
  if before['package']!=after['package'] or after['package'] not in expected_changes:raise ValueError('Unreviewed provider change')
  if {k:v for k,v in before.items() if k not in ('elf_sha256','manifest_sha256')}!={k:v for k,v in after.items() if k not in ('elf_sha256','manifest_sha256')}:raise ValueError('Provider binding or route changed')
  changes[lane].append({'package':after['package'],'manifest':after['row']['manifest'],
   'before':{k:before[k] for k in ('manifest_sha256','elf_sha256')},
   'after':{k:after[k] for k in ('manifest_sha256','elf_sha256')}})
 if {x['package'] for x in changes[lane]}!={'raster','input' if lane=='x4' else 'input-touch'}:raise ValueError('Expected changed providers not selected')
 selected[lane]['providers']=fresh['providers']
save('combined-plan.json',selected)
save('app-package-custody.json',{'source':str(PREVIOUS/'packages'),'packages':copied,'source_files_changed':False})

elf,common,build=read_home_package(HOME)
oldelf,oldcommon,oldbuild=read_home_package(OLD_HOME)
originals=add_home_symbol_evidence(HOME,build,elf,load_symbol_evidence(selected['resident_ui']['symbol_evidence'],PACKAGES))
products={};preservation={}
replay=OUT/'partial-inventories';replay.mkdir()
allowed={'default.elf','default.json','home-raster/driver.elf','home-raster/manifest.json','home-input/driver.elf','home-input/manifest.json'}
for lane in ('watch','wave','x4'):
 before,sd=read_lane(COHORT,lane)
 prior,prior_sd,_=overlay(before,sd,original[lane],oldelf,oldcommon,PREVIOUS/'packages')
 after,after_sd,_=overlay(before,sd,selected[lane],elf,common,PACKAGES)
 internal_changes=sorted(n for n in set(prior)|set(after) if prior.get(n)!=after.get(n))
 sd_changes=sorted(n for n in set(prior_sd)|set(after_sd) if prior_sd.get(n)!=after_sd.get(n))
 if set(prior)!=set(after) or set(internal_changes)!=allowed or sd_changes:raise ValueError('Unrelated inventory changed '+lane)
 if prior['boot.json']!=after['boot.json']:raise ValueError('Boot authority changed')
 for app in ('calculator.json','stopwatch.json'):
  if prior[app]!=after[app]:raise ValueError('Application contract changed')
 boot=json.loads(after['boot.json']);policy=boot['resident_shell']
 preservation[lane]={'baseline_inventory_sha256':fingerprint(inventory(before,sd)),
  'prior_candidate_inventory_sha256':fingerprint(inventory(prior,prior_sd)),
  'candidate_inventory_sha256':fingerprint(inventory(after,after_sd)),
  'changed_internal':internal_changes,'changed_sd':sd_changes,'boot_bytes_unchanged':True,
  'app_updates_roles_storage_grants_routes_unchanged':True,'other_file_bytes_unchanged':True,
  'host':policy['host'],'foreground_count':len(policy['foreground']),'legacy_count':len(policy['legacy']),
  'all_applications_resident':not policy['legacy']}
 products[lane]={'before':before,'before_sd':sd,'after':after,'after_sd':after_sd}
 # Separate replay evidence is not a completed full assembler delivery.
 for name,files in [('before',before),('before-sd',sd),('after',after),('after-sd',after_sd)]:
  path=replay/lane/name;path.mkdir(parents=True);write_tree(path,files)

groups={name:{k:v for k,v in lanes.items() if k in ('watch','wave')}
 for name,lanes in selected['resident_ui']['shared_apps'].items()}
partial=check_cohort({k:v for k,v in products.items() if k in ('watch','wave')},groups,originals)
partial.update(scope='Historical Watch/Wave structural composition with current Home1.0.1/canvas0.4.1/input0.1.1 and reviewed Calculator/Stopwatch',
 qualified_lanes=['watch','wave'],unqualified_lanes=['x4'],complete_cohort_gate_required=True,product_admission=False,hardware_tested=False)
save('partial-composition.json',partial)
save('combined-selection.json',{'schema':1,'tool_source_commit':PIN,'tool_source_tree':git('rev-parse','HEAD^{tree}'),
 'home_provider_source_commit':'dee5b48411dd296a6fd7a108224f4d85d32cc7a5','parent_plan':str(PREVIOUS/'plan-final.json'),
 'parent_plan_sha256':digest((PREVIOUS/'plan-final.json').read_bytes()),'plan_sha256':digest((OUT/'combined-plan.json').read_bytes()),
 'home_build_sha256':digest((HOME/'build.json').read_bytes()),'home_elf_sha256':digest(elf),'old_home_elf_sha256':digest(oldelf),
 'provider_selection_changes':changes,'preservation':preservation,'original_mapping_count':len(selected['resident_ui']['symbol_evidence']),
 'shared_apps':selected['resident_ui']['shared_apps'],'product_admission':False,'hardware_tested':False})
cmd=[sys.executable,SYSTEM/'scripts/assemble_shared_home_cohort.py','--cohort',COHORT,'--plan',OUT/'combined-plan.json','--home',HOME,
 '--packages',PACKAGES,'--output',OUT/'complete-candidate','--inputs',BASE/'validation/shared-home-recovery/cohort/inputs',
 '--bootfs-tools',BASE/'validation/home-joined-6fb0f639/source/Bootfs/scripts','--encoded-storage']
result=subprocess.run(list(map(str,cmd)),capture_output=True,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
log=OUT/'complete-assembly.log';log.write_text(result.stdout+result.stderr)
save('complete-assembly.json',{'argv':list(map(str,cmd)),'source_commit':PIN,'returncode':result.returncode,'log':str(log),'log_sha256':digest(log.read_bytes()),
 'output_created':(OUT/'complete-candidate').exists(),'product_admission':result.returncode==0,'hardware_tested':False})
if git('rev-parse','HEAD')!=PIN or git('status','--porcelain'):raise ValueError('Combined source changed during qualification')
print(json.dumps({'partial_passed':['watch','wave'],'role_counts':preservation,'full_gate_exit':result.returncode,'full_gate_tail':log.read_text()[-1600:]},indent=2))
