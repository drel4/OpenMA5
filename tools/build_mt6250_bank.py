"""Build ATS-shaped MT6250 FM + sampled-drum banks from the existing fit report.

Requires NumPy (for reading the original SF2), but not a DLL or 32-bit Python.
The source SoundFont remains a user-supplied input; no Yamaha template is needed.
"""
import argparse
import ctypes
import hashlib
import json
import math
from pathlib import Path
import struct
import wave



def chunk(tag, data):
    return tag + struct.pack('>I', len(data)) + data


def encode_adpcm(pcm):
    predictor, step = 0, 127
    scale = (230, 230, 230, 230, 307, 409, 512, 614)
    out = bytearray()
    low = None
    decoded = []
    for sample in pcm:
        candidates = []
        for code in range(16):
            delta = (step >> 3) + (step >> 2 if code & 1 else 0) + (step >> 1 if code & 2 else 0) + (step if code & 4 else 0)
            value = max(-32768, min(32767, predictor + (-delta if code & 8 else delta)))
            candidates.append((abs(value-int(sample)), code, value))
        _, code, predictor = min(candidates)
        step = max(127, min(24576, step * scale[code & 7] // 256))
        decoded.append(predictor)
        if low is None:
            low = code
        else:
            out.append(low | (code << 4)); low = None
    if low is not None:
        raise ValueError('ADPCM input must have an even number of frames')
    return bytes(out), decoded


def pack_pcm(rate, frames, tl, rr):
    # Exact sixteen-byte VM3/VM5 packed PCM record; RAM wave 0, ADPCM.
    values = [(rate,16),(15,5),(0,2),(0,1),(0,2),(0,6),
              (0,4),(0,1),(0,1),(1,1),(0,1),
              (rr,4),(0,4),(15,4),(0,4),(tl,6),(0,2),
              (0,8),(0,16),(frames,16),(frames,16),(0,1),(0,7)]
    bits = ''.join(format(v, '0%db' % n) for v,n in values)
    assert len(bits) == 128
    return int(bits, 2).to_bytes(16, 'big')


def serialize(records, sample, vm3):
    body = bytearray()
    for index, (name, msb, lsb, program, note, kind, params) in enumerate(records):
        title = name.encode('ascii', 'replace')[:15].ljust(16, b'\0')
        data = bytes((msb, lsb, program, note, kind))
        if vm3:
            data += title
        data += params
        body += struct.pack('>H', index) + (b'' if vm3 else title) + bytes((len(data),)) + data
    # VOM5 has a separate wave-attribute byte, counted in its 16-bit size.
    title = b'MT6250 Drum'.ljust(16, b'\0')
    wave_record = b'\0' + title + struct.pack('>H', len(sample)+(0 if vm3 else 1))
    wave_record += (b'' if vm3 else b'\0') + sample
    return chunk(b'FMM3' if vm3 else b'VOM5', body) + chunk(b'WVM3' if vm3 else b'WVM5', wave_record)


def drum_midi(program=0, explicit_bank=False):
    def vlq(n):
        b = [n & 127]
        while n > 127:
            n >>= 7; b.insert(0, 128 | (n & 127))
        return bytes(b)
    track = b'\0\xff\x51\x03\x07\xa1\x20'
    if explicit_bank:track += b'\0\xb9\0\x7d\0\xb9\x20\0'
    track += b'\0\xc9'+bytes((program,))
    # Source really uses the SAME unpitched sample across these keys.
    for key in (35, 38, 42, 46, 49, 60, 70, 82):
        track += b'\0\x99' + bytes((key,127)) + vlq(120) + b'\x89' + bytes((key,0))
        track += vlq(120) + b'\xff\x01\0'
    track += vlq(480) + b'\xff\x2f\0'
    return b'MThd\0\0\0\x06\0\0\0\x01\x01\xe0MTrk' + struct.pack('>I', len(track)) + track


def build(sf2, out):
    from fit_sf2_fm import Patch, parse_sf2, patch_from, packed_fm
    report = json.loads((out/'fit-report.json').read_text())
    data, chunks, ph, ih, inst, presets, headers = parse_sf2(sf2)
    if hashlib.sha256(data).hexdigest() != report['source_sha256']:
        raise ValueError('Fit report belongs to a different SoundFont')
    import numpy as np
    pcm = np.frombuffer(chunks[b'smpl'], '<i2')
    fits = {}
    for source in report['sources']:
        fits[source['name']] = patch_from(source['config'], source['envelope'])
    silence = Patch()
    silence.size = ctypes.sizeof(silence); silence.algorithm = 2
    blank = bytes((0,)) + packed_fm(silence)
    melodic = {}
    for rec, zone in zip(ph[:-1], presets):
        if rec[2] != 0:
            continue
        source_name = ih[zone[41]][0].split(b'\0')[0].decode('ascii')
        p = Patch.from_buffer_copy(fits[source_name])
        if zone.get('_layers',1) > 1:
            delta = round(20*math.log10(zone['_layers'])/.75)
            for i in {2:[0,1,2,3],3:[3],4:[3],5:[1,3],6:[0,3],7:[0,2,3]}[p.algorithm]:
                p.op[i].tl = max(0, p.op[i].tl-delta)
        melodic[rec[1]] = (rec[0].split(b'\0')[0].decode('ascii'), bytes((0,))+packed_fm(p))
    drum_presets = [z for r,z in zip(ph[:-1],presets) if r[2] == 128]
    if len(drum_presets) != 1:
        raise ValueError('Expected one drum preset')
    dp = drum_presets[0]; g = inst[dp[41]]; h = headers[g[53]]
    if g.get(56,100) != 0 or g.get(54,0) & 1:
        raise ValueError('Expected an unpitched, non-looping drum sample')
    raw = pcm[h[1]:h[2]].tolist()
    # A few guard frames settle ADPCM to near-zero, avoiding a held DC tail.
    encoded, decoded = encode_adpcm(raw + [0]*(32 + len(raw)%2))
    frames = len(decoded)
    key_range = dp.get(43, 0x7f00)
    lo, hi = key_range & 255, (key_range >> 8) & 255
    rate = round(h[5]*2**((60-h[6]) / 12 + h[7]/1200))
    params = pack_pcm(rate, frames, round(g.get(48,0)/7.5), 7)
    records = []
    # Use ATS's complete standard slot order, not SF2 directory order. Names
    # and IDs are stable; missing/out-of-range SF2 voices are explicit silence.
    def melody(lsb):
        for program in range(128):
            name, patch = melodic.get(program, ('Unused',blank))
            records.append((name,124,lsb,program,0,0,patch))
    def drums(program):
        for key in range(13,92):
            if lo <= key <= hi:
                records.append(('MT Drum %d' % key,125,0,program,key,1,params))
            else:
                records.append(('Unused Drum',125,0,program,key,0,blank))
    melody(0); drums(0); drums(1); melody(10); drums(10)
    assert len(records) == 493
    gm_records=records
    records=[]
    # File > Open Voice File rejects replacements of protected factory slots.
    # Use the same editable addresses as Yamaha's supplied ...16U user library.
    melody(1); drums(3)
    ats_records=records
    assert len(ats_records)==207
    result = dict(version=3, melodic_sources=5, source_melodic_presets=len(melodic),
                  layouts={'ats':{'records':207,'melodic_msb':124,'melodic_lsb':1,'drum_msb':125,'drum_program':3},
                           'gm':{'records':493}}, source_drum_frames=len(raw), stored_drum_frames=frames,
                  drum_rate=rate, drum_keys=[lo,hi], drum_wave=0, drum_encoding='Yamaha ADPCM',
                  source_sha256=report['source_sha256'], files={})
    for layout, prefix, entries in [('ats','MT6250-FM',ats_records),('gm','MT6250-GM',gm_records)]:
        for ext in ('vm3','vm5'):
            bank = serialize(entries, encoded, ext=='vm3')
            name = prefix+'.'+ext
            (out/name).write_bytes(bank)
            result['files'][name] = dict(layout=layout,records=len(entries),bytes=len(bank),sha256=hashlib.sha256(bank).hexdigest())
    for name, samples in [('MT6250-drum-source.wav',raw),('MT6250-drum-ADPCM.wav',decoded)]:
        with wave.open(str(out/name),'wb') as w:
            w.setparams((1,2,rate,0,'NONE','not compressed'))
            w.writeframes(struct.pack('<%dh' % len(samples),*samples))
    (out/'MT6250-drums.mid').write_bytes(drum_midi())
    (out/'MT6250-ATS-drums.mid').write_bytes(drum_midi(3,True))
    demo_path=out/'MT6250-demo.mid'
    if demo_path.exists():
        demo=demo_path.read_bytes();assert demo[14:18]==b'MTrk'
        track=b'\0\xb0\0\x7c\0\xb0\x20\x01'+demo[22:]
        (out/'MT6250-ATS-demo.mid').write_bytes(demo[:18]+struct.pack('>I',len(track))+track)
    (out/'bank-report.json').write_text(json.dumps(result,indent=2)+'\n')
    for ext in ('vm3','vm5'):
        old=report.pop(ext,None)
        if old:report['initial_fit_roundtrip_presets_per_format']=old['roundtrip_presets']
    report['current_bank_report']='bank-report.json'
    (out/'fit-report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('sf2', type=Path)
    ap.add_argument('--out', type=Path, default=Path(__file__).resolve().parents[1]/'package/MT6250-FM')
    args = ap.parse_args()
    build(args.sf2,args.out)


if __name__ == '__main__':
    main()
