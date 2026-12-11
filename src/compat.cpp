#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "openma5_c.h"
#include "openma5_compat.h"
#include <cstring>
#include <cstdio>
#include <map>
#include <algorithm>
#include <cmath>
#include <cstdarg>

int compatAudioStart(unsigned rate);
void compatAudioStop();

// Independent adapter DLL. No original Yamaha binary is loaded or forwarded to.
namespace {
struct FileSlot {
    OMA5_Handle core;
    unsigned __int64 length,position;
    unsigned repeats;
    int status,volume;
    explicit FileSlot(OMA5_Handle h) : core(h),length(0),position(0),repeats(1),status(1),volume(127) {}
    ~FileSlot() {OMA5_Destroy(core);}
private:
    FileSlot(const FileSlot &);FileSlot &operator=(const FileSlot &);
};
struct State {
    CRITICAL_SECTION lock;
    OMA5_Handle core;
    char error[512];
    std::map<int,FileSlot *> files;
    unsigned rate;
    bool initialized,created,phraseInitialized;
    void *phraseHandler;
    FILE *pullCapture;
    State() : core(NULL),rate(48000),initialized(false),created(false),phraseInitialized(false),phraseHandler(NULL),pullCapture(NULL) {InitializeCriticalSection(&lock);error[0]=0;}
    ~State() {DeleteCriticalSection(&lock);} // Explicit EmuTerminate is required.
private:
    State(const State &);State &operator=(const State &);
} state;
struct Guard {
    Guard() {EnterCriticalSection(&state.lock);}
    ~Guard() {LeaveCriticalSection(&state.lock);}
private:
    Guard(const Guard &);Guard &operator=(const Guard &);
};
void trace(const char *format,...) {
    char path[MAX_PATH];DWORD size=GetEnvironmentVariableA("OPENMA5_COMPAT_TRACE",path,MAX_PATH);if(!size || size>=MAX_PATH)return;
    FILE *log=std::fopen(path,"ab");if(!log)return;
    std::fprintf(log,"%lu ",GetTickCount());va_list args;va_start(args,format);std::vfprintf(log,format,args);va_end(args);
    std::fputc('\n',log);std::fclose(log);
}
int reject(const char *message,int code=OMA5_UNSUPPORTED) {trace("ERROR %d %s",code,message);_snprintf_s(state.error,sizeof(state.error),_TRUNCATE,"%s",message);return code;}
int forward(int result) {if(result)OMA5_GetLastError(state.core,state.error,sizeof(state.error));return result;}
void base(OMA5_Patch &p) {
    std::memset(&p,0,sizeof(p));p.struct_size=sizeof(p);p.sample_rate=16000;p.drum_key=60;
    for(int i=0;i<4;++i) {p.op[i].ar=15;p.op[i].rr=8;p.op[i].multiple=1;p.op[i].flags=1;}
}
int liveVoice(const unsigned char *d,unsigned n) {
    // Offsets recovered from YamahaMA5EMUReverse/src/voice_loader.c.
    // Expanded live messages are NOT the packed MMF setup representation.
    if(n<12)return reject("Truncated expanded voice",OMA5_INVALID_ARGUMENT);
    OMA5_Patch p;base(p);p.type=d[10];
    if(p.type==0) {
        if(n!=32 && n!=48)return reject("Expanded FM voice must be 32 or 48 bytes",OMA5_INVALID_ARGUMENT);
        p.algorithm=d[14]&7;p.drum_key=d[12];int count=p.algorithm<2?2:4;
        if(n!=unsigned(count==2?32:48))return reject("Expanded FM algorithm/length mismatch",OMA5_INVALID_ARGUMENT);
        for(int i=0;i<count;++i) {
            const unsigned char *b=d+11+i*8;OMA5_Operator &o=p.op[i];
            o.sr=((b[0]&8)?8:0)|((b[4]>>4)&7);o.rr=((b[0]&4)?8:0)|((b[5]>>4)&7);
            o.ar=((b[0]&2)?8:0)|((b[6]>>4)&7);o.dr=b[5]&15;o.sl=b[6]&15;o.tl=((b[0]&1)?32:0)|((b[7]>>2)&31);
            o.multiple=((b[8]&32)?8:0)|((b[10]>>4)&7);o.detune=b[10]&7;
            o.waveform=((b[8]&16)?16:0)|((b[11]>>3)&15);o.feedback=b[11]&7;
            o.flags=(b[4]&2?1u:0u)|(b[9]&16?2u:0u)|(b[9]&1?4u:0u);
            o.flags|=(b[4]&1?8u:0u)|((b[7]&3)<<4)|((b[9]>>5)<<6)|(((b[9]>>1)&7)<<9)|(b[4]&8?4096u:0u);
        }
        p.op[0].flags|=unsigned(((d[11]&16)>>3)|((d[14]&64)>>6))<<13;
        p.op[0].flags|=unsigned(d[13]&3)<<15;
    } else if(p.type==1) {
        if(n!=31)return reject("Expanded PCM voice must be 31 bytes",OMA5_INVALID_ARGUMENT);
        p.sample_rate=((d[12]&127)<<8)|(d[13]&127)|(d[11]&32?128:0)|(d[11]&64?32768:0);
        p.loop_start=((d[24]&127)<<8)|(d[25]&127)|(d[19]&2?128:0);
        p.loop_end=((d[26]&127)<<8)|(d[28]&127)|(d[27]&64?128:0);
        p.rom=(d[27]&32)?1:0;p.wave_id=d[29]&127;
        OMA5_Operator &o=p.op[0];o.sr=((d[11]&4)?8:0)|((d[16]>>4)&7);
        o.rr=((d[11]&2)?8:0)|((d[17]>>4)&7);o.ar=((d[11]&1)?8:0)|((d[18]>>4)&7);
        o.dr=d[17]&15;o.sl=d[18]&15;o.tl=((d[19]&64)?32:0)|((d[20]>>2)&31);
        o.flags=(d[16]&2?1u:0u)|(d[21]&16?2u:0u)|(d[21]&1?4u:0u)|(d[16]&8?4096u:0u);
        o.flags|=unsigned(((d[11]&16)?16:0)|((d[14]>>3)&15))<<17;
        if(d[14]&1)o.flags|=OMA5_PATCH_PCM_PAN_ENABLE;
    } else return reject("Unsupported expanded voice type");
    return forward(OMA5_SetPatch(state.core,d[6],d[7],d[8],d[6]==125?d[9]:255,&p));
}
}
unsigned __cdecl OMA5Compat_GetCapabilities() {return OMA5_COMPAT_LIVE_MIDI|OMA5_COMPAT_EXPANDED_FM|OMA5_COMPAT_EXPANDED_PCM|OMA5_COMPAT_PCM_DRUMS|OMA5_COMPAT_FILE_PLAYBACK|OMA5_COMPAT_WAVEOUT;}
int __cdecl MaSound_EmuInitialize(unsigned rate,unsigned user,unsigned char output) {
    trace("EmuInitialize %u %u %u",rate,user,unsigned(output));
    Guard lock;if(state.core)return reject("Already initialized",OMA5_INVALID_STATE);
    // Yamaha's ABI consumes a BYTE here. MidRadio leaves the other three
    // stack bytes unspecified; treating this as a full pointer rejects it.
    unsigned mode=output;user&=65535;
    if(user>7 || (mode!=0 && mode!=1 && mode!=0x81) || (rate!=22050 && rate!=32000 && rate!=44100 && rate!=48000))return reject("Unsupported emulator output mode/rate",OMA5_INVALID_ARGUMENT);
    int result=OMA5_Create(rate,&state.core);if(result)return reject("Core initialization failed",result);
    state.rate=rate;state.initialized=state.created=state.phraseInitialized=false;state.phraseHandler=NULL;
    if(!mode) {
        char path[MAX_PATH];DWORD n=GetEnvironmentVariableA("OPENMA5_COMPAT_CAPTURE",path,MAX_PATH);
        if(n) {
            if(n>=MAX_PATH || !(state.pullCapture=std::fopen(path,"wb"))) {
                OMA5_Destroy(state.core);state.core=NULL;return reject("Cannot open silent pull capture",-3);
            }
        }
    }
    if(mode && (result=compatAudioStart(rate))!=0) {OMA5_Destroy(state.core);state.core=NULL;return reject("Cannot start compatibility audio output",result);}
    state.error[0]=0;return 0;
}
int __cdecl MaSound_EmuTerminate() {
    compatAudioStop();Guard lock;
    for(std::map<int,FileSlot *>::iterator i=state.files.begin();i!=state.files.end();++i)delete i->second;
    state.files.clear();state.initialized=state.created=state.phraseInitialized=false;state.phraseHandler=NULL;
    if(state.pullCapture) {std::fclose(state.pullCapture);state.pullCapture=NULL;}
    OMA5_Destroy(state.core);state.core=NULL;return 0;
}
void compatMix(short *interleaved,unsigned frames) {
    Guard lock;
    if(!state.core) {std::memset(interleaved,0,frames*4);return;}
    if(OMA5_Render(state.core,interleaved,frames))std::memset(interleaved,0,frames*4);
    int mixed[1024*2];short buffer[1024*2];
    for(unsigned offset=0;offset<frames;offset+=1024) {
        unsigned count=std::min(1024u,frames-offset);
        for(unsigned j=0;j<count*2;++j)mixed[j]=interleaved[offset*2+j];
        for(std::map<int,FileSlot *>::iterator i=state.files.begin();i!=state.files.end();++i) {
            FileSlot &slot=*i->second;if(slot.status!=4 || !slot.length)continue;
            unsigned done=0;
            while(done<count && slot.status==4) {
                unsigned n=unsigned(std::min<unsigned __int64>(count-done,slot.length-slot.position));
                if(OMA5_Render(slot.core,buffer,n)) {slot.status=3;break;}
                double gain=slot.volume/127.0;
                for(unsigned j=0;j<n*2;++j)mixed[done*2+j]+=int(buffer[j]*gain);
                done+=n;slot.position+=n;
                if(slot.position==slot.length) {
                    if(slot.repeats==1) {slot.status=3;OMA5_Stop(slot.core);}
                    else {if(slot.repeats>1)--slot.repeats;slot.position=0;}
                }
            }
        }
        for(unsigned j=0;j<count*2;++j)interleaved[offset*2+j]=short(std::max(-32768,std::min(32767,mixed[j])));
    }
}
void __cdecl MaSound_Generate(short *left,short *right,unsigned frames) {
    Guard lock;
    if(!left || !right || frames>65536) {reject("Invalid planar render buffer/count",OMA5_INVALID_ARGUMENT);return;}
    short interleaved[1024*2];unsigned done=0;
    while(done<frames) {
        unsigned n=frames-done;if(n>1024)n=1024;
        if(!state.core) {std::memset(left+done,0,(frames-done)*2);std::memset(right+done,0,(frames-done)*2);reject("Generate requires initialized core",OMA5_INVALID_STATE);return;}
        compatMix(interleaved,n);
        if(state.pullCapture) {
            std::fwrite(interleaved,4,n,state.pullCapture);std::fflush(state.pullCapture);
            std::memset(interleaved,0,n*4);
        }
        for(unsigned i=0;i<n;++i) {left[done+i]=interleaved[i*2];right[done+i]=interleaved[i*2+1];}done+=n;
    }
}
int __cdecl MaSound_DeviceControl(int command,int a,int b,int c) {
    trace("DeviceControl %d %d %d %d",command,a,b,c);
    command&=255;a&=255;b&=255;c&=255;
    Guard lock;if(!state.core)return reject("Not initialized",OMA5_INVALID_STATE);
    if(command==11 && !a && !b && !c)return 0x12000; // MA5 compatibility RAM profile
    if(command==20 && !a && !b && !c)return 2;
    if(command==13 && !a && !b && !c) {
        OMA5_Reset(state.core);
        for(std::map<int,FileSlot *>::iterator i=state.files.begin();i!=state.files.end();++i) {
            OMA5_Stop(i->second->core);i->second->status=1;i->second->position=0;
        }
        return 0;
    }
    // Accept only the recovered live-MIDI mode configuration. Other commands
    // must fail, rather than report success for unimplemented device behavior.
    if(!b && !c && (((command==5 || command==8) && a==2) || ((command==6 || command==9) && !a))) {
        // The recovered live configuration allocates 16 FM and 16 PCM slots.
        return forward(OMA5_SetVoiceLimits(state.core,16,16));
    }
    return reject("DeviceControl command is not implemented");
}
int __cdecl SetMidiMsg(const unsigned char *d,unsigned n) {
    Guard lock;if(!state.core)return reject("Not initialized",OMA5_INVALID_STATE);
    if(!d || !n || n>65536)return reject("Invalid MIDI buffer",OMA5_INVALID_ARGUMENT);
    if(d[0]<240) {
        unsigned expected=(d[0]&240)==192 || (d[0]&240)==208?2:3;
        if(d[0]<128 || n!=expected)return reject("Invalid short MIDI message length",OMA5_INVALID_ARGUMENT);
        return forward(OMA5_SendMidi(state.core,d[0],d[1],n==3?d[2]:0));
    }
    if(n<2 || d[0]!=240 || d[n-1]!=247)return reject("Expected complete SysEx",OMA5_INVALID_ARGUMENT);
    if((n==6 && d[1]==0x7e && d[2]==0x7f && d[3]==9 && d[4]>=1 && d[4]<=3) ||
       (n==8 && d[1]==0x7f && d[2]==0x7f && d[3]==4 && d[4]==1))
        return forward(OMA5_SendSysex(state.core,d+1,n-1));
    if(n>=7 && d[1]==0x43 && d[2]==0x79 && (d[3]==6 || d[3]==7) && d[4]==127) {
        if(d[5]==127 && n==7)return forward(OMA5_SendSysex(state.core,d+1,n-1));
        if(d[5]==0 && n==8)return forward(OMA5_SendSysex(state.core,d+1,n-1));
        if(d[5]==1 && d[3]==7)return liveVoice(d,n);
    }
    if(d[1]==0x43 && n>=7 && (d[2]==2 || d[2]==3 || d[2]==4))return forward(OMA5_SendSysex(state.core,d+1,n-1));
    return reject("SysEx not supported by the live-MIDI compatibility subset");
}
int __cdecl OMA5Compat_GetLastError(char *text,unsigned capacity) {
    Guard lock;if(!text || !capacity)return OMA5_INVALID_ARGUMENT;_snprintf_s(text,capacity,_TRUNCATE,"%s",state.error);return 0;
}
#include "compat_files.inc"
#include "compat_phrase.inc"
