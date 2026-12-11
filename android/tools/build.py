"""Build JNI + plain Java APKs using pinned Android SDK tools (no Gradle downloads).

python android/tools/build.py --sdk E:/CodexDeps/openma5-android-sdk --java-home PATH
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import zipfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/'android/app/src/main'
OUT=ROOT/'build/android'

def run(args,**kwargs):
    print(' '.join(str(x) for x in args[:3]),flush=True)
    subprocess.run([str(x) for x in args],cwd=ROOT,check=True,**kwargs)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--sdk',type=Path,default=os.environ.get('ANDROID_SDK_ROOT'))
    parser.add_argument('--java-home',type=Path,default=os.environ.get('JAVA_HOME'))
    parser.add_argument('--native-only',action='store_true')
    parser.add_argument('--skip-native',action='store_true',help='Reuse already-built ABI libraries for Java/UI iteration')
    args=parser.parse_args()
    if not args.sdk or not args.java_home:parser.error('--sdk and --java-home are required')
    sdk=args.sdk.resolve();jdk=args.java_home.resolve();tools=sdk/'build-tools/35.0.0'
    ndk=sdk/'ndk/25.2.9519653';llvm=ndk/'toolchains/llvm/prebuilt/windows-x86_64/bin'
    OUT.mkdir(parents=True,exist_ok=True)
    def native(abi):
        dest=OUT/'jni'/abi;dest.mkdir(parents=True,exist_ok=True)
        target='armv7a-linux-androideabi19' if abi=='armeabi-v7a' else 'aarch64-linux-android21'
        flags=['-march=armv7-a','-mfpu=vfpv3-d16','-mfloat-abi=softfp'] if abi=='armeabi-v7a' else []
        cmd=[llvm/'clang++.exe','--target='+target,'-std=c++03','-O3','-fPIC','-fvisibility=hidden',
             '-ffp-contract=off','-fno-fast-math','-fexceptions','-frtti','-static-libstdc++','-shared',
             '-Wl,--no-undefined','-Wl,-z,relro','-Wl,-z,now','-Wl,-z,max-page-size=16384',
             '-Wl,-z,common-page-size=16384','-Wl,-soname,libopenma5_jni.so','-I'+str(ROOT/'include')]
        cmd+=flags+[APP/'cpp/player_jni.cpp',ROOT/'src/synth.cpp',ROOT/'src/formats.cpp',ROOT/'src/player.cpp',
                    '-o',dest/'libopenma5_jni.so','-lm']
        run(cmd);run([llvm/'llvm-strip.exe','--strip-unneeded',dest/'libopenma5_jni.so'])
        with (dest/'readelf.txt').open('w') as f:
            run([llvm/'llvm-readelf.exe','-h','-l','-d',dest/'libopenma5_jni.so'],stdout=f)
    if not args.skip_native:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(native,['armeabi-v7a','arm64-v8a']))
    elif not all((OUT/'jni'/abi/'libopenma5_jni.so').exists() for abi in ('armeabi-v7a','arm64-v8a')):
        parser.error('--skip-native requires both previously compiled libraries')
    if args.native_only:return
    classes=OUT/'classes';classes.mkdir(exist_ok=True)
    dex=OUT/'dex';dex.mkdir(exist_ok=True)
    resources=OUT/'resources.zip'
    run([tools/'aapt2.exe','compile','--dir',APP/'res','-o',resources])
    base=OUT/'resources.apk'
    run([tools/'aapt2.exe','link','-o',base,'-I',sdk/'platforms/android-35/android.jar',
         '--manifest',APP/'AndroidManifest.xml','--min-sdk-version','19','--target-sdk-version','35',resources])
    sources=sorted((APP/'java').rglob('*.java'))
    run([jdk/'bin/javac.exe','-source','8','-target','8','-Xlint:deprecation','-bootclasspath',sdk/'platforms/android-35/android.jar',
         '-d',classes,*sources])
    # Pass the tool JAR directly, avoiding cmd.exe's command-length and Java-home rules.
    run([jdk/'bin/java.exe','-cp',tools/'lib/d8.jar','com.android.tools.r8.D8','--min-api','19',
         '--lib',sdk/'platforms/android-35/android.jar','--output',dex,*sorted(classes.rglob('*.class'))])
    key=OUT/'openma5-test.keystore'
    if not key.exists():
        run([jdk/'bin/keytool.exe','-genkeypair','-keystore',key,'-storepass','android','-keypass','android',
             '-alias','openma5-test','-dname','CN=OpenMA5 Test Build','-keyalg','RSA','-keysize','2048',
             '-validity','10000'])
    records={}
    version=ET.parse(APP/'AndroidManifest.xml').getroot().attrib['{http://schemas.android.com/apk/res/android}versionName']
    for label,abis in [('universal',['armeabi-v7a','arm64-v8a']),('armv7',['armeabi-v7a']),('arm64',['arm64-v8a'])]:
        unsigned=OUT/(label+'-unsigned.apk');aligned=OUT/(label+'-aligned.apk');apk=OUT/('OpenMA5-'+label+'.apk')
        shutil.copy2(base,unsigned)
        with zipfile.ZipFile(unsigned,'a',compression=zipfile.ZIP_DEFLATED) as z:
            z.write(dex/'classes.dex','classes.dex')
            for abi in abis:z.write(OUT/'jni'/abi/'libopenma5_jni.so','lib/'+abi+'/libopenma5_jni.so')
        run([tools/'zipalign.exe','-f','4',unsigned,aligned])
        # Native libraries are compressed/extracted on installation (including KitKat);
        # their ELF LOAD segments themselves are 16-KiB aligned.
        run([jdk/'bin/java.exe','-jar',tools/'lib/apksigner.jar','sign','--ks',key,'--ks-key-alias','openma5-test',
             '--ks-pass','pass:android','--key-pass','pass:android','--v1-signing-enabled','true',
             '--v2-signing-enabled','true','--v3-signing-enabled','true','--out',apk,aligned])
        with (OUT/(label+'-signature.txt')).open('w') as f:
            run([jdk/'bin/java.exe','-jar',tools/'lib/apksigner.jar','verify','--verbose','--print-certs',apk],stdout=f)
        with (OUT/(label+'-manifest.txt')).open('w') as f:run([tools/'aapt.exe','dump','badging',apk],stdout=f)
        versioned=OUT/('OpenMA5-'+version+'-'+label+'.apk');shutil.copy2(apk,versioned)
        records[apk.name]={'abis':abis,'sha256':hashlib.sha256(apk.read_bytes()).hexdigest(),'bytes':apk.stat().st_size,'versioned_file':versioned.name}
    (OUT/'artifacts.json').write_text(json.dumps(records,indent=2)+'\n')
    print(json.dumps(records,indent=2),flush=True)

if __name__=='__main__':main()
