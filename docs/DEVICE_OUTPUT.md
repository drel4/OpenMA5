# LED and vibro state

The core DLL provides **numeric state only**. It does not print, draw squares,
own a console, or operate physical LEDs/vibration hardware.

```c
unsigned flags = 0;
if (OMA5_GetDeviceState(handle, &flags) == OMA5_OK) {
    int led = (flags & OMA5_DEVICE_LED) != 0;     /* 0 or 1 */
    int vibro = (flags & OMA5_DEVICE_VIBRO) != 0; /* 0 or 1 */
    /* Present or forward these values in the host. */
}
```

`OMA5_GetDeviceState` is an additive C export; existing public structures and
function signatures are unchanged. It follows the handle's normal locking/error
rules. A null output pointer returns `OMA5_INVALID_ARGUMENT`.

## Sequencer behavior

- Mobile Standard/compressed track status bits 0x10/0x20 assign LED/vibro.
- HandyPhone status nibbles use bit 0x04 for vibro; high nibble is first.
  That format has no corresponding LED flag in this implementation.
- Assigned note gates drive the states, independently of the audio allocator,
  missing samples, volume, sustain and release-envelope tails.
- Overlapping gates/channels are ORed. One ending gate cannot extinguish another.
- Song end, Stop, Reset and new-song loading clear activity. Restart reinitializes
  the assignments after setup resets and before time-zero notes.
- Normal MIDI without MMF assignments leaves both states off. Existing sound
  routing is unchanged; device flags do not themselves mute a channel.

## Command-line demonstration

Run `build\openma5.exe --play song.mmf`. The executable shows one status line:

```text
LED: □  Vibro: ■
```

Empty means off, filled means on. Changes overwrite the same line with carriage
return; a newline is written only when playback finishes. Windows consoles use
`WriteConsoleW`; redirected output contains UTF-8 squares and carriage returns.
No console code-page change is required.

The CLI associates each state with its queued audio block and presents it when
that block finishes, rather than showing the renderer's buffered-ahead state.
Display resolution is one 480-frame block (10 ms at 48 kHz). Shorter pulses can
fall between snapshots. The API is a current-state query, not an event packet
queue; hosts requiring finer timing can render/poll smaller blocks and schedule
presentation for their own audio latency. WAV rendering does not print indicators.

## Verification

`tests/test_dll.py` covers independent LED/vibro flags, overlapping channel gates,
Stop/Reset/restart, null-pointer handling, and HandyPhone status packing.
`research/devices/console.stdout.bin` retains a real `--play` capture with the
off / LED / both / vibro / off transitions on one line;
`console-check.json` records its UTF-8 and in-place-output checks.
Debug/Release regression evidence is in `research/devices/build-validation-final/`.

This adds no MA7 support.
