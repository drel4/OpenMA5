"""End-to-end parser/DSP regressions; standard-library Python 3 only.

Run after build-vs2010.bat: python tests/test_integration.py
"""
import array
import binascii
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

EXE = Path(os.environ.get('OPENMA5_TEST_BUILD', str(Path(__file__).resolve().parents[1] / 'build'))) / 'openma5.exe'


def chunk(tag, payload):
    return tag + struct.pack('>I', len(payload)) + payload


def vlq(value):
    out = [value & 127]
    while value > 127:
        value >>= 7
        out.insert(0, (value & 127) | 128)
    return bytes(out)


def pack7(data):
    out = bytearray()
    for i in range(0, len(data), 7):
        group = data[i:i+7]
        out.append(sum((b >> 7) << (6-j) for j, b in enumerate(group)))
        out.extend(b & 127 for b in group)
    return bytes(out)


def finish_mmf(body):
    data = chunk(b'MMMD', body + b'\0\0')[:-2]
    return data + struct.pack('>H', binascii.crc_hqx(data, 65535) ^ 65535)


def hvlq(value):
    return bytes([value]) if value < 128 else bytes([128 | ((value >> 7)-1), value & 127])


def hps_track(sequence, setup=True, index=0):
    # Two sine operators, silent modulator, held carrier, octave correction 1.
    voice = bytes([67,3,0,0,0,0,1,0x14,0xf0,0xf0,0xfc,0,0x14,0xf0,0xf0,0,0,247])
    su = chunk(b'Mtsu', b'\xff\xf0' + bytes([len(voice)]) + voice) if setup else b''
    return chunk(b'MTR'+bytes([index]), bytes([0,0,2,2,0,0])+su+chunk(b'Mtsq',sequence))


def compressed_mmf(data, encoded=None):
    # All-symbol fixed tree provides an independent, deliberately nonoptimal
    # encoder. The decoder must also support non-byte-aligned tree/data bits.
    track = data[16:-2]
    offset = track.index(b'Mtsq')
    size = struct.unpack('>I', track[offset+4:offset+8])[0]
    seq = track[offset+8:offset+8+size]
    def tree(lo, count):
        if count == 1:return '0'+format(lo,'08b')
        return '1'+tree(lo,count//2)+tree(lo+count//2,count//2)
    if encoded is None:
        bits = tree(0,256)+''.join(format(b,'08b') for b in seq)
        bits += '0' * (-len(bits)%8)
        encoded = struct.pack('>I',len(seq))+bytes(int(bits[i:i+8],2) for i in range(0,len(bits),8))
    track = bytes([1])+track[1:offset]+chunk(b'Mtsq',encoded)+track[offset+8+size:]
    return finish_mmf(chunk(data[8:12],track))


def adpcm_sine(frames=64, amplitude=24000,period=64):
    # Reference encoder from the documented predictor/step equations. The tests
    # assert measured output frequency and gating, not just byte round trips.
    step, predictor, codes = 127, 0, []
    for i in range(frames):
        target = round(amplitude * math.sin(i*2*math.pi/period))
        candidates = []
        for code in range(16):
            d = (step >> 3) + ((step >> 2) if code & 1 else 0) + ((step >> 1) if code & 2 else 0) + (step if code & 4 else 0)
            value = max(-32768, min(32767, predictor + (-d if code & 8 else d)))
            candidates.append((abs(target-value), code, value))
        _, code, predictor = min(candidates)
        codes.append(code)
        step = max(127, min(24576, step * (230,230,230,230,307,409,512,614)[code & 7] // 256))
    return bytes(codes[i] | codes[i+1] << 4 for i in range(0, frames, 2))


def stream_mmf(events=None, codec=0x20, stream_id=1,version=7,setup_master=None,amplitude=24000,frames=16000,payload=None):
    if events is None:events=[(0,b'\x90\x00\x64'+vlq(50))]
    seq=b'\x00\xb0\x00\x7d\x00\xc0\x00\x00\xb0\x07\x64'
    previous=0
    for tick,body in events:
        seq+=vlq(tick-previous)+body;previous=tick
    seq+=vlq(300-previous)+b'\xff\x2f\x00'
    setup=b'\xf0\x06\x43\x79'+bytes([version])+b'\x7f\x7f\xf7'
    if setup_master is not None:setup+=b'\xf0\x07'+bytes([67,121,version,127,0,setup_master,247])
    if payload is None:payload=adpcm_sine(frames,amplitude)
    stream=chunk(b'Mwa'+bytes([stream_id]),bytes([codec])+struct.pack('>H',16000)+payload)
    track=chunk(b'MTR'+bytes([6 if version==7 else 5]),bytes([2,0,2,2])+bytes(16)+chunk(b'Mtsu',setup)+chunk(b'Mtsq',seq)+chunk(b'Mtsp',stream))
    data=chunk(b'MMMD',track+b'\0\0')[:-2]
    return data+struct.pack('>H',binascii.crc_hqx(data,65535)^65535)


def mmf(events=None, version=7, bad_wave=False):
    if events is None:
        events = [(0, b'\x90\x3c\x7f' + vlq(250)),
                  (125, b'\xb0\x0f\x0c'), (125, b'\xe0\x00\x7f')]
    params = struct.pack('>H', 16000) + bytes([0,0,2,0xf0,0xf0,0,0,0,0]) + struct.pack('>HHB', 0, 64, 0)
    encoded = adpcm_sine()[:1] if bad_wave else adpcm_sine()
    if version == 6:
        params, encoded = pack7(params), pack7(encoded)
    prefix = bytes([0x43,0x79,version,127])
    bodies = [prefix + b'\x7f\xf7', prefix + bytes([1,124,0,0,0,1]) + params + b'\xf7',
              prefix + b'\x03\x00\x00' + encoded + b'\xf7']
    setup = b''.join(b'\xf0' + vlq(len(body)) + body for body in bodies)
    initial = [(0,b'\xb0\x00\x7c'),(0,b'\xc0\x00'),(0,b'\xb0\x07\x7f')]
    seq, previous = bytearray(), 0
    for tick, body in sorted(initial + events, key=lambda e:e[0]):
        seq += vlq(tick-previous) + body
        previous = tick
    seq += vlq(300-previous) + b'\xff\x2f\x00'
    header = bytes([2,0,2,2]) + bytes([1]+[0]*15)
    track = chunk(b'MTR' + bytes([6 if version==7 else 5]), header + chunk(b'Mtsu',setup) + chunk(b'Mtsq',seq))
    data = chunk(b'MMMD', track + b'\x00\x00')[:-2]
    return data + struct.pack('>H', binascii.crc_hqx(data,0xffff)^0xffff)


def rom_drum_mmf(version=7,wave_id=0):
    params=struct.pack('>H',10000)+bytes([0,0,8,0xf0,0xf0,16,0,0,0])+struct.pack('>HHB',937,937,128|wave_id)
    prefix=bytes([67,121,version,127]);voice=prefix+bytes([1,125,0,2,35,1])+(pack7(params) if version==6 else params)+b'\xf7'
    setup=b'\xf0\x06'+prefix+b'\x7f\xf7'+b'\xf0'+vlq(len(voice))+voice
    seq=b'\x00\xb9\x00\x7d\x00\xc9\x02\x00\x99\x23\x64'+vlq(5)+vlq(300)+b'\xff\x2f\x00'
    track=chunk(b'MTR'+bytes([6 if version==7 else 5]),bytes([2,0,2,2])+bytes(16)+chunk(b'Mtsu',setup)+chunk(b'Mtsq',seq))
    data=chunk(b'MMMD',track+b'\0\0')[:-2]
    return data+struct.pack('>H',binascii.crc_hqx(data,65535)^65535)


class Integration(unittest.TestCase):
    def test_pro05_phrase_start_stop_and_compressed_mobile(self):
        base=mmf([(100,b'\x90\x3c\x7f'+vlq(200))])
        oracle,_=self.render(base,'original')
        metadata=chunk(b'OPDA',chunk(b'Pro\x05',struct.pack('>III',0,75,200)))
        for name,body in [('plain',base),('compressed',compressed_mmf(base))]:
            data=finish_mmf(metadata+body[8:-2]);pcm,result=self.render(data,name)
            self.assertIn('0.500 seconds',result.stdout)
            self.assertEqual(pcm[:24000],oracle[14400:38400])
            self.assertFalse(any(pcm[:4800]));self.assertTrue(any(pcm[4800:9600]))
        # No metadata means a deliberate musical rest stays in place.
        self.assertFalse(any(oracle[:19200]));self.assertTrue(any(oracle[19200:24000]))

    def test_seek_initialization_does_not_render_long_silent_preroll(self):
        base=mmf([],version=6);track=base[16:-2];p=track.index(b'Mtsq')
        size=int.from_bytes(track[p+4:p+8],'big')
        seq=b'\x00\xb0\x00\x7c\x00\xc0\x00\x00\xb0\x07\x7f'+vlq(10000)+b'\xff\x00'
        start=len(seq);seq+=vlq(24)+b'\x90\x3c\x7f'+vlq(50)
        seq+=vlq(100)+b'\xff\x00';stop=len(seq);seq+=b'\x00\xff\x00\x00\xff\x2f\x00'
        seek=b'st:'+struct.pack('>I',start)+b',sp:'+struct.pack('>I',stop)+b','
        data=finish_mmf(chunk(b'MTR\x05',track[:p]+chunk(b'MspI',seek)+chunk(b'Mtsq',seq)+track[p+8+size:]))
        pcm,result=self.render(data,'long-preroll')
        first=next(i for i,v in enumerate(pcm) if abs(v)>8)
        self.assertAlmostEqual(first/48000,.096,delta=.001)
        self.assertAlmostEqual(len(pcm)/48000,2.496,delta=2/48000)
        self.assertIn('0.496 seconds',result.stdout)

    def test_pcm24_wav_header_precision_and_invalid_depth(self):
        path=self.root/'wide.wav'
        self.run_cli('--demo',path,'--bits','24')
        with wave.open(str(path),'rb') as f:
            self.assertEqual((f.getnchannels(),f.getsampwidth(),f.getframerate()),(2,3,48000))
            data=f.readframes(f.getnframes())
        self.assertTrue(any(data[::3]),'24-bit output must not just pad PCM16')
        bad=self.root/'bad.wav'
        self.run_cli('--demo',bad,'--bits','20',ok=False)
        self.assertFalse(bad.exists())

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='openma5-test-')
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args, ok=True):
        result = subprocess.run([str(EXE), *map(str,args)], capture_output=True, text=True, timeout=30)
        if ok:
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        else:
            self.assertNotEqual(result.returncode,0,result.stdout)
        return result

    def render(self, data, name='tone'):
        source, output = self.root/(name+'.mmf'), self.root/(name+'.wav')
        source.write_bytes(data)
        result = self.run_cli('--render',source,output)
        with wave.open(str(output),'rb') as wav:
            self.assertEqual((wav.getnchannels(),wav.getsampwidth(),wav.getframerate()),(2,2,48000))
            samples = array.array('h', wav.readframes(wav.getnframes()))
        if sys.byteorder != 'little':
            samples.byteswap()
        return samples[::2], result

    def frequency(self, pcm, start, end):
        values = pcm[round(start*48000):round(end*48000)]
        mean = sum(values)/len(values)
        crossings = [i for i in range(1,len(values)) if values[i-1] < mean <= values[i]]
        self.assertGreater(len(crossings),10)
        return (len(crossings)-1)*48000/(crossings[-1]-crossings[0])

    def test_huffman_sequence_matches_uncompressed_audio(self):
        source=mmf()
        plain,_=self.render(source,'plain')
        packed,_=self.render(compressed_mmf(source),'compressed')
        self.assertEqual(packed,plain)

    def test_huffman_rejects_truncated_tree_and_expansion_limit(self):
        for name,encoded in [('tree',struct.pack('>I',100)+b'\xff'),
                             ('limit',struct.pack('>I',16*1024*1024+1))]:
            path=self.root/(name+'.mmf');path.write_bytes(compressed_mmf(mmf(),encoded))
            self.run_cli('--inspect',path,ok=False)

    def test_hps_octave_gate_and_independent_tracks(self):
        def seq(octave):
            return b'\0\0\x32'+bytes([octave])+b'\0\x29'+hvlq(250)+hvlq(300)+b'\xff\0\0\0\0\0'
        low,_=self.render(finish_mmf(hps_track(seq(0))),'hps-low')
        high,_=self.render(finish_mmf(hps_track(seq(1))),'hps-high')
        self.assertAlmostEqual(self.frequency(high,.1,.4)/self.frequency(low,.1,.4),2,delta=.01)
        self.assertLess(max(map(abs,low[round(1.15*48000):])),16)
        # A second track's volume-zero command must not mute the first track.
        silent=b'\0\0\x37\0\0\x29'+hvlq(250)+hvlq(300)+b'\xff\0\0\0\0\0'
        mixed,_=self.render(finish_mmf(hps_track(seq(0))+hps_track(silent,False,1)),'hps-multi')
        self.assertEqual(mixed,low)

    def test_legacy_raw_keyon_revives_note_and_zero_fnum_is_silent(self):
        def song(flag,word):
            pair=b'\xff\xf0\x06'+bytes([67,3,144,176,word&255,247])+b'\0\xff\xf0\x06'+bytes([67,3,144,192,flag|(word>>8),247])
            seq=b'\0\x29'+hvlq(50)+hvlq(125)+pair+hvlq(275)+b'\xff\0\0\0\0\0'
            return finish_mmf(hps_track(seq))
        no_key,_=self.render(song(0,0xe65),'pitch-only')
        keyed,_=self.render(song(32,0xe65),'raw-keyon')
        zero,_=self.render(song(32,0x1000),'zero-fnum')
        self.assertEqual(max(map(abs,no_key[28800:38400])),0)
        self.assertEqual(max(map(abs,zero[28800:38400])),0)
        self.assertAlmostEqual(self.frequency(keyed,.6,.8),232.2,delta=1)

    def test_audio_track_stored_rate_gate_and_controller_volume(self):
        # ATR ADPCM, 8 kHz, separate namespace from Mwa score streams.
        seq=b'\0\x01'+hvlq(200)+hvlq(75)+b'\0\x37\0'+hvlq(225)+b'\xff\0\0\0\0\0'
        audio=chunk(b'ATR\0',bytes([0,0,0x11,0,2,2])+chunk(b'Atsq',seq)+chunk(b'Awa\x01',adpcm_sine(16000)))
        pcm,result=self.render(finish_mmf(audio),'audio-track')
        self.assertNotIn('could not play',result.stdout)
        self.assertAlmostEqual(self.frequency(pcm,.1,.25),125,delta=1)
        self.assertGreater(max(map(abs,pcm[4800:9600])),10000)
        self.assertEqual(max(map(abs,pcm[16800:])),0)

    def test_setup_stream_mode_zero_disables_mwa_without_missing_asset(self):
        original=stream_mmf()
        # Insert a setup command without depending on physical subchunk order.
        track=original[16:-2];offset=track.index(b'Mtsu')
        size=struct.unpack('>I',track[offset+4:offset+8])[0]
        for mode in [0,1,2]:
            su=track[offset+8:offset+8+size]+b'\xf0\x07\x43\x79\x07\x7f\x07'+bytes([mode,247])
            modified=track[:offset]+chunk(b'Mtsu',su)+track[offset+8+size:]
            pcm,result=self.render(finish_mmf(chunk(b'MTR\x06',modified)),'mode-'+str(mode))
            self.assertNotIn('could not play',result.stdout)
            if mode==0:self.assertEqual(max(map(abs,pcm)),0)
            else:self.assertGreater(max(map(abs,pcm)),1000)

    def test_pcm_pitch_and_ma5_bend_sensitivity(self):
        pcm, result = self.render(mmf())
        self.assertNotIn('could not play', result.stdout)
        self.assertAlmostEqual(self.frequency(pcm,.1,.4),250,delta=1)
        # MSB 127 is +11.8125 semitones at sensitivity 12.
        self.assertAlmostEqual(self.frequency(pcm,.6,.9),250*2**(11.8125/12),delta=2)
        self.assertLess(max(abs(x) for x in pcm[round(1.15*48000):]),16)

    def test_ma3_seven_bit_bank_has_same_pitch_and_native_level_ratio(self):
        events=[(0,b'\xb0\x07\x30'),(0,b'\x90\x3c\x7f'+vlq(250))]
        ma5,_=self.render(mmf(events), 'ma5')
        ma3,_=self.render(mmf(events,version=6), 'ma3')
        self.assertAlmostEqual(self.frequency(ma3,.1,.4),250,delta=1)
        rms=lambda x:math.sqrt(sum(v*v for v in x[4800:14400])/9600)
        self.assertAlmostEqual(rms(ma3)/rms(ma5),.217,delta=.01)

    def test_gate_tokens_do_not_cut_retriggered_note(self):
        events=[(0,b'\x90\x3c\x7f'+vlq(50)),(25,b'\x90\x3c\x7f'+vlq(200))]
        pcm,_=self.render(mmf(events))
        self.assertGreater(sum(x*x for x in pcm[19200:24000])/4800,100000)

    def test_stream_rate_gate_and_pitch_bend_independence(self):
        events=[(0,b'\x90\x00\x64'+vlq(200)),(75,b'\xe0\x00\x7f')]
        pcm,result=self.render(stream_mmf(events))
        self.assertNotIn('could not play',result.stdout)
        self.assertAlmostEqual(self.frequency(pcm,.1,.25),250,delta=1)
        self.assertAlmostEqual(self.frequency(pcm,.4,.7),250,delta=1)
        self.assertEqual(max(map(abs,pcm[38400:])),0)
        rms=math.sqrt(sum(x*x for x in pcm[4800:9600])/4800)/32768
        self.assertGreater(rms,.5)

    def test_stream_reserved_notes_ignore_drum_kit_program(self):
        reference,_=self.render(stream_mmf(),'stream-kit0')
        # classic_4 selects Yamaha drum kit 5 before its opening stream note.
        program5=stream_mmf().replace(b'\x00\xc0\x00',b'\x00\xc0\x05')
        program5=finish_mmf(program5[8:-2])
        actual,_=self.render(program5,'stream-kit5')
        self.assertEqual(actual,reference)
        upper,_=self.render(stream_mmf(events=[(0,b'\x90\x5c\x64'+vlq(50))],stream_id=14),'stream-upper')
        self.assertEqual(upper,reference)

    def test_middle_percussion_note_is_not_hijacked_by_mwa(self):
        # Native notes 13..91 are drums, not direct stream indices.
        drum,_=self.render(stream_mmf(events=[(0,b'\x90\x23\x64'+vlq(50))],stream_id=36),'middle-drum')
        stream,_=self.render(stream_mmf(),'comparison-stream')
        self.assertNotEqual(drum,stream)
        self.assertGreater(max(map(abs,drum)),100)

    def test_stream_retrigger_uses_independent_gate_tokens(self):
        events=[(0,b'\x90\x00\x40'+vlq(50)),(25,b'\x90\x00\x40'+vlq(150))]
        pcm,_=self.render(stream_mmf(events))
        self.assertGreater(sum(x*x for x in pcm[14400:24000]),100000)
        self.assertEqual(max(map(abs,pcm[33600:])),0)

    def test_quiet_stream_velocity_staircase_and_finite_eof(self):
        levels={}
        for velocity in [16,32,64,100,112,127]:
            pcm,_=self.render(stream_mmf([(0,bytes([144,0,velocity])+vlq(250))],amplitude=2000),f'stream-level-{velocity}')
            levels[velocity]=math.sqrt(sum(v*v for v in pcm[4800:14400])/9600)
        for velocity,ratio in [(16,.0210),(32,.06667),(64,.23718),(100,.63089),(112,.74993)]:
            self.assertAlmostEqual(levels[velocity]/levels[127],ratio,delta=.001)
        # A long gate must not hold the final stream sample or loop the clip.
        pcm,_=self.render(stream_mmf([(0,b'\x90\0\x7f'+vlq(250))],frames=256,amplitude=2000),'stream-eof')
        self.assertGreater(max(map(abs,pcm[:768])),100)
        self.assertEqual(max(map(abs,pcm[1000:])),0)

    def test_stream_ignores_instrument_volume_but_preserves_note_velocity(self):
        def rms(x,a,b):
            values=x[round(a*48000):round(b*48000)];return math.sqrt(sum(v*v for v in values)/len(values))
        for version in [6,7]:
            events=[(0,b'\xb0\x07\x00'),(0,b'\x90\x00\x64'+vlq(100)),
                    (125,b'\xb0\x0b\x00'),(150,b'\x80\x00'+vlq(100))]
            pcm,_=self.render(stream_mmf(events,version=version),f'stream-v{version}')
            self.assertGreater(rms(pcm,.1,.3),1000)
            self.assertAlmostEqual(rms(pcm,.7,.9)/rms(pcm,.1,.3),1,delta=.01)
            quiet,_=self.render(stream_mmf([(0,b'\x90\x00\x10'+vlq(100))],version=version),f'quiet-v{version}')
            expected=.0334 if version==7 else .1777
            self.assertAlmostEqual(rms(quiet,.1,.3)/rms(pcm,.1,.3),expected,delta=.01)

    def test_smaf_velocity_state_is_per_channel_with_profile_defaults(self):
        def rms(x,a,b):
            v=x[round(a*48000):round(b*48000)];return math.sqrt(sum(i*i for i in v)/len(v))
        for version,default in [(6,64),(7,100)]:
            events=[(0,b'\x80\x00'+vlq(100)),(125,b'\xb1\x00\x7d'),(125,b'\xc1\x00'),
                    (125,b'\x91\x00\x10'+vlq(1)),(150,b'\x80\x00'+vlq(100))]
            pcm,_=self.render(stream_mmf(events,version=version),f'implicit-v{version}')
            explicit,_=self.render(stream_mmf([(0,bytes([144,0,default])+vlq(100))],version=version),f'explicit-v{version}')
            self.assertAlmostEqual(rms(pcm,.1,.3)/rms(explicit,.1,.3),1,delta=.01)
            self.assertAlmostEqual(rms(pcm,.7,.9)/rms(pcm,.1,.3),1,delta=.01)

    def test_pitched_pcm_reuses_velocity_and_still_obeys_volume_automation(self):
        def rms(x,a,b):
            v=x[round(a*48000):round(b*48000)];return math.sqrt(sum(i*i for i in v)/len(v))
        for version in [6,7]:
            events=[(0,b'\xb0\x07\x64'),(0,b'\x90\x3c\x64'+vlq(100)),(150,b'\x80\x3c'+vlq(100))]
            pcm,_=self.render(mmf(events,version=version),f'pcm-velocity-v{version}')
            self.assertAlmostEqual(rms(pcm,.7,.9)/rms(pcm,.1,.3),1,delta=.01)
        events=[(0,b'\xb0\x07\x64'),(0,b'\x90\x3c\x64'+vlq(250)),(125,b'\xb0\x07\x40')]
        pcm,_=self.render(mmf(events),'pcm-volume')
        self.assertAlmostEqual(rms(pcm,.7,.9)/rms(pcm,.1,.3),.3764,delta=.01)

    def test_timed_master_levels_do_not_pump_running_streams(self):
        def master(version,value):return b'\xf0\x07'+bytes([67,121,version,127,0,value,247])
        def rms(x,a,b):
            v=x[round(a*48000):round(b*48000)];return math.sqrt(sum(i*i for i in v)/len(v))
        for version in [6,7]:
            events=[(0,master(version,100)),(0,b'\x90\x00\x64'+vlq(250)),(125,master(version,64))]
            pcm,_=self.render(stream_mmf(events,version=version),f'master-stream-v{version}')
            self.assertAlmostEqual(rms(pcm,.7,.9)/rms(pcm,.1,.3),1,delta=.01)
            plain,_=self.render(stream_mmf(version=version),f'plain-setup-v{version}')
            ignored,_=self.render(stream_mmf(version=version,setup_master=0),f'ignored-setup-v{version}')
            self.assertEqual(plain,ignored)
            events=[(0,b'\xb0\x07\x64'),(0,master(version,100)),(0,b'\x90\x3c\x64'+vlq(250)),(125,master(version,64))]
            pcm,_=self.render(mmf(events,version=version),f'master-pcm-v{version}')
            self.assertAlmostEqual(rms(pcm,.7,.9)/rms(pcm,.1,.3),1 if version==6 else .3764,delta=.01)

    def test_missing_or_unsupported_stream_is_silent_without_console_notes(self):
        for name,data in [('missing',stream_mmf(stream_id=2)),('codec',stream_mmf(codec=0x80))]:
            pcm,result=self.render(data,name)
            self.assertEqual(max(map(abs,pcm)),0)
            self.assertNotIn('Note:',result.stdout)

    def test_signed_and_unsigned_pcm8_streams_match_and_stop_at_eof(self):
        signed=bytes(round(12*math.sin(i*2*math.pi/64))&255 for i in range(8000))
        unsigned=bytes((v+128)&255 for v in signed);outputs=[]
        for codec,payload in [(0x01,signed),(0x11,unsigned)]:
            pcm,result=self.render(stream_mmf([(0,b'\x90\0\x64'+vlq(250))],codec=codec,payload=payload),f'pcm8-{codec}')
            self.assertNotIn('PCM notes could not play',result.stdout)
            self.assertAlmostEqual(self.frequency(pcm,.1,.3),250,delta=1)
            self.assertEqual(max(map(abs,pcm[26400:])),0);outputs.append(pcm)
        self.assertEqual(outputs[0],outputs[1])

    def test_stereo_streams_keep_independent_channels_and_frame_duration(self):
        frames=8000
        left=adpcm_sine(frames,2000,64);right=adpcm_sine(frames,1000,32)
        stereo_adpcm=bytes(((left[i//2]>>(4*(i&1)))&15)|(((right[i//2]>>(4*(i&1)))&15)<<4) for i in range(frames))
        signed=bytes(v&255 for i in range(frames) for v in [round(8*math.sin(i*2*math.pi/64)),round(4*math.sin(i*2*math.pi/32))])
        for codec,payload in [(0xa0,stereo_adpcm),(0x81,signed),(0x91,bytes((v+128)&255 for v in signed))]:
            name=f'stereo-{codec}';l,result=self.render(stream_mmf([(0,b'\x90\0\x64'+vlq(250))],codec=codec,payload=payload),name)
            with wave.open(str(self.root/(name+'.wav'))) as f:stereo=array.array('h',f.readframes(f.getnframes()))
            if sys.byteorder!='little':stereo.byteswap()
            r=stereo[1::2]
            self.assertNotIn('PCM notes could not play',result.stdout)
            self.assertAlmostEqual(self.frequency(l,.1,.3),250,delta=1)
            self.assertAlmostEqual(self.frequency(r,.1,.3),500,delta=1)
            rms=lambda x:math.sqrt(sum(v*v for v in x[4800:14400])/9600)
            self.assertAlmostEqual(rms(r)/rms(l),.5,delta=.03)
            self.assertEqual(max(map(abs,stereo[52800:])),0) # .55s, not doubled stereo duration

    def test_incomplete_stereo_pcm8_frame_is_rejected(self):
        source=self.root/'bad-stereo.mmf';source.write_bytes(stream_mmf(codec=0x91,payload=b'\x80\x80\x80'))
        self.assertIn('Incomplete stereo PCM8 frame',self.run_cli('--inspect',source,ok=False).stderr)

    def test_declared_mmd_boundary_keeps_crc_checks_with_trailing_metadata(self):
        data=mmf();source=self.root/'trailer.mmf'
        for trailer in [b'\x1d\x0f',b'carrier metadata outside MMMD']:
            source.write_bytes(data+trailer)
            result=self.run_cli('--inspect',source)
            self.assertIn('events',result.stdout)
            self.assertNotIn('Note:',result.stdout)
        damaged=bytearray(data);damaged[-1]^=1;source.write_bytes(damaged+b'\x1d\x0f')
        self.assertIn('CRC mismatch',self.run_cli('--inspect',source,ok=False).stderr)

    def test_missing_wave_is_silent_without_invalid_access(self):
        pcm,result=self.render(mmf(bad_wave=True))
        self.assertNotIn('Note:',result.stdout)
        self.assertEqual(max(map(abs,pcm)),0)

    def test_embedded_rom_drum_definitions_work_in_ma3_and_ma5_scores(self):
        for version in [6,7]:
            pcm,result=self.render(rom_drum_mmf(version),f'rom-v{version}')
            self.assertNotIn('PCM notes could not play',result.stdout)
            self.assertGreater(max(map(abs,pcm[1440:3360])),100) # XOF survives 20 ms gate
            pcm,result=self.render(rom_drum_mmf(version,7),f'unknown-rom-v{version}')
            self.assertNotIn('Note:',result.stdout)
            self.assertEqual(max(map(abs,pcm)),0)

    def test_bad_crc_and_chunk_bounds_rejected(self):
        source=self.root/'bad.mmf'
        bad=bytearray(mmf());bad[-1]^=1;source.write_bytes(bad)
        self.assertIn('CRC mismatch',self.run_cli('--inspect',source,ok=False).stderr)
        bad=bytearray(mmf());bad[12:16]=struct.pack('>I',0x7fffffff)
        bad[-2:]=struct.pack('>H',binascii.crc_hqx(bad[:-2],0xffff)^0xffff);source.write_bytes(bad)
        self.assertIn('Truncated',self.run_cli('--inspect',source,ok=False).stderr)

    def test_midi_tempo_merge_running_status_and_duration(self):
        tempo=chunk(b'MTrk', b'\x00\xff\x51\x03\x07\xa1\x20'+vlq(480)+b'\xff\x51\x03\x0f\x42\x40'+vlq(480)+b'\xff\x2f\x00')
        notes=chunk(b'MTrk', b'\x00\x90\x45\x64'+vlq(240)+b'\x48\x64'+vlq(720)+b'\x80\x45\x00\x00\x48\x00\x00\xff\x2f\x00')
        data=b'MThd'+struct.pack('>IHHH',6,1,2,480)+tempo+notes
        source,output=self.root/'tempo.mid',self.root/'tempo.wav';source.write_bytes(data)
        self.run_cli('--render',source,output)
        with wave.open(str(output),'rb') as wav:
            self.assertEqual(wav.getnframes(),round(3.5*48000))

    def test_output_is_not_overwritten(self):
        source,output=self.root/'song.mmf',self.root/'existing.wav'
        source.write_bytes(mmf());output.write_bytes(b'keep me')
        self.run_cli('--render',source,output,ok=False)
        self.assertEqual(output.read_bytes(),b'keep me')

    def test_unsupported_format_and_overlong_vlq_rejected(self):
        source=self.root/'bad.mid'
        source.write_bytes(b'MThd'+struct.pack('>IHHH',6,0,1,480)+chunk(b'MTrk',b'\x81\x81\x81\x81\x00'))
        self.assertIn('VLQ',self.run_cli('--inspect',source,ok=False).stderr)

    def test_all_truncations_are_rejected(self):
        data=mmf();source=self.root/'cut.mmf'
        for i in range(len(data)):
            source.write_bytes(data[:i])
            self.run_cli('--inspect',source,ok=False)


if __name__=='__main__':
    unittest.main(verbosity=2)
