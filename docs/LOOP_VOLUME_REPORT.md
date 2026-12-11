# PCM looping and FM/PCM/stream volume follow-up

Follow-up: the isolated tests below missed full-song voice pressure. See
[Raindrops cutoff fix](RAINDROPS_LOOP_FIX.md) for the subsequent allocator repair.

## Changes

- Verified existing instrument loops `[LP, EP)` against Yamaha: nonzero starts,
  three-frame and one-frame loops, fractional-rate interpolation and 48 kHz
  consumption. Basic forward repetition was already implemented.
- Fixed instrument EOF: `LP == EP` no longer kills the voice immediately.
  The final decoded frame holds while the envelope continues, responding to
  note-off/sustain/release. Streams remain finite clips, stopping at EOF or gate.
- Replaced independently interpolated MA5 volume/expression curves with a jointly
  measured response: 128x128 controller combinations, 26 gain levels, 16 KiB index
  table. Applies to FM and pitched PCM/drums through core and compatibility DLLs.
- Replaced sparse MA5 stream velocity interpolation with measured plateaus for
  all 127 nonzero velocities, using a quiet source to avoid clipping. Preserved
  stream CC7/11 isolation, channel pan and latched master-volume behavior.
- Packed MA3/06 levels remain a separate approximation. No C ABI changes.

Loop offsets are decoded sample frames, not ADPCM bytes. `LP > EP` is still an
invalid patch. Although the HW resampler has an `LP >= EP` branch, the original
SMW file path rejects a greater-than-EP definition. An experimental relaxation
was reverted after a native silent-output probe disproved its file semantics.

## Measurements

Reference: local original `M5_EmuSmw5.dll` / `M5_EmuHw.dll`, normal APIs and
`I:\Workspaces\mmfrender\Release\mmfrender.exe`, 48 kHz. Original files unchanged.
Live initialization uses manual pull mode. File metrics account for silence
trimming and use fixed windows rather than comparing different tail lengths.

| Controlled comparison | Before | Updated |
|---|---:|---:|
| Stream velocity 32, quiet source, absolute RMS error | +2.946 dB | -0.020 dB |
| PCM CC7=9 / CC11=127, RMS error | +5.56 dB | +0.057 dB |
| FM CC7=9 / CC11=127, RMS error | +5.56 dB | +0.031 dB |
| PCM/FM CC7=4 / CC11=127 | Incorrect audible output | Silent, as reference |
| Non-looping instrument after EOF | Abruptly silent | Held tail, as reference |

Twenty independently packed MMFs cross-check the live capture with both FM and
PCM, including both-low controllers: maximum updated non-silent RMS error is
**0.061 dB**. Quiet-stream absolute errors for velocities 10..127 are below
**0.131 dB**; the smallest velocities are sensitive to PCM16 quantization.
These fixture results do not imply complete-song or hardware-exact accuracy.

Evidence:

- `research/loops/probe.py`: original live controller capture, packed loop probes,
  quiet stream sweep; bounded native subprocesses.
- `research/loops/runs/baseline/gains-full.json`: all 16,384 controller pairs.
  Velocity-100 sweeps independently check gain separability.
- `research/loops/make_gains.py`: generates `src/gain_response.inc` from output
  measurements. Functional response data, not native code or waveform tables.
- `research/loops/compare_gains.py` / `runs/gain-crosscheck/report.json`:
  packed-MMF comparison of original, archived baseline and updated core.
- `research/loops/runs/final-verified`: final loop/stream WAVs and metrics.
  Earlier `updated`/`final` folders are intermediate investigations, including
  the rejected LP>EP experiment, not the final implementation contract.

Reproduce with fresh output directories:

```bat
python research\loops\probe.py --out research\loops\runs\new-loops
python research\loops\probe.py --streams --out research\loops\runs\new-streams
```

Live `--worker [--full]` mode needs installed 32-bit Python and original DLLs.
The synth itself needs neither Python nor original DLLs.

## Validation and previews

Actual VS2010 Win32 Debug and Release each pass **36 tests** (18 integration,
18 DLL/adapter). Final logs: `research/loops/runs/build-validation-final`.
Added tests cover attack-once repetition, one-frame loops, render-block
continuity, sustain/release, EOF tails, combined controls and stream EOF/levels.
The C host and DLL import/export audit pass. Core imports only KERNEL32;
compatibility imports core + KERNEL32.

Fresh full-song renders:

- `build/loop-volume-preview/Scatman.wav`
- `build/loop-volume-preview/Leningrad-Mamba.wav`

## Remaining approximations

Loops use predecoded PCM, not the native ADPCM decoder's finite cache. Exact
EOF cached-gain behavior, FM timbre/aliasing, effects and hardware scheduling
remain approximate. No stream auto-repeat or SMAF phrase-loop support was added;
those are separate from instrument LP/EP repetition.
