"""Call ATS's bank parsers in a task-owned ATS process, without replacing files.

Local research only: pinned executable, x86 addresses, ephemeral input/objects.
The target must be an ATS instance started specifically for this experiment.
"""
import argparse
import ctypes as c
from ctypes import wintypes as W
import hashlib
import json
from pathlib import Path
import struct
import psutil

EXPECTED = 'd9785db3b9dd8f24aa3e69ecec5d94c8'  # MD5 from the analyzed executable


class Remote:
    def __init__(self,pid):
        p = psutil.Process(pid)
        self.path = Path(p.exe())
        if self.path.name.lower()!='ma5_ats.exe' or hashlib.md5(self.path.read_bytes()).hexdigest()!=EXPECTED:
            raise ValueError('Not the pinned, analyzed ATS executable')
        k = self.k = c.WinDLL('kernel32',use_last_error=True)
        k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];k.OpenProcess.restype=W.HANDLE
        k.VirtualAllocEx.argtypes=[W.HANDLE,c.c_void_p,c.c_size_t,W.DWORD,W.DWORD];k.VirtualAllocEx.restype=c.c_void_p
        k.WriteProcessMemory.argtypes=[W.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.c_void_p]
        k.ReadProcessMemory.argtypes=[W.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.c_void_p]
        k.CreateRemoteThread.argtypes=[W.HANDLE,c.c_void_p,c.c_size_t,c.c_void_p,c.c_void_p,W.DWORD,c.c_void_p]
        k.CreateRemoteThread.restype=W.HANDLE
        k.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD]
        k.CloseHandle.argtypes=[W.HANDLE]
        k.VirtualFreeEx.argtypes=[W.HANDLE,c.c_void_p,c.c_size_t,W.DWORD]
        self.h=k.OpenProcess(0x43a,False,pid)
        if not self.h:raise c.WinError(c.get_last_error())
        self.allocations=[]

    def alloc(self,data=b'',size=0):
        a=self.k.VirtualAllocEx(self.h,None,max(size,len(data),1),0x3000,0x40)
        if not a or a>=2**32:raise c.WinError(c.get_last_error())
        self.allocations.append(a)
        if data and not self.k.WriteProcessMemory(self.h,a,data,len(data),None):raise c.WinError(c.get_last_error())
        return a

    def read(self,a,n):
        b=c.create_string_buffer(n)
        if not self.k.ReadProcessMemory(self.h,a,b,n,None):raise c.WinError(c.get_last_error())
        return b.raw

    def run(self,code):
        start=self.alloc(b'\x53\x56\x57'+code+b'\x5f\x5e\x5b\xc2\x04\0')
        thread=self.k.CreateRemoteThread(self.h,None,0,start,None,0,None)
        if not thread:raise c.WinError(c.get_last_error())
        wait=self.k.WaitForSingleObject(thread,10000)
        self.k.CloseHandle(thread)
        if wait:raise RuntimeError('Native parser did not return; leave allocations intact')

    def close(self):
        for a in self.allocations:self.k.VirtualFreeEx(self.h,a,0,0x8000)
        self.k.CloseHandle(self.h)


def imm(n):return struct.pack('<I',n)
def call(fn,this,args=()):
    return b''.join(b'\x68'+imm(a) for a in reversed(args))+b'\xb9'+imm(this)+b'\xb8'+imm(fn)+b'\xff\xd0'
def save(a):return b'\xa3'+imm(a)


def probe(pid,path):
    data=path.read_bytes();r=Remote(pid)
    try:
        result=r.alloc(size=4096);blob=r.alloc(data);obj=r.alloc(size=64)
        voices=r.alloc(size=16);waves=r.alloc(size=16)
        if data[:4]==b'VOM5':
            code=call(0x489bd0,obj,(blob,len(data)))+save(result)
            code+=call(0x48b8a0,voices)+call(0x489f50,obj,(voices,))+save(result+4)
            code+=call(0x48b8a0,waves)
            # ECX = loader's WVM5 chunk, parse into the wave collection.
            code+=b'\xb9'+imm(obj)+b'\x8b\x49\x0c'+b'\x68'+imm(waves)+b'\xb8'+imm(0x48c8d0)+b'\xff\xd0'+save(result+8)
            r.run(code)
            rc=struct.unpack('<3I',r.read(result,12))
            count=struct.unpack('<I',r.read(voices+8,4))[0]
            wc=struct.unpack('<I',r.read(waves+8,4))[0]
            return dict(container=rc[0],voices=rc[1],waves=rc[2],voice_count=count,wave_count=wc)
        if data[:4]!=b'FMM3':raise ValueError('Unsupported bank')
        # Native VM3 record-header validation (503900), not OpenMA5's parser.
        end=8+int.from_bytes(data[4:8],'big');pos=8;count=0;code=b''
        while pos<end:
            code+=call(0x4fda50,obj,(blob+pos,))+call(0x503900,obj)+save(result+count*4)
            pos+=3+data[pos+2];count+=1
        if count>1024:raise ValueError('Probe result buffer too small')
        r.run(code)
        rc=struct.unpack('<%dI' % count,r.read(result,count*4))
        return dict(voice_count=count,valid_headers=sum((v & 255)==1 for v in rc),bad=[i for i,v in enumerate(rc) if (v & 255)!=1])
    finally:
        r.close()


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('pid',type=int);ap.add_argument('bank',type=Path)
    args=ap.parse_args();print(json.dumps(probe(args.pid,args.bank),indent=2))
