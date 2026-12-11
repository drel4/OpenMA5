"""Small adb UI helper, restricted to this task's local KitKat emulator."""
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
OUT=Path(__file__).resolve().parents[2]/'build/android/kitkat'
SERIAL='127.0.0.1:5581'
def adb(*args):
 p=subprocess.run(['adb','-s',SERIAL,*args],capture_output=True,check=True)
 return p.stdout.replace(b'\r\r\n',b'\n')
def dump(name):
 adb('shell','uiautomator','dump','/data/local/tmp/openma5-ui.xml')
 data=adb('shell','cat','/data/local/tmp/openma5-ui.xml')
 (OUT/(name+'.xml')).write_bytes(data)
 root=ET.fromstring(data)
 for n in root.iter('node'):
  if n.attrib.get('text') or n.attrib.get('content-desc'):print(json.dumps({k:n.attrib.get(k,'') for k in ('text','content-desc','bounds')}))
 return root
if __name__=='__main__':
 assert adb('shell','getprop','ro.kernel.qemu').strip()==b'1','Not the test emulator'
 mode=sys.argv[1]
 if mode=='dump':dump(sys.argv[2])
 elif mode=='tap':
  root=dump('before-tap');text=sys.argv[2]
  node=next(n for n in root.iter('node') if n.attrib.get('text')==text or text in n.attrib.get('content-desc',''))
  a,b,x,y=map(int,re.findall(r'\d+',node.attrib['bounds']));adb('shell','input','tap',str((a+x)//2),str((b+y)//2))
 elif mode=='xy':adb('shell','input','tap',sys.argv[2],sys.argv[3])
 elif mode=='shot':
  adb('shell','screencap','-p','/data/local/tmp/openma5.png');adb('pull','/data/local/tmp/openma5.png',str(OUT/(sys.argv[2]+'.png')))
 else:raise ValueError(mode)
