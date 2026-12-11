#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "openma5_c.h"
#include "openma5.h"
#include <stdexcept>
#include <cstring>
#include <cstdio>

namespace openma5 { Song makeDemo(Synth &s); }
struct OMA5_Context {
    CRITICAL_SECTION lock;
    openma5::Synth synth;
    openma5::Song song;
    openma5::Player *player;
    bool loaded;
    char error[512];
    OMA5_Context(unsigned rate) : synth(rate),player(NULL),loaded(false) {error[0]=0;InitializeCriticalSection(&lock);}
    ~OMA5_Context() {delete player;DeleteCriticalSection(&lock);}
    void stop() {delete player;player=NULL;synth.clearDevices();for(int c=0;c<16;++c)synth.midi(0xb0|c,120,0);}
private:
    OMA5_Context(const OMA5_Context &);OMA5_Context &operator=(const OMA5_Context &);
};
struct Guard {
    OMA5_Handle h;
    explicit Guard(OMA5_Handle context) : h(context) {EnterCriticalSection(&h->lock);}
    ~Guard() {LeaveCriticalSection(&h->lock);}
private:
    Guard(const Guard &);Guard &operator=(const Guard &);
};
static int error(OMA5_Handle h,const char *text,int code) {_snprintf_s(h->error,sizeof(h->error),_TRUNCATE,"%s",text);return code;}
#define BEGIN_API if(!h)return OMA5_INVALID_ARGUMENT;Guard guard(h);try {
#define END_API } catch(const std::exception &e) {return error(h,e.what(),OMA5_ERROR);} catch(...) {return error(h,"Unhandled internal error",OMA5_INTERNAL_ERROR);}
static void loadDefaultBanks(OMA5_Context *h) {
    // Optional overrides of embedded banks, relative to the DLL, not host CWD.
    HMODULE module=NULL;char directory[MAX_PATH],config[MAX_PATH],path[MAX_PATH];
    if(!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
       reinterpret_cast<LPCSTR>(&OMA5_Create),&module))return;
    DWORD n=GetModuleFileNameA(module,directory,MAX_PATH);if(!n || n>=MAX_PATH)return;
    char *slash=std::strrchr(directory,'\\');if(!slash)return;slash[1]=0;
    if(_snprintf_s(config,MAX_PATH,_TRUNCATE,"%sOpenMA5.ini",directory)<0)return;
    for(int profile=6;profile<=7;++profile) {
        GetPrivateProfileStringA("banks",profile==6?"ma3":"ma5","",path,MAX_PATH,config);
        if(!path[0])continue;
        std::string resolved=path;
        if(path[0]!='\\' && path[0]!='/' && !(std::strlen(path)>1 && path[1]==':'))resolved=std::string(directory)+path;
        if(GetFileAttributesA(resolved.c_str())!=INVALID_FILE_ATTRIBUTES)h->synth.loadDefaultBank(resolved.c_str(),profile);
    }
}
unsigned OMA5_CALL OMA5_GetVersion() {return 0x00000100;}
unsigned OMA5_CALL OMA5_GetCapabilities() {return OMA5_CAP_FM|OMA5_CAP_PCM|OMA5_CAP_SMAF_MOBILE|OMA5_CAP_MIDI_FILE|OMA5_CAP_PCM_STREAM|OMA5_CAP_PCM_DRUMS;}
int OMA5_CALL OMA5_Create(unsigned rate,OMA5_Handle *out) {
    if(!out)return OMA5_INVALID_ARGUMENT;*out=NULL;if(rate<8000 || rate>192000)return OMA5_INVALID_ARGUMENT;
    try {
        OMA5_Context *h=new OMA5_Context(rate);
        try {loadDefaultBanks(h);}catch(...) {delete h;throw;}
        *out=h;return OMA5_OK;
    }catch(...) {return OMA5_INTERNAL_ERROR;}
}
void OMA5_CALL OMA5_Destroy(OMA5_Handle h) {try {delete h;}catch(...) {}}
int OMA5_CALL OMA5_Reset(OMA5_Handle h) {BEGIN_API h->stop();h->synth.reset();return 0;END_API}
int OMA5_CALL OMA5_LoadBank(OMA5_Handle h,const char *path) {BEGIN_API if(!path)return error(h,"Null bank path",OMA5_INVALID_ARGUMENT);h->synth.loadBank(path);return 0;END_API}
int OMA5_CALL OMA5_SetBuiltinBank(OMA5_Handle h,unsigned voices) {BEGIN_API if(voices!=16 && voices!=32)return error(h,"Builtin bank must be 16 or 32",OMA5_INVALID_ARGUMENT);h->synth.loadBuiltinBanks(voices);return 0;END_API}
int OMA5_CALL OMA5_SetVoiceLimits(OMA5_Handle h,unsigned fm,unsigned pcm) {
    BEGIN_API
    if((fm!=16 && fm!=32) || (pcm!=6 && pcm!=7 && pcm!=8 && pcm!=16 && pcm!=32))
        return error(h,"Voice limits must be FM 16/32 and PCM 6/7/8/16/32",OMA5_INVALID_ARGUMENT);
    h->synth.setVoiceLimits(fm,pcm);return 0;
    END_API
}
int OMA5_CALL OMA5_SetPatch(OMA5_Handle h,int msb,int lsb,int program,int note,const OMA5_Patch *source) {
    BEGIN_API
    if(!source || source->struct_size!=sizeof(*source))return error(h,"Patch struct size mismatch",OMA5_INVALID_ARGUMENT);
    openma5::Patch p;p.type=source->type;p.algorithm=source->algorithm;p.drumKey=source->drum_key;p.rate=source->sample_rate;
    p.loop=source->loop_start;p.end=source->loop_end;p.wave=source->wave_id;p.rom=source->rom!=0;
    p.lfo=(source->op[0].flags>>13)&3;
    p.octave=(source->op[0].flags>>15)&3;
    p.pan=(source->op[0].flags>>17)&31;p.panEnabled=(source->op[0].flags&OMA5_PATCH_PCM_PAN_ENABLE)!=0;
    for(int i=0;i<4;++i) {
        const OMA5_Operator &o=source->op[i];openma5::Operator &d=p.op[i];d.ar=o.ar;d.dr=o.dr;d.sr=o.sr;d.rr=o.rr;d.sl=o.sl;d.tl=o.tl;
        d.mul=o.multiple;d.detune=o.detune;d.wave=o.waveform;d.feedback=o.feedback;d.sustain=(o.flags&1)!=0;d.am=(o.flags&2)!=0;d.vib=(o.flags&4)!=0;
        d.ksr=(o.flags&8)!=0;d.ksl=(o.flags>>4)&3;d.dam=(o.flags>>6)&7;d.dvb=(o.flags>>9)&7;d.xof=(o.flags&4096)!=0;
    }
    h->synth.setPatch(msb,lsb,program,note,p);return 0;
    END_API
}
int OMA5_CALL OMA5_SetWave(OMA5_Handle h,int id,const short *pcm,unsigned frames) {
    BEGIN_API
    if(id<0 || id>127 || !pcm || !frames || frames>65536)return error(h,"Invalid waveform",OMA5_INVALID_ARGUMENT);
    h->synth.setWave(id,std::vector<short>(pcm,pcm+frames));return 0;
    END_API
}
int OMA5_CALL OMA5_SendMidi(OMA5_Handle h,unsigned status,unsigned a,unsigned b) {
    BEGIN_API
    if(status<128 || status>=240 || a>127 || b>127)return error(h,"Invalid short MIDI message",OMA5_INVALID_ARGUMENT);
    h->synth.midi(status,a,b);return 0;
    END_API
}
int OMA5_CALL OMA5_SendSysex(OMA5_Handle h,const unsigned char *data,unsigned size) {
    BEGIN_API
    if(!data || !size || size>65536)return error(h,"Invalid SysEx buffer",OMA5_INVALID_ARGUMENT);
    openma5::Event e;e.kind=openma5::Event::Exclusive;e.data.assign(data,data+size);
    unsigned before=h->synth.unsupportedSysex();h->synth.dispatch(e);
    if(h->synth.unsupportedSysex()>before)return error(h,"Unsupported SysEx command",OMA5_UNSUPPORTED);return 0;
    END_API
}
int OMA5_CALL OMA5_LoadSong(OMA5_Handle h,const char *path) {
    BEGIN_API
    if(!path)return error(h,"Null song path",OMA5_INVALID_ARGUMENT);
    openma5::Song song;openma5::loadSong(path,song);h->stop();h->song=song;h->loaded=true;return 0;
    END_API
}
int OMA5_CALL OMA5_ConvertMidi(OMA5_Handle h,const char *input,const char *output,int target,const char *bank,int lsb,int kit) {
    BEGIN_API
    if(!input || !output)return error(h,"Null conversion path",OMA5_INVALID_ARGUMENT);
    openma5::Song song=openma5::convertMidi(input,output,target,bank,lsb,kit);
    h->stop();h->song=song;h->loaded=true;return 0;
    END_API
}
int OMA5_CALL OMA5_LoadDemo(OMA5_Handle h) {BEGIN_API h->stop();h->song=openma5::makeDemo(h->synth);h->loaded=true;return 0;END_API}
int OMA5_CALL OMA5_LoadSongMemory(OMA5_Handle h,const unsigned char *data,unsigned size) {
    BEGIN_API
    if(!data || !size || size>32*1024*1024)return error(h,"Invalid song memory buffer/size",OMA5_INVALID_ARGUMENT);
    std::vector<openma5::Byte> bytes(data,data+size);openma5::Song song;
    openma5::loadSongData(bytes,song);h->stop();h->song=song;h->loaded=true;return 0;
    END_API
}
int OMA5_CALL OMA5_GetSongInfo(OMA5_Handle h,OMA5_SongInfo *info) {
    BEGIN_API
    if(!info || info->struct_size!=sizeof(*info))return error(h,"Song-info struct size mismatch",OMA5_INVALID_ARGUMENT);
    if(!h->loaded)return error(h,"No song loaded",OMA5_INVALID_STATE);
    info->event_count=unsigned(h->song.events.size());info->warning_count=unsigned(h->song.warnings.size());info->duration_seconds=h->song.playbackDuration();return 0;
    END_API
}
int OMA5_CALL OMA5_GetSongWarning(OMA5_Handle h,unsigned index,char *text,unsigned capacity) {
    BEGIN_API
    if(!text || !capacity || index>=h->song.warnings.size())return error(h,"Invalid warning index/buffer",OMA5_INVALID_ARGUMENT);
    _snprintf_s(text,capacity,_TRUNCATE,"%s",h->song.warnings[index].c_str());return 0;
    END_API
}
int OMA5_CALL OMA5_Start(OMA5_Handle h) {
    BEGIN_API
    if(!h->loaded)return error(h,"No song loaded",OMA5_INVALID_STATE);
    h->stop();h->synth.reset();h->player=new openma5::Player(h->synth,h->song);return 0;
    END_API
}
int OMA5_CALL OMA5_StartLooped(OMA5_Handle h) {
    BEGIN_API
    if(!h->loaded)return error(h,"No song loaded",OMA5_INVALID_STATE);
    h->stop();h->synth.reset();h->player=new openma5::Player(h->synth,h->song,0,true);return 0;
    END_API
}
int OMA5_CALL OMA5_Stop(OMA5_Handle h) {BEGIN_API h->stop();return 0;END_API}
int OMA5_CALL OMA5_IsPlaying(OMA5_Handle h) {BEGIN_API return h->player && !h->player->finished()?1:0;END_API}
int OMA5_CALL OMA5_Render(OMA5_Handle h,short *stereo,unsigned frames) {
    BEGIN_API
    if((!stereo && frames) || frames>65536)return error(h,"Invalid render buffer/frame count",OMA5_INVALID_ARGUMENT);
    if(h->player) {unsigned n=h->player->render(stereo,frames);if(n<frames)std::memset(stereo+n*2,0,(frames-n)*4);}
    else h->synth.render(stereo,frames);return 0;
    END_API
}
int OMA5_CALL OMA5_Render24(OMA5_Handle h,unsigned char *stereo,unsigned frames) {
    BEGIN_API
    if((!stereo && frames) || frames>65536)return error(h,"Invalid render buffer/frame count",OMA5_INVALID_ARGUMENT);
    if(h->player) {unsigned n=h->player->render24(stereo,frames);if(n<frames)std::memset(stereo+n*6,0,(frames-n)*6);}
    else h->synth.render24(stereo,frames);return 0;
    END_API
}
int OMA5_CALL OMA5_WriteWav24(OMA5_Handle h,const char *path) {
    BEGIN_API
    if(!path)return error(h,"Null WAV path",OMA5_INVALID_ARGUMENT);
    if(!h->loaded)return error(h,"No song loaded",OMA5_INVALID_STATE);
    if(GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)return error(h,"Output already exists",OMA5_ERROR);
    h->stop();h->synth.reset();openma5::writeWav(path,h->synth,h->song,24);return 0;
    END_API
}
int OMA5_CALL OMA5_WriteWav(OMA5_Handle h,const char *path) {
    BEGIN_API
    if(!path)return error(h,"Null WAV path",OMA5_INVALID_ARGUMENT);
    if(!h->loaded)return error(h,"No song loaded",OMA5_INVALID_STATE);
    if(GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)return error(h,"Output already exists",OMA5_ERROR);
    h->stop();h->synth.reset();openma5::writeWav(path,h->synth,h->song);return 0;
    END_API
}
int OMA5_CALL OMA5_GetStats(OMA5_Handle h,OMA5_Stats *stats) {
    if(!h)return OMA5_INVALID_ARGUMENT;Guard guard(h);
    if(!stats || stats->struct_size!=sizeof(*stats))return error(h,"Stats struct size mismatch",OMA5_INVALID_ARGUMENT);
    stats->missing_pcm_notes=h->synth.missingPcm();stats->unsupported_sysex=h->synth.unsupportedSysex();return 0;
}
int OMA5_CALL OMA5_GetDeviceState(OMA5_Handle h,unsigned *flags) {
    BEGIN_API
    if(!flags)return error(h,"Null device-state output",OMA5_INVALID_ARGUMENT);
    *flags=h->synth.deviceState();return 0;
    END_API
}
int OMA5_CALL OMA5_GetLastError(OMA5_Handle h,char *text,unsigned capacity) {
    if(!h)return OMA5_INVALID_ARGUMENT;Guard guard(h);
    if(!text || !capacity)return OMA5_INVALID_ARGUMENT;
    _snprintf_s(text,capacity,_TRUNCATE,"%s",h->error);return 0;
}
