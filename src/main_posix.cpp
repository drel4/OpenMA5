// Portable command-line host; the Windows host/DLLs keep their existing build.
#include "openma5.h"
#include "ring_leds_posix.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <cerrno>
#include <climits>
#include <stdexcept>
#include <string>
#include <vector>
#include <algorithm>
#include <memory>
#include <signal.h>
#include <time.h>
#include <unistd.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <sys/resource.h>

namespace openma5 {Song makeDemo(Synth &s);}
static volatile sig_atomic_t stopped=0;
static void interrupt(int) {stopped=1;}
static void installInterrupt(int number) {
    struct sigaction action;std::memset(&action,0,sizeof(action));
    action.sa_handler=interrupt;sigemptyset(&action.sa_mask);
    if(sigaction(number,&action,NULL))throw std::runtime_error("Cannot install interrupt handler");
}
static bool exists(const std::string &path) {struct stat info;return stat(path.c_str(),&info)==0;}
static double clockSeconds(clockid_t clock) {
    timespec t;if(clock_gettime(clock,&t))throw std::runtime_error("Cannot read clock");
    return t.tv_sec+t.tv_nsec/1000000000.0;
}
static double number(const char *text) {
    char *end=NULL;errno=0;double n=std::strtod(text,&end);
    if(errno || !*text || *end || !(n>=0 && n<=192000))throw std::runtime_error("Invalid numeric option");
    return n;
}
class AudioPipe {
    int fd_;pid_t child_;unsigned align_;
    AudioPipe(const AudioPipe &);AudioPipe &operator=(const AudioPipe &);
public:
    AudioPipe(unsigned rate,const std::string &device,unsigned bits) : fd_(-1),child_(-1),align_(bits/4) {
        int fds[2];if(pipe(fds))throw std::runtime_error("Cannot create audio pipe");
        child_=fork();
        if(child_<0) {close(fds[0]);close(fds[1]);throw std::runtime_error("Cannot start aplay");}
        if(!child_) {
            close(fds[1]);if(fds[0]!=STDIN_FILENO) {if(dup2(fds[0],STDIN_FILENO)<0)_exit(126);close(fds[0]);}
            signal(SIGPIPE,SIG_DFL);char text[32];std::sprintf(text,"%u",rate);
            execlp("aplay","aplay","-q","-D",device.c_str(),"-t","raw","-f",bits==24?"S24_3LE":"S16_LE","-c","2","-r",text,static_cast<char *>(NULL));
            std::perror("aplay");_exit(127);
        }
        close(fds[0]);fd_=fds[1];
    }
    ~AudioPipe() {if(fd_>=0)close(fd_);if(child_>0) {kill(child_,SIGTERM);while(waitpid(child_,NULL,0)<0 && errno==EINTR) {}}}
    void write(const short *data,unsigned frames) {
        const char *p=reinterpret_cast<const char *>(data);size_t left=frames*align_;
        while(left && !stopped) {
            ssize_t n=::write(fd_,p,left);
            if(n<0 && errno==EINTR)continue;
            if(n<=0)throw std::runtime_error("aplay closed audio output");
            p+=n;left-=n;
        }
    }
    void finish() {
        close(fd_);fd_=-1;int status=0;pid_t n;
        if(stopped)kill(child_,SIGTERM);
        do {
            n=waitpid(child_,&status,0);
            if(n<0 && errno==EINTR && stopped)kill(child_,SIGTERM);
        }while(n<0 && errno==EINTR);
        child_=-1;if(n<0 || (!stopped && (!WIFEXITED(status) || WEXITSTATUS(status))))throw std::runtime_error("aplay failed");
    }
};
static void display(unsigned state) {
    const char *off="\xe2\x96\xa1",*on="\xe2\x96\xa0";
    std::printf("\rLED: %s  Vibro: %s",state&1?on:off,state&2?on:off);std::fflush(stdout);
}
static void run(openma5::Synth &s,const openma5::Song &song,double seconds,const std::string &device,bool benchmark,bool ringEnabled,bool loop,unsigned bits) {
    loop=loop && !benchmark && song.duration>0;
    const double tail=benchmark?2.0:0.0;
    openma5::Player player(s,song,tail,loop);openma5::FrameIndex frames=0;
    openma5::FrameIndex limit=seconds>0?static_cast<openma5::FrameIndex>(std::ceil(seconds*s.sampleRate())):
        (loop?~openma5::FrameIndex(0):static_cast<openma5::FrameIndex>(std::ceil((song.playbackDuration()+tail)*s.sampleRate())));
    std::auto_ptr<AudioPipe> audio(benchmark?NULL:new AudioPipe(s.sampleRate(),device,bits));
    std::auto_ptr<RingLeds> rings(audio.get() && ringEnabled?new RingLeds:NULL);
    unsigned state=0;double cpuStart=clockSeconds(CLOCK_PROCESS_CPUTIME_ID),start=clockSeconds(CLOCK_MONOTONIC),maximum=0;unsigned late=0;
    if(audio.get())display(0);
    {
        short pcm[1440];
        while(!stopped && frames<limit) {
            if(player.finished())break;
            unsigned request=static_cast<unsigned>(std::min<openma5::FrameIndex>(480,limit-frames));
            double begin=clockSeconds(CLOCK_MONOTONIC);unsigned n=bits==24?player.render24(reinterpret_cast<openma5::Byte *>(pcm),request):player.render(pcm,request);
            double elapsed=clockSeconds(CLOCK_MONOTONIC)-begin;maximum=std::max(maximum,elapsed);if(elapsed>request/double(s.sampleRate()))++late;
            if(!n)break;
            frames+=n;
            if(audio.get()) {
                audio->write(pcm,n);unsigned next=s.deviceState();
                if(next!=state) {if(rings.get())rings->update((next&1)!=0);display(next);state=next;}
            }
        }
        if(audio.get()) {audio->finish();if(rings.get())rings->update(false);display(0);std::puts("");}
    }
    double wall=clockSeconds(CLOCK_MONOTONIC)-start,cpu=clockSeconds(CLOCK_PROCESS_CPUTIME_ID)-cpuStart;
    if(benchmark) {
        rusage memory;std::memset(&memory,0,sizeof(memory));getrusage(RUSAGE_SELF,&memory);
        double duration=frames/double(s.sampleRate());
        std::printf("Audio %.3f s; wall %.3f s; CPU %.3f s; %.2fx real time\n",duration,wall,cpu,wall>0?duration/wall:0);
        std::printf("Peak RSS %ld KiB; max render block %.3f ms; late blocks %u\n",memory.ru_maxrss,maximum*1000,late);
    }
    s.endSong();
}
static void usage() {
    std::puts("  openma5 --demo output.wav\n"
        "  openma5 --render song.mmf output.wav\n"
        "  openma5 --convert song.mid output.mmf [--target ma3|ma5] [--bank voices.vm3|vm5]\n"
        "          [--bank-lsb 0..127] [--drum-kit 0..127] (auto-select user slots by default)\n"
        "  openma5 --play song.mmf [-nl]\n"
        "  openma5 --inspect song.mmf\n"
        "  openma5 --benchmark song.mmf [--seconds 8]\n"
        "Playback loops by default with overlapping release tails; -nl plays once.\n"
        "Optional: --rate 48000, --bits 16|24, --voices 16|32 (bank + FM cap), --pcm-voices 6|7|8|16|32 (default 16), --device default, --bank voices.vm5, --ring-leds\n"
        "          --bank-ma3 defaults.vm3, --bank-ma5 defaults.vm5");
}
int main(int argc,char **argv) {
    std::puts("OpenMA5 demo tool");
    try {
        unsigned rate=48000,bits=16,voices=32,pcmVoices=16;double seconds=0;bool ringEnabled=false,loop=true,targetSet=false;std::string device="default",bank,ma3,ma5;std::vector<std::string> args;int target=5,bankLsb=-1,drumKit=-1;
        for(int i=1;i<argc;++i) {
            std::string key=argv[i];
            if(key=="--ring-leds")ringEnabled=true;
            else if(key=="-nl")loop=false;
            else if(key=="--target") {
                if(++i>=argc || (std::strcmp(argv[i],"ma3") && std::strcmp(argv[i],"ma5")))throw std::runtime_error("--target must be ma3 or ma5");
                target=argv[i][2]-'0';targetSet=true;
            }
            else if(key=="--bank-lsb" || key=="--drum-kit") {
                if(++i>=argc)throw std::runtime_error("Bank selector needs 0..127");
                char *end=NULL;long n=std::strtol(argv[i],&end,10);if(!*argv[i] || *end || n<0 || n>127)throw std::runtime_error("Bank selector must be 0..127");
                if(key=="--drum-kit")drumKit=int(n);else bankLsb=int(n);
            }
            else if(key=="--rate" || key=="--bits" || key=="--voices" || key=="--pcm-voices" || key=="--seconds" || key=="--device" || key=="--bank" || key=="--bank-ma3" || key=="--bank-ma5") {
                if(++i>=argc)throw std::runtime_error("Option requires a value");
                if(key=="--voices") {if(std::strcmp(argv[i],"16") && std::strcmp(argv[i],"32"))throw std::runtime_error("--voices must be 16 or 32");voices=unsigned(std::atoi(argv[i]));}
                else if(key=="--pcm-voices") {if(std::strcmp(argv[i],"6") && std::strcmp(argv[i],"7") && std::strcmp(argv[i],"8") && std::strcmp(argv[i],"16") && std::strcmp(argv[i],"32"))throw std::runtime_error("--pcm-voices must be 6, 7, 8, 16 or 32");pcmVoices=unsigned(std::atoi(argv[i]));}
                else if(key=="--bits") {if(std::strcmp(argv[i],"16") && std::strcmp(argv[i],"24"))throw std::runtime_error("--bits must be 16 or 24");bits=unsigned(std::atoi(argv[i]));}
                else if(key=="--rate") {double n=number(argv[i]);if(n<8000 || n!=std::floor(n))throw std::runtime_error("Invalid sample rate");rate=static_cast<unsigned>(n);}
                else if(key=="--seconds") {seconds=number(argv[i]);if(seconds<=0 || seconds>3600)throw std::runtime_error("Invalid time limit");}
                else if(key=="--device")device=argv[i];else if(key=="--bank")bank=argv[i];else if(key=="--bank-ma3")ma3=argv[i];else ma5=argv[i];
            } else args.push_back(key);
        }
        if(args.empty() || args[0]=="--help") {usage();return 0;}
        if(args[0]!="--convert" && (targetSet || bankLsb>=0 || drumKit>=0))throw std::runtime_error("--target, --bank-lsb and --drum-kit require --convert");
        if(args[0]=="--convert") {
            if(args.size()!=3) {usage();return 2;}
            if(ringEnabled || !ma3.empty() || !ma5.empty())throw std::runtime_error("--convert uses --bank, not playback device/default-bank options");
            openma5::Song converted=openma5::convertMidi(args[1].c_str(),args[2].c_str(),target,bank.empty()?NULL:bank.c_str(),bankLsb,drumKit);
            std::printf("Wrote %s (MA%d, %.3f seconds)\n",args[2].c_str(),target,converted.duration);
            for(size_t w=0;w<converted.warnings.size();++w)std::printf("Note: %s\n",converted.warnings[w].c_str());
            return 0;
        }
        bool demo=args[0]=="--demo",render=args[0]=="--render",play=args[0]=="--play",inspect=args[0]=="--inspect",benchmark=args[0]=="--benchmark";
        if((!demo && !render && !play && !inspect && !benchmark) || args.size()!=(render?3u:2u)) {usage();return 2;}
        if(ringEnabled && !play)throw std::runtime_error("Ring LEDs require --play");
        installInterrupt(SIGINT);installInterrupt(SIGTERM);installInterrupt(SIGHUP);signal(SIGPIPE,SIG_IGN);
        openma5::Synth synth(rate);synth.setVoiceLimits(voices,pcmVoices);if(voices!=32)synth.loadBuiltinBanks(voices);
        if(!ma3.empty())synth.loadDefaultBank(ma3.c_str(),6);
        if(!ma5.empty())synth.loadDefaultBank(ma5.c_str(),7);
        if(!bank.empty())synth.loadBank(bank.c_str());
        openma5::Song song;if(demo)song=openma5::makeDemo(synth);else openma5::loadSong(args[1].c_str(),song);
        std::printf("%u events, %.3f seconds, %u Hz stereo\n",static_cast<unsigned>(song.events.size()),song.playbackDuration(),rate);
        if(inspect)return 0;
        if(play || benchmark)run(synth,song,seconds,device,benchmark,ringEnabled,loop,bits);
        else {const std::string &path=demo?args[1]:args[2];if(exists(path))throw std::runtime_error("Output already exists; choose another path");openma5::writeWav(path.c_str(),synth,song,bits);std::printf("Wrote %s\n",path.c_str());}
        return 0;
    } catch(const std::exception &e) {std::fprintf(stderr,"OpenMA5: %s\n",e.what());return 1;}
}
