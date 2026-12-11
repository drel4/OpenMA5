"""Isolated 32-bit renderer. Original Yamaha or OpenMA5; no binary patching.

Run via suite.py. A worker owns one DLL instance and never opens an audio device.
"""
import argparse
import ctypes as c
import json
import os
from pathlib import Path
import wave


def expanded(patch):
    count=2 if patch['algorithm']<2 else 4
    data=bytearray(32 if count==2 else 48)
    data[:11]=bytes([240,67,121,7,127,1,124,0,0,0,0])
    data[12]=60
    data[13]=patch.get('octave',0)&3
    data[11]|=(patch.get('lfo',0)&2)<<3
    data[14]=(patch.get('lfo',0)&1)<<6 | patch['algorithm']
    for i,o in enumerate(patch['operators'][:count]):
        b=11+i*8
        # Shared high-bit bytes carry fields for BOTH adjacent operators. OR,
        # do not overwrite: this fixes a defect in the older local voice loader.
        data[b]|=((o['sr']&8))|((o['rr']&8)>>1)|((o['ar']&8)>>2)|((o['tl']&32)>>5)
        data[b+4]=(o['sr']&7)<<4 | o.get('xof',0)<<3 | o['sustain']<<1 | o.get('ksr',0)
        data[b+5]=(o['rr']&7)<<4 | o['dr']
        data[b+6]=(o['ar']&7)<<4 | o['sl']
        data[b+7]=(o['tl']&31)<<2 | o.get('ksl',0)
        data[b+8]|=((o['mul']&8)<<2)|((o['wave']&16))
        data[b+9]=o.get('dam',0)<<5 | o.get('am',0)<<4 | o.get('dvb',0)<<1 | o.get('vib',0)
        data[b+10]=(o['mul']&7)<<4 | o['detune']
        data[b+11]=(o['wave']&15)<<3 | o['feedback']
    data[-1]=247
    return bytes(data)


class Operator(c.Structure):
    _fields_=[(n,c.c_int) for n in ('ar','dr','sr','rr','sl','tl','multiple','detune','waveform','feedback')]+[('flags',c.c_uint)]


class Patch(c.Structure):
    _fields_=[('size',c.c_uint)]+[(n,c.c_int) for n in ('type','algorithm','drum_key','sample_rate','loop_start','loop_end','wave_id')]+[('rom',c.c_uint),('op',Operator*4)]


def bind(dll,name,args,result=c.c_int):
    f=getattr(dll,name);f.argtypes=args;f.restype=result;return f


def render(args):
    if c.sizeof(c.c_void_p)!=4:
        raise RuntimeError('Worker requires 32-bit Python')
    spec=json.loads(args.spec.read_text())
    dll_path=args.dll.resolve()
    directory=os.add_dll_directory(str(dll_path.parent))
    c.windll.kernel32.SetDllDirectoryW(str(dll_path.parent))
    dll=c.CDLL(str(dll_path))
    fs=spec.get('rate',48000);patch=spec['patch']
    if args.engine=='yamaha':
        init=bind(dll,'MaSound_EmuInitialize',[c.c_uint,c.c_uint,c.c_void_p])
        # The third argument's LOW BYTE selects rendering mode in this build.
        # NULL selects manual pull rendering. The older host's pointer ending
        # in 0x81 selects an automatic audio worker, invalidating pull captures.
        assert init(fs,0,None)==0,'Yamaha init failed'
        control=bind(dll,'MaSound_DeviceControl',[c.c_int]*4)
        for cmd,a in [(5,2),(6,0),(8,2),(9,0)]:
            assert control(cmd,a,0,0)==0,('DeviceControl',cmd)
        send=bind(dll,'SetMidiMsg',[c.c_char_p,c.c_uint])
        reset=bytes([240,67,121,7,127,127,247]);assert send(reset,len(reset))==0
        voice=expanded(patch);assert send(voice,len(voice))==0,'Voice rejected'
        generate=bind(dll,'MaSound_Generate',[c.POINTER(c.c_short),c.POINTER(c.c_short),c.c_uint],None)
        def midi(status,a,b=0):
            n=2 if status&240 in (192,208) else 3
            data=bytes([status,a,b])[:n];assert send(data,n)==0,('MIDI rejected',list(data))
        def block(n):
            l=(c.c_short*n)();r=(c.c_short*n)();generate(l,r,n)
            out=(c.c_short*(n*2))()
            out[::2]=l;out[1::2]=r
            return bytes(out)
    else:
        create=bind(dll,'OMA5_Create',[c.c_uint,c.POINTER(c.c_void_p)])
        handle=c.c_void_p();assert create(fs,c.byref(handle))==0
        p=Patch();p.size=c.sizeof(p);p.algorithm=patch['algorithm'];p.drum_key=60;p.sample_rate=16000
        for target,source in zip(p.op,patch['operators']):
            for dst,src in [('ar','ar'),('dr','dr'),('sr','sr'),('rr','rr'),('sl','sl'),('tl','tl'),('multiple','mul'),('detune','detune'),('waveform','wave'),('feedback','feedback')]:
                setattr(target,dst,source[src])
            target.flags=source['sustain'] | source.get('am',0)<<1 | source.get('vib',0)<<2
            target.flags|=source.get('ksr',0)<<3 | source.get('ksl',0)<<4 | source.get('dam',0)<<6 | source.get('dvb',0)<<9 | source.get('xof',0)<<12
        p.op[0].flags|=patch.get('lfo',0)<<13
        p.op[0].flags|=patch.get('octave',0)<<15
        setpatch=bind(dll,'OMA5_SetPatch',[c.c_void_p,c.c_int,c.c_int,c.c_int,c.c_int,c.POINTER(Patch)])
        assert setpatch(handle,124,0,0,255,c.byref(p))==0
        send=bind(dll,'OMA5_SendMidi',[c.c_void_p,c.c_uint,c.c_uint,c.c_uint])
        def midi(status,a,b=0):
            assert send(handle,status,a,b)==0
        generate=bind(dll,'OMA5_Render',[c.c_void_p,c.POINTER(c.c_short),c.c_uint])
        def block(n):
            out=(c.c_short*(n*2))();assert generate(handle,out,n)==0;return bytes(out)
    # Render a pre-roll BEFORE messages: identifies host startup/DC transients.
    chunks=[block(round(spec.get('preroll',.05)*fs))]
    midi(176,0,124);midi(176,32,0);midi(192,0)
    midi(176,7,spec.get('volume',100));midi(176,11,spec.get('expression',127));midi(176,10,spec.get('pan',64))
    events=spec.get('events',[[0,144,spec.get('note',69),spec.get('velocity',100)],[spec.get('gate',1),128,spec.get('note',69),0]])
    events=sorted(events,key=lambda e:e[0]);frame=0
    for event in events+[[spec.get('duration',2),None,0,0]]:
        target=round(event[0]*fs)
        while frame<target:
            n=min(spec.get('block',256),target-frame);chunks.append(block(n));frame+=n
        if event[1] is not None:midi(*event[1:])
    with wave.open(str(args.output),'wb') as out:
        out.setparams((2,2,fs,0,'NONE','not compressed'));out.writeframes(b''.join(chunks))
    print(json.dumps({'engine':args.engine,'frames':sum(map(len,chunks))//4,'voice_hex':expanded(patch).hex() if args.engine=='yamaha' else None}),flush=True)
    # Old DLL teardown can hang during process shutdown. All output is closed;
    # end this isolated worker without changing the DLL or its process memory.
    if args.engine=='yamaha':
        c.windll.kernel32.TerminateProcess(c.windll.kernel32.GetCurrentProcess(),0)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('engine',choices=['yamaha','openma5'])
    parser.add_argument('dll',type=Path)
    parser.add_argument('spec',type=Path)
    parser.add_argument('output',type=Path)
    render(parser.parse_args())
