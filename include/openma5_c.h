#ifndef OPENMA5_C_H
#define OPENMA5_C_H
/* Stable C ABI. No STL, CRT ownership, C++ exceptions or audio devices cross it.
   Functions use __cdecl; x86 export names are undecorated via OpenMA5.def.
   Each handle serializes calls. Destroy must not race other calls. */
#ifdef OPENMA5_BUILD
#define OMA5_API __declspec(dllexport)
#else
#define OMA5_API __declspec(dllimport)
#endif
#define OMA5_CALL __cdecl
#ifdef __cplusplus
extern "C" {
#endif
typedef struct OMA5_Context *OMA5_Handle;
enum { OMA5_OK=0, OMA5_INVALID_ARGUMENT=-1, OMA5_INVALID_STATE=-2,
       OMA5_ERROR=-3, OMA5_UNSUPPORTED=-4, OMA5_INTERNAL_ERROR=-5 };
enum { OMA5_CAP_FM=1, OMA5_CAP_PCM=2, OMA5_CAP_SMAF_MOBILE=4, OMA5_CAP_MIDI_FILE=8, OMA5_CAP_PCM_STREAM=16, OMA5_CAP_PCM_DRUMS=32 };
enum { OMA5_DEVICE_LED=1, OMA5_DEVICE_VIBRO=2 };
/* Additional optional flag fields preserve the existing C structure layout.
   LFO, FM octave and PCM instrument pan are patch-wide and read from
   op[0].flags only. */
enum { OMA5_OP_SUSTAIN=1, OMA5_OP_AM=2, OMA5_OP_VIBRATO=4, OMA5_OP_KSR=8,
       OMA5_OP_XOF=4096, OMA5_OP_KSL_SHIFT=4, OMA5_OP_DAM_SHIFT=6,
       OMA5_OP_DVB_SHIFT=9, OMA5_PATCH_LFO_SHIFT=13, OMA5_PATCH_OCTAVE_SHIFT=15,
       OMA5_PATCH_PCM_PAN_SHIFT=17, OMA5_PATCH_PCM_PAN_ENABLE=1u<<22 };
#pragma pack(push,8)
typedef struct OMA5_Operator {
    int ar,dr,sr,rr,sl,tl,multiple,detune,waveform,feedback;
    unsigned flags; /* EGT,AM,VIB,KSR; KSL[5:4],DAM[8:6],DVB[11:9],XOF[12],LFO[14:13],FM octave[16:15],PCM pan[21:17],pan enable[22] */
} OMA5_Operator;
typedef struct OMA5_Patch {
    unsigned struct_size;
    /* Sample-frame offsets, not bytes: [loop_start,loop_end) repeats while
       the envelope is alive. loop_start == loop_end disables repetition;
       the final sample then holds through the envelope/release tail. */
    int type,algorithm,drum_key,sample_rate,loop_start,loop_end,wave_id;
    unsigned rom; /* Set 1 for embedded drum-ROM wave IDs 0..6; 0 for user wave RAM. */
    OMA5_Operator op[4];
} OMA5_Patch;
typedef struct OMA5_SongInfo {
    unsigned struct_size,event_count,warning_count;
    double duration_seconds;
} OMA5_SongInfo;
typedef struct OMA5_Stats {
    unsigned struct_size,missing_pcm_notes,unsupported_sysex;
} OMA5_Stats;
#pragma pack(pop)
OMA5_API unsigned OMA5_CALL OMA5_GetVersion(void); /* 0xMMMMmmpp, currently 0.1.0 */
OMA5_API unsigned OMA5_CALL OMA5_GetCapabilities(void);
OMA5_API int OMA5_CALL OMA5_Create(unsigned sample_rate,OMA5_Handle *result);
OMA5_API void OMA5_CALL OMA5_Destroy(OMA5_Handle handle);
OMA5_API int OMA5_CALL OMA5_Reset(OMA5_Handle handle);
OMA5_API int OMA5_CALL OMA5_LoadBank(OMA5_Handle handle,const char *path);
/* Select embedded MA3/MA5 16- or 32-voice parameter banks. Live notes keep patches. */
OMA5_API int OMA5_CALL OMA5_SetBuiltinBank(OMA5_Handle handle,unsigned voices);
/* Independent allocation caps: FM 16/32, PCM 6/7/8/16/32. Defaults 32/16.
   Survive reset/start; lowering caps stops slots outside the new limits.
   Bank selection remains independent. HPS uses fixed channel slots;
   Mwa has two separate slots and ATR has one per audio channel. */
OMA5_API int OMA5_CALL OMA5_SetVoiceLimits(OMA5_Handle handle,unsigned fm,unsigned pcm);
OMA5_API int OMA5_CALL OMA5_SetPatch(OMA5_Handle handle,int msb,int lsb,int program,int note,const OMA5_Patch *patch);
OMA5_API int OMA5_CALL OMA5_SetWave(OMA5_Handle handle,int id,const short *pcm,unsigned frames);
OMA5_API int OMA5_CALL OMA5_SendMidi(OMA5_Handle handle,unsigned status,unsigned a,unsigned b);
/* Yamaha file/setup representation, excludes F0, includes F7. Not the expanded
   live voice representation: OpenMA5Compat translates that format separately. */
OMA5_API int OMA5_CALL OMA5_SendSysex(OMA5_Handle handle,const unsigned char *data,unsigned size);
OMA5_API int OMA5_CALL OMA5_LoadSong(OMA5_Handle handle,const char *path);
/* SMF 0/1 -> MMF. target is 3 or 5; bank may be NULL; selectors -1 auto,
   otherwise 0..127. Embeds used custom voices and samples. Never overwrites.
   On success loads the converted song; inspect warnings with GetSongWarning. */
OMA5_API int OMA5_CALL OMA5_ConvertMidi(OMA5_Handle handle,const char *input,const char *output,int target,const char *bank,int melodic_lsb,int drum_kit);
/* Copies/parses the input before returning; no caller-owned buffer is retained. */
OMA5_API int OMA5_CALL OMA5_LoadSongMemory(OMA5_Handle handle,const unsigned char *data,unsigned size);
OMA5_API int OMA5_CALL OMA5_LoadDemo(OMA5_Handle handle);
OMA5_API int OMA5_CALL OMA5_GetSongInfo(OMA5_Handle handle,OMA5_SongInfo *info);
OMA5_API int OMA5_CALL OMA5_GetSongWarning(OMA5_Handle handle,unsigned index,char *text,unsigned capacity);
OMA5_API int OMA5_CALL OMA5_Start(OMA5_Handle handle);
/* Loop score scheduling while preserving sounding release tails across repeats. */
OMA5_API int OMA5_CALL OMA5_StartLooped(OMA5_Handle handle);
OMA5_API int OMA5_CALL OMA5_Stop(OMA5_Handle handle);
OMA5_API int OMA5_CALL OMA5_IsPlaying(OMA5_Handle handle);
/* Always fills frames of interleaved stereo PCM16. Finished songs are zero padded.
   Without a started song, this renders direct MIDI voices. Max 65536 frames/call. */
OMA5_API int OMA5_CALL OMA5_Render(OMA5_Handle handle,short *stereo,unsigned frames);
/* Packed signed little-endian PCM24, six bytes per stereo frame. */
OMA5_API int OMA5_CALL OMA5_Render24(OMA5_Handle handle,unsigned char *stereo,unsigned frames);
OMA5_API int OMA5_CALL OMA5_WriteWav(OMA5_Handle handle,const char *path);
OMA5_API int OMA5_CALL OMA5_WriteWav24(OMA5_Handle handle,const char *path);
OMA5_API int OMA5_CALL OMA5_GetStats(OMA5_Handle handle,OMA5_Stats *stats);
/* Current sequencer gate state, independent of audible envelopes/voice stealing.
   Query after Render; hosts should account for their queued audio latency. */
OMA5_API int OMA5_CALL OMA5_GetDeviceState(OMA5_Handle handle,unsigned *flags);
/* Copies a per-handle diagnostic; never transfers allocated memory to caller. */
OMA5_API int OMA5_CALL OMA5_GetLastError(OMA5_Handle handle,char *text,unsigned capacity);
#ifdef __cplusplus
}
#endif
#endif
