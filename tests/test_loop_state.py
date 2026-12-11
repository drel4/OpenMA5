"""Loop controller snapshots compared to explicitly unrolled score events (x86)."""
import ctypes as c
import math
import struct
import unittest
from test_dll import core,Handle,Patch,bind,create,destroy,setpatch,setwave,render,device_state
from test_integration import mmf,chunk,vlq,finish_mmf

load=bind(core,'OMA5_LoadSongMemory',[Handle,c.c_char_p,c.c_uint])
start=bind(core,'OMA5_Start',[Handle])
loop=bind(core,'OMA5_StartLooped',[Handle])
wide=bind(core,'OMA5_Render24',[Handle,c.POINTER(c.c_ubyte),c.c_uint])

def exclusive(body):return b'\xf0'+vlq(len(body))+body
INITIAL=[b'\xb0\x00\x7c',b'\xb0\x20\0',b'\xc0\0',b'\xb0\x07\x64',
         b'\xb0\x0b\x7f',b'\xb0\x0a\x40',b'\xb0\x01\0',b'\xb0\x40\0',
         b'\xb0\x0f\x02',b'\xb0\x65\x7f',b'\xb0\x64\x7f',b'\xb0\x7f\0',b'\xe0\0\x40',
         exclusive(bytes([67,121,7,127,0,100,247])),exclusive(bytes([127,127,4,1,0,127,247]))]

def fixture(changes,unrolled=False,zero=False,gate=90):
    base=mmf([]);track=base[16:-2];p=track.index(b'Mtsq')
    header=bytearray(track[:p]);header[4]=0x10 # LED gates must survive restoring controllers.
    events=[(0,msg) for msg in INITIAL] if not zero else []
    offset=0 if zero else 25
    # Delay the note so the release tail is exposed across the next boundary.
    for repeat in range(4 if unrolled else 1):
        at=offset+repeat*100
        if repeat:events.extend((at,msg) for msg in INITIAL)
        events.append((at+25,b'\x90\x3c\x64'+vlq(gate)))
        events.extend((at+60,msg) for msg in changes)
    end=offset+(400 if unrolled else 100)
    events.append((end,b'\xff\x2f\0'))
    seq=b'';previous=0
    for t,msg in sorted(events,key=lambda x:x[0]):seq+=vlq(t-previous)+msg;previous=t
    data=chunk(b'MTR\x06',bytes(header)+chunk(b'Mtsq',seq))
    # Both first passes apply identical excluded pre-roll without rendering it.
    phrase=chunk(b'OPDA',chunk(b'Pro\x05',struct.pack('>III',0,offset,end)))
    return finish_mmf(phrase+data)

class LoopState(unittest.TestCase):
    def capture(self,data,looped,block=317,bits=16,frames=72000):
        h=Handle();self.assertEqual(create(48000,c.byref(h)),0);self.addCleanup(destroy,h)
        self.assertEqual(load(h,data,len(data)),0)
        self.assertEqual((loop if looped else start)(h),0)
        # Setup has already run in excluded pre-roll (or at loop start zero).
        for program,value in ((0,5000),(1,0)):
            samples=(c.c_short*64)(*[round(value*math.sin(i*2*math.pi/64)) for i in range(64)])
            setwave(h,program,samples,64)
            p=Patch();p.size=c.sizeof(p);p.type=1;p.drum_key=60;p.sample_rate=16000
            p.wave_id=program;p.loop_end=64;p.op[0].ar=15;p.op[0].rr=3;p.op[0].flags=1
            setpatch(h,124,0,program,255,c.byref(p))
        audio=bytearray();states=[];remaining=frames
        while remaining:
            n=min(block,remaining)
            if bits==24:
                out=(c.c_ubyte*(n*6))();self.assertEqual(wide(h,out,n),0)
            else:
                out=(c.c_short*(n*2))();self.assertEqual(render(h,out,n),0)
            audio.extend(bytes(out));value=c.c_uint();device_state(h,c.byref(value));states.append(value.value)
            remaining-=n
        return audio,states

    def check_unrolled(self,changes,bits=16,gate=90):
        actual=self.capture(fixture(changes,gate=gate),True,bits=bits)
        expected=self.capture(fixture(changes,True,gate=gate),False,bits=bits)
        self.assertTrue(any(actual[0]));self.assertTrue(actual==expected,"Looped audio/gates differ from explicitly restored unrolled score")
        self.assertEqual(actual[0],self.capture(fixture(changes,gate=gate),True,1024,bits)[0])

    def test_program_bank_and_pan_restore_before_repeat_notes(self):
        self.check_unrolled([b'\xc0\x01',b'\xb0\0\0',b'\xb0\x20\x03',b'\xb0\x0a\x7f'])

    def test_bend_range_modulation_volume_expression_and_master_restore(self):
        self.check_unrolled([b'\xb0\x07\x20',b'\xb0\x0b\x40',b'\xb0\x01\x7f',
                            b'\xb0\x65\0',b'\xb0\x64\0',b'\xb0\x06\x0c',b'\xe0\0\x7f',
                            exclusive(bytes([67,121,7,127,0,64,247])),
                            exclusive(bytes([127,127,4,1,0,64,247]))])

    def test_pedal_up_restoration_releases_held_gates_without_resetting_tail(self):
        self.check_unrolled([b'\xb0\x40\x7f'],gate=50)

    def test_zero_start_restores_unwritten_controller_defaults(self):
        def source(unrolled):
            events=[]
            for r in range(4 if unrolled else 1):
                if r:events.extend((r*100,msg) for msg in (b'\xb0\x07\x64',b'\xb0\x0a\x40',b'\xb0\x0b\x7f'))
                events.append((r*100+25,b'\x90\x3c\x64'+vlq(25)))
                events.extend((r*100+60,msg) for msg in (b'\xb0\x07\0',b'\xb0\x0a\0',b'\xb0\x0b\x20'))
            events.append((400 if unrolled else 100,b'\xff\x2f\0'))
            seq=b'';previous=0
            for t,msg in events:seq+=vlq(t-previous)+msg;previous=t
            return finish_mmf(chunk(b'MTR\x06',bytes([2,0,2,2])+bytes(16)+chunk(b'Mtsq',seq)))
        actual=self.capture(source(False),True)
        self.assertTrue(actual==self.capture(source(True),False),"Unwritten defaults leaked from the previous loop")
        self.assertTrue(any(actual[0][24000*4:30000*4]))

    def test_controller_restore_is_identical_for_packed_24_bit_output(self):
        self.check_unrolled([b'\xb0\x0b\x20',b'\xb0\x0a\x7f',b'\xe0\0\x7f'],24)

    def test_initial_event_order_keeps_note_patch_before_same_frame_program_change(self):
        # The first note must use program 0, then PC1 is written at that same
        # frame. Saving state AFTER boundary events would break the next pass.
        events=[(0,msg) for msg in INITIAL]+[(25,b'\x90\x3c\x64'+vlq(50)),(25,b'\xc0\x01'),(100,b'\xff\x2f\0')]
        def source(unrolled):
            seq=b'';previous=0;all_events=[]
            for r in range(3 if unrolled else 1):
                all_events.extend((t+r*100,msg) for t,msg in events if t!=100)
            all_events.append((300 if unrolled else 100,b'\xff\x2f\0'))
            for t,msg in all_events:seq+=vlq(t-previous)+msg;previous=t
            header=bytes([2,0,2,2])+bytes(16)
            return finish_mmf(chunk(b'MTR\x06',header+chunk(b'Mtsq',seq)))
        self.assertEqual(self.capture(source(False),True,frames=48000)[0],self.capture(source(True),False,frames=48000)[0])

if __name__=='__main__':unittest.main(verbosity=2)
