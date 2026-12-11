"""Exercise the vibration APK on the isolated API-19 emulator, never a phone."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'build/android/kitkat'
sys.path.insert(0,str(ROOT/'tests'));from test_integration import mmf,chunk,vlq,finish_mmf
parser=argparse.ArgumentParser();parser.add_argument('--serial',default='emulator-5580');args=parser.parse_args()
def adb(*values):
 p=subprocess.run(['adb','-s',args.serial,*values],capture_output=True,check=True,timeout=30)
 return p.stdout.replace(b'\r\r\n',b'\n')
assert args.serial in ('emulator-5580','127.0.0.1:5581')
assert adb('shell','getprop','ro.kernel.qemu').strip()==b'1','Not the task emulator'
base=mmf([]);track=base[16:-2];p=track.index(b'Mtsq');head=bytearray(track[:p]);head[4]=0x20
seq=b'\0\xb0\0\x7c\0\xc0\0\0\xb0\x07\x64\0\x90\x3c\x64'+vlq(1500)+vlq(2500)+b'\xff\x2f\0'
fixture=OUT/'vibro-test.mmf';fixture.write_bytes(finish_mmf(chunk(b'MTR\x06',bytes(head)+chunk(b'Mtsq',seq))))
apk=ROOT/'build/android/OpenMA5-universal.apk';adb('install','-r',str(apk))
adb('shell','input','keyevent','82');adb('shell','settings','put','system','screen_off_timeout','1800000')
adb('shell','mkdir','-p','/sdcard/Download');adb('push',str(fixture),'/sdcard/Download/vibro-test.mmf')
prefs=ET.fromstring(adb('shell','cat','/data/data/org.openma5.player/shared_prefs/player.xml'))
old=next(n.text for n in prefs.findall('string') if n.attrib.get('name')=='uri')
uri=old.rsplit('%2F',1)[0]+'%2Fvibro-test.mmf'
adb('shell','am','start','-n','org.openma5.player/.MainActivity','-a','android.intent.action.VIEW','-d',uri,'-t','audio/vnd.yamaha.smaf','-f','1')
adb('shell','am','startservice','-n','org.openma5.player/.PlaybackService','-a','org.openma5.player.PLAY',
    '--es','uri',uri,'--ei','rate','32000','--ei','fm','16','--ei','pcm','16','--ez','loop','true')
time.sleep(2)
adb('shell','screencap','-p','/data/local/tmp/vibro.png');adb('pull','/data/local/tmp/vibro.png',str(OUT/'vibration-playing.png'))
audio=adb('shell','dumpsys','media.audio_flinger').decode('utf-8','replace');(OUT/'vibration-audio.txt').write_text(audio)
power_on=adb('shell','dumpsys','power').decode('utf-8','replace');(OUT/'vibration-power-on.txt').write_text(power_on)
permission=adb('shell','dumpsys','package','org.openma5.player').decode('utf-8','replace')
assert 'android.permission.VIBRATE' in permission
hardware=adb('shell','service','call','vibrator','1').decode('utf-8','replace')
(OUT/'vibration-hardware.txt').write_text(hardware)
adb('shell','am','startservice','-n','org.openma5.player/.PlaybackService','-a','org.openma5.player.TOGGLE')
adb('shell','uiautomator','dump','/data/local/tmp/vibro.xml');data=adb('shell','cat','/data/local/tmp/vibro.xml')
(OUT/'vibration-paused.xml').write_bytes(data);texts=[n.attrib.get('text','') for n in ET.fromstring(data).iter('node')]
assert 'PAUSED' in texts and 'vibro-test.mmf' in texts,texts
assert any('Vibro' in t and '\u25cf' in t for t in texts),'Fixture did not expose its vibro gate'
power_paused=adb('shell','dumpsys','power').decode('utf-8','replace');(OUT/'vibration-power-paused.txt').write_text(power_paused)
def vibrator_active(text):return '*vibrator*' in text or 'VibratorService' in text
assert vibrator_active(power_on),'The platform vibrator did not acquire its active-pattern wake lock'
assert not vibrator_active(power_paused),'The platform vibrator remained active after Pause'
errors=adb('logcat','-d','-v','brief','AndroidRuntime:E','linker:E','*:S').decode('utf-8','replace')
assert 'FATAL EXCEPTION' not in errors and 'UnsatisfiedLinkError' not in errors,errors
adb('shell','am','startservice','-n','org.openma5.player/.PlaybackService','-a','org.openma5.player.STOP')
report={'apk_sha256':hashlib.sha256(apk.read_bytes()).hexdigest(),'android':adb('shell','getprop','ro.build.version.release').decode().strip(),
        'update_installed':True,'vibrate_permission':True,'vibro_score_playback_and_pause':True,
        'no_runtime_or_linker_errors':True,'hardware_report':hardware.strip(),
        'platform_vibrator_started_and_cancelled':True,
        'physical_motor_tested':False,'host_gate_tests':'device-tests/results.log'}
(OUT/'vibration-runtime.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
