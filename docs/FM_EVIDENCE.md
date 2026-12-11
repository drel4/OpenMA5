# MA5 FM evidence matrix

This matrix records the research milestone's implemented findings and residual
approximations. It does not claim full chip accuracy. See [FM_REPORT.md](FM_REPORT.md)
for the quantitative comparison, artifacts, verification and remaining limits.

## Evidence and implementation status

| Area | Authoritative experiment / observation | Current status |
|---|---|---|
| Reference rendering | Original DLL manual mode produces non-silent repeatable PCM; independent packed-MMF/live crosscheck agrees in pitch/RMS | Established; 48 kHz reference build pinned |
| Algorithm routing, all 8 | `baseline-v1/algorithm_*_solo_*`, `isolation-v1/algorithm_mix_*`; Ghidra functions 10007110..1000b660 corroborate | Corrected carrier sets/routing and four-cycle PM index; all eight mixes compared spectrally |
| Waveform IDs | All 32 IDs swept; `pure-v1/wave_pure_*` removes quiet-modulator contamination | All 29 built-ins analytically reconstructed; external RAM IDs15/23/31 unsupported, explicitly excluded from built-in accuracy score |
| Phase generation | Exact crossings, chromatic probes and pure-wave phase/shape comparison | Measured FNUM grid, 1024-step lookup, read-before-increment/reset implemented; fractional/integer arithmetic remains approximate |
| Multipliers | Full 0..15 sweep; 0=.5, 10/11=10, 12/13=12, 14/15=15 | Corrected and regression tested |
| Detune | Signed DT sweeps across five octaves corroborate key-code-indexed Hz offsets before MUL | Implemented; held-out maximum error about0.009 cents at48kHz; not a fixed-cents model |
| Feedback | Carrier FB has no effect; two-sample feedback sum and shifts8..2 corroborated | Correct nodes/history/scale implemented; FB0..6 closely match, FB7 diverges under sensitive integer rounding |
| Attack | AR0 silent; low-rate amplitude grows linearly (AR1 ~2.05s at control note) | Linear attack with KSR implemented; sub-ms fast segment approximated |
| Decay | Exponential DR sweep and key-code rate dependence | Calibrated formula implemented; fast rates and transition rounding remain approximate |
| Sustain | SL ~3dB/step through14; special nearly-silent SL15; SR0 holds | Implemented; discrete transition/low-level truncation differs at high SR |
| Release | RR0 holds; exponential RR sweep; XOF suppresses key-off | Implemented for FM while preserving legacy PCM path |
| Total level | ~0.75dB/step; TL63 audible; measured absolute output | Slope retained and absolute FM level calibrated; integer quantization not exact |
| Key scaling | KSR speeds rates; KSL1/2/3 have different note-dependent attenuation | Fields preserved in C/packed/live interfaces; KSR implemented, KSL approximated; held-out level error below0.5dB |
| Velocity | Full1..127 sweep reveals quantized nonlinear amplitude and low-value buckets | Empirical half-dB attenuation model implemented; a few-LSB signals retain quantization error |
| AM | Depth/clock sweep and independent packed-MMF crosscheck show AM independent of CC1 | Four measured rates and1.3/2.8/5.8/11.8dB triangular depths implemented; low2 DAM bits used |
| Vibrato | CC1 gates VIB; values1..31/32..63/64..95/96..127 select four depths; voice flag required | Four-rate triangular vibrato implemented; SMW MIDI CC1 behavior overrides per-voice DVB; not hardware-register semantics |
| Output level | Steady level/volume/expression/pan sweeps and held-out combined cases | FM-only calibrated curves; native controller ramp transients not reproduced |
| PCM/MIDI invariants | 9 integration and9 direct-DLL tests; actual C consumer | Verified on VS2010 Debug/Release; PCM envelope/mixer path preserved |
| Build / ABI | Actual VS2010 Win32 Debug/Release, public C sizes44/212 and existing exports | Verified; separate Compat DLL and no original-DLL runtime dependency retained |

## Confirmed algorithm graphs

Operator labels here are zero-based. `+` means summed carriers/modulators; arrows
mean phase modulation. These are based on both native isolation/mix experiments
and renderer inspection, not on a generic DX/OPL algorithm-number assumption.

| ALG | Graph | Audible carrier set |
|---|---|---|
| 0 | 0 → 1 | 1 |
| 1 | 0 + 1 | 0,1 |
| 2 | 0 + 1 + 2 + 3 | 0,1,2,3 |
| 3 | (0 + (1 → 2)) → 3 | 3 |
| 4 | 0 → 1 → 2 → 3 | 3 |
| 5 | (0 → 1) + (2 → 3) | 1,3 |
| 6 | 0 + (1 → 2 → 3) | 0,3 |
| 7 | 0 + (1 → 2) + 3 | 0,2,3 |

Native output sums carriers without the prototype's arbitrary 1/2, 1/3, 1/4
normalization. Two feedback nodes occur for algorithms 2 and 5; otherwise the
first operator is the feedback node. Normalized PM index is four cycles per
full-scale modulator. FB7's integer-sensitive waveform remains approximate.

## Tuning observations

At the control note69, native MUL0/1/10 give 439.453125 / 878.90625 / 8789.0625 Hz.
Both live MIDI and packed MMF agree. This is specifically observed MA5 behavior,
not an assertion that standard General MIDI A4 should be 878.9 Hz.

The 48 kHz chromatic values for notes60..71 correspond to integers
`714,756,801,849,900,953,1010,1070,1134,1200,1272,1348` times `48000/65536`.
Adjacent octave probes double/halve the result. OpenMA5 now uses this measured
grid for FM only. PCM root-note/pitch behavior is unchanged. Sine controls at
22050/32000/44100/48000Hz differ by at most0.09 cents; extreme pitches/bends and
arbitrary sample rates are not comprehensively characterized.

## Remaining approximations, outside this completed research milestone

1. Exact fixed-point arithmetic, high-feedback convergence and discrete envelope
   transitions; the current floating-point analytic model is not sample accurate.
2. External FM-wave RAM, instrument pan/pitch envelopes, native controller ramps,
   effects and exhaustive pitch/rate/polyphony testing.
3. Full hardware/FIFO or ATS/SGHemu compatibility remains a separate project scope.

Correction to the first checkpoint: its text incorrectly inferred that CC1 gated
AM as well as VIB. The retained native AM captures already show modulation without
CC1. A targeted24-case default/controller sweep plus packed-MMF crosscheck caught
the mistaken interpretation, and the implementation/test were corrected before
the final comparison. No native captures were relabeled or replaced.
