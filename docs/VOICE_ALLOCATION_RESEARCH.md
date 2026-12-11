# Original MA5 voice caps and HandyPhone channel reuse

Investigation: 2026-11-04. This records the pre-implementation findings.
The subsequent implementation and its remaining limits are in [VOICE_LIMITS.md](VOICE_LIMITS.md).

## Main finding: the supplied strings case is not ordinary polyphonic MIDI

`G:\jp.co.ymm.android.ringtone\atc_around_the_world.mmf` contains four
HandyPhone score tracks (`MTR01` through `MTR04`, format 0), plus an `ATR00`
audio track. Each score track exposes four logical channels. The first track's
channel 0 selects program 50, the embedded strings definition. Its 32 notes
have no overlapping gates: the next note follows the previous gate boundary.
Release envelopes can nevertheless overlap in OpenMA5.

The original has a separate HandyPhone note path:

- `10012ae0` / `10012f30` submit command **1**, not the general command 0.
  Each channel has one current note and gate in the `101df514` / `101df554`
  arrays, spaced by `0x44` bytes.
- Command 1 is `100c4910`. FM directly addresses the slot derived from the
  logical channel (`channel * 6` register stride); PCM addresses the
  corresponding PCM slot. It **does not call the general voice allocator**.
- Once the previous gate is off, another note re-keys that same physical slot
  instead of creating a fresh independent voice and preserving the old release
  tail. Overlapping-gate behavior includes a channel note counter and should
  not be reduced to an untested blanket hard-cut rule for every input.
- General polyphonic notes use command 0 (`100c38d0`) and the FM/PCM allocation
  routines `100cb3c0` / `100cb760` instead.

Therefore, this is **slot reuse per HandyPhone channel**, not a rule assigning
one exclusive channel to every instrument/program. Multiple channels can use
the same instrument independently. Mobile Standard and live MIDI can be
polyphonic on one channel.

Before the voice-limits update, OpenMA5 sent ordinary HandyPhone notes through the shared
`Synth::noteOn` allocator. `HpsInit` sets the HPS gain flag and volume, but not
fixed-slot reuse. Its existing same-channel replacement only covers `mono`
and `rawVoice`, not ordinary HPS string notes. This explains how a released
string can survive the following note in OpenMA5.

## General caps: configuration, not a per-note operator-cost counter

`100cb060` initializes separate FM and PCM linked-list pools. It accepts:

- FM configuration: **16 or 32 slots**.
- PCM configuration: **6, 7, 8, 16, or 32 slots**.
- A zero/one reservation argument, plus stream/percussion configuration.

The configuration tables used by `100c9520` select the pool capacities;
in particular `101b7408` contains FM configurations of 16 and 32 depending
on mode/flags. PCM capacity comes from the separate `101b7438` table.
The allocation routines receive channel, note and channel mode, **not the
patch's operator count**. Thus simply adding a 64-operator accounting rule
to OpenMA5 would not reproduce this recovered allocator. This does not rule
out additional operator constraints in the underlying synthesis/register layer.

Allocation tracks free, released and held nodes in linked-list order. Key-on
refreshes node ordering; free/released entries precede replacement of held
entries. There are also same-channel/same-note reuse, mono-channel state and
percussion-group mappings. It is not OpenMA5's amplitude/PCM-tail heuristic.

Fresh-process live probes with the existing research host configuration
(`DeviceControl` 5=2, 6=0, 8=2, 9=0) confirm **16 allocated FM slots**, both
for algorithm 0 (2-op) and algorithm 3 (4-op). The 17th distinct held note
replaces an existing slot; the count remains 16 through 40 notes. This is
evidence for that configuration, not a claim that every MA5 mode is capped at 16.

## Reproducible evidence and limitations

Artifacts in `research/voices/`:

- `InspectVoiceCaps.java`: read-only Ghidra inspection script.
- `native-allocators.c.txt`, `native-pools.c.txt`: pool setup, allocation,
  ordering, release and configuration tables/callers.
- `native-hps-note.c.txt`, `native-hps-slots.c.txt`,
  `native-hps-retrigger.c.txt`: fixed-channel note dispatch and gate state.
- `probe_native_state.py`: public API calls plus read-only internal snapshots;
  no DLL patching or private function invocation.
- `native-live-state-alg0.json`, `native-live-state-alg3.json`: valid isolated
  live allocation probes. The earlier combined `native-live-state.json` was
  exploratory; reset did not clear all prior allocator state between algorithms.
- `native-file-state.json`: file initialization snapshots only. Manual audio
  pulls did not advance this file scheduler, so these are **not** playback
  traces or evidence about sounding notes.
- `hps_strings_probe.py`, `strings-v2/`: controlled first-note, second-note
  and retrigger MMFs with the file's real string patch. ATR audio is deliberately
  omitted. OpenMA5's two-note output retains the first note's release contribution.
  Native captures use a wall-clock scheduler and trim leading silence, so
  raw cross-run sample subtraction is not a valid cutoff measurement.
  `strings/` is the initial exploratory set retaining ATR; do not use it to
  measure strings in isolation.

Next implementation should distinguish fixed HandyPhone channels from the
general polyphonic pool, then reproduce mode-specific FM/PCM caps and reuse
ordering. Do not globally make all MIDI channels monophonic, or infer a hard
16-note cap solely from selecting the 16-voice bank.
