"""Exercise a private Windows player instance through real controls/audio.

No mouse/keyboard injection, global volume changes, or other app interaction.
The test score is silent; its gates still drive LED/vibro/window shake.
"""
import argparse
import ctypes as c
import hashlib
from ctypes import wintypes as W
import json
from pathlib import Path
import subprocess
import sys
import time
import wave

from test_integration import chunk,vlq,finish_mmf

ROOT=Path(__file__).resolve().parents[1]
user=c.WinDLL('user32',use_last_error=True)
user.SendMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM];user.SendMessageW.restype=c.c_ssize_t
user.PostMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM]
user.GetDlgItem.argtypes=[W.HWND,c.c_int];user.GetDlgItem.restype=W.HWND
user.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,c.c_int]
user.SetWindowTextW.argtypes=[W.HWND,W.LPCWSTR]
user.GetWindowThreadProcessId.argtypes=[W.HWND,c.POINTER(W.DWORD)]
user.GetWindowRect.argtypes=[W.HWND,c.POINTER(W.RECT)]
user.IsWindowEnabled.argtypes=[W.HWND]
user.IsWindowVisible.argtypes=[W.HWND]
user.SetForegroundWindow.argtypes=[W.HWND]
user.SetActiveWindow.argtypes=[W.HWND]
user.SetFocus.argtypes=[W.HWND]
user.AttachThreadInput.argtypes=[W.DWORD,W.DWORD,W.BOOL]
user.GetClassNameW.argtypes=[W.HWND,W.LPWSTR,c.c_int]
user.GetParent.argtypes=[W.HWND];user.GetParent.restype=W.HWND
user.GetDlgCtrlID.argtypes=[W.HWND]
user.GetMenu.argtypes=[W.HWND];user.GetMenu.restype=W.HMENU
user.GetMenuState.argtypes=[W.HMENU,W.UINT,W.UINT]
CALLBACK=c.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
user.EnumWindows.argtypes=[CALLBACK,W.LPARAM]
user.EnumChildWindows.argtypes=[W.HWND,CALLBACK,W.LPARAM]


def text(hwnd):
    out=c.create_unicode_buffer(1024);user.GetWindowTextW(hwnd,out,len(out));return out.value


def windows(pid):
    found=[]
    @CALLBACK
    def visit(hwnd,_):
        value=W.DWORD();user.GetWindowThreadProcessId(hwnd,c.byref(value))
        if value.value==pid:found.append(hwnd)
        return True
    user.EnumWindows(visit,0);return found


def descendants(parent):
    found=[]
    @CALLBACK
    def visit(hwnd,_):found.append(hwnd);return True
    user.EnumChildWindows(parent,visit,0);return found


def classname(hwnd):
    value=c.create_unicode_buffer(128);user.GetClassNameW(hwnd,value,len(value));return value.value


def filename_edit(dialog):
    # Modern Explorer dialogs nest the filename Edit inside a ComboBox;
    # older common dialogs expose edt1 (1152) directly.
    for h in descendants(dialog):
        if user.IsWindowVisible(h) and classname(h)=='Edit' and (user.GetDlgCtrlID(h)==1152 or classname(user.GetParent(h))=='ComboBox'):
            return h
    return None


def wait(fn,timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        value=fn()
        if value:return value
        time.sleep(.025)
    raise AssertionError('Timed out: '+getattr(fn,'__name__',str(fn)))


def fixture():
    prefix=b'\x43\x79\x07\x7f'
    messages=[prefix+b'\x7f\xf7',prefix+bytes([1,124,0,0,0,0])+bytes(17)+b'\xf7']
    setup=b''.join(b'\xf0'+vlq(len(m))+m for m in messages)
    seq=b'\0\xb0\0\x7c\0\xc0\0\0\xb0\x07\0'
    seq+=vlq(250)+b'\x90\x3c\x64'+vlq(375)
    seq+=vlq(750)+b'\x90\x3c\x64'+vlq(375)
    seq+=vlq(500)+b'\xff\x2f\0'
    return finish_mmf(chunk(b'MTR\x06',bytes([2,0,2,2,0x30])+bytes(15)+chunk(b'Mtsu',setup)+chunk(b'Mtsq',seq)))


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--config',default='Release');args=ap.parse_args()
    out=ROOT/'research/gui/validation';out.mkdir(parents=True,exist_ok=True)
    path=out/'Silent LED + Vibro - проверка.mmf';path.write_bytes(fixture())
    midi=out/'Open dialog MIDI.mid'
    track=b'\0\x90\x3c\0'+vlq(4800)+b'\xff\x2f\0'
    midi.write_bytes(chunk(b'MThd',bytes([0,0,0,1,1,0xe0]))+chunk(b'MTrk',track))
    exe=ROOT/'build'/args.config/'OpenMA5Player.exe'
    p=subprocess.Popen([str(exe),str(path)],cwd=exe.parent)
    results=[]
    def passed(name):results.append(name);print('PASS:',name,flush=True)
    try:
        hwnd=wait(lambda:next((h for h in windows(p.pid) if 'OpenMA5 Player' in text(h)),None))
        ctl=lambda n:user.GetDlgItem(hwnd,n)
        status=lambda:text(ctl(107))
        send=lambda n:user.PostMessageW(hwnd,0x111,n,0)
        pos=lambda:user.SendMessageW(ctl(104),0x400,0,0)
        def seek(fraction):
            user.SendMessageW(hwnd,0x114,5,ctl(104))
            user.SendMessageW(ctl(104),0x405,1,round(fraction*10000))
            user.SendMessageW(hwnd,0x114,8,ctl(104))
        def rect():
            r=W.RECT();user.GetWindowRect(hwnd,c.byref(r));return (r.left,r.top)
        def devices(on):return text(ctl(108))==('LED on' if on else 'LED off') and text(ctl(109))==('Vibro on' if on else 'Vibro off')
        def render_song(source,label,playing=False):
            destination=out/(args.config+'-'+label+'-render-\u0442\u0435\u0441\u0442.wav')
            oracle=out/(args.config+'-'+label+'-oracle.wav')
            for f in (destination,oracle):
                if f.exists():f.unlink()
            def save():
                send(211)
                dialog=wait(lambda:next((h for h in windows(p.pid) if text(h)=='Render to WAV (choose a new filename)'),None))
                edit=wait(lambda:filename_edit(dialog));assert user.SetWindowTextW(edit,'')
                for character in str(destination):user.SendMessageW(edit,0x102,ord(character),1)
                button=wait(lambda:next((h for h in descendants(dialog) if user.IsWindowVisible(h) and classname(h)=='Button' and user.GetDlgCtrlID(h)==1),None))
                current=c.windll.kernel32.GetCurrentThreadId();owner=user.GetWindowThreadProcessId(dialog,None)
                user.AttachThreadInput(current,owner,True)
                try:
                    user.SetActiveWindow(dialog);user.SetFocus(edit);user.PostMessageW(button,0xf5,0,0)
                finally:user.AttachThreadInput(current,owner,False)
            before=pos();save();wait(lambda:status()=='WAV saved')
            if playing:assert pos()>=before and text(ctl(102))=='Pause'
            else:assert abs(pos()-before)<10 and text(ctl(102))=='Play'
            with wave.open(str(destination),'rb') as wav:
                assert (wav.getnchannels(),wav.getsampwidth(),wav.getframerate())==(2,2,48000)
                assert wav.getnframes()==(8 if source==path else 7)*48000
            subprocess.run([str(exe.parent/'openma5.exe'),'--render',str(source),str(oracle)],check=True,capture_output=True)
            assert destination.read_bytes()==oracle.read_bytes()
            original=destination.read_bytes();save()
            dialog=wait(lambda:next((h for h in windows(p.pid) if h!=hwnd and classname(h)=='#32770' and text(h)=='OpenMA5 Player'),None))
            wait(lambda:any('existing files are not overwritten' in text(h) for h in descendants(dialog)))
            button=wait(lambda:next((h for h in descendants(dialog) if user.IsWindowVisible(h) and classname(h)=='Button' and text(h).replace('&','')=='OK'),None))
            user.PostMessageW(button,0xf5,0,0)
            try:wait(lambda:status()=='Could not render WAV' and user.IsWindowEnabled(hwnd))
            except AssertionError:raise AssertionError((status(),bool(user.IsWindowEnabled(hwnd)),[(text(h),classname(h)) for h in windows(p.pid)]))
            assert destination.read_bytes()==original
            passed(label.upper()+' WAV render / Unicode output / CLI equivalence / no overwrite')
        wait(lambda:status()=='Playing' and text(ctl(102))=='Pause')
        assert text(ctl(105))==path.name;assert '0:06' in text(ctl(106));passed('Unicode path / command-line autoplay and duration')
        wait(lambda:devices(True));passed('Autoplay and synchronized LED/vibro gates')
        send(102);wait(lambda:status()=='Paused');wait(lambda:devices(False));time.sleep(.12);at=pos();time.sleep(.25)
        assert abs(pos()-at)<10;passed('Pause freezes audio position and clears indicators')
        seek(.52);wait(lambda:status()=='Paused' and 5100<pos()<5300);assert devices(False);passed('Seek while paused preserves pause')
        send(102);wait(lambda:status()=='Playing');wait(lambda:devices(True));passed('Resume after seek restores later score gate')
        send(205) # Shake window on vibro.
        seek(.70);wait(lambda:status()=='Playing' and 6900<pos()<7800 and devices(True))
        time.sleep(.06)
        anchor=rect();positions=set()
        for _ in range(12):positions.add(rect());time.sleep(.025)
        assert len(positions)>1;assert max(abs(x-anchor[0]) for x,y in positions)<=6
        send(102);wait(lambda:status()=='Paused');time.sleep(.1);still=rect();time.sleep(.1);assert rect()==still;passed('Vibro shake is bounded and stops on pause')
        send(205);send(103);wait(lambda:status()=='Stopped' and pos()==0);assert devices(False);passed('Stop rewinds / clears indicators')
        render_song(path,'mmf')
        send(204) # Loop off.
        seek(.95);wait(lambda:status()=='Ready' and pos()>9400)
        send(102);wait(lambda:status()=='Finished' and text(ctl(102))=='Play' and devices(False),timeout=6);passed('One-shot drains audio and finishes')
        send(101)
        dialog=wait(lambda:next((h for h in windows(p.pid) if text(h)=='Open MMF or MIDI'),None))
        edit=wait(lambda:filename_edit(dialog));assert user.SetWindowTextW(edit,'')
        # WM_CHAR follows the edit control's normal notification path; modern
        # Explorer dialogs can cache values set by WM_SETTEXT alone.
        for character in str(midi):user.SendMessageW(edit,0x102,ord(character),1)
        button=wait(lambda:next((h for h in descendants(dialog) if user.IsWindowVisible(h) and classname(h)=='Button' and user.GetDlgCtrlID(h)==1),None))
        current=c.windll.kernel32.GetCurrentThreadId();owner=user.GetWindowThreadProcessId(dialog,None)
        user.AttachThreadInput(current,owner,True)
        try:
            user.SetActiveWindow(dialog);user.SetFocus(edit)
            user.PostMessageW(button,0xf5,0,0)
        finally:user.AttachThreadInput(current,owner,False)
        try:wait(lambda:text(ctl(105))==midi.name and status()=='Playing' and text(ctl(102))=='Pause')
        except AssertionError:
            details=[{'hwnd':int(h),'class':classname(h),'id':user.GetDlgCtrlID(h),'text':text(h)} for h in descendants(dialog)]
            (out/'dialog-debug.json').write_text(json.dumps({'controls':details,'status':status(),'file':text(ctl(105))},indent=2))
            raise
        wait(lambda:pos()>0);passed('Open file button / native file dialog / MIDI autoplay')
        render_song(midi,'midi',playing=True)
        send(102);wait(lambda:status()=='Paused');render_song(midi,'midi-paused')
        send(102);wait(lambda:status()=='Playing');passed('Render preserves paused playback state')
        send(103);wait(lambda:status()=='Stopped' and pos()==0)
        # Latest seek wins, then close during playback without leaving a worker.
        for f in (.2,.7,.4):seek(f)
        wait(lambda:status()=='Ready' and 3900<pos()<4100);passed('Rapid seek cancellation')
        user.PostMessageW(hwnd,0x100,32,0);wait(lambda:status()=='Playing');passed('Space accelerator')
        for f in (.2,.7,.4):seek(f)
        wait(lambda:status()=='Playing' and 3900<pos()<5000);passed('Rapid seek preserves Playing')
        send(102);wait(lambda:status()=='Paused')
        for f in (.6,.2,.3):seek(f)
        wait(lambda:status()=='Paused' and 2900<pos()<3100);passed('Rapid seek preserves Paused')
        send(102);wait(lambda:status()=='Playing')
        user.PostMessageW(hwnd,0x10,0,0);assert p.wait(timeout=5)==0;passed('Clean shutdown while playing')
        hashes={name:hashlib.sha256((exe.parent/name).read_bytes()).hexdigest() for name in ('OpenMA5Player.exe','OpenMA5.dll')}
        (out/(args.config+'-gui.json')).write_text(json.dumps({'checks':results,'exit_code':p.returncode,'sha256':hashes},indent=2)+'\n')
    finally:
        if p.poll() is None:
            for h in windows(p.pid):user.PostMessageW(h,0x10,0,0)
            try:p.wait(timeout=3)
            except subprocess.TimeoutExpired:p.kill();p.wait()


if __name__=='__main__':main()
