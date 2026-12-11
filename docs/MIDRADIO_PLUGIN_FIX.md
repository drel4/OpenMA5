# Actual MidRadio UNSUPPORTED_FILE_FORMAT fix

The earlier isolated SMAFMMS5EMU wrapper test missed the actual player's
`Addins/Smaf.dll`. That add-in imports 31 MA5 ordinals, including twelve phrase
entry points used by alternate playback paths. Together with the wrapper's
imports there are 32 required ordinals. Missing any import prevents Windows
from loading Smaf.dll at all, so MidRadio reports UNSUPPORTED_FILE_FORMAT without
ever calling MaSound_EmuInitialize. This was confirmed by the actual process's
module census and the absence of any adapter trace.

The required phrase exports now exist. Initialization, termination and handler
registration maintain real state; unsupported phrase data/playback functions
return errors rather than pretend to play. This enables the normal MMF route
without claiming standalone phrase synthesis.

Actual GUI tracing then exposed a second issue: Smaf.dll passes MaSound_Create's
kind as a byte, leaving the upper stack bytes unspecified (for example
`0x032B0001`). The adapter now consumes its low byte, matching the native ABI.
Existing BYTE/WORD fixes for initialize, load, open and control remain in place.

## Actual application verification

The installed MidRadio GUI was launched with j-anime and EuroHouse separately.
Both changed the player title to the loaded MMF and reached load/open/standby/
start successfully. Timed position queries advanced and nonzero 32 kHz stereo
PCM was recorded. Speaker output was replaced with silence using the temporary
process-local OPENMA5_COMPAT_CAPTURE option. No system mixer, original Yamaha
DLL, add-in binary or registry registration was changed. The test processes were
closed after capture; the option was not set persistently.

- j-anime capture: 44.4 s, 2,378,070 nonzero PCM samples (includes ending silence).
- EuroHouse capture: 31.4 s, 1,420,238 nonzero PCM samples (includes ending silence).
- These verify real GUI loading/rendering, not sound quality or complete host API
  compatibility. Optional hardware controls, metadata queries and marker callbacks
  remain incomplete as documented in COMPATIBILITY.md.
- VS2010 Debug/Release: 33 integration + 47 DLL tests passed each (80).
- Tests verify all 32 required ordinals, narrow Create arguments, explicit phrase
  rejection, fake WinMM and silent host-pulled capture.

Evidence: `research/compat/actual-*-trace.log`, `actual-*-gui.json`,
`actual-gui-capture.json`, `midradio-contract.json`, and `plugin-validation/`.
The package contains only OpenMA5.dll and M5_EmuSmw5.dll plus documentation.
M5_EmuHw.dll and SGHemu's hardware backend are unchanged.
