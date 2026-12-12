# OpenMA5

An independent, approximate **MA3/MA5-style FM/PCM synthesizer** and MMF/MIDI
player for Windows, Linux and Android. This is a working prototype, not a
complete Yamaha hardware emulator or a drop-in replacement for Yamaha DLLs.
Neither the core nor its adapter loads or forwards to an original Yamaha DLL.

Original OpenMA5 code uses **WTFPL v2**. The included Yamaha banks and sample
data have separate provenance; see [LICENSE](LICENSE), [NOTICE.md](NOTICE.md)
and [banks/README.md](banks/README.md).

## Windows

Build [OpenMA5.sln](OpenMA5.sln) with **Visual C++ 2010**, Release / Win32.
Alternatively run `build-vs2010.bat`. For a custom compiler installation, set
`OPENMA5_VCVARS` to the full path of `VC\vcvarsall.bat`.

The solution outputs to `build/Release/`; the batch build outputs to `build/`.
The code uses C++03 and the static CRT. Python is only needed for tests/tools.

| Artifact | Purpose |
|---|---|
| `OpenMA5.dll` | Synth, banks, MMF/MIDI sequencer and stable C ABI |
| `OpenMA5Player.exe` | Native Win32 graphical player |
| `openma5.exe` | Playback, WAV rendering, conversion and live MIDI CLI |
| `M5_EmuSmw5.dll` | Experimental software-emulator compatibility adapter |

Keep `OpenMA5.dll` beside the players and adapter. Windows builds are x86 and
also run on 64-bit Windows. Old XP-era hardware remains untested.

### GUI player

Run `OpenMA5Player.exe`, then open or drop an MMF/MIDI file. Opening starts
playback automatically. Controls include Play/Pause, Stop, seeking, and LED/
vibro indicators. Playback menus contain loop, voice limits and optional window
shake on vibro. **Ctrl+O** opens, **Space** plays/pauses, **Esc** stops.

**File > Render to WAV...** exports the loaded song from the beginning as
stereo 16-bit/48 kHz WAV, with the selected bank/voice limits and a two-second
release tail. Rendering is one-shot regardless of Loop. Playback pauses during
export, then resumes from the same position; paused/stopped playback stays so.
Existing output files are not overwritten. Stop/open/close can cancel export.
Song and WAV paths support Unicode; custom bank paths must fit the Windows
system code page.

**File > Load voice bank...** imports a VM3/VM5 bank and reloads the song,
stopped at its beginning. Songs must select the imported bank/program addresses.
The standard factory parameters are already embedded; external banks are optional.

### CLI examples

```bat
build\openma5.exe --play song.mmf
build\openma5.exe --play song.mid -nl --voices 16 --pcm-voices 8
build\openma5.exe --render song.mmf output.wav --bits 24
build\openma5.exe --play song.mid --bank banks\DefMA5_32.vm5
build\openma5.exe --inspect song.mmf
build\openma5.exe --convert song.mid song.mmf --target ma5 --bank voices.vm5
build\openma5.exe --convert song.mid song-ma3.mmf --target ma3 --bank voices.vm3
build\openma5.exe --list-midi
build\openma5.exe --midi-in 0
```

Playback loops by default; `-nl` plays once. `--rate` changes the default
48 kHz rate; `--bits 24` selects packed 24-bit output. Output files must not
already exist. MIDI-to-MMF conversion embeds used user voices/samples;
`--bank-lsb N` and `--drum-kit N` select user slots. MA5 is the default target;
both targets use 4 ms timing. MA3 rejects used MA5-only AL/filter voices.

## Linux

On x86-64 Linux, install GCC, binutils and static C/C++ development libraries:

```sh
sh build-linux.sh
build/linux-x86_64/openma5 --play song.mmf
sh research/linux/run-tests.sh
```

The CLI is statically linked and uses `aplay` from `alsa-utils` for playback.
Rendering, conversion and inspection need no audio hardware. The separate
`build-aarch64.sh` uses the `aarch64-linux-gnu` toolchain for AArch64/Linux.
The Windows GUI is not a Linux GUI.

## Android

See [android/README.md](android/README.md) for the Java/JNI player and build
instructions. ARMv7 supports Android 4.4/API 19+, ARM64 Android 5.0/API 21+.
The app supports background playback, pause/resume, document-picker access,
voice limits and score-controlled vibration. No original Yamaha library is used.

## Engine features and limits

- Separate FM 16/32 and PCM allocation pools; embedded MA3/MA5 factory banks.
- Two/four-operator FM, sampled PCM, ADPCM decoding and supported user VM3/VM5
  voices/waves. Seven embedded Yamaha-derived drum waveforms cover 21 notes.
- Mobile Standard SMAF (including Huffman sequences), HandyPhone scores/audio,
  supported Mwa streams, and Standard MIDI 0/1 sequencing.
- Seamless loops preserve release tails and restore channel/controller state.
- Independent instances, numeric device-gate API, stereo PCM16/24 output.

This is not bit-exact hardware emulation. FM tuning/envelopes/controller curves
are approximate; high-frequency FM can alias and the mixer uses hard clipping.
MA7 scores, complete ROM/sample coverage, external FM-wave RAM, all codecs,
hardware registers/FIFO/IRQs and full ATS/SGHemu compatibility are not provided.
Unsupported formats fail explicitly; some unsupported events produce warnings
or remain silent. Do not deploy the compatibility adapter over original Yamaha
installations as if it were a fully compatible replacement.

## C API and development

[include/openma5_c.h](include/openma5_c.h) is the supported integration boundary;
[examples/render.c](examples/render.c) shows a minimal consumer. Link with
`OpenMA5.lib` and ship the core DLL. No STL types or CRT allocation ownership
cross the ABI. Render synchronously; do not load songs/banks on an audio callback.

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests and source packaging.
`python tools/package_source.py` creates the GitHub-ready source archive without
requiring prebuilt releases. Local historical reports under `docs/`, research
recordings, SDK caches, signing keys and song corpora are excluded from GitHub.
