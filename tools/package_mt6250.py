"""Package v3 ATS-user and OpenMA5-GM banks with matching verification reports."""
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT=Path(__file__).resolve().parents[1]

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def package():
    folder=ROOT/'package/MT6250-FM'
    report=json.loads((folder/'bank-report.json').read_text())
    assert report['version']==3
    native=json.loads((ROOT/'research/banks/native-validation.json').read_text())
    drums=json.loads((ROOT/'research/banks/drum-validation.json').read_text())
    for name,info in report['files'].items():
        sha=digest(folder/name)
        assert sha==info['sha256']==native['files'][name]['sha256']==drums[name]['bank_sha256']
        assert drums[name]['missing_pcm']==0 and drums[name]['matching_renders']==(48 if info['layout']=='ats' else 144)
    shutil.copy2(ROOT/'docs/MT6250_FM.md',folder/'README.md')
    for name in ('native-validation.json','drum-validation.json','ats-import-confirmation.json'):
        shutil.copy2(ROOT/'research/banks'/name,folder/name)
    files=sorted(p for p in folder.iterdir() if p.is_file() and p.name!='SHA256SUMS.txt')
    (folder/'SHA256SUMS.txt').write_text(''.join(digest(p)+'  '+p.name+'\n' for p in files),encoding='ascii')
    archive=ROOT/'package/MT6250-FM-experimental.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in sorted(folder.iterdir()):
            if p.is_file():z.write(p,'MT6250-FM/'+p.name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    fresh=ROOT/'package/MT6250-ATS-v3.zip'
    shutil.copy2(archive,fresh)
    checks=ROOT/'package/SHA256SUMS.txt'
    lines=checks.read_text().splitlines() if checks.exists() else []
    lines=[line for line in lines if not any(line.endswith('  '+p.name) for p in (archive,fresh))]
    lines.extend(digest(p)+'  '+p.name for p in (archive,fresh))
    checks.write_text('\n'.join(lines)+'\n',encoding='ascii')
    print('Hybrid bank ZIP:',archive,archive.stat().st_size,'bytes')
    return archive

if __name__=='__main__':package()
