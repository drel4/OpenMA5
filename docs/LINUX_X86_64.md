# Linux x86-64 player

`build/linux-x86_64/openma5` is a native **x86-64**, statically linked Linux
command-line player. It is not the AArch64 Station build and needs no emulator,
Yamaha DLL, external voice bank or C++ runtime installation.

```sh
./openma5 --play song.mmf
./openma5 --play song.mid -nl --voices 16 --pcm-voices 8
./openma5 --render song.mmf output.wav --bits 24
./openma5 --inspect song.mmf
./openma5 --convert song.mid song.mmf --target ma5 --bank voices.vm5
./openma5 --benchmark song.mmf --seconds 8
```

Playback uses `aplay` from your distribution's `alsa-utils` package, through
the configured ALSA **default** output. Rendering/inspection do not require
audio hardware or `aplay`. Output files must not already exist. Playback loops
by default, restoring channel state without resetting voices; `-nl` plays once.
Ctrl+C stops playback. All four embedded banks and the current FM/PCM limits
are included. `--rate 32000|44100|48000` and `--device NAME` are supported.

## Building

MIDI-to-MMF conversion supports MA3/MA5 targets and embedded user FM/PCM banks;
see [MIDI_CONVERSION.md](MIDI_CONVERSION.md) for selectors and limitations.

On x86-64 Linux with GCC, binutils and static C/C++ development libraries:

```sh
sh build-linux.sh
sh research/linux/run-tests.sh
```

The build targets generic x86-64/SSE2, not this workstation's CPU extensions.
The supplied glibc-linked executable reports Linux 3.2 as its kernel baseline.
It contains no ELF interpreter or dynamic library dependencies. ALSA access
remains the separate host `aplay` process, so it follows the user's audio setup.

The 33 parser/DSP integration regressions run on the native binary; the silent
fake-aplay checks cover looping, pause-free boundaries, phrase ranges, setup
once, cross-boundary gates and one-shot behavior. Logs are under
`build/linux-x86_64/`. The distributable is `build/OpenMA5-linux-x86_64.tar.gz`.
