"""Direct x86 C ABI and compatibility adapter tests. Use 32-bit Python."""
import ctypes as c
import math
import sys
import os
import struct
import tempfile
import shutil
import subprocess
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
BUILD=Path(os.environ.get('OPENMA5_TEST_BUILD',str(ROOT/'build')))
if c.sizeof(c.c_void_p)!=4:
    raise SystemExit('Use 32-bit Python to load the VS2010 Win32 DLLs.')
core=c.CDLL(str(BUILD/'OpenMA5.dll'))
compat=c.CDLL(str(BUILD/'M5_EmuSmw5.dll'))
Handle=c.c_void_p
ShortP=c.POINTER(c.c_short)


def bind(dll,name,args,result=c.c_int):
    f=getattr(dll,name);f.argtypes=args;f.restype=result;return f


create=bind(core,'OMA5_Create',[c.c_uint,c.POINTER(Handle)])
destroy=bind(core,'OMA5_Destroy',[Handle],None)
midi=bind(core,'OMA5_SendMidi',[Handle,c.c_uint,c.c_uint,c.c_uint])
render=bind(core,'OMA5_Render',[Handle,ShortP,c.c_uint])
loadbank=bind(core,'OMA5_LoadBank',[Handle,c.c_char_p])
sysex=bind(core,'OMA5_SendSysex',[Handle,c.c_char_p,c.c_uint])
geterror=bind(core,'OMA5_GetLastError',[Handle,c.c_char_p,c.c_uint])
device_state=bind(core,'OMA5_GetDeviceState',[Handle,c.POINTER(c.c_uint)])
initialize=bind(compat,'MaSound_EmuInitialize',[c.c_uint,c.c_uint,c.c_void_p])
terminate=bind(compat,'MaSound_EmuTerminate',[])
send=bind(compat,'SetMidiMsg',[c.c_char_p,c.c_uint])
generate=bind(compat,'MaSound_Generate',[ShortP,ShortP,c.c_uint],None)
device=bind(compat,'MaSound_DeviceControl',[c.c_int]*4)


class Operator(c.Structure):
    _fields_=[(n,c.c_int) for n in ('ar','dr','sr','rr','sl','tl','multiple','detune','waveform','feedback')]+[('flags',c.c_uint)]


class Patch(c.Structure):
    _fields_=[('size',c.c_uint)]+[(n,c.c_int) for n in ('type','algorithm','drum_key','sample_rate','loop_start','loop_end','wave_id')]+[('rom',c.c_uint),('op',Operator*4)]


setpatch=bind(core,'OMA5_SetPatch',[Handle,c.c_int,c.c_int,c.c_int,c.c_int,c.POINTER(Patch)])
setwave=bind(core,'OMA5_SetWave',[Handle,c.c_int,ShortP,c.c_uint])


class DllTests(unittest.TestCase):
    def test_midradio_wrapper_and_plugin_import_ordinals(self):
        contract=json.loads((ROOT/'research/compat/midradio-contract.json').read_text())
        getproc=bind(c.windll.kernel32,'GetProcAddress',[Handle,c.c_void_p],c.c_void_p)
        self.assertGreaterEqual(len(contract['required_ordinals']),32)
        for ordinal,name in contract['required_ordinals'].items():
            self.assertEqual(getproc(compat._handle,c.c_void_p(int(ordinal))),c.cast(getattr(compat,name),c.c_void_p).value,name)

    def test_silent_pull_capture_keeps_output_muted_and_records_audio(self):
        setenv=bind(c.windll.kernel32,'SetEnvironmentVariableW',[c.c_wchar_p,c.c_wchar_p])
        old=os.environ.get('OPENMA5_COMPAT_CAPTURE')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'capture.pcm'
            try:
                self.assertTrue(setenv('OPENMA5_COMPAT_CAPTURE',str(path)))
                self.assertEqual(initialize(48000,0,None),0)
                message=bytes([144,69,100]);self.assertEqual(send(message,len(message)),0)
                left=(c.c_short*4800)();right=(c.c_short*4800)();generate(left,right,4800)
                self.assertFalse(any(left));self.assertFalse(any(right))
                self.assertEqual(terminate(),0)
                data=path.read_bytes();self.assertEqual(len(data),4800*4);self.assertTrue(any(data))
            finally:setenv('OPENMA5_COMPAT_CAPTURE',old)

    def test_phrase_loader_exports_are_present_but_playback_is_not_faked(self):
        init=bind(compat,'Phrase_Initialize',[]);finish=bind(compat,'Phrase_Terminate',[])
        handler=bind(compat,'Phrase_SetEvHandler',[c.c_void_p])
        self.assertEqual(init(),-1);self.assertEqual(initialize(48000,0,None),0)
        self.assertEqual(init(),0);self.assertEqual(init(),-1);self.assertEqual(handler(None),0)
        put=bind(compat,'Phrase_SetData',[c.c_int,c.c_void_p,c.c_uint,c.c_uint])
        self.assertEqual(put(0,b'bad',3,0),-4)
        for name,args,values in [('Phrase_Play',[c.c_int,c.c_uint],(0,1)),
                                 ('Phrase_GetPosition',[c.c_int],(0,)),('Phrase_GetLength',[c.c_int],(0,))]:
            self.assertEqual(bind(compat,name,args)(*values),-4)
        self.assertEqual(finish(),0);self.assertEqual(handler(None),-1)

    def test_compat_automatic_winmm_output_without_audio_hardware(self):
        env=os.environ.copy();env['OPENMA5_TEST_BUILD']=str(BUILD)
        proc=subprocess.run([sys.executable,str(ROOT/'tests/compat_audio_worker.py')],env=env,capture_output=True,text=True,timeout=15)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)

    def test_memory_song_loading_copies_input_and_is_transactional(self):
        from test_integration import mmf
        loadmem=bind(core,'OMA5_LoadSongMemory',[Handle,c.c_void_p,c.c_uint])
        begin=bind(core,'OMA5_Start',[Handle]);a=self.new();b=self.new()
        data=mmf();owned=c.create_string_buffer(data)
        self.assertEqual(loadmem(a,owned,len(data)),0)
        self.assertEqual(loadmem(b,data,len(data)),0)
        c.memset(owned,0,len(data))
        self.assertNotEqual(loadmem(a,b'bad',3),0)
        self.assertEqual(loadmem(a,None,0),-1)
        self.assertEqual(begin(a),0);self.assertEqual(begin(b),0)
        x=(c.c_short*9600)();y=(c.c_short*9600)();render(a,x,4800);render(b,y,4800)
        self.assertTrue(any(x));self.assertEqual(bytes(x),bytes(y))

    def test_compat_file_lifecycle_seek_pause_volume_and_native_ordinals(self):
        from test_integration import mmf
        functions={name:bind(compat,'MaSound_'+name,args) for name,args in {
            'Initialize':[],'Create':[c.c_int],
            'Load':[c.c_int,c.c_void_p,c.c_uint,c.c_int,c.c_void_p,c.c_int],
            'Open':[c.c_int]*4,'Standby':[c.c_int]*3,'Seek':[c.c_int,c.c_int,c.c_uint,c.c_int,c.c_int],
            'Start':[c.c_int]*4,'Pause':[c.c_int]*3,'Restart':[c.c_int]*3,'Stop':[c.c_int]*3,
            'Close':[c.c_int]*3,'Unload':[c.c_int]*3,'Delete':[c.c_int],
            'Control':[c.c_int,c.c_int,c.c_int,c.c_void_p,c.c_int]}.items()}
        f=functions;self.assertEqual(initialize(48000,0,None),0)
        self.assertEqual(f['Initialize'](),0);self.assertEqual(f['Create'](1),1)
        data=mmf();owned=c.create_string_buffer(data);slot=f['Load'](1,owned,len(data),3,None,0)
        self.assertEqual(slot,1);c.memset(owned,0,len(data))
        query=lambda cmd:f['Control'](1,slot,cmd,None,0)
        self.assertEqual(query(6),1);self.assertEqual(query(5),1200)
        self.assertEqual(f['Start'](1,slot,1,0),-1)
        self.assertEqual(f['Open'](1,slot,0,0),0);self.assertEqual(query(6),2)
        self.assertEqual(f['Standby'](1,slot,0),0);self.assertEqual(query(6),3)
        self.assertEqual(f['Seek'](1,slot,100,0,0),0);self.assertEqual(query(4),100)
        self.assertEqual(f['Start'](1,slot,1,0),0);self.assertEqual(query(6),4)
        self.assertEqual(f['Control'](1,slot,0x12340006,None,0),4)
        def pull(n=480):
            left=(c.c_short*n)();right=(c.c_short*n)();generate(left,right,n);return bytes(left),bytes(right)
        # Independent core rendering is the oracle, including an actual seek
        # into a held PCM loop, rather than simply changing the reported clock.
        h=self.new();loadmem=bind(core,'OMA5_LoadSongMemory',[Handle,c.c_void_p,c.c_uint]);loadmem(h,data,len(data))
        begin=bind(core,'OMA5_StartLooped',[Handle]);begin(h);discard=(c.c_short*9600)();render(h,discard,4800)
        expected=(c.c_short*960)();render(h,expected,480)
        left,right=pull();self.assertEqual(left,bytes((c.c_short*480)(*expected[::2])))
        self.assertEqual(right,bytes((c.c_short*480)(*expected[1::2])))
        self.assertEqual(query(4),110)
        self.assertEqual(f['Pause'](1,slot,0),0);self.assertEqual(query(6),5)
        self.assertFalse(any(pull()[0]));self.assertEqual(query(4),110)
        self.assertEqual(f['Restart'](1,slot,0),0);self.assertTrue(any(pull()[0]))
        volume=c.c_ubyte(0);self.assertEqual(f['Control'](1,slot,0,c.byref(volume),0),0)
        self.assertFalse(any(pull()[0]));volume.value=127;f['Control'](1,slot,0,c.byref(volume),0)
        self.assertTrue(any(pull()[0]))
        self.assertEqual(f['Stop'](1,slot,0),0);self.assertEqual(query(6),3)
        self.assertEqual(query(4),0);self.assertEqual(f['Close'](1,slot,0),0)
        self.assertEqual(f['Unload'](1,slot,0),0);self.assertEqual(f['Delete'](1),0)
        getproc=bind(c.windll.kernel32,'GetProcAddress',[Handle,c.c_void_p],c.c_void_p)
        for ordinal,name in ((2,'MaSound_EmuInitialize'),(9,'MaSound_Load'),(11,'MaSound_Control'),(51,'MaSound_DeviceControlEx')):
            self.assertEqual(getproc(compat._handle,c.c_void_p(ordinal)),c.cast(getattr(compat,name),c.c_void_p).value)

    def test_pro05_initial_range_preserves_preroll_and_deliberate_silence(self):
        from test_integration import mmf,vlq,chunk,finish_mmf
        load=bind(core,'OMA5_LoadSong',[Handle,c.c_char_p]);start=bind(core,'OMA5_Start',[Handle])
        base=mmf([(100,b'\x90\x3c\x7f'+vlq(200))])
        # 4 ms timebase: first note .4 s, phrase starts .3 s, ends .8 s.
        def source(begin,end,after=False):
            info=chunk(b'OPDA',chunk(b'Pro\x05',struct.pack('>III',0,begin,end)))
            return finish_mmf((base[8:-2]+info) if after else (info+base[8:-2]))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'phrase.mmf'
            def capture(data):
                path.write_bytes(data);h=self.new();self.assertEqual(load(h,str(path).encode()),0);self.assertEqual(start(h),0)
                out=(c.c_short*96000)();self.assertEqual(render(h,out,48000),0);return bytes(out)
            before=capture(base);shifted=capture(source(75,200))
            self.assertEqual(shifted,capture(source(75,200,True)))
            self.assertFalse(any(shifted[:4800*4]));self.assertTrue(any(shifted[4800*4:9600*4]))
            # Pre-roll setup was applied, and the first .5 s is the original
            # source shifted exactly .3 s. End/tail behavior remains separate.
            self.assertEqual(shifted[:24000*4],before[14400*4:38400*4])
            self.assertEqual(capture(source(200,75)),before)
            self.assertEqual(capture(source(0xffffffff,0xffffffff)),before)

    def test_instrument_pcm_formats_follow_voice_not_wave_header(self):
        raw=bytes([0,1,63,127,128,192,254,255]*4)
        for fmt in (1,2,3):
            expected=list(struct.unpack('<16h',raw)) if fmt==1 else [(v-128 if fmt==2 else v-256 if v>=128 else v)*256 for v in raw]
            frames=len(expected)
            def capture(decoded,header):
                h=self.new();params=bytearray.fromhex('3e8000000060f0000000000000002063')
                params[3]=fmt;params[13:15]=frames.to_bytes(2,'big')
                voice=bytes([67,121,7,127,1,124,1,0,0,1])+params+b'\xf7'
                self.assertEqual(sysex(h,voice,len(voice)),0)
                wave=bytes([67,121,7,127,3,99,header])+raw+b'\xf7'
                self.assertEqual(sysex(h,wave,len(wave)),0)
                if decoded:
                    pcm=(c.c_short*frames)(*expected);self.assertEqual(setwave(h,99,pcm,frames),0)
                for s,a,b in [(176,0,124),(176,32,1),(144,60,100)]:midi(h,s,a,b)
                out=(c.c_short*9600)();self.assertEqual(render(h,out,4800),0)
                self.assertGreater(max(map(abs,out)),100)
                return bytes(out)
            oracle=capture(True,fmt)
            self.assertEqual(capture(False,fmt),oracle)
            self.assertEqual(capture(False,0),oracle)

    def test_encoded_pcm_replacement_keeps_active_voice_snapshot(self):
        def capture(replace):
            h=self.new();params=bytearray.fromhex('3e8000030060f0000000000000002063')
            body=bytes([67,121,7,127,1,124,1,0,0,1])+params+b'\xf7'
            self.assertEqual(sysex(h,body,len(body)),0)
            def wave(value):
                data=bytes([67,121,7,127,3,99,3])+bytes([value]*32)+b'\xf7'
                self.assertEqual(sysex(h,data,len(data)),0)
            wave(32);midi(h,176,0,124);midi(h,176,32,1);midi(h,144,60,100)
            out=(c.c_short*960)();render(h,out,480)
            if replace:wave(192)
            tail=(c.c_short*960)();render(h,tail,480)
            held=bytes(tail);midi(h,176,120,0);midi(h,144,60,100);render(h,tail,480)
            return held,bytes(tail)
        original,new=capture(False),capture(True)
        self.assertEqual(original[0],new[0]);self.assertNotEqual(original[1],new[1])

    def test_mono_poly_modes_and_invalid_values(self):
        def capture(mode):
            h=self.new();p=self.fm_patch();p.op[0].ar=0;p.op[1].tl=24;p.op[1].rr=0
            self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
            midi(h,176,0,124)
            if mode is not None:midi(h,176,mode[0],mode[1])
            midi(h,144,60,100)
            pre=(c.c_short*960)();render(h,pre,480)
            midi(h,144,69,100)
            out=(c.c_short*16384)();render(h,out,8192)
            return list(out)[::2]
        poly=capture(None);mono=capture((126,1))
        self.assertNotEqual(poly,mono)
        self.assertEqual(poly,capture((126,0)))
        self.assertEqual(poly,capture((127,0)))
        # Project onto the old note's known frequency, not engine voice counts.
        def amplitude(x,f):
            return abs(sum(v*complex(math.cos(i*2*math.pi*f/48000),math.sin(i*2*math.pi*f/48000)) for i,v in enumerate(x)))/len(x)
        self.assertLess(amplitude(mono,523.3154296875),amplitude(poly,523.3154296875)*.05)

    def test_universal_master_volume_and_gm_reset_preserve_custom_pcm(self):
        h=self.new();p=self.fm_patch();p.type=1;p.loop_end=16;p.op[0].tl=0;p.op[0].rr=0
        samples=(c.c_short*16)(*([4000]*16))
        self.assertEqual(setwave(h,0,samples,16),0);self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
        def packet(data):
            data=bytes(data);self.assertEqual(sysex(h,data,len(data)),0)
        def level():
            out=(c.c_short*1920)();self.assertEqual(render(h,out,960),0);return max(map(abs,out))
        midi(h,176,0,124);midi(h,144,60,127);baseline=level();self.assertGreater(baseline,100)
        packet([127,127,4,1,127,0,247]);self.assertEqual(level(),0)
        packet([127,127,4,1,0,127,247]);restored=level();self.assertEqual(restored,baseline)
        packet([127,127,4,1,127,127,247]);self.assertEqual(level(),restored)
        for mode in (1,2,3):
            packet([126,127,9,mode,247]);self.assertEqual(level(),0)
            midi(h,176,0,124);midi(h,144,60,127);self.assertGreater(level(),100)

    def test_al_envelope_controllers_release_and_block_independence(self):
        fm=bytes([60,1,0,0,0,0,252,0,16,0,0,240,240,64,0,16,0])
        # A held carrier, cutoff initial->attack->decay->sustain, then release.
        params=bytearray(27);params[0]=16;params[1]=17
        for i,value in enumerate((7500,7000,6500,6200,3500)):
            params[2+2*i]=value>>7;params[3+2*i]=value&127
        params[12:16]=bytes([31,31,31,31]);params[25]=64
        def capture(block,brightness=64,resonance=64,release=False,modulation=0):
            h=self.new();data=bytearray(params);data[16]=modulation
            body=bytes([67,121,7,127,1,124,1,0,0,2])+data+fm+b'\xf7'
            self.assertEqual(sysex(h,body,len(body)),0)
            midi(h,176,0,124);midi(h,176,32,1);midi(h,144,60,100)
            def pull(n):
                result=bytearray()
                while n:
                    count=min(n,block);out=(c.c_short*(count*2))();self.assertEqual(render(h,out,count),0)
                    result.extend(bytes(out));n-=count
                return result
            first=pull(4800)
            midi(h,176,74,brightness);midi(h,176,71,resonance)
            if release:midi(h,128,60,0)
            return first+pull(9600)
        neutral=capture(480);self.assertEqual(neutral,capture(137))
        self.assertNotEqual(neutral,capture(480,brightness=0))
        self.assertNotEqual(neutral,capture(480,resonance=127))
        self.assertNotEqual(neutral,capture(480,release=True))
        for modulation in (0x61,0x69):
            self.assertEqual(capture(480,modulation=modulation),capture(137,modulation=modulation))
            self.assertNotEqual(neutral,capture(480,modulation=modulation))

    def test_al_pcm_noise_does_not_require_wave_rom_and_truncation_is_transactional(self):
        def capture(noise,keytrack,note=60):
            h=self.new();params=bytearray(27);params[0]=24|(2 if noise else 0);params[1]=12
            for i in range(5):params[2+i*2]=6000>>7;params[3+i*2]=6000&127
            params[12:16]=bytes([31]*4);params[26]=keytrack
            # Looping PCM, deliberately absent wave ID 99 for the noise case.
            pcm=bytes.fromhex('3e8000000060f0000000000000002063')
            body=bytes([67,121,7,127,1,124,1,0,0,3])+params+pcm+b'\xf7'
            self.assertEqual(sysex(h,body,len(body)),0)
            if not noise:
                wave=(c.c_short*32)(*([4000,-4000]*16));self.assertEqual(setwave(h,99,wave,32),0)
            # A broken replacement must not discard the valid AL definition.
            bad=body[:20]+b'\xf7';self.assertNotEqual(sysex(h,bad,len(bad)),0)
            midi(h,176,0,124);midi(h,176,32,1);midi(h,144,note,100)
            out=(c.c_short*9600)();self.assertEqual(render(h,out,4800),0)
            stats=bind(core,'OMA5_GetStats',[Handle,c.c_void_p]);values=(c.c_uint*3)(12,0,0)
            self.assertEqual(stats(h,values),0);self.assertEqual(values[1],0)
            self.assertGreater(max(map(abs,out)),10)
            return bytes(out)
        self.assertNotEqual(capture(True,0),capture(True,1))
        self.assertNotEqual(capture(False,0),capture(False,1))

    def test_compat_forwards_universal_master_and_gm_reset(self):
        self.assertEqual(initialize(48000,0,None),0)
        try:
            for data in (bytes([144,69,100]),bytes([240,127,127,4,1,0,0,247])):
                self.assertEqual(send(data,len(data)),0)
            l=(c.c_short*4800)();r=(c.c_short*4800)();generate(l,r,4800)
            self.assertEqual(max(map(abs,l)),0)
            for data in (bytes([240,127,127,4,1,0,127,247]),bytes([240,126,127,9,1,247])):
                self.assertEqual(send(data,len(data)),0)
            generate(l,r,4800);self.assertEqual(max(map(abs,l)),0)
            data=bytes([144,69,100]);self.assertEqual(send(data,len(data)),0)
            generate(l,r,4800);self.assertGreater(max(map(abs,l)),10)
        finally:terminate()

    def test_ma3_joint_controller_levels_match_native_held_out_measurements(self):
        from test_integration import pack7
        fm=bytes([60,1,0,0,0,0,252,0,16,0,0,240,240,64,0,16,0])
        body=bytes([67,121,6,127,1,124,0,0,0,0])+pack7(fm)+b'\xf7'
        def level(volume,expression):
            h=self.new();self.assertEqual(sysex(h,body,len(body)),0)
            for s,a,b in [(176,0,124),(176,7,volume),(176,11,expression),(144,69,127)]:self.assertEqual(midi(h,s,a,b),0)
            pcm=(c.c_short*9600)();self.assertEqual(render(h,pcm,4800),0)
            return math.sqrt(sum(x*x for x in pcm)/len(pcm))
        reference=level(127,127)
        for volume,expression,native in [(64,102,.16129155),(94,53,.114775706),(105,102,.428530177),(0,127,0),(127,0,0)]:
            self.assertAlmostEqual(level(volume,expression)/reference,native,delta=.001)

    def test_ma5_al_base_voices_are_loaded_instead_of_gm_fallback(self):
        fm=bytes([60,1,0,0,0,0,252,0,16,0,0,240,240,64,0,16,0])
        def capture(kind,data):
            h=self.new();body=bytes([67,121,7,127,1,124,1,0,0,kind])+data+b'\xf7'
            self.assertEqual(sysex(h,body,len(body)),0)
            for s,a,b in [(176,0,124),(176,32,1),(144,60,100)]:self.assertEqual(midi(h,s,a,b),0)
            pcm=(c.c_short*9600)();self.assertEqual(render(h,pcm,4800),0)
            return h,bytes(pcm)
        _,normal=capture(0,fm);_,filtered=capture(2,bytes(27)+fm)
        self.assertEqual(filtered,normal)
        data=bytes.fromhex('1a113e1f2707233c233c3f780b0913000a1d4a1d4a1d4a1d4a4001271078000060f00000000003a903a980')
        h,pcm=capture(3,data);self.assertTrue(any(pcm))
        stats=bind(core,'OMA5_GetStats',[Handle,c.c_void_p]);values=(c.c_uint*3)(12,0,0)
        self.assertEqual(stats(h,values),0);self.assertEqual(values[1],0)

    def test_embedded_16_and_32_banks_match_external_parameter_banks(self):
        select=bind(core,'OMA5_SetBuiltinBank',[Handle,c.c_uint])
        for voices,profile in ((16,6),(16,7),(32,6),(32,7)):
            a=self.new();b=self.new();self.assertEqual(select(a,voices),0)
            chip=3 if profile==6 else 5
            path=Path(r'I:\Workspaces\YamahaMA5EMUReverse\voice')/('DefMA%d_%d.vm%d'%(chip,voices,chip))
            self.assertEqual(loadbank(b,str(path).encode()),0)
            if profile==6:
                # Default MA3 tables now correctly use legacy score levels.
                # Explicit VM imports intentionally stay modern; compare the
                # same external parameters in version-06 definitions instead.
                from test_integration import pack7
                data=path.read_bytes();pos=8;end=8+int.from_bytes(data[4:8],'big')
                while pos<end:
                    length=data[pos+2];rec=data[pos+3:pos+3+length];pos+=3+length
                    msb,lsb,program,note,kind=rec[:5]
                    if (msb,lsb,program)==(124,0,0) or (msb,lsb,program,note)==(125,0,0,36):
                        target_lsb=1 if msb==124 else lsb
                        voice=bytes([67,121,6,127,1,msb,target_lsb,program,note,kind])+pack7(rec[21:])+b'\xf7'
                        self.assertEqual(sysex(b,voice,len(voice)),0)
            for h in (a,b):
                reset=bytes([67,121,profile,127,127,247]);self.assertEqual(sysex(h,reset,len(reset)),0)
                for status,x,y in [(176,0,124),(176,32,1),(192,0,0),(144,60,100),(144,67,80),(185,0,125),(201,0,0),(153,36,100)]:self.assertEqual(midi(h,status,x,y),0)
            x=(c.c_short*9600)();y=(c.c_short*9600)()
            self.assertEqual(render(a,x,4800),0);self.assertEqual(render(b,y,4800),0)
            self.assertEqual(bytes(x),bytes(y))
        self.assertEqual(select(a,8),-1)

    def test_pcm24_has_real_precision_and_matches_pcm16_levels(self):
        render24=bind(core,'OMA5_Render24',[Handle,c.POINTER(c.c_ubyte),c.c_uint])
        a=self.new();b=self.new();n=4800
        for h in (a,b):self.assertEqual(midi(h,144,69,100),0)
        narrow=(c.c_short*(n*2))();wide=(c.c_ubyte*(n*6+16))(*([0x55]*(n*6+16)))
        self.assertEqual(render(a,narrow,n),0);self.assertEqual(render24(b,wide,n),0)
        raw=bytes(wide[:n*6]);values=[int.from_bytes(raw[i:i+3],'little',signed=True) for i in range(0,len(raw),3)]
        self.assertGreater(sum(bool(v&255) for v in values),n)
        self.assertLessEqual(max(abs(x*256-y) for x,y in zip(narrow,values)),512)
        self.assertEqual(bytes(wide[n*6:]),b'\x55'*16)
        self.assertEqual(render24(b,None,0),0);self.assertEqual(render24(b,None,1),-1)
        self.assertEqual(render24(b,wide,65537),-1)

    def test_mobile_seek_loop_matches_unrolled_cross_boundary_pcm_gates(self):
        from test_integration import mmf,vlq,chunk,finish_mmf
        load=bind(core,'OMA5_LoadSong',[Handle,c.c_char_p])
        start=bind(core,'OMA5_Start',[Handle]);loop=bind(core,'OMA5_StartLooped',[Handle])
        base=mmf([],version=6);track=base[16:-2]
        p=track.index(b'Mtsq');size=int.from_bytes(track[p+4:p+8],'big')
        initial=b'\x00\xb0\x00\x7c\x00\xc0\x00\x00\xb0\x07\x7f'
        seq=initial+vlq(25)+b'\xff\x00'  # once-only 100 ms intro
        st=len(seq);seq+=b'\x00\x90\x3c\x7f'+vlq(150)  # 600 ms gate
        seq+=vlq(50)+b'\xff\x00';sp=len(seq)
        seq+=b'\x00\xff\x00\x00\xff\x2f\x00'
        seek=b'st:'+struct.pack('>I',st)+b',sp:'+struct.pack('>I',sp)+b','
        def source(sequence,extra=b''):
            return finish_mmf(chunk(b'MTR\x05',track[:p]+extra+chunk(b'Mtsq',sequence)+track[p+8+size:]))
        # Explicit 200 ms-spaced notes with overlapping 600 ms gates are the
        # oracle. Both token reuse and an early global key-off would differ.
        unrolled=initial+b'\x00\xff\x00'
        for i in range(5):unrolled+=vlq(0 if i==0 else 50)+b'\x90\x3c\x7f'+vlq(150)
        unrolled+=vlq(50)+b'\xff\x2f\x00'
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'seek.mmf';path.write_bytes(source(seq,chunk(b'MspI',seek)))
            oracle=Path(folder)/'unrolled.mmf';oracle.write_bytes(source(unrolled))
            def capture(path,begin,block):
                h=self.new();self.assertEqual(load(h,str(path).encode()),0);self.assertEqual(begin(h),0)
                out=bytearray();remaining=48000
                while remaining:
                    n=min(block,remaining);pcm=(c.c_short*(n*2))();self.assertEqual(render(h,pcm,n),0)
                    out.extend(bytes(pcm));remaining-=n
                return out
            expected=capture(oracle,start,480)
            self.assertTrue(any(expected))
            self.assertEqual(capture(path,loop,317),expected)
            self.assertEqual(capture(path,loop,1024),expected)
            plain=Path(folder)/'plain.mmf';plain.write_bytes(source(seq))
            invalid=Path(folder)/'invalid.mmf'
            bad=b'st:'+struct.pack('>I',st+1)+b',sp:'+struct.pack('>I',sp)+b','
            invalid.write_bytes(source(seq,chunk(b'MspI',bad)))
            self.assertEqual(capture(invalid,loop,480),capture(plain,loop,480))

    def test_mmf_loop_does_not_replay_setup_reset(self):
        from test_integration import mmf,vlq
        load=bind(core,'OMA5_LoadSong',[Handle,c.c_char_p])
        start=bind(core,'OMA5_StartLooped',[Handle])
        # Mtsu contains Yamaha reset + embedded PCM patch/wave, like Burning
        # Heart. A late note releases exactly at EOT; the next pass starts
        # with silence, exposing any setup reset that destroys its PCM tail.
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'setup-reset.mmf'
            path.write_bytes(mmf([(250,b'\x90\x3c\x7f'+vlq(50))],version=6))
            h=self.new();self.assertEqual(load(h,str(path).encode()),0)
            self.assertEqual(start(h),0)
            pcm=(c.c_short*(57600*2))();self.assertEqual(render(h,pcm,57600),0)
            self.assertTrue(any(pcm[48000*2:]))
            tail=(c.c_short*(2400*2))();self.assertEqual(render(h,tail,2400),0)
            self.assertTrue(any(tail),'Replayed Mtsu reset cut the embedded PCM release tail')

    def test_looped_player_keeps_release_tail_and_block_independence(self):
        load=bind(core,'OMA5_LoadSong',[Handle,c.c_char_p])
        start=bind(core,'OMA5_StartLooped',[Handle])
        playing=bind(core,'OMA5_IsPlaying',[Handle])
        stop=bind(core,'OMA5_Stop',[Handle])
        track=bytes.fromhex('00c00018903c6478803c0000ff2f00')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'loop.mid'
            path.write_bytes(b'MThd'+struct.pack('>IHHH',6,0,1,480)+b'MTrk'+struct.pack('>I',len(track))+track)
            h=self.new();self.assertEqual(load(h,str(path).encode()),0)
            def capture(block):
                self.assertEqual(start(h),0);out=bytearray();remaining=21600
                while remaining:
                    n=min(block,remaining);pcm=(c.c_short*(n*2))()
                    self.assertEqual(render(h,pcm,n),0);out.extend(bytes(pcm));remaining-=n
                self.assertEqual(playing(h),1)
                return out
            data=capture(480)
            self.assertEqual(data,capture(317))
            self.assertFalse(any(data[:1200*4]))
            self.assertTrue(any(data[7200*4:8400*4]),'Tail must continue over the boundary')
            self.assertTrue(any(data[14400*4:15600*4]))
            self.assertEqual(stop(h),0);self.assertEqual(playing(h),0)

    def setUp(self):
        self.handles=[]

    def tearDown(self):
        terminate()
        for h in self.handles:
            destroy(h)

    def new(self):
        h=Handle();self.assertEqual(create(48000,c.byref(h)),0);self.handles.append(h);return h

    def test_device_flags_follow_overlapping_gates_and_stop_reset(self):
        from test_integration import mmf,vlq,chunk,finish_mmf,hps_track,hvlq
        load=bind(core,'OMA5_LoadSong',[Handle,c.c_char_p]);start=bind(core,'OMA5_Start',[Handle])
        stop=bind(core,'OMA5_Stop',[Handle]);reset=bind(core,'OMA5_Reset',[Handle])
        h=self.new();value=c.c_uint();pcm=(c.c_short*28800)()
        self.assertEqual(device_state(h,None),-1)
        def state():
            self.assertEqual(device_state(h,c.byref(value)),0);return value.value
        def advance(frames):self.assertEqual(render(h,pcm,frames),0);return state()
        with tempfile.TemporaryDirectory(prefix='openma5-device-') as folder:
            path=Path(folder)/'gates.mmf'
            source=mmf([(0,b'\x90\x3c\x7f'+vlq(50)),
                        (25,b'\x91\x3c\x7f'+vlq(100)),
                        (25,b'\x90\x3c\x7f'+vlq(50))])
            track=bytearray(source[16:-2]);track[4:6]=bytes([0x10,0x20])
            path.write_bytes(finish_mmf(chunk(b'MTR\x06',track)))
            self.assertEqual(load(h,str(path).encode()),0);self.assertEqual(start(h),0)
            self.assertEqual(state(),0)
            self.assertEqual(advance(2400),1)  # LED alone
            self.assertEqual(advance(7200),3)  # LED + vibro, overlapping same-note LED gates
            self.assertEqual(advance(7200),2)  # last LED gate ended, vibro still held
            self.assertEqual(advance(14400),0)
            start(h);self.assertEqual(advance(7200),3)
            self.assertEqual(stop(h),0);self.assertEqual(state(),0)
            start(h);self.assertEqual(advance(7200),3)
            self.assertEqual(reset(h),0);self.assertEqual(state(),0)
            # HandyPhone packs two statuses per byte, high nibble first.
            seq=b'\0\x29'+hvlq(250)+hvlq(300)+b'\xff\0\0\0\0\0'
            track=bytearray(hps_track(seq));track[12]=0x40
            path.write_bytes(finish_mmf(track));self.assertEqual(load(h,str(path).encode()),0)
            self.assertEqual(start(h),0);self.assertEqual(advance(4800),2)

    def test_instances_are_independent(self):
        a,b=self.new(),self.new();pcm=(c.c_short*2048)()
        self.assertEqual(midi(a,0x90,69,127),0)
        self.assertEqual(render(a,pcm,1024),0);self.assertGreater(max(map(abs,pcm)),100)
        self.assertEqual(render(b,pcm,1024),0);self.assertEqual(max(map(abs,pcm)),0)

    def test_active_pcm_keeps_snapshot_when_wave_is_replaced(self):
        h=self.new();wave=(c.c_short*32)(*([4000]*32));zero=(c.c_short*32)()
        p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=24000;p.loop_end=32
        p.op[0].ar=15;p.op[0].rr=15;p.op[0].flags=1
        self.assertEqual(setwave(h,0,wave,32),0)
        self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
        midi(h,176,0,124);midi(h,144,60,100)
        pcm=(c.c_short*960)();render(h,pcm,480);before=bytes(pcm)
        self.assertGreater(max(map(abs,pcm)),100)
        # Shared storage must remain alive and immutable for this active voice.
        self.assertEqual(setwave(h,0,zero,32),0);render(h,pcm,480)
        self.assertEqual(bytes(pcm),before)
        # New voices see the replacement, not the old shared sample.
        midi(h,176,120,0);midi(h,144,60,100);render(h,pcm,480)
        self.assertEqual(max(map(abs,pcm)),0)

    def test_embedded_drums_work_without_external_assets_and_preserve_custom_pcm(self):
        with tempfile.TemporaryDirectory(prefix='openma5-drums-') as folder:
            folder=Path(folder)
            for dll in ['OpenMA5.dll','M5_EmuSmw5.dll']:shutil.copy2(BUILD/dll,folder/dll)
            env=os.environ.copy();env['OPENMA5_TEST_BUILD']=str(folder)
            proc=subprocess.run([sys.executable,str(ROOT/'tests/embedded_drums_worker.py')],env=env,capture_output=True,text=True,timeout=20)
            self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)

    def test_pcm_decay_uses_native_rate_family_and_instrument_pan(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle]);pcm=(c.c_short*48000)();wave=(c.c_short*32)(*([10000]*32))
        self.assertEqual(setwave(h,0,wave,32),0)
        for rate,expected in [(16000,.358),(32000,.291)]:
            signatures=[]
            for flags in [0,1]:
                reset(h);p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=rate;p.loop_end=32
                p.op[0].ar=15;p.op[0].sr=5;p.op[0].rr=15;p.op[0].flags=flags
                setpatch(h,124,0,0,255,c.byref(p));midi(h,176,0,124);midi(h,144,60,127);render(h,pcm,24000)
                x=list(pcm)[::2]
                rms=lambda t:math.sqrt(sum(v*v for v in x[round(t*48000):round((t+.02)*48000)])/960)
                self.assertAlmostEqual(rms(.22)/rms(.02),expected,delta=.015)
                signatures.append(bytes(pcm))
            self.assertTrue(signatures[0]==signatures[1]) # EGT0 must not disable PCM SR
        reset(h);p.op[0].sr=0;p.op[0].flags=1|(1<<22) # fixed PCM pan 0: left only
        setpatch(h,124,0,0,255,c.byref(p));midi(h,176,0,124);midi(h,176,10,127);midi(h,144,60,100);render(h,pcm,24000)
        self.assertGreater(max(map(abs,pcm[::2])),1000);self.assertEqual(max(map(abs,pcm[1::2])),0)

    def test_pcm_loop_boundaries_eof_hold_and_release(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle])
        # Audible attack prefix must occur once; the two-frame loop excludes it.
        wave=(c.c_short*6)(1000,2000,3000,4000,-4000,12000)
        self.assertEqual(setwave(h,0,wave,6),0)
        p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=48000
        p.loop_start=3;p.loop_end=5;p.op[0].ar=15;p.op[0].rr=12
        def start():
            self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
            midi(h,176,0,124);midi(h,144,60,100)
        def pull(n):
            out=(c.c_short*(2*n))();self.assertEqual(render(h,out,n),0);return list(out)[::2]
        start();x=pull(300)
        self.assertGreater(x[2],x[1]);self.assertGreater(x[1],x[0])
        self.assertTrue(all(x[i]>0 and x[i+1]<0 for i in range(3,299,2)))
        self.assertEqual(x[3:5],x[297:299])
        # Rendering across arbitrary block boundaries cannot restart the loop.
        reset(h);start();self.assertEqual(pull(7)+pull(293),x)
        midi(h,176,64,127);midi(h,128,60,0);self.assertGreater(max(map(abs,pull(4800))),100)
        midi(h,176,64,0);self.assertLess(max(map(abs,pull(12000)[-480:])),3)
        # LP == EP disables repetition without truncating the release envelope.
        for lp in [6]:
            reset(h);p.loop_start=lp;p.loop_end=6;start();tail=pull(4800)
            self.assertGreater(tail[-1],100);self.assertEqual(len(set(tail[100:])),1)
            midi(h,128,60,0);self.assertLess(max(map(abs,pull(12000)[-480:])),3)
        p.loop_start=65535
        self.assertNotEqual(setpatch(h,124,0,0,255,c.byref(p)),0) # native SMW rejects LP > EP
        reset(h);p.loop_start=4;p.loop_end=5;start()
        self.assertEqual(len(set(pull(4800)[100:])),1) # valid one-frame loop

    def test_combined_volume_expression_matches_measured_levels_for_fm_and_pcm(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle])
        wave=(c.c_short*32)(*([2000]*32));self.assertEqual(setwave(h,0,wave,32),0)
        # Independent native observations, including combinations not in the
        # previous sparse calibration and the native low-controller mute range.
        cases=[(127,127,1),(32,32,.005967),(64,64,.068678),(100,64,.173917),
               (100,100,.421624),(100,127,.649343),(4,127,0)]
        for kind in [0,1]:
            p=self.fm_patch();p.type=kind;p.loop_end=32;p.sample_rate=16000
            p.op[1 if kind==0 else 0].tl=0
            def level(volume,expression):
                reset(h);setpatch(h,124,0,0,255,c.byref(p));midi(h,176,0,124)
                midi(h,176,7,volume);midi(h,176,11,expression);midi(h,144,69 if kind==0 else 60,127)
                out=(c.c_short*24000)();render(h,out,12000);x=list(out)[9600:]
                return math.sqrt(sum(v*v for v in x)/len(x))
            reference=level(127,127)
            for volume,expression,expected in cases:
                self.assertAlmostEqual(level(volume,expression)/reference,expected,delta=.001)

    def test_looping_instrument_survives_exhausted_and_released_voice_pressure(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle])
        # Silent finished percussion must not evict an older held PCM loop.
        melody=(c.c_short*8)(*([5000]*8));tail=(c.c_short*8)(*([0]*8))
        setwave(h,0,melody,8);setwave(h,1,tail,8)
        loop=Patch();loop.size=c.sizeof(loop);loop.type=1;loop.drum_key=60
        loop.sample_rate=48000;loop.loop_end=8;loop.op[0].ar=15;loop.op[0].rr=15
        drum=Patch();c.memmove(c.byref(drum),c.byref(loop),c.sizeof(loop))
        drum.wave_id=1;drum.loop_start=8;drum.op[0].flags=4096 # XOF: gate alone cannot retire its envelope
        def pull():
            out=(c.c_short*128)();render(h,out,64);return bytes(out)
        for kind in ['eof','released']:
            reset(h);setpatch(h,124,0,0,255,c.byref(loop));midi(h,176,0,124);midi(h,144,60,100)
            expected=pull();self.assertGreater(max(expected),0)
            if kind=='released':
                # A looping, zero-RR tail never reaches EOF; logical gate state
                # must still let the allocator protect a note that is held.
                drum.loop_start=0;drum.op[0].flags=0;drum.op[0].rr=0
            setpatch(h,125,0,0,35,c.byref(drum))
            for i in range(128):
                midi(h,153,35,100);pull()
                if kind=='released':midi(h,137,35,0)
            self.assertEqual(pull(),expected,kind)

    def test_pcm_releases_are_reclaimed_in_native_fifo_order(self):
        busy,reference=self.new(),self.new()
        melody=(c.c_short*8)(*([5000]*8));silence=(c.c_short*8)(*([0]*8))
        p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=48000
        p.loop_end=8;p.op[0].ar=15;p.op[0].rr=3
        for h in [busy,reference]:
            setwave(h,0,melody,8);setwave(h,1,silence,8)
            setpatch(h,124,0,0,255,c.byref(p));midi(h,176,0,124);midi(h,144,60,100)
        p.wave_id=1;p.op[0].rr=0 # newer silent looping tails never die by themselves
        setpatch(busy,125,0,0,35,c.byref(p))
        def pull(h):
            out=(c.c_short*128)();self.assertEqual(render(h,out,64),0);return out
        initial=list(pull(reference));self.assertEqual(list(pull(busy)),initial)
        for h in [busy,reference]:midi(h,128,60,0)
        for i in range(128):
            midi(busy,153,35,100);actual=pull(busy);expected=pull(reference)
            midi(busy,137,35,0)
        # Native reclaims the earliest release, even if newer releases are
        # quieter. Do not preserve the old amplitude-based 64-slot heuristic.
        self.assertEqual(max(map(abs,actual)),0)
        self.assertGreater(max(map(abs,expected)),100)
        self.assertLess(max(map(abs,expected)),max(map(abs,initial)))

    def test_explicit_yamaha_melodic_bank_overrides_channel10_drum_pitch(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle])
        wave=(c.c_short*64)(*[round(2000*math.sin(i*2*math.pi/64)) for i in range(64)])
        setwave(h,0,wave,64)
        p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=16000;p.loop_end=64;p.op[0].ar=15
        setpatch(h,124,0,0,255,c.byref(p));signatures=[]
        for ch in [0,9]:
            reset(h);midi(h,176|ch,0,124);midi(h,144|ch,72,100)
            out=(c.c_short*9600)();render(h,out,4800);signatures.append(bytes(out))
        self.assertEqual(signatures[0],signatures[1]) # native: 500 Hz on both, not 250 Hz on ch10

    def test_one_frame_sample_endpoint_overhang_is_bounded(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle])
        wave=(c.c_short*8)(1000,2000,3000,4000,-4000,-3000,-2000,-1000);setwave(h,0,wave,8)
        p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=16000;p.op[0].ar=15
        for end,audible in [(8,True),(9,True),(10,False)]:
            reset(h);p.loop_end=end;setpatch(h,124,0,0,255,c.byref(p));midi(h,176,0,124);midi(h,144,60,100)
            out=(c.c_short*9600)();render(h,out,4800)
            self.assertEqual(max(map(abs,out))>100,audible)

    def test_compat_pcm_rom_preserves_pan_and_keyoff_ignore(self):
        h=self.new();p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=10000;p.loop_start=p.loop_end=937;p.rom=1
        p.op[0].ar=p.op[0].rr=15;p.op[0].tl=4;p.op[0].flags=4096|(15<<17)|(1<<22)
        self.assertEqual(setpatch(h,125,0,0,35,c.byref(p)),0)
        self.assertEqual(initialize(48000,0,None),0)
        voice=bytearray(31);voice[:11]=bytes([240,67,121,7,127,1,125,0,0,35,1]);voice[11]=3;voice[12]=39;voice[13]=16;voice[14]=121
        voice[16]=8;voice[17]=voice[18]=112;voice[19]=2;voice[20]=16;voice[24]=voice[26]=3;voice[25]=voice[28]=41;voice[27]=96;voice[-1]=247
        self.assertEqual(send(bytes(voice),31),0)
        for msg in [bytes([185,0,125]),bytes([185,10,127]),bytes([153,35,100])]:
            midi(h,*msg);self.assertEqual(send(msg,len(msg)),0)
        def compare(frames):
            native=(c.c_short*(frames*2))();left=(c.c_short*frames)();right=(c.c_short*frames)()
            render(h,native,frames);generate(left,right,frames)
            self.assertTrue(list(native[::2])==list(left));self.assertTrue(list(native[1::2])==list(right))
            return max(map(abs,left))
        self.assertGreater(compare(480),100)
        msg=bytes([137,35,0]);midi(h,*msg);send(msg,3)
        self.assertGreater(compare(1920),100) # an early key-off must not truncate the kick

    def test_invalid_arguments_and_exception_boundary(self):
        h=self.new();self.assertEqual(render(h,None,1),-1)
        self.assertEqual(midi(h,0x90,128,0),-1)
        self.assertEqual(loadbank(h,b'no-such-voice-bank.vm5'),-3)
        message=c.create_string_buffer(512);self.assertEqual(geterror(h,message,512),0);self.assertIn(b'Cannot open',message.value)
        self.assertEqual(sysex(h,b'\x43\x79\x07\x7f\x01\xf7',6),-3)
        self.assertEqual(sysex(h,b'\x01\xf7',2),-4)
        self.assertEqual(render(h,None,0),0)

    def test_custom_patch_and_compat_expanded_fm_match(self):
        h=self.new();p=Patch();p.size=c.sizeof(p);p.sample_rate=16000;p.drum_key=60
        for op in p.op:
            op.ar=15;op.multiple=1;op.flags=1
        p.op[0].tl=63
        self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
        self.assertEqual(initialize(48000,0,None),0)
        # Reproduce the recovered expanded 2-op live representation.
        data=bytearray(32);data[:11]=bytes([240,67,121,7,127,1,124,0,0,0,0]);data[12]=60
        for i,op in enumerate(p.op[:2]):
            d=11+i*8
            data[d]=((op.ar&8)>>2)|((op.tl&32)>>5)
            data[d+4]=2;data[d+6]=(op.ar&7)<<4;data[d+7]=(op.tl&31)<<2
            data[d+10]=op.multiple<<4
        data[-1]=247
        self.assertEqual(send(bytes(data),len(data)),0)
        for msg in (b'\xb0\x00\x7c',b'\x90\x45\x7f'):
            self.assertEqual(send(msg,len(msg)),0)
            self.assertEqual(midi(h,msg[0],msg[1],msg[2]),0)
        native=(c.c_short*4096)();left=(c.c_short*2048)();right=(c.c_short*2048)()
        self.assertEqual(render(h,native,2048),0);generate(left,right,2048)
        self.assertEqual(list(native[::2]),list(left));self.assertEqual(list(native[1::2]),list(right))
        self.assertGreater(max(map(abs,left)),100)

    def test_compat_reports_unimplemented_contracts(self):
        self.assertEqual(initialize(48000,0,None),0)
        self.assertEqual(initialize(48000,0,None),-2)
        self.assertEqual(device(5,2,0,0),0)
        self.assertEqual(device(999,0,0,0),-4)
        self.assertEqual(send(b'\xf0\x01\xf7',3),-4)
        master=b'\xf0\x43\x79\x07\x7f\x00\x40\xf7'
        self.assertEqual(send(master,len(master)),0)
        self.assertEqual(send(b'\x90\x45',2),-1)
        # Do not advertise a stub as hardware/ATS compatibility.
        with self.assertRaises(AttributeError):
            getattr(compat,'Hw_Initialize')
        self.assertTrue(callable(getattr(compat,'MaSound_Load')))

    def fm_patch(self,algorithm=0):
        p=Patch();p.size=c.sizeof(p);p.sample_rate=16000;p.drum_key=60;p.algorithm=algorithm
        for o in p.op:
            o.ar=15;o.rr=15;o.multiple=1;o.tl=63;o.flags=1
        return p

    def test_measured_ma5_algorithm_carriers(self):
        # Native Yamaha single-operator isolation corpus: baseline-v1/metrics.json.
        # Masks are evidence from that corpus, NOT the DSP switch under test.
        carriers=[{1},{0,1},{0,1,2,3},{3},{3},{1,3},{0,3},{0,2,3}]
        reset=bind(core,'OMA5_Reset',[Handle])
        h=self.new();pcm=(c.c_short*(4800*2))()
        for algorithm,mask in enumerate(carriers):
            for active in range(2 if algorithm<2 else 4):
                with self.subTest(algorithm=algorithm,active=active):
                    self.assertEqual(reset(h),0)
                    p=self.fm_patch(algorithm);p.op[active].tl=0
                    self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
                    midi(h,176,0,124);midi(h,144,69,100);render(h,pcm,4800)
                    rms=math.sqrt(sum(v*v for v in pcm[1024::2])/len(pcm[1024::2]))/32768
                    if active in mask:self.assertGreater(rms,.03)
                    else:self.assertLess(rms,.003)

    def test_measured_ma5_pitch_and_special_multipliers(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle]);pcm=(c.c_short*(12000*2))()
        # A4/MUL1 and the 10/11,12/13,14/15 equivalences were measured from
        # native PCM. Count interpolated crossings rather than matching bytes.
        for multiple,expected in [(0,439.453125),(1,878.90625),(10,8789.0625),(11,8789.0625),(12,10546.875),(13,10546.875),(14,13183.59375),(15,13183.59375)]:
            reset(h);p=self.fm_patch();p.op[1].tl=0;p.op[1].multiple=multiple
            setpatch(h,124,0,0,255,c.byref(p));midi(h,176,0,124);midi(h,144,69,100);render(h,pcm,12000)
            x=list(pcm[1000::2]);cross=[]
            for i in range(len(x)-1):
                if x[i]<0<=x[i+1]:cross.append(i-x[i]/(x[i+1]-x[i]))
            measured=48000*(len(cross)-1)/(cross[-1]-cross[0])
            self.assertAlmostEqual(measured,expected,delta=2,msg=str(multiple))

    def test_native_melodic_program_key_profiles_do_not_transpose_ordinary_voices(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle]);pcm=(c.c_short*24000)()
        # Native MMF probes for the Burning Heart patch: not an octave shift.
        cases=[(12,84,2091.796875),(115,60,570.556640625),
               (115,72,805.6640625),(115,84,1141.11328125),
               (116,84,339.111328125),(117,84,854.00390625),
               (118,84,1356.4453125),(119,84,1356.4453125),
               (122,84,1045.8984375),(123,84,918.45703125),
               (124,84,959.47265625),(125,84,959.47265625),
               (126,84,918.45703125),(127,84,1045.8984375)]
        for program,note,expected in cases:
            for lsb in [0,1]:
                reset(h);p=self.fm_patch();p.op[1].tl=0;p.op[1].multiple=2
                p.op[0].flags|=1<<15 # BO=1; holds both the ordinary and profile paths neutral.
                self.assertEqual(setpatch(h,124,lsb,program,255,c.byref(p)),0)
                midi(h,176,0,124);midi(h,176,32,lsb);midi(h,192,program,0);midi(h,144,note,100)
                render(h,pcm,12000);x=list(pcm[1000::2]);cross=[]
                for i in range(len(x)-1):
                    if x[i]<0<=x[i+1]:cross.append(i-x[i]/(x[i+1]-x[i]))
                measured=48000*(len(cross)-1)/(cross[-1]-cross[0])
                self.assertAlmostEqual(measured,expected,delta=.5,msg=str((program,note,lsb)))

    def test_extended_flags_roundtrip_native_packed_and_compat(self):
        self.assertEqual(c.sizeof(Operator),44)
        self.assertEqual(c.sizeof(Patch),212) # Original published C ABI, unchanged.
        sys.path.insert(0,str(ROOT/'research'/'fm'))
        from worker import expanded
        from mmf_probe import fm_bytes
        def operator(**changes):
            o=dict(ar=15,dr=0,sr=0,rr=15,sl=0,tl=0,mul=1,detune=0,wave=0,feedback=0,sustain=1,ksr=0,ksl=0,am=0,vib=0,dam=0,dvb=0,xof=0)
            o.update(changes);return o
        source={'algorithm':0,'lfo':2,'octave':2,'operators':[operator(ar=0),operator(ar=7,mul=8,wave=16,ksr=1,ksl=2,am=1,vib=1,dam=2,dvb=1,xof=1),operator(),operator()]}
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle]);p=self.fm_patch()
        for target,o in zip(p.op,source['operators']):
            for dst,src in [('ar','ar'),('dr','dr'),('sr','sr'),('rr','rr'),('sl','sl'),('tl','tl'),('multiple','mul'),('detune','detune'),('waveform','wave'),('feedback','feedback')]:
                setattr(target,dst,o[src])
            target.flags=o['sustain']|o['am']<<1|o['vib']<<2|o['ksr']<<3|o['ksl']<<4|o['dam']<<6|o['dvb']<<9|o['xof']<<12
        p.op[0].flags|=2<<13
        p.op[0].flags|=2<<15
        self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
        def direct():
            midi(h,176,0,124);midi(h,176,1,127);midi(h,144,69,100)
            out=(c.c_short*8192)();self.assertEqual(render(h,out,4096),0);return list(out)
        expected=direct();self.assertGreater(max(map(abs,expected)),100)
        reset(h)
        packed=bytes([67,121,7,127,1,124,0,0,0,0,60])+fm_bytes(source)+b'\xf7'
        self.assertEqual(sysex(h,packed,len(packed)),0);self.assertEqual(direct(),expected)
        # Real corpus files omit the unused two operators for ALG0/1.
        reset(h)
        short=packed[:11]+fm_bytes(source)[:16]+b'\xf7'
        self.assertEqual(sysex(h,short,len(short)),0);self.assertEqual(direct(),expected)
        self.assertEqual(initialize(48000,0,None),0)
        voice=expanded(source);self.assertEqual(send(voice,len(voice)),0)
        for msg in [b'\xb0\x00\x7c',b'\xb0\x01\x7f',b'\x90\x45\x64']:self.assertEqual(send(msg,len(msg)),0)
        left=(c.c_short*4096)();right=(c.c_short*4096)();generate(left,right,4096)
        self.assertEqual(list(left),expected[::2]);self.assertEqual(list(right),expected[1::2])

    def test_legacy_two_and_four_operator_definitions_and_compat_forwarding(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle])
        for algorithm,count in [(0,2),(4,4)]:
            reset(h);p=Patch();p.size=c.sizeof(p);p.algorithm=algorithm;p.drum_key=60;p.sample_rate=16000
            data=bytes([67,3,0,0,0,algorithm,1])
            for i in range(count):
                o=p.op[i];o.ar=15;o.rr=15;o.multiple=1;o.tl=0 if i==count-1 else 63
                data+=bytes([0x14,0xf0,0xf0,o.tl<<2,0])
            p.op[0].flags=1<<15 # BO=1; legacy operator EGT is clear.
            data+=b'\xf7'
            self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
            def tone():
                midi(h,176,0,124);midi(h,144,69,100)
                pcm=(c.c_short*8192)();render(h,pcm,4096);return list(pcm)
            expected=tone();self.assertGreater(max(map(abs,expected)),100)
            reset(h);self.assertEqual(sysex(h,data,len(data)),0)
            self.assertEqual(tone(),expected)
            self.assertEqual(initialize(48000,0,None),0)
            framed=b'\xf0'+data;self.assertEqual(send(framed,len(framed)),0)
            for message in [b'\xb0\x00\x7c',b'\x90\x45\x64']:self.assertEqual(send(message,len(message)),0)
            left=(c.c_short*4096)();right=(c.c_short*4096)();generate(left,right,4096)
            self.assertEqual(list(left),expected[::2]);self.assertEqual(list(right),expected[1::2])
            terminate()

    def test_rom_free_fallback_has_nominal_midi_octave(self):
        h=self.new();midi(h,144,69,100)
        out=(c.c_short*24000)();self.assertEqual(render(h,out,12000),0)
        x=list(out)[::2][4800:9600]
        def correlation(lag):
            a=x[:-lag];b=x[lag:]
            return sum(i*j for i,j in zip(a,b))/math.sqrt(sum(i*i for i in a)*sum(j*j for j in b))
        self.assertGreater(correlation(109),.95) # ~439 Hz, not ~879 Hz
        self.assertLess(correlation(55),0)

    def test_optional_default_banks_select_profile_and_preserve_user_overrides(self):
        sys.path.insert(0,str(ROOT/'research/fm'));from mmf_probe import fm_bytes
        operators=[dict(ar=0 if i==0 else 15,dr=0,sr=0,rr=15,sl=0,tl=0,mul=1,detune=0,wave=0,feedback=0,sustain=1) for i in range(4)]
        with tempfile.TemporaryDirectory(prefix='openma5-defaults-') as folder:
            folder=Path(folder)
            for dll in ['OpenMA5.dll','M5_EmuSmw5.dll']:shutil.copy2(BUILD/dll,folder/dll)
            for vm3,octave in [(True,2),(False,1)]:
                params=fm_bytes(dict(algorithm=0,octave=octave,operators=operators))[:16]
                record=bytes([124,0,0,0,0])+(bytes(16) if vm3 else b'')+bytes([60])+params
                # A non-FM entry must not replace a usable fallback with absent ROM.
                records=[record,bytes([124,0,1,0,1])]
                payload=b''.join(bytes(2)+(b'' if vm3 else bytes(16))+bytes([len(r)])+r for r in records)
                (folder/('ma3.vm3' if vm3 else 'ma5.vm5')).write_bytes((b'FMM3' if vm3 else b'VOM5')+struct.pack('>I',len(payload))+payload)
            (folder/'OpenMA5.ini').write_text('[banks]\nma3=ma3.vm3\nma5=ma5.vm5\n')
            env=os.environ.copy();env['OPENMA5_TEST_BUILD']=str(folder)
            proc=subprocess.run([sys.executable,str(ROOT/'tests/default_bank_worker.py')],env=env,capture_output=True,text=True,timeout=20)
            self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)

    def test_native_voice_octave_and_hardware_range_clamps(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle]);pcm=(c.c_short*96000)()
        # Measured native block-offset settings and both octave-range boundaries.
        cases=[(69,0,878.90625),(69,1,439.453125),(69,2,219.7265625),(69,3,109.86328125),
               (24,2,32.684326),(24,3,32.684326),(108,0,4183.59375),(108,1,4183.59375),
               (127,2,1567.3828125),(0,3,8.1939697)]
        for note,octave,expected in cases:
            reset(h);p=self.fm_patch();p.op[0].ar=0;p.op[1].tl=0;p.op[0].flags|=octave<<15
            self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
            midi(h,176,0,124);midi(h,144,note,100);self.assertEqual(render(h,pcm,48000),0)
            x=list(pcm)[4800::2];cross=[]
            for i in range(len(x)-1):
                if x[i]<0<=x[i+1]:cross.append(i-x[i]/(x[i+1]-x[i]))
            measured=48000*(len(cross)-1)/(cross[-1]-cross[0])
            self.assertAlmostEqual(measured,expected,delta=.12,msg=str((note,octave)))

    def test_ma3_and_ma5_packed_voice_octaves_match_native_api(self):
        sys.path.insert(0,str(ROOT/'research/fm'));sys.path.insert(0,str(ROOT/'tests'))
        from mmf_probe import fm_bytes
        from test_integration import pack7
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle])
        operators=[dict(ar=0 if i==0 else 15,dr=0,sr=0,rr=15,sl=0,tl=0,mul=1,detune=0,wave=0,feedback=0,sustain=1) for i in range(4)]
        for octave in range(4):
            p=self.fm_patch();p.op[0].ar=0;p.op[1].tl=0;p.op[0].flags|=octave<<15
            reset(h);setpatch(h,124,0,0,255,c.byref(p))
            def tone():
                midi(h,176,0,124);midi(h,144,69,100);out=(c.c_short*8192)();render(h,out,4096);return list(out)
            expected=tone()
            for version in [6,7]:
                reset(h);params=bytes([60])+fm_bytes(dict(algorithm=0,octave=octave,operators=operators))[:16]
                data=bytes([67,121,version,127,1,124,0,0,0,0])+(pack7(params) if version==6 else params)+b'\xf7'
                self.assertEqual(sysex(h,data,len(data)),0);actual=tone()
                if version==7:self.assertTrue(actual==expected)
                else:
                    scale=math.sqrt(sum(x*x for x in actual)/sum(x*x for x in expected))
                    self.assertAlmostEqual(scale,.258,delta=.015)
                    self.assertLess(max(abs(a-b*scale) for a,b in zip(actual,expected)),2)
            # VM3 and VM5 banks must preserve the same field as embedded voices.
            with tempfile.TemporaryDirectory(prefix='openma5-octave-') as folder:
                for vm3 in [False,True]:
                    params=fm_bytes(dict(algorithm=0,octave=octave,operators=operators))[:16]
                    record=bytes([124,0,0,0,0])+(bytes(16) if vm3 else b'')+bytes([60])+params
                    payload=bytes(2)+(b'' if vm3 else bytes(16))+bytes([len(record)])+record
                    bank=Path(folder)/('voice.vm3' if vm3 else 'voice.vm5')
                    bank.write_bytes((b'FMM3' if vm3 else b'VOM5')+struct.pack('>I',len(payload))+payload)
                    reset(h);self.assertEqual(loadbank(h,str(bank).encode('mbcs')),0);self.assertEqual(tone(),expected)

    def test_measured_linear_attack_and_output_level(self):
        h=self.new();p=self.fm_patch();p.op[0].ar=0;p.op[1].tl=0;p.op[1].ar=1
        self.assertEqual(setpatch(h,124,0,0,255,c.byref(p)),0)
        midi(h,176,0,124);midi(h,144,69,100)
        audio=[]
        for _ in range(110):
            pcm=(c.c_short*1920)();render(h,pcm,960);audio.extend(pcm[::2])
        def rms(t):
            v=audio[round(t*48000):round((t+.01)*48000)]
            return math.sqrt(sum(x*x for x in v)/len(v))/32768
        # Independently measured native checkpoints from baseline-v1 AR1.
        self.assertAlmostEqual(rms(.5),.03513,delta=.002)
        self.assertAlmostEqual(rms(1),.06953,delta=.002)
        self.assertAlmostEqual(rms(2.1),.143,delta=.003)

    def test_distinct_am_vibrato_gating_and_voice_reset(self):
        h=self.new();reset=bind(core,'OMA5_Reset',[Handle]);p=self.fm_patch();p.op[0].ar=0;p.op[1].tl=0
        def tone(mod):
            midi(h,176,0,124);midi(h,176,1,mod);midi(h,144,69,100)
            out=(c.c_short*24000)();render(h,out,12000);return list(out)
        setpatch(h,124,0,0,255,c.byref(p));unmodulated=tone(0);reset(h)
        p.op[1].flags=1|2|(3<<6);setpatch(h,124,0,0,255,c.byref(p))
        first=tone(0);self.assertNotEqual(first,unmodulated);reset(h)
        self.assertEqual(tone(127),first)
        midi(h,176,120,0);silence=(c.c_short*48000)();render(h,silence,24000)
        self.assertEqual(tone(127),first)
        reset(h);p.op[1].flags=1|4;setpatch(h,124,0,0,255,c.byref(p))
        self.assertEqual(tone(0),unmodulated);reset(h)
        self.assertNotEqual(tone(127),unmodulated)


if __name__=='__main__':
    unittest.main(verbosity=2)
