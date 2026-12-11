"""Read-only chunk/event census of the user's MMF corpus."""
import collections
import json
from pathlib import Path
import sys


def chunks(b,start,end):
    while start<end:
        if start+8>end:raise ValueError('short chunk header')
        n=int.from_bytes(b[start+4:start+8],'big');stop=start+8+n
        if stop>end:raise ValueError('chunk bounds')
        yield b[start:start+4],start+8,stop
        start=stop


def vlq(b,p):
    n=0
    for _ in range(4):
        x=b[p];p+=1;n=(n<<7)|(x&127)
        if not x&128:return n,p
    raise ValueError('VLQ overflow')


def inspect(path):
    b=path.read_bytes();out={'file':path.name,'size':len(b),'tracks':[]}
    for tag,a,z in chunks(b,8,len(b)-2):
        if tag[:3]!=b'MTR':continue
        t={'tag':tag.hex(),'header':b[a:a+20].hex(),'streams':[],'setup_headers':collections.Counter(),'sequence_sysex':collections.Counter(),'status':collections.Counter()};out['tracks'].append(t)
        if b[a]!=2:continue
        for tag,c,d in chunks(b,a+20,z):
            if tag==b'Mtsp':
                for w,e,f in chunks(b,c,d):t['streams'].append({'tag':w.hex(),'size':f-e,'format':b[e:e+3].hex()})
            elif tag==b'Mtsu':
                p=c
                while p<d:
                    assert b[p]==240;p+=1;n,p=vlq(b,p);body=b[p:p+n];p+=n;t['setup_headers'][body[:11].hex()]+=1
            elif tag==b'Mtsq':
                p=c
                while p<d:
                    delta,p=vlq(b,p);s=b[p];p+=1;t['status'][f'{s&240:02x}']+=1
                    if 128<=s<160:
                        p+=2 if s>=144 else 1;gate,p=vlq(b,p)
                    elif 160<=s<192 or 224<=s<240:p+=2
                    elif 192<=s<224:p+=1
                    elif s==240:
                        n,p=vlq(b,p);body=b[p:p+n];p+=n;t['sequence_sysex'][body[:16].hex()]+=1
                    elif s==255:
                        m=b[p];p+=1
                        if m==47:p+=1;break
                        if m!=0:raise ValueError((path.name,'meta',m,p))
                    else:raise ValueError((path.name,'status',s,p))
    return out


if __name__=='__main__':
    root=Path(sys.argv[1]) if len(sys.argv)>1 else Path('testmmfs')
    reports=[inspect(p) for p in sorted(root.glob('*.mmf'))]
    out=Path('research/pcm/corpus-inspection.json');out.parent.mkdir(exist_ok=True);out.write_text(json.dumps(reports,indent=2)+'\n')
    for report in reports:
        print(report['file'])
        for track in report['tracks']:
            print(' header',track['header'],'streams',track['streams'])
            print(' sequence sysex',dict(track['sequence_sysex']),'status',dict(track['status']))
