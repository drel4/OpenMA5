# Burning Heart: per-program FM key tracking

The reported marimba-like part is the file's custom melodic FM program 115,
on zero-based channel 6. It is not a general tuning error or a missing octave
field. The other isolated tonal parts already followed Yamaha closely.

## Root cause

The original SMW engine selects a **program-specific key-to-FNUM/block lookup**
before the hardware applies the FM octave field. Ordinary chromatic instruments
use profile 0. Programs 115–119 and 122–127 use seven other profiles, with
compressed keyboard response and different centers. Custom FM definitions do
not disable those profiles; changing only the program number changes Yamaha's
tuning even when the operator parameters remain identical.

Relevant original-DLL analysis under `research/regressions/`:

- `native-note-handler.c.txt`: note-on dispatch and frequency setup.
- `native-key-frequency.c.txt`: melodic versus percussion lookup context.
- `native-pitch-keyscale.c.txt`: `100c4550` selects a profile through the program
  index, then looks up a 13-bit FNUM/block word by MIDI key.
- `native-pitch-profiles-final.txt` and `native-pitch-coefficients.txt`: recovered
  numeric response coefficients. These are not waveform/sample data or code.

## Implementation

`fm_pitch_profiles.inc` supplies the seven nonchromatic response profiles. The
normal chromatic path is unchanged. The selected profile is latched with each
new melodic FM voice and participates in pitch, detune key-code lookup and
envelope key scaling before the normal octave/block clamp.

This is instrument-program behavior, not a Burning Heart filename exception.
Both MA3/06 and MA5/07 definitions are covered, including alternate melodic
bank LSBs. PCM instruments, Mwa streams, percussion-bank kit selection and the
separate HandyPhone/raw-pitch path are not retuned. No public C structure or
exported signature changed. Lookup adds no per-sample transcendental math.

## Differential result

The original custom patch, setup and controller context were retained. A native
pitch grid checks the response rather than interpreting only a timbral harmonic.

| MIDI key | Original Yamaha Hz | Before OpenMA5 Hz | Corrected OpenMA5 Hz |
|---:|---:|---:|---:|
| 48 | 402.83 | 261.47 | 402.85 |
| 60 | 570.58 | 522.95 | 570.58 |
| 72 | 805.62 | 1045.90 | 805.62 |
| 84 | 1141.07 | 2091.80 | 1141.06 |
| 96 | 1611.3 | 4183.59 | 1611.24 |

Values are spectral measurements of a decaying FM patch; tiny analysis-window
differences are not additional transposition. The AArch64 render measures the
same 1141.06 Hz for the reported isolated note. A valid MA5/07 version with its
phrase container independently confirms the same profile behavior.

Evidence folders:

- `burning-heart-before/`, `burning-heart-pitch-grid-valid/`.
- `burning-keyscale-grid-final/`: 51 native program/key cases, including normal
  controls and every nonchromatic melodic profile.
- `burning-ma5/with-phrase.*`: accepted MA5 reference fixture.
- `burning-heart-after/pitch-report.json`: corrected key sweep.
- `burning-build-validation/`: actual VS2010 Debug/Release builds, **56 tests
  each** (30 integration, 26 DLL/adapter), including the new program-profile
  test at both bank LSB 0 and 1.

Earlier `burning-heart-pitch-grid/` attempts did not replace the note byte and
are not a pitch sweep. The MA5 fixture without phrase metadata was rejected by
the native loader and is not a reference measurement.

## Deliverables

Windows binaries are rebuilt in `build/` and `build/Release/`. A fresh full-song
WAV is `build/tuning-fix-preview/Burning-Heart.wav`.
The rebuilt static AArch64 binary is installed at `/data/local/openma5`, with
`/data/local/openma5-data/Burning-Heart.mmf` as an unchanged test copy. Installation
uses an atomic rename so an already-running player is not interrupted; restart
playback to use the new binary. Deployment verification does not open audio.

Original MMF and Yamaha DLL files were not edited. ALSA default/Master routing
and the corrected same-color, three-ring host mapping are unchanged.
