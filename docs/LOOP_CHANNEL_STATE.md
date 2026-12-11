# Seamless loop channel-state restoration

The repeat boundary now restores the channel/control context from the start of
the selected playback region, without resetting the synthesizer.

## J-anime case

`02_j-anime_euro.mmf` uses the Pro05 region **3.096–40.256 s** (37.160 s
per pass). Its excluded preparation section initializes settings that the
musical region later changes:

- Channel 1: program 28 becomes 18; default pan becomes 32.
- Channels 2, 8 and 15: initial bends 8470, 8713 and 7879 become 8192.
- Channels 5 and 7: modulation 12 and 94 becomes zero.
- Channel 13: default pan becomes 127.

Previously, subsequent passes inherited the ending settings because preparation
was only applied at startup. Replaying full setup would instead destroy tails
and repeat waveform decoding, so that is not the fix.

## Implementation

- Snapshot after excluded pre-roll and once-only file setup, **before** timed
  events at the loop-start frame. Boundary events retain their original order.
- Restore bank/program, volume/expression/pan, modulation, bend and bend range,
  RPN selection, sustain/mono, AL controls and other channel settings.
- Restore profile, master controls and per-stream mode settings.
- Preserve live device-note gates, voices, oscillator/envelope/filter/LFO state,
  PCM positions, allocation order, decoded waves and cross-boundary deadlines.
- Restoring pedal-up releases pedal-held notes normally; it does not hard-mute
  their envelopes or leave them permanently sustained.
- Keep the existing setup-once rule. No reset, added silence, crossfade, seek
  delay or sample trimming is introduced. One-shot playback is unchanged.

This restores settings, not a saved audio-engine image: definitions deliberately
rewritten by timed score SysEx are not reverted to an earlier patch/wave database.
Live voices retain their immutable PCM snapshots and copied patches as before.

## Checks

`tests/test_loop_state.py` adds six public-API regressions comparing looped
output with an explicitly restored, manually unrolled score. They cover:

- Program/bank/pan changes and unwritten controller defaults at a zero start.
- Bend/range/RPN, modulation, volume/expression and both master controls.
- Pedal-held notes, cross-boundary gates and preserved device-note state.
- Exact event ordering, including a note preceding PC at the same frame.
- Irregular render buffers and true packed PCM24 output.

The previous DLL fails the restoration comparison; the corrected DLL passes.

For the actual J-anime file, `research/loops/check_channel_state.py` builds a
two-pass oracle with explicit default/preparation controls at the repeat. Its
52-second captures show:

- First 37.160-second pass: **byte-identical before and after**.
- Corrected looped output: **byte-identical to the unrolled oracle** throughout
  the capture, including 14.840 seconds of the second pass.
- Previous looped output differs from that oracle.

Audio, state differences and results are in `research/loops/channel-state/`.
Debug/Release regression and static AArch64/QEMU logs are in its `validation/`
directory. All captures/tests are silent; no remote device or mixer is modified.
