# HandyPhone, compressed scores, audio tracks and legacy SysEx

## Scope and results

This update adds MA2/MA3-era HandyPhone playback and compressed Mobile Standard
scores to the existing approximate MA5 engine. **MA7 is excluded at the user's
request** and remains an explicit unsupported-format error.

The fresh read-only library audit loads **157 of 158 MMFs**, versus 139 before:

| Newly accepted files | Count |
|---|---:|
| HandyPhone score files, including mixed score/audio files | 13 |
| Standalone audio-track files | 4 |
| Huffman-compressed Mobile Standard file | 1 |

This is parser/event-dispatch coverage, not a claim of correct sound for every
instrument. The audit still reports missing streams in the same four files:
`808.mmf`, `ATC - Around the world LG2.mmf`,
`Aydamir_Mugu_Chernie_glaza.mmf`, and `Melody 11.mmf`.
No substitutes are invented for absent assets. All 158 original source hashes
match the previous audit; user files and original Yamaha DLLs were not modified.

## Implementation

- HandyPhone-specific two-byte duration/gate encoding, compact notes, octave
  shifts, long/short controllers and up to four isolated four-channel tracks.
  Setup events run before time-zero notes across tracks.
- Huffman sequence decoder: BE32 decoded length, MSB-first pre-order tree,
  bounded depth/node count and 16 MiB maximum expanded sequence. Invalid or
  truncated data fails without partial song publication.
- ATR/Atsq/Awa playback: separate audio lanes and waveform namespace, up to four
  audio tracks, ADPCM4 or signed PCM8, mono/stereo decoding, documented sampling
  rate indices, finite EOF/gates and track volume/expression/pan. The real-library
  additions exercise mono ADPCM; other ATR combinations have less native coverage.
- Legacy `43 03` 18/28-byte two/four-operator FM definitions, with their own
  five-byte operator packing, bank assignment and octave field.
- `43 02/03 90 Bn xx F7` / `Cn xx F7` are low/high parts of a raw pitch word,
  **not MIDI bank/program commands**. High-byte bit 0x20 keys on/revives the voice;
  unflagged writes only change pitch. Repeated pitch writes do not allocate voices.
- Legacy `43 04 02 channel range F7` pitch-bend sensitivity, with track context.
- Native-observed HPS volume response, separate from modern score controller and
  velocity response. ATR has no per-note velocity and uses the legacy level path.
- Modern file-setup `43 79 06/07 7F 07 mode F7`: first valid mode wins; zero
  disables Mwa playback, one/two enable the software path. Does not disable ATR.
  This is **not** per-stream `0B` gain configuration or a live SysEx API contract.
- Compatibility DLL forwards the supported complete legacy messages to the core.
  Public C structures, signatures and exported ABI remain unchanged.

## Native evidence and verification

Reference: local `M5_EmuSmw5.dll` / `M5_EmuHw.dll`, rendered with `mmfrender`.
No reference DLL is loaded by the OpenMA5 runtime.

| Check | Retained evidence under `research/formats/` |
|---|---|
| Legacy voice decoding | `native-legacy-voice.c.txt` |
| Raw pitch/key flag | `native-hps-events.c.txt`, `runs/raw-pitch-verified/report.json` |
| HPS pitch/octave and gain | `runs/hps-after-calibrated/`, `runs/hps-dynamics-calibrated/` |
| All 128 HPS volume inputs | `runs/hps-volume-full/report.json`, `make_hps_gains.py` |
| ATR levels and setup mode probes | `audio_probe.py`, `runs/audio-validated-final/` |
| Setup-mode loader behavior | `native-config.c.txt`, `native-mode-effects.c.txt` |
| Mode-zero native equals zeroed-wave reference | `runs/native-stream-modes-17s/` |
| Fresh corpus | `runs/corpus-final/inventory.json`, `summary.json` |
| VS2010 Debug/Release builds and tests | `runs/build-validation-final/` |

Thirteen raw-pitch cases cover key-off versus key-on, zero FNUM, rollover and
block clamp. Measured output bins match the native reference; this separate path
does not globally transpose ordinary MIDI notes. HPS pitch/octave and selected
volume/expression probes agree closely with native steady-state output.

ATR probes at volume 32/64/100/127 now differ from native RMS by less than 2%
(about 0.17 dB), using a controlled 8 kHz ADPCM sine. Native volume zero has a
small output noise floor; OpenMA5 is exactly silent. This does not establish
bit-exact resampling or all controller combinations.

For setup mode, the real `dashmmf.mmf` stream first plays at 14.668 seconds;
17-second reference captures include it. Mode zero produces exactly the same
native PCM as replacing its unsigned PCM8 wave data with silence. Earlier
synthetic stream fixtures in `audio-controlled*` were rejected by native loading
and are **not** evidence for mode behavior. The final script uses the accepted
real container. Its early-window RMS values describe the FM intro, not the stream.

Both actual VS2010 configurations pass **51 tests each**: 28 parser/render tests
and 23 x86 DLL/adapter tests. Added regressions cover compressed/uncompressed
audio identity, malformed Huffman inputs, HPS octave/gates and track isolation,
ATR stored rate and volume, setup mode zero, raw key-on and silent zero FNUM,
and two/four-operator legacy definitions through both DLL interfaces.
The native C host builds with `/W4 /WX`; runtime dependencies remain system DLLs
plus the core import for Compat, never Yamaha DLLs.

## Listening previews

Fresh native-player renders are in `build/format-preview/`:

- `666-paradox-ATR.wav` — standalone audio track.
- `76317-HandyPhone.wav` — legacy score with direct pitch commands.
- `ATC-score-and-audio.wav` — combined score and audio tracks.
- `Ibiza-party-HandyPhone.wav` — legacy four-operator voices.
- `on-compressed.wav` — compressed Mobile Standard sequence.

## Remaining limits

MA7 is deliberately out of scope. The four-track limit applies to HandyPhone,
not arbitrary multiple Mobile Standard tracks. Track status/device routing,
Physical LED/vibrator output, phrase ranges, hardware scheduling and some synthesis
effects remain approximate or unimplemented. Unknown SysEx stays counted,
including legacy `43 03 91 ...` and the still-unemulated `0D` channel-specific
path; it is not silently advertised as supported. Native code shows `0D` selects
a channel with additional voice/control handling, but that is not enough to
claim its synthesis semantics. HPS/ATR/FM accuracy still varies by patch.

Subsequent update: numeric LED/vibro gate state and host-side console indicators
are implemented; see [device output](DEVICE_OUTPUT.md).
