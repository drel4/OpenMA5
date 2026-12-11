# Voice limits and HandyPhone channel reuse

## Implemented

- Independent FM **16/32** and PCM **6/7/8/16/32** allocation pools.
  The standalone/default core uses **32 FM + 16 PCM** slots.
- Free slots, then released slots in release order, then held slots in
  least-recently-keyed order. Stealing no longer estimates envelope loudness.
  A silent/exhausted instrument does not silently become a different resource:
  its logical allocation remains until key-off/replacement.
- A still-keyed same-channel/same-note retrigger reuses its slot. A change
  between FM and PCM keys off the old synthesis slot.
- Native per-channel percussion groups: 42/44/46, 71/72, 73/74, 78/79, 80/81.
  Triggering another member releases the previous keyed member. Other channels
  and unrelated drums are independent.
- HandyPhone FM/PCM notes use fixed channel slots. Once a gate has ended,
  the next note re-keys that slot, replacing the old release tail. A melodic
  note arriving while the gate is held updates pitch/level without restarting
  the envelope/oscillator. Gate tokens prevent an old deadline from releasing
  the replacement. Different channels remain independent even with the same
  instrument. Direct-frequency/raw key-on support is retained.
- Two separately allocated Mwa stream slots; ATR uses one slot per audio
  channel. Stream/ATR pressure does not consume instrument FM/PCM capacity.
- The compatibility adapter's recovered live configuration (commands 5=2,
  6=0, 8=2, 9=0) applies **16 FM + 16 PCM**, matching the native live probe.

Internal storage includes every pool, not a global shared 64-note allowance.
No operator-cost counter is inferred from a patch's two/four-operator algorithm.

## Selecting caps

Both Windows and POSIX hosts accept:

```text
openma5 --play song.mmf --voices 16 --pcm-voices 8
```

`--voices 16|32` selects both the corresponding embedded patch bank and the FM
cap. `--pcm-voices 6|7|8|16|32` independently selects PCM capacity (default 16).
Explicit MMF/custom patches still take priority over embedded patches.

DLL clients can set caps independently of banks:

```c
OMA5_SetVoiceLimits(handle, 16, 8);
```

`OMA5_SetBuiltinBank` remains parameters-only for compatibility. Limits survive
`OMA5_Reset`, song start and setup resets. Invalid arguments change nothing.
Lowering a limit stops allocations in slots outside that limit; it does not
repack or retune running notes. HandyPhone's fixed channel addressing is not
reduced by these general-pool caps.

## Validation

Actual VS2010 Win32 Debug and Release each pass:

- 12 new public-API audio tests in `tests/test_voice_limits.py`.
- 47 DLL/adapter tests.
- 33 parser/player integration tests.

The previous quietest-release preservation test was deliberately replaced with
the recovered FIFO-release behavior. Held PCM loops are still protected ahead
of released allocations. New tests cover both FM operator counts, all PCM
capacities, independent pools, same-note and cross-bank replacement, percussion
groups, reset persistence, bank independence, HandyPhone attack continuity,
release-tail replacement, stale gates and shorter PCM wave changes.

Build/test logs and hashes: `research/voices/validation/`. The static AArch64
host is rebuilt from the same sources; its QEMU integration results are saved
beside the Windows logs. No remote device is modified by this update.

## Scope

This implements the recovered slot-allocation behavior, not complete hardware
scheduling. Original hardware mode/reservation tables are not all automatically
selected from arbitrary files. Standalone caps are explicit host policy; the
adapter only supports its existing recovered live configuration. Global
cross-channel percussion grouping in other native modes, all stream reservation
combinations and register/FIFO timing remain outside this update.

See [the native-code investigation](VOICE_ALLOCATION_RESEARCH.md) for evidence
and distinctions between HandyPhone command 1 and general polyphonic command 0.
