# PCM and Mobile stream update

**Follow-up:** the fallback-only octave fix below did not address the general
high-sounding embedded/banked FM voices. The subsequently discovered missing
voice-header octave field is fixed and documented in [TUNING_REPORT.md](TUNING_REPORT.md).
Subsequent [dynamics corrections](DYNAMICS_REPORT.md) supersede this milestone's
stream CC7/CC11 behavior, fixed MA3 gain multiplier and setup-only master-volume
hypothesis. The original ignored setup master messages but applied timed ones.

## Delivered

- Corrected the very quiet PCM mixer using controlled original-DLL renders.
  MA5 channel volume/expression and PCM velocity are nonlinear, not simple
  value/127 multipliers. MA3 packed PCM has a separate approximate level profile.
- Corrected the generated ROM-free fallback instruments' octave. Custom/banked
  FM voices retain the previously calibrated raw MA5 pitch interpretation.
- Added Mobile Standard `Mtsp` / `Mwa*` mono Yamaha ADPCM4 stream playback.
  Bank MSB 125/program 0, note N addresses one-based stream N+1. Playback uses
  the stream's sampling rate, not note transposition, pitch bend or modulation.
  Streams are one-shot, end at their gates, and use independent retrigger tokens.
  Channel volume, expression, pan and velocity affect output.
- Fixed short two-operator packed FM definitions (16 parameter bytes rather
  than unconditionally requiring 30). These occur in the supplied corpus.
- Added `OMA5_CAP_PCM_STREAM` (16). Existing C structure sizes and exports are
  unchanged. The existing native song API handles streams; the compatibility
  adapter remains its documented live-MIDI subset, not an ATS drop-in.

## Evidence and reproducibility

Reference: `I:\Workspaces\mmfrender\Release\mmfrender.exe`, using its original
Yamaha emulator DLLs. No reference binaries/projects or input MMFs were changed.
Generated inputs, WAVs, logs and metrics are under `research/pcm/runs`.

`research/pcm/probes.py` generates controlled MMFs and runs both renderers.
It uses the local MOD2MMF encoder for stream fixtures; production DLLs do not.
Frequency and RMS measurements use onset-aligned steady segments, because the
reference renderer trims silence. Measurements are calibration points, not
independent broad-fidelity validation or a claim of sample-exact output.

| Probe | Original | Before | Updated |
|---|---:|---:|---:|
| MA5 PCM RMS, volume/velocity 100 | 0.417742 | 0.049365 | 0.417778 |
| PCM note 60 frequency | 249.934 Hz | 250 Hz | 250 Hz |
| ADPCM stream RMS, volume/velocity 100 | 0.528605 | no stream | 0.528588 |
| ADPCM stream RMS, velocity 16 | 0.017660 | no stream | 0.017646 |
| ADPCM stream RMS, velocity 64 | 0.198658 | no stream | 0.198646 |

The original PCM deficit was approximately 18.55 dB at volume/velocity 100.
No blanket PCM transpose was applied: measured PCM tuning was already close.
The fallback FM A4 carrier is now approximately 439 Hz rather than 879 Hz;
custom raw MA5 MUL1 A4 still deliberately renders approximately 879 Hz.

Residuals include resampling/decoder/envelope differences, hard-clipping behavior
(stream velocity 127 RMS 0.7600 versus original 0.7794), interpolated controller
and velocity curves, and MA3 PCM level errors up to about 12% at the measured
middle-volume anchors. The initial and intermediate run folders preserve the
development experiments; `runs/final/metrics.json` describes the delivered DSP.
The master-volume hypothesis tested in `runs/master` was rejected: command 00
did not change native output in these fixtures, so no guessed attenuation was
added. Unknown commands remain counted as unsupported.

## Supplied corpus

`inspect_corpus.py` inventories all 16 `testmmfs` inputs; 13 contain stream chunks,
all mono ADPCM4. `corpus_render.py` renders bounded 20-second excerpts through
both engines. `runs/corpus/report.json` maps numbered WAVs to source filenames.

- OpenMA5 rendered 15/16 without parser/render errors.
- `atc_around_the_world.mmf` is explicitly rejected: it uses format-0 HPS tracks,
  not the supported format-2 Mobile score format.
- The original renderer returned success for all 16 excerpts.
- Successful rendering is not a sound-equivalence assessment. Some inputs still
  require ROM PCM, Analog Lite or unsupported settings, and mixed output can clip.

## Limits and verification

Only mono Yamaha ADPCM4 stream headers (`0x20`) are decoded. Stereo and other
codecs produce warnings; missing/unsupported stream references are silent and
counted instead of playing a substitute drum. Stream sample storage is separate
from pitched RAM waves and replaced when a new song player is started; reset
preserves the loaded streams. Decoded streams have a 32 MiB aggregate limit.
Loaded streams take precedence over matching drum notes on bank 125/program 0;
absent low reserved notes 0..12 are treated as missing streams.

Standalone ATR audio, HPS/compressed scores, Analog Lite, ROM sample contents,
stream-specific SysEx pan/settings, phrase loops and device LED/vibrator behavior
remain unsupported. Software voice allocation and mixing are not hardware-exact.

Actual VS2010 Win32 Debug and Release builds passed 12 integration tests and 10
DLL/compatibility tests each. Logs: `research/pcm/runs/build-validation`.
Regressions cover stream sample rate, gate stop, bend independence, retrigger
isolation, unsupported codecs, missing streams, short FM definitions and fallback
octave, as well as the existing custom-FM pitch/routing/envelope/LFO and C ABI tests.
The completed FM research reports and frozen FM binaries remain historical
artifacts; the PCM changes intentionally change current PCM output levels.
