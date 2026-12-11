"""Isolated x86 optional-bank configuration regression (called by test_dll)."""
import ctypes as c
import math
from test_dll import core,bind,Handle,create,destroy,midi,render,setpatch,Patch

h=Handle();assert create(48000,c.byref(h))==0
reset=bind(core,'OMA5_Reset',[Handle]);sysex=bind(core,'OMA5_SendSysex',[Handle,c.c_char_p,c.c_uint])
def frequency():
    out=(c.c_short*24000)();assert render(h,out,12000)==0
    x=list(out)[1000::2];cross=[]
    for i in range(len(x)-1):
        if x[i]<0<=x[i+1]:cross.append(i-x[i]/(x[i+1]-x[i]))
    return 48000*(len(cross)-1)/(cross[-1]-cross[0])
try:
    midi(h,144,69,100);assert abs(frequency()-439.453125)<.2
    data=bytes([67,121,6,127,127,247]);assert sysex(h,data,len(data))==0
    midi(h,144,69,100);assert abs(frequency()-219.7265625)<.2
    reset(h);p=Patch();p.size=c.sizeof(p);p.sample_rate=16000;p.drum_key=60
    for op in p.op:op.ar=15;op.rr=15;op.multiple=1;op.flags=1
    p.op[0].ar=0;assert setpatch(h,0,0,0,255,c.byref(p))==0
    midi(h,144,69,100);assert abs(frequency()-878.90625)<.2
finally:destroy(h)
