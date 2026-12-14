from pathlib import Path
import datetime,hashlib,json,os,subprocess
root=Path('/workspace/scratch/54ebd8356555');work=root/'validation/x4-original-provenance'
system=work/'updates-source/System';runtime=work/'updates-source/Runtime';utilities=root/'build-dependency-utilities'
cc=root/'home-target-build/platformio/packages/toolchain-xtensa-esp32s3/bin/xtensa-esp32s3-elf-gcc'
out=work/'updates-rebuild';assert not out.exists()
cmd=[str(root/'home-target-build/venv/bin/python'),str(system/'scripts/build_portable_updates.py'),'--product','x4','--time-profile','x4-native-time','--native-time-runtime-repo',str(runtime),'--tagged-alarm-utilities',str(utilities),'--resident-shell-client','--resident-runtime-sdk',str(runtime/'sdk/app'),'--resident-policy','--alarm-client','--navigation','--display-rotation','90','--wifi-instance','15','--home-app','default.elf','--ble-broadcast','--raster-snapshot','--touch-scrolling','--installed-catalog','--stage-logs','--catalog-url','https://raw.githubusercontent.com/michaelrolphone-cmyk/RiskRTE-XTEINK-X4-PRO/release-index/release-index.json','--apps-only','--output-dir',str(out)]
record={'scope':'One coherent reconstructed standard profile, not a recovered historical command. Exact selected hash required before declaring owning original.','start':datetime.datetime.now(datetime.timezone.utc).isoformat(),'command':cmd,'compiler':str(cc),'compiler_sha256':hashlib.sha256(cc.read_bytes()).hexdigest(),'sources':{k:subprocess.check_output(['git','-C',str(p),'rev-parse','HEAD'],text=True).strip() for k,p in [('System',system),('Runtime',runtime),('Utilities_checkout',utilities)]},'flags_evidence':'Selected .90/deployed ELF static symbols include portable_stage_log, raster_*, portable_scroll_*, and portable_broadcast_*; selected versions and public X4 a0b26b49 workflow pin c3d3aad identify feed-enabled update source family.'}
env=dict(os.environ,NATIVE_APP_CC=str(cc));log=work/'updates-rebuild.log'
with log.open('w') as f:r=subprocess.run(cmd,env=env,stdout=f,stderr=subprocess.STDOUT)
record['returncode']=r.returncode;record['end']=datetime.datetime.now(datetime.timezone.utc).isoformat();record['log_sha256']=hashlib.sha256(log.read_bytes()).hexdigest()
record['results']=[]
for name in ('ota_update','app_store'):
 p=out/name/(name+'.elf');selected=root/'validation/shared-home-recovery/cohort/composed/x4/after'/(name+'.elf')
 result={'app':name,'selected_sha256':hashlib.sha256(selected.read_bytes()).hexdigest(),'selected_bytes':selected.stat().st_size}
 if p.exists():result.update(rebuilt_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),rebuilt_bytes=p.stat().st_size,exact_match=p.read_bytes()==selected.read_bytes())
 record['results'].append(result)
(work/'updates-reconstruction.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps({k:record[k] for k in ('returncode','results')},indent=2))
