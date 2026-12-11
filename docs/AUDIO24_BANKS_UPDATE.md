# PCM24, startup, dynamics and embedded banks

## Usage

```bat
build\openma5.exe --play song.mmf --bits 24 --voices 16
build\openma5.exe --render song.mmf output.wav --bits 24 --voices 32
```

The Station accepts the same options. Defaults remain 16-bit output and the
32-voice bank set. `--voices` chooses bank parameters, not the 64-slot voice
budget. `-nl` still disables playback looping.

## Real 24-bit output

The mixer quantizes directly from its floating-point sum to signed, packed,
little-endian PCM24, not PCM16 with zero padding. Stereo frames occupy six bytes.
Playback, live Windows MIDI and WAV export support the selected depth. The old
PCM16 C API and Yamaha-facing compatibility adapter retain their existing format.

New additive C API functions:

- `OMA5_Render24`: packed PCM24, six bytes per frame, at most 65,536 frames/call;
  same zero-padding/end semantics as `OMA5_Render`.
- `OMA5_WriteWav24`: one-shot PCM24 WAV export with release tail.
- `OMA5_SetBuiltinBank(handle, 16|32)`: choose embedded default parameters while
  keeping explicit custom patches and already sounding voice snapshots.

WinMM requests 24-bit PCM; ALSA requests `S24_3LE` through the selected device.
No hardware-direct device override, normalization, master-volume change or
audible test was introduced. The ALSA/device chain may convert formats, so engine
precision does not imply the speaker hardware itself runs at 24 bits.

## Startup correction

Parsing the four reported files took milliseconds; the apparent loading delay
was silent pre-roll. Playback previously honored Mobile `MspI` only on repeats,
not on its first pass. It now applies pre-roll setup/controllers without audio
and begins at the declared playback region. One-shot duration/info and WAV export
also use that region. The initial delta at the target event is preserved.

| File | First sound before | First sound after |
|---|---:|---:|
| ВЕРКА-Хорошо.mmf | 41.296 s | 0.096 s |
| MMF-PRO_RU_Ajdamir_Mugu_CHyornyie_glaza_small.mmf | 1.244 s | 0.012 s |

These are measured synthesized-frame positions, not promises about device-buffer
latency. Original source files were not changed. Copies and diagnostic timelines
are under `research/audio24`; `diagnosis-before.json` retains the original run.

## Legacy volume correction

MA3 output used two independently interpolated CC7/CC11 curves. Native output
instead has a joint, quantized response. A quiet held-sine sweep measured every
one of the 16,384 pairs, reduced to 32 response levels and a 16 KiB index table.
These are output-derived numerical gains, not copied native executable code.

A separate, differently ordered 417-case sweep checks transitions and 160 held-out
joint pairs. Maximum relative error for audible levels is 0.0125%; maximum
absolute normalized error is 0.0000218. These are controller-gain measurements,
not whole-instrument or full-song accuracy claims.

Moondriver's isolated-channel RMS ratios (OpenMA5 / native) improved:

| Channel (zero-based) | Before | After |
|---|---:|---:|
| 0 | 1.055 | 1.017 |
| 3 | 1.081 | 1.035 |
| 7, later section | 1.118 | 1.016 |
| 11, later section | 1.055 | 1.016 |
| 14, later section | 1.235 | 1.016 |

PCM stream CC7/CC11 isolation and MA5 response remain unchanged. The new response
also informs quiet-tail voice stealing. No compressor or random gain is used.
Reports: `legacy-gain-table-report.json`, `stems*.json` under `research/audio24`.

## EuroHouse voice correction and remaining limit

Its MA5 type-2/type-3 Analog Lite definitions contain a 27-byte control/filter
block followed by ordinary FM/PCM parameters. Previously the entire definition
was rejected, substituting an unrelated fallback voice. The base oscillator,
sample, tuning and envelope now load. Its PCM voice requires ROM0 through frame
15,000; the existing native-derived sample prefix was extended, without changing
the original drum samples. Source hashes and the prefix equality check are in
`rom0-15000.json`.

That was the base-only state of this update. It is superseded by the
[AL and MIDI update](AL_MIDI_UPDATE.md): recognized AL definitions now enable
filtering and return success. In particular, EuroHouse's PCM definition selects
the AL noise generator rather than the ROM sample. Command `0D`/effects remain
outside these changes. No MA7 support was added.

## Embedded banks, including 16-voice sets

All four supplied parameter banks are embedded: `DefMA3_16.vm3`, `DefMA3_32.vm3`,
`DefMA5_16.vm5`, `DefMA5_32.vm5`. Each contains 451 FM and 42 PCM definitions,
493 total. Numeric definitions and aliases are loaded internally; no external VM
file or original Yamaha DLL is required. PCM parameters do not imply complete
sample-ROM coverage. Explicit custom/MMF patches take precedence.

`OpenMA5.ini` remains an optional Windows override; nonexistent override files
fall back to embedded defaults. POSIX no longer auto-loads adjacent default files;
explicit bank options override embedded data. Generation/provenance:
`research/audio24/embed_banks.py`, `banks.json`, `src/builtin_banks.inc`.

## Validation and deployment

- Actual VS2010 Debug and Release: 32 integration + 33 DLL tests each.
- AArch64/QEMU: 32 integration tests, plus fake-sink playback checks for PCM24,
  seek/unrolled-score equality, cross-boundary gates, setup-once, loops and stop.
- All four embedded banks match external parameter-bank rendering in a direct
  DLL check. A portable CLI/core folder without bank assets renders matching
  PCM24 previews for both 16/32 sets; missing INI overrides are also checked.
- PCM24 checks cover real low-byte precision, level equivalence, WAV headers,
  buffer bounds, zero-frame calls and invalid arguments/depths.
- Strict native C host/exports/dependency audit passes.

Rebuilt Windows binaries are under `build/`, `build/Debug/`, `build/Release/`.
The static Station player is deployed at `/data/local/openma5` by atomic rename;
restart an existing player to use it. Rollback: `/data/local/openma5-before-audio24`.

Silent native Station Raindrops benchmarks at 48 kHz, first eight seconds:

| Configuration | Wall | Real-time ratio | Late blocks | Peak RSS |
|---|---:|---:|---:|---:|
| PCM16, 32 bank | 6.208 s | 1.29x | 0 | 3,828 KiB |
| PCM24, 16 bank | 6.332 s | 1.26x | 0 | 4,220 KiB |

Because these use different banks, their timing difference is not a controlled
estimate of PCM24 overhead. Neither benchmark opens ALSA or touches LEDs.
Final AArch64 SHA256:
`33b65d834c2610327388395dfadf65028e33a632a2f70a4ccc82ddd11c12ba4c`.
