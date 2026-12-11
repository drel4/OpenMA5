# Mobile MA5 phrase startup ranges

`02_j-anime_euro.mmf` has no MspI seek chunk. Its OPDA container instead has a
12-byte Pro05 record: big-endian words `(0, 774, 10064)`. The latter two fields
specify the playback start/stop in score-duration ticks, not sequence byte
offsets. Its 4 ms timebase gives the region **3.096–40.256 seconds**.

OpenMA5 previously ignored OPDA, playing the 3.096-second silent preparation
region. It now recognizes the default Pro05 record with first word zero and a
valid start/stop range. Both initial playback and loops use the selected region.
Pre-roll setup/controllers are applied without rendering the excluded time;
notes exactly at the start boundary are retained. Existing valid MspI ranges
take precedence. OPDA may occur before or after the score track.

The range must be increasing and fit within the parsed song duration. Invalid
ranges are ignored with a warning. Files without this metadata retain their
written initial rests; no automatic audio-silence trimming was added. Other
phrase profiles, arbitrary phrase selection, and non-Mobile seek formats remain
outside this change. No MA7 support was added.

## Evidence

The native Yamaha differential modifies only Pro05's start word:

- Start 0: detected reference audio at 3.236 s.
- Start 500: detected reference audio at 1.236 s.

The exact two-second shift confirms 500 × 4 ms; capture startup latency itself
varies between native renderer runs. A separate start=500/stop=1000 test ends
near the two-second selected-region boundary, confirming an absolute stop tick
rather than an additional duration. See `research/startup/phrase-*.log`.

OpenMA5's reported musical duration is now **37.160 s**. Its first signal moves
from **3.096 s to 0 s**. WAV export still includes its normal two-second release
tail; one-shot live playback retains its existing boundary cutoff behavior.

Read-only corpus scan found five nonzero Pro05 starts without MspI:

| File | Excluded preparation time | First signal after fix |
|---|---:|---:|
| 02_j-anime_euro | 3.096 s | 0 ms |
| Robot language | 1.900 s | 20 ms |
| 4-2. Energy | 1.768 s | 8 ms |
| EuroHouse | 0.412 s | 0 ms |
| Running man | 0.252 s | 0 ms |

Loads measured 1.1–6.4 ms in this local DLL probe. This is not a claim that every
startup delay in the corpus has this cause. Census and onset measurements:
`research/startup/corpus-phrases.json`, `corpus-after.json`.

## Checks

Regressions cover initial start/stop, pre-roll controller/PCM setup, deliberate
rests inside a selected phrase, OPDA ordering, invalid/overflow-sized ranges,
compressed Mobile sequences, and fake-aplay one-shot/loop output with retained
release tails. Existing MspI and PCM tests remain in the suite.

- VS2010 Debug and Release: 33 integration + 41 DLL tests passed each (74).
- AArch64/QEMU: 33 integration tests and expanded fake-aplay playback tests passed.
- Full corrected j-anime Windows/ARM WAV files have identical SHA256:
  `8c088922121d7a0dc6f7f8d79a80a907e565531beeb6e431079803c49467d0dd`.
- Station silent two-second startup benchmark: 0.649 s wall, 3.08x realtime,
  peak RSS 4112 KiB, zero late blocks. Excludes ALSA playback overhead.
- Station `/data/local/openma5` SHA256:
  `996e6c64e6078b359bd47e88e5a050c26fb8d3164cef3305d9b0e028034bdedd`.
  Previous executable: `/data/local/openma5-before-phrase-20261101`.

Corrected preview: `research/startup/j-anime-after.wav`. Build and device logs
are retained under `research/startup/`.

No source MMFs were edited. Native comparisons, WAV renders and device
benchmarks are silent; no mixer or physical LED settings were changed.
