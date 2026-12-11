"""Factory-voice level profiles, independently measured against Yamaha MA3/5."""
import array
import ctypes as c
import math
import unittest
from test_dll import bind,core,create,destroy,Handle,sysex,midi
from test_integration import chunk,vlq,finish_mmf

load=bind(core,'OMA5_LoadSongMemory',[Handle,c.c_char_p,c.c_uint])
start=bind(core,'OMA5_Start',[Handle])
render=bind(core,'OMA5_Render',[Handle,c.POINTER(c.c_short),c.c_uint])


def score(version=6,pcm=False,velocity=100,volume=64,expression=96,master=100,held_master=None):
    reset=bytes([67,121,version,127,127,247])
    setup=b'\xf0'+vlq(len(reset))+reset
    messages=[(0,b'\xf0\x07'+bytes([67,121,version,127,0,master,247])),
              (0,bytes([176,0,125 if pcm else 124])),(0,b'\xb0\x20\0'),(0,b'\xc0\0'),
              (0,bytes([176,7,volume])),(0,bytes([176,11,expression])),
              (25,bytes([144,35 if pcm else 60,velocity])+vlq(200))]
    if held_master is not None:messages.append((100,b'\xf0\x07'+bytes([67,121,version,127,0,held_master,247])))
    seq=b'';previous=0
    for tick,msg in messages:seq+=vlq(tick-previous)+msg;previous=tick
    seq+=vlq(250-previous)+b'\xff\x2f\0'
    tr=bytes([2,0,2,2])+bytes(16)+chunk(b'Mtsu',setup)+chunk(b'Mtsq',seq)
    return finish_mmf(chunk(b'CNTI',bytes([0,50 if version==6 else 52,1,248,0]))+
        (chunk(b'OPDA',chunk(b'Pro\x05',bytes(8)+bytes([0,0,0,250]))) if version==7 else b'')+
        chunk(b'MTR'+bytes([5 if version==6 else 6]),tr))


def rms(pcm,begin=.12,end=.18):
    x=pcm[round(begin*48000)*2:round(end*48000)*2]
    return math.sqrt(sum(v*v for v in x)/max(1,len(x)))


def capture(data):
    h=Handle();assert create(48000,c.byref(h))==0
    try:
        assert load(h,data,len(data))==0;assert start(h)==0
        pcm=array.array('h');out=(c.c_short*1920)()
        for _ in range(50):
            assert render(h,out,960)==0;pcm.frombytes(bytes(out))
        return pcm
    finally:destroy(h)


class VolumeProfile(unittest.TestCase):
    def test_ma3_factory_fm_and_pcm_use_legacy_velocity(self):
        # Native legacy-voice calibration gives ~0.562 at 64 vs 127. Factory
        # voices must take that same profile, as the Leningrad stems confirm.
        # The previous accidental modern path gave ~0.282 in an MA3 score.
        for pcm in (False,True):
            ratio=rms(capture(score(pcm=pcm,velocity=64)))/rms(capture(score(pcm=pcm,velocity=127)))
            self.assertAlmostEqual(ratio,.562,delta=.012)

    def test_ma5_factory_velocity_stays_modern(self):
        for pcm in (False,True):
            ratio=rms(capture(score(version=7,pcm=pcm,velocity=64)))/rms(capture(score(version=7,pcm=pcm,velocity=127)))
            self.assertAlmostEqual(ratio,10**(-22/40),delta=.012)

    def test_ma3_factory_master_is_latched_but_ma5_is_live(self):
        for version in (6,7):
            base=capture(score(version=version,velocity=100))
            change=capture(score(version=version,velocity=100,held_master=64))
            self.assertAlmostEqual(rms(change)/rms(base),1,delta=.002)
            ratio=rms(change,.5,.58)/rms(base,.5,.58)
            if version==6:self.assertAlmostEqual(ratio,1,delta=.003)
            else:self.assertLess(ratio,.8)

    def test_explicit_decoded_user_patch_retains_modern_response(self):
        # A decoded VM/live-API definition is not implicitly a legacy voice.
        from test_dll import Patch,setpatch
        h=Handle();assert create(48000,c.byref(h))==0
        try:
            assert sysex(h,b'\x43\x79\x06\x7f\x7f\xf7',6)==0
            p=Patch();p.size=c.sizeof(p);p.algorithm=0;p.drum_key=60;p.sample_rate=16000
            for o in p.op:o.ar=15;o.rr=15;o.multiple=1;o.flags=1
            p.op[0].tl=63
            assert setpatch(h,124,0,0,255,c.byref(p))==0
            midi(h,176,0,124)
            energies=[]
            for velocity in (64,127):
                midi(h,176,120,0);midi(h,144,60,velocity)
                out=(c.c_short*9600)();assert render(h,out,4800)==0
                energies.append(rms(array.array('h',out),.02,.08))
            self.assertAlmostEqual(energies[0]/energies[1],10**(-22/40),delta=.012)
        finally:destroy(h)


if __name__=='__main__':unittest.main()
