"""MIDI -> SMAF CLI tests: independent byte decoding and audible PCM oracles."""
import binascii
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import wave
from test_integration import chunk, vlq, adpcm_sine, mmf, finish_mmf

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(os.environ.get('OPENMA5_TEST_BUILD', str(ROOT/'build')))
EXE = BUILD / ('openma5.exe' if os.name == 'nt' else 'openma5')


def smf(events, division=500, format=0):
    tracks=[]
    for messages in (events if format else [events]):
        track=bytearray();previous=0
        for tick, data in messages:
            track += vlq(tick-previous)+data;previous=tick
        tracks.append(chunk(b'MTrk',track))
    return chunk(b'MThd',struct.pack('>HHH',format,len(tracks),division))+b''.join(tracks)


def chunks(data):
    pos=0
    while pos<len(data):
        tag=data[pos:pos+4];size=int.from_bytes(data[pos+4:pos+8],'big')
        assert pos+8+size<=len(data)
        yield tag,data[pos+8:pos+8+size]
        pos+=8+size
    assert pos==len(data)


def readvlq(data,pos):
    value=0
    while True:
        b=data[pos];pos+=1;value=(value<<7)|(b&127)
        if not b&128:return value,pos


def decode(data):
    assert data[:4]==b'MMMD'
    assert int.from_bytes(data[4:8],'big')==len(data)-8
    assert int.from_bytes(data[-2:],'big')==(binascii.crc_hqx(data[:-2],65535)^65535)
    outer=dict(chunks(data[8:-2]));tag=next(t for t in outer if t[:3]==b'MTR')
    track=outer[tag];assert track[:4]==bytes([2,0,2,2])
    inner=dict(chunks(track[20:]));setup=[];pos=0
    while pos<len(inner[b'Mtsu']):
        data=inner[b'Mtsu'];assert data[pos]==240
        n,pos=readvlq(data,pos+1);setup.append(data[pos:pos+n]);pos+=n
    data=inner[b'Mtsq'];pos=0;tick=0;events=[]
    while pos<len(data):
        delta,pos=readvlq(data,pos);tick+=delta;status=data[pos];pos+=1
        if status==255:
            assert data[pos:pos+2]==b'\x2f\0';pos+=2;events.append((tick,status,0,0,0));break
        if status==240:
            n,pos=readvlq(data,pos);events.append((tick,status,data[pos:pos+n],0,0));pos+=n;continue
        a=data[pos];pos+=1;b=0;gate=0
        if status&240 not in (192,208):b=data[pos];pos+=1
        if status&240 in (128,144):gate,pos=readvlq(data,pos)
        events.append((tick,status,a,b,gate))
    assert pos==len(data)
    return tag,outer,setup,events


def bank(vm3=False, lsb=1, kit=3, wave_data=None, al=False):
    # PCM sine, exactly the same envelope/loop as test_integration.mmf().
    params=struct.pack('>H',16000)+bytes([0,0,2,0xf0,0xf0,0,0,0,0])+struct.pack('>HHB',0,64,0)
    records=bytearray()
    for index,(msb,lo,pg,note) in enumerate([(124,lsb,0,0),(125,0,kit,35)]):
        kind=3 if al else 1
        payload=bytes([msb,lo,pg,note,kind])
        name=b'Test PCM'.ljust(16,b'\0')
        if vm3:payload+=name
        payload+=(bytes(27) if al else b'')+params
        records+=struct.pack('>H',index)+(b'' if vm3 else name)+bytes([len(payload)])+payload
    data=chunk(b'FMM3' if vm3 else b'VOM5',records)
    if wave_data is not None:
        data+=chunk(b'WVM3' if vm3 else b'WVM5',b'\0'+bytes(16)+struct.pack('>H',len(wave_data)+(0 if vm3 else 1))+(b'' if vm3 else b'\0')+wave_data)
    return data


class Convert(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def runcli(self,*args,ok=True):
        p=subprocess.run([str(EXE),*map(str,args)],capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode==0,ok,p.stdout+p.stderr)
        return p
    def write(self,name,data):
        p=self.root/name;p.write_bytes(data);return p
    def convert(self,events,extra=(),source=None,name='out'):
        src=self.write(name+'.mid',source if source is not None else smf(events))
        out=self.root/(name+'.mmf');p=self.runcli('--convert',src,out,*extra)
        return out,decode(out.read_bytes()),p
    def audio(self,path,name):
        out=self.root/(name+'.wav');self.runcli('--render',path,out)
        with wave.open(str(out)) as f:return f.readframes(f.getnframes())

    def test_format1_tempo_merge_and_velocity_zero_off(self):
        src=smf([[(0,b'\xff\x51\x03\x07\xa1\x20'),(500,b'\xff\x51\x03\x0f\x42\x40'),(1000,b'\xff\x2f\0')],
                 [(0,b'\xc2\x49'),(250,b'\x92\x3c\x64'),(750,b'\x92\x3c\0'),(1000,b'\xff\x2f\0')]],format=1)
        _,(tag,outer,setup,events),_=self.convert([],source=src)
        self.assertEqual(tag,b'MTR\x06');self.assertIn(b'OPDA',outer)
        self.assertEqual([e for e in events if e[1]==0x92],[(63,0x92,60,100,187)])
        self.assertEqual(events[-1][0],375)

    def test_overlapping_same_pitch_fifo_and_channels(self):
        _,(_,_,_,events),_=self.convert([(0,b'\x90\x3c\x64'),(100,b'\x90\x3c\x50'),(150,b'\x91\x3c\x64'),
             (200,b'\x80\x3c\0'),(300,b'\x80\x3c\0'),(400,b'\x81\x3c\0'),(500,b'\xff\x2f\0')])
        self.assertEqual([(e[0],e[1],e[4]) for e in events if e[4]],[(0,144,50),(25,144,50),(38,145,62)])

    def test_both_targets_embed_sample_and_match_independent_audio(self):
        events=[(0,b'\xb0\x07\x7f'),(0,b'\x90\x3c\x7f'),(500,b'\x80\x3c\0'),(1200,b'\xff\x2f\0')]
        for target in ('ma3','ma5'):
            oracle_bytes=mmf([(0,b'\x90\x3c\x7f'+vlq(125))],version=6 if target=='ma3' else 7)
            if target=='ma3':
                # Independent oracle explicitly sets the normal legacy master
                # in the score, not the ignored setup location.
                track=oracle_bytes[16:-2];pos=track.index(b'Mtsq');length=int.from_bytes(track[pos+4:pos+8],'big')
                timed=b'\0\xf0\x07\x43\x79\x06\x7f\0\x64\xf7'
                oracle_bytes=finish_mmf(chunk(b'MTR\x05',track[:pos]+chunk(b'Mtsq',timed+track[pos+8:pos+8+length])))
            oracle=self.write('oracle-'+target+'.mmf',oracle_bytes)
            reference=self.audio(oracle,'reference-'+target)
            for vm3 in (False,True):
                b=self.write(target+str(vm3)+'.vm',bank(vm3,wave_data=adpcm_sine()))
                out,(_,_,setup,events_out),_=self.convert(events,('--target',target,'--bank',b),name=target+str(vm3))
                self.assertEqual(len([s for s in setup if s[4]==1]),1)
                self.assertEqual(len([s for s in setup if s[4]==3]),1)
                self.assertTrue(any(e[1:4]==(176,32,1) for e in events_out))
                audio=self.audio(out,target+str(vm3)+'-audio')
                self.assertTrue(any(audio));self.assertEqual(audio,reference)

    def test_auto_user_drum_kit_and_explicit_selectors(self):
        b=self.write('kit.vm5',bank(wave_data=adpcm_sine()))
        events=[(0,b'\x99\x23\x64'),(100,b'\x89\x23\0'),(100,b'\xff\x2f\0')]
        _,(_,_,setup,seq),_=self.convert(events,('--bank',b,'--bank-lsb','1','--drum-kit','3'))
        voice=next(s for s in setup if s[4]==1)
        self.assertEqual(voice[5:10],bytes([125,0,3,35,1]))
        self.assertTrue(any(e[1:4]==(201,3,0) for e in seq))

    def test_missing_wave_and_user_slot_fail_without_output(self):
        src=self.write('in.mid',smf([(0,b'\x90\x3c\x64'),(100,b'\x80\x3c\0'),(100,b'\xff\x2f\0')]))
        b=self.write('missing.vm5',bank())
        out=self.root/'bad.mmf'
        self.runcli('--convert',src,out,'--bank',b,ok=False);self.assertFalse(out.exists())
        b.write_bytes(bank(wave_data=adpcm_sine()))
        self.runcli('--convert',src,out,'--bank',b,'--bank-lsb','2',ok=False);self.assertFalse(out.exists())

    def test_ma3_rejects_used_al_but_unused_al_does_not_block(self):
        b=self.write('al.vm5',bank(wave_data=adpcm_sine(),al=True))
        src=self.write('in.mid',smf([(0,b'\x90\x3c\x64'),(100,b'\x80\x3c\0'),(100,b'\xff\x2f\0')]))
        out=self.root/'bad.mmf'
        self.runcli('--convert',src,out,'--target','ma3','--bank',b,ok=False);self.assertFalse(out.exists())
        self.convert([(1,b'\xff\x2f\0')],('--target','ma3','--bank',b),name='unused')
        self.runcli('--convert',src,out,'--target','ma5','--bank',b)

    def test_existing_output_and_input_alias_are_never_overwritten(self):
        src=self.write('in.mid',smf([(0,b'\xff\x2f\0')]))
        data=src.read_bytes();out=self.write('existing.mmf',b'keep me')
        self.runcli('--convert',src,out,ok=False);self.assertEqual(out.read_bytes(),b'keep me')
        self.runcli('--convert',src,src,ok=False);self.assertEqual(src.read_bytes(),data)

    def test_bad_input_target_and_selector_fail(self):
        src=self.write('in.mid',smf([(0,b'\xff\x2f\0')]))
        out=self.root/'bad.mmf'
        for options in [('--target','ma7'),('--bank-lsb','128'),('--drum-kit','-1'),('--target',)]:
            self.runcli('--convert',src,out,*options,ok=False);self.assertFalse(out.exists())
        src.write_bytes(mmf());self.runcli('--convert',src,out,ok=False);self.assertFalse(out.exists())
        src.write_bytes(b'MThd\0');self.runcli('--convert',src,out,ok=False);self.assertFalse(out.exists())

    def test_all_notes_off_and_unclosed_notes_have_bounded_gates(self):
        _,(_,_,_,events),p=self.convert([(0,b'\x90\x3c\x64'),(100,b'\xb0\x7b\0'),(200,b'\x90\x3e\x64'),(400,b'\xff\x2f\0')])
        self.assertEqual([(e[0],e[4]) for e in events if e[4]],[(0,25),(50,50)])
        self.assertIn('Unclosed',p.stdout)

    def test_pitch_bend_target_precision_and_sysex_diagnostics(self):
        events=[(0,b'\xe0\x01\x60'),(0,b'\xf0\x03\x01\x02\xf7'),(100,b'\xff\x2f\0')]
        for target,low in [('ma3',1),('ma5',0)]:
            _,(_,_,_,seq),p=self.convert(events,('--target',target),name=target)
            self.assertIn((0,224,low,96,0),seq);self.assertIn('SysEx omitted',p.stdout)

    def test_gm_reset_reselects_user_bank_and_closes_notes(self):
        b=self.write('pcm.vm5',bank(wave_data=adpcm_sine()))
        _,(_,_,_,seq),_=self.convert([(0,b'\x90\x3c\x64'),(100,b'\xf0\x05\x7e\x7f\x09\x01\xf7'),
             (200,b'\x90\x3c\x64'),(300,b'\x80\x3c\0'),(400,b'\xff\x2f\0')],('--bank',b))
        self.assertEqual([(e[0],e[4]) for e in seq if e[4]],[(0,25),(50,25)])
        self.assertIn((25,176,32,1,0),seq)

    def test_ma3_uses_timed_master_after_reset_not_ignored_setup(self):
        _,(_,_,setup,seq),_=self.convert([(0,b'\xf0\x05\x7e\x7f\x09\x01\xf7'),
            (100,b'\x90\x3c\x64'),(200,b'\x80\x3c\0'),(300,b'\xff\x2f\0')],('--target','ma3'))
        self.assertFalse(any(s[4]==0 for s in setup))
        reset=next(i for i,e in enumerate(seq) if e[1]==240 and e[2]==b'\x7e\x7f\x09\x01\xf7')
        note=next(i for i,e in enumerate(seq) if e[1]==144)
        self.assertTrue(any(e[1]==240 and e[2]==b'\x43\x79\x06\x7f\0\x64\xf7' for e in seq[reset+1:note]))


if __name__=='__main__':unittest.main()
