#include "openma5.h"
#include <cstdio>
#include <stdexcept>
#include <algorithm>
#include <cstring>
#include <cmath>
#include <set>
#include <deque>
#include <fcntl.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <io.h>
#else
#include <unistd.h>
#endif

namespace openma5 {
#include "pcm_drums.inc"
#include "builtin_banks.inc"
static void fail(const char *s) {throw std::runtime_error(s);}
struct Reader {
    const std::vector<Byte> &v;
    size_t p,end;
    Reader(const std::vector<Byte> &data) : v(data),p(0),end(data.size()) {}
    Reader(const std::vector<Byte> &data,size_t start,size_t stop) : v(data),p(start),end(stop) {if(start>stop || stop>data.size())fail("Invalid input range");}
    size_t remaining() const {return end-p;}
    void need(size_t n) const {if(n>remaining())fail("Truncated file or chunk");}
    int get() {need(1);return v[p++];}
    unsigned be16() {unsigned n=get();return (n<<8)|get();}
    unsigned be32() {unsigned n=be16();return (n<<16)|be16();}
    unsigned vlq() {
        unsigned n=0;
        for(int i=0;i<4;++i) {int b=get();n=(n<<7)|(b&127);if(!(b&128))return n;}
        fail("VLQ exceeds four bytes");return 0;
    }
    unsigned hvlq() {unsigned a=get();return a&128?(((a&127)+1)<<7)|get():a;}
    std::vector<Byte> take(size_t n) {need(n);std::vector<Byte> out(v.begin()+p,v.begin()+p+n);p+=n;return out;}
    void skip(size_t n) {need(n);p+=n;}
    bool tag(const char *s) const {return remaining()>=4 && !std::memcmp(&v[p],s,4);}
private:
    Reader &operator=(const Reader &);
};
std::vector<Byte> readFile(const char *path) {
    FILE *f=std::fopen(path,"rb");if(!f)fail("Cannot open input file");
    if(std::fseek(f,0,SEEK_END)) {std::fclose(f);fail("Cannot seek input file");}
    long n=std::ftell(f);
    if(n<0 || n>64*1024*1024) {std::fclose(f);fail("Input exceeds 64 MiB limit");}
    std::rewind(f);std::vector<Byte> bytes(n);
    bool ok=!n || std::fread(&bytes[0],1,n,f)==size_t(n);std::fclose(f);
    if(!ok)fail("Cannot read input file");return bytes;
}
static short adpcmSample(int code,int &predictor,int &step) {
    static const int scale[8]={230,230,230,230,307,409,512,614};
    int delta=(step>>3)+(code&1?step>>2:0)+(code&2?step>>1:0)+(code&4?step:0);
    predictor=std::max(-32768,std::min(32767,predictor+(code&8?-delta:delta)));
    step=std::max(127,std::min(24576,step*scale[code&7]/256));return short(predictor);
}
std::vector<short> decodeAdpcm(const std::vector<Byte> &data) {
    int predictor=0,step=127;std::vector<short> out;out.reserve(data.size()*2);
    for(size_t i=0;i<data.size();++i)for(int half=0;half<2;++half) {
        int code=(data[i]>>(half*4))&15;
        out.push_back(adpcmSample(code,predictor,step));
    }
    return out;
}
struct Bits {
    Reader &r;unsigned buffer;int left;
    Bits(Reader &reader) : r(reader),buffer(0),left(0) {}
    int get(int count) {
        int result=0;
        while(count--) {if(!left) {buffer=r.get();left=8;}result=(result<<1)|((buffer>>--left)&1);}
        return result;
    }
private:
    Bits &operator=(const Bits &);
};
static void fmParams(Reader &r,Patch &p) {
    r.need(2);Bits b(r);b.get(5);b.get(1);p.octave=b.get(2);p.lfo=b.get(2);b.get(1);b.get(2);p.algorithm=b.get(3);
    int count=p.algorithm<2?2:4;r.need(count*7);
    for(int i=0;i<count;++i) {
        Operator &o=p.op[i];o.sr=b.get(4);o.xof=b.get(1)!=0;b.get(1);o.sustain=b.get(1)!=0;o.ksr=b.get(1)!=0;
        o.rr=b.get(4);o.dr=b.get(4);o.ar=b.get(4);o.sl=b.get(4);
        o.tl=b.get(6);o.ksl=b.get(2);o.dam=b.get(3);o.am=b.get(1)!=0;o.dvb=b.get(3);o.vib=b.get(1)!=0;
        o.mul=b.get(4);b.get(1);o.detune=b.get(3);o.wave=b.get(5);o.feedback=b.get(3);
    }
}
static void pcmParams(Reader &r,Patch &p) {
    r.need(16);p.type=1;p.rate=r.be16();Bits b(r);Operator &o=p.op[0];
    p.pan=b.get(5);b.get(2);p.panEnabled=b.get(1)!=0;b.get(2);p.pcmFormat=b.get(6)&3;
    o.sr=b.get(4);o.xof=b.get(1)!=0;b.get(1);o.sustain=b.get(1)!=0;b.get(1);
    o.rr=b.get(4);o.dr=b.get(4);o.ar=b.get(4);o.sl=b.get(4);o.tl=b.get(6);b.get(2);
    b.get(1);b.get(2);o.am=b.get(1)!=0;b.get(1);b.get(2);o.vib=b.get(1)!=0;
    b.get(16);p.loop=b.get(16);p.end=b.get(16);p.rom=b.get(1)!=0;p.wave=b.get(7);
    if(!p.rate)fail("PCM voice has zero sampling rate");
}
const SharedPcm *Synth::ramWave(int id,int format) {
    std::map<int,std::vector<Byte> >::const_iterator raw=encodedWaves_.find(id);
    if(raw==encodedWaves_.end()) {
        std::map<int,SharedPcm>::const_iterator w=waves_.find(id);
        return w==waves_.end()?NULL:&w->second;
    }
    unsigned key=unsigned(id*4+format);
    std::map<unsigned,SharedPcm>::iterator cached=waveCache_.find(key);
    if(cached==waveCache_.end()) {
        const std::vector<Byte> &data=raw->second;std::vector<short> pcm;
        if(format==0)pcm=decodeAdpcm(data);
        else if(format==1) {
            pcm.reserve((data.size()+1)/2);
            for(size_t i=0;i<data.size();i+=2) {
                unsigned word=data[i]|(i+1<data.size()?unsigned(data[i+1])<<8:0);
                pcm.push_back(short(word>=32768?int(word)-65536:int(word)));
            }
        } else {
            pcm.reserve(data.size());
            for(size_t i=0;i<data.size();++i) {
                int value=data[i];if(format==2)value-=128;else if(value>=128)value-=256;
                pcm.push_back(short(value*256));
            }
        }
        cached=waveCache_.insert(std::make_pair(key,SharedPcm(pcm))).first;
    }
    return &cached->second;
}
void Synth::loadBuiltinDrums() {
    for(unsigned i=0;i<sizeof(builtinPcmDrums)/sizeof(builtinPcmDrums[0]);++i) {
        std::vector<Byte> params(builtinPcmDrums[i].params,builtinPcmDrums[i].params+16);
        Reader r(params);Patch p;pcmParams(r,p);builtinDrums_[builtinPcmDrums[i].note]=p;
    }
}
const SharedPcm *Synth::romWave(int id) {
    if(id<0 || id>=int(sizeof(builtinPcmWaves)/sizeof(builtinPcmWaves[0])))return NULL;
    std::map<int,SharedPcm>::iterator found=romWaves_.find(id);
    if(found==romWaves_.end()) {
        const BuiltinPcmWave &wave=builtinPcmWaves[id];
        std::vector<Byte> data(wave.data,wave.data+wave.bytes);
        std::vector<short> decoded=decodeAdpcm(data);decoded.resize(wave.frames);
        romWaves_[id]=SharedPcm(decoded);found=romWaves_.find(id);
    }
    return &found->second;
}
void Synth::loadBank(const char *path,bool fmOnly) {
    std::vector<Byte> data=readFile(path);Reader r(data);bool vm3=r.tag("FMM3");
    if(!vm3 && !r.tag("VOM5"))fail("Expected VOM5 (.vm5) or FMM3 (.vm3)");
    r.skip(4);unsigned length=r.be32();r.need(length);r.end=r.p+length;
    // Parse transactionally so malformed banks cannot leave half-loaded patches.
    std::map<unsigned,Patch> backup=patches_;
    std::map<int,std::vector<Byte> > backupEncoded=encodedWaves_;
    std::map<int,SharedPcm> backupWaves=waves_;
    std::map<unsigned,SharedPcm> backupCache=waveCache_;
    try {
        while(r.remaining()) {
            r.skip(2);if(!vm3)r.skip(16);unsigned n=r.get();r.need(n);Reader rec(data,r.p,r.p+n);r.skip(n);
            int msb=rec.get(),lsb=rec.get(),program=rec.get(),note=rec.get(),type=rec.get();
            if(fmOnly && type!=0)continue;
            // A decoded VM bank uses the modern internal level space. Only
            // legacy 06 SysEx definitions select the legacy response profile.
            if(vm3)rec.skip(16);Patch patch;patch.type=type;
            if(!vm3 && (type==2 || type==3)) {
                for(int i=0;i<27;++i)patch.alData[i]=Byte(rec.get());
                patch.alEnabled=((patch.alData[0]>>3)&3)==type;
                type-=2;patch.type=type;
            }
            if(type==0) {patch.drumKey=rec.get();fmParams(rec,patch);}
            else if(type==1)pcmParams(rec,patch);
            else fail("Unsupported voice-bank synthesis type");
            int assign=msb==125?note:255;
            setPatch(msb,lsb,program,assign,patch);
            if(msb==124 && lsb==0)for(int l=1;l<10;++l)setPatch(msb,l,program,assign,patch);
            if(msb==125 && lsb==0)for(int p=2;p<10;++p)setPatch(msb,lsb,p,assign,patch);
        }
        r.end=data.size();
        while(r.remaining()) {
            r.need(8);bool w3=r.tag("WVM3"),w5=r.tag("WVM5");r.skip(4);
            unsigned bytes=r.be32();r.need(bytes);size_t end=r.p+bytes;
            if(!w3 && !w5) {r.skip(bytes);continue;} // HV/FM-wave extensions are separate resources.
            Reader waves(data,r.p,end);r.p=end;
            while(waves.remaining()) {
                int id=waves.get();waves.skip(16);unsigned size=waves.be16();
                if(id>127)fail("Invalid voice-bank waveform ID");
                if(w5) {
                    waves.get(); // MA5 wave attribute byte; encoding is selected by the PCM voice.
                    if(size==1)fail("Invalid empty MA5 waveform size");
                    if(size)--size; // MA5's length includes its attribute byte, unlike MA3.
                }
                std::vector<Byte> wave=waves.take(size);
                if(!fmOnly && size) {
                    encodedWaves_[id].swap(wave);waves_.erase(id);
                    for(unsigned format=0;format<4;++format)waveCache_.erase(unsigned(id*4)+format);
                }
            }
        }
    } catch(...) {
        patches_.swap(backup);encodedWaves_.swap(backupEncoded);
        waves_.swap(backupWaves);waveCache_.swap(backupCache);throw;
    }
}
void Synth::loadBuiltinBanks(unsigned voices) {
    if(voices!=16 && voices!=32)fail("Builtin bank must be 16 or 32");
    const BuiltinVoice *banks[2]={voices==16?builtinBank6_16:builtinBank6_32,voices==16?builtinBank7_16:builtinBank7_32};
    const size_t counts[2]={voices==16?sizeof(builtinBank6_16)/sizeof(BuiltinVoice):sizeof(builtinBank6_32)/sizeof(BuiltinVoice),voices==16?sizeof(builtinBank7_16)/sizeof(BuiltinVoice):sizeof(builtinBank7_32)/sizeof(BuiltinVoice)};
    std::map<unsigned,Patch> user,next[2];user.swap(patches_);
    try {
        for(int profile=0;profile<2;++profile) {
            for(size_t i=0;i<counts[profile];++i) {
                const BuiltinVoice &v=banks[profile][i];std::vector<Byte> data(v.data,v.data+31);Reader r(data);Patch patch;
                if(v.type==0) {patch.drumKey=r.get();fmParams(r,patch);}else pcmParams(r,patch);
                int assign=v.msb==125?v.note:255;setPatch(v.msb,v.lsb,v.program,assign,patch);
                if(v.msb==124 && !v.lsb)for(int l=1;l<10;++l)setPatch(v.msb,l,v.program,assign,patch);
                if(v.msb==125 && !v.lsb)for(int p=2;p<10;++p)setPatch(v.msb,v.lsb,p,assign,patch);
            }
            next[profile].swap(patches_);
        }
        defaults_[0].swap(next[0]);defaults_[1].swap(next[1]);patches_.swap(user);
    } catch(...) {patches_.swap(user);throw;}
}
void Synth::loadDefaultBank(const char *path,int profile) {
    std::map<unsigned,Patch> user;user.swap(patches_);
    try {loadBank(path,true);defaults_[profile==6?0:1]=patches_;patches_.swap(user);}
    catch(...) {patches_.swap(user);throw;}
}
static std::vector<Byte> unpack7(const std::vector<Byte> &data) {
    std::vector<Byte> out;
    for(size_t i=0;i<data.size();) {
        int header=data[i++];if(header&128)fail("Invalid Yamaha seven-bit packing");
        if(i==data.size())fail("Incomplete Yamaha seven-bit group");
        for(int j=0;j<7 && i<data.size();++j) {
            int b=data[i++];if(b&128)fail("Invalid Yamaha seven-bit data");out.push_back(Byte(b|(((header>>(6-j))&1)<<7)));
        }
    }
    return out;
}
void Synth::exclusive(const std::vector<Byte> &data,int channelBase) {
    if(data.size()==5 && data[0]==0x7e && data[1]==0x7f && data[2]==9 &&
       data[3]>=1 && data[3]<=3 && data[4]==247) {
        int profile=profile_;reset();setProfile(profile);
        master_=76;systemMaster_=127; // native GM reset defaults (10013c40)
        return;
    }
    if(data.size()==7 && data[0]==0x7f && data[1]==0x7f && data[2]==4 &&
       data[3]==1 && data[4]<128 && data[5]<128 && data[6]==247) {
        systemMaster_=data[5]; // native uses the MSB; LSB is accepted, ignored
        return;
    }
    if(data.size()==6 && data[0]==0x43 && (data[1]==2 || data[1]==3) && data[2]==0x90 && data[5]==247) {
        int ch=channelBase+(data[3]&15),kind=data[3]&240;
        if(ch<0 || ch>=ScoreChannels || (kind!=0xb0 && kind!=0xc0)) {++unsupportedSysex_;return;}
        // Legacy B0/C0 carry the low/high bytes of a raw FNUM/block pitch,
        // not MIDI bank/program changes. Preserve the pair across updates.
        legacyPitch(ch,kind,data[4]);return;
    }
    if(data.size()==6 && data[0]==0x43 && data[1]==4 && data[2]==2 && data[3]<4 && data[4]<=24 && data[5]==247) {
        int ch=channelBase+data[3];if(ch<0 || ch>=ScoreChannels) {++unsupportedSysex_;return;}
        channels_[ch].range=data[4];return;
    }
    if((data.size()==18 || data.size()==28) && data[0]==0x43 && data[1]==3 && data.back()==247) {
        // Legacy HandyPhone FM definitions: slot, bank, program, common bytes,
        // then two/four five-byte operators. Decode into the modern FM model.
        if(data[2]>15) {++unsupportedSysex_;return;}
        Patch patch;patch.algorithm=data[5]&7;patch.lfo=data[5]>>6;patch.octave=data[6]&3;
        int count=patch.algorithm<2?2:4;
        if(data.size()!=size_t(8+count*5))fail("Legacy FM voice length does not match algorithm");
        for(int i=0;i<count;++i) {
            const Byte *b=&data[7+i*5];Operator &o=patch.op[i];
            o.mul=b[0]>>4;o.ksr=(b[0]&1)!=0;o.sustain=false;
            o.sr=b[0]&4?0:b[1]>>4;o.rr=b[0]&2?4:b[1]>>4;
            o.dr=b[1]&15;o.ar=b[2]>>4;o.sl=b[2]&15;o.tl=b[3]>>2;o.ksl=b[3]&3;
            o.dam=(b[4]>>4)&3;o.am=(b[4]&8)!=0;o.dvb=b[4]>>6;o.vib=(b[0]&8)!=0;
            o.wave=b[4]&7;o.feedback=i?0:(data[5]>>3)&7;
        }
        if(data[3]&128) {patch.drumKey=60;setPatch(125,0,0,data[4]&127,patch);}
        else setPatch(124,data[3]&127,data[4]&127,255,patch);
        return;
    }
    Reader r(data);
    if(data.size()<6 || data[0]!=0x43 || data[1]!=0x79 || (data[2]!=6 && data[2]!=7) || data[3]!=127 || data.back()!=247) {++unsupportedSysex_;return;}
    int command=data[4];
    if(command==127) {reset();setProfile(data[2]);return;}
    r.skip(5);
    if(command==1) {
        int msb=r.get(),lsb=r.get(),program=r.get(),note=r.get(),type=r.get();
        std::vector<Byte> params=r.take(r.remaining()-1);
        if(data[2]==6)params=unpack7(params);
        Reader pr(params);Patch patch;patch.type=type;patch.sourceVersion=data[2];
        if(data[2]==7 && (type==2 || type==3)) {
            // MA5 AL voices prepend a 27-byte filter/control block to a
            // normal FM (2) or PCM (3) voice. Keep the actual oscillator and
            // envelope instead of silently substituting an unrelated GM patch.
            for(int i=0;i<27;++i)patch.alData[i]=Byte(pr.get());
            patch.alEnabled=((patch.alData[0]>>3)&3)==type;
            type-=2;patch.type=type;
        }
        if(type==0) {patch.drumKey=pr.get();fmParams(pr,patch);}
        else if(type==1)pcmParams(pr,patch);
        else {++unsupportedSysex_;return;}
        setPatch(msb,lsb,program,msb==125?note:255,patch);
    } else if(command==3) {
        int id=r.get();r.get();std::vector<Byte> encoded=r.take(r.remaining()-1);
        if(data[2]==6)encoded=unpack7(encoded);
        if(encoded.size()>32768)fail("Waveform exceeds 65536 decoded samples");
        // The waveform header's format byte is advisory: native playback uses
        // the PCM voice's format bits. Keep raw bytes and decode per format.
        encodedWaves_[id].swap(encoded);waves_.erase(id);
        for(int format=0;format<4;++format)waveCache_.erase(unsigned(id*4+format));
    } else if(command==0 && data.size()==7 && data[5]<=127)master_=data[5];
    else if(command==11 && data.size()==9 && data[5]>=1 && data[5]<=128 && data[6]<=2 && data[7]<=127) {
        streamModes_[data[5]]=data[6];
    } else ++unsupportedSysex_;
}
static void add(Song &song,Event e) {
    if(song.events.size()>=1000000)fail("Event count exceeds one million");
    e.order=unsigned(song.events.size());song.events.push_back(e);
}
static int timebase(int code) {
    switch(code) {case 0:return 1;case 1:return 2;case 2:return 4;case 3:return 5;
    case 16:return 10;case 17:return 20;case 18:return 40;case 19:return 50;}
    throw std::runtime_error("Unsupported SMAF timebase");
}
static void sequence(Reader r,Song &song,int durationBase,int gateBase,bool ma5,int seekStart=-1,int seekStop=-1) {
    double time=0;unsigned token=0;
    const size_t origin=r.p;double startTime=-1,stopTime=-1;
    int velocity[16];for(int ch=0;ch<16;++ch)velocity[ch]=ma5?100:64;
    while(r.remaining()) {
        if(seekStart>=0 && r.p-origin==size_t(seekStart))startTime=time;
        if(seekStop>=0 && r.p-origin==size_t(seekStop))stopTime=time;
        time+=r.vlq()*durationBase/1000.0;if(time>3600)fail("Song exceeds one hour");
        Event e;e.time=time;e.status=r.get();int high=e.status&240;
        if(high==0x80 || high==0x90) {
            e.kind=Event::GateOn;e.a=r.get();e.b=high==0x90?r.get():velocity[e.status&15];
            if(e.a>127 || e.b>127)fail("Invalid SMAF note data");
            if(high==0x90)velocity[e.status&15]=e.b;
            unsigned gate=r.vlq();e.token=++token;
            if(e.b && gate) {
                add(song,e);e.kind=Event::GateOff;e.time+=gate*gateBase/1000.0;add(song,e);
                song.duration=std::max(song.duration,e.time);
            }
        } else if(high==0xb0 || high==0xe0 || high==0xa0) {
            e.a=r.get();e.b=r.get();if(e.a>127 || e.b>127)fail("Invalid SMAF controller data");
            if(high==0xe0 && ma5)e.a=0;
            add(song,e);
        } else if(high==0xc0 || high==0xd0) {e.a=r.get();if(e.a>127)fail("Invalid SMAF program data");add(song,e);}
        else if(e.status==0xf0) {e.kind=Event::Exclusive;unsigned n=r.vlq();e.data=r.take(n);add(song,e);}
        else if(e.status==0xff) {
            int kind=r.get();if(kind==0x2f) {if(r.get()!=0)fail("Invalid SMAF end marker");break;}
            if(kind!=0)fail("Unsupported SMAF meta event");
        } else fail("Unsupported SMAF event (cannot determine length)");
    }
    song.duration=std::max(song.duration,time);
    if(seekStop>=0 && r.p-origin==size_t(seekStop))stopTime=time;
    if(startTime>=0 && stopTime>startTime) {song.loopStart=startTime;song.loopEnd=stopTime;}
    else if(seekStart>=0 || seekStop>=0)song.warnings.push_back("Invalid or unsupported Mobile SMAF seek range ignored.");
}
static void setup(Reader r,Song &song,bool hps=false,int *streamMode=NULL) {
    while(r.remaining()) {
        if(hps && r.get()!=255)fail("Unsupported HPS setup framing");
        if(r.get()!=0xf0)fail("Unsupported SMAF setup framing");
        Event e;e.kind=Event::Exclusive;e.setup=true;unsigned n=hps?r.get():r.vlq();e.data=r.take(n);
        if(!hps && streamMode && e.data.size()==7 && e.data[0]==67 && e.data[1]==121 &&
           (e.data[2]==6 || e.data[2]==7) && e.data[3]==127 && e.data[4]==7 && e.data[5]<3 && e.data[6]==247) {
            // The native file loader uses the first valid setup mode. Zero
            // disables Mwa registration; 1/2 both enable this software path.
            if(*streamMode<0)*streamMode=e.data[5];continue;
        }
        // The file sequencer ignores master-volume commands in setup; the same
        // command in the timed score is applied. Keep this distinction explicit.
        if(e.data.size()==7 && e.data[0]==67 && e.data[1]==121 && (e.data[2]==6 || e.data[2]==7) &&
           e.data[3]==127 && e.data[4]==0 && e.data[5]<=127 && e.data[6]==247)continue;
        add(song,e);
    }
}
static void channelEvent(Song &song,double time,int ch,int type,int a,int b=0) {
    Event e;e.time=time;e.channel=ch;e.status=type|(ch&15);e.a=a;e.b=b;add(song,e);
}
static void gateEvent(Song &song,double time,int ch,int note,int velocity,unsigned gate,int gateBase) {
    if(!velocity || !gate)return;
    Event e;e.kind=Event::GateOn;e.time=time;e.channel=ch;e.status=0x90|(ch&15);e.a=note;e.b=velocity;
    e.token=unsigned(song.events.size()+1);add(song,e);
    e.kind=Event::GateOff;e.time+=gate*gateBase/1000.0;add(song,e);
    song.duration=std::max(song.duration,e.time);
}
struct HpsChannel {
    int bank,program,octave;
    HpsChannel() : bank(0),program(0),octave(0) {}
};
static void hpsProgram(Song &song,double time,int channel,const HpsChannel &state) {
    bool drum=(state.bank&128)!=0;
    channelEvent(song,time,channel,0xb0,0,drum?125:124);
    channelEvent(song,time,channel,0xb0,32,drum?0:state.bank&127);
    channelEvent(song,time,channel,0xc0,drum?0:state.program&127);
}
static void hpsSequence(Reader r,Song &song,int durationBase,int gateBase,int base,bool audio,int waveBase) {
    double time=0;HpsChannel state[4];
    for(int ch=0;ch<4;++ch) {
        Event init;init.kind=Event::HpsInit;init.channel=base+ch;add(song,init);
        if(audio) {channelEvent(song,0,base+ch,0xb0,0,125);channelEvent(song,0,base+ch,0xc0,0);channelEvent(song,0,base+ch,0xb0,7,127);}
        else hpsProgram(song,0,base+ch,state[ch]);
    }
    while(r.remaining()) {
        time+=r.hvlq()*durationBase/1000.0;if(time>3600)fail("Song exceeds one hour");
        int symbol=r.get();
        if(symbol==255) {
            int meta=r.get();
            if(meta==0)continue;
            if(meta==240) {
                unsigned n=r.get();Event e;e.time=time;e.kind=Event::Exclusive;e.data=r.take(n);
                e.channel=base;add(song,e);
            } else if(meta==0x2f) {if(r.get()!=0)fail("Invalid HPS end marker");break;}
            else if(meta==0x51 || meta==0x58) {unsigned n=r.get();r.skip(n);}
            else fail("Unsupported HPS meta event");
        } else if(symbol) {
            int local=symbol>>6;unsigned gate=r.hvlq();int note;
            if(audio) {
                int wave=symbol&63;if(!wave)fail("Invalid audio-track wave number");
                note=waveBase+wave-1;
            } else if(state[local].bank&128)note=state[local].program&127;
            else {
                if((symbol&15)>12)fail("Invalid HPS note");
                note=36+((symbol>>4)&3)*12+(symbol&15)+state[local].octave*12;
                note=std::max(0,std::min(127,note));
            }
            gateEvent(song,time,base+local,note,audio?100:127,gate,gateBase);
        } else {
            int control=r.get();if(!control) {if(r.get()!=0)fail("Invalid HPS end marker");break;}
            int ch=control>>6,group=(control>>4)&3,kind=control&15,value=0;
            if(group==3) {
                value=r.get();
                if(kind==0 && !audio) {state[ch].program=value;hpsProgram(song,time,base+ch,state[ch]);}
                else if(kind==1 && !audio) {state[ch].bank=value;hpsProgram(song,time,base+ch,state[ch]);}
                else if(kind==2 && !audio)state[ch].octave=value<=4?value:(value>=129 && value<=132?128-value:0);
                else if(kind==3 || kind==7 || kind==10 || kind==11)channelEvent(song,time,base+ch,0xb0,kind==3?1:kind,value&127);
                else if(kind==4)channelEvent(song,time,base+ch,0xe0,0,value&127);
                else fail("Unsupported HPS long control");
            } else if(group==2) {
                static const int modulation[16]={0,0,8,16,24,32,40,48,56,64,72,80,96,112,127,127};
                channelEvent(song,time,base+ch,0xb0,1,modulation[kind]);
            } else if(group==1)channelEvent(song,time,base+ch,0xe0,0,std::min(127,kind*8));
            else channelEvent(song,time,base+ch,0xb0,11,kind==1?0:std::min(127,kind*8+15));
        }
    }
    song.duration=std::max(song.duration,time);
}
static bool streamData(Reader w,Song &song,Song::Stream &stream,int format) {
    size_t decoded=0;
    for(std::map<int,Song::Stream>::const_iterator i=song.streams.begin();i!=song.streams.end();++i)decoded+=i->second.pcm.size();
        if(!stream.rate)fail("Stream has zero sampling rate");
        int codec=format&127;stream.channels=format&128?2:1;
        if(codec!=0x20 && codec!=0x01 && codec!=0x11) {song.warnings.push_back("Unsupported stream codec (PCM8 and Yamaha ADPCM4 are rendered).");return false;}
        size_t expansion=codec==0x20?2:1;
        if(w.remaining()>(16*1024*1024-decoded)/expansion)fail("Streams exceed 32 MiB decoded PCM limit");
        if(codec==0x20 && stream.channels==1)stream.pcm=decodeAdpcm(w.take(w.remaining()));
        else if(codec==0x20) {
            // Each byte is one stereo frame: low nibble L, high nibble R.
            // Predictor and step histories must remain independent.
            int predictor[2]={0,0},step[2]={127,127};stream.pcm.reserve(w.remaining()*2);
            while(w.remaining()) {int b=w.get();for(int ch=0;ch<2;++ch)stream.pcm.push_back(adpcmSample((b>>(ch*4))&15,predictor[ch],step[ch]));}
        } else {
            if(w.remaining()%stream.channels)fail("Incomplete stereo PCM8 frame");
            stream.pcm.reserve(w.remaining());
            while(w.remaining()) {int b=w.get();if(codec==0x11)b-=128;else if(b>=128)b-=256;stream.pcm.push_back(short(b*256));}
        }
        if(stream.pcm.empty())fail("Empty stream waveform");
    return true;
}
static void streams(Reader r,Song &song) {
    while(r.remaining()) {
        r.need(8);if(r.v[r.p]!='M' || r.v[r.p+1]!='w' || r.v[r.p+2]!='a')fail("Unknown stream subchunk");
        int id=r.v[r.p+3];r.skip(4);unsigned n=r.be32();r.need(n);Reader w(r.v,r.p,r.p+n);r.skip(n);
        int format=w.get();Song::Stream stream;stream.rate=w.be16();
        if(!id || id>128 || song.streams.count(id))fail("Invalid or duplicate stream ID");
        if(streamData(w,song,stream,format))song.streams[id]=stream;
    }
}
static void audioTrack(Reader chunk,Song &song,int index) {
    if(index>=4)fail("More than four audio tracks are not supported");
    int format=chunk.get();chunk.get();unsigned waveType=chunk.be16();
    int d=timebase(chunk.get()),g=timebase(chunk.get());
    if(format!=0)fail("Unsupported SMAF audio-track format");
    static const int rates[5]={4000,8000,11000,22050,44100};
    int rateIndex=(waveType>>8)&15;if(rateIndex>=5)fail("Invalid audio-track sampling rate");
    int codec=(waveType>>12)&7,bits=((waveType>>4)&15)+1;
    if(codec>1 || (codec==1 && bits!=1) || (codec==0 && bits!=2))fail("Unsupported audio-track codec");
    int normalized=(waveType&0x8000?0x80:0)|(codec==1?0x20:0x01);
    int waveBase=128+index*64,channelBase=32+index*4;
    std::vector<Byte> seq;bool hasSequence=false;
    while(chunk.remaining()) {
        chunk.need(8);bool su=chunk.tag("Atsu"),sq=chunk.tag("Atsq");
        bool wave=chunk.v[chunk.p]=='A' && chunk.v[chunk.p+1]=='w' && chunk.v[chunk.p+2]=='a';
        int waveId=chunk.v[chunk.p+3];chunk.skip(4);unsigned length=chunk.be32();chunk.need(length);
        Reader sub(chunk.v,chunk.p,chunk.p+length);chunk.skip(length);
        if(su)setup(sub,song,true);
        if(sq) {if(hasSequence)fail("Duplicate audio sequence");seq=sub.take(sub.remaining());hasSequence=true;}
        if(wave) {
            if(waveId<1 || waveId>63 || song.streams.count(waveBase+waveId))fail("Invalid or duplicate audio-track waveform");
            Song::Stream stream;stream.rate=rates[rateIndex];stream.audioTrack=true;
            if(streamData(sub,song,stream,normalized))song.streams[waveBase+waveId]=stream;
        }
    }
    if(!hasSequence)fail("Missing Atsq sequence");Reader sequence(seq);hpsSequence(sequence,song,d,g,channelBase,true,waveBase);
}
static unsigned crc16(const std::vector<Byte> &v,size_t size) {
    unsigned crc=65535;
    for(size_t i=0;i<size;++i) {crc^=unsigned(v[i])<<8;for(int j=0;j<8;++j)crc=((crc<<1)^(crc&32768?0x1021:0))&65535;}
    return crc^65535;
}
struct HuffmanNode {
    int child[2],value;
    HuffmanNode() : value(-1) {child[0]=child[1]=-1;}
};
static int huffmanTree(Bits &bits,std::vector<HuffmanNode> &nodes,unsigned depth) {
    if(depth>255 || nodes.size()>=511)fail("Invalid SMAF Huffman tree");
    int index=int(nodes.size());nodes.push_back(HuffmanNode());
    if(bits.get(1)) {
        int left=huffmanTree(bits,nodes,depth+1),right=huffmanTree(bits,nodes,depth+1);
        nodes[index].child[0]=left;nodes[index].child[1]=right;
    } else nodes[index].value=bits.get(8);
    return index;
}
static std::vector<Byte> decompressSequence(Reader r) {
    unsigned length=r.be32();
    if(length>16*1024*1024)fail("SMAF Huffman sequence exceeds 16 MiB");
    std::vector<Byte> out;out.reserve(length);if(!length)return out;
    Bits bits(r);std::vector<HuffmanNode> nodes;nodes.reserve(511);huffmanTree(bits,nodes,0);
    for(unsigned i=0;i<length;++i) {
        int node=0;
        while(nodes[node].value<0)node=nodes[node].child[bits.get(1)];
        out.push_back(Byte(nodes[node].value));
    }
    return out;
}
static void smaf(Reader r,Song &song) {
    r.skip(4);unsigned size=r.be32();if(size>r.remaining() || size<2)fail("SMAF root size mismatch");
    if(size<r.remaining()) {
        // Some real MMFs append an extra checksum or carrier metadata. The
        // declared MMMD boundary, including its own CRC, remains authoritative.
        r.end=r.p+size;song.warnings.push_back("Trailing data outside the MMMD chunk is ignored.");
    }
    unsigned crc=(unsigned(r.v[r.end-2])<<8)|r.v[r.end-1];
    if(crc16(r.v,r.end-2)!=crc)fail("SMAF CRC mismatch");r.end-=2;int scores=0,audios=0;bool mobile=false;
    bool hasPhrase=false;unsigned phraseStart=0,phraseStop=0;int phraseBase=0;
    while(r.remaining()) {
        r.need(8);bool opda=r.tag("OPDA");bool track=r.v[r.p]=='M' && r.v[r.p+1]=='T' && r.v[r.p+2]=='R';
        bool ma5=r.v[r.p+3]>=6;
        bool audio=r.v[r.p]=='A' && r.v[r.p+1]=='T' && r.v[r.p+2]=='R';
        r.skip(4);unsigned n=r.be32();r.need(n);Reader chunk(r.v,r.p,r.p+n);r.skip(n);
        if(opda) {
            while(chunk.remaining()) {
                chunk.need(8);bool phrase=chunk.tag("Pro\x05");chunk.skip(4);
                unsigned length=chunk.be32();chunk.need(length);Reader info(chunk.v,chunk.p,chunk.p+length);chunk.skip(length);
                if(phrase && length==12 && info.be32()==0 && !hasPhrase) {
                    phraseStart=info.be32();phraseStop=info.be32();hasPhrase=true;
                }
            }
            continue;
        }
        if(audio) {audioTrack(chunk,song,audios++);continue;}
        if(!track)continue;
        song.profile=ma5?7:6;
        int format=chunk.get();chunk.get();int d=timebase(chunk.get()),g=timebase(chunk.get());
        if(format==0) {if(mobile || scores>=4)fail("Unsupported combination of SMAF score tracks");}
        else if(format==1 || format==2) {if(scores)fail("Multiple Mobile Standard score tracks are not supported");mobile=true;}
        else fail("Unsupported SMAF score format");
        if(ma5 && format!=0)phraseBase=d;
        int channelBase=scores++*4;
        unsigned status[16]={0};
        if(format==0) {
            unsigned packed=chunk.be16();
            for(int ch=0;ch<4;++ch)status[ch]=(packed>>(12-ch*4))&15;
        } else for(int ch=0;ch<16;++ch)status[ch]=chunk.get();
        for(int ch=0;ch<(format==0?4:16);++ch) {
            // After setup resets, but before any time-zero score notes.
            Event e;e.kind=Event::DeviceInit;e.channel=channelBase+ch;
            e.a=format==0?(status[ch]&4?2:0):((status[ch]>>4)&3);add(song,e);
        }
        // Setup must be applied before notes, independent of physical chunk order.
        std::vector<Byte> seq;bool hasSeq=false;int streamMode=-1,seekStart=-1,seekStop=-1;
        while(chunk.remaining()) {
            chunk.need(8);bool su=chunk.tag("Mtsu"),sq=chunk.tag("Mtsq"),stream=chunk.tag("Mtsp"),seek=chunk.tag("MspI");
            chunk.skip(4);unsigned length=chunk.be32();chunk.need(length);Reader sub(chunk.v,chunk.p,chunk.p+length);chunk.skip(length);
            if(su)setup(sub,song,format==0,&streamMode);
            if(format!=0 && seek && length==16) {
                // Common MspI st:<BE32>,sp:<BE32>, form. Offsets refer to
                // event boundaries in the decoded Mobile sequence, not time.
                if(sub.get()=='s' && sub.get()=='t' && sub.get()==':') {
                    unsigned st=sub.be32();int comma=sub.get();
                    if(comma==',' && sub.get()=='s' && sub.get()=='p' && sub.get()==':') {
                        unsigned sp=sub.be32();if(sub.get()==',' && st<=0x7fffffff && sp<=0x7fffffff) {seekStart=int(st);seekStop=int(sp);}
                    }
                }
            }
            if(sq) {if(hasSeq)fail("Duplicate score sequence");seq=sub.take(sub.remaining());hasSeq=true;}
            if(stream && length)streams(sub,song);
        }
        if(!hasSeq)fail("Missing Mtsq sequence");
        if(streamMode==0)for(std::map<int,Song::Stream>::iterator i=song.streams.begin();i!=song.streams.end();++i)
            if(!i->second.audioTrack)i->second.enabled=false;
        if(format==1) {Reader compressed(seq);std::vector<Byte> decoded=decompressSequence(compressed);seq.swap(decoded);}
        Reader sr(seq);if(format==0)hpsSequence(sr,song,d,g,channelBase,false,0);else sequence(sr,song,d,g,ma5,seekStart,seekStop);
    }
    if(!scores && !audios)fail("No supported SMAF track found");
    if(hasPhrase && phraseBase && song.loopEnd<=song.loopStart) {
        double start=double(phraseStart)*phraseBase/1000.0,stop=double(phraseStop)*phraseBase/1000.0;
        if(stop>start && stop<=song.duration+0.000001) {song.loopStart=start;song.loopEnd=stop;}
        else song.warnings.push_back("Invalid Mobile SMAF Pro05 phrase range ignored.");
    }
}
static bool eventLess(const Event &a,const Event &b) {return a.time<b.time || (a.time==b.time && (a.setup!=b.setup?a.setup:a.order<b.order));}
static void smf(Reader r,Song &song) {
    r.skip(4);unsigned header=r.be32();if(header<6)fail("Invalid MIDI header");r.need(header);
    int format=r.be16(),tracks=r.be16(),division=r.be16();r.skip(header-6);
    if(format>1 || !tracks || (format==0 && tracks!=1))fail("Only MIDI format 0 and 1 are supported");
    if(!division || division&32768)fail("SMPTE MIDI timing is not implemented");
    double endTicks=0;
    for(int track=0;track<tracks;++track) {
        if(!r.tag("MTrk"))fail("Missing MIDI track");r.skip(4);unsigned n=r.be32();r.need(n);Reader tr(r.v,r.p,r.p+n);r.skip(n);
        double ticks=0;int running=0;bool ended=false;
        while(tr.remaining()) {
            ticks+=tr.vlq();Event e;e.time=ticks;int s=tr.get();
            if(s<128) {if(!running)fail("MIDI data without running status");--tr.p;s=running;}
            if(s<240)running=s;else running=0;e.status=s;
            if(s==255) {
                int type=tr.get();unsigned length=tr.vlq();std::vector<Byte> payload=tr.take(length);
                if(type==81) {if(length!=3)fail("Invalid MIDI tempo");e.a=(payload[0]<<16)|(payload[1]<<8)|payload[2];if(!e.a)fail("Zero MIDI tempo");add(song,e);}
                if(type==47) {if(length)fail("Invalid MIDI end marker");ended=true;break;}
            } else if(s==240 || s==247) {
                unsigned length=tr.vlq();e.data=tr.take(length);e.kind=Event::Exclusive;
                if(s==240)add(song,e);else song.warnings.push_back("MIDI escaped/continued SysEx is not interpreted.");
            } else if(s>=128 && s<240) {
                e.a=tr.get();e.b=(s&240)==192 || (s&240)==208?0:tr.get();
                if(e.a>127 || e.b>127)fail("Invalid MIDI data byte");add(song,e);
            } else fail("Invalid event in MIDI track");
        }
        if(!ended)fail("MIDI track has no end marker");endTicks=std::max(endTicks,ticks);
    }
    std::stable_sort(song.events.begin(),song.events.end(),eventLess);
    double previous=0,seconds=0,tempo=500000;std::vector<Event> result;
    for(size_t i=0;i<song.events.size();++i) {
        Event e=song.events[i];double tick=e.time;seconds+=(tick-previous)*tempo/(division*1000000.0);previous=tick;
        if(seconds>3600)fail("Song exceeds one hour");
        if(e.status==255)tempo=e.a;else {e.time=seconds;result.push_back(e);}
    }
    song.duration=seconds+(endTicks-previous)*tempo/(division*1000000.0);
    if(song.duration>3600)fail("Song exceeds one hour");song.events.swap(result);
}
void loadSong(const char *path,Song &song) {
    loadSongData(readFile(path),song);
}
void loadSongData(const std::vector<Byte> &bytes,Song &song) {
    Reader r(bytes);Song result;
    if(r.tag("MMMD"))smaf(r,result);else if(r.tag("MThd"))smf(r,result);else fail("Expected SMAF MMMD or Standard MIDI MThd signature");
    if(result.duration>3600)fail("Song exceeds one hour");
    std::stable_sort(result.events.begin(),result.events.end(),eventLess);song=result;
}
#include "midi_convert.inc"
}
