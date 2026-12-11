# OpenMA5 for Android

A small native MMF/MIDI player using the same independent MA3/MA5 synth,
embedded banks, voice caps and seamless channel-state-restoring loops as the
desktop player. It does not load Yamaha's original MA5 or MA7 libraries, and
does not add MA7 score support.

## Install and use

Version **0.1.2** corrects factory FM/PCM volume-profile selection in MA3 scores:
melodic parts are no longer too quiet relative to drums. See
[the reference comparison](../docs/VOLUME_PROFILE_FIX.md). This is an engine
fix, not a change to the phone's music-volume control or to voice-bank levels.

- `build/android/OpenMA5-universal.apk`: ARMv7 **and** ARM64; recommended.
- `OpenMA5-armv7.apk`: ARMv7 only, **Android 4.4/API 19+** (Galaxy S5/Xperia ZR).
- `OpenMA5-arm64.apk`: ARM64 only, **Android 5.0/API 21+**.

These are signed sideload/test builds using a persistent local test key.
Choose **Choose file**, select an MMF or MIDI file, then **Play**. Pause/resume
and Stop are available in the app and notification. Playback continues when
the app goes into the background. Headphone disconnection pauses playback;
audio focus handles interruptions and ducking. System music volume controls
the output. **Score vibration** maps the score's vibro gate to the phone's
vibrator (enabled by default); its checkbox can disable/re-enable it immediately,
including during playback. Pause, Stop, errors, song end and service destruction
cancel vibration. The LED indicator remains display-only.

Vibro transitions wait for AudioTrack's playback head instead of buzzing ahead
of queued audio. Timing is quantized to the 512-frame audio blocks (about 11 ms
at 48 kHz), rather than being a sample-accurate hardware emulation. The system's
vibration/media preferences still apply. Android 4.4 uses the legacy vibrator
API; newer devices use waveform vibration with media audio attributes. The
normal `VIBRATE` permission is included; no runtime permission prompt is needed.

The system document picker works on Android 4.4 and grants access only to the
selected file. No broad storage or internet permission is requested. The last
selection is remembered when its provider grants persistent access.

Stop playback before changing loop, sample rate or FM/PCM limits. Output is
stereo PCM16 at 48 kHz by default; 44.1 and 32 kHz are also offered. FM 16/32
selects the corresponding built-in bank and pool; PCM has its independent cap.
Try 32 kHz if a particularly dense score underruns on an older device. Missing
or unsupported score features are reported in the player.

## Build

Requirements: Windows, Python 3.10+, JDK 17/21, Android platform 35, build-tools
35.0.0 and NDK **r25c / 25.2.9519653**. r25c preserves API 19 support. This
plain Java/JNI build does not require Gradle or download Maven dependencies.

```powershell
python android/tools/install_sdk.py --sdk E:/CodexDeps/openma5-android-sdk
python android/tools/build.py --sdk E:/CodexDeps/openma5-android-sdk --java-home "C:/Program Files/Eclipse Adoptium/jdk-21.0.3.9-hotspot"
```

The installer uses pinned official Google package URLs and repository SHA1
checksums. The build compiles the actual shared core sources for ARMv7/API 19
and ARM64/API 21, statically links libc++, packages compressed native libraries,
and signs with v1/v2/v3 schemes. ELF LOAD alignment is 16 KiB for compatibility
with modern Android page sizes; no external `libc++_shared.so` is needed.

Signing key: `build/android/openma5-test.keystore` (test password `android`).
Keep that local file to install future updates over the test build. Deleting it
generates a different key, requiring an uninstall before updating the app.
No production/release signing credentials are used or included in the APK.

`build/android/artifacts.json` records ABI contents, sizes and SHA256 hashes.
Signature, manifest and ELF reports are saved alongside the APKs. A headless
Android 4.4 ARM test image can be prepared with
`python android/tools/prepare_kitkat_emulator.py`; it uses an isolated SDK/AVD
cache and does not install anything on a connected physical phone.

## Verification of this build

The universal APK was installed and exercised on an official Android **4.4.2
ARMv7** emulator: document-picker access to J-anime, native AudioTrack playback,
foreground/background transitions, pause/resume and stop. UI captures and the
runtime log are in `build/android/kitkat/`. There were no AndroidRuntime/linker
errors during these checks. The emulator's software CPU is not a performance
measurement for the physical phones.

`python android/tools/validate_artifacts.py` checks each APK's exact ABI contents,
JNI exports, v1/v2/v3 verification reports, manifest and 16-KiB ELF alignment.
Physical Galaxy S5/Xperia ZR and modern ARM64 phone testing is still pending.

The v0.1.1 vibration update also has host-JDK behavior tests:
`python android/tools/test_device_output.py --java-home PATH`. These cover gate
edges, no repeated restarts, live toggle, pause/resume, stop/error/EOF cleanup,
late worker updates after shutdown, and audio-head alignment. Physical vibration
cannot be assessed on the emulator.
The v0.1.1 APK was also checked on Android 4.4.2 with a synthetic vibro-enabled
score: the platform's active vibration wake lock appeared during playback and
was released on Pause. The APK hash and runtime evidence are recorded in
`build/android/kitkat/vibration-runtime.json`.

Platform references: [Android 4.4 document picker](https://developer.android.com/guide/topics/providers/document-provider),
[NDK minimum-OS compatibility](https://github.com/android/ndk/wiki/Compatibility),
[16 KiB native page alignment](https://developer.android.com/guide/practices/page-sizes).
Vibration API reference: [Vibrator](https://developer.android.com/reference/android/os/Vibrator).
