#ifndef OPENMA5_COMPAT_H
#define OPENMA5_COMPAT_H
/* Generic Win32 MA5 software adapter, built as M5_EmuSmw5.dll.
   Requires the matching OpenMA5.dll. Not an M5_EmuHw implementation.
   Singleton, __cdecl. Mode 0 is host-pulled planar PCM16; mode 1/0x81
   owns WinMM output. Terminate before unloading; do not race termination. */
#ifdef OPENMA5_COMPAT_BUILD
#define OMA5_COMPAT_API __declspec(dllexport)
#else
#define OMA5_COMPAT_API __declspec(dllimport)
#endif
#ifdef __cplusplus
extern "C" {
#endif
enum { OMA5_COMPAT_LIVE_MIDI=1, OMA5_COMPAT_EXPANDED_FM=2,
       OMA5_COMPAT_EXPANDED_PCM=4, OMA5_COMPAT_PCM_DRUMS=8,
       OMA5_COMPAT_FILE_PLAYBACK=16,OMA5_COMPAT_WAVEOUT=32 };
OMA5_COMPAT_API unsigned __cdecl OMA5Compat_GetCapabilities(void);
OMA5_COMPAT_API int __cdecl MaSound_EmuInitialize(unsigned rate,unsigned user,unsigned char output_mode);
OMA5_COMPAT_API int __cdecl MaSound_EmuTerminate(void);
OMA5_COMPAT_API void __cdecl MaSound_Generate(short *left,short *right,unsigned frames);
OMA5_COMPAT_API int __cdecl MaSound_DeviceControl(int command,int a,int b,int c);
OMA5_COMPAT_API int __cdecl SetMidiMsg(const unsigned char *data,unsigned size);
OMA5_COMPAT_API int __cdecl OMA5Compat_GetLastError(char *text,unsigned capacity);
OMA5_COMPAT_API int __cdecl MaSound_Initialize(void);
OMA5_COMPAT_API int __cdecl MaSound_Terminate(void);
OMA5_COMPAT_API int __cdecl MaSound_Create(int kind);
OMA5_COMPAT_API int __cdecl MaSound_Delete(int unit);
OMA5_COMPAT_API int __cdecl MaSound_Load(int unit,const unsigned char *data,unsigned size,int mode,void *callback,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Unload(int unit,int id,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Open(int unit,int id,int flags,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Close(int unit,int id,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Standby(int unit,int id,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Seek(int unit,int id,unsigned milliseconds,int mode,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Start(int unit,int id,unsigned repeats,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Stop(int unit,int id,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Pause(int unit,int id,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Restart(int unit,int id,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_Control(int unit,int id,int command,void *data,int reserved);
OMA5_COMPAT_API int __cdecl MaSound_DeviceControlEx(int command,unsigned value,const void *data);
/* Loader-visible phrase surface used by MidRadio's Smaf.dll. Initialization
   and handler registration exist; data/playback requests return unsupported.
   No phrase-synthesis capability is advertised. */
OMA5_COMPAT_API int __cdecl Phrase_Initialize(void);
OMA5_COMPAT_API int __cdecl Phrase_Terminate(void);
OMA5_COMPAT_API int __cdecl Phrase_SetEvHandler(void *handler);
OMA5_COMPAT_API int __cdecl Phrase_SetData(int id,const unsigned char *data,unsigned size,unsigned flags);
OMA5_COMPAT_API int __cdecl Phrase_Seek(int id,unsigned position);
OMA5_COMPAT_API int __cdecl Phrase_Play(int id,unsigned repeats);
OMA5_COMPAT_API int __cdecl Phrase_Pause(int id);
OMA5_COMPAT_API int __cdecl Phrase_Restart(int id);
OMA5_COMPAT_API int __cdecl Phrase_Stop(int id);
OMA5_COMPAT_API int __cdecl Phrase_GetPosition(int id);
OMA5_COMPAT_API int __cdecl Phrase_GetLength(int id);
OMA5_COMPAT_API void __cdecl Phrase_SetVolume(int id,unsigned volume);
#ifdef __cplusplus
}
#endif
#endif
