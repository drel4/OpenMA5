"""Experimental small-SF2 -> FM sound-alike. Requires 32-bit Python + numpy.

Fits quantized patches against the real OpenMA5 DLL, not an ideal FM model.
Intentionally limited to the simple single-zone MT6250 SoundFont structure.
No samples are embedded in the resulting standard VM3/VM5 voice records.
"""
import argparse
import copy
import ctypes as C
import hashlib
import json
import math
from pathlib import Path
import random
import struct
import wave
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FS = 24000
N = 4096
F0 = 714 * (48000 / 1048576) * 8  # OpenMA5 note 60, octave=1


class Operator(C.Structure):
    _fields_ = [(n, C.c_int) for n in
                ('ar dr sr rr sl tl multiple detune waveform feedback').split()] + [('flags', C.c_uint)]


class Patch(C.Structure):
    _fields_ = [('size', C.c_uint)] + [(n, C.c_int) for n in
                ('type algorithm drum_key sample_rate loop_start loop_end wave_id').split()] + [
                    ('rom', C.c_uint), ('op', Operator * 4)]


class Engine:
    def __init__(self, dll):
        if C.sizeof(C.c_void_p) != 4:
            raise SystemExit('Run with 32-bit Python to use the Windows x86 DLL.')
        self.dll = C.CDLL(str(dll))
        def bind(name, args, result=C.c_int):
            f = getattr(self.dll, 'OMA5_' + name)
            f.argtypes, f.restype = args, result
            return f
        H = C.c_void_p
        self.create = bind('Create', [C.c_uint, C.POINTER(H)])
        self.destroy = bind('Destroy', [H], None)
        self.reset = bind('Reset', [H])
        self.set = bind('SetPatch', [H, C.c_int, C.c_int, C.c_int, C.c_int, C.POINTER(Patch)])
        self.midi = bind('SendMidi', [H, C.c_uint, C.c_uint, C.c_uint])
        self.pull = bind('Render', [H, C.POINTER(C.c_short), C.c_uint])
        self.load = bind('LoadBank', [H, C.c_char_p])
        self.h = H()
        self.check(self.create(FS, C.byref(self.h)))

    @staticmethod
    def check(rc):
        if rc:
            raise RuntimeError('OpenMA5 error %s' % rc)

    def render(self, n):
        b = (C.c_short * (n * 2))()
        self.check(self.pull(self.h, b, n))
        return np.ctypeslib.as_array(b).reshape(-1, 2)[:, 0].astype(float) / 32768

    def begin(self, patch=None, program=0):
        self.check(self.reset(self.h))
        if patch is not None:
            self.check(self.set(self.h, 124, 0, program, 255, C.byref(patch)))
        self.check(self.midi(self.h, 0xb0, 0, 124))
        self.check(self.midi(self.h, 0xc0, program, 0))
        self.check(self.midi(self.h, 0x90, 60, 127))


def parse_sf2(path):
    data = path.read_bytes()
    if data[:4] != b'RIFF' or data[8:12] != b'sfbk':
        raise ValueError('Not a SoundFont')
    chunks = {}
    def walk(a, b):
        while a + 8 <= b:
            tag, size = struct.unpack_from('<4sI', data, a)
            if a + 8 + size > b:
                raise ValueError('Truncated RIFF chunk')
            if tag == b'LIST':
                walk(a + 12, a + 8 + size)
            else:
                chunks[tag] = data[a + 8:a + 8 + size]
            a += 8 + size + (size & 1)
    walk(12, len(data))
    def records(tag, fmt):
        return list(struct.iter_unpack(fmt, chunks[tag]))
    def zones(headers, bags, gens, field):
        out = []
        for i, rec in enumerate(headers[:-1]):
            merged = {}
            for z in range(rec[field], headers[i+1][field]):
                local = {}
                for op, value in gens[bags[z][0]:bags[z+1][0]]:
                    if op in local:
                        raise ValueError('Duplicate generator in zone')
                    local[op] = value
                if 41 in merged or 53 in merged:
                    if field != 3 or any(merged.get(k) != v for k, v in local.items()):
                        raise ValueError('Different multiple local zones not supported by this fitter')
                    merged['_layers'] = merged.get('_layers', 1) + 1
                    continue
                merged.update(local)  # Local generators override instrument globals.
            out.append(merged)
        return out
    ph = records(b'phdr', '<20sHHHIII')
    ih = records(b'inst', '<20sH')
    instruments = zones(ih, records(b'ibag', '<HH'), records(b'igen', '<Hh'), 1)
    presets = zones(ph, records(b'pbag', '<HH'), records(b'pgen', '<Hh'), 3)
    # Deliberately reject features that this fitting/reference renderer cannot model.
    supported = {8, 17, 33, 34, 35, 36, 37, 38, 41, 43, 44, 48, 51, 52, 53, 54, 56, 58}
    for z in instruments + presets:
        if set(z) - supported - {'_layers'}:
            raise ValueError('Unsupported SF2 generators: %r' % (set(z) - supported - {'_layers'}))
    for tag in (b'imod', b'pmod'):
        if any(chunks[tag]):
            raise ValueError('Custom SF2 modulators not supported')
    return data, chunks, ph, ih, instruments, presets, records(b'shdr', '<20sIIIIIBbHH')[:-1]


def patch_from(config, env=None):
    p = Patch()
    p.size, p.algorithm, p.drum_key, p.sample_rate = C.sizeof(p), config['algorithm'], 60, 16000
    for i, params in enumerate(config['operators']):
        o = p.op[i]
        o.ar, o.rr, o.multiple, o.tl, o.waveform, o.feedback = 15, 8, params[0], params[1], params[2], params[3]
        o.flags = 1 | ((1 << 15) if i == 0 else 0)
        if env:
            o.ar, o.dr, o.sr, o.rr, o.sl = (env[k] for k in ('ar', 'dr', 'sr', 'rr', 'sl'))
    return p


def spectrum(x):
    fft = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    bins = np.arange(1, 37) * F0 * len(x) / FS
    # A little integration tolerates quantized hardware tuning and non-bin-centred tones.
    out = np.array([np.max(fft[max(1, int(b)-1):int(b)+3]) for b in bins])
    return out / max(np.linalg.norm(out), 1e-12)


def target_spectrum(samples, header):
    start, end, ls, le = header[1:5]
    if le <= ls:
        raise ValueError('Melodic sample needs a loop')
    loop = samples[ls:le].astype(float)
    loop -= loop.mean()
    # Compare at the MA fundamental so the fit measures timbre, not tuning.
    phase = np.arange(N) * F0 / FS * len(loop)
    x = np.interp(phase % len(loop), np.arange(len(loop)+1), np.r_[loop, loop[0]])
    return spectrum(x)


def fit(engine, target, seed, iterations):
    rng = random.Random(seed)
    cache = {}
    def score(c):
        key = (c['algorithm'], tuple(tuple(x) for x in c['operators']))
        if key not in cache:
            engine.begin(patch_from(c))
            actual = spectrum(engine.render(N))
            cache[key] = float(np.mean((np.sqrt(actual) - np.sqrt(target))**2))
        return cache[key]
    best = None
    for algorithm in (0, 2, 3, 4, 5, 6, 7):
        n = 2 if algorithm < 2 else 4
        c = {'algorithm': algorithm, 'operators': [[1, 24 if i < n else 63, 0, 0] for i in range(4)]}
        value = score(c)
        local = copy.deepcopy(c)
        local_value = value
        for step in range(iterations):
            trial = copy.deepcopy(c)
            i, j = rng.randrange(n), rng.randrange(4)
            op = trial['operators'][i]
            if j == 0:
                op[j] = rng.choice((0, 1, 1, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14))
            elif j == 1:
                op[j] = max(0, min(63, op[j] + rng.choice((-12, -6, -3, -1, 1, 3, 6, 12))))
            elif j == 2:
                op[j] = rng.choice((0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 16, 17, 18, 24, 25, 28))
            else:
                op[j] = rng.randrange(8) if i == 0 or (i == 2 and algorithm in (2, 5)) else 0
            new = score(trial)
            temp = .0008 * (1-step/iterations)**2
            if new < value or rng.random() < math.exp(min(0, (value-new)/max(temp, 1e-9))):
                c, value = trial, new
            if new < local_value:
                local, local_value = copy.deepcopy(trial), new
        if best is None or local_value < best[0]:
            best = local_value, local
    return best[1], best[0], len(cache)


def envelope(g):
    def seconds(op):
        return 2 ** (g.get(op, -12000)/1200)
    def rate_for(tau, attack=False):
        def duration(r):
            index = min(60, 4*r+1)
            t = (3.072 if attack else 3.89125)*2**(-(index-4)/4)/(1+.25*(index & 3))
            return t*(.555 if attack and index >= 52 else 1)
        return min(range(1, 16), key=lambda r: abs(math.log(max(duration(r), 1e-9)/max(tau, 1e-9))))
    sustain = max(0, g.get(37, 0))
    return dict(ar=15 if g.get(34, -12000) <= -11900 else rate_for(seconds(34), True),
                dr=rate_for(seconds(36)/max(.01, sustain*math.log(10)/200)) if sustain else 0,
                sr=0, rr=rate_for(seconds(38)/(100*math.log(10)/20)),
                sl=min(15, round(sustain/30)))


def packed_fm(p):
    bits = ''
    def put(value, width):
        nonlocal bits
        bits += format(value, '0%db' % width)
    put(15, 5); put(0, 1); put(1, 2); put(0, 5); put(p.algorithm, 3)
    # ATS stores all four operator slots even for a two-operator algorithm.
    for o in list(p.op):
        for v, w in ((o.sr,4),(0,1),(0,1),(1,1),(0,1),(o.rr,4),(o.dr,4),(o.ar,4),
                     (o.sl,4),(o.tl,6),(0,2),(0,3),(0,1),(0,3),(0,1),
                     (o.multiple,4),(0,1),(o.detune,3),(o.waveform,5),(o.feedback,3)):
            put(v,w)
    return int(bits, 2).to_bytes(len(bits)//8, 'big')


def bank(records, vm3):
    payload = b''
    for i, (name, program, p) in enumerate(records):
        title = name.encode('ascii', 'replace')[:16].ljust(16, b'\0')
        rec = bytes((124, 0, program, 0, 0)) + (title if vm3 else b'') + bytes((60,)) + packed_fm(p)
        payload += struct.pack('>H', i) + (b'' if vm3 else title) + bytes((len(rec),)) + rec
    result = (b'FMM3' if vm3 else b'VOM5') + struct.pack('>I', len(payload)) + payload
    return result + ((b'WVM3\0\0\0\x13' + b'\0'*19) if vm3 else (b'WVM5\0\0\0\x14' + b'\0'*20))


def reference(samples, header, g, hold=.8, tail=.7):
    start, end, ls, le, rate, root, correction = header[1:8]
    root = g.get(58, root)
    step = rate / FS * 2**((60-root+g.get(51,0)+(g.get(52,0)+correction)/100)/12)
    pos = start + np.arange(round((hold+tail)*FS))*step
    if g.get(54,0) & 1:
        pos = np.where(pos >= le, ls+(pos-le) % (le-ls), pos)
    x = np.interp(pos, np.arange(len(samples)), samples.astype(float), left=0, right=0) / 32768
    x[pos >= end] = 0
    t = np.arange(len(x))/FS
    delay, attack, held, decay, release = [2**(g.get(op,-12000)/1200) for op in (33,34,35,36,38)]
    sustain = 10**(-g.get(37,0)/200)
    onset = delay+attack+held
    env = np.minimum(1, np.maximum(0, (t-delay)/attack))
    env *= np.where(t > onset, np.maximum(sustain, np.exp(-max(.01,g.get(37,0))*math.log(10)/200*np.maximum(0,t-onset)/decay)), 1)
    off = env[min(round(hold*FS),len(env)-1)]
    env = np.where(t >= hold, off*np.exp(-math.log(1e5)*np.maximum(0,t-hold)/release), env)
    x *= env * 10**(-g.get(48,0)/200)
    # SF2 initial lowpass: simple two-pole approximation for preview only.
    if 8 in g:
        cutoff = min(FS*.45, 8.176*2**(g[8]/1200))
        alpha = 1-math.exp(-2*math.pi*cutoff/FS)
        for _ in range(2):
            state = 0.
            for i in range(len(x)):
                state += alpha*(x[i]-state)
                x[i] = state
    return x


def wav(path, x):
    with wave.open(str(path), 'wb') as w:
        w.setparams((1, 2, FS, 0, 'NONE', 'not compressed'))
        w.writeframes((np.clip(x,-.98,.98)*32767).astype('<i2').tobytes())


def demo_midi():
    def vlq(n):
        out = [n & 127]
        while n > 127:
            n >>= 7
            out.insert(0, (n & 127) | 128)
        return bytes(out)
    track = b'\0\xff\x51\x03\x07\xa1\x20'
    for program in (0, 73, 30, 96, 40):
        track += b'\0\xc0' + bytes((program,))
        for note in (60, 64, 67, 72):
            track += b'\0\x90' + bytes((note, 100))
            track += vlq(180) + b'\x80' + bytes((note, 0))
            track += vlq(60) + b'\xff\x01\0'
        track += vlq(480) + b'\xff\x01\0'
    track += vlq(960) + b'\xff\x2f\0'
    return b'MThd\0\0\0\x06\0\0\0\x01\x01\xe0MTrk' + struct.pack('>I', len(track)) + track


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('sf2', type=Path)
    ap.add_argument('--out', type=Path, default=ROOT/'package/MT6250-FM')
    ap.add_argument('--dll', type=Path, default=ROOT/'build/OpenMA5.dll')
    ap.add_argument('--iterations', type=int, default=1800)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    data, chunks, ph, ih, inst, presets, headers = parse_sf2(args.sf2)
    samples = np.frombuffer(chunks[b'smpl'], '<i2')
    engine = Engine(args.dll.resolve())
    report = {'source_sha256': hashlib.sha256(data).hexdigest(), 'method': 'quantized DLL-rendered harmonic fit; five melodic sources; original drums unchanged',
              'iterations_per_algorithm': args.iterations, 'sources': [], 'presets': []}
    fits, records, ref_parts, fm_parts = {}, [], [], []
    try:
        for i, g in enumerate(inst):
            if not g.get(54,0) & 1:
                continue  # drum source is intentionally not converted
            header = headers[g[53]]
            name = ih[i][0].split(b'\0')[0].decode('ascii')
            print('Fitting', name, flush=True)
            config, loss, count = fit(engine, target_spectrum(samples, header), 6250+i, args.iterations)
            env = envelope(g)
            p = patch_from(config, env)
            ref = reference(samples, header, g)
            engine.begin(p)
            audio = engine.render(round(.8*FS))
            engine.check(engine.midi(engine.h,0x80,60,0))
            audio = np.r_[audio, engine.render(round(.7*FS))]
            # Keep fitted TLs: scaling feedback carriers also changes their timbre.
            # Equal-RMS previews are for timbre comparison, not bank loudness.
            peak = max(np.max(np.abs(ref)), 1e-9)
            ref = ref*.7/peak
            rms_ratio = np.sqrt(np.mean(ref**2))/max(1e-9,np.sqrt(np.mean(audio**2)))
            audio *= rms_ratio
            headroom = min(1., .95/max(np.max(np.abs(audio)),np.max(np.abs(ref)),1e-9))
            audio *= headroom
            ref *= headroom
            wav(args.out/(name.replace(' ','_')+'-SF2-reference.wav'), ref)
            wav(args.out/(name.replace(' ','_')+'-FM.wav'), audio)
            ref_parts.extend((ref, np.zeros(FS//3)))
            fm_parts.extend((audio, np.zeros(FS//3)))
            fits[i] = p
            report['sources'].append(dict(name=name,sample=header[0].split(b'\0')[0].decode(),loop_frames=header[4]-header[3],
                                           config=config,envelope=env,loss=loss,candidates=count))
            print(' ', name, 'algorithm',p.algorithm,'loss',round(loss,6),'candidates',count,flush=True)
        for rec, zone in zip(ph[:-1],presets):
            name, program, bankno = rec[:3]
            if bankno != 0:
                continue
            source = zone[41]
            if source not in fits:
                raise ValueError('Unconverted melodic source')
            # This SF2 has only instrument assignment/keyrange at preset level.
            if set(zone)-{41,43,'_layers'}:
                raise ValueError('Preset-level generator requires additional mapping')
            name = name.split(b'\0')[0].decode('ascii')
            p = Patch.from_buffer_copy(fits[source])
            if zone.get('_layers',1) > 1:
                delta = round(20*math.log10(zone['_layers'])/.75)
                for j in {0:[1],2:[0,1,2,3],3:[3],4:[3],5:[1,3],6:[0,3],7:[0,2,3]}[p.algorithm]:
                    p.op[j].tl = max(0,p.op[j].tl-delta)
            records.append((name, program, p))
            report['presets'].append(dict(program=program,name=name,source=source,layers=zone.get('_layers',1)))
        programs = [p for _,p,_ in records]
        if len(programs) != len(set(programs)):
            raise ValueError('Duplicate GM program')
        report['missing_programs'] = sorted(set(range(128))-set(programs))
        for ext in ('vm5','vm3'):
            path = args.out/('MT6250-FM.'+ext)
            path.write_bytes(bank(records,ext=='vm3'))
            # Fresh handle: round-trip packed records must reproduce the in-memory patches.
            verify = Engine(args.dll.resolve())
            try:
                verify.check(verify.load(verify.h,str(path.resolve()).encode()))
                for name, program, p in records:
                    engine.begin(p,program)
                    expected = engine.render(1024)
                    verify.begin(program=program)
                    actual = verify.render(1024)
                    if not np.array_equal(expected,actual):
                        raise AssertionError('%s round-trip mismatch: %s' % (ext,name))
            finally:
                verify.destroy(verify.h)
            report[ext] = dict(bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),roundtrip_presets=len(records))
        wav(args.out/'All-sources-SF2-reference.wav',np.concatenate(ref_parts))
        wav(args.out/'All-sources-FM.wav',np.concatenate(fm_parts))
        (args.out/'MT6250-demo.mid').write_bytes(demo_midi())
        (args.out/'fit-report.json').write_text(json.dumps(report,indent=2)+'\n')
        print('Wrote',len(records),'melodic presets in VM3 and VM5; verified all',2*len(records),'packed patch renders.',flush=True)
        from build_mt6250_bank import build
        build(args.sf2,args.out)
    finally:
        engine.destroy(engine.h)


if __name__ == '__main__':
    main()
