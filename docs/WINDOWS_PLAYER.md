# OpenMA5 Windows Player

Run **OpenMA5Player.exe** with its matching **OpenMA5.dll** beside it. No Yamaha
DLL, external bank, .NET runtime or Python is required. This is a native Win32
x86 application built with Visual C++ 2010 and the static CRT; it also runs on
64-bit Windows. The source remains C++03. Current desktop Windows is tested;
actual XP-era hardware remains untested.

## Main controls

- **Open file...**: choose an MMF/SMAF or Standard MIDI file. Playback starts
  automatically. Drag-and-drop and a filename command-line argument autoplay too.
  Song filenames may contain Unicode characters.
- **Play / Pause**: pause freezes the audio queue and synthesizer state rather
  than stopping/restarting notes. Resume continues from the same point.
- **Stop**: clear playback/indicators and return to the beginning.
- **Timeline**: drag or use the arrow/page keys to seek. The elapsed/total time
  is relative to the file's playback/phrase range, if present. Seeking while
  paused stays paused; seeking while playing resumes playback at the target.
- **LED / Vibro**: green/amber means the corresponding score gate is active.
  Grey means off. These are visual indicators, not hardware vibration or LEDs.
  Pausing/stopping clears both indicators.

Keyboard: **Ctrl+O** open, **Space** play/pause, **Esc** stop. Tab moves through
the controls. Playback uses the Windows default stereo audio device at 48 kHz.

## Menu options

- **File > Load voice bank...**: optional VM3/VM5 user bank. Loading a bank
  reloads the current song, stopped at the beginning. **Use built-in banks**
  clears the custom bank. MIDI/MMF bank/program selections must address the
  imported patches; this does not rewrite files or remap user-bank addresses.
  Voice-bank paths currently must fit the Windows system code page.
- **Playback > Loop**: enabled by default; uses the core's seamless loop mode.
- **Playback > Shake window on vibro**: disabled by default. When enabled,
  bounded small window movements follow active score vibro. The original
  position is restored when vibration stops, playback pauses/stops, or the
  option is disabled. Shake is suspended while dragging or minimizing the
  window. It does not activate or move other applications.
- **Playback > FM voices / bank**: 16 (4-op parameter bank) or 32 (2-op bank).
- **Playback > PCM voices**: 8 or 16. These are independent allocation caps.

Settings apply to this session and do not write registry entries or modify
your source song, voice bank, or OpenMA5.ini.

## Timing and seeking

Audio runs on a worker thread with four 10 ms output buffers. Indicators and
the timeline follow the waveOut playback head rather than running 40 ms ahead
with the renderer. Indicator changes are quantized to audio blocks and UI ticks.

Seeking reconstructs the exact core state by silently rendering from the
playback range's beginning: setup, controllers, sustain, active notes and PCM
positions are restored instead of merely skipping event timestamps. Long or
dense files can take a moment to seek. The window remains responsive and a newer
seek, file selection, Stop or close can cancel pending reconstruction work.

The engine remains an approximation of MA3/MA5; this host does not add unsupported
file formats or new chip features.

## Build

Open **OpenMA5.sln**, select Release / Win32 and build **OpenMA5Player**, or run
`build-vs2010.bat`. Output: `build/Release/OpenMA5Player.exe` (solution build)
or `build/OpenMA5Player.exe` (batch build).

`tests/test_gui.py --config Release` exercises a private instance with a silent
score: open, pause/resume, seeking, LED/vibro gates, bounded shake, one-shot
completion and shutdown. It requires an interactive Windows desktop/audio
output. It never changes global volume or interacts with other applications.

Both Debug and Release pass 14 live GUI checks, plus the existing 118 engine/
CLI regressions per build. Packaging verifies the GUI executable and DLL hashes
against the tested pair. Reports are under `research/gui/validation/`.
