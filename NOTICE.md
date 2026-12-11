# Licensing and third-party data

The original OpenMA5 code and documentation are licensed under the
**WTFPL, version 2**; see [LICENSE](LICENSE). The copyright line in LICENSE
identifies the author of the license text, not the author of OpenMA5.

This grant does not relicense third-party material:

- `src/builtin_banks.inc` contains Yamaha-derived voice parameters from
  user-supplied MA3/MA5 banks. Source hashes are recorded in
  [research/audio24/banks.json](research/audio24/banks.json).
- `src/pcm_drums.inc` contains seven Yamaha-derived ADPCM waveforms and drum
  definitions, not newly created replacement samples. See
  [docs/PCM_DRUMS.md](docs/PCM_DRUMS.md) for extraction and provenance.
- Original Yamaha DLLs, VM bank files, SF2 files, ringtone collections,
  decompiler output and reference recordings are not part of this source bundle.

No third-party redistribution license for the embedded Yamaha-derived data is
recorded in this project. WTFPL applies to the original project work, not to
those data tables. OpenMA5 is an independent project, not a Yamaha product.
