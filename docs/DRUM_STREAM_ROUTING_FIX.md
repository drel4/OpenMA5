# classic_4 and BriBUMER 2 routing fixes

## Reported failures

- `classic_4.mmf` starts a percussion-channel note 0 at 8 ms, with Yamaha bank
  125 / drum program **5** selected. This is stream 1, not a synthesized drum.
  OpenMA5 incorrectly required program 0 and played a fallback instrument.
- `БриБУМЕР 2.mmf` uses ordinary GM channel 10, bank 0 / program **24**, with
  no custom drum voices. OpenMA5 incorrectly searched for Yamaha kit 24 and
  fell back to generic synthesized percussion instead of its standard kit.

## Changes

- Percussion stream routing no longer requires drum program 0. Reserved notes
  0..12 select Mwa IDs 1..13; notes 92..110 select IDs 14..32. Notes 13..91 are
  instruments, even if an unrelated Mwa ID happens to equal note+1. ATR retains
  its isolated waveform namespace. Upper-range stream gain modes use the same
  remapped waveform ID.
- GM channel-10 bank-0 program changes retain the standard kit. This applies
  consistently to optional FM defaults, embedded PCM drums, and the basic
  fallback. Exact explicit user patches still take precedence. Explicit Yamaha
  bank-125 kit selections and bank-124 melodic channel-10 voices are unchanged.

No samples or original MMFs were edited. No new drum waveforms were added.
This corrects routing, not all remaining drum-envelope/FM fidelity differences.

## Evidence

Local original Yamaha renderer comparisons are under `research/regressions/`:

- `native-program-routing.c.txt`: native bank-to-percussion routing.
- `native-stream-routing.c.txt`: reserved note ranges and stream indices.
- `routing-native-valid/classic-b125-p5-n0.*`: native opening-stream fixture.
- `drum-full-isolation/`: accepted full-sequence percussion isolation, with
  programs 0/1/10/24. Native PCM is byte-identical over their common capture
  prefixes; differences in capture duration are renderer timing, not kit changes.
- `routing-after/report.json`: corrected program-5 stream has correlation
  **0.9635** and RMS ratio **1.0027** versus native over the aligned first half
  second. Corrected GM program-24 drums are sample-identical to OpenMA5's
  standard-kit rendering of the isolated sequence.

Some earlier minimal no-custom-voice drum fixtures were rejected by the native
loader (`-20`); timeout/empty captures from those attempts are not measurements.
`routing_probes.py` now preserves the accepted full sequence for drum probes.

New regressions cover nonzero stream drum programs, upper reserved stream notes,
non-stream middle percussion notes, and GM-program-independent embedded drums.
VS2010 Debug and Release each pass **54 tests** (30 integration, 24 DLL tests);
logs are in `research/regressions/build-validation-routing/`.

Fresh full-song previews from the native OpenMA5 executable:

- `build/routing-fix-preview/classic_4.wav`
- `build/routing-fix-preview/BriBUMER-2.wav`

MA7 remains out of scope. LED/vibro visualization remains entirely host-side.
