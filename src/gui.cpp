// Small, Unicode Win32 host. VS2010 / C++03; audio and seeking never block UI.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define _WIN32_WINNT 0x0501
#include <windows.h>
#include <commctrl.h>
#include <commdlg.h>
#include <shellapi.h>
#include <mmsystem.h>
#include <objbase.h>
#include "openma5_c.h"
#include <string>
#include <vector>
#include <deque>
#include <algorithm>
#include <stdexcept>
#include <cmath>
#include <cstdio>

#pragma comment(linker,"/manifestdependency:\"type='win32' name='Microsoft.Windows.Common-Controls' version='6.0.0.0' processorArchitecture='x86' publicKeyToken='6595b64144ccf1df' language='*'\"")

enum { ID_OPEN=101,ID_PLAY,ID_STOP,ID_SEEK,ID_FILE,ID_TIME,ID_STATUS,ID_LED,ID_VIBRO,
       ID_EXIT=201,ID_BANK,ID_CLEAR_BANK,ID_LOOP,ID_SHAKE,ID_FM16,ID_FM32,ID_PCM8,ID_PCM16,ID_ABOUT,ID_RENDER };
enum Action { Load,Toggle,Stop,Seek,Loop,Limits,Bank,Quit,Render };
struct Command {
    Action action;std::wstring path;double value;unsigned fm,pcm;
    explicit Command(Action a,double n=0) : action(a),value(n),fm(32),pcm(16) {}
};
struct Snapshot {
    bool loaded,playing,paused,busy;unsigned devices;double position,duration;
    std::wstring path,bank,status,error;
    Snapshot() : loaded(false),playing(false),paused(false),busy(false),devices(0),position(0),duration(0),status(L"Open an MMF or MIDI file to begin.") {}
};
class Worker {
    CRITICAL_SECTION lock_;HANDLE wake_,thread_;std::deque<Command> commands_;Snapshot state_;
    enum { Rate=48000,Frames=480,Slots=4 };
    struct Block {WAVEHDR header;short pcm[Frames*2];unsigned flags;unsigned __int64 start;};
    Block blocks_[Slots];HWAVEOUT output_;HANDLE audioEvent_;OMA5_Handle core_;
    bool running_,paused_,loop_,loaded_,ending_,quit_;unsigned fm_,pcm_,prepared_;
    unsigned __int64 queued_;double offset_,duration_;unsigned lastClock_;unsigned __int64 clockWrap_;
    std::wstring path_,bank_;
    std::vector<unsigned char> songBytes_;
    static DWORD WINAPI entry(void *p) {static_cast<Worker *>(p)->run();return 0;}
    static std::string narrow(const std::wstring &path) {
        BOOL lossy=FALSE;int n=WideCharToMultiByte(CP_ACP,WC_NO_BEST_FIT_CHARS,path.c_str(),-1,NULL,0,NULL,&lossy);
        std::vector<char> bytes(n?n:1);if(n)WideCharToMultiByte(CP_ACP,WC_NO_BEST_FIT_CHARS,path.c_str(),-1,&bytes[0],n,NULL,&lossy);
        if(!n || lossy)throw std::runtime_error("The voice-bank path must be representable in the Windows system code page.");
        return &bytes[0];
    }
    static std::vector<unsigned char> read(const std::wstring &path) {
        HANDLE f=CreateFileW(path.c_str(),GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
        if(f==INVALID_HANDLE_VALUE)throw std::runtime_error("Cannot open the selected file.");
        DWORD high=0,n=GetFileSize(f,&high),got=0;
        if(high || n==INVALID_FILE_SIZE || !n || n>32*1024*1024) {CloseHandle(f);throw std::runtime_error("Song must be between 1 byte and 32 MiB.");}
        std::vector<unsigned char> bytes(n);BOOL ok=ReadFile(f,&bytes[0],n,&got,NULL);CloseHandle(f);
        if(!ok || got!=n)throw std::runtime_error("Cannot read the complete song.");return bytes;
    }
    static void api(OMA5_Handle h,int rc) {
        if(!rc)return;char message[512]={0};OMA5_GetLastError(h,message,sizeof(message));
        throw std::runtime_error(message[0]?message:"OpenMA5 operation failed.");
    }
    void audioCheck(MMRESULT result) {if(result!=MMSYSERR_NOERROR)throw std::runtime_error("Cannot open or operate the Windows audio output.");}
    void openAudio() {
        if(output_)return;
        WAVEFORMATEX fmt={0};fmt.wFormatTag=WAVE_FORMAT_PCM;fmt.nChannels=2;fmt.nSamplesPerSec=Rate;
        fmt.wBitsPerSample=16;fmt.nBlockAlign=4;fmt.nAvgBytesPerSec=Rate*4;
        audioCheck(waveOutOpen(&output_,WAVE_MAPPER,&fmt,reinterpret_cast<DWORD_PTR>(audioEvent_),0,CALLBACK_EVENT));
        for(unsigned i=0;i<Slots;++i) {
            Block &b=blocks_[i];ZeroMemory(&b.header,sizeof(b.header));b.header.lpData=reinterpret_cast<LPSTR>(b.pcm);
            b.header.dwBufferLength=sizeof(b.pcm);audioCheck(waveOutPrepareHeader(output_,&b.header,sizeof(b.header)));++prepared_;
        }
    }
    void resetAudio() {
        if(output_)waveOutReset(output_);queued_=0;lastClock_=0;clockWrap_=0;ending_=false;
        for(unsigned i=0;i<Slots;++i) {blocks_[i].flags=0;blocks_[i].start=0;}
    }
    void closeAudio() {
        if(output_) {waveOutReset(output_);for(unsigned i=0;i<prepared_;++i)waveOutUnprepareHeader(output_,&blocks_[i].header,sizeof(WAVEHDR));waveOutClose(output_);}
        output_=NULL;prepared_=0;
    }
    unsigned __int64 played() {
        if(!output_)return 0;MMTIME clock={0};clock.wType=TIME_SAMPLES;
        if(waveOutGetPosition(output_,&clock,sizeof(clock))!=MMSYSERR_NOERROR)return lastClock_+clockWrap_;
        unsigned value=clock.wType==TIME_SAMPLES?clock.u.sample:(clock.wType==TIME_BYTES?clock.u.cb/4:clock.u.ms*(Rate/1000));
        if(value<lastClock_)clockWrap_+=(static_cast<unsigned __int64>(1)<<32);lastClock_=value;return clockWrap_+value;
    }
    double position() {
        double value=offset_+double(played())/Rate;
        if(loop_ && duration_>0)value=std::fmod(value,duration_);
        return std::min(duration_,std::max(0.0,value));
    }
    void publish(const wchar_t *status=NULL) {
        Snapshot next;next.loaded=loaded_;next.playing=running_;next.paused=paused_;next.duration=duration_;
        next.position=position();next.path=path_;next.bank=bank_;
        if(running_) {
            unsigned __int64 head=played();
            for(unsigned i=0;i<Slots;++i)if(head>=blocks_[i].start && head<blocks_[i].start+Frames && blocks_[i].start<queued_) {next.devices=blocks_[i].flags;break;}
        }
        EnterCriticalSection(&lock_);next.busy=state_.busy;next.error=state_.error;
        next.status=status?status:state_.status;state_=next;LeaveCriticalSection(&lock_);
    }
    void busy(bool value,const wchar_t *text) {
        EnterCriticalSection(&lock_);state_.busy=value;state_.devices=0;state_.status=text;LeaveCriticalSection(&lock_);
    }
    bool pending() {EnterCriticalSection(&lock_);bool result=!commands_.empty();LeaveCriticalSection(&lock_);return result;}
    void stop() {running_=paused_=false;resetAudio();if(core_)api(core_,OMA5_Stop(core_));offset_=0;publish(loaded_?L"Stopped":L"Open an MMF or MIDI file to begin.");}
    void load(const std::wstring &path) {
        busy(true,L"Loading...");OMA5_Handle candidate=NULL;
        try {
            std::vector<unsigned char> bytes=read(path);
            if(OMA5_Create(Rate,&candidate))throw std::runtime_error("Cannot create the OpenMA5 core.");
            api(candidate,OMA5_SetBuiltinBank(candidate,fm_));api(candidate,OMA5_SetVoiceLimits(candidate,fm_,pcm_));
            if(!bank_.empty())api(candidate,OMA5_LoadBank(candidate,narrow(bank_).c_str()));
            api(candidate,OMA5_LoadSongMemory(candidate,&bytes[0],unsigned(bytes.size())));
            OMA5_SongInfo info={0};info.struct_size=sizeof(info);api(candidate,OMA5_GetSongInfo(candidate,&info));
            stop();OMA5_Destroy(core_);core_=candidate;candidate=NULL;path_=path;duration_=info.duration_seconds;loaded_=true;songBytes_.swap(bytes);
            busy(false,L"Ready");publish(L"Ready");
        } catch(...) {OMA5_Destroy(candidate);busy(false,L"Could not open file");throw;}
    }
    bool seek(double target,bool resume,bool leavePaused) {
        if(!loaded_)return false;
        running_=paused_=false;resetAudio();offset_=0;busy(true,L"Seeking...");
        api(core_,loop_?OMA5_StartLooped(core_):OMA5_Start(core_));
        target=std::min(duration_,std::max(0.0,target));unsigned __int64 count=static_cast<unsigned __int64>(std::floor(target*Rate+.5));
        short scratch[4096*2];unsigned __int64 done=0;
        while(done<count) {
            if(pending()) {
                // Keep transport intent for the newer seek; canceling a drag
                // target must not silently turn Playing/Paused into Stopped.
                running_=resume;paused_=leavePaused;
                busy(false,L"Seeking...");offset_=double(done)/Rate;publish();return false;
            }
            unsigned n=unsigned(std::min<unsigned __int64>(4096,count-done));api(core_,OMA5_Render(core_,scratch,n));done+=n;
            EnterCriticalSection(&lock_);state_.position=double(done)/Rate;LeaveCriticalSection(&lock_);
        }
        offset_=target;
        if(resume || leavePaused) {openAudio();audioCheck(waveOutRestart(output_));if(leavePaused)audioCheck(waveOutPause(output_));}
        running_=resume;paused_=leavePaused;busy(false,resume?L"Playing":(leavePaused?L"Paused":L"Ready"));publish();return true;
    }
    static void wavNumber(unsigned char *p,unsigned value,unsigned count=4) {
        for(unsigned i=0;i<count;++i) {p[i]=static_cast<unsigned char>(value&255);value>>=8;}
    }
    static void write(HANDLE file,const void *data,DWORD size) {
        DWORD written=0;if(!WriteFile(file,data,size,&written,NULL) || written!=size)throw std::runtime_error("Cannot write WAV output.");
    }
    void render(const std::wstring &destination) {
        if(!loaded_)return;
        bool resume=running_;if(resume)audioCheck(waveOutPause(output_));
        running_=false;busy(true,L"Rendering WAV...");publish();
        OMA5_Handle renderer=NULL;HANDLE file=INVALID_HANDLE_VALUE;bool created=false,cancelled=false;
        try {
            double frames=std::ceil((duration_+2.0)*Rate);
            if(frames>(4294967295.0-36)/4)throw std::runtime_error("Song is too long for a standard RIFF WAV file.");
            unsigned total=static_cast<unsigned>(frames),done=0;
            api(NULL,OMA5_Create(Rate,&renderer));
            api(renderer,OMA5_SetBuiltinBank(renderer,fm_));api(renderer,OMA5_SetVoiceLimits(renderer,fm_,pcm_));
            if(!bank_.empty())api(renderer,OMA5_LoadBank(renderer,narrow(bank_).c_str()));
            api(renderer,OMA5_LoadSongMemory(renderer,&songBytes_[0],unsigned(songBytes_.size())));
            api(renderer,OMA5_Start(renderer));
            file=CreateFileW(destination.c_str(),GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
            if(file==INVALID_HANDLE_VALUE)throw std::runtime_error("Cannot create WAV output. Choose a new filename; existing files are not overwritten.");
            created=true;
            unsigned char header[44]={'R','I','F','F',0,0,0,0,'W','A','V','E','f','m','t',' '};
            wavNumber(header+4,total*4+36);wavNumber(header+16,16);wavNumber(header+20,1,2);wavNumber(header+22,2,2);
            wavNumber(header+24,Rate);wavNumber(header+28,Rate*4);wavNumber(header+32,4,2);wavNumber(header+34,16,2);
            header[36]='d';header[37]='a';header[38]='t';header[39]='a';wavNumber(header+40,total*4);write(file,header,sizeof(header));
            short samples[4096*2];unsigned lastPercent=101;
            while(done<total) {
                if(pending()) {cancelled=true;break;}
                unsigned n=std::min(4096u,total-done);api(renderer,OMA5_Render(renderer,samples,n));write(file,samples,n*4);done+=n;
                unsigned percent=unsigned(double(done)*100/total);
                if(percent!=lastPercent) {wchar_t text[64];swprintf_s(text,L"Rendering WAV... %u%%",percent);busy(true,text);lastPercent=percent;}
            }
            BOOL closed=CloseHandle(file);file=INVALID_HANDLE_VALUE;
            if(!closed)throw std::runtime_error("Cannot close WAV output.");
            if(cancelled) {DeleteFileW(destination.c_str());created=false;}
            OMA5_Destroy(renderer);renderer=NULL;
            if(resume)audioCheck(waveOutRestart(output_));running_=resume;
            busy(false,cancelled?L"Render cancelled":L"WAV saved");publish();
        } catch(const std::exception &e) {
            if(file!=INVALID_HANDLE_VALUE)CloseHandle(file);
            if(created)DeleteFileW(destination.c_str());OMA5_Destroy(renderer);
            if(resume)waveOutRestart(output_);running_=resume;
            busy(false,L"Could not render WAV");publish();error(e.what());
        }
    }
    void command(const Command &c) {
        if(c.action==Quit) {quit_=true;return;}
        if(c.action==Load) {load(c.path);seek(0,true,false);return;}
        if(c.action==Render) {render(c.path);return;}
        if(c.action==Stop) {stop();return;}
        if(c.action==Toggle && loaded_) {
            if(running_) {audioCheck(waveOutPause(output_));running_=false;paused_=true;publish(L"Paused");}
            else if(paused_) {audioCheck(waveOutRestart(output_));paused_=false;running_=true;publish(L"Playing");}
            else seek(offset_>=duration_?0:offset_,true,false);
        }
        if(c.action==Seek && loaded_)seek(c.value,running_,paused_);
        if(c.action==Loop) {double at=position();bool play=running_,pause=paused_;loop_=c.value!=0;if(loaded_)seek(at,play,pause);}
        if(c.action==Limits) {
            fm_=c.fm;pcm_=c.pcm;
            if(core_) {api(core_,OMA5_SetBuiltinBank(core_,fm_));api(core_,OMA5_SetVoiceLimits(core_,fm_,pcm_));}
        }
        if(c.action==Bank) {
            std::wstring previous=bank_;bank_=c.path;
            try {if(loaded_)load(path_);else if(!bank_.empty()) {
                OMA5_Handle test=NULL;if(OMA5_Create(Rate,&test))throw std::runtime_error("Cannot create the OpenMA5 core.");
                try {api(test,OMA5_LoadBank(test,narrow(bank_).c_str()));}catch(...) {OMA5_Destroy(test);throw;}OMA5_Destroy(test);
            }}catch(...) {bank_=previous;throw;}
            publish(bank_.empty()?L"Using built-in banks":L"Voice bank loaded");
        }
    }
    void pump() {
        if(!running_)return;
        for(unsigned i=0;i<Slots && !ending_;++i) {
            Block &b=blocks_[i];if(b.header.dwFlags&WHDR_INQUEUE)continue;
            api(core_,OMA5_Render(core_,b.pcm,Frames));api(core_,OMA5_GetDeviceState(core_,&b.flags));
            b.start=queued_;queued_+=Frames;b.header.dwBufferLength=sizeof(b.pcm);
            audioCheck(waveOutWrite(output_,&b.header,sizeof(b.header)));
            int active=OMA5_IsPlaying(core_);if(active<0)api(core_,active);if(!active)ending_=true;
        }
        if(ending_) {
            bool queued=false;for(unsigned i=0;i<Slots;++i)if(blocks_[i].header.dwFlags&WHDR_INQUEUE)queued=true;
            if(!queued) {running_=false;resetAudio();offset_=duration_;publish(L"Finished");return;}
        }
        publish();
    }
    void error(const char *text) {
        int n=MultiByteToWideChar(CP_ACP,0,text,-1,NULL,0);std::vector<wchar_t> message(n?n:1);
        if(n)MultiByteToWideChar(CP_ACP,0,text,-1,&message[0],n);
        EnterCriticalSection(&lock_);state_.error=n?&message[0]:L"Playback failed.";state_.busy=false;LeaveCriticalSection(&lock_);
    }
    void fail(const char *text) {
        running_=paused_=false;resetAudio();if(core_)OMA5_Stop(core_);
        error(text);publish(L"Stopped - see error message");
    }
    void run() {
        while(!quit_) {
            try {
                Command next(Stop);bool have=false;
                EnterCriticalSection(&lock_);if(!commands_.empty()) {next=commands_.front();commands_.pop_front();have=true;}LeaveCriticalSection(&lock_);
                if(have)command(next);if(quit_)break;if(!pending())pump();
            } catch(const std::exception &e) {fail(e.what());}catch(...) {fail("Unexpected player error.");}
            HANDLE events[]={wake_,audioEvent_};WaitForMultipleObjects(2,events,FALSE,10);
        }
        closeAudio();OMA5_Destroy(core_);core_=NULL;
    }
public:
    Worker() : wake_(NULL),thread_(NULL),output_(NULL),audioEvent_(NULL),core_(NULL),running_(false),paused_(false),loop_(true),loaded_(false),ending_(false),quit_(false),fm_(32),pcm_(16),prepared_(0),queued_(0),offset_(0),duration_(0),lastClock_(0),clockWrap_(0) {
        InitializeCriticalSection(&lock_);ZeroMemory(blocks_,sizeof(blocks_));wake_=CreateEvent(NULL,FALSE,FALSE,NULL);audioEvent_=CreateEvent(NULL,FALSE,FALSE,NULL);
    }
    ~Worker() {shutdown();if(wake_)CloseHandle(wake_);if(audioEvent_)CloseHandle(audioEvent_);DeleteCriticalSection(&lock_);}
    bool start() {if(!wake_ || !audioEvent_)return false;thread_=CreateThread(NULL,0,entry,this,0,NULL);return thread_!=NULL;}
    void send(const Command &c) {
        EnterCriticalSection(&lock_);
        // A newer drag target supersedes an unprocessed older one.
        if(c.action==Seek && !commands_.empty() && commands_.back().action==Seek)commands_.back()=c;else commands_.push_back(c);
        LeaveCriticalSection(&lock_);SetEvent(wake_);
    }
    Snapshot snapshot() {EnterCriticalSection(&lock_);Snapshot s=state_;state_.error.clear();LeaveCriticalSection(&lock_);return s;}
    void shutdown() {if(thread_) {send(Command(Quit));WaitForSingleObject(thread_,INFINITE);CloseHandle(thread_);thread_=NULL;}}
};

struct App {
    Worker worker;HWND window,open,play,stop,seek,file,time,status,led,vibro;HFONT font,titleFont;HBRUSH background;
    bool dragging,loop,shake,shaking,moving;RECT anchor;unsigned shakeStep,devices,fm,pcm;std::wstring fileText,statusText,timeText;bool lastPlaying,lastBusy,lastLoaded;
    App() : window(NULL),font(NULL),titleFont(NULL),background(NULL),dragging(false),loop(true),shake(false),shaking(false),moving(false),shakeStep(0),devices(0),fm(32),pcm(16),lastPlaying(false),lastBusy(false),lastLoaded(false) {}
    ~App() {if(font)DeleteObject(font);if(titleFont)DeleteObject(titleFont);if(background)DeleteObject(background);}
    void endShake() {if(shaking) {SetWindowPos(window,NULL,anchor.left,anchor.top,0,0,SWP_NOSIZE|SWP_NOZORDER|SWP_NOACTIVATE);shaking=false;}}
    void indicators(unsigned flags) {
        if(flags==devices)return;devices=flags;SetWindowTextW(led,flags&1?L"LED on":L"LED off");SetWindowTextW(vibro,flags&2?L"Vibro on":L"Vibro off");
        InvalidateRect(led,NULL,TRUE);InvalidateRect(vibro,NULL,TRUE);
    }
    static std::wstring clock(double value) {unsigned n=unsigned(std::max(0.0,value));wchar_t text[64];swprintf_s(text,L"%u:%02u",n/60,n%60);return text;}
    void tick() {
        Snapshot s=worker.snapshot();
        if(!dragging)SendMessageW(seek,TBM_SETPOS,TRUE,s.duration>0?LPARAM(s.position/s.duration*10000):0);
        std::wstring filename=s.path.empty()?L"No file opened":s.path.substr(s.path.find_last_of(L"\\/")+1);
        if(filename!=fileText) {fileText=filename;SetWindowTextW(file,filename.c_str());SetWindowTextW(window,(filename==L"No file opened"?L"OpenMA5 Player":filename+L" - OpenMA5 Player").c_str());}
        std::wstring state=s.status;if(!s.bank.empty())state+=L"  |  Custom voice bank";
        if(state!=statusText) {statusText=state;SetWindowTextW(status,state.c_str());}
        double at=dragging?s.duration*double(SendMessageW(seek,TBM_GETPOS,0,0))/10000:s.position;
        std::wstring t=clock(at)+L" / "+clock(s.duration);if(t!=timeText) {timeText=t;SetWindowTextW(time,t.c_str());}
        bool available=s.loaded && !s.busy;
        EnableMenuItem(GetMenu(window),ID_RENDER,MF_BYCOMMAND|(available?MF_ENABLED:MF_GRAYED));
        EnableWindow(play,available);EnableWindow(stop,s.loaded);EnableWindow(seek,available && s.duration>0);
        SetWindowTextW(play,s.playing?L"Pause":L"Play");lastPlaying=s.playing;lastLoaded=s.loaded;lastBusy=s.busy;
        indicators(s.playing && !s.busy?s.devices:0);
        if(shake && (devices&2) && !moving && !IsIconic(window) && !IsZoomed(window)) {
            if(!shaking) {GetWindowRect(window,&anchor);shaking=true;shakeStep=0;}
            static const int dx[4]={-3,3,-2,2},dy[4]={1,-1,-1,1};unsigned i=shakeStep++&3;
            SetWindowPos(window,NULL,anchor.left+dx[i],anchor.top+dy[i],0,0,SWP_NOSIZE|SWP_NOZORDER|SWP_NOACTIVATE);
        } else endShake();
        if(!s.error.empty())MessageBoxW(window,s.error.c_str(),L"OpenMA5 Player",MB_OK|MB_ICONERROR);
    }
    void openFile(bool bank=false) {
        wchar_t path[32768]={0};OPENFILENAMEW dialog={0};dialog.lStructSize=sizeof(dialog);dialog.hwndOwner=window;
        dialog.lpstrFilter=bank?L"Voice banks (*.vm3;*.vm5)\0*.vm3;*.vm5\0All files\0*.*\0":L"MMF and MIDI files\0*.mmf;*.mid;*.midi\0SMAF (*.mmf)\0*.mmf\0MIDI (*.mid;*.midi)\0*.mid;*.midi\0All files\0*.*\0";
        dialog.lpstrFile=path;dialog.nMaxFile=32768;dialog.Flags=OFN_FILEMUSTEXIST|OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR|OFN_EXPLORER;
        dialog.lpstrTitle=bank?L"Load voice bank":L"Open MMF or MIDI";
        if(GetOpenFileNameW(&dialog)) {Command c(bank?Bank:Load);c.path=path;worker.send(c);}
    }
    void menuCheck(unsigned id,bool checked) {CheckMenuItem(GetMenu(window),id,MF_BYCOMMAND|(checked?MF_CHECKED:MF_UNCHECKED));}
    void renderFile() {
        Snapshot s=worker.snapshot();if(!s.loaded || s.busy)return;
        std::wstring name=s.path.substr(s.path.find_last_of(L"\\/")+1);size_t dot=name.find_last_of(L'.');if(dot!=std::wstring::npos)name.resize(dot);name+=L".wav";
        wchar_t path[32768]={0};wcsncpy_s(path,name.c_str(),_TRUNCATE);
        OPENFILENAMEW dialog={0};dialog.lStructSize=sizeof(dialog);dialog.hwndOwner=window;
        dialog.lpstrFilter=L"WAV audio (*.wav)\0*.wav\0";dialog.lpstrFile=path;dialog.nMaxFile=32768;
        dialog.lpstrDefExt=L"wav";dialog.lpstrTitle=L"Render to WAV (choose a new filename)";
        dialog.Flags=OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR|OFN_EXPLORER;
        if(GetSaveFileNameW(&dialog)) {Command c(Render);c.path=path;worker.send(c);}
    }
    void action(unsigned id) {
        switch(id) {
        case ID_OPEN:openFile();break;case ID_BANK:openFile(true);break;
        case ID_RENDER:renderFile();break;
        case ID_CLEAR_BANK:worker.send(Command(Bank));break;
        case ID_PLAY:worker.send(Command(Toggle));break;case ID_STOP:worker.send(Command(Stop));break;
        case ID_EXIT:SendMessageW(window,WM_CLOSE,0,0);break;
        case ID_LOOP:loop=!loop;menuCheck(ID_LOOP,loop);worker.send(Command(Loop,loop?1:0));break;
        case ID_SHAKE:shake=!shake;menuCheck(ID_SHAKE,shake);if(!shake)endShake();break;
        case ID_FM16:case ID_FM32:case ID_PCM8:case ID_PCM16: {
            if(id==ID_FM16 || id==ID_FM32)fm=id==ID_FM16?16:32;else pcm=id==ID_PCM8?8:16;
            CheckMenuRadioItem(GetMenu(window),ID_FM16,ID_FM32,fm==16?ID_FM16:ID_FM32,MF_BYCOMMAND);
            CheckMenuRadioItem(GetMenu(window),ID_PCM8,ID_PCM16,pcm==8?ID_PCM8:ID_PCM16,MF_BYCOMMAND);
            Command c(Limits);c.fm=fm;c.pcm=pcm;worker.send(c);break;
        }
        case ID_ABOUT:MessageBoxW(window,L"OpenMA5 Player\n\nIndependent approximate MA3/MA5 FM/PCM player.\n\nOpen MMF/MIDI, Play/Pause, and drag the timeline to seek.\nLED and Vibro follow the playing score, not real hardware.\nOptional window shake is under Playback.\n\nKeyboard: Ctrl+O open, Space play/pause, Esc stop.\nDrop an MMF or MIDI file onto this window.",L"About OpenMA5",MB_OK|MB_ICONINFORMATION);break;
        }
    }
    HWND control(const wchar_t *cls,const wchar_t *text,DWORD style,int id,int x,int y,int w,int h) {
        HWND child=CreateWindowExW(0,cls,text,WS_CHILD|WS_VISIBLE|style,x,y,w,h,window,reinterpret_cast<HMENU>(INT_PTR(id)),GetModuleHandle(NULL),NULL);
        SendMessageW(child,WM_SETFONT,reinterpret_cast<WPARAM>(font),TRUE);return child;
    }
    void create(HWND hwnd) {
        window=hwnd;background=CreateSolidBrush(RGB(247,248,250));
        font=CreateFontW(-15,0,0,0,FW_NORMAL,FALSE,FALSE,FALSE,DEFAULT_CHARSET,OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,DEFAULT_PITCH,L"Segoe UI");
        titleFont=CreateFontW(-18,0,0,0,FW_SEMIBOLD,FALSE,FALSE,FALSE,DEFAULT_CHARSET,OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,DEFAULT_PITCH,L"Segoe UI");
        file=control(L"STATIC",L"No file opened",SS_LEFT|SS_ENDELLIPSIS,ID_FILE,20,20,455,28);SendMessageW(file,WM_SETFONT,reinterpret_cast<WPARAM>(titleFont),TRUE);
        open=control(L"BUTTON",L"Open file...",WS_TABSTOP|BS_PUSHBUTTON,ID_OPEN,20,63,110,34);
        play=control(L"BUTTON",L"Play",WS_TABSTOP|BS_PUSHBUTTON,ID_PLAY,142,63,90,34);
        stop=control(L"BUTTON",L"Stop",WS_TABSTOP|BS_PUSHBUTTON,ID_STOP,244,63,80,34);
        led=control(L"STATIC",L"LED off",SS_OWNERDRAW,ID_LED,350,68,65,24);
        vibro=control(L"STATIC",L"Vibro off",SS_OWNERDRAW,ID_VIBRO,420,68,65,24);
        seek=control(TRACKBAR_CLASSW,L"Position",WS_TABSTOP|TBS_HORZ|TBS_NOTICKS,ID_SEEK,14,115,472,30);
        SendMessageW(seek,TBM_SETRANGE,TRUE,MAKELONG(0,10000));SendMessageW(seek,TBM_SETPAGESIZE,0,500);SendMessageW(seek,TBM_SETLINESIZE,0,100);
        time=control(L"STATIC",L"0:00 / 0:00",SS_RIGHT,ID_TIME,340,153,140,23);
        status=control(L"STATIC",L"Open an MMF or MIDI file to begin.",SS_LEFT|SS_ENDELLIPSIS,ID_STATUS,20,153,315,42);
        EnableWindow(play,FALSE);EnableWindow(stop,FALSE);EnableWindow(seek,FALSE);
        DragAcceptFiles(window,TRUE);SetTimer(window,1,16,NULL);
        if(!worker.start())PostMessageW(window,WM_CLOSE,0,0);
    }
    void drawIndicator(DRAWITEMSTRUCT *draw) {
        FillRect(draw->hDC,&draw->rcItem,background);bool vib=draw->CtlID==ID_VIBRO;bool on=(devices&(vib?2:1))!=0;
        COLORREF color=on?(vib?RGB(227,139,25):RGB(35,169,91)):RGB(177,185,194);
        HBRUSH brush=CreateSolidBrush(color);HGDIOBJ oldBrush=SelectObject(draw->hDC,brush),oldPen=SelectObject(draw->hDC,GetStockObject(NULL_PEN));
        Ellipse(draw->hDC,draw->rcItem.left+1,draw->rcItem.top+7,draw->rcItem.left+11,draw->rcItem.top+17);
        SelectObject(draw->hDC,oldBrush);SelectObject(draw->hDC,oldPen);DeleteObject(brush);
        SetBkMode(draw->hDC,TRANSPARENT);SetTextColor(draw->hDC,RGB(61,70,80));HGDIOBJ oldFont=SelectObject(draw->hDC,font);
        RECT r=draw->rcItem;r.left+=17;DrawTextW(draw->hDC,vib?L"Vibro":L"LED",-1,&r,DT_LEFT|DT_VCENTER|DT_SINGLELINE);SelectObject(draw->hDC,oldFont);
    }
};

static LRESULT CALLBACK windowProc(HWND hwnd,UINT message,WPARAM wp,LPARAM lp) {
    App *app=reinterpret_cast<App *>(GetWindowLongPtrW(hwnd,GWLP_USERDATA));
    if(message==WM_NCCREATE) {app=static_cast<App *>(reinterpret_cast<CREATESTRUCT *>(lp)->lpCreateParams);SetWindowLongPtrW(hwnd,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(app));}
    if(!app)return DefWindowProcW(hwnd,message,wp,lp);
    switch(message) {
    case WM_CREATE:app->create(hwnd);return 0;
    case WM_COMMAND:app->action(LOWORD(wp));return 0;
    case WM_TIMER:app->tick();return 0;
    case WM_HSCROLL:
        if(reinterpret_cast<HWND>(lp)==app->seek) {
            unsigned code=LOWORD(wp);
            if(code==TB_THUMBTRACK)app->dragging=true;
            else if(code==TB_THUMBPOSITION || code==TB_ENDTRACK) {
                if(code==TB_THUMBPOSITION)app->dragging=true;
                else {app->dragging=false;Snapshot s=app->worker.snapshot();app->worker.send(Command(Seek,s.duration*double(SendMessageW(app->seek,TBM_GETPOS,0,0))/10000));}
            } else {
                Snapshot s=app->worker.snapshot();app->worker.send(Command(Seek,s.duration*double(SendMessageW(app->seek,TBM_GETPOS,0,0))/10000));
            }
        }
        return 0;
    case WM_DROPFILES: {
        HDROP drop=reinterpret_cast<HDROP>(wp);UINT n=DragQueryFileW(drop,0,NULL,0);std::vector<wchar_t> path(n+1);DragQueryFileW(drop,0,&path[0],n+1);DragFinish(drop);
        Command c(Load);c.path=&path[0];app->worker.send(c);return 0;
    }
    case WM_DRAWITEM:app->drawIndicator(reinterpret_cast<DRAWITEMSTRUCT *>(lp));return TRUE;
    case WM_CTLCOLORSTATIC:SetBkColor(reinterpret_cast<HDC>(wp),RGB(247,248,250));SetTextColor(reinterpret_cast<HDC>(wp),RGB(61,70,80));return reinterpret_cast<LRESULT>(app->background);
    case WM_ERASEBKGND: {RECT r;GetClientRect(hwnd,&r);FillRect(reinterpret_cast<HDC>(wp),&r,app->background);return 1;}
    case WM_ENTERSIZEMOVE:app->endShake();app->moving=true;return 0;
    case WM_EXITSIZEMOVE:app->moving=false;return 0;
    case WM_CLOSE:KillTimer(hwnd,1);app->endShake();app->worker.shutdown();DestroyWindow(hwnd);return 0;
    case WM_DESTROY:PostQuitMessage(0);return 0;
    }
    return DefWindowProcW(hwnd,message,wp,lp);
}
static HMENU menus() {
    HMENU bar=CreateMenu(),file=CreatePopupMenu(),play=CreatePopupMenu(),voices=CreatePopupMenu(),pcm=CreatePopupMenu(),help=CreatePopupMenu();
    AppendMenuW(file,MF_STRING,ID_OPEN,L"&Open file...\tCtrl+O");AppendMenuW(file,MF_STRING|MF_GRAYED,ID_RENDER,L"&Render to WAV...");AppendMenuW(file,MF_SEPARATOR,0,NULL);
    AppendMenuW(file,MF_STRING,ID_BANK,L"Load &voice bank...");AppendMenuW(file,MF_STRING,ID_CLEAR_BANK,L"Use &built-in banks");
    AppendMenuW(file,MF_SEPARATOR,0,NULL);AppendMenuW(file,MF_STRING,ID_EXIT,L"E&xit");
    AppendMenuW(play,MF_STRING,ID_PLAY,L"&Play / Pause\tSpace");AppendMenuW(play,MF_STRING,ID_STOP,L"&Stop\tEsc");
    AppendMenuW(play,MF_SEPARATOR,0,NULL);AppendMenuW(play,MF_STRING|MF_CHECKED,ID_LOOP,L"&Loop");AppendMenuW(play,MF_STRING,ID_SHAKE,L"Shake window on &vibro");
    AppendMenuW(voices,MF_STRING,ID_FM16,L"16 (4-op bank)");AppendMenuW(voices,MF_STRING|MF_CHECKED,ID_FM32,L"32 (2-op bank)");
    AppendMenuW(pcm,MF_STRING,ID_PCM8,L"8");AppendMenuW(pcm,MF_STRING|MF_CHECKED,ID_PCM16,L"16");
    AppendMenuW(play,MF_SEPARATOR,0,NULL);AppendMenuW(play,MF_POPUP,reinterpret_cast<UINT_PTR>(voices),L"FM voices / &bank");AppendMenuW(play,MF_POPUP,reinterpret_cast<UINT_PTR>(pcm),L"PCM &voices");
    AppendMenuW(help,MF_STRING,ID_ABOUT,L"&About");AppendMenuW(bar,MF_POPUP,reinterpret_cast<UINT_PTR>(file),L"&File");
    AppendMenuW(bar,MF_POPUP,reinterpret_cast<UINT_PTR>(play),L"&Playback");AppendMenuW(bar,MF_POPUP,reinterpret_cast<UINT_PTR>(help),L"&Help");return bar;
}
int WINAPI wWinMain(HINSTANCE instance,HINSTANCE,LPWSTR,int show) {
    // Shell/common dialogs and their accessibility providers expect an STA.
    struct Apartment {HRESULT result;Apartment() : result(CoInitializeEx(NULL,COINIT_APARTMENTTHREADED)) {}~Apartment() {if(SUCCEEDED(result))CoUninitialize();}} apartment;
    INITCOMMONCONTROLSEX init={sizeof(init),ICC_BAR_CLASSES};InitCommonControlsEx(&init);
    WNDCLASSEXW wc={0};wc.cbSize=sizeof(wc);wc.lpfnWndProc=windowProc;wc.hInstance=instance;wc.hCursor=LoadCursor(NULL,IDC_ARROW);
    wc.hIcon=LoadIcon(NULL,IDI_APPLICATION);wc.hIconSm=wc.hIcon;wc.lpszClassName=L"OpenMA5.Player";RegisterClassExW(&wc);
    App app;RECT bounds={0,0,500,208};DWORD style=WS_OVERLAPPED|WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX;AdjustWindowRectEx(&bounds,style,TRUE,0);
    HWND hwnd=CreateWindowExW(0,wc.lpszClassName,L"OpenMA5 Player",style,CW_USEDEFAULT,CW_USEDEFAULT,bounds.right-bounds.left,bounds.bottom-bounds.top,NULL,menus(),instance,&app);
    if(!hwnd)return 1;ShowWindow(hwnd,show);UpdateWindow(hwnd);
    int count=0;LPWSTR *args=CommandLineToArgvW(GetCommandLineW(),&count);
    if(args && count>1) {Command c(Load);c.path=args[1];app.worker.send(c);}if(args)LocalFree(args);
    ACCEL keys[]={{FVIRTKEY|FCONTROL,'O',ID_OPEN},{FVIRTKEY,VK_SPACE,ID_PLAY},{FVIRTKEY,VK_ESCAPE,ID_STOP}};
    HACCEL accelerators=CreateAcceleratorTable(keys,sizeof(keys)/sizeof(keys[0]));MSG message;
    while(GetMessageW(&message,NULL,0,0)>0) {
        if(!TranslateAcceleratorW(hwnd,accelerators,&message) && !IsDialogMessageW(hwnd,&message)) {TranslateMessage(&message);DispatchMessageW(&message);}
    }
    DestroyAcceleratorTable(accelerators);return 0;
}
