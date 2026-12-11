"""Check every generated bank's sampled drums at its intended MIDI addresses."""
import ctypes as c
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tests'))
from test_dll import bind,core,create,destroy,Handle,loadbank,midi,render

ROOT=Path(__file__).resolve().parents[2]
reset=bind(core,'OMA5_Reset',[Handle])
class Stats(c.Structure):
    _fields_=[('size',c.c_uint),('missing',c.c_uint),('unsupported',c.c_uint)]
stats=bind(core,'OMA5_GetStats',[Handle,c.POINTER(Stats)])

report={}
reference=None
metadata=json.loads((ROOT/'package/MT6250-FM/bank-report.json').read_text())
for name,info in metadata['files'].items():
    h=Handle();assert create(48000,c.byref(h))==0
    try:
        path=ROOT/'package/MT6250-FM'/name
        assert loadbank(h,str(path).encode())==0
        checks=0
        programs=(3,) if info['layout']=='ats' else (0,1,10)
        for program in programs:
            for key in range(35,83):
                assert reset(h)==0
                midi(h,0xb9,0,125);midi(h,0xc9,program,0);midi(h,0x99,key,127)
                out=(c.c_short*(4096*2))();assert render(h,out,4096)==0
                audio=bytes(out);assert any(audio)
                if reference is None:reference=audio
                assert audio==reference,(name,program,key)
                checks+=1
        s=Stats();s.size=c.sizeof(s);assert stats(h,c.byref(s))==0 and s.missing==0
        report[name]=dict(layout=info['layout'],keys=48,kits=list(programs),matching_renders=checks,missing_pcm=s.missing,
                         bank_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    finally:destroy(h)
(ROOT/'research/banks/drum-validation.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
