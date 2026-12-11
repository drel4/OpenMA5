@echo off
setlocal
cd /d "%~dp0"
if defined OPENMA5_VCVARS (
  call "%OPENMA5_VCVARS%" x86
) else if defined VS100COMNTOOLS (
  call "%VS100COMNTOOLS%..\..\VC\vcvarsall.bat" x86
) else if exist "E:\Microsoft Visual Studio 10.0\VC\vcvarsall.bat" (
  call "E:\Microsoft Visual Studio 10.0\VC\vcvarsall.bat" x86
) else if exist "%ProgramFiles(x86)%\Microsoft Visual Studio 10.0\VC\vcvarsall.bat" (
  call "%ProgramFiles(x86)%\Microsoft Visual Studio 10.0\VC\vcvarsall.bat" x86
) else if exist "%ProgramFiles%\Microsoft Visual Studio 10.0\VC\vcvarsall.bat" (
  call "%ProgramFiles%\Microsoft Visual Studio 10.0\VC\vcvarsall.bat" x86
) else (
  echo Visual C++ 2010 not found. Set OPENMA5_VCVARS to the full path of VC\vcvarsall.bat.
  exit /b 1
)
if errorlevel 1 exit /b 1
if not exist build mkdir build
cl /nologo /EHsc /W4 /O2 /MT /D_CRT_SECURE_NO_WARNINGS /DOPENMA5_BUILD /Iinclude /LD /Fo"build\\" /Fe"build\OpenMA5.dll" src\c_api.cpp src\synth.cpp src\formats.cpp src\player.cpp src\demo.cpp /link /DEF:src\OpenMA5.def /IMPLIB:build\OpenMA5.lib
if errorlevel 1 exit /b 1
cl /nologo /EHsc /W4 /O2 /MT /D_CRT_SECURE_NO_WARNINGS /DOPENMA5_COMPAT_BUILD /Iinclude /LD /Fo"build\\" /Fe"build\M5_EmuSmw5.dll" src\compat.cpp src\compat_audio.cpp /link build\OpenMA5.lib winmm.lib /DEF:src\OpenMA5Compat.def /IMPLIB:build\M5_EmuSmw5.lib
if errorlevel 1 exit /b 1
cl /nologo /EHsc /W4 /O2 /MT /D_CRT_SECURE_NO_WARNINGS /Iinclude /Fo"build\\" /Fe"build\openma5.exe" src\main.cpp /link build\OpenMA5.lib winmm.lib
if errorlevel 1 exit /b 1
cl /nologo /EHsc /W4 /O2 /MT /D_CRT_SECURE_NO_WARNINGS /DUNICODE /D_UNICODE /Iinclude /Fo"build\\" /Fe"build\OpenMA5Player.exe" src\gui.cpp /link /SUBSYSTEM:WINDOWS build\OpenMA5.lib winmm.lib comctl32.lib comdlg32.lib shell32.lib gdi32.lib user32.lib ole32.lib
exit /b %errorlevel%
