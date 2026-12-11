"""Silent WinMM-output/lifecycle regression. Patches only this process's IAT.

No audio driver is opened. Original DLL files and their code are not modified.
"""
import ctypes as c,struct,time
from test_dll import compat,bind,initialize,terminate
from test_integration import mmf,chunk,finish_mmf
assert c.sizeof(c.c_void_p)==4
class Header(c.Structure):
    _fields_=[('data',c.c_void_p),('length',c.c_uint),('recorded',c.c_uint),('user',c.c_uint),
              ('flags',c.c_uint),('loops',c.c_uint),('next',c.c_void_p),('reserved',c.c_uint)]
captured=[];counts={'open':0,'close':0,'prepare':0,'unprepare':0};fail_open=False
@c.WINFUNCTYPE(c.c_uint,c.c_void_p,c.c_uint,c.c_void_p,c.c_uint,c.c_uint,c.c_uint)
def open_(handle,device,fmt,callback,instance,flags):
    counts['open']+=1
    if fail_open:return 5
    assert struct.unpack('<HHI',c.string_at(fmt,8))==(1,2,48000)
    c.c_uint.from_address(handle).value=0x1234;return 0
@c.WINFUNCTYPE(c.c_uint,c.c_void_p,c.POINTER(Header),c.c_uint)
def prepare(handle,hdr,size):counts['prepare']+=1;hdr.contents.flags|=2;return 0
@c.WINFUNCTYPE(c.c_uint,c.c_void_p,c.POINTER(Header),c.c_uint)
def write(handle,hdr,size):
    captured.append(c.string_at(hdr.contents.data,hdr.contents.length))
    hdr.contents.flags=(hdr.contents.flags|1)&~16;time.sleep(.005);return 0
@c.WINFUNCTYPE(c.c_uint,c.c_void_p,c.POINTER(Header),c.c_uint)
def unprepare(handle,hdr,size):counts['unprepare']+=1;hdr.contents.flags&=~2;return 0
@c.WINFUNCTYPE(c.c_uint,c.c_void_p)
def reset(handle):return 0
@c.WINFUNCTYPE(c.c_uint,c.c_void_p)
def close(handle):counts['close']+=1;return 0
callbacks={'waveOutOpen':open_,'waveOutPrepareHeader':prepare,'waveOutWrite':write,
           'waveOutUnprepareHeader':unprepare,'waveOutReset':reset,'waveOutClose':close}
base=compat._handle
u32=lambda address:c.c_uint.from_address(address).value
nt=base+u32(base+0x3c);optional=nt+24;descriptor=base+u32(optional+104)
protect=c.windll.kernel32.VirtualProtect;protect.argtypes=[c.c_void_p,c.c_size_t,c.c_uint,c.POINTER(c.c_uint)]
patched=set()
while u32(descriptor+12):
    if c.string_at(base+u32(descriptor+12)).lower()==b'winmm.dll':
        original=base+u32(descriptor);iat=base+u32(descriptor+16);index=0
        while u32(original+index*4):
            name=c.string_at(base+u32(original+index*4)+2).decode()
            if name in callbacks:
                target=iat+index*4;old=c.c_uint();assert protect(target,4,4,c.byref(old))
                c.c_uint.from_address(target).value=c.cast(callbacks[name],c.c_void_p).value
                assert protect(target,4,old.value,c.byref(c.c_uint()));patched.add(name)
            index+=1
    descriptor+=20
assert patched==set(callbacks),patched
assert initialize(48000,7,c.c_void_p(0xdead0001))==0
init=bind(compat,'MaSound_Initialize',[]);create=bind(compat,'MaSound_Create',[c.c_int])
load=bind(compat,'MaSound_Load',[c.c_int,c.c_void_p,c.c_uint,c.c_int,c.c_void_p,c.c_int])
open_song=bind(compat,'MaSound_Open',[c.c_int]*4);standby=bind(compat,'MaSound_Standby',[c.c_int]*3)
start=bind(compat,'MaSound_Start',[c.c_int]*4);control=bind(compat,'MaSound_Control',[c.c_int,c.c_int,c.c_int,c.c_void_p,c.c_int])
assert init()==0 and create(0x12340001)==1
source=mmf([(0,b'\x90\x3c\x7f\x32')]);source=finish_mmf(chunk(b'OPDA',chunk(b'Pro\x05',struct.pack('>III',0,0,50)))+source[8:-2])
slot=load(1,source,len(source),0x12340001,None,0);assert slot==1
assert open_song(1,slot,0x12340000,0)==0 and standby(1,slot,0)==0
assert start(1,slot,2,0)==0
deadline=time.monotonic()+3
while control(1,slot,6,None,0)==4 and time.monotonic()<deadline:time.sleep(.005)
assert control(1,slot,6,None,0)==3,'Playback did not complete'
assert control(1,slot,4,None,0)==200
assert any(any(block) for block in captured),'No audio generated into fake WinMM'
assert terminate()==0
assert counts['prepare']==counts['unprepare']==4 and counts['close']==1,counts
fail_open=True
assert initialize(48000,7,c.c_void_p(1))==-3
assert terminate()==0
print('PASS: fake WinMM output, two-repeat file playback, completion, byte/word ABI, teardown and device-open failure; no audio hardware used')
