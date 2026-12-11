"""Build actual VS2010 Debug/Release and capture voice-limit/regression results."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/(sys.argv[1] if len(sys.argv)>1 else 'research/voices/validation');OUT.mkdir(parents=True,exist_ok=True)
MSBUILD=r'C:\Windows\Microsoft.NET\Framework\v4.0.30319\MSBuild.exe'
PY32=r'C:\Users\Drel\AppData\Local\Programs\Python\Python310-32\python.exe'
def validate(config):
 env=os.environ.copy();env['OPENMA5_TEST_BUILD']=str(ROOT/'build'/config)
 commands=[('build',[MSBUILD,'OpenMA5.sln','/p:Configuration='+config,'/p:Platform=Win32','/verbosity:minimal','/nologo']),
           ('limits',[PY32,'tests/test_voice_limits.py']),('loop-state',[PY32,'tests/test_loop_state.py']),
           ('bank-waves',[PY32,'tests/test_bank_waves.py']),
           ('volume-profile',[PY32,'tests/test_volume_profile.py']),
           ('convert',[sys.executable,'tests/test_convert.py']),
           ('dll',[PY32,'tests/test_dll.py']),('integration',[sys.executable,'tests/test_integration.py'])]
 records=[]
 for name,cmd in commands:
  p=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,text=True,timeout=180)
  log=OUT/(config+'-'+name+'.log');log.write_text(p.stdout+p.stderr)
  records.append({'stage':name,'exit_code':p.returncode,'log':str(log.relative_to(ROOT))})
  print(config,name,p.returncode,flush=True)
  if p.returncode:raise RuntimeError(str(log))
 return config,records
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
 records=dict(pool.map(validate,['Debug','Release']))
for name in ('OpenMA5.dll','OpenMA5.lib','M5_EmuSmw5.dll','M5_EmuSmw5.lib','openma5.exe','OpenMA5Player.exe'):
 shutil.copy2(ROOT/'build/Release'/name,ROOT/'build'/name)
records['sha256']={name:hashlib.sha256((ROOT/'build'/name).read_bytes()).hexdigest() for name in ('OpenMA5.dll','M5_EmuSmw5.dll','openma5.exe','OpenMA5Player.exe')}
(OUT/'results.json').write_text(json.dumps(records,indent=2)+'\n')
