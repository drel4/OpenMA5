"""Create a local ATS copy with sampled MT6250 drums over its default kits.

Requires the user's installed Yamaha ATS; never packages/distributes Yamaha files.
The original installation is not modified. Only keys 35..82 in factory kits
0, 1 and 10 are replaced; all melodic and other drum records remain byte-exact.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ATS = Path(r'C:\Program Files (x86)\YAMAHA\MA5_AT\ATS-MA5-SMAF')


def chunks(data):
    pos = 0
    while pos < len(data):
        assert pos + 8 <= len(data), 'Truncated chunk'
        size = int.from_bytes(data[pos+4:pos+8], 'big')
        end = pos + 8 + size
        assert end <= len(data), 'Truncated payload'
        yield data[pos:pos+4], data[pos+8:end]
        pos = end


def records(body, vm3):
    pos = 0
    while pos < len(body):
        length_at = pos + (2 if vm3 else 18)
        assert length_at < len(body)
        end = length_at + 1 + body[length_at]
        assert end <= len(body)
        yield body[pos:end], length_at + 1 - pos
        pos = end


def overlay(original, donor):
    vm3 = original[:4] == b'FMM3'
    tag = b'FMM3' if vm3 else b'VOM5'
    wave_tag = b'WVM3' if vm3 else b'WVM5'
    source = dict(chunks(donor))
    replacements = {}
    for record, offset in records(source[tag], vm3):
        address = tuple(record[offset:offset+4])
        if address[0] == 125 and 35 <= address[3] <= 82:
            assert record[offset+4] == 1, 'Expected PCM drum'
            replacements[address] = (record, offset)
    assert len(replacements) == 144
    output = bytearray(); changed = 0; untouched = 0
    for chunk_tag, body in chunks(original):
        if chunk_tag == wave_tag:
            # The factory VM5 bank has a single empty wave-0 placeholder.
            assert not vm3 and len(body) == 20 and body[0] == 0 and body[17:19] == b'\0\0', 'Unexpected existing sample; refusing overwrite'
            continue
        if chunk_tag == tag:
            merged = bytearray()
            for record, offset in records(body, vm3):
                address = tuple(record[offset:offset+4])
                if address in replacements:
                    replacement, new_offset = replacements[address]
                    # Keep the factory's record ID/order, use donor name/PCM data.
                    record = record[:2] + replacement[2:]
                    assert offset == new_offset
                    changed += 1
                else:
                    untouched += 1
                merged += record
            body = bytes(merged)
        output += chunk_tag + struct.pack('>I', len(body)) + body
    assert changed == 144 and untouched == 349, (changed, untouched)
    body = source[wave_tag]
    output += wave_tag + struct.pack('>I', len(body)) + body
    return bytes(output), dict(replaced_drums=changed, preserved_records=untouched)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--ats', type=Path, default=DEFAULT_ATS)
    ap.add_argument('--out', type=Path, default=ROOT/'build/ATS-MT6250-default-drums')
    args = ap.parse_args()
    src = args.ats.resolve(); dest = args.out.resolve()
    assert (src/'MA5_ATS.exe').is_file(), 'ATS installation not found'
    assert dest != src and src not in dest.parents and dest not in src.parents
    assert not dest.exists(), 'Output already exists; choose a fresh --out'
    banks = ROOT/'package/MT6250-FM'
    pending = {}; report = {'method':'startup default-bank overlay', 'gui_playback_verified':False, 'files':{}}
    for mode in (3, 5):
        ext = 'vm%d' % mode
        donor = (banks/('MT6250-GM.'+ext)).read_bytes()
        for voices in (16, 32):
            name = 'DefMA%d_%d.%s' % (mode, voices, ext)
            original = (src/name).read_bytes()
            data, info = overlay(original, donor)
            info.update(original_sha256=hashlib.sha256(original).hexdigest(), sha256=hashlib.sha256(data).hexdigest())
            pending[name] = data; report['files'][name] = info
    shutil.copytree(src, dest)
    for name, data in pending.items():
        (dest/name).write_bytes(data)
    (dest/'MT6250-overlay.json').write_text(json.dumps(report, indent=2)+'\n')
    (dest/'MT6250-README.txt').write_text('Launch MA5_ATS.exe from THIS folder.\nDefault kits 0, 1, 10 use MT6250 samples on keys 35-82.\nOther drum keys and all melodies are unchanged.\nDo not import these Def files with Open Voice File: ATS loads them at startup.\nThis local copy contains your Yamaha installation; do not redistribute it.\nPlayback in ATS still needs verification.\n')
    print(dest)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
