# Burning Heart: remaining repeat gap

Historical repeat-range milestone. The later [audio24 update](AUDIO24_BANKS_UPDATE.md)
also applies declared seek ranges to initial playback and one-shot exports;
its startup behavior supersedes the first-pass behavior described below.

## Reference evidence

The file's Mobile `MspI` chunk specifies `st = 0xE5` and `sp = 0x169E`, byte
offsets into `Mtsq`. These resolve to 0.192 s and 24.960 s respectively.
The first 192 ms contain controller initialization and a delay before the music.
The final generated note gate ends at 24.968 s, beyond the declared stop point.

The old loop restarted at zero and waited for that last gate: 24.968 s between
musical repeats, unnecessarily repeating the initialization delay. Skipping
`Mtsu` fixed the reset/redecode interruption, but not this timing error.

A silent 52-second render through the original Yamaha DLL (`mmfrender --loop 2`)
measures a 24.766 s repeat interval by cross-correlation. OpenMA5 now follows the
declared range: 24.768 s, **200 ms shorter than its previous interval**. The
remaining 2 ms difference from this Yamaha capture is not claimed as resolved.

The first pass through 24.960 s is byte-identical before/after this change.
Measurements and correlation values are in
[burning-loop-timing.json](../research/station/burning-loop-timing.json); the
render/analyze scripts and preserved WAVs are beside it.

## Implementation

- Parse the common 16-byte Mobile `MspI` `st:<BE32>,sp:<BE32>,` form and resolve
  offsets only at valid decoded-sequence event boundaries. Invalid ranges fall
  back to ordinary whole-song looping. Other phrase/range forms remain unsupported.
- Play initialization once; rewind to the declared start time on repeats.
- Use the declared stop, not the latest synthesized gate-off, as loop boundary.
- Do not issue global key-off at an explicit range boundary. Gates extending
  beyond it retain their deadlines across the rewind, with distinct per-pass
  voice tokens to avoid releasing a new same-note voice accidentally.
- Quantize loop boundaries like event times, avoiding a spurious sample from
  floating-point accumulation plus `ceil`.

One-shot playback and WAV exports retain their prior duration and behavior.
There is no crossfade, waveform trimming, tempo change or reduction in voices.

## Checks

- VS2010 Debug/Release: 30 integration + 29 DLL tests each.
- Explicit Mobile range with overlapping 600 ms PCM gates and 200 ms repeats
  matches a manually unrolled score byte-for-byte, including irregular buffers.
- The same range/unrolled comparison passes on AArch64 under a fake audio sink.
- Invalid event offsets fall back without hanging or changing fallback output.
- Existing setup-once, release-tail, one-shot and empty-song regressions pass.

All checks and reference captures were silent; no ALSA mixer settings were changed.
