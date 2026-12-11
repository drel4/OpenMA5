# General FM tuning correction

Follow-up: [DYNAMICS_REPORT.md](DYNAMICS_REPORT.md) fixes inherited note velocity,
legacy gain/master response and optional default-bank loading. The comparisons
below retain their original milestone scope and are not relabeled newer captures.

The high sound reported after the PCM update was a real, broadly exercised
OpenMA5 bug. The previous synthetic FM comparisons covered a neutral voice
header and missed the octave field used by many real instruments. Fixing only
the generated fallback patches did not fix embedded or banked FM voices.

## Root cause and implementation

The packed FM voice's first parameter byte has a two-bit octave/block-offset
code in bits 1:0. OpenMA5 previously skipped this along with the other header
bits. Most affected files requested a lower octave than that implicit default.

Inspection of the original `M5_EmuHw.dll` in Ghidra found:

- `1000e690`: voice setup selects a signed block offset from the two-bit code.
- The four offsets at `100ee120` are **+1, 0, -1, -2**.
- `1000d830`: pitch setup adds this offset to the note's block and bounds the
  result to 0..7. `1000d6c0` uses the resulting block for key scaling too.

Controlled output from the unchanged original Yamaha DLLs independently
verified these findings. At note 69/MUL1, codes 0..3 produce approximately
878.906, 439.453, 219.727 and 109.863 Hz. The earlier measured 878.906 Hz was
valid **for code 0**, not a reason to discard the other codes.

The fix preserves this field through packed MA3/MA5 setup, VM3/VM5 bank loading,
the native patch API and expanded compatibility messages. The expanded message
field is bits 1:0 of byte 13. Native C hosts can use the optional two-bit
`OMA5_PATCH_OCTAVE_SHIFT` flag field in `op[0].flags`; existing structure sizes
and exported signatures are unchanged. Zero still represents Yamaha code 0.
The generated ROM-free fallback patches explicitly use code 1.

FNUM normalization and the pre/post-offset block clamps are now modeled rather
than applying a blanket semitone subtraction. Detune and envelope key scaling
use the resulting pitch block; the existing approximate KSL calculation also
accounts for the selected octave. These matter for actual instrument spectra,
not only an isolated sine's fundamental. PCM/stream pitch is not transposed.

## Differential evidence

`research/tuning` contains analysis-only decompilations, reproduction scripts,
input fixtures, WAVs and reports. Reference rendering uses the user's unchanged
`mmfrender` and original Yamaha DLLs. No reference source/binary or input MMF was
modified. The pre-fix core/adapter/CLI are preserved in `baseline-core`.

| Real isolated instrument | Original Hz | Before Hz | Fixed Hz |
|---|---:|---:|---:|
| Boro Boro, channel 1 | 58.269 | 465.866 | 58.270 |
| Boro Boro, channel 2 | 698.731 | 1397.461 | 698.730 |
| Boro Boro, channel 4 | 931.006 | 1862.415 | 931.006 |
| Scatman, channel 3 | 348.999 | 1395.996 | 348.999 |
| ATB Liebe, channel 0 | 348.932 | 697.987 | 348.933 |
| Raindrops 40, channel 14 | 783.691 | 1567.383 | 783.691 |

149 first-note channel contexts were isolated from the supported format-2 test
files, retaining their setup definitions and prior controller/program state.
143 had measurable signals in both engines. Dominant spectral peaks within
5 cents of the reference increased from **49 to 117**; within 25 cents increased
from **55 to 124**. Approximately-one-octave-high peak cases decreased from
65 to 0 in this particular sample. Reports and binary hashes are in
`research/tuning/runs/corpus-final`.

Dominant spectral peaks are only a diagnostic: complex FM timbres can emphasize
different harmonics without a different fundamental. These counts are not a
claim of 117 sample-exact instruments or complete corpus fidelity. Residuals
include approximate FM timbre, missing ROM/Analog Lite voices, waveform/stream
settings and controller behavior. HPS tracks remain unsupported.

Additional checks:

- 28 controlled original-DLL FM probes: all four octave codes at notes
  0, 12, 24, 36, 69, 108 and 127. Maximum difference with the identical
  frequency estimator was below 0.00005 Hz for these fixtures.
- Four expanded live-MIDI octave probes match the original's pitch as well.
- PCM header control sweeps did **not** show the same octave behavior, so the
  FM correction was not incorrectly applied to PCM samples or streams.
- VS2010 Win32 Debug and Release builds each passed 12 integration and 12 DLL
  tests. Regressions cover boundary clamping, all octave settings, MA3/MA5 packed
  messages, VM3/VM5 banks, expanded compatibility and the unchanged C layouts.
  Logs: `research/tuning/runs/build-validation`.

The first corpus-isolation experiment retained obsolete phrase metadata and
failed; a subsequent experiment used MA5 metadata for MA3 files and was invalid
for those inputs. Both are retained as development artifacts. The version-3
context fixtures use the correct MA3/MA5 metadata, and their native captures are
the inputs to the final comparison. Earlier FM/PCM reports remain historical
milestones, not evidence that this subsequently discovered bug was absent.

Full updated previews are in `build/tuning-preview`: `Boro-Boro-fixed.wav`,
`Scatman-fixed.wav` and `Raindrops-fixed.wav`. These retain the known missing
ROM/unsupported-command limitations; they are not declared exact reproductions.
