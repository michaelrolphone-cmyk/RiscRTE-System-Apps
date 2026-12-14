#!/usr/bin/env python3
"""Execute real Runtime, Home adapter and shared canvas provider handoffs.

Display, navigation and time are deterministic physical fixtures. Target
instruction execution, hardware and complete product selection are separate.
"""
import argparse, hashlib, json, os, shlex, shutil, subprocess
from pathlib import Path
from scene_sdk import stage_sdk
from shared_home_sdk import stage_home_headers
ROOT=Path(__file__).resolve().parents[1]

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--runtime',type=Path,required=True)
 p.add_argument('--display-sdk',type=Path,required=True)
 p.add_argument('--output',type=Path,required=True)
 p.add_argument('--sanitize',action='store_true')
 a=p.parse_args();runtime=a.runtime.resolve();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
 include=stage_sdk(runtime,ROOT,out/'sdk')
 for header in (ROOT/'lib/PortableApps/include').glob('*.h'):
  if not (include/header.name).exists():shutil.copyfile(header,include/header.name)
 for name in ('RiscDisplayOutputV1.h','RiscDisplayOutputPowerV1.h','RiscDisplayOutputMetricsV1.h','RiscDisplayOutputSnapshotV1.h'):
  shutil.copyfile(a.display_sdk/name,include/name)
 for header in a.display_sdk.glob('*.h'):
  if not (include/header.name).exists():shutil.copyfile(header,include/header.name)
 stage_home_headers(ROOT,include)
 shutil.copytree(ROOT/'lib/PortableApps/time',include.parent/'time')
 inc=['-I'+str(include),'-I'+str(ROOT/'sdk/app'),'-I'+str(ROOT/'lib/NativeApps/include')]
 san=['-fsanitize=address,undefined','-fno-sanitize-recover=all','-fno-omit-frame-pointer'] if a.sanitize else []
 flags=['-O1','-g','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-unused-variable',*san]
 record={'schema':1,'scope':__doc__,'sanitized':a.sanitize,'commands':[],'status':'running','hardware_tested':False}
 def save():(out/'receipt.json').write_text(json.dumps(record,indent=2)+'\n')
 def run(argv,name):
  result=subprocess.run(list(map(str,argv)),capture_output=True,text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0','UBSAN_OPTIONS':'halt_on_error=1'},timeout=90)
  log=out/(name+'.log');log.write_text(result.stdout+result.stderr)
  record['commands'].append({'argv':list(map(str,argv)),'returncode':result.returncode,'log':str(log),'sha256':hashlib.sha256(log.read_bytes()).hexdigest()});save()
  if result.returncode:record['status']='failed';save();raise RuntimeError(str(log))
  return result.stdout
 dependencies=set()
 def collect(path):
  text=path.read_text().replace('\\\n',' ')
  dependencies.update(Path(n).resolve() for n in shlex.split(text.split(':',1)[1]))
 def shared(sources,name,defines=()):
  objects=[]
  for index,source in enumerate(sources):
   obj=out/(name+'-'+str(index)+'.o');dep=obj.with_suffix('.d')
   run(['cc','-std=c11',*flags,*inc,'-fPIC','-fvisibility=hidden',*defines,'-MMD','-MF',dep,'-c',source,'-o',obj],name+'-compile-'+str(index));collect(dep);objects.append(obj)
  run(['cc',*san,'-shared','-Wl,-Bsymbolic',*objects,'-o',out/(name+'.elf')],name+'-link')
 fixture=ROOT/'test/canvas_runtime'
 shared([ROOT/'Services/canvas_host/host.c'],'raster',['-DRISC_CANVAS_RASTER_PROVIDER'])
 shared([ROOT/'Services/canvas_input/input.c'],'input')
 shared([ROOT/'Services/scene_profile/profile.c'],'profile',['-DSCENE_PROFILE_PAPER=1'])
 shared([fixture/'provider.c'],'display')
 shared([fixture/'resident_navigation.c'],'navigation')
 shared([fixture/'resident_alarm.c'],'alarm')
 shared([fixture/'resident_client.c'],'client')
 home_flags=['-DPORTABLE_SHARED_HOME_CANVAS','-DPORTABLE_RESIDENT_SHELL_HOST','-DPORTABLE_RESIDENT_LOADING','-DPORTABLE_QUICK_ACTIONS','-DPORTABLE_QUICK_ATOMIC_PREFERENCES','-DPORTABLE_PAPER_TRANSITIONS','-DPORTABLE_PAPER_PREFERENCES','-DPORTABLE_INPUT_NAVIGATION','-DPORTABLE_APP_SLEEP_LOCAL','-DPORTABLE_ALARM_CLIENT','-DALARM_SERVICE_TAGGED_V2','-DPORTABLE_ALARM_TERMINAL_RETENTION','-DPORTABLE_APP_OWNS_TOUCH_CHROME']
 shared([fixture/'resident_home.c',*[ROOT/'lib/PortableApps/src'/n for n in ('quick_actions.c','quick_session.c','quick_render.c')]],'default',home_flags)
 def write(name,value):(out/name).write_text(json.dumps(value,indent=2)+'\n')
 def req(cap):return {'capability':cap,'api':2 if cap=='alarm.service' else 1}
 providers={'raster':('canvas-raster','ui.canvas.raster',['display.output','ui.presentation-profile']),
  'input':('canvas-input','ui.canvas-input',['ui.canvas.raster','input.navigation']),
  'profile':('scene-presentation-profile','ui.presentation-profile',[]),'display':('display','display.output',[]),'navigation':('navigation','input.navigation',[]),'alarm':('alarm','alarm.service',[])}
 for name,(identity,cap,deps) in providers.items():write(name+'.json',{'type':'driver','id':identity,'version':'0.1.0','driver_abi':2,'architecture':'xtensa-esp32s3','file_name':name+'.elf','requires':[req(c) for c in deps],'provides':[req(cap)]})
 policies=[]
 for name in ('default','client'):
  caps=['ui.canvas.raster','ui.canvas-input']+(['display.output','alarm.service'] if name=='default' else [])
  write(name+'.json',{'type':'application','id':name,'version':'0.1.0','architecture':'xtensa-esp32s3','file_name':name+'.elf','entry':'app_main','requires':[req(c) for c in caps]})
  policies.append({'manifest':name+'.json','grants':[{**req(c),'instance_id':0} for c in caps]})
 write('board.json',{'schema':'riscrte.board-hardware','schema_version':1,'board_id':'test','revision':'unspecified','buses':[],'devices':[]})
 write('boot.json',{'board':'board.json','default_app':'default.elf','provider_activation':'demand','drivers':[{'manifest':n+'.json'} for n in providers],'app_capabilities':policies,'resident_shell':{'api':1,'host':'default.elf','foreground':['client.elf']}})
 sources=['bootstrap/Json.cpp','bootstrap/Board.cpp','bootstrap/Runtime.cpp','runtime/streams/AppStreamSessions.cpp','runtime/streams/ProviderQueueHost.cpp','runtime/drivers/ProviderGraphV2.cpp','runtime/drivers/ProviderModuleV2.cpp','runtime/storage/AppDataFiles.cpp']
 objects=[]
 for index,source in enumerate([*[runtime/'src'/n for n in sources],fixture/'resident_runtime.cpp']):
  obj=out/('runtime-'+str(index)+'.o');dep=obj.with_suffix('.d')
  run(['c++','-std=c++20',*flags,'-O0','-Wno-missing-field-initializers','-fno-pie',*inc,*['-I'+str(runtime/n) for n in ('src','test','lib/ArduinoJson/src','test/drivers/stubs')],'-MMD','-MF',dep,'-c',source,'-o',obj],'runtime-compile-'+str(index));collect(dep);objects.append(obj)
 run(['c++',*san,'-no-pie','-rdynamic',*objects,'-ldl','-o',out/'runtime-test'],'runtime-link')
 record['compiled_dependencies']={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(dependencies)}
 record['source_commit']=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
 record['source_dirty']=bool(subprocess.check_output(['git','-C',str(ROOT),'status','--porcelain'],text=True))
 record['runtime_commit']=subprocess.check_output(['git','-C',str(runtime),'rev-parse','HEAD'],text=True).strip()
 record['binaries']={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in [*sorted(out.glob('*.elf')),out/'runtime-test']};save()
 record['runs']=[]
 for mode in range(5):
  stdout=run([out/'runtime-test',out,str(mode)],'handoff-'+str(mode));record['runs'].append({'mode':mode,'stdout':stdout});save();print(stdout)
 record['status']='passed';save()

if __name__=='__main__':main()
