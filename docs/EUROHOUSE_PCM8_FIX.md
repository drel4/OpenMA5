# EuroHouse vibro-associated instrument

The Mobile channel-status byte is `0x20` on zero-based channel 2 (MIDI channel
3). That part uses bank 124 / LSB 1 / program 38, custom RAM wave 1, with notes
24 and 36. It is an ordinary PCM instrument, not the AL part on channel 6.

## Cause and fix

OpenMA5 discarded the PCM voice's sample-format bits and decoded every setup
waveform as ADPCM4. This particular voice uses signed PCM8. Its raw signed-byte
waveform was therefore decoded as unrelated ADPCM predictor/delta data.

The voice now selects the recovered hardware formats:

| Format | Interpretation |
|---|---|
| 0 | Yamaha ADPCM4 |
| 1 | Little-endian signed PCM16 |
| 2 | Unsigned/offset-binary PCM8 |
| 3 | Signed PCM8 |

Raw setup waveform bytes are retained and decoded lazily/cached by waveform ID
and voice format. This follows Yamaha's behavior: the waveform declaration's
format byte is advisory; playback uses the voice's format bits. Replacing a
waveform invalidates its caches without modifying already sounding voices.
`OMA5_SetWave` still accepts decoded PCM16 and is not reinterpreted. No public C
ABI structures changed. AL, stream routing and vibro presentation are unchanged.

Evidence: SMW `1000d040` copies raw setup wave data without decoding the header
format; HW `100129a0`, `10012e80`, `10012c30`, and `100130f0` implement the four
sample paths. The native decompiles and census are under `research/features/`.

## Silent validation

- Real channel-2 stem, first six audible seconds: OpenMA5/Yamaha RMS ratio
  **1.36848 before -> 1.01615 after**. This is not a claim of sample accuracy.
- Six isolated native probes: notes 24/36/60 with 76/500 ms gates. Corrected
  OpenMA5 RMS differs approximately **0.53–0.56%** from Yamaha, with closely
  matching spectra. See `research/features/euro-pcm/comparison.json`.
- Those six fixtures render byte-identical PCM16 samples on Windows and ARM.
- VS2010 Debug and Release: **32 integration + 40 DLL tests** passed each.
- QEMU AArch64: 32 integration tests plus silent fake-aplay playback tests passed.
- New regressions compare the three linear PCM formats against independent
  decoded-PCM input, verify voice-format precedence, and check active-note sample
  snapshots across waveform replacement.
- Station's isolated PCM8 probe rendered silently with zero late blocks.
  No speaker playback, mixer changes or LED changes were performed.

Preview: `build/pcm8-preview/EuroHouse.wav`.
Windows binaries are in `build/` and `build/Release/`.
Station `/data/local/openma5` SHA256:
`bbdf5067dad3b5121b4a72605c375089dba2c0b7d55b0ef233f6d5509555c6ec`.
Rollback: `/data/local/openma5-before-pcm8-20261101`.
