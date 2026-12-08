#!/usr/bin/env python3
"""Materialize the rear variant from checksum-pinned inherited camera sources."""
import argparse, hashlib, json, shutil, subprocess, tempfile, tarfile, io
from pathlib import Path
from check_ota_image import rear_release
ROOT=Path(__file__).resolve().parent
UPSTREAM="14057dde6b2c81e7a1d06c6d7740a1b4f130b8b7"
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--build',action='store_true');p.add_argument('--ota-key-file',type=Path,help='Private 64-digit hex OTA enrollment key for the one-time USB image');p.add_argument('--provisioning-json',type=Path,help='Private one-time factory Wi-Fi settings; never publish the generated image')
 p.add_argument('--require-bno-trial',action='store_true',help='Require fresh BNO085 reports before accepting an OTA trial')
 p.add_argument('--reset-gpio38',action='store_true',help='Use GPIO38 for IMU reset with peer UART disabled and microSD slot empty')
 p.add_argument('--spider-front-lidar',action='store_true',help='Fit only the front spider VL53L5CX at 0x2b on LPn GPIO21')
 p.add_argument('--rover-gimbal',action='store_true',help='Build the front FORIOT N16R8 pan/tilt rover camera with one VL53L5CX and USB NVS provisioning')
 a=p.parse_args()
 if a.rover_gimbal and any((a.spider_front_lidar,a.reset_gpio38,a.require_bno_trial,a.provisioning_json,a.ota_key_file)):
  p.error('--rover-gimbal uses its own hardware and private USB NVS profile')
 out=a.output.expanduser().absolute()
 source=ROOT.parents[1]
 manifest=json.loads((ROOT/'manifest.json').read_text())
 revision=manifest['front_source_commit']
 # A shallow checkout of the default branch doesn't contain the historical
 # front package. Fetch the immutable commit without switching the checkout.
 if subprocess.run(['git','-C',str(source),'cat-file','-e',revision+'^{commit}'],
                   stderr=subprocess.DEVNULL).returncode:
  subprocess.run(['git','-C',str(source),'fetch','--no-tags','--depth=1','origin',revision],check=True)
 archive=subprocess.check_output(['git','-C',str(source),'archive',revision+':firmware/esp32cam-rtsp-radio'])
 inherited=tempfile.TemporaryDirectory(prefix='rear-camera-base-');base=Path(inherited.name)
 with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
  for member in tree.getmembers():
   relative=Path(member.name)
   if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unsafe inherited source path')
   if member.isfile():
    target=base/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(tree.extractfile(member).read())
 if out.exists() and any(out.iterdir()):raise ValueError('Destination must be empty')
 for entry in manifest['inherited_files']:
  f=base/entry['path']
  if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=entry['sha256']:raise ValueError('Inherited source mismatch: '+entry['path'])
 out.parent.mkdir(parents=True,exist_ok=True)
 subprocess.run(['git','clone','--quiet','--no-checkout','https://github.com/rzeldent/esp32cam-rtsp.git',str(out)],check=True)
 subprocess.run(['git','checkout','--quiet','--detach',UPSTREAM],cwd=out,check=True)
 subprocess.run(['git','apply','--check',str(base/'integration.patch')],cwd=out,check=True)
 subprocess.run(['git','apply','--whitespace=nowarn',str(base/'integration.patch')],cwd=out,check=True)
 for overlay in [base/'overlay',ROOT/'overlay'] + ([ROOT/'gimbal'] if a.rover_gimbal else []):
  for f in overlay.rglob('*'):
   if f.is_file():
    target=out/f.relative_to(overlay);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,target)
 board=out/'boards/esp32cam_s3_wroom_n16r8.json'
 definition=json.loads(board.read_text())
 definition['build']['extra_flags']=[flag.replace('ARDUINO_USB_CDC_ON_BOOT=1','ARDUINO_USB_CDC_ON_BOOT=0') for flag in definition['build']['extra_flags']]
 board.write_text(json.dumps(definition,indent=2))
 for name in ('ahrs_telemetry.cpp','ultrasonic_telemetry.cpp'):(out/'src'/name).unlink(missing_ok=True)
 settings=out/'include/settings.h';s=settings.read_text()
 import re
 s=re.sub(r'#define APP_TITLE .*','#define APP_TITLE "ROVER-REAR-CAMERA"',s)
 version=rear_release(a.reset_gpio38, a.spider_front_lidar, a.rover_gimbal)+('-factory' if a.provisioning_json else '-usb' if a.ota_key_file else '')
 if a.rover_gimbal:s=s.replace('ROVER-REAR-CAMERA','ROVER-GIMBAL-S3')
 if a.require_bno_trial:version+='-imu-trial'
 s=re.sub(r'#define APP_VERSION .*','#define APP_VERSION "'+version+'"',s)
 for name,value in (('DEFAULT_FRAME_SIZE','"HD (1280x720)"'),('DEFAULT_FRAME_DURATION','200')):
  s,count=re.subn(r'^#define '+name+r' .+$','#define '+name+' '+value,s,flags=re.M)
  if count!=1:raise ValueError('Unexpected camera setting definition: '+name)
 s=re.sub(r'#define WIFI_SSID .*','#define WIFI_SSID "Rover-Rear-Camera"',s);settings.write_text(s)
 ini=out/'platformio.ini';s=ini.read_text()
 s=s.replace('build_flags =','board_build.partitions = partitions/rear-ota.csv\nextra_scripts =\n  pre:patch_bno_library.py\n  pre:patch_lidar_library.py\n  pre:patch_websocket_library.py\n  pre:check_tcp_diagnostic_sdk.py\n\nbuild_flags =\n  -D VL53L5CX_NB_TARGET_PER_ZONE=1')
 if a.rover_gimbal:
  s=s.replace('  -D VL53L5CX_NB_TARGET_PER_ZONE=1','  -D VL53L5CX_NB_TARGET_PER_ZONE=1\n  -D ROVER_GIMBAL=1\n  -D REAR_BNO_RESET_GPIO38=1')
  s=s.replace('  pre:check_tcp_diagnostic_sdk.py', '  pre:check_tcp_diagnostic_sdk.py\n  pre:check_panic_capture.py')
 if a.reset_gpio38:
  s=s.replace('  -D VL53L5CX_NB_TARGET_PER_ZONE=1','  -D VL53L5CX_NB_TARGET_PER_ZONE=1\n  -D REAR_BNO_RESET_GPIO38=1')
 if a.spider_front_lidar:
  s=s.replace('  -D VL53L5CX_NB_TARGET_PER_ZONE=1','  -D VL53L5CX_NB_TARGET_PER_ZONE=1\n  -D REAR_SPIDER_FRONT_LIDAR=1')
 if a.require_bno_trial:
  s=s.replace('  -D VL53L5CX_NB_TARGET_PER_ZONE=1','  -D VL53L5CX_NB_TARGET_PER_ZONE=1\n  -D REAR_OTA_QUALIFY_BNO=1')
 s=s.replace('lib_deps =','lib_deps =\n  sparkfun/SparkFun BNO08x Cortex Based IMU@1.0.6\n  sparkfun/SparkFun VL53L5CX Arduino Library@1.0.3\n  links2004/WebSockets@2.7.2');ini.write_text(s)

 shutil.copyfile(source/'firmware/esp32cam-rtsp-radio/overlay/src/camera_websocket.inc',out/'src/camera_websocket.inc')
 shutil.copyfile(source/'firmware/esp32cam-rtsp-radio/overlay/src/sensor_mailbox.inc',out/'src/sensor_mailbox.inc')
 shutil.copyfile(source/'firmware/esp32cam-rtsp-radio/overlay/src/live_websocket.h',out/'src/live_websocket.h')
 shutil.copyfile(source/'firmware/esp32cam-rtsp-radio/overlay/src/live_write_progress.h',out/'src/live_write_progress.h')
 shutil.copyfile(source/'firmware/esp32cam-rtsp-radio/overlay/src/live_send_timing.h',out/'src/live_send_timing.h')
 subprocess.run(['git','apply','--whitespace=nowarn',str(ROOT/'camera-main.patch')],cwd=out,check=True)
 subprocess.run(['git','apply','--whitespace=nowarn',str(ROOT/'camera-websocket.patch')],cwd=out,check=True)
 if a.spider_front_lidar:
  subprocess.run(['git','apply',str(ROOT/'camera-light.patch')],cwd=out,check=True)
 subprocess.run(['git','apply','--whitespace=nowarn',str(ROOT/'live-write-progress.patch')],cwd=out,check=True)
 if a.rover_gimbal:
  # Bind RTC diagnostics to this source checkout and exact compiled ELF.
  revision=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
  dirty=bool(subprocess.check_output(['git','-C',str(source),'status','--porcelain','--','firmware/esp32cam-rear-lidar','firmware/esp32cam-rtsp-radio'],text=True).strip())
  (out/'include/rover_diagnostic_build.h').write_text('#pragma once\n#define ROVER_DIAGNOSTIC_SOURCE_REVISION "'+revision+'"\n#define ROVER_DIAGNOSTIC_SOURCE_DIRTY '+str(int(dirty))+'\n')
  main=out/'src/main.cpp'
  marker='  const bool savedConfigLoaded = iotWebConf.init();'
  body=main.read_text()
  if body.count(marker)!=1:raise ValueError('Unexpected USB provisioning entry point')
  body=body.replace(marker,marker+'\n#include "rover_factory.inc"')
  # USB installs require the per-unit HMAC key. Keep public fallback OTA closed.
  body=body.replace('if (!rear_ota_recovery::enrolled()) setup_ota();','')
  body=body.replace('if (!rear_ota_recovery::enrolled()) ArduinoOTA.handle();','')
  main.write_text(body)
 if a.ota_key_file:
  key=a.ota_key_file.expanduser().read_text().strip()
  if not re.fullmatch(r'[a-f0-9]{64}',key):raise ValueError('OTA key must be 64 lowercase hex digits')
  header=out/'include/rear_ota_seed.h'
  header.touch(mode=0o600)
  header.write_text('#pragma once\n#define REAR_OTA_SEED "'+key+'"\n')
 if a.provisioning_json:
  secret=json.loads(a.provisioning_json.expanduser().read_text())
  ssid=secret.get('ssid');password=secret.get('password')
  if not isinstance(ssid,str) or not 1<=len(ssid.encode())<=31 or not isinstance(password,str) or not 8<=len(password.encode())<=63:raise ValueError('Unsupported Wi-Fi credential lengths')
  header=out/'include/rear_factory_wifi.h'
  header.write_text('#pragma once\n#define REAR_FACTORY_SSID '+json.dumps(ssid)+'\n#define REAR_FACTORY_PASSWORD '+json.dumps(password)+'\n')
  header.chmod(0o600)
  main=out/'src/main.cpp';text=main.read_text()
  text='#include "rear_factory_wifi.h"\n'+text
  marker='  const bool savedConfigLoaded = iotWebConf.init();'
  if text.count(marker)!=1:raise ValueError('Factory provisioning insertion point changed')
  text=text.replace(marker,marker+'''
  // Factory-only seed. Normal OTA images omit this code and retain saved settings.
  Preferences factory;
  if (factory.begin("rear-factory",false)) {
    if (!factory.getBool("seeded2",false)) {
      snprintf(iotWebConf.getWifiSsidParameter()->valueBuffer,IOTWEBCONF_WORD_LEN,"%s",REAR_FACTORY_SSID);
      snprintf(iotWebConf.getWifiPasswordParameter()->valueBuffer,IOTWEBCONF_PASSWORD_LEN,"%s",REAR_FACTORY_PASSWORD);
      snprintf(iotWebConf.getApPasswordParameter()->valueBuffer,IOTWEBCONF_PASSWORD_LEN,"%s",OTA_PASSWORD);
      strcpy(iotWebConf.getApTimeoutParameter()->valueBuffer,"0");
      iotWebConf.saveConfig();
      factory.putBool("seeded2",true);
      factory.end();
      ESP.restart();
    }
    factory.end();
  }
''')
  main.write_text(text)

 shutil.copyfile(ROOT/'patch_bno_library.py',out/'patch_bno_library.py')
 shutil.copyfile(ROOT/'patch_lidar_library.py',out/'patch_lidar_library.py')
 shutil.copyfile(ROOT/'patch_websocket_library.py',out/'patch_websocket_library.py')
 shutil.copyfile(ROOT/'check_tcp_diagnostic_sdk.py',out/'check_tcp_diagnostic_sdk.py')
 if a.rover_gimbal:
  shutil.copyfile(ROOT/'check_panic_capture.py',out/'check_panic_capture.py')
 # Resolve the pinned dependency, then bind the rear-only safety fixes to exact bytes.
 subprocess.run(['pio','pkg','install','-d',str(out),'-e','esp32cam_s3_wroom_n16r8'],check=True)
 from patch_bno_library import apply as patch_bno_library
 patch_bno_library(out)
 from patch_lidar_library import apply as patch_lidar_library
 patch_lidar_library(out)
 from patch_websocket_library import apply as patch_websocket_library
 patch_websocket_library(out)
 from check_tcp_diagnostic_sdk import validate, framework_root
 validate(framework_root())
 print('Prepared rear variant:',out)
 if a.build:subprocess.run(['pio','run','-d',str(out),'-e','esp32cam_s3_wroom_n16r8'],check=True)
if __name__=='__main__':main()
