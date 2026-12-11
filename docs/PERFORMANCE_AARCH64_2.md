# Second optimization pass: Station Lite

Measured on the user's Cortex-A53 Station Lite, 2026-10-31. These are silent
render benchmarks, not audible playback tests. No ALSA/mixer/service settings
were changed.

## Changes

- AArch64 mixes voices in 128-frame chunks, keeping operator/envelope state hot
  in cache. FM algorithm selection happens once per voice/chunk through eight
  specialized loops instead of once per sample.
- AArch64 uses hardware floor rounding for oscillator lookup/wrapping. The
  existing x86 path remains, preserving VS2010/x87 behavior.
- Both architectures cache feedback coefficients and whether a voice uses
  AM/vibrato, avoiding repeated work for unmodulated voices.

Sample rate, 64-voice limit, operator/envelope calculations and mixing order are
unchanged. No fast-math or floating-point contraction is enabled. The Burning
Heart pitch fix, PCM looping/release, numeric LED/vibro API and host-only ring
mapping remain intact. Windows is still C++03/VS2010, without new CPU/OS requirements.

## Native device measurements

First eight seconds, 48 kHz stereo, three runs per song; median wall time:

| Song | Before | After | Speedup | After, real-time ratio |
|---|---:|---:|---:|---:|
| classic_4 | 8.663 s | 4.719 s | 1.84x | 1.70x |
| Raindrops | 10.319 s | 5.947 s | 1.74x | 1.35x |
| Burning Heart | 8.048 s | 4.310 s | 1.87x | 1.86x |

Render time fell 42-46%. All nine final runs had zero late render blocks
(maximum block durations 7.459-9.369 ms). Peak RSS stayed unchanged in these
measurements: 3,368-3,896 KiB. This measures synthesis, not the complete ALSA
playback pipeline, and does not guarantee every song renders in real time.

Raw timings and calculated medians: [comparison.json](../research/performance2/comparison.json).
The baseline includes the preceding optimization and Burning Heart tuning fix.

## Audio and compatibility checks

- 1,494 AArch64 synthetic cases: raw PCM byte-identical before/after. Includes
  all FM algorithms, waveforms, modulation, dense 64-voice mixes, key profiles,
  PCM loops/endings, controllers and irregular render sizes.
- Nine eight-second real-song excerpts: raw PCM byte-identical, covering HPS,
  mixed ATR/HPS, compressed/stereo streams, Burning Heart, classic_4,
  BriBUMER 2 and Raindrops (32/48 kHz).
- 1,410 Windows synthetic cases: identical output fingerprints.
- Actual VS2010 Debug and Release: 56 tests each (30 integration + 26 DLL).
- Strict native C ABI/exports/dependency audit passed.
- Final AArch64 binary under QEMU: all 30 integration tests passed.

Harnesses, snapshots and logs are under [research/performance2](../research/performance2).
The default ALSA device continues to respect the Station's software Master
volume. No audible tests were run during this pass.

## Deployment

The static binary is installed at `/data/local/openma5` by atomic rename; an
already-running player keeps its old image until restarted. The rollback binary
is `/data/local/openma5-perf2-before`. Default banks remain alongside the player
in `openma5-data/`.

Final SHA256: `db4e69e721ccf48dd5a09b1735b5a70765248562eac9a75da8fe2ddf01822a74`.
