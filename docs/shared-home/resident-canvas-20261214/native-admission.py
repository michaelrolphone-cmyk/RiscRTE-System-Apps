import hashlib,json,os,subprocess
from pathlib import Path
B=Path('/workspace/scratch/54ebd8356555');O=B/'validation/resident-canvas-ownership/qualified'
R=B/'validation/waterfall-resident-20261214/source/Runtime';S=B/'system-resident-canvas-ownership'
dest=O/'native-admission';dest.mkdir()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def head(p):return subprocess.check_output(['git','-C',str(p),'rev-parse','HEAD'],text=True).strip()
assert head(R)=='712ecc3f894dba99d9c9638941778a82f5856b97'
assert head(S)=='dee5b48411dd296a6fd7a108224f4d85d32cc7a5'
record={'schema':1,'source_commit':head(S),'runtime_commit':head(R),'scope':'Actual selected Runtime static ELF/import admission with positive and three negative controls; target instructions and hardware are not executed','commands':[],'artifacts':{},'hardware_tested':False,'status':'running'}
def save():(dest/'receipt.json').write_text(json.dumps(record,indent=2)+'\n')
def run(args,name):
 log=dest/(name+'.log');cmd=list(map(str,args));p=subprocess.run(cmd,capture_output=True,text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0','UBSAN_OPTIONS':'halt_on_error=1'})
 log.write_text(p.stdout+p.stderr);record['commands'].append({'argv':cmd,'returncode':p.returncode,'log':str(log),'log_sha256':sha(log)});save();p.check_returncode()
inc=['-I'+str(R/n) for n in ['src','sdk/app','sdk/driver','sdk/hardware','lib/ArduinoJson/src','lib/elf_loader/include','test/native_bank_stubs']]
for mode in ('normal','sanitized'):
 flags=['-fsanitize=address,undefined','-fno-sanitize-recover=all','-fno-omit-frame-pointer','-no-pie'] if mode=='sanitized' else []
 obj=dest/(mode+'.o');exe=dest/mode
 run(['cc','-std=c11',*flags,*inc,'-c',R/'lib/elf_loader/src/esp_elf_validate.c','-o',obj],mode+'-validator')
 run(['c++','-std=c++17','-Wall','-Wextra','-Werror','-Wno-misleading-indentation','-Wno-unused-function',*flags,*inc,'-I'+str(S/'test/files_products/native'),O/'native_admission.cpp',obj,'-o',exe],mode+'-build')
 for name,path,role in [
  ('home',O/'home-first/default.elf','application'),('home-original',O/'home-first/debug/default.elf','application'),
  ('raster',O/'packages/raster/driver.elf','driver'),('raster-original',O/'packages/debug/raster/driver.elf','driver'),
  ('input',O/'packages/input/driver.elf','driver'),('input-original',O/'packages/debug/input/driver.elf','driver')]:
  record['artifacts'][name]={'path':str(path),'sha256':sha(path),'bytes':path.stat().st_size,'role':role}
  run([exe,path,role],mode+'-'+name)
record['sources']={str(p):sha(p) for p in [Path(__file__),O/'native_admission.cpp',S/'test/files_products/native/cohort_elf_admission.h',R/'src/runtime/packages/ElfAdmission.h',R/'lib/elf_loader/src/esp_elf_validate.c',R/'src/runtime/drivers/NativeProviderPolicyValidationV1.h']}
record['status']='passed';record['sets']=12;save();print('Twelve original/compact normal/sanitized Runtime admission sets passed')
