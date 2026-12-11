#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <mmsystem.h>
#include "openma5_c.h"
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <cstring>
#include <cwchar>
#include <stdexcept>
#include <memory>
#include <algorithm>
#include <string>
#include <vector>

static volatile LONG stopped=0;
static void api(OMA5_Handle h,int result) {
    if(!result)return;char text[512]={0};OMA5_GetLastError(h,text,sizeof(text));
    throw std::runtime_error(text[0]?text:"OpenMA5 API error");
}
struct Core {
    OMA5_Handle handle;
    explicit Core(unsigned rate) : handle(NULL) {if(OMA5_Create(rate,&handle))throw std::runtime_error("Cannot create OpenMA5 core");}
    ~Core() {OMA5_Destroy(handle);}
private:
    Core(const Core &);Core &operator=(const Core &);
};
static BOOL WINAPI interrupt(DWORD event) {
    if(event==CTRL_C_EVENT || event==CTRL_BREAK_EVENT || event==CTRL_CLOSE_EVENT) {InterlockedExchange(&stopped,1);return TRUE;}return FALSE;
}
static void check(MMRESULT result,const char *message) {if(result!=MMSYSERR_NOERROR)throw std::runtime_error(message);}
// Presentation belongs to this host, never the synthesis DLL.
class DeviceDisplay {
    HANDLE console_;
    unsigned previous_;
    bool shown_;
    void write(const wchar_t *text) {
        DWORD mode=0,written=0;
        if(console_!=INVALID_HANDLE_VALUE && GetConsoleMode(console_,&mode))WriteConsoleW(console_,text,DWORD(std::wcslen(text)),&written,NULL);
        else {
            char utf8[128];int count=WideCharToMultiByte(CP_UTF8,0,text,-1,utf8,sizeof(utf8),NULL,NULL);
            if(count>1) {std::fwrite(utf8,1,count-1,stdout);std::fflush(stdout);}
        }
    }
public:
    DeviceDisplay() : console_(GetStdHandle(STD_OUTPUT_HANDLE)),previous_(0),shown_(false) {}
    void update(unsigned flags) {
        if(shown_ && flags==previous_)return;
        wchar_t text[]=L"\rLED: \x25a1  Vibro: \x25a1";
        text[6]=(flags&OMA5_DEVICE_LED)?0x25a0:0x25a1;
        text[16]=(flags&OMA5_DEVICE_VIBRO)?0x25a0:0x25a1;
        write(text);previous_=flags;shown_=true;
    }
    void finish() {update(0);write(L"\n");}
};
class Output {
    HWAVEOUT device_;
    WAVEHDR headers_[8];
    short buffers_[8][1440];
    unsigned prepared_;
    unsigned align_;
    DeviceDisplay *display_;
    unsigned deviceStates_[8];
    bool pending_[8];
public:
    Output(unsigned fs,DeviceDisplay *display=NULL,unsigned bits=16) : device_(NULL),prepared_(0),align_(bits/4),display_(display) {
        std::memset(headers_,0,sizeof(headers_));
        std::memset(pending_,0,sizeof(pending_));
        WAVEFORMATEX fmt;std::memset(&fmt,0,sizeof(fmt));fmt.wFormatTag=WAVE_FORMAT_PCM;fmt.nChannels=2;
        fmt.nSamplesPerSec=fs;fmt.wBitsPerSample=WORD(bits);fmt.nBlockAlign=WORD(align_);fmt.nAvgBytesPerSec=fs*align_;
        check(waveOutOpen(&device_,WAVE_MAPPER,&fmt,0,0,CALLBACK_NULL),"Cannot open stereo waveOut output");
        for(unsigned i=0;i<8;++i) {
            headers_[i].lpData=reinterpret_cast<LPSTR>(buffers_[i]);headers_[i].dwBufferLength=sizeof(buffers_[i]);
            MMRESULT result=waveOutPrepareHeader(device_,&headers_[i],sizeof(WAVEHDR));
            if(result) {close();throw std::runtime_error("Cannot prepare audio buffers");}++prepared_;
        }
    }
    void close() {
        if(device_) {waveOutReset(device_);for(unsigned i=0;i<prepared_;++i)waveOutUnprepareHeader(device_,&headers_[i],sizeof(WAVEHDR));waveOutClose(device_);device_=NULL;}
    }
    ~Output() {close();}
    short *acquire(unsigned slot) {
        while((headers_[slot].dwFlags&WHDR_INQUEUE) && !stopped)Sleep(1);
        // Show state when the matching audio block finishes, not when it is
        // rendered up to eight buffers ahead of the speaker.
        if(!stopped && pending_[slot]) {if(display_)display_->update(deviceStates_[slot]);pending_[slot]=false;}
        return buffers_[slot];
    }
    void submit(unsigned slot,unsigned frames,unsigned deviceState=0) {
        headers_[slot].dwBufferLength=frames*align_;
        check(waveOutWrite(device_,&headers_[slot],sizeof(WAVEHDR)),"Cannot queue audio buffer");
        deviceStates_[slot]=deviceState;pending_[slot]=true;
    }
    void drain(unsigned first) {for(unsigned i=0;i<8 && !stopped;++i)acquire((first+i)%8);}
private:
    Output(const Output &);Output &operator=(const Output &);
};
struct MidiInput {
    OMA5_Handle synth;
    HMIDIIN handle;
    explicit MidiInput(OMA5_Handle s) : synth(s),handle(NULL) {}
    ~MidiInput() {if(handle) {midiInStop(handle);midiInReset(handle);midiInClose(handle);}}
    static void CALLBACK callback(HMIDIIN,UINT msg,DWORD_PTR instance,DWORD_PTR packed,DWORD_PTR) {
        if(msg!=MIM_DATA)return;MidiInput *input=reinterpret_cast<MidiInput *>(instance);
        OMA5_SendMidi(input->synth,unsigned(packed&255),unsigned((packed>>8)&127),unsigned((packed>>16)&127));
    }
    void open(unsigned id) {
        check(midiInOpen(&handle,id,reinterpret_cast<DWORD_PTR>(&callback),reinterpret_cast<DWORD_PTR>(this),CALLBACK_FUNCTION),"Cannot open MIDI input");
        check(midiInStart(handle),"Cannot start MIDI input");
    }
private:
    MidiInput(const MidiInput &);MidiInput &operator=(const MidiInput &);
};
static void renderOutput(OMA5_Handle h,short *pcm,unsigned frames,unsigned bits) {
    api(h,bits==24?OMA5_Render24(h,reinterpret_cast<unsigned char *>(pcm),frames):OMA5_Render(h,pcm,frames));
}
static void play(OMA5_Handle h,unsigned rate,double duration,bool loop,unsigned bits) {
    const unsigned __int64 length=static_cast<unsigned __int64>(std::ceil(duration*rate));
    if(!length)return;
    unsigned __int64 remaining=length;
    DeviceDisplay display;Output output(rate,&display,bits);api(h,loop?OMA5_StartLooped(h):OMA5_Start(h));unsigned slot=0;
    std::puts("Playing. Ctrl+C stops.");
    display.update(0);
    while(!stopped) {
        if(!loop && !remaining)break;
        short *pcm=output.acquire(slot);if(stopped)break;
        unsigned count=loop?480:static_cast<unsigned>(std::min<unsigned __int64>(480,remaining));
        renderOutput(h,pcm,count,bits);if(!loop)remaining-=count;
        unsigned state=0;api(h,OMA5_GetDeviceState(h,&state));
        output.submit(slot,count,state);slot=(slot+1)%8;
    }
    output.drain(slot);api(h,OMA5_Stop(h));display.finish();
}
static void live(OMA5_Handle h,unsigned rate,unsigned id,unsigned bits) {
    Output output(rate,NULL,bits);MidiInput input(h);input.open(id);unsigned slot=0;
    std::puts("Live MIDI input active. Ctrl+C stops. Short MIDI messages only; no live SysEx.");
    while(!stopped) {
        short *pcm=output.acquire(slot);if(stopped)break;
        renderOutput(h,pcm,480,bits);
        output.submit(slot,480);slot=(slot+1)%8;
    }
}
static void usage() {
    std::puts("  openma5 --demo output.wav\n"
        "  openma5 --render song.mmf output.wav [--bank voices.vm5]\n"
        "  openma5 --render song.mid output.wav [--bank voices.vm3]\n"
        "  openma5 --convert song.mid output.mmf [--target ma3|ma5] [--bank voices.vm3|vm5]\n"
        "          [--bank-lsb 0..127] [--drum-kit 0..127] (auto-select user slots by default)\n"
        "  openma5 --play song.mmf [-nl] [--bank voices.vm5]\n"
        "  openma5 --inspect song.mmf\n"
        "  openma5 --list-midi\n"
        "  openma5 --midi-in ID [--bank voices.vm5]\n"
        "Playback loops by default with overlapping release tails; -nl plays once.\n"
        "Optional: --rate 48000 (8000..192000), --bits 16|24, --voices 16|32 (bank + FM cap), --pcm-voices 6|7|8|16|32 (default 16).");
}
int main(int argc,char **argv) {
    try {
        std::puts("OpenMA5 demo tool");
        std::vector<std::string> args;std::string bank;unsigned rate=48000,bits=16,voices=0,pcmVoices=16;bool loop=true,targetSet=false;int target=5,bankLsb=-1,drumKit=-1;
        for(int i=1;i<argc;++i) {
            if(!std::strcmp(argv[i],"-nl"))loop=false;
            else if(!std::strcmp(argv[i],"--voices")) {
                if(++i>=argc || (std::strcmp(argv[i],"16") && std::strcmp(argv[i],"32")))throw std::runtime_error("--voices must be 16 or 32");voices=unsigned(std::atoi(argv[i]));
            }
            else if(!std::strcmp(argv[i],"--pcm-voices")) {
                if(++i>=argc || (std::strcmp(argv[i],"6") && std::strcmp(argv[i],"7") && std::strcmp(argv[i],"8") && std::strcmp(argv[i],"16") && std::strcmp(argv[i],"32")))throw std::runtime_error("--pcm-voices must be 6, 7, 8, 16 or 32");pcmVoices=unsigned(std::atoi(argv[i]));
            }
            else if(!std::strcmp(argv[i],"--bits")) {
                if(++i>=argc || (std::strcmp(argv[i],"16") && std::strcmp(argv[i],"24")))throw std::runtime_error("--bits must be 16 or 24");bits=unsigned(std::atoi(argv[i]));
            }
            else if(!std::strcmp(argv[i],"--bank")) {if(++i>=argc)throw std::runtime_error("--bank needs a path");bank=argv[i];}
            else if(!std::strcmp(argv[i],"--target")) {
                if(++i>=argc || (std::strcmp(argv[i],"ma3") && std::strcmp(argv[i],"ma5")))throw std::runtime_error("--target must be ma3 or ma5");
                target=argv[i][2]-'0';targetSet=true;
            }
            else if(!std::strcmp(argv[i],"--bank-lsb") || !std::strcmp(argv[i],"--drum-kit")) {
                bool drum=!std::strcmp(argv[i],"--drum-kit");if(++i>=argc)throw std::runtime_error("Bank selector needs 0..127");
                char *end=NULL;long n=std::strtol(argv[i],&end,10);if(!*argv[i] || *end || n<0 || n>127)throw std::runtime_error("Bank selector must be 0..127");
                if(drum)drumKit=int(n);else bankLsb=int(n);
            }
            else if(!std::strcmp(argv[i],"--rate")) {
                if(++i>=argc)throw std::runtime_error("--rate needs a number");char *end=NULL;unsigned long n=std::strtoul(argv[i],&end,10);
                if(!*argv[i] || *end || n<8000 || n>192000)throw std::runtime_error("Invalid --rate");rate=unsigned(n);
            } else args.push_back(argv[i]);
        }
        if(args.empty() || args[0]=="--help") {usage();return 0;}
        if(args[0]!="--convert" && (targetSet || bankLsb>=0 || drumKit>=0))throw std::runtime_error("--target, --bank-lsb and --drum-kit require --convert");
        if(args[0]=="--list-midi" && args.size()==1) {
            unsigned n=midiInGetNumDevs();for(unsigned i=0;i<n;++i) {MIDIINCAPSA caps;if(!midiInGetDevCapsA(i,&caps,sizeof(caps)))std::printf("%u: %s\n",i,caps.szPname);}
            if(!n)std::puts("No MIDI input devices.");return 0;
        }
        Core core(rate);OMA5_Handle h=core.handle;
        if(args[0]=="--convert") {
            if(args.size()!=3) {usage();return 2;}
            api(h,OMA5_ConvertMidi(h,args[1].c_str(),args[2].c_str(),target,bank.empty()?NULL:bank.c_str(),bankLsb,drumKit));
            OMA5_SongInfo info={0};info.struct_size=sizeof(info);api(h,OMA5_GetSongInfo(h,&info));
            std::printf("Wrote %s (MA%d, %.3f seconds)\n",args[2].c_str(),target,info.duration_seconds);
            for(unsigned w=0;w<info.warning_count;++w) {char text[512];api(h,OMA5_GetSongWarning(h,w,text,sizeof(text)));std::printf("Note: %s\n",text);}
            return 0;
        }
        api(h,OMA5_SetVoiceLimits(h,voices?voices:32,pcmVoices));if(voices)api(h,OMA5_SetBuiltinBank(h,voices));if(!bank.empty()) {api(h,OMA5_LoadBank(h,bank.c_str()));std::puts("Loaded voice bank.");}
        SetConsoleCtrlHandler(interrupt,TRUE);
        if(args[0]=="--midi-in" && args.size()==2) {
            char *end=NULL;unsigned long id=std::strtoul(args[1].c_str(),&end,10);
            if(args[1].empty() || *end || id>=midiInGetNumDevs())throw std::runtime_error("Invalid MIDI input ID; use --list-midi");live(h,rate,unsigned(id),bits);return 0;
        }
        if(args[0]=="--demo" && args.size()==2)api(h,OMA5_LoadDemo(h));
        else if((args[0]=="--render" && args.size()==3) || ((args[0]=="--play" || args[0]=="--inspect") && args.size()==2))api(h,OMA5_LoadSong(h,args[1].c_str()));
        else {usage();return 2;}
        OMA5_SongInfo info={0};info.struct_size=sizeof(info);api(h,OMA5_GetSongInfo(h,&info));
        std::printf("%u events, %.3f seconds, %u Hz stereo\n",info.event_count,info.duration_seconds,rate);
        if(args[0]=="--inspect")return 0;
        if(args[0]=="--play")play(h,rate,info.duration_seconds,loop,bits);
        else {
            const std::string &path=args[0]=="--demo"?args[1]:args[2];
            DWORD attr=GetFileAttributesA(path.c_str());if(attr!=INVALID_FILE_ATTRIBUTES)throw std::runtime_error("Output already exists; choose another path");
            api(h,bits==24?OMA5_WriteWav24(h,path.c_str()):OMA5_WriteWav(h,path.c_str()));std::printf("Wrote %s\n",path.c_str());
        }
        return 0;
    } catch(const std::exception &e) {std::fprintf(stderr,"OpenMA5: %s\n",e.what());return 1;}
}
