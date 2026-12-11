# OpenMA5 FM investigation and comparison report

## Outcome

The requested FM research milestone produced a repeatable native-reference
harness, controlled experiments for every named FM area, implemented corrections,
regressions, and retained before/after evidence. It did **not** attempt full chip
emulation, an MMF editor, or ATS/SGHemu hardware compatibility.

The final candidate is the DLL in `research/fm/final-v8-core/`, also installed in
`build/`. Its SHA256 is:

```text
f4bc8280d2454a50b812d24a0b88e16a70dec3f88c2ab93bfbba5a6c769e96cb
```

The native C API and separate `OpenMA5Compat.dll` architecture remain intact.
Both VS2010 Win32 Debug and Release builds pass all **18 regression tests**.

## Scope and reference

The unchanged local Yamaha SMW/HW pair is pinned in run manifests:

| Reference | SHA256 |
|---|---|
| `M5_EmuSmw5.dll` | `76630ad519f0e357c7ce39254feb0e2342bc7995b9f5727220d4e024fbd6d299` |
| `M5_EmuHw.dll` | `953a01844c11b092e40f453886be857259266e231123eb87a3dfc49267ebff51` |

Reference projects and binaries were read, not edited. Ghidra imported the HW
DLL into a workspace-owned database; decompilations remain analysis artifacts,
not compiled source. Findings were treated as hypotheses and corroborated with
parameter sweeps. No Yamaha DLL, sound ROM, or waveform sample table is needed
by the implementation. Built-in waves are synthesized analytically.

The reference worker uses manual pull rendering, not the old host's automatic
audio mode. An initial silent bring-up attempt was retained and explicitly
invalidated. Independent packed-MMF/live-MIDI crosschecks verify both a plain
sine and AM without CC1: the final sine comparison has identical onset-aligned
steady RMS/frequency; AM RMS differs by 0.00044% and frequency by about0.000001Hz.

## Experimental method and coverage

Final comparison: **640 named cases**, each with JSON patch/event settings,
native/candidate WAVs, logs, and manifest hashes. Most use48kHz, fixed channel
controls, and one changed parameter. Explicit isolation/mixed/held-out cases
document their differences. Coverage includes:

- All8 algorithms: per-operator carrier isolation plus8 mixed-operator spectra.
- All32 waveform IDs;29 built-ins scored separately from3 unsupported external
  RAM IDs. Pure-wave probes disable the modulator with AR0, not merely TL63.
- Chromatic/octave tuning,16 multipliers, signed detune across5 octaves,
 4 native output rates, and render blocks of1/48/128/480 frames.
- AR/DR/SR/RR/SL sweeps, KSR, KSL and intermediate-note KSL hold-outs, EGT/XOF.
- Full nonzero MIDI velocity range, channel level/pan/expression sweeps,
 12 held-out joint note/velocity/volume cases.
- AM/DAM and VIB/DVB sweeps, all4 LFO rates, CC1 levels, voice-enable flags,
  and a24-case unset/zero/enabled-controller crosscheck.
- 17 held-out FM parameter sets from the user's VM5 bank. These are re-addressed
  to program0 with instrument pan/pitch-envelope held neutral, so this is a test
  of the FM parameter sets, **not** full-bank/GM-preset or handset fidelity.

Pitch controls use interpolated zero crossings over many cycles. Spectra use
normalized Hann-window FFT magnitudes. Envelope comparisons use10ms left-channel
RMS windows. Level comparisons use a steady window after controller startup.
Waveform shape NRMSE fits one amplitude scalar; absolute level is scored separately.
Silent/near-silent cases are not evidence of waveform fidelity. The report
generator rejects mismatched case definitions and sample/frame counts.

## Quantitative results

On **221 directly comparable initial cases** (the3 external-wave cases excluded):

| Metric | Initial median | Final median |
|---|---:|---:|
| Absolute steady-level error | 6.485dB | 0.0125dB |
| Envelope normalized RMS error | 52.90% | 0.145% |
| Magnitude-spectral cosine distance | 0.98887 | 0.000000375 |

These are results for this controlled corpus, not a global accuracy percentage.
Much of the initial spectral error came from the octave/routing mistakes.

| Final subset | Median | Worst observed |
|---|---:|---:|
| 29 built-in waves, gain-fitted waveform NRMSE | 0.0181% | 0.574% |
| 29 built-in waves, absolute steady-level error | 0.0144dB | 0.0337dB |
| 8 algorithm mixes, spectral cosine distance | 0.00000112 | 0.0000871 |
| 54 envelope controls, envelope NRMSE | 0.191% | 15.79% |
| 12 held-out combined levels, absolute steady error | 0.374dB | 0.491dB |
| 17 held-out bank parameter sets, spectral distance | 0.00000107 | 0.000136 |
| 17 held-out bank parameter sets, envelope NRMSE | 0.168% | 9.33% |
| 17 held-out bank parameter sets, steady-level error | 0.0126dB | 0.775dB |

Signed-detune hold-outs differ by at most **0.00844 cents** at48kHz. The sine
controls at22050/44100Hz retain about **0.0898 cents** tuning error;32000/48000Hz
controls are much closer. This is not exhaustive coverage of extreme notes/bends.

Figures:

- [Envelope and AM comparison](../research/fm/runs/final-v8/envelope-am-comparison.png)
- [All8 mixed-algorithm spectra](../research/fm/runs/final-v8/algorithm-spectra.png)
- [Initial multiplier/tuning correction](../research/fm/runs/routing-tuning-v2/pitch-comparison.png)

## Confirmed findings implemented

- MA5 algorithm numbering differs from the initial generic routing. Carrier
  sets/graphs are in [FM_EVIDENCE.md](FM_EVIDENCE.md). Carriers are summed, not
  arbitrarily divided by their count.
- At48kHz the measured raw MA5 note69/MUL1 gives878.90625Hz, not the initial440Hz.
  Packed-MMF and live-MIDI paths agree. A measured FNUM grid now drives FM only;
  this is not a claim about standard GM tuning conventions.
- MUL0=.5;10/11=10;12/13=12;14/15=15. Detune is a signed key-dependent Hz offset
  applied before MUL, not a fixed-cents offset.
- There are29 built-in analytic shapes, including clipped sine, gated/rectified
  variants, triangle/saw families, the asymmetric waveform27, and exponential7.
  Phase lookup is1024 steps and reads before incrementing.
- Full-scale phase modulation corresponds to4 cycles. Feedback uses the proper
  nodes, previous2 samples, and shifts8..2 for FB1..7.
- FM attack is linear; decay/sustain/release are exponential with key-scaled rate
  indices. Zero rates hold, SL15 has a special near-silent target, and XOF can
  suppress key-off. The PCM envelope path was not replaced by this FM model.
- Velocity is nonlinear and quantized. Empirical attenuation data and calibrated
  FM-only channel curves replace the initial linear level model.
- AM uses triangular attenuation with1.3/2.8/5.8/11.8dB depths and runs independently
  of CC1. VIB requires its voice flag and nonzero CC1; CC1 ranges select the depth
  in the measured SMW MIDI path. LFO rates are1.9/4.2/6.1/7.2Hz and reset per voice.
- KSR/KSL, XOF and modulation fields survive native C, packed FM and expanded
  compatibility interfaces. Optional flag bits preserve the C layouts.

The first checkpoint mistakenly described AM as CC1-gated. The raw captures did
not support that statement. The targeted crosscheck exposed the interpretation
error; both the implementation and the bad test assumption were corrected before
this final candidate. Earlier captures/reports were retained, not rewritten.

## Approximations and unresolved behavior

- **Maximum feedback remains visibly different.** FB7 preserves similar energy
  but has spectral cosine distance0.213 and gain-fitted waveform NRMSE99.55%.
  Integer-sensitive feedback divergence is not hidden by the good FB0..6 results.
- Fast SR/transition cases retain up to15.8% envelope error. Sub-ms attack,
  envelope overshoot, very quiet tails and exact fixed-point rounding are modeled
  approximately. Few-LSB velocity signals can differ by about1.35dB.
- KSL is a log-linear approximation rather than the exact stepped table; intermediate
  key/control combinations and some preset transients remain imperfect.
- Native volume/expression ramp transients are not reproduced. Held-out combined
  levels have good steady levels but up to21.2% whole-envelope error from startup.
- LFO control is held on fixed32-frame voice intervals. The native implementation's
  small block-dependent variations are not reproduced exactly. Current block
  controls have up to0.32% envelope error.
- FM-wave RAM IDs15/23/31, instrument pan/pitch envelopes, effects and hardware
  voice budgets are not implemented. Extreme pitches, arbitrary rates, long dense
  polyphony and real hardware/analog output are not comprehensively characterized.
- The VIB depth model follows the measured SMW MIDI path, not a hardware-register
  API. No hardware/FIFO, ATS, or SGHemu compatibility claim is added by this work.

## Preservation and verification

`validate_builds.py` built the actual VS2010 Debug/Release configurations and ran
both suites against each build. Logs and binary hashes are in
`research/fm/runs/build-validation/results.json`. The9 integration tests plus9 DLL
tests cover PCM tuning/bend/gates, MA3 packing, MIDI tempo/running status,
malformed files, output preservation, instance isolation, exception boundaries,
measured FM routing/tuning/attack/level, flag round trips and modulation semantics.

`OMA5_Operator`/`OMA5_Patch` remain44/212 bytes, existing21 core and7 compatibility
exports remain, and the C consumer runs with the current core. The compatibility
DLL remains an independent adapter importing the core, not Yamaha binaries.

A full61.52s `MOD2MMF/out/updated/ma5/lhs_spor.mmf` render, with release tail, was
rendered through the initial archived core and final core. The complete WAVs are
byte-identical (SHA256 `067ac5df0ee1ebd3839c8c670a1353e58ec9f8776f71c069558d01f823e85443`).
This establishes preservation for that PCM corpus item, not every possible MMF.
The original Yamaha hashes above were rechecked unchanged.

## Reproduction and artifacts

See [research/fm/README.md](../research/fm/README.md). Use fresh output directories:

```bat
python research\fm\suite.py --select all,bank --engine openma5 --out research\fm\runs\new-open --core research\fm\final-v8-core\OpenMA5.dll
python research\fm\suite.py --select all,bank --engine yamaha --out research\fm\runs\new-native
python research\fm\validate_builds.py
python research\fm\final_report.py
```

The report generator recomputes from retained final/native PCM and rejects a
different archived core hash. `final-v8/comparison-summary.json`,
`per-case-comparison.json` and `precise-pitch-comparison.json` hold machine-readable
results. The pre-research DLL/source, native captures, patch specs, Ghidra scripts,
analysis and prior checkpoints remain available. The updated standalone demo is
`research/fm/runs/final-v8/demo-current.wav`.
