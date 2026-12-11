# Velocity, stream levels and default instruments

Follow-up: [MA3 factory-volume profile correction](VOLUME_PROFILE_FIX.md)
fixes the factory-bank path, which was still using modern curves in MA3 scores.

Follow-up: [PCM_DRUMS.md](PCM_DRUMS.md) adds embedded Yamaha-derived PCM drum data
and corrects PCM envelopes, instrument panning and quantized velocity. Optional
FM bank files remain external; the seven drum waveforms no longer require them.

This update addresses the reported changing PCM-stream loudness, weak/missing
note-velocity behavior and incorrect instrument character in `Leningrad-Mamba.mmf`.
The references are the user's unchanged original Yamaha DLLs and `mmfrender`.

## Bugs fixed

### Compact notes discarded velocity state

SMAF status `8n` is a note **without a new velocity**, not a MIDI note-off and not
an instruction to use velocity 64. It inherits the last explicit `9n` velocity
on that channel. The initial value is 100 in the measured MA5 score path and
64 in the legacy MA3 path. OpenMA5 previously used 64 for every compact note.

This affected FM, pitched PCM and stream triggers alike. A loud clip followed
by a compact trigger became quieter; a soft clip could suddenly get much louder.
The parser now retains independent per-channel state, with regressions covering
retriggering, interleaved channels and both initial-value profiles.

### Streams incorrectly followed instrument volume

Controlled original-DLL tests show that mono stream playback ignores score-channel
CC7 volume and CC11 expression, including values sent **before** its trigger.
Pitched PCM instruments do respond to those controls. OpenMA5 used the same gain
path for both, causing unintended level changes in clips when instrument controls
changed. These paths are now separate. Stream trigger velocity remains supported,
and stream pan still responds to channel pan changes while playing.

The measured legacy MA3 stream and packed-voice velocity/level responses also
differ from MA5. A single fixed PCM multiplier did not describe them. Separate
interpolated response curves now cover the measured FM, PCM and stream profiles.
Decoded VM-bank and explicit native-API patches retain their modern internal
parameter level space; an old VM3 container is not itself legacy SysEx encoding.

### Timed master volume was missing

The original ignores Yamaha command 00 master messages in **setup**, but applies
them in the **timed score**. The earlier setup-only experiment therefore missed
an important path used by Mamba and other real files.

Timed master commands are now supported with separately measured legacy FM/PCM
responses. Running streams retain their trigger's master level. Legacy packed
FM/PCM voices do likewise; modern FM/PCM voices respond during playback. The
measured stream mode-2 command-0B gain adjustment is supported too. The last
command-0B parameter is not speculatively interpreted as volume or pan.

## Why Mamba's instruments were wrong

Mamba contains no embedded FM instrument definitions. Its ordinary melodic parts
use default GM programs, including guitar, organ, bass and brass programs.
OpenMA5 was substituting its small generic ROM-free starter patches. This is a
bank-selection problem, not evidence that two-operator routing stopped working.

There is now optional default-FM-bank configuration in `OpenMA5.ini` beside the
core DLL. This local build is configured to read the user's existing:

- `I:\Workspaces\YamahaMA5EMUReverse\voice\DefMA3_32.vm3`
- `I:\Workspaces\YamahaMA5EMUReverse\voice\DefMA5_32.vm5`

The MA3/MA5 score/reset profile selects the appropriate default bank. Embedded
voices and explicit `OMA5_SetPatch` / `OMA5_LoadBank` definitions have priority.
Only FM entries are used as automatic defaults; non-FM records are skipped so
absent Yamaha sample ROM does not turn a default program into silence.

No Yamaha voice bank is copied into this repository, and no original Yamaha
emulator DLL is loaded by OpenMA5. The INI points to user-owned local files.
Relative bank paths are resolved relative to `OpenMA5.dll`, not the host CWD.
Without an INI the starter presets remain available. A configured path must exist;
see `OpenMA5.ini.example` when moving the build to a different directory/machine.
The core DLL, not just the CLI, handles this configuration, so native hosts and
the compatibility adapter share it.

## Measurements

The initial controlled MA5 stream velocity-100/compact-repeat probe measured:

| Window | Original RMS | Old OpenMA5 RMS | Updated RMS |
|---|---:|---:|---:|
| Explicit first trigger | 0.528605 | 0.531887 | 0.531887 |
| Compact repeated trigger | 0.528605 | 0.199886 | 0.531887 |

For the real isolated first Mamba stream, original RMS is **0.112220** and updated
RMS is **0.114030** with the timed master path included. Both retain essentially
the same dominant frequency. Mamba's isolated organ context now selects the
supplied FM definition and matches the reference's approximately **987.316 Hz**
dominant peak instead of the generic fallback's approximately 493.652 Hz peak.
Those are spectral measurements, not proof of sample-exact instrument timbre.

`research/dynamics/runs/final/report.json` contains 212 controlled capture
comparisons covering explicit/implicit velocity, channel volume/expression/pan,
master volume, stream settings and legacy/modern profiles. For the measured early
and late RMS windows above 0.002 full scale, maximum level error is approximately
**0.30 dB** in this calibration set. These cases informed the curves; they are
not independent holdouts or a full-MMF fidelity score. Stereo pan distributions
are retained separately in the metrics. Source run folders preserve intermediate
OpenMA5 captures; their `openma5` entries are development states, not one unified
pre-fix binary. `updated` in the final report is the delivered DSP behavior.

Control experiments found no stream gain dependence between 8/16 kHz and confirmed
low-nibble-first ADPCM against a real stream; nibble order was not changed. Native
filtering/resampling still differs from the independent decoder/resampler.

## Verification and listening

Actual VS2010 Win32 Debug and Release builds each pass **16 integration tests and
13 DLL/compatibility tests**. New checks cover per-channel inherited velocity,
stream/instrument controller separation, timed versus setup master messages,
master latching and isolated optional-bank selection/override behavior using
generated fixtures, without requiring Yamaha assets for the tests. Final build
logs are under `research/dynamics/runs/build-validation-final`.

Updated full preview:
`build/dynamics-preview/Leningrad-Mamba-fixed-v2.wav`

Original-renderer reference:
`build/dynamics-preview/Leningrad-Mamba-original.wav`

The first `Leningrad-Mamba-fixed.wav` is an intermediate capture before the timed
master correction; use `fixed-v2` for the final comparison. The original trims
silence, while OpenMA5 retains its normal release tail.

FM remains approximate: effects, pitch envelopes, exact KSL/feedback behavior and
sample-ROM contents are not complete. Optional FM definitions improve default
instrument selection but do not make the synth hardware- or sample-exact. Other
stream codecs/stereo, HPS tracks and full ATS/SGHemu host compatibility remain
outside the implemented contract.

Reproduce new native captures with a fresh output directory:

```bat
python research\dynamics\probe.py --out research\dynamics\runs\new-captures
python research\pcm\validate_builds.py --out research\dynamics\runs\new-build-check
```

The probe harness uses the local MOD2MMF encoder; the production DLLs do not.
