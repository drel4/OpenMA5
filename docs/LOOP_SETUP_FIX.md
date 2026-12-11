# Burning Heart repeat reset fix

The later [channel-state restoration](LOOP_CHANNEL_STATE.md) restores the
repeat region's controllers without replaying full setup or resetting voices.

The earlier seamless-loop change retained the synthesizer instance, but still
replayed `Mtsu` file setup on every repeat. Burning Heart's setup contains:

- `43 79 06 7f 7f`: synth reset;
- thirteen `01` voice definitions;
- one `03` embedded PCM definition;
- one `07` stream registration mode command.

Replaying the reset clears all voices and LFO state. The waveform definition
also decodes and allocates its ADPCM data again. This defeats tail overlap even
though the player never reloads the song file or stream map.

`Player` now dispatches file-setup events only on its first pass. Repeats still
dispatch timed score events, including intentional in-score SysEx resets. No
crossfade, added silence, sample trimming or tempo changes were introduced.
`-nl`, WAV export and non-looped DLL playback retain their existing behavior.

## Verification

- New x86 DLL regression with MA3 embedded PCM and setup reset failed on the
  previous build specifically because the release tail vanished at the repeat.
- The corrected build preserves that tail.
- Fake-audio-sink AArch64 checks cover both MA3 and MA5 embedded PCM setup,
  MIDI tail overlap, exact frame counts, one-shot cutoff and empty songs.
- Existing DLL loop regression verifies buffer-size-independent output.

Burning Heart setup was inspected directly from corpus `case-054.mmf`. Earlier
MIDI-only loop tests did not exercise `Mtsu`, which is why they missed this bug.
These are silent checks; no speaker playback or mixer changes were performed.
