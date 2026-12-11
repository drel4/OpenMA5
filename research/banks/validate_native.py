"""Repeatable bank-parser check in a private, hidden instance of the real ATS."""
import hashlib
import json
from pathlib import Path
import subprocess
import time
from probe_native_bank import probe

ROOT=Path(__file__).resolve().parents[2]
EXE=Path(r'C:\Program Files (x86)\YAMAHA\MA5_AT\ATS-MA5-SMAF\MA5_ATS.exe')
si=subprocess.STARTUPINFO();si.dwFlags=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=0
p=subprocess.Popen([str(EXE)],cwd=EXE.parent,startupinfo=si)
try:
    time.sleep(2)
    if p.poll() is not None:raise RuntimeError('Private ATS did not start')
    report={'ats_sha256':hashlib.sha256(EXE.read_bytes()).hexdigest(),'files':{}}
    metadata=json.loads((ROOT/'package/MT6250-FM/bank-report.json').read_text())
    for name,info in metadata['files'].items():
        path=ROOT/'package/MT6250-FM'/name
        result=probe(p.pid,path)
        if path.suffix=='.vm3':assert result['valid_headers']==info['records'] and not result['bad']
        else:assert result==dict(container=1,voices=1,waves=1,voice_count=info['records'],wave_count=1)
        report['files'][path.name]={'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'native':result}
        print(name,result,flush=True)
    time.sleep(.2)
    if p.poll() is not None:raise RuntimeError('Private ATS exited unexpectedly')
    (ROOT/'research/banks/native-validation.json').write_text(json.dumps(report,indent=2)+'\n')
finally:
    if p.poll() is None:p.terminate();p.wait(timeout=5)
