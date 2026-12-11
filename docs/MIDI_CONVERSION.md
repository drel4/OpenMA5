# MIDI to MMF

The Windows and Linux CLIs can write self-contained, uncompressed Mobile
Standard SMAF score files. No Yamaha converter DLL is required.

```bat
openma5.exe --convert song.mid song.mmf --target ma5
openma5.exe --convert song.mid song-ma3.mmf --target ma3 --bank voices.vm3
openma5.exe --convert song.mid song-custom.mmf --target ma5 --bank MT6250-FM.vm5 --bank-lsb 1 --drum-kit 3
```

- `--target ma3|ma5`: MA5 by default. MA3 writes MTR5/version-06 setup with
  seven-bit-packed parameters/samples; MA5 writes MTR6/version-07 setup and
  phrase metadata. Both use native-loader-compatible 4 ms duration/gate timing.
  MA3 explicitly initializes its timed master volume to 100, including after
  GM resets; putting this in setup would be ignored by the original emulator.
  This avoids the very quiet legacy default. MA3/MA5 still have different
  velocity/controller/PCM level responses; equal loudness is not guaranteed.
- `--bank FILE`: optional VM3 or VM5 bank. Only definitions actually used by
  notes, and the RAM samples they reference, are embedded in Mtsu. Ordinary
  factory sounds need no external bank. The input bank's extension does not
  force the target: plain FM/PCM VM5 voices can be emitted for MA3 too.
- `--bank-lsb N`: select melodic user bank at MSB 124, LSB N (zero-based).
- `--drum-kit N`: select drum program N at MSB 125, LSB 0 (zero-based).
  When a selector is omitted, choose factory zero if supplied by the bank;
  otherwise choose its sole user bank/kit. Multiple nonzero choices require an
  explicit selector. Thus MT6250-FM banks automatically select LSB 1 / kit 3;
  MT6250-GM banks select LSB 0 / kit 0. MIDI program changes are preserved for
  melodies; an explicitly selected or sole nonzero drum kit overrides drum PCs.

Existing output files are never overwritten, including an alias of the input.
Invalid input, incompatible used voices, missing used PCM samples and invalid
selectors fail before output creation. MA3 rejects used MA5 AL/filter voices;
it does not silently discard their filter block. Unused voices are not emitted.

## Timing and MIDI behavior

Supports Standard MIDI formats 0 and 1 with PPQN timing, merging tracks and
applying tempo changes before quantizing absolute times to 4 ms. Notes become
SMAF note-on plus gate length. Velocity-zero note-ons are note-offs; overlapping
same-pitch notes pair FIFO per channel. Notes without an off are closed at the
song end, with a diagnostic. Very short/zero-length notes receive a one-tick
gate. CC120/123 also close pending note gates. Sustain and other channel
controllers remain in the timed sequence.

GM melodic/channel-10 addressing becomes MA bank MSB 124/125. Explicit MA
bank selections are supported; foreign MIDI bank MSBs are collapsed with a
diagnostic, not translated into corresponding GS/XG variation instruments.
GM1 reset and universal master volume are preserved. Other MIDI SysEx is
omitted with a diagnostic; proprietary MIDI voice/wave definitions are not
converted. Use a VM bank for custom sounds instead.

MA5 pitch bend has seven-bit precision in this file playback path; the low
MIDI bend byte is discarded with a diagnostic. MA3 retains both bytes.
MIDI text/lyrics/markers and arbitrary meta events are not retained. SMPTE
division and format-2 asynchronous MIDI are rejected by the MIDI reader.

This is instrument conversion, not rendered-audio wrapping. Hardware voice
stealing, wave RAM size and device-specific effects still affect playback.
The converter does not thin polyphony, approximate unsupported synthesis, or
guarantee arbitrary scores fit a particular handset. Per-wave embedded payloads
are limited to 32768 bytes; a sample total over 32 KiB produces a diagnostic.

"All notes retained" means overlapping notes are not removed to meet hardware
limits. A player/chip exceeding its available FM/PCM voices may steal/cut notes;
the message does not mean the converted file has unlimited polyphony.

## Validation

`tests/test_convert.py` checks tempo-map merging, note pairing, both target
encodings, bank selection, used-only sample embedding, PCM audio against an
independently constructed SMAF oracle, incompatible/missing resources and
non-overwrite behavior. The MT6250 melody and sampled-drum examples for both
targets also loaded successfully through the original Yamaha emulator's
`MaSound_Load` entry point. Both sampled-drum outputs produced nonzero audio
through the original Yamaha renderer. Windows Debug/Release each passed all
114 regressions, including the 12 converter tests; the Linux x86-64 build also
passed those 12 tests. The timed-master fix increased the original emulator's
MT6250 FM demo level by about 13 dB in the measured 50-350 ms window.
That is not a claim of physical-phone verification or level matching all voices.

The C ABI exposes `OMA5_ConvertMidi`; successful conversion loads the resulting
song into the handle for `OMA5_GetSongInfo` / `OMA5_GetSongWarning` and playback.
Conversion does not modify the synth's loaded user banks.
