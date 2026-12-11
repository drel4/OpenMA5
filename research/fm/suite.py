"""Reproducible, one-parameter-at-a-time FM comparison corpus."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import wave
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
WORKER=Path(__file__).with_name('worker.py')
PY32=Path(r'C:\Users\Drel\AppData\Local\Programs\Python\Python310-32\python.exe')
YAMAHA=Path(r'I:\Workspaces\YamahaMA5EMUReverse\M5_EmuSmw5.dll')


def operator(**changes):
    o=dict(ar=15,dr=0,sr=0,rr=15,sl=0,tl=0,mul=1,detune=0,wave=0,feedback=0,sustain=1,ksr=0,ksl=0,am=0,vib=0,dam=0,dvb=0,xof=0)
    o.update(changes);return o


def base():
    return dict(patch=dict(algorithm=0,operators=[operator(tl=63),operator(),operator(tl=63),operator(tl=63)]),note=69,velocity=100,volume=100,gate=1,duration=2,preroll=.05,rate=48000)


def cases():
    result={'sine':base()}
    pure=base();pure['patch']['operators'][0]['ar']=0
    result['sine_pure']=pure
    for waveid in range(32):
        p=copy.deepcopy(pure);p['note']=36;p['patch']['operators'][1].update(wave=waveid,mul=0)
        result[f'wave_pure_{waveid:02}']=p
    for waveid in range(32):
        p=base();p['patch']['operators'][1]['wave']=waveid;result[f'wave_{waveid:02}']=p
    for algorithm in range(8):
        for active in range(2 if algorithm<2 else 4):
            p=base();p['patch']['algorithm']=algorithm
            p['patch']['operators']=[operator(tl=0 if i==active else 63,mul=i+1) for i in range(4)]
            result[f'algorithm_{algorithm}_solo_{active}']=p
    for field,values in [('mul',range(16)),('detune',range(8)),('tl',[0,4,8,16,24,32,40,48,56,63]),('ar',[0,1,3,5,7,9,11,13,14,15]),('rr',[0,1,3,5,7,9,11,13,14,15]),('sl',range(16)),('sr',[0,1,3,5,7,9,11,13,15]),('dr',[0,1,3,5,7,9,11,13,15])]:
        for value in values:
            p=base();o=p['patch']['operators'][1];o[field]=value
            if field=='sl':o['dr']=12
            if field=='sr':o['dr']=15;o['sl']=4
            if field=='dr':o['sl']=10
            if field in ('ar','dr','sr'):p.update(gate=3,duration=4)
            result[f'{field}_{value:02}']=p
    for feedback in range(8):
        p=base();p['patch']['operators'][1]['feedback']=feedback;result[f'feedback_{feedback}']=p
    for velocity in [1,16,32,48,64,80,96,112,127]:
        p=base();p['velocity']=velocity;result[f'velocity_{velocity:03}']=p
    for note in [36,48,60,72,84,96]:
        p=base();p['note']=note;result[f'note_{note}']=p
        for ksr in [0,1]:
            q=copy.deepcopy(p);q['patch']['operators'][1].update(ar=7,ksr=ksr);q.update(gate=3,duration=4)
            result[f'ksr_{ksr}_note_{note}']=q
        for ksl in range(4):
            q=copy.deepcopy(p);q['patch']['operators'][1]['ksl']=ksl;result[f'ksl_{ksl}_note_{note}']=q
    for mode in ['am','vib']:
        for depth in range(8):
            p=base();p.update(gate=3,duration=4)
            p['patch']['operators'][1].update({mode:1,'dam' if mode=='am' else 'dvb':depth})
            result[f'{mode}_{depth}']=p
    for waveid in range(32):
        p=base();p['note']=36;p['patch']['operators'][1].update(wave=waveid,mul=0)
        result[f'wave_low_{waveid:02}']=p
    for note in range(60,72):
        p=base();p['note']=note;result[f'chromatic_{note}']=p
    for feedback in range(8):
        p=base();p['patch']['operators'][0].update(tl=12,feedback=feedback)
        result[f'feedback_mod_{feedback}']=p
    for algorithm in range(8):
        p=base();p['patch']['algorithm']=algorithm
        p['patch']['operators']=[operator(tl=16,mul=i+1) for i in range(4)]
        result[f'algorithm_mix_{algorithm}']=p
    for mode in ['am','vib']:
        for depth in range(8):
            p=base();p.update(gate=3,duration=4)
            p['patch']['operators'][1].update({mode:1,'dam' if mode=='am' else 'dvb':depth})
            p['events']=[[0,176,1,127],[0,144,69,100],[3,128,69,0]]
            result[f'{mode}_enabled_{depth}']=p
    for egt in [0,1]:
        for sr in [0,5]:
            p=copy.deepcopy(pure);p['patch']['operators'][1].update(sustain=egt,sr=sr,rr=5)
            p.update(gate=1,duration=3);result[f'egt_{egt}_sr_{sr}']=p
    for xof in [0,1]:
        p=copy.deepcopy(pure);p['patch']['operators'][1].update(xof=xof,rr=7)
        result[f'xof_{xof}']=p
    for velocity in range(1,128):
        p=copy.deepcopy(pure);p['velocity']=velocity;p.update(gate=.3,duration=.4)
        result[f'level_velocity_{velocity:03}']=p
    for field,values in [('volume',[1,16,32,48,64,80,96,100,112,127]),('expression',[1,16,32,48,64,80,96,100,112,127]),('pan',[0,16,32,48,64,80,96,112,127])]:
        for value in values:
            p=copy.deepcopy(pure);p[field]=value;p.update(gate=.3,duration=.4)
            result[f'level_{field}_{value:03}']=p
    for note in [49,57,65,77]:
        for ksl in range(4):
            p=copy.deepcopy(pure);p['note']=note;p['patch']['operators'][1]['ksl']=ksl
            result[f'ksl_holdout_{ksl}_note_{note}']=p
    for mod in [0,1,16,32,48,64,80,96,112,127]:
        for enabled in [0,1]:
            p=copy.deepcopy(pure);p.update(gate=3,duration=4);p['patch']['operators'][1]['vib']=enabled
            p['events']=[[0,176,1,mod],[0,144,69,100],[3,128,69,0]]
            result[f'vib_cc_{mod:03}_flag_{enabled}']=p
    for lfo in range(4):
        for mode in ['am','vib']:
            p=copy.deepcopy(pure);p.update(gate=3,duration=4);p['patch']['lfo']=lfo
            p['patch']['operators'][1].update({mode:1,'dam' if mode=='am' else 'dvb':3})
            p['events']=[[0,176,1,127],[0,144,69,100],[3,128,69,0]]
            result[f'{mode}_lfo_{lfo}']=p
    for note in [48,84]:
        for velocity in [25,81,123]:
            for volume in [47,93]:
                p=copy.deepcopy(pure);p.update(note=note,velocity=velocity,volume=volume,gate=.3,duration=.4)
                result[f'level_holdout_n{note}_v{velocity}_vol{volume}']=p
    for note in [36,48,60,84,96]:
        for detune in range(8):
            p=copy.deepcopy(pure);p['note']=note;p['patch']['operators'][1]['detune']=detune
            result[f'detune_holdout_n{note}_d{detune}']=p
    for rate in [22050,32000,44100,48000]:
        p=copy.deepcopy(pure);p['rate']=rate;result[f'rate_holdout_{rate}']=p
    for block in [1,48,128,480]:
        p=copy.deepcopy(pure);p['block']=block;p['patch']['operators'][1].update(am=1,dam=3)
        p['events']=[[0,176,1,127],[0,144,69,100],[1,128,69,0]]
        result[f'block_holdout_{block}']=p
    for lfo in range(4):
        for mode in ['am','vib']:
            for cc in [None,0,127]:
                p=copy.deepcopy(pure);p['patch']['lfo']=lfo;p['patch']['operators'][1].update({mode:1,'dam' if mode=='am' else 'dvb':2})
                if cc is not None:p['events']=[[0,176,1,cc],[0,144,69,100],[1,128,69,0]]
                result[f'mod_default_l{lfo}_{mode}_cc{cc}']=p
    return result


def read_audio(path):
    with wave.open(str(path),'rb') as f:
        fs=f.getframerate();pcm=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').reshape(-1,2).astype(float)/32768
    return fs,pcm


def metrics(path,spec):
    fs,pcm=read_audio(path);x=pcm[:,0];pre=spec.get('preroll',.05)
    segment=x[round((pre+.15)*fs):round((pre+min(.8,spec['gate']-.05))*fs)]
    if len(segment)<8:segment=x
    spectrum=np.abs(np.fft.rfft((segment-segment.mean())*np.hanning(len(segment))))
    k=int(np.argmax(spectrum[1:])+1);freq=0
    if spectrum[k]>1e-9 and k<len(spectrum)-1:
        y=np.log(np.maximum(spectrum[k-1:k+2],1e-15));den=y[0]-2*y[1]+y[2]
        freq=(k+(.5*(y[0]-y[2])/den if den else 0))*fs/len(segment)
    windows=[]
    for t in np.arange(0,spec['duration'],.01):
        part=x[round((pre+t)*fs):round((pre+t+.01)*fs)];windows.append(float(np.sqrt(np.mean(part*part))) if len(part) else 0)
    rms=float(np.sqrt(np.mean(segment*segment)))
    peak=float(np.max(np.abs(x)))
    return dict(dominant_hz=freq,rms=rms,peak=peak,dc=float(segment.mean()),rms_10ms=windows)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=ROOT/'research'/'fm'/'runs'/'baseline')
    parser.add_argument('--select',default='sine');parser.add_argument('--engine',choices=['both','yamaha','openma5'],default='both')
    parser.add_argument('--core',type=Path,default=ROOT/'build'/'OpenMA5.dll');args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    allcases=cases()
    if 'bank' in args.select.split(','):
        from bank_cases import bank_cases
        allcases.update(bank_cases(r'I:\Workspaces\YamahaMA5EMUReverse\voice\DefMA5_16.vm5'))
    selected=allcases if 'all' in args.select.split(',') else {k:v for k,v in allcases.items() if any(k==term or k.startswith(term+'_' ) for term in args.select.split(','))}
    if not selected:raise SystemExit('No matching cases')
    engines=['yamaha','openma5'] if args.engine=='both' else [args.engine]
    manifest={'cases':list(selected),'dlls':{},'python32':str(PY32)}
    for engine in engines:
        dll=YAMAHA if engine=='yamaha' else args.core
        manifest['dlls'][engine]={'path':str(dll.resolve()),'sha256':hashlib.sha256(dll.read_bytes()).hexdigest()}
    if 'yamaha' in engines:
        hw=YAMAHA.with_name('M5_EmuHw.dll')
        manifest['dlls']['yamaha_hardware']={'path':str(hw),'sha256':hashlib.sha256(hw.read_bytes()).hexdigest()}
    manifest['harness_sha256']={str(p.name):hashlib.sha256(p.read_bytes()).hexdigest() for p in [WORKER,Path(__file__)]}
    manifestpath=args.out/'manifest.json'
    if manifestpath.exists():
        previous=json.loads(manifestpath.read_text())
        for engine in engines:
            if engine in previous.get('dlls',{}) and previous['dlls'][engine]['sha256']!=manifest['dlls'][engine]['sha256']:
                raise RuntimeError('Output belongs to a different DLL build; choose a NEW --out directory')
        if previous.get('harness_sha256') and previous['harness_sha256']!=manifest['harness_sha256']:
            raise RuntimeError('Harness changed; choose a NEW --out directory to preserve provenance')
    (args.out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    results={}
    for name,spec in selected.items():
        specpath=args.out/(name+'.json')
        if specpath.exists() and json.loads(specpath.read_text())!=spec:raise RuntimeError('Case definition changed: '+name)
        specpath.write_text(json.dumps(spec,indent=2)+'\n');results[name]={}
        for engine in engines:
            output=args.out/(name+'.'+engine+'.wav');dll=YAMAHA if engine=='yamaha' else args.core
            if not output.exists():
                proc=subprocess.run([str(PY32),str(WORKER),engine,str(dll),str(specpath),str(output)],capture_output=True,text=True,timeout=30)
                (args.out/(name+'.'+engine+'.log')).write_text(proc.stdout+proc.stderr)
                if proc.returncode:raise RuntimeError(f'{name}/{engine}: {proc.stdout} {proc.stderr}')
            results[name][engine]=metrics(output,spec)
            if engine=='yamaha' and name in ('sine','sine_pure') and results[name][engine]['rms']<.01:
                raise RuntimeError('Reference control is silent; this run is not valid FM evidence')
        print(name, {k:{m:round(v[m],5) for m in ['dominant_hz','rms','peak']} for k,v in results[name].items()},flush=True)
    (args.out/'metrics.json').write_text(json.dumps(results,indent=2)+'\n')


if __name__=='__main__':main()
