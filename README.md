# OpenMA5

A standalone, **approximate MA5-style FM/PCM synthesizer**, built with the actual
Visual C++ 2010 compiler. The FM path now has controlled native-reference
calibration; this is still a prototype, not a complete
YMU765 emulator or a drop-in Yamaha DLL replacement.

## Quick start

- **Windows:** build `OpenMA5.sln` in Release / Win32 using Visual C++ 2010,
  then run `build/Release/OpenMA5Player.exe`. Opening a file starts playback.
- **Linux x86-64:** run `sh build-linux.sh`; CLI usage is below.
- **Android:** see [android/README.md](android/README.md) for the Java/JNI build.
- **Contributing and source packaging:** see [CONTRIBUTING.md](CONTRIBUTING.md).

Original code is licensed under **WTFPL v2**. Embedded Yamaha-derived bank and
sample data are separate; see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).

## DLL-first layout

| Artifact | Purpose | Current status |
|---|---|---|
| `OpenMA5.dll` | Independent synth, banks, score/MIDI sequencer; stable C ABI | Working prototype |
| `M5_EmuSmw5.dll` | Generic MA5 software adapter, importing `OpenMA5.dll` | Live MIDI + basic file playback; MidRadio wrapper tested |
| `openma5.exe` | Playback, WAV rendering, MIDI-to-MMF conversion, inspection, live MIDI | Uses the core DLL through its C API |
| `OpenMA5Player.exe` | Simple Windows GUI: play/pause, seeking, LED/vibro and optional window shake | Native Win32 host using the same core DLL |

Neither DLL loads or forwards to a Yamaha DLL. Both are currently **Win32/x86**.
Keep `OpenMA5.dll` beside the player and compatibility DLL. Import libraries and
public headers are supplied for native applications. No STL types, C++ objects,
allocated strings, or ownership of CRT memory cross the public DLL boundary.

## Build with VS2010

Open [OpenMA5.sln](OpenMA5.sln), choose **Release / Win32**, and build the solution.
This produces all four artifacts in `build/Release/`.

Alternatively, from this directory:

```bat
build-vs2010.bat
```

This produces all four artifacts in `build/`. It uses `VS100COMNTOOLS` if set,
otherwise it checks standard Visual Studio 2010 installation directories and
the original development location. For a custom installation, set
`OPENMA5_VCVARS` to the full path of `VC\vcvarsall.bat`.
The code uses C++03-era facilities and the static CRT (`/MT`, `/MTd` for Debug).
Python is only needed for tests, not building or running the synth.

The engine uses scalar x86 code with no new SSE2 or modern-Windows API
requirement. The [performance pass](docs/PERFORMANCE.md) reduces measured real-MMF
rendering time by 28–30% and eliminates per-voice PCM copies. Release builds
are recommended for older machines; actual low-end XP hardware still needs testing.

An optional [static AArch64/Linux host](docs/STATION_LITE.md) is also available
for the rooted Station Lite, including ALSA-default playback and host-side ring LEDs.
The [second AArch64 optimization pass](docs/PERFORMANCE_AARCH64_2.md) cuts measured
Station rendering time by another 42-46%, with byte-identical regression audio.

Also available: a [native Linux x86-64 build](docs/LINUX_X86_64.md) and an
[Android 4.4+ ARMv7 / ARM64 player](android/README.md).

The [MA3 factory-volume fix](docs/VOLUME_PROFILE_FIX.md) corrects the melodic/
drum balance without changing banks; it is included in Android 0.1.2 as well.

## Try it

For a graphical player, run **build\OpenMA5Player.exe** (or the solution's
`build/Release/OpenMA5Player.exe`). See [Windows Player](docs/WINDOWS_PLAYER.md).

```bat
build\openma5.exe --demo build\demo-new.wav
build\openma5.exe --play song.mmf
build\openma5.exe --play song.mmf --bits 24 --voices 16
build\openma5.exe --render song.mmf song-preview.wav
build\openma5.exe --render song.mid midi-preview.wav --bank voices.vm5
build\openma5.exe --inspect song.mmf
build\openma5.exe --convert song.mid song.mmf --target ma5 --bank voices.vm5
build\openma5.exe --convert song.mid song-ma3.mmf --target ma3 --bank voices.vm3
build\openma5.exe --list-midi
build\openma5.exe --midi-in 0
```

`--rate 44100` changes the output rate (default 48000). WAV destinations must not
already exist. The demo uses an original 4-op patch and a user PCM sine wave.
Playback and MIDI input use Windows WinMM. Ctrl+C stops real-time playback.

[MIDI-to-MMF conversion](docs/MIDI_CONVERSION.md) embeds used user voices and
samples. `--bank-lsb N` and `--drum-kit N` select user slots; unambiguous banks
are selected automatically. MA5 is the default target; both targets use 4 ms
timing, and MA3 rejects used MA5-only AL/filter voices. MMF outputs are not
overwritten. Conversion also works in the Linux CLI.
Song playback loops by default; add `-nl` to play once. Loops preserve sounding
release tails across the score boundary without resetting the synth or inserting
silence. One-shot playback still stops at the song boundary. WAV exports remain
one-shot with their existing release tail. DLL clients can use `OMA5_StartLooped`
for continuous looping; `OMA5_Start` retains its existing one-shot behavior.
Loops restore the initial channel/controller state without resetting sounding
voices; see the [J-anime repeat fix](docs/LOOP_CHANNEL_STATE.md).
File setup runs only once, avoiding the [Burning Heart repeat reset](docs/LOOP_SETUP_FIX.md)
and repeated decoding of embedded PCM waves.
Common Mobile `MspI` start/stop points are used for repeating playback; this
[removes Burning Heart's repeated initialization delay](docs/BURNING_HEART_LOOP_RANGE.md).

## Implemented

- Separate FM (16/32) and PCM (6/7/8/16/32) allocation pools; default 32 FM +
  16 PCM. Native-style free/released/held ordering and same-note slot reuse.
  HandyPhone reuses fixed channel slots instead of overlapping release tails;
  Mwa streams and ATR audio have separate slots. See [voice limits](docs/VOICE_LIMITS.md).
- Reference-verified routing for all eight two/four-operator FM algorithms,
  special multiplier mappings, measured tuning grid and key-dependent detune.
- Per-instrument FM octave/block-offset settings, including low/high range
  clamps, preserved through MMF, VM3/VM5 and the compatibility adapter. See the
  [general tuning correction](docs/TUNING_REPORT.md) for the original-DLL evidence.
- Native melodic-program FM key-response profiles, including custom patches;
  fixes the [Burning Heart percussion-line tuning](docs/BURNING_HEART_TUNING.md)
  without transposing ordinary voices or PCM.
- Analytic reconstructions of all 29 built-in waveforms with 1024-step phase
  lookup; external-wave RAM IDs 15/23/31 remain unsupported and silent.
- Calibrated linear attack/exponential envelope stages, KSR, approximate KSL,
  TL and quantized velocity response; calibrated FM level/pan response.
- Per-voice AM/vibrato LFOs at four measured rates. AM is independent of CC1;
  CC1 gates vibrato and selects its depth in the emulated SMW MIDI path.
- Embedded MA3 and MA5 default banks, both 16-voice and 32-voice parameter sets
  (493 definitions per bank). `--voices 16|32` selects the set; default is 32.
  The CLI also applies the selected FM cap; `--pcm-voices` sets the independent
  PCM cap (default 16). The C bank-selection API remains parameters-only.
  Explicit MMF/custom voices retain priority. Original starter sounds remain
  the last fallback when neither embedded nor external banks contain a voice.
  Their nominal MIDI octave is independent of raw custom MA5 FM tuning.
- Optional `OpenMA5.ini` beside the core DLL overrides embedded defaults with
  user-owned MA3/MA5 FM banks. Missing optional files fall back to embedded banks.
- VM3 (`FMM3`) and VM5 (`VOM5`) voice definitions, including percussion key assignment.
- **Embedded PCM drums:** seven Yamaha-derived ADPCM waveforms, 21 drum notes,
  available without a bank file or original emulator DLL. Standard GM channel 10
  and Yamaha bank 125 are supported; custom patches/RAM waves retain priority.
  See [PCM drum coverage and provenance](docs/PCM_DRUMS.md).
- User PCM samples, linear interpolation, forward loops, pitch bend and the observed
  48 kHz source-consumption ceiling. Yamaha low-nibble-first ADPCM decoding.
  Non-looping instrument samples hold their last frame through the envelope tail;
  streams still stop at EOF. Offset/one-frame loops and release behavior are tested.
  PCM volume/velocity now use measured nonlinear curves rather than the quiet
  prototype mixer; packed MA3 PCM has a separate approximate level profile.
- Jointly measured MA5 CC7/CC11 response for FM and pitched PCM, and quiet-source
  stream velocity calibration across all 127 nonzero velocities. See
  [looping and volume update](docs/LOOP_VOLUME_REPORT.md).
- Uncompressed and Huffman-compressed Mobile Standard SMAF score playback: `Mtsu` custom voices/bulk waves,
  `Mtsq` notes with independent gates, bank/program/controllers, CRC/bounds checks,
  separate duration/gate timebases, MA3 packed-seven-bit sample definitions.
- HandyPhone Standard scores: up to four isolated four-channel tracks, compact
  notes/controllers, separate gate timing, legacy two/four-operator FM voices,
  and native-calibrated raw FNUM/block pitch and key-on commands.
- Standalone and score-associated HandyPhone audio tracks (`ATR`/`Atsq`/`Awa`):
  ADPCM4 and signed PCM8, stored sample rates, finite gates, pan and volume controls.
  HPS/ATR level handling is separate from modern score instruments and Mwa streams.
- Mobile `Mtsp` / `Mwa*` **mono/stereo Yamaha ADPCM4 and signed/unsigned PCM8 streams**: bank 125/program 0,
  percussion notes 0..12 select streams 1..13 and 92..110 select streams 14..32,
  independently of drum-kit program; stored-rate one-shot playback, independent gates and
  retriggers, trigger velocity and channel pan. Streams ignore instrument
  CC7/CC11 volume/expression and pitched-note bend, as in the measured original.
  Short two-operator packed FM voice definitions are supported too.
- Setup command `07`: mode zero disables Mwa playback; modes one/two enable
  the software stream path. This is distinct from per-stream command `0B`.
- Declared MMMD boundaries remain CRC-checked when files append external metadata.
  Real-library codec coverage and remaining formats are listed in the
  [158-file corpus audit](docs/CORPUS_REPORT.md).
  The [format/SysEx follow-up](docs/FORMAT_COMPAT_REPORT.md) brings loading coverage
  to 157/158 files; this does not claim native-identical playback.
  See also the [classic_4 / BriBUMER drum-routing fixes](docs/DRUM_STREAM_ROUTING_FIX.md).
- SMAF compact notes inherit per-channel velocity (initial 100 for MA5, 64 for
  MA3). Legacy voice/stream gain profiles and timed master-volume response are
  modeled separately; running streams keep their trigger's master level.
- Standard MIDI files 0/1, running status, merged tempo maps, sustain pedal,
  volume/expression/pan, modulation, pitch bend, RPN-0 and MA5 CC15 sensitivity.
- LED/vibro channel-gate state through the numeric `OMA5_GetDeviceState` API.
  The command-line player's `--play` mode displays `LED: □  Vibro: ■` in place;
  visualization is entirely host-side. See [device output](docs/DEVICE_OUTPUT.md).
- Per-instance C API locking, explicit errors, planar-output compatibility adapter,
  stereo PCM16 or true packed PCM24 rendering and WAV export with a two-second
  release tail. `--bits 24` selects 24-bit playback/export; default remains 16.
  DLL clients have `OMA5_Render24`, `OMA5_WriteWav24`, `OMA5_SetBuiltinBank`
  and the independent `OMA5_SetVoiceLimits`.

## Not implemented / fidelity limits

Only the seven drum-ROM waveforms described above are included, not the full
Yamaha sound ROM. This does **not** reproduce exact integer arithmetic/rate tables,
external FM-wave RAM, pitch envelopes, effects,
complete hardware scheduling, register/FIFO behavior, IRQs or analog output.
High-frequency FM can alias; the mixer uses hard clipping. Sample loops use
predecoded PCM rather than the hardware's decoder state. FM instrument pan and some
controllers are not modeled. KSL and controller curves are approximate; maximal
feedback and some complex voices retain measurable differences. The research
comparison covers controlled FM cases, not arbitrary MMFs or full hardware accuracy.
See [the FM comparison report](docs/FM_REPORT.md) and its explicit residual limits.

MA7/format-3 support is outside this project's current scope. Multiple Mobile
Standard score tracks, other PCM codecs/ROM PCM, Analog Lite filters,
non-Mobile phrase/playback-range selection and MMF
editing are not implemented. Unsupported score formats fail explicitly; unsupported
stream codecs and ignored phrase/device behavior expose API warnings. Missing streams
are silent and counted. The measured stream mode-2 gain setting is supported;
other stream-specific behavior remains incomplete. Unknown
SysEx is counted. Streams are predecoded with a 32 MiB aggregate sample budget.
Voice-bank WVM3/WVM5 PCM samples are now loaded with transactional rollback and
decoded-cache invalidation. Separate HV and external FM-wave extensions remain
unsupported. See the [MT6250 hybrid bank](docs/MT6250_FM.md).
Unknown ROM PCM IDs are counted and silent,
not silently replaced with FM. Notes outside the embedded PCM drum set use optional
FM bank definitions or the intentionally basic original FM fallback.

The four default banks' voice parameters are embedded; original bank files are
not required. External files remain optional overrides. ROM PCM definitions do not
make every program audible: ROM wave IDs 0..6 are available; other ROM IDs are
not included. MMFs made by the local MOD2MMF PCM writer do not need a ROM bank.
MA5 AL FM/PCM definitions now use resonant filtering, cutoff envelopes, key
tracking and filter LFO/noise modulation, including AL PCM's noise source.
CC71/74 control resonance/brightness. MIDI mono/poly, GM reset and Universal
Master Volume are supported. See the [AL and MIDI update](docs/AL_MIDI_UPDATE.md)
for measured results and remaining approximations, and the
[24-bit, startup, dynamics and embedded-bank update](docs/AUDIO24_BANKS_UPDATE.md).

Custom PCM instruments also support signed/unsigned PCM8 and little-endian PCM16
alongside ADPCM4. See the [EuroHouse vibro-part fix](docs/EUROHOUSE_PCM8_FIX.md).

Mobile MA5 default `OPDA/Pro05` phrase ranges are honored on initial playback and
loops, alongside existing `MspI` ranges. See the [startup-range fix](docs/PHRASE_STARTUP_FIX.md).

See [PCM/stream measurements and corpus results](docs/PCM_STREAM_REPORT.md).

See [velocity, stream-level and default-bank corrections](docs/DYNAMICS_REPORT.md).
For automatic defaults, copy [OpenMA5.ini.example](OpenMA5.ini.example) beside
`OpenMA5.dll` as `OpenMA5.ini` and set existing VM3/VM5 paths (relative paths are
relative to the DLL, not the host's working directory). External VM3/VM5 files
must be supplied by the user. Without an INI the
embedded parameter banks are used. `--bank` / `OMA5_LoadBank` still load
explicit user patches that override automatic defaults.

## Compatibility

See [COMPATIBILITY.md](docs/COMPATIBILITY.md). **Do not rename/deploy these DLLs
over installed Yamaha files yet.** The current adapter is useful for controlled
live-MIDI hosts that initialize, send MIDI/expanded voices, and pull PCM. It is
not yet ATS authoring/playback compatibility or an SGHemu hardware backend.

## Native C API

[openma5_c.h](include/openma5_c.h) is the supported integration boundary.
[examples/render.c](examples/render.c) is a minimal C consumer. Link against
`OpenMA5.lib`, and ship `OpenMA5.dll` beside the executable.

```c
OMA5_Handle engine = 0;
short stereo[480 * 2];
if (OMA5_Create(48000, &engine) == OMA5_OK) {
    OMA5_SendMidi(engine, 0x90, 69, 100);
    OMA5_Render(engine, stereo, 480);
    OMA5_Destroy(engine);
}
```

The host owns playback and scheduling. Render is synchronous; avoid loading banks
or files on an audio callback. Destroy must not race other calls. `SetPatch` copies
parameters; `SetWave` copies samples. `note=255` denotes a melodic patch; banks with
MSB 125 can use per-note percussion patches. Initialize public structure sizes.
Paths are ANSI Windows paths in this version. `GetLastError` copies the last failure
text; success does not clear it. All fallible operations return a status, except
`IsPlaying`, which returns 0/1 (negative means an error).

`OMA5_Operator.flags` now also exposes KSR, KSL, AM/vibrato depths, XOF and the
patch-wide LFO selector (in `op[0]`). These occupy previously unused bits; the
published Operator/Patch C layouts remain 44/212 bytes. See the header constants.

`Reset` preserves banks/waves and loaded score but clears voices/controllers.
`Start` rewinds the loaded score and resets synthesis state. `Render` without a
started score renders direct MIDI; after a score finishes it pads with silence.
`Stop` clears voices and returns to direct-MIDI mode. `WriteWav` restarts the
loaded score synchronously, stops any active playback, and refuses existing output.

## Validation

```bat
python tests\test_integration.py
py -3-32 tests\test_dll.py
```

The DLL suite needs **32-bit Python**, matching the DLLs. Tests cover measured PCM
pitch/bend, MA3/MA5 decoded-wave equivalence with separate levels, PCM stream
rate/gating/retrigger behavior, gate/retrigger isolation, tempo changes,
truncation/CRC/bounds errors, output preservation, native instance isolation,
exception-to-error handling and expanded-live-FM adapter/native PCM equivalence.
Additional FM regressions cover measured routing/pitch, calibrated attack/level,
packed/live/native flag equivalence, distinct AM/vibrato gating and voice LFO reset.

The public source includes a small research/test-support subset. Historical
reports link to additional local measurements and reference artifacts that are
not bundled. Optional research analysis needs NumPy and Matplotlib; the application
and ordinary regression tests do not. See [CONTRIBUTING.md](CONTRIBUTING.md)
for portable test commands and reference-data requirements.

Local smoke renders also exercised `lhs_spor.mmf` from MOD2MMF and the existing
`demo_generated.mid` with a VM5 bank. These are not hardware accuracy comparisons.

## Sources and next steps

Format evidence came from the user's `YamahaMA5EMUReverse` voice loader/notes,
`MOD2MMF/research/FORMAT_NOTES.md` and writer, and `vavi-sound` score readers.
SGHemu's hardware wrapper/proxy establishes its current integration contract.
Original DLL decompilation artifacts were inspected as hypotheses, not compiled
into the synth. Ghidra was used for workspace-local
FM analysis, corroborated with controlled audio experiments. Reference DLLs and
original bank files are not bundled. Embedded voice parameters and the ROM subset
are Yamaha-derived data from the user's supplied files, with recorded provenance.

Future priorities: remaining extreme-feedback/envelope refinements, hardware
protocol tests and register/FIFO implementation, then ATS/SGHemu integration. The
standalone C API stays independent from all Yamaha ABI details.
