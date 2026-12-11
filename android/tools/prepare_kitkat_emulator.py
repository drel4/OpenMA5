"""Prepare an isolated, headless official Android 4.4 ARM test image."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

sdk=Path(r'E:\CodexDeps\openma5-android-sdk')
cache=sdk/'downloads';cache.mkdir(exist_ok=True)
def fetch(url,name,checksum=None):
 p=cache/name
 if not p.exists():
  print('Downloading',name,flush=True)
  with urllib.request.urlopen(url,timeout=120) as r,p.open('wb') as f:shutil.copyfileobj(r,f,1048576)
 if checksum:
  h=hashlib.sha1()
  with p.open('rb') as f:
   for b in iter(lambda:f.read(1048576),b''):h.update(b)
  assert h.hexdigest()==checksum
 return p
if not (sdk/'tools/emulator.exe').exists():
 p=fetch('https://dl.google.com/android/repository/tools_r25.2.5-windows.zip','tools_r25.2.5-windows.zip')
 with zipfile.ZipFile(p) as z:z.extractall(sdk)
image=sdk/'system-images/android-19/default/armeabi-v7a'
if not (image/'system.img').exists():
 base='https://dl.google.com/android/repository/sys-img/android/'
 with urllib.request.urlopen(base+'sys-img2-1.xml',timeout=60) as r:root=ET.fromstring(r.read())
 package=next(p for p in root.findall('remotePackage') if p.attrib.get('path')=='system-images;android-19;default;armeabi-v7a')
 complete=package.find('./archives/archive/complete');url=complete.findtext('url')
 p=fetch(base+url,url,complete.findtext('checksum'))
 image.parent.mkdir(parents=True,exist_ok=True)
 with zipfile.ZipFile(p) as z:z.extractall(image.parent)
avd=sdk/'avd';home=avd/'openma5-kitkat.avd';home.mkdir(parents=True,exist_ok=True)
(avd/'openma5-kitkat.ini').write_text('avd.ini.encoding=UTF-8\npath='+str(home)+'\ntarget=android-19\n')
(home/'config.ini').write_text('''avd.ini.encoding=UTF-8
AvdId=openma5-kitkat
abi.type=armeabi-v7a
tag.id=default
target=android-19
hw.cpu.arch=arm
hw.cpu.model=cortex-a8
hw.cpu.ncore=1
hw.ramSize=512
vm.heapSize=64
hw.keyboard=yes
hw.gpu.enabled=no
hw.lcd.width=480
hw.lcd.height=800
hw.lcd.density=240
hw.audioInput=no
hw.audioOutput=yes
hw.sdCard=yes
disk.dataPartition.size=256M
image.sysdir.1=system-images/android-19/default/armeabi-v7a/
''')
if not (home/'sdcard.img').exists():subprocess.run([str(sdk/'tools/mksdcard.exe'),'64M',str(home/'sdcard.img')],check=True)
with (home/'config.ini').open('a') as f:f.write('sdcard.path='+str(home/'sdcard.img')+'\n')
env=os.environ.copy();env['ANDROID_SDK_ROOT']=str(sdk);env['ANDROID_AVD_HOME']=str(avd)
out=Path(__file__).resolve().parents[2]/'build/android/kitkat';out.mkdir(exist_ok=True)
cmd=[str(sdk/'tools/emulator.exe'),'-avd','openma5-kitkat','-port','5580','-skin','480x800','-no-window','-no-audio','-no-boot-anim','-gpu','off','-no-snapshot','-memory','512']
with (out/'emulator.log').open('wb') as log:
 p=subprocess.Popen(cmd,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
(out/'process.json').write_text(json.dumps({'pid':p.pid,'serial':'emulator-5580','command':cmd},indent=2)+'\n')
print('Started headless KitKat emulator:',p.pid,flush=True)
