# Contributing

Keep the core compatible with C++03 and the Windows projects compatible with
Visual C++ 2010. The public C ABI must not expose STL objects or CRT ownership.
Keep changes focused and include meaningful parser/DSP regressions for behavior
changes. Describe the affected score format and any remaining approximations.

## Local checks

Build using the README instructions. On Windows, tests default to `build/`;
set `OPENMA5_TEST_BUILD=build/Release` when building with the solution.

```bat
python tests\test_integration.py
python tests\test_convert.py
py -3-32 tests\test_dll.py
py -3-32 tests\test_voice_limits.py
py -3-32 tests\test_loop_state.py
py -3-32 tests\test_bank_waves.py
py -3-32 tests\test_volume_profile.py
```

The DLL suites require 32-bit Python. `tests/test_gui.py --config Release`
requires an interactive Windows desktop and audio device. Linux checks:

```sh
sh build-linux.sh
sh research/linux/run-tests.sh
```

Some historical comparison scripts require optional, user-supplied reference
files and local toolchains. They are not required for a normal build. Do not
commit SDK downloads, signing keys, emulator binaries, copyrighted song corpora,
or generated research audio. See [NOTICE.md](NOTICE.md) for data provenance.

## Source bundles

`python tools/package_source.py` creates a source-only GitHub upload archive.
It does not require existing Windows/Android/Linux release builds or signing
credentials. `tools/package_release.py` is the separate, maintainer-oriented
packager for already-built and validated release artifacts.
