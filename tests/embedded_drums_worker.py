"""Isolated x86 checks: embedded drums need neither INI/assets nor Yamaha DLLs."""
import ctypes as c
import hashlib
from test_dll import core,bind,Handle,create,destroy,midi,render,setpatch,Patch,ShortP

cap=bind(core,'OMA5_GetCapabilities',[],c.c_uint);assert cap()&32
assert not c.windll.kernel32.GetModuleHandleW('M5_EmuHw.dll')
# test_dll also loads our historical-name adapter; it must be this build's
# module, never Yamaha's installed DLL with the same basename.
module=c.windll.kernel32.GetModuleHandleW('M5_EmuSmw5.dll')
if module:
    from pathlib import Path
    from test_dll import BUILD
    name=c.create_unicode_buffer(32768)
    assert c.windll.kernel32.GetModuleFileNameW(module,name,len(name))
    assert Path(name.value).resolve()==(BUILD/'M5_EmuSmw5.dll').resolve()
reset=bind(core,'OMA5_Reset',[Handle]);setwave=bind(core,'OMA5_SetWave',[Handle,c.c_int,ShortP,c.c_uint])
getstats=bind(core,'OMA5_GetStats',[Handle,c.c_void_p]);h=Handle();assert create(48000,c.byref(h))==0
notes=[31,33,35,36,38,40,41,42,43,44,45,46,47,48,49,50,51,52,55,57,59]
def hit(note,velocity=100,bank=125,program=0,off=False):
    reset(h);midi(h,185,0,bank);midi(h,201,program,0);midi(h,153,note,velocity)
    out=(c.c_short*96000)()
    if off:
        render(h,out,480);midi(h,137,note,0)
        render(h,c.cast(c.byref(out,480*4),ShortP),47520)
    else:render(h,out,48000)
    stats=(c.c_uint*3)(12,0,0);assert getstats(h,stats)==0 and stats[1]==0
    return bytes(out)
try:
    signatures=set()
    for note in notes:
        pcm=hit(note);x=(c.c_short*96000).from_buffer_copy(pcm)
        assert max(map(abs,x))>100, note
        signatures.add(hashlib.sha256(pcm).digest())
    assert len(signatures)==21
    kick=hit(35);assert hit(35,bank=0)==kick and hit(35,program=2)==kick and hit(35,program=10)==kick
    for program in [1,10,16,24,127]:assert hit(35,bank=0,program=program)==kick
    assert hit(35,off=True)==kick # native XOF ignores early key-off
    loud=(c.c_short*96000).from_buffer_copy(hit(38))
    soft=(c.c_short*96000).from_buffer_copy(hit(38,32))
    ratio=(sum(x*x for x in soft)/sum(x*x for x in loud))**.5
    assert .10<ratio<.13 # original quantized velocity response, not linear gain
    zero=(c.c_short*32)();assert setwave(h,0,zero,32)==0
    assert hit(35)==kick # RAM wave 0 cannot overwrite drum ROM wave 0
    reset(h);p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=10000;p.loop_start=p.loop_end=32
    p.op[0].ar=15;p.op[0].rr=15
    assert setpatch(h,125,0,0,35,c.byref(p))==0
    midi(h,185,0,125);midi(h,153,35,100);out=(c.c_short*4096)();render(h,out,2048)
    assert max(map(abs,out))==0 # explicit custom PCM overrides built-in kick
    reset(h);p.rom=1;p.wave_id=7
    assert setpatch(h,124,0,0,255,c.byref(p))==0
    midi(h,176,0,124);midi(h,144,60,100);render(h,out,2048)
    stats=(c.c_uint*3)(12,0,0);getstats(h,stats)
    assert stats[1]==1 and max(map(abs,out))==0 # no fabricated unknown ROM data
    assert not c.windll.kernel32.GetModuleHandleW('M5_EmuHw.dll')
finally:destroy(h)
