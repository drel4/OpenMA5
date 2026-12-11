# Embedded PCM drums

Seven Yamaha-derived ADPCM waveforms and their 21 default drum definitions are
now compiled into `OpenMA5.dll`. They work without `OpenMA5.ini`, VM bank files
or either original Yamaha emulator DLL at runtime. The existing stable C layouts
and export names are unchanged. Core capability bit `OMA5_CAP_PCM_DRUMS` is 32;
the adapter exposes `OMA5_COMPAT_PCM_DRUMS` as bit 8.

## Coverage

| ROM wave ID | Family | MIDI drum notes |
|---:|---|---|
| 0 | Bass drums | 33, 35, 36 |
| 1 | Snares | 31, 38, 40 |
| 2 | Toms | 41, 43, 45, 47, 48, 50 |
| 3 | Closed/pedal hi-hat | 42, 44 |
| 4 | Open hi-hat | 46 |
| 5 | Ride cymbals | 51, 59 |
| 6 | Crash/Chinese/splash cymbals | 49, 52, 55, 57 |

Automatic defaults apply to GM percussion channel 10 (zero-based channel 9), or
Yamaha percussion bank MSB 125, for program 0 and programs 2..10. Program 1's
FM-only kit is not forcibly replaced. Supplied bank data has the same PCM
definitions for kits 0 and 10; user-bank programs 2..9 use those aliases.
Explicit custom patch definitions have priority, including custom RAM instruments
on these same notes. Optional default FM definitions are also respected.

An explicit PCM patch or packed MMF definition with `rom=1` / the ROM flag can
reference wave IDs 0..6 directly, with its own sample rate, loop and envelope.
ROM wave storage is separate from user RAM wave storage: `OMA5_SetWave(...,0,...)`
does not overwrite ROM wave 0. Other ROM IDs remain silent and counted as missing;
this is not the complete Yamaha melodic/sample ROM.

## Playback corrections needed for the drums

- PCM now uses the native envelope-rate family: linear attack and exponential
  decay/sustain/release, with rate-key selection derived from PCM source consumption.
  The previous approximate PCM envelope could leave looping tom/cymbal tails flat.
- PCM sustain rate is applied even when EGT is clear, as in the original engine.
- PCM XOF/key-off-ignore is parsed and respected. A 20 ms gate no longer truncates
  the kick/open-hi-hat samples when the definition requests a one-shot.
- PCM instrument pan/PANEN is decoded. Enabled instrument pan overrides channel
  pan, matching the factory tom/hi-hat/cymbal placement. RAM instruments without
  PANEN retain their existing channel pan behavior. The enabled PCM header bit
  was previously mislabeled as a pitch-envelope control in the older local loader.
- Modern pitched PCM uses the measured quantized velocity response rather than
  coarse interpolation; soft snare hits now track the original much more closely.
- The adapter preserves PCM pan and XOF. Native callers may use optional
  `OMA5_PATCH_PCM_PAN_SHIFT` and `OMA5_PATCH_PCM_PAN_ENABLE` fields in `op[0].flags`.

## Data provenance and reproduction

These are Yamaha-derived waveform bytes from the user's supplied emulator, **not
newly synthesized replacement samples**. `research/drums/embed_rom.py` uses the
original emulator's normal live-voice API to expose each ROM source buffer, then
reads it without modifying emulator memory. It verifies the original DLL hashes
before using build-specific inspection addresses. Voice parameters come from the
user's `YamahaMA5EMUReverse/voice/DefMA5_32.vm5`.

The extraction reads **11,198 encoded bytes**, representing **22,390 PCM frames**.
Generated source: `src/pcm_drums.inc`. Per-wave hashes, lengths, original-DLL
hashes and parameter provenance: `research/drums/rom/manifest.json`. The encoded
payloads are also retained there. The original reference projects/binaries were
not changed. No original executable code is compiled into OpenMA5.

Normal VS2010 builds only compile the checked-in/generated data include; they
do not require Python, Ghidra, bank files or original emulator DLLs. Decoding is
lazy, per synth instance, with immutable encoded data and separate ROM caches.

## Verification and previews

24 controlled comparisons cover all 21 notes, short kick/hi-hat gates and a soft
snare. `research/drums/runs/final/report.json` records original and OpenMA5 levels.
Early-window RMS errors are below **0.5 dB** in this set; most are around 0.1 dB
or less. For example:

| Probe | Original RMS, first 80 ms | OpenMA5 RMS |
|---|---:|---:|
| Kick 35 | 0.218897 | 0.220536 |
| Snare 38 | 0.245658 | 0.247453 |
| Floor tom 41 | 0.332829 | 0.335388 |
| Soft snare, velocity 32 | 0.027496 | 0.027754 |

The first comparison run's full-window RMS did not pad the reference renderer's
trimmed tails; the final run uses fixed, zero-padded windows. Intermediate capture
folders are retained rather than relabeled.

The 33-test suite (17 integration, 16 DLL/adapter tests) covers all drum notes
in an isolated DLL-only directory, absence of original Yamaha DLLs, kit/GM aliases,
custom patch priority, RAM/ROM isolation, unknown-ROM handling, packed MA3/MA5
ROM definitions, PCM decay, pan and key-off-ignore through the compatibility ABI.
Actual VS2010 Debug/Release logs are in `research/drums/runs/build-validation`.

Updated full-file previews:

- `build/drums-preview/Scatman-embedded-drums.wav`
- `build/drums-preview/Leningrad-Mamba-embedded-drums.wav`

Scatman's earlier render reported 329 missing PCM notes; the updated full render
reports none. FM, resampling, loop decoder state, effects and hardware voice
scheduling remain approximate; matching these hit levels is not a claim of full
hardware accuracy or complete percussion choke-group behavior.

The audio24 update extends the existing ROM0 data from 937 to 15,000 frames for
EuroHouse's AL/PCM voice. Its original drum prefix is byte-identical; other wave
data is unchanged. Reproduce with `research/drums/embed_rom.py` followed by
`research/audio24/extend_rom0.py`. The extension's hashes/provenance are retained
in `research/audio24/rom0-15000.json`.
