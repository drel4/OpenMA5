"""Package the native Linux executable with its usage notes, preserving +x."""
import hashlib
import json
from pathlib import Path
import tarfile
ROOT=Path(__file__).resolve().parents[2]
dest=ROOT/'build/OpenMA5-linux-x86_64.tar.gz'
with tarfile.open(dest,'w:gz') as archive:
    for source,name,mode in [(ROOT/'build/linux-x86_64/openma5','openma5',0o755),(ROOT/'docs/LINUX_X86_64.md','README.md',0o644),(ROOT/'docs/MIDI_CONVERSION.md','MIDI_CONVERSION.md',0o644)]:
        info=archive.gettarinfo(str(source),'OpenMA5-linux-x86_64/'+name);info.mode=mode;info.uid=info.gid=0;info.uname=info.gname='root'
        with source.open('rb') as f:archive.addfile(info,f)
record={'file':dest.name,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'bytes':dest.stat().st_size,'architecture':'x86-64 Linux'}
(ROOT/'build/linux-x86_64/artifacts.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record,indent=2))
