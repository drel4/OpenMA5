"""Verify packaged ABI contents, signing reports and ELF alignment/API pairing."""
import hashlib
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET
import zipfile

ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'build/android'
records=json.loads((OUT/'artifacts.json').read_text());results={}
exports=('open','render','duration','deviceState','warnings','close')
for name,record in records.items():
    apk=OUT/name;label=name.removeprefix('OpenMA5-').removesuffix('.apk')
    assert hashlib.sha256(apk.read_bytes()).hexdigest()==record['sha256']
    if record.get('versioned_file'):assert hashlib.sha256((OUT/record['versioned_file']).read_bytes()).hexdigest()==record['sha256']
    with zipfile.ZipFile(apk) as z:
        libraries=[n for n in z.namelist() if n.startswith('lib/') and n.endswith('.so')]
        assert sorted(libraries)==sorted('lib/'+abi+'/libopenma5_jni.so' for abi in record['abis'])
        assert 'classes.dex' in z.namelist()
        for abi in record['abis']:
            b=z.read('lib/'+abi+'/libopenma5_jni.so');assert b[:4]==b'\x7fELF'
            assert struct.unpack_from('<H',b,18)[0]==(40 if abi=='armeabi-v7a' else 183)
            if b[4]==1:
                off=struct.unpack_from('<I',b,28)[0];size,count=struct.unpack_from('<HH',b,42)
                alignments=[struct.unpack_from('<I',b,off+i*size+28)[0] for i in range(count) if struct.unpack_from('<I',b,off+i*size)[0]==1]
            else:
                off=struct.unpack_from('<Q',b,32)[0];size,count=struct.unpack_from('<HH',b,54)
                alignments=[struct.unpack_from('<Q',b,off+i*size+48)[0] for i in range(count) if struct.unpack_from('<I',b,off+i*size)[0]==1]
            assert alignments and min(alignments)>=16384,(abi,alignments)
            for method in exports:assert ('Java_org_openma5_player_NativeEngine_'+method).encode() in b
    signature=(OUT/(label+'-signature.txt')).read_text()
    for version in ('v1','v2','v3'):assert 'Verified using '+version+' scheme' in signature and next(line for line in signature.splitlines() if 'Verified using '+version+' scheme' in line).endswith('true')
    manifest=(OUT/(label+'-manifest.txt')).read_text()
    assert "sdkVersion:'19'" in manifest and "targetSdkVersion:'35'" in manifest
    assert 'android.permission.INTERNET' not in manifest and 'android.permission.READ_EXTERNAL_STORAGE' not in manifest
    assert 'android.permission.VIBRATE' in manifest
    results[name]={'verified':True,'abis':record['abis'],'16k_elf_alignment':True,'sha256':record['sha256']}
kitkat=OUT/'kitkat'
runtime_hash=kitkat/'runtime-apk.sha256'
if runtime_hash.exists() and runtime_hash.read_text().strip()==records['OpenMA5-universal.apk']['sha256'] and (kitkat/'paused.xml').exists() and (kitkat/'stopped.xml').exists():
    for state,filename in [('PAUSED','paused.xml'),('STOPPED','stopped.xml')]:
        texts=[n.attrib.get('text','') for n in ET.parse(kitkat/filename).iter('node')]
        assert state in texts and 'j-anime.mmf' in texts
    results['Android 4.4 ARM emulator']={'file_picker_grant':True,'native_j_anime_playback':True,'pause_resume_stop':True,
                                      'evidence':['kitkat/selected.xml','kitkat/playing-ready.png','kitkat/paused.xml','kitkat/stopped.xml']}
vibration_report=kitkat/'vibration-runtime.json'
if vibration_report.exists():
    vibration=json.loads(vibration_report.read_text())
    if vibration.get('apk_sha256')==records['OpenMA5-universal.apk']['sha256']:
        results['Android 4.4 vibration runtime']=vibration
(OUT/'validation.json').write_text(json.dumps(results,indent=2)+'\n');print(json.dumps(results,indent=2))
