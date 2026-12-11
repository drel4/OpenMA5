# Raindrops: PCM loops cut off by voice stealing

Reproducer: `testmmfs/Toby_Emerson_Raindrops_40_by_MoRzE.mmf`, native
`openma5.exe` playback. The PCM instrument is on MIDI channel 12 (internal 11),
bank 124/LSB 1/program 5, RAM wave 2: Fs=4500, LP=2633, EP=7617.

Its isolated held-note playback does repeat, like Yamaha. In the full score,
however, all 64 software slots fill with instrument notes, release tails and
finished one-shot PCM voices. The allocator previously stole the oldest voice
regardless of whether its key was still held. This cut off the looping PCM part
before its gate ended. The earlier loop-boundary tests did not exercise this.

The first traced cutoff was at 15.001333 s, while the note's gate ends at
15.424 s. Across the song, 8 of the PCM channel's 28 notes were stolen early.
After the change, the same trace reports **0 early steals and 0 early stops**.
The trace uses 64-frame blocks, so observations have 1.333 ms granularity.

## Fix

Under voice pressure, reclaim in this order:

1. Non-looping instrument PCM at its final frame/EOF tail.
2. Quietest logically released notes, including XOF voices whose envelopes ignore key-off.
3. Still-held voices, only when no better candidate exists.

For released voices, estimate audible carrier level, including sample peak,
envelope, TL, velocity, controllers and master gain. Choose the quietest release;
age breaks equal-level ties. Other priority classes retain oldest-first order.
Sustain-pedal-held notes remain
protected until pedal release. The policy does not increase polyphony, silence
tails unconditionally, force streams to repeat or change PCM loop points.
No public C ABI layout or export changes.

## Evidence and validation

- `research/loops/trace_voices.cpp` and `trace-voices.bat`: diagnostic render of
  the actual score with the configured default FM banks. Not part of the DLL.
- `research/loops/runs/raindrops-before/voices.csv`: premature cutoffs.
- `research/loops/runs/raindrops-after/voices.csv`, `lifetimes.json`: repaired lifetimes.
- Both folders retain full-song WAVs; `raindrops-before` also contains the original
  Yamaha render and isolated channel-12 held-note comparisons.
- `research/loops/stream_modes.py`: long-gate reference checks independently
  ruled out stream auto-looping; modes 0/1/2 all stop at stream EOF in this build.
- Added DLL regression: 128 percussion triggers cannot evict a held PCM loop
  when exhausted PCM tails or logically released zero-RR voices are available.
- Actual VS2010 Debug and Release each pass **37 tests** (18 integration,
  19 DLL/adapter). Logs: `research/loops/runs/raindrops-build-validation`.

Corrected full song: `research/loops/runs/raindrops-after/full.openma5.wav`.
This fixes the reproduced lifetime failure, not every FM/PCM fidelity difference.

## Release-tail follow-up

The initial repair above protected held notes, but its oldest-first released-note
selection could still cut an audible PCM release. For example, token 515 releases
at 15.424 s and was reclaimed at 15.429333 s, just 5 ms later. This explained the
reported difference: Yamaha fades the note while OpenMA5 cut it.

The current quietest-release policy preserves that fade. Audibility uses FM
carriers rather than modulators, excludes unsupported silent FM waveforms, and
includes the PCM source peak so silent samples cannot displace audible tails.
The instrument's RR setting controls its fade; channel 12 has only its initial
CC7=115 and no score-driven CC7/CC11 fade automation. No new fade controller or
arbitrary fixed release time was added.

Final full-score trace: `research/loops/runs/raindrops-release-final/voices.csv`:
**0 early PCM cutoffs and 0 stolen PCM release tails** on channel 12. The first
tail now reaches the normal envelope termination instead of being reclaimed
by the next note. Exact Yamaha envelope timing remains approximate.

New regression compares a real RR fade sample-for-sample with an unloaded
reference instance while 128 additional notes exhaust the busy instance's pool.
Final VS2010 Debug and Release each pass **38 tests** (18 integration, 20 DLL).
Logs: `research/loops/runs/raindrops-release-build-validation`.

Latest preview: `build/loop-volume-preview/Raindrops-release.wav`.
