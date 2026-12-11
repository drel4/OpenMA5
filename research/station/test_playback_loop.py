"""Silent POSIX playback regression: a fake aplay captures raw PCM, no hardware."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PLAYER = [os.environ['OPENMA5_PLAYBACK_EXE']] if os.environ.get('OPENMA5_PLAYBACK_EXE') else ['qemu-aarch64',str(ROOT/'build/aarch64/openma5')]
with tempfile.TemporaryDirectory(prefix='oma5-loop-') as folder:
    folder = Path(folder)
    sink = folder / 'aplay'
    sink.write_text('#!/bin/sh\ncat > "$OMA5_CAPTURE"\n')
    sink.chmod(0o755)
    # 24 ticks of initial silence, then a 120-tick note: 0.150 seconds total.
    track = bytes.fromhex('00c00018903c6478803c0000ff2f00')
    song = folder / 'loop.mid'
    song.write_bytes(b'MThd'+struct.pack('>IHHH',6,0,1,480)+b'MTrk'+struct.pack('>I',len(track))+track)
    env = dict(os.environ, PATH=str(folder)+':'+os.environ['PATH'])
    def capture(name, *options):
        output = folder / name
        env['OMA5_CAPTURE'] = str(output)
        subprocess.run(PLAYER+['--play',str(song), '--rate','8000', *options], env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        return output.read_bytes()
    once = capture('once.pcm', '-nl')
    loop = capture('loop.pcm', '--seconds', '0.450')
    assert len(once) == 1200*4, len(once)
    assert len(loop) == len(once)*3, (len(loop), len(once))
    assert any(once), 'Fixture must produce sound'
    assert loop[:len(once)] == once, 'First pass changed'
    assert not any(once[:200*4]), 'Fixture starts with silence'
    assert any(loop[len(once):len(once)+200*4]), 'Release tail was cut at loop boundary'
    assert any(loop[2*len(once):2*len(once)+200*4]), 'Later release tail was cut'
    wide=capture('once24.pcm','-nl','--bits','24')
    assert len(wide)==len(once)*3//2
    values=[int.from_bytes(wide[i:i+3],'little',signed=True) for i in range(0,len(wide),3)]
    narrow=[int.from_bytes(once[i:i+2],'little',signed=True) for i in range(0,len(once),2)]
    assert any(v&255 for v in values), 'PCM24 must retain more than PCM16 precision'
    assert max(abs(a*256-b) for a,b in zip(narrow,values))<=512
    sys.path.insert(0,str(ROOT/'tests'))
    from test_integration import mmf,vlq,chunk,finish_mmf
    for version in (6,7):
        song=folder/('setup-%s.mmf'%version)
        song.write_bytes(mmf([(250,b'\x90\x3c\x7f'+vlq(50))],version=version))
        data=capture('setup-%s.pcm'%version,'--seconds','1.250')
        assert len(data)==10000*4
        assert any(data[8000*4:9600*4]), 'Embedded PCM note missing'
        assert any(data[9600*4:]), 'Setup reset killed PCM tail on repeat'
    base=mmf([],version=6);track=base[16:-2];p=track.index(b'Mtsq')
    size=int.from_bytes(track[p+4:p+8],'big')
    initial=b'\x00\xb0\x00\x7c\x00\xc0\x00\x00\xb0\x07\x7f'
    seq=initial+vlq(25)+b'\xff\x00';st=len(seq)
    seq+=b'\x00\x90\x3c\x7f'+vlq(150)+vlq(50)+b'\xff\x00';sp=len(seq)
    seq+=b'\x00\xff\x00\x00\xff\x2f\x00'
    seek=b'st:'+struct.pack('>I',st)+b',sp:'+struct.pack('>I',sp)+b','
    def source(sequence,extra=b''):
        return finish_mmf(chunk(b'MTR\x05',track[:p]+extra+chunk(b'Mtsq',sequence)+track[p+8+size:]))
    song=folder/'seek.mmf';song.write_bytes(source(seq,chunk(b'MspI',seek)))
    loop=capture('seek.pcm','--seconds','1.0')
    unrolled=initial+b'\x00\xff\x00'
    for i in range(5):unrolled+=vlq(0 if i==0 else 50)+b'\x90\x3c\x7f'+vlq(150)
    unrolled+=vlq(50)+b'\xff\x2f\x00'
    song=folder/'unrolled.mmf';song.write_bytes(source(unrolled))
    assert loop==capture('oracle.pcm','-nl','--seconds','1.0'), 'MspI loop/gates differ from explicitly unrolled score'
    empty = folder/'empty.mid'
    empty_track=bytes.fromhex('00ff2f00')
    empty.write_bytes(b'MThd'+struct.pack('>IHHH',6,0,1,480)+b'MTrk'+struct.pack('>I',len(empty_track))+empty_track)
    subprocess.run(PLAYER+['--play',str(empty)],env=env,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5)
    phrase_source=mmf([(100,b'\x90\x3c\x7f'+vlq(200))])
    phrase=chunk(b'OPDA',chunk(b'Pro\x05',struct.pack('>III',0,75,200)))
    song.write_bytes(finish_mmf(phrase+phrase_source[8:-2]))
    phrase_once=capture('phrase-once.pcm','-nl')
    phrase_loop=capture('phrase-loop.pcm','--seconds','1.5')
    assert len(phrase_once)==4000*4,len(phrase_once)
    assert len(phrase_loop)==len(phrase_once)*3
    assert not any(phrase_once[:800*4]),'Preserve the 100 ms rest inside the phrase'
    assert any(phrase_once[800*4:]),'Apply pre-roll setup before the phrase'
    assert phrase_loop[:len(phrase_once)]==phrase_once
    assert any(phrase_loop[len(phrase_once):len(phrase_once)+800*4]),'Keep release tails across phrase loops'
    print('PASS: Pro05/MspI ranges, cross-boundary gates, MIDI + MA3/MA5 tails, setup once, -nl, empty song; no audio hardware used')
