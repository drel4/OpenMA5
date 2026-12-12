"""Package tested Win32 binaries, the universal Android APK and buildable source."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import zipfile

ROOT=Path(__file__).resolve().parents[1]
DEST=ROOT/'package'
WINDOWS=('openma5.exe','OpenMA5.dll','M5_EmuSmw5.dll','OpenMA5Player.exe')
SOURCE_DIRS=('src','include','android','docs','tests','examples','tools','.github','banks')
SOURCE_SUFFIXES={'.cpp','.c','.h','.inc','.def','.java','.xml','.py','.md','.txt','.sh','.bat','.json','.yml','.yaml','.vm3','.vm5'}
ROOT_FILES=('README.md','LICENSE','NOTICE.md','CONTRIBUTING.md','.gitignore','.gitattributes','OpenMA5.sln','OpenMA5.vcxproj','OpenMA5Player.vcxproj',
            'OpenMA5Core.vcxproj','OpenMA5Compat.vcxproj','OpenMA5.ini.example',
            'build-vs2010.bat','build-linux.sh','build-aarch64.sh')
TEST_SUPPORT=('research/audio24/banks.json','research/compat/midradio-contract.json','research/fm/worker.py',
              'research/fm/mmf_probe.py','research/fm/suite.py',
              'research/linux/run-tests.sh','research/linux/package.py',
              'research/station/test_playback_loop.py',
              'research/voices/validate_implementation.py','research/banks/check_mt6250.py',
              'research/banks/validate_native.py','research/banks/probe_native_bank.py',
              'research/volume/leningrad_balance.py','research/pcm/inspect_corpus.py')

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    DEST.mkdir(exist_ok=True)
    reports=[ROOT/'research/loops/channel-state/validation/results.json',ROOT/'research/banks/validation/results.json',ROOT/'research/conversion/validation/results.json',ROOT/'research/volume/validation/results.json',ROOT/'research/gui/validation/results.json']
    report=max((p for p in reports if p.exists()),key=lambda p:p.stat().st_mtime)
    validation=json.loads(report.read_text())
    gui_validation=json.loads((ROOT/'research/gui/validation/Release-gui.json').read_text())
    assert gui_validation['exit_code']==0 and len(gui_validation['checks'])>=18
    for name in ('OpenMA5Player.exe','OpenMA5.dll'):
        assert digest(ROOT/'build/Release'/name)==gui_validation['sha256'][name], 'GUI build differs from tested bytes: '+name
    for name in WINDOWS:
        source=ROOT/'build/Release'/name
        if digest(source)!=validation['sha256'][name]:raise RuntimeError('Release differs from tested build: '+name)
        data=source.read_bytes();pe=struct.unpack_from('<I',data,60)[0]
        assert data[pe:pe+4]==b'PE\0\0' and struct.unpack_from('<H',data,pe+4)[0]==0x14c
        shutil.copy2(source,DEST/name)
    shutil.copy2(ROOT/'OpenMA5.ini.example',DEST/'OpenMA5.ini.example')

    android=json.loads((ROOT/'build/android/artifacts.json').read_text())['OpenMA5-universal.apk']
    apk_name=android.get('versioned_file','OpenMA5-universal.apk')
    apk=ROOT/'build/android'/apk_name
    assert digest(apk)==android['sha256']
    with zipfile.ZipFile(apk) as z:
        assert z.testzip() is None
        for abi in ('armeabi-v7a','arm64-v8a'):assert 'lib/'+abi+'/libopenma5_jni.so' in z.namelist()
    shutil.copy2(apk,DEST/apk_name)

    readme='''OpenMA5 - Windows + Android + source

Windows (Win32/x86 Release; also runs on 64-bit Windows)
-------------------------------------------------------
OpenMA5Player.exe is the small graphical player: Open file, Play/Pause, Stop,
seek bar, and score LED/vibro indicators. Playback menu: Loop, voice limits,
and optional window shake on vibro. File menu: custom voice banks.
Keep its matching OpenMA5.dll beside it. See WINDOWS_PLAYER.md in the ZIP.

Run openma5.exe with OpenMA5.dll beside it:

  openma5.exe --play song.mmf
  openma5.exe --play song.mid -nl
  openma5.exe --render song.mmf output.wav --bits 24
  openma5.exe --convert song.mid song.mmf --target ma5 --bank voices.vm5
  openma5.exe --convert song.mid song-ma3.mmf --target ma3 --bank voices.vm3
  openma5.exe --play song.mmf --voices 16 --pcm-voices 8

Playback loops by default, preserving voices and restoring loop-start channel
settings. -nl plays once. Output WAV files must not already exist.
Built-in banks are included; no original Yamaha DLL or bank file is required.
Conversion embeds used custom voices/samples; --bank-lsb N / --drum-kit N
select user slots (automatic when unambiguous). See docs/MIDI_CONVERSION.md
in the source archive. MA3 rejects used MA5-only AL/filter voices.
OpenMA5.ini.example is an optional blank template, not a required configuration.

M5_EmuSmw5.dll is the optional generic compatibility adapter. For supported
Yamaha-facing hosts, keep it and the matching OpenMA5.dll together. It is not
the original Yamaha DLL. See the source bundle's docs/COMPATIBILITY.md.

OpenMA5-Windows-x86.zip contains the same four matching Windows binaries,
this README and the optional INI template for convenient transfer.

Android
-------
APK_FILE is the universal ARMv7 + ARM64 test build.
Minimum Android 4.4 for ARMv7; ARM64 devices use Android 5.0 or later.
Choose a file, then Play. Background playback, pause/resume, voice limits,
seamless loops and the live Score vibration toggle are included.
The APK uses the same signing key as the preceding test builds, so it can
update them without uninstalling. Physical phone testing is still pending.
Version 0.1.2 includes the MA3 factory-instrument volume-profile fix, restoring
the melodic/drum balance. The desktop builds contain the same core correction.

Source
------
OpenMA5-source.zip contains the current C++ core/hosts, Android Java/JNI app,
Visual Studio projects, build/packaging scripts, documentation and tests.
It excludes generated binaries/audio, SDK/compiler downloads, signing keys,
local configuration and original/reference Yamaha DLLs or corpus recordings.
See SOURCE-BUNDLE.txt inside the archive for the build entry points.

SHA256SUMS.txt records the files in this package.

Optional MT6250 hybrid bank
--------------------------
MT6250-FM-experimental.zip contains the FM sound-alike plus sampled drums,
VM3/VM5 banks, listening previews and verification reports. This Windows build
loads their embedded WVM samples; older OpenMA5 binaries ignored those chunks.
MT6250-ATS-v3.zip is the same bank package with a fresh versioned name.
In ATS, import MT6250-FM.vm3/vm5 (editable user banks, sampled drums included).
In OpenMA5, use MT6250-GM.vm3/vm5 for ordinary GM songs.
To overlay ATS default drums, see docs/MT6250_FM.md and
 tools/create_mt6250_ats_overlay.py in source; the installed ATS stays unchanged.
'''.replace('APK_FILE',apk_name)
    (DEST/'README.txt').write_text(readme,encoding='utf-8')

    windows_zip=DEST/'OpenMA5-Windows-x86.zip'
    with zipfile.ZipFile(windows_zip,'w',zipfile.ZIP_DEFLATED) as z:
        for name in (*WINDOWS,'README.txt','OpenMA5.ini.example'):
            z.write(DEST/name,'OpenMA5-Windows-x86/'+name)
        z.write(ROOT/'docs/MIDI_CONVERSION.md','OpenMA5-Windows-x86/MIDI_CONVERSION.md')
        z.write(ROOT/'docs/WINDOWS_PLAYER.md','OpenMA5-Windows-x86/WINDOWS_PLAYER.md')

    gui_zip=DEST/'OpenMA5Player-Windows-x86.zip'
    with zipfile.ZipFile(gui_zip,'w',zipfile.ZIP_DEFLATED) as z:
        for name in ('OpenMA5Player.exe','OpenMA5.dll'):
            z.write(DEST/name,'OpenMA5Player/'+name)
        z.write(ROOT/'docs/WINDOWS_PLAYER.md','OpenMA5Player/README.md')
    with zipfile.ZipFile(gui_zip) as z:assert z.testzip() is None

    files={ROOT/name for name in ROOT_FILES}
    for folder in SOURCE_DIRS:
        for path in (ROOT/folder).rglob('*'):
            if path.is_file() and path.suffix.lower() in SOURCE_SUFFIXES and not any(
                part in ('__pycache__','.gradle','.git','build','downloads') for part in path.relative_to(ROOT/folder).parts):
                files.add(path)
    files.update(ROOT/name for name in TEST_SUPPORT)
    source_zip=DEST/'OpenMA5-source.zip'
    with zipfile.ZipFile(source_zip,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for path in sorted(files):
            assert path.is_file(),path
            z.write(path,'OpenMA5-source/'+path.relative_to(ROOT).as_posix())
        z.writestr('OpenMA5-source/SOURCE-BUNDLE.txt','''OpenMA5 source bundle

Windows: OpenMA5.sln, Release / Win32, with Visual C++ 2010; or
  build-vs2010.bat

Android ARMv7 + ARM64 (Android 4.4+):
  See android/README.md and android/tools/build.py.
  SDKs/toolchains and the signing key are not part of this source archive.
  Rebuilding without the original local test key creates your own signing key.

Native Linux x86-64:
  sh build-linux.sh

AArch64/Linux:
  sh build-aarch64.sh

After building Windows:
  python tests/test_integration.py
The DLL tests require 32-bit Python. Reference/comparison tests may also need
the optional, user-supplied banks/fixtures described in the documentation.
Generated research audio, original emulator binaries/decompiles and local
SDK caches are not included. Embedded bank/sample source tables in src/*.inc
ARE included, so the normal synth build does not depend on external bank files.
''')

    for archive in (windows_zip,source_zip):
        with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    with zipfile.ZipFile(source_zip) as z:
        names=set(z.namelist())
        for name in ('src/builtin_banks.inc','src/pcm_drums.inc','src/player.cpp',
                     'android/app/src/main/java/org/openma5/player/AndroidVibration.java',
                     'android/app/src/main/AndroidManifest.xml','tools/package_release.py','src/midi_convert.inc','tests/test_convert.py',
                     'src/gui.cpp','OpenMA5Player.vcxproj','tests/test_gui.py'):
            assert 'OpenMA5-source/'+name in names
        assert not any(Path(n).suffix.lower() in ('.keystore','.jks','.exe','.dll','.apk','.wav','.obj','.pdb','.pyc') for n in names)

    packaged=[*WINDOWS,'OpenMA5.ini.example','README.txt',apk_name,windows_zip.name,source_zip.name,gui_zip.name]
    linux_meta=ROOT/'build/linux-x86_64/artifacts.json'
    if linux_meta.exists():
        linux=json.loads(linux_meta.read_text());archive=ROOT/'build'/linux['file']
        assert digest(archive)==linux['sha256']
        shutil.copy2(archive,DEST/archive.name);packaged.append(archive.name)
    (DEST/'SHA256SUMS.txt').write_text(''.join(digest(DEST/name)+'  '+name+'\n' for name in sorted(packaged)),encoding='ascii')
    if (DEST/'MT6250-FM/bank-report.json').exists():
        from package_mt6250 import package
        package()
    print(json.dumps({'package':str(DEST),'source_files':len(files)+1,
                     'artifacts':{name:(DEST/name).stat().st_size for name in packaged}},indent=2))

if __name__=='__main__':main()
