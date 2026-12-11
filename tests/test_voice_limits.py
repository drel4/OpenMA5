"""Public-API audio regressions for native-style caps and HPS slot reuse (x86)."""
import ctypes as c
import math
import unittest
from test_dll import core,Handle,Patch,bind,create,destroy,midi,render,setpatch,setwave
from test_integration import chunk,finish_mmf,hps_track,hvlq

limits=bind(core,'OMA5_SetVoiceLimits',[Handle,c.c_uint,c.c_uint])
reset=bind(core,'OMA5_Reset',[Handle])
bank=bind(core,'OMA5_SetBuiltinBank',[Handle,c.c_uint])
load=bind(core,'OMA5_LoadSongMemory',[Handle,c.c_char_p,c.c_uint])
start=bind(core,'OMA5_Start',[Handle])

class VoiceLimits(unittest.TestCase):
    def new(self):
        h=Handle();self.assertEqual(create(48000,c.byref(h)),0)
        self.addCleanup(destroy,h);return h

    def pull(self,h,n=4096):
        out=(c.c_short*(n*2))();self.assertEqual(render(h,out,n),0)
        return list(out)[::2]

    def patch(self,h,pcm=False,program=0,value=200):
        p=Patch();p.size=c.sizeof(p);p.type=int(pcm);p.drum_key=60;p.sample_rate=48000
        p.loop_end=8
        for op in p.op:
            op.ar=15;op.rr=0;op.multiple=1;op.flags=1;op.tl=48
        p.op[0].ar=0 if not pcm else 15;p.op[0].tl=0 if pcm else 63
        p.op[0].flags|=1<<15
        if pcm:
            p.wave_id=program
            samples=(c.c_short*8)(*([value]*8))
            self.assertEqual(setwave(h,program,samples,8),0)
        self.assertEqual(setpatch(h,124,0,program,255,c.byref(p)),0)
        midi(h,176,0,124);midi(h,192,program,0)
        return p

    def test_pcm_caps_and_reset_persistence(self):
        for cap in (6,7,8,16,32):
            h=self.new();self.assertEqual(limits(h,32,cap),0);reset(h)
            self.patch(h,True);midi(h,144,40,100)
            unit=sum(self.pull(h)[-256:])/256
            self.assertGreater(unit,0)
            for note in range(41,40+cap+4):midi(h,144,note,100)
            actual=sum(self.pull(h)[-256:])/256
            self.assertAlmostEqual(actual/unit,cap,delta=.15)

    def test_invalid_limits_are_transactional_and_bank_is_independent(self):
        h=self.new();self.assertEqual(limits(h,16,6),0)
        for fm,pcm in ((0,6),(64,16),(16,0),(32,9)):
            self.assertEqual(limits(h,fm,pcm),-1)
        self.assertEqual(bank(h,32),0)
        self.patch(h,True);midi(h,144,40,100);unit=sum(self.pull(h)[-256:])/256
        for note in range(41,50):midi(h,144,note,100)
        self.assertAlmostEqual((sum(self.pull(h)[-256:])/256)/unit,6,delta=.15)

    def fm_capture(self,cap,notes,algorithm=0):
        h=self.new();limits(h,cap,16);p=self.patch(h)
        p.algorithm=algorithm
        if algorithm==3:
            for op in p.op:op.ar=0
            p.op[3].ar=15;p.op[3].tl=48
        setpatch(h,124,0,0,255,c.byref(p))
        for note in notes:midi(h,144,note,100)
        return self.pull(h)

    def test_fm_caps_replace_oldest_for_both_operator_counts(self):
        for cap in (16,32):
            for algorithm in (0,3):
                # All notes start at the same frame: dropping the oldest before
                # rendering must sound like playing only the last cap notes.
                actual=self.fm_capture(cap,range(40,41+cap),algorithm)
                expected=self.fm_capture(cap,range(41,41+cap),algorithm)
                self.assertLessEqual(max(abs(a-b) for a,b in zip(actual,expected)),1)
                self.assertTrue(any(actual))

    def test_same_note_reuses_its_slot(self):
        self.assertEqual(self.fm_capture(16,[60,60]),self.fm_capture(16,[60]))

    def test_cross_bank_same_note_keys_off_previous_instrument(self):
        h=self.new();p=self.patch(h);p.op[1].rr=15
        setpatch(h,124,0,0,255,c.byref(p));self.patch(h,True,1,0)
        midi(h,192,0,0);midi(h,144,69,100)
        self.assertGreater(max(map(abs,self.pull(h))),10)
        midi(h,192,1,0);midi(h,144,69,100)
        self.assertLess(max(map(abs,self.pull(h,16000)[-2048:])),3)

    def test_percussion_group_release_is_channel_scoped(self):
        def capture(member,other=False):
            h=self.new();p=self.patch(h);p.op[1].rr=15;p.op[1].tl=24
            setpatch(h,125,0,0,42,c.byref(p));p.op[1].ar=0
            setpatch(h,125,0,0,member,c.byref(p))
            midi(h,176,0,125);midi(h,144,42,100);self.pull(h)
            ch=1 if other else 0;midi(h,176|ch,0,125);midi(h,144|ch,member,100)
            return max(map(abs,self.pull(h,16000)[-2048:]))
        self.assertLess(capture(46),3)
        self.assertGreater(capture(46,True),100)
        self.assertGreater(capture(43),100)

    def test_pcm_pressure_cannot_steal_fm(self):
        def capture(busy):
            h=self.new();limits(h,16,6);self.patch(h);self.patch(h,True,1,0)
            midi(h,192,0,0);midi(h,144,69,100)
            if busy:
                midi(h,192,1,0)
                for note in range(30,70):midi(h,144,note,100)
            return self.pull(h)
        self.assertEqual(capture(True),capture(False))

    def test_released_voice_precedes_oldest_held(self):
        def capture(overflow):
            h=self.new();limits(h,32,6);self.patch(h,True,0,200)
            self.patch(h,True,1,2000);midi(h,144,41,100);midi(h,128,41,0)
            midi(h,192,0,0)
            for note in range(42,47):midi(h,144,note,100)
            if overflow:midi(h,144,47,100)
            return sum(self.pull(h)[-256:])/256
        # Reclaim the released loud note, not one of the five held quiet notes.
        self.assertLess(capture(True),capture(False)*.6)

    def hps_capture(self,second=True,other_channel=False,overlap=False):
        seq=b'\0\0\x37\x64\0\0\x77\x64'
        seq+=hvlq(25)+b'\x29'+hvlq(250 if overlap else 50)
        if second:seq+=hvlq(100)+bytes([0x6c if other_channel else 0x2c])+hvlq(150)
        seq+=hvlq(400)+b'\xff\0\0\0\0\0'
        data=finish_mmf(hps_track(seq,False));h=self.new()
        self.assertEqual(load(h,data,len(data)),0);self.assertEqual(start(h),0)
        p=self.patch(h);p.op[1].tl=24;p.op[1].rr=0
        setpatch(h,124,0,0,255,c.byref(p))
        return self.pull(h,48000)

    @staticmethod
    def amplitude(x,hz):
        return abs(sum(v*complex(math.cos(i*2*math.pi*hz/48000),math.sin(i*2*math.pi*hz/48000)) for i,v in enumerate(x)))/len(x)

    def test_hps_next_note_replaces_release_but_other_channel_does_not(self):
        first=self.hps_capture(False)[30000:42000]
        same=self.hps_capture()[30000:42000]
        other=self.hps_capture(other_channel=True)[30000:42000]
        hz=439.453125
        self.assertGreater(self.amplitude(first,hz),10)
        self.assertLess(self.amplitude(same,hz),self.amplitude(first,hz)*.08)
        self.assertGreater(self.amplitude(other,hz),self.amplitude(first,hz)*.8)

    def test_hps_old_gate_cannot_release_replacement(self):
        # Old gate at .3 s must not release the replacement, gated to 1.1 s.
        seq=b'\0\0\x37\x64'+hvlq(25)+b'\x29'+hvlq(50)+hvlq(25)+b'\x2c'+hvlq(225)+hvlq(400)+b'\xff\0\0\0\0\0'
        data=finish_mmf(hps_track(seq,False));h=self.new();load(h,data,len(data));start(h)
        p=self.patch(h);p.op[1].rr=15
        setpatch(h,124,0,0,255,c.byref(p))
        self.assertGreater(max(map(abs,self.pull(h,48000)[24000:42000])),10)

    def test_hps_overlapping_gate_updates_do_not_restart_attack(self):
        def capture(repeat):
            seq=b'\0\0\x37\x64'+hvlq(25)+b'\x29'+hvlq(250)
            if repeat:seq+=hvlq(25)+b'\x29'+hvlq(250)
            seq+=hvlq(400)+b'\xff\0\0\0\0\0'
            data=finish_mmf(hps_track(seq,False));h=self.new();load(h,data,len(data));start(h)
            p=self.patch(h);p.op[1].ar=2
            setpatch(h,124,0,0,255,c.byref(p))
            return self.pull(h,36000)
        self.assertEqual(capture(True),capture(False))

    def test_hps_mid_gate_shorter_pcm_patch_stays_in_bounds(self):
        seq=b'\0\0\x37\x64'+hvlq(25)+b'\x29'+hvlq(250)+hvlq(25)+b'\x29'+hvlq(250)+hvlq(400)+b'\xff\0\0\0\0\0'
        data=finish_mmf(hps_track(seq,False));h=self.new();load(h,data,len(data));start(h)
        p=self.patch(h,True);p.loop_end=63
        long_wave=(c.c_short*63)(*([200]*63));setwave(h,0,long_wave,63)
        setpatch(h,124,0,0,255,c.byref(p));self.pull(h,7200)
        short_wave=(c.c_short*8)(*([0]*8));setwave(h,1,short_wave,8)
        p.wave_id=1;p.loop_end=8;setpatch(h,124,0,0,255,c.byref(p))
        # The next same-channel HPS note switches to the shorter definition.
        self.assertLess(max(map(abs,self.pull(h,24000)[-2048:])),3)

if __name__=='__main__':unittest.main(verbosity=2)
