# Yandex Station Lite static build

The same synth/parser sources compile under WSL's Debian AArch64 GCC 10.2,
with a separate POSIX command-line host. Windows continues to use its original
host and DLLs. A portable 64-bit frame-index typedef is the only platform
adaptation needed in the shared sequencer.

Build from WSL in this workspace:

```sh
sh build-aarch64.sh
```

Output: `build/aarch64/openma5`, a stripped, fully static AArch64 ELF targeting
Cortex-A53. `readelf` confirms no dynamic section or ELF interpreter. The
static glibc runtime requires Linux 3.7 or later; this Station runs Linux 4.9.
Playback launches the Station's installed `aplay`; the engine itself needs no
installed shared libraries.

## Installed on the Station

- Executable: `/data/local/openma5`
- Test MMFs and optional external banks: `/data/local/openma5-data/`
- MA3/MA5 banks are embedded: `--voices 16|32` selects the bank set and FM cap (default 32).
  `--pcm-voices 6|7|8|16|32` selects the independent PCM cap (default 16).
  Explicit `--bank-ma3`, `--bank-ma5` and `--bank` overrides remain supported.
- `--bits 24` uses packed PCM24 output (`S24_3LE`); default remains PCM16.
  The ALSA/device chain may convert to its supported hardware format.

PuTTY `plink` authenticates with the user's existing PPK. Transfer uses PuTTY
`pscp -sftp`: this Station supports SFTP but has no `scp` command.
No system service, mixer setting or ALSA configuration was changed.

```sh
/data/local/openma5 --play /data/local/openma5-data/classic_4.mmf --rate 32000 --ring-leds
/data/local/openma5 --benchmark /data/local/openma5-data/Raindrops.mmf --rate 32000 --seconds 8
```

**Use the configured ALSA default output.** The player defaults to `-D default`.
Playback loops by default; `-nl` plays once. The score rewinds without resetting
the synth: release tails overlap the next pass, with no inserted silence.
One-shot playback stops at the song boundary. `--seconds` caps total playback time,
including repeats. WAV exports and silent benchmarks do not loop.
The inspected `/etc/asound.conf` routes this through `soft_volume`, with
`Master Playback Volume`, then the speaker dmix path. A previous test command
explicitly selected `plughw:0,0`, bypassing that software volume control and
producing loud output. That command is not the recommended playback path.
No further audible verification was performed after the user reported it.

## Physical LED option

`--ring-leds` is host-side and only valid with `--play`. It opens the nine
`/sys/class/leds/micro:{red,green,blue}:ring{1,2,3}/brightness` nodes.

- Global MMF LED OFF -> ON: **all three rings show the same color**, brightness 255.
- Successive ON transitions cycle red -> green -> blue -> red, never repeating
  the previous pulse's color. A held ON state does not rotate repeatedly.
- OFF, end, interruption or host cleanup: all three rings are dark.
- Vibro remains a console/state indication; it is not mapped to ring colors.
- The synth core/DLL only supplies numeric states and never touches sysfs.

The initial mixed-color-per-ring interpretation was corrected at the user's
request. The final fake-sysfs regression checks twelve pulses, same-color
assignment on all three rings, held-ON behavior and shutdown cleanup. Earlier
device LED logs refer to the superseded mixed-color build. The corrected binary
was verified after upload without another audible test.

## Low-end measurements

Eight-second excerpts, one synth thread, 1.2 GHz Cortex-A53; peak RSS roughly
3.3–3.9 MiB, on a Station reporting 238 MiB RAM:

| Song | Rate | Render speed |
|---|---:|---:|
| classic_4 | 48 kHz | 0.92x real time |
| BriBUMER 2 | 48 kHz | 1.88x |
| Raindrops | 48 kHz | 0.75x |
| classic_4 | 32 kHz | 1.37x |
| Raindrops | 32 kHz | 1.11x |

48 kHz is not reliably real-time for the denser clips. 32 kHz helps, but
Raindrops still has little headroom; these benchmarks exclude the aplay
process's own resampling/mixing work and do not guarantee glitch-free playback.
They do not change the default rate automatically.

Evidence: `research/station/`. The AArch64 host passes all 30 integration tests
under QEMU; actual VS2010 Debug/Release still pass all 55 tests. Ring logic is
tested separately with `research/station/test_ring_leds.cpp`, using fake sysfs
files, without opening audio hardware.
