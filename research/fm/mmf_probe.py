"""Independent packed-MMF path to cross-check live SysEx probes."""
import binascii
import json
from pathlib import Path
import struct
import sys


def chunk(tag,payload):return tag+struct.pack('>I',len(payload))+payload


def vlq(n):
    out=[n&127]
    while n>127:n>>=7;out.insert(0,(n&127)|128)
    return bytes(out)


def fm_bytes(patch):
    fields=[(0,5),(0,1),(patch.get('octave',0),2),(patch.get('lfo',0),2),(0,1),(0,2),(patch['algorithm'],3)]
    for o in patch['operators']:
        fields.extend([(o['sr'],4),(o.get('xof',0),1),(0,1),(o['sustain'],1),(o.get('ksr',0),1),
            (o['rr'],4),(o['dr'],4),(o['ar'],4),(o['sl'],4),(o['tl'],6),(o.get('ksl',0),2),
            (o.get('dam',0),3),(o.get('am',0),1),(o.get('dvb',0),3),(o.get('vib',0),1),
            (o['mul'],4),(0,1),(o['detune'],3),(o['wave'],5),(o['feedback'],3)])
    bits=''.join(format(value,f'0{width}b') for value,width in fields)
    assert len(bits)==240
    return int(bits,2).to_bytes(30,'big')


def make_mmf(spec):
    patch=spec['patch'];body=bytes([67,121,7,127,1,124,0,0,0,0,60])+fm_bytes(patch)+b'\xf7'
    reset=bytes([240,6,67,121,7,127,127,247])
    setup=reset+b'\xf0'+vlq(len(body))+body
    pre=round(spec.get('preroll',.05)/.004);gate=round(spec['gate']/.004);end=round((spec['duration']+spec.get('preroll',.05))/.004)
    events=[(0,b'\xb0\x00\x7c'),(0,b'\xc0\x00'),(0,bytes([176,7,spec['volume']])),(0,bytes([176,10,spec.get('pan',64)])),
        (pre,bytes([144,spec['note'],spec['velocity']])+vlq(gate))]
    seq=b'';previous=0
    for t,b in events:seq+=vlq(t-previous)+b;previous=t
    seq+=vlq(end-previous)+b'\xff\x2f\x00'
    tr=chunk(b'MTR\x06',bytes([2,0,2,2])+bytes([1]+[0]*15)+chunk(b'Mtsu',setup)+chunk(b'Mtsq',seq))
    cnti=chunk(b'CNTI',bytes([0,52,1,248,0]))
    opda=chunk(b'OPDA',chunk(b'Pro\x05',struct.pack('>III',0,0,end)))
    data=chunk(b'MMMD',cnti+opda+tr+b'\0\0')[:-2]
    return data+struct.pack('>H',binascii.crc_hqx(data,65535)^65535)


if __name__=='__main__':
    spec=json.loads(Path(sys.argv[1]).read_text());Path(sys.argv[2]).write_bytes(make_mmf(spec))
