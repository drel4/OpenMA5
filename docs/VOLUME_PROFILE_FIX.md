# MA3 factory-instrument volume profile

The engine previously treated automatic factory-bank voices as MA5 voices,
even while playing an MA3 score. Decoded parameter tables default to the modern
internal representation; that storage representation is not the score's level
profile. The wrong profile selected different velocity, combined CC7/CC11 and
master-volume responses for both FM and PCM, making melodies quieter and drums
louder relative to the original emulator.

`Synth::noteOn` now assigns automatically selected factory/fallback instruments
the current score/reset profile. Explicit user patches retain their definition's
version: VM/live-API imports remain modern, and version-06/07 setup definitions
remain legacy/modern respectively. PCM audio streams keep their existing
score-profile handling. No bank parameters, drum samples, converter gain or
global output multiplier were changed for this fix.

## Reference measurement

Input: the user's `G:\jp.co.ymm.android.ringtone\Leningrad_1.mmf`.
The first 12 seconds were rendered as full mix and isolated channel stems with
the original Yamaha renderer and OpenMA5. Stems retain the exact setup and
controllers, replacing other channels' note events with timing-preserving NOPs.
Seek offsets are removed from both engines' stem inputs after editing events.
The RMS windows below cover six seconds from each stem's audible onset.

| Stem | OpenMA5 vs Yamaha before | After |
|---|---:|---:|
| Melodic channel 0 | -2.55 dB | -0.62 dB |
| Melodic channel 2 | -3.93 dB | -0.27 dB |
| Melodic channel 3 | -4.04 dB | -0.25 dB |
| Audio-stream channel 6 | +0.05 dB | +0.05 dB |
| Drum channel 9 | +3.85 dB | +0.56 dB |
| Full mix | -0.70 dB | -0.23 dB |

These are measured level comparisons, not sample-exact equivalence. The full
mix and drum stem reach clipping; the individual melodic/stream comparisons
also establish the balance independently of the mix's clipping. Remaining
envelope, resampling, waveform and quantization differences are not corrected
by a song-specific gain adjustment.

Reproducible script and hash-pinned reports:
`research/volume/leningrad_balance.py`, `research/volume/before/report.json`,
`research/volume/after/report.json`. Run the script with 32-bit Python; native
reference rendering requires the user's existing Yamaha renderer and source.

Four new `tests/test_volume_profile.py` regressions cover factory MA3 velocity,
unchanged MA5 response, legacy-latched versus modern-live master volume, and
unchanged explicit user-patch response. The external-bank regression now
compares MA3 tables using version-06 voice definitions rather than incorrectly
assuming a modern user import must have the factory score's volume behavior.

Android 0.1.2 includes this core fix for both ARMv7/API19 and ARM64/API21. Phone
listening tests are still needed; the APK retains the previous signing identity.
