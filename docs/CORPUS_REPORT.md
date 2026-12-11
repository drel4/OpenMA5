# External MMF library audit and PCM codec additions

Source: `G:\jp.co.ymm.android.ringtone`, 158 MMFs. All source files are read-only;
ASCII-named workspace copies retain the exact original bytes for reproducibility.

## File-format coverage

| Class | Files | Current result |
|---|---:|---|
| Uncompressed Mobile Standard, format 2 | 139 | Parse and dispatch |
| HandyPhone Standard, format 0 | 13 | Unsupported |
| Compressed Mobile Standard, format 1 | 1 | Unsupported |
| MA7 format 3 | 1 | Unsupported |
| Standalone audio-track files | 4 | Unsupported |

The first scan loaded 138 files and rejected five containers for root-size
mismatches. All five have valid CRCs at the declared MMMD boundary: four append
two bytes, and `50Cent-Indaclub.mmf` appends more metadata. Parsing now honors
that boundary, warns about trailing data and retains CRC checks. One more file
loads; the other four now reach the correct unsupported-format diagnostic.
The count is parser/event/asset coverage, **not a listening-quality score**.

## Implemented fixes

- Signed PCM8 (`Mwa` format 0x01) and unsigned/offset-binary PCM8 (0x11).
- Stereo PCM8 (0x81/0x91), with interleaved byte channels.
- Stereo Yamaha ADPCM4 (0xA0): each byte is one stereo frame, low nibble left
  and high nibble right, with independent decoder histories. Splitting the
  payload into two planar halves was experimentally disproved by native renders.
- Stereo interpolation and EOF/gate timing use **frames**, not scalar samples;
  clips retain channel separation and do not acquire twice the proper duration.
- `Hello.mmf` declares EP=895 for a supplied 894-frame RAM waveform. Yamaha plays
  it; the prior core rejected it. One-frame overhangs now get a bounded final-frame
  hold. Larger truncations and missing waveforms are still rejected/reported.
- Explicit Yamaha melodic bank 124 overrides GM channel-10 percussion mode.
  A native controlled PCM probe gives 500 Hz on both channels 1 and 10; the old
  core incorrectly gave 250 Hz on channel 10. No matching instance was found in
  this library audit, but the native-reproduced routing bug is regression-tested.
- CLI help no longer incorrectly lists all stream audio and PCM drums as unsupported.

Newly audible stream assets include:

| File | Previously skipped data |
|---|---|
| `bazar carrot beta ma-3 release.mmf` | Four unsigned PCM8 streams |
| `dashmmf.mmf` | One unsigned PCM8 stream |
| `skrillex.mmf` | Two unsigned PCM8 streams |
| `Poly13.mmf` | Two stereo ADPCM4 streams |

The library contains 201 mono ADPCM4, seven unsigned PCM8 and two stereo ADPCM4
stream chunks. Their presence does not imply all are triggered by the score.
No new Yamaha waveform assets were embedded in this pass.

## Remaining PCM findings

The audit's missing-PCM file count drops from nine to four. Remaining references:

| File | Stream IDs referenced without a matching Mwa asset |
|---|---|
| `808.mmf` | 1 |
| `ATC - Around the world LG2.mmf` | 2 |
| `Aydamir_Mugu_Chernie_glaza.mmf` | 2, 3 |
| `Melody 11.mmf` | 1, 2 |

These are not automatically replaced with generic drums or invented audio.
In particular, a successful dispatch audit cannot prove that every PCM drum
sounds right. Instrument timbre, envelopes, effects and hardware scheduling
remain approximate; a specific audible drum failure needs its own comparison.
Typical setup command 07 remains unimplemented and is reported by the scanner.

## Evidence and validation

- `research/corpus_inventory.py`, `research/corpus_scan.cpp`: bounded parser and
  event/asset census. The C++ scanner dispatches events without rendering audio;
  it is not a timing or voice-lifetime test.
- `research/corpus/runs/initial`, `final`, `final-verified`: staged inventories,
  original-byte copies and per-file logs. `final-verified` is current.
- `research/corpus/codec_probe.py`: independent packed codec fixtures compared
  with the original local MA5 DLLs through `mmfrender`. Controlled native and
  core channel RMS levels agree within roughly 0.06 dB at the tested settings.
- `research/corpus/real_streams.py`: isolates actual streams from four library
  files and retains original/core WAV comparisons in `runs/real-streams`.
- `runs/hello-before`, `hello-after`: original audible sample versus the formerly
  silent core and its repaired output.
- `runs/bank124-channel10`: original routing/pitch mismatch reproduction.
- Actual VS2010 Win32 Debug and Release each pass **44 tests** (22 integration,
  22 DLL/adapter). Logs: `research/corpus/runs/build-validation`.

New regressions cover PCM8 signedness, stereo separation and decoder state,
frame-based duration, malformed stereo frames, bounded sample overhangs, explicit
bank routing and declared-root CRC validation with trailing metadata.

Full-file previews:

- `build/corpus-preview/Hello.wav`
- `build/corpus-preview/Poly13.wav`
- `build/corpus-preview/Bazar-carrot.wav`

Core and compatibility DLLs remain independent of the original Yamaha DLLs,
with unchanged public C structure layouts and export names. No Android app,
reference renderer, original emulator DLL or source-library MMF was modified.
