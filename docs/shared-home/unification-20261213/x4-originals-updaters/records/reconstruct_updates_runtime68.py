from pathlib import Path
import datetime,hashlib,json,os,subprocess
root=Path('/workspace/scratch/54ebd8356555');work=root/'validation/x4-original-provenance';first=json.loads((work/'updates-reconstruction.json').read_text());cmd=list(first['command'])
runtime=work/'updates-source/RuntimeBeforeCrown';out=work/'updates-rebuild-runtime68';assert not out.exists()
cmd[cmd.index('--resident-runtime-sdk')+1]=str(runtime/'sdk/app');cmd[cmd.index('--output-dir')+1]=str(out)
record={'scope':'Correct measured Runtime SDK structure envelope only: selected app_custody_runtime is68bytes; first build has72 due later exit_requested suffix. Public f541fdf header is68bytes with monotonic suffix and no exit_requested. No source/header patch, flag search, selected binary replacement or relaxed comparison.','start':datetime.datetime.now(datetime.timezone.utc).isoformat(),'command':cmd,'compiler':first['compiler'],'compiler_sha256':first['compiler_sha256'],'source_comparison':'updates-byte-comparison.json','resident_runtime_commit':subprocess.check_output(['git','-C',str(runtime),'rev-parse','HEAD'],text=True).strip(),'initial_attempt':'updates-reconstruction.json'}
log=work/'updates-rebuild-runtime68.log'
with log.open('w') as f:r=subprocess.run(cmd,env=dict(os.environ,NATIVE_APP_CC=first['compiler']),stdout=f,stderr=subprocess.STDOUT)
record.update(returncode=r.returncode,end=datetime.datetime.now(datetime.timezone.utc).isoformat(),log_sha256=hashlib.sha256(log.read_bytes()).hexdigest(),results=[])
for name in ('ota_update','app_store'):
 p=out/name/(name+'.elf');selected=root/'validation/shared-home-recovery/cohort/composed/x4/after'/(name+'.elf')
 result={'app':name,'selected_sha256':hashlib.sha256(selected.read_bytes()).hexdigest(),'selected_bytes':selected.stat().st_size}
 if p.exists():result.update(rebuilt_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),rebuilt_bytes=p.stat().st_size,exact_match=p.read_bytes()==selected.read_bytes())
 record['results'].append(result)
(work/'updates-runtime-envelope-reconstruction.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps({k:record[k] for k in ('returncode','results')},indent=2))
