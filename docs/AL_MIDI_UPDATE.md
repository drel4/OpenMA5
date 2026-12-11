# MA5 Analog Lite and MIDI controls

## Implemented

- MA5 type 2 (FM) and type 3 (PCM) definitions in MMF/setup SysEx and VM5 banks.
- Resonant, saturating two-state low-pass filter. FM filters carrier operators
  only; modulators and feedback remain unfiltered. PCM is filtered before mixing.
- Five cutoff points, four transition rates, key tracking, eight filter LFO
  rates/depths, key-on LFO reset, and random/slew modulation.
- CC71 resonance and CC74 sustain-cutoff/brightness, including held notes.
- AL PCM's NG bit selects a procedural noise source, without requiring PCM ROM.
  This is essential for EuroHouse's custom AL PCM part.
- CC126=1 mono and CC127=0 poly. Changing mode preserves held notes; the next
  mono note replaces the channel's previous voices. Other values are ignored.
- Universal GM reset packets `7E 7F 09 01/02/03 F7`: voices and controllers reset;
  loaded user definitions/waves remain. Yamaha's reset master defaults are used.
- Universal Master Volume `7F 7F 04 01 ll mm F7`: Yamaha-compatible MSB response,
  with LSB accepted but ignored. This combines with CC11 rather than multiplying
  an independent final-mix gain. As in the recovered implementation, it targets
  the first sixteen score channels; independently routed streams are not a
  guaranteed global mute. The compatibility adapter forwards these packets.

The examples above omit F0, as required by `OMA5_SendSysex`; the compatibility
adapter accepts complete F0...F7 packets. Existing C ABI structures are unchanged.
The implementation remains C++03/VS2010-compatible. No MA7 support was added.

## Evidence and silent measurements

Primary evidence is the supplied local Yamaha MA5 binaries, not MA7 behavior:

- SMW `1000cc40`, `100c8290`, `100c38d0`: AL definition registration/routing.
- HW `10004ae0`, `1000f190`, `1000f040`, `1000f320`: filter configuration,
  cutoff envelope and integer DSP arithmetic.
- HW `10012820`, `10014700`: AL PCM noise generation.
- SMW `100c7960`, `100c7a20`: CC71/74 offsets.
- SMW `10013c40` and the system-control probes: reset/master handling.

Decompiles, pinned DLL hashes, coefficient extraction and reproducible probes
are in `research/features/`. Numeric filter response tables are shared read-only;
the noise source is procedural. No Yamaha DLL is loaded by OpenMA5.

Fifteen controlled MMFs isolate FM/PCM base voices, AL, brightness and resonance.
`al/comparison.json` records onset-aligned Yamaha/OpenMA5 RMS and spectral
centroids. Square-wave AL cases differ approximately 2.3% in RMS; the original
PCM AL/noise cases differ approximately 2.8%. Their spectral centroids closely
match. Original FM AL cases still have roughly 4–7% RMS differences, alongside
the existing FM oscillator/envelope approximations. These are controlled-probe
results, not a claim that every song is accurate.

The master-volume sweep has maximum normalized amplitude error about 0.0233
against the native reference across the measured CC11/master combinations.
No audible reference or speaker testing is used.

## Validation and Station build

- Actual VS2010 Win32 Debug and Release: 32 integration + 38 DLL/compatibility
  tests passed in each configuration (70 each).
- Static AArch64/Cortex-A53 C++03 build: 32 integration tests under QEMU and
  fake-aplay playback/loop/PCM24 tests passed.
- All fifteen controlled AL/base fixtures produce byte-identical PCM16 WAV
  samples on Windows x86 and AArch64. Regression cases also cover mid-note
  controllers, filter release, modulation, render-block independence, key
  tracking, sample-free AL noise, and transactional truncated definitions.
- Station silent Raindrops 8 seconds/48 kHz: 6.149 seconds wall time, 1.30x
  real-time, RSS 4064 KiB, one late block (maximum 10.267 ms). This does not
  include ALSA playback overhead or guarantee glitch-free playback.
- Station controlled AL PCM/noise 2 seconds/48 kHz: 0.026 seconds wall time,
  zero late blocks, RSS 3284 KiB.

Deployed `/data/local/openma5` SHA256:
`8c9f100f294f11853a5974b143c6fcba6988200ebb434bf0e628339e453f9e7b`.
Previous binary retained as `/data/local/openma5-before-al-20261101`.
Deployment replaces the executable path without stopping a running player.
No mixer, ALSA configuration, service or physical LED state was changed.
Logs: `research/features/build-validation/`, `qemu-integration.log`,
`fake-playback.log`, `al/arm-comparison.json`, and `station-*.log`.

## Remaining approximations

- Per-operator AL fixed-pitch override fields (bytes 17–24) are not applied.
- AL voice scheduling is per software voice, not Yamaha's restricted hardware
  FM0/PCM0 resource arbitration. Free-running LFO/noise phase reuse can differ.
- Native coefficient sets cover 22050/32000/44100/48000 Hz. Other accepted output
  rates rescale coefficients approximately.
- Overall FM/PCM gain, base envelopes, effects and broader ROM coverage retain
  existing limitations. Recognizing an AL definition is not chip-exact emulation.
- The compatibility adapter's expanded live voice-definition ABI is still its
  documented FM/PCM subset; this does not add full ATS/hardware API compatibility.
