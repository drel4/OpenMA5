# Compatibility contracts

## Current split

```text
openma5.exe / new native hosts
           | C API
           v
       OpenMA5.dll
           ^ C API
           |
  M5_EmuSmw5.dll <--- generic MA5 host / Yamaha MidRadio wrapper
```

The OpenMA5Compat project builds **`M5_EmuSmw5.dll`**, which requires the matching
**`OpenMA5.dll`** beside it. It imports only the public C API. It does not reach into the
core's C++ classes or depend on its private memory layout. The compatibility
singleton is serialized independently; native instances are not singletons.

## Tested adapter subset

| Export | Behavior |
|---|---|
| `MaSound_EmuInitialize(rate, user, outputMode)` | Rates 22050/32000/44100/48000; user profile low word 0..7; output mode is a BYTE: 0 host-pulled, 1/0x81 WinMM; returns 0 on success |
| `MaSound_EmuTerminate()` | Destroys the compatibility instance; host must call before unloading |
| `SetMidiMsg(bytes, length)` | Short MIDI; 06/07 reset and master volume; recovered 07 expanded FM/PCM voice definitions; legacy 43 03 FM definitions and 43 02/03 raw-pitch commands |
| `MaSound_Generate(left, right, count)` | Planar PCM16 pulled by host in mode 0; mixes active file slots and direct MIDI |
| `MaSound_DeviceControl(cmd,a,b,c)` | Recovered live init sequence; reset 0D; MA5 RAM-profile query 0B; interface query 14 |
| `MaSound_Initialize/Terminate/Create/Delete` | Real sequencer lifetime; one unit, up to five loaded files |
| `MaSound_Load/Unload` | Buffer-based SMAF/MIDI loading through `OMA5_LoadSongMemory`; input is copied/parsed before return |
| `MaSound_Open/Standby/Seek/Start/Stop/Close` | Open, prepare, millisecond seek, repeat scheduling, stop and cleanup |
| `MaSound_Pause/Restart` | Preserve note/scheduler state while paused |
| `MaSound_Control` | Commands 4/5/6: position ms, selected duration ms, native-style state; 0: song volume |
| `OMA5Compat_GetCapabilities()` | Live-MIDI, FM/PCM, drums, file-playback and WinMM bits |
| `OMA5Compat_GetLastError(buffer, capacity)` | Adapter/native diagnostic |

Unsupported requests return negative status codes. PCM voice definitions can
reference embedded drum-ROM wave IDs 0..6; other ROM samples are not supplied.
PCM XOF and instrument-pan flags survive the translation. Expanded live SysEx differs from the packed format stored in
MMF setup chunks; the translation stays in this DLL, not the synth core.
The recovered live voice builder itself may have quirks; tests establish the
implemented byte interpretation, not complete Yamaha SysEx conformance.
Legacy messages are forwarded to the independent core, not to a Yamaha DLL.
File-setup command `07` is handled by the MMF loader; accepting it as a live
MIDI command is not part of this contract.

ABI: Win32, `__cdecl`, undecorated named exports plus recovered Yamaha ordinals
for implemented functions. Adapter-specific queries use ordinals 1001/1002.
Do not assume signatures from decompiler-inferred types are authoritative.

Native file states are 1 loaded, 2 open, 3 standby, 4 playing, 5 paused.
Start's repeat count is 0 for indefinitely repeated playback, 1 for one pass.
Repeats retain core release tails; finite playback stops at the selected region
boundary. Nonzero seek currently reconstructs audio into a discarded buffer,
which can be expensive for long/dense songs. Song volume is a linear adapter
mix gain; it is not claimed to reproduce Yamaha's volume curve.

Non-default tempo/key-pitch, independent auxiliary-audio gain, marker callbacks,
phrase API, hardware/FIFO/register functions and extended device controls are
not implemented. Requests return errors rather than fake success. Default
tempo 100, key pitch 0, and auxiliary gain 127 are accepted. User profiles share
the same OpenMA5 engine rather than reproducing every Yamaha resource preset.

## MidRadio test bench and narrow-argument ABI

The installed `SMAFMMS5EMU.dll` imports 17 MA5 functions **by ordinal**, while
`Addins/Smaf.dll` imports 31. Their union is 32 required ordinals; all now resolve.
Missing phrase exports previously prevented Windows from loading the entire
Smaf plug-in, causing `UNSUPPORTED_FILE_FORMAT` before adapter initialization.
Phrase lifetime/handler registration exists; phrase data/playback requests
explicitly return unsupported and no phrase-synthesis capability is advertised.

Calls also leave high stack bytes unspecified for
BYTE/WORD parameters: observed output mode `0x0000BB00`, load mode `0x10260001`,
open flags `0x10260000`, and Create kind `0x032B0001`. Reading those as full-width values caused generic
initialization/file rejection. The adapter now reads the native byte/word widths.

The real wrapper was tested in an isolated directory: initialize, buffer load,
open, standby, seek, start, and generated audio. A process-local XP-version shim
is used only by the research harness because the 2004 wrapper rejects newer OS
versions. Neither installed binaries nor their code on disk are patched.
The wrapper test uses MA5 configuration (its first option must be 1); its MA3
configuration rejects MA5 files even with the original Yamaha DLL.

Automatic WinMM playback is tested against a fake, process-local WinMM IAT sink:
no audio device is opened. Coverage includes finite repeats, completion,
initialization failure and output-thread teardown. This is not a claim of full
GUI/ATS compatibility or audible verification of MidRadio.

Optional diagnostics: set `OPENMA5_COMPAT_TRACE` to an absolute log-file path
before launching the host. Calls/errors are logged only when this is set.
`OPENMA5_COMPAT_CAPTURE` selects a raw stereo PCM16 capture file and suppresses
speaker output in both host-pulled and automatic WinMM modes. Leave it unset for
normal playback. Evidence: `research/compat/`, `tests/compat_audio_worker.py`.

Current verification: VS2010 Win32 Debug/Release each pass 33 integration plus
47 DLL tests (80 each). The actual MidRadio wrapper loads, opens, prepares,
seeks and starts j-anime, EuroHouse and Raindrops with the isolated adapter.
The actual MidRadio GUI also opens/plays j-anime and EuroHouse: file titles,
advancing playback queries and nonzero PCM were recorded. It uses the direct
Smaf add-in / host-pulled 32 kHz route. Tests are silent captures, not listening
tests. See [the actual plug-in fix](MIDRADIO_PLUGIN_FIX.md).

## Yamaha ATS: not a drop-in yet

The adapter now has basic file loading, handles and playback states, but ATS can
also require callback/event handling, phrase functions, device controls and
utilities. The adapter does not currently satisfy ATS's full import/export
surface and was not tested in ATS. MidRadio is the first integration bench;
the implementation is not hard-coded to MidRadio.

Two future routes remain possible:

1. Implement enough sequencer/phrase `MaSound_*` behavior in this adapter to use
   the independent core, plus missing SMAF formats encountered in real files.
2. Implement the `Hw_*` hardware interface so the original sequencer can drive
   the open hardware synth. This reuses the host's existing sequencing but still
   requires correct register/FIFO, RAM, timers and interrupt behavior.

Do not export a speculative `Hw_Initialize` that pretends to succeed: original
software could then send commands we cannot decode or block waiting for IRQs.

## SGHemu: more than export compatibility

The inspected `SGHemu/src/ma5_hw.c`:

- Requires a pinned SHA-256 and file version for the original hardware DLL.
- Requires `Hw_Initialize`, `Hw_Terminate`, `Hw_Generate`, status/data register
  reads/writes, and an interrupt callback. It expects init return **0x46**.
- Reads and writes native private state at fixed DLL offsets for PCM cursors,
  sample-RAM refresh, detune/water behavior, and related diagnostics.

The older `YamahaMA5EMUReverse` decompilation has different offsets and a **0x44**
init result. Those builds are not interchangeable evidence.

No SGHemu files were changed. Its hash/version checks should remain for its
original-DLL backend. A future explicit OpenMA5 backend should use capabilities
and supported API queries instead of removing checks or reading private offsets.
That backend still needs a real hardware command decoder; feeding guest register
bytes to MIDI entry points is not a valid replacement.

## Delivery/deployment

The build produces `OpenMA5.dll`, `M5_EmuSmw5.dll`, their import libraries, and
the CLI. It does not produce `M5_EmuHw.dll`, alter ATS/SGHemu or overwrite
installed Yamaha binaries. The delivery bundle contains only the two OpenMA5
DLLs and instructions, not Yamaha's wrapper or hardware DLL.

Close MidRadio before replacing files, preserve its original software DLL, and
copy **both matching DLLs** from `build/compat-package/` into its directory.
Do not replace `M5_EmuHw.dll`: SGHemu's direct hardware interface is separate.
