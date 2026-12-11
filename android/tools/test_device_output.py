"""Run device-output behavior tests with the host JDK, without physical vibration."""
import argparse
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser();parser.add_argument('--java-home',type=Path,required=True);args=parser.parse_args()
dest=ROOT/'build/android/device-tests';dest.mkdir(parents=True,exist_ok=True)
source=ROOT/'android/app/src/main/java/org/openma5/player'
subprocess.run([str(args.java_home/'bin/javac.exe'),'--release','8','-d',str(dest),
                str(source/'ScoreVibration.java'),str(source/'DeviceTimeline.java'),str(ROOT/'android/tests/DeviceOutputTest.java')],check=True)
result=subprocess.run([str(args.java_home/'bin/java.exe'),'-cp',str(dest),'org.openma5.player.DeviceOutputTest'],capture_output=True,text=True,check=True)
(dest/'results.log').write_text(result.stdout+result.stderr);print(result.stdout,end='')
