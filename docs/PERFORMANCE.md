# Low-end-oriented engine optimization

This pass keeps VS2010/C++03, scalar Win32/x86, the static CRT and all 64 voice
slots. It does not lower sample rate, reduce polyphony, remove synthesis features,
or change the public C ABI. MA7 remains out of scope, and device visualization
remains in the host executable.

## Measured result

Median of three runs, same machine and in-process C API benchmark at 48 kHz,
512-frame calls. Times include API-call overhead but exclude parsing, WAV I/O
and hashing. Synthetic clips are 2.005 seconds; real-song clips are 8 seconds.

| Workload | Before | After | Improvement |
|---|---:|---:|---:|
| 1 FM voice | 25.67 ms | 9.43 ms | 2.72x |
| 64 four-operator FM voices | 724.39 ms | 548.80 ms | 24% less time |
| 64 looping PCM voices | 125.42 ms | 81.32 ms | 35% less time |
| classic_4 | 1.548 s | 1.114 s | 28% less time |
| BriBUMER 2 | 0.785 s | 0.551 s | 30% less time |
| Raindrops | 2.081 s | 1.505 s | 28% less time |

For 64 PCM voices sharing a 65,536-frame sample, measured process private-byte
growth drops from **11,366,400 to 3,047,424 bytes (73%)**. Those figures include
context/allocator overhead, not just sample bytes. Previously each voice cloned
the 128 KiB wave: 8 MiB of redundant voice sample storage in that workload.

These are measurements on the available modern Windows machine, not a certified
minimum CPU specification or a direct performance comparison with Yamaha ATS.
The separate synthetic setup-time field includes Python fixture creation
and is not used as a note-on latency measurement. Windows process-CPU counters
have coarse resolution for tiny workloads; the table uses high-resolution wall
timing around rendering. Actual XP/low-end hardware testing remains outstanding.

## Changes

- Build a slot-ordered active-voice list for each render block rather than
  scanning 64 slots for every output frame. Preserve voice summation order.
- Compute channel state only for channels with active voices.
- Hoist voice mixing coefficients and constant PCM advances out of the sample
  loop. Keep per-sample calculations when PCM modulation requires them.
- Skip unused global sine evaluation for FM-only/unmodulated PCM work, while
  preserving global LFO advancement through silence and FM passages.
- Replace feedback exponentiation with exact powers-of-two coefficients.
- Compute/wrap the FM table address directly and avoid general phase-wrap
  math on the common single-cycle path. Keep the large-step/negative fallback.
- Avoid unused FM-operator setup for PCM voices and unused PCM pitch setup
  for FM voices. FM oscillator calls no longer pass unused LFO/frequency values.
- Store decoded PCM as immutable reference-counted snapshots. Note-on shares
  storage and the cached sample peak instead of copying/scanning the full wave.
  Wave replacement leaves existing voices on their old snapshot; new voices
  receive the replacement. A shared guard frame preserves the accepted one-frame
  endpoint overhang without per-note padding allocations.

Reference counts are internal to the already serialized handle; no newer Windows
atomics/locking APIs or external libraries were added. Direct C++ Synth use
continues to require caller synchronization.

## Correctness and compatibility checks

- **1,410 old/new PCM fingerprints match exactly**: 1,392 FM cases covering all
  algorithms, 29 waveform IDs, feedback/LFO/pitch extremes and 8/44.1/48 kHz;
  plus 18 PCM cases covering modulation, idle-LFO continuity, varied render
  block sizes, bend, looping and the one-frame endpoint overhang.
- All ten benchmark workloads also have identical old/new PCM hashes, including
  the three real-song excerpts.
- Actual VS2010 Debug/Release each pass **55 tests**. A new regression checks
  that replacing a shared sample cannot change an active voice or leave a
  dangling sample pointer. Existing gate, release, voice-stealing, drum, stream,
  device-state, instance-isolation and DLL-adapter tests still pass.
- The strict native C example/ABI audit passes. Core imports remain KERNEL32
  only; no Yamaha DLL dependency was added.
- Core/player PE OS/subsystem versions remain **5.1**, with no new mandatory
  SIMD instruction-set switch. This preserves the existing XP-targeted build,
  but is not a substitute for executing it on XP.

## Reproducing measurements

Evidence and the preserved pre-optimization DLL/INI snapshot are under
`research/performance/`:

- `bench.py`, `before-final.json`, `after-final.json`, `comparison.json`.
- `audio_matrix.py`, `matrix-before-final.json`, `matrix-after-final.json`.
- `environment.json`: machine/build parameters and DLL/default-bank hashes.
- `build-validation/`: actual VS2010 build and regression logs.

Use 32-bit Python for the scripts, e.g.:

```bat
python32 research\performance\bench.py --build build --out after.json
python32 research\performance\audio_matrix.py --build build --out matrix.json
```

Release binaries are refreshed in both `build/` and `build/Release/`.
The remaining dense-FM cost is still the scalar operator/envelope sample loop;
this pass does not claim to match Yamaha's hardware budgets or every low-end CPU.
