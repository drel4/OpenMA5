"""Embedded WVM3/WVM5 samples: audio equivalence, reloads and transactions."""
import ctypes as c
from pathlib import Path
import math
import struct
import sys
import tempfile
import unittest

from test_dll import Handle, Patch, core, bind, create, destroy, midi, render, setpatch, setwave, loadbank
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from build_mt6250_bank import serialize, encode_adpcm, pack_pcm

reset = bind(core,'OMA5_Reset',[Handle])


class BankWaves(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.encoded,self.pcm = encode_adpcm([round(8000*math.sin(i*.21)) for i in range(128)]+[0]*32)
        self.params = pack_pcm(16000,len(self.pcm),0,7)

    def handle(self):
        h = Handle(); self.assertEqual(create(24000,c.byref(h)),0)
        self.addCleanup(destroy,h);return h

    def load(self,h,data):
        path = Path(self.tmp.name)/'test.vm5';path.write_bytes(data)
        return loadbank(h,str(path).encode())

    def audio(self,h,frames=1024):
        reset(h);midi(h,0xb0,0,124);midi(h,0xc0,0,0);midi(h,0x90,60,127)
        out = (c.c_short*(frames*2))();self.assertEqual(render(h,out,frames),0)
        return bytes(out)

    def bank(self,vm3=False,sample=None):
        return serialize([('Test',124,0,0,0,1,self.params)],self.encoded if sample is None else sample,vm3)

    def test_embedded_adpcm_equals_public_wave_api_for_both_formats(self):
        reference = self.handle();p = Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=16000
        p.loop_start=p.loop_end=len(self.pcm);p.op[0].ar=15;p.op[0].rr=7;p.op[0].flags=1
        samples = (c.c_short*len(self.pcm))(*self.pcm)
        self.assertEqual(setwave(reference,0,samples,len(samples)),0)
        self.assertEqual(setpatch(reference,124,0,0,255,c.byref(p)),0)
        expected = self.audio(reference);self.assertTrue(any(expected))
        for vm3 in (True,False):
            h=self.handle();self.assertEqual(self.load(h,self.bank(vm3)),0)
            self.assertEqual(self.audio(h),expected)

    def test_reloading_sample_invalidates_decoded_wave_cache(self):
        h=self.handle();self.assertEqual(self.load(h,self.bank()),0);before=self.audio(h)
        new,_=encode_adpcm([-x for x in self.pcm]);self.assertEqual(self.load(h,self.bank(sample=new)),0)
        self.assertNotEqual(self.audio(h),before)

    def test_failed_extension_restores_patches_samples_and_cache(self):
        h=self.handle();self.assertEqual(self.load(h,self.bank()),0);before=self.audio(h)
        new,_=encode_adpcm([-x for x in self.pcm])
        changed=serialize([('Changed',124,0,0,0,1,pack_pcm(8000,len(self.pcm),0,7))],new,False)
        malformed=changed+b'WVM5\0\0\0\x14'+b'\0'*19
        self.assertNotEqual(self.load(h,malformed),0)
        self.assertEqual(self.audio(h),before)

    def test_reject_bad_wave_id_size_and_truncated_record(self):
        original=self.bank();start=8+int.from_bytes(original[4:8],'big')+8
        for offset,value in ((0,128),(18,1)):
            bad=bytearray(original);bad[start+offset]=value
            self.assertNotEqual(self.load(self.handle(),bad),0)
        bad=bytearray(original[:-1]);chunk_start=start-8
        bad[chunk_start+4:chunk_start+8]=struct.pack('>I',len(bad)-start)
        self.assertNotEqual(self.load(self.handle(),bad),0)


if __name__=='__main__':unittest.main()
