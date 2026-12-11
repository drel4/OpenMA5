"""Compare exact score/channel stems with the user's unchanged MA reference."""
import argparse
import array
import ctypes as c
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import wave

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tests'))
sys.path.insert(0,str(ROOT/'research/pcm'))
from test_dll import bind,core,Handle,create,destroy,render
from test_integration import chunk,finish_mmf
from inspect_corpus import chunks,vlq

def stem(data,channel):
    body=b''
    for tag,a,z in chunks(data,8,len(data)-2):
        if tag[:3]!=b'MTR':body+=chunk(tag,data[a:z]);continue
        assert data[a]==2,'Requires uncompressed Mobile score'
        track=data[a:a+20]
        for sub,start,end in chunks(data,a+20,z):
            if sub==b'MspI':continue
            if sub!=b'Mtsq':track+=chunk(sub,data[start:end]);continue
            pos=start;seq=b''
            while pos<end:
                begin=pos;_,pos=vlq(data,pos);delta=data[begin:pos];status=data[pos];pos+=1;kind=status&240
                if kind in (128,144):pos+=2 if kind==144 else 1;_,pos=vlq(data,pos)
                elif kind in (160,176,224):pos+=2
                elif kind in (192,208):pos+=1
                elif status==240:n,pos=vlq(data,pos);pos+=n
                elif status==255:
                    meta=data[pos];pos+=1
                    if meta==47:pos+=1
                    else:assert meta==0
                else:raise ValueError(status)
                seq+=delta+b'\xff\0' if kind in (128,144) and channel is not None and status&15!=channel else data[begin:pos]
            track+=chunk(sub,seq)
        body+=chunk(tag,track)
    return finish_mmf(body)

def metrics(path):
    with wave.open(str(path)) as f:
        rate=f.getframerate();pcm=array.array('h',f.readframes(f.getnframes()))
    onset=next((i//2 for i,v in enumerate(pcm) if abs(v)>8),0)
    result={'onset':onset/rate,'peak':max(map(abs,pcm))}
    for seconds in (.08,1,6):
        x=pcm[onset*2:(onset+round(seconds*rate))*2]
        result['rms_'+str(seconds)]=math.sqrt(sum(v*v for v in x)/max(1,len(x)))
    return result

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);ap.add_argument('--reference-only',action='store_true');args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    source=Path(r'G:\jp.co.ymm.android.ringtone\Leningrad_1.mmf');data=source.read_bytes()
    load=bind(core,'OMA5_LoadSong',[Handle,c.c_char_p]);start=bind(core,'OMA5_Start',[Handle])
    report={'source_sha256':hashlib.sha256(data).hexdigest(),'core_sha256':hashlib.sha256(Path(core._name).read_bytes()).hexdigest(),'stems':{}}
    for channel in (None,0,2,3,6,9):
        name='mix' if channel is None else 'ch%d'%channel
        score=args.out/(name+'.mmf');score.write_bytes(stem(data,channel));record={}
        native=args.out/(name+'-yamaha.wav')
        if not native.exists():
            p=subprocess.run([r'I:\Workspaces\mmfrender\Release\mmfrender.exe',str(score.resolve()),str(native.resolve()),'--seconds','12'],capture_output=True,timeout=30)
            (args.out/(name+'-native.log')).write_bytes(p.stdout+p.stderr)
            assert p.returncode==0,(name,p.stdout,p.stderr)
        record['yamaha']=metrics(native)
        if not args.reference_only:
            h=Handle();assert create(48000,c.byref(h))==0
            try:
                assert load(h,str(score.resolve()).encode())==0;assert start(h)==0
                out=args.out/(name+'-openma5.wav')
                with wave.open(str(out),'wb') as f:
                    f.setparams((2,2,48000,0,'NONE','not compressed'));pcm=(c.c_short*1920)()
                    for _ in range(600):assert render(h,pcm,960)==0;f.writeframes(bytes(pcm))
            finally:destroy(h)
            record['openma5']=metrics(out)
            record['difference_db']={key:20*math.log10(max(1e-12,record['openma5'][key])/max(1e-12,value)) for key,value in record['yamaha'].items() if key.startswith('rms')}
        report['stems'][name]=record;print(name,record,flush=True)
        (args.out/'report.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':main()
