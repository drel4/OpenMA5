// Included inside formats.cpp's namespace to share the bounded readers,
// parameter validators, SMF tempo parser and SMAF CRC implementation.
struct ConvertVoice {int type;std::vector<Byte> params;};
typedef std::map<unsigned,ConvertVoice> ConvertVoices;
static unsigned convertKey(int msb,int lsb,int program,int note) {
    return (unsigned(msb)<<24)|(unsigned(lsb)<<16)|(unsigned(program)<<8)|unsigned(msb==125?note:255);
}
static void convertBe32(std::vector<Byte> &out,unsigned n) {
    out.push_back(Byte(n>>24));out.push_back(Byte(n>>16));out.push_back(Byte(n>>8));out.push_back(Byte(n));
}
static void convertVlq(std::vector<Byte> &out,unsigned n) {
    if(n>0xfffffff)fail("Conversion VLQ overflow");
    Byte bytes[4];int count=0;bytes[count++]=Byte(n&127);
    while(n>>=7)bytes[count++]=Byte(128|(n&127));
    while(count)out.push_back(bytes[--count]);
}
static void convertChunk(std::vector<Byte> &out,const char *tag,const std::vector<Byte> &body) {
    out.insert(out.end(),tag,tag+4);convertBe32(out,unsigned(body.size()));out.insert(out.end(),body.begin(),body.end());
}
static std::vector<Byte> convertPack7(const std::vector<Byte> &data) {
    std::vector<Byte> out;
    for(size_t i=0;i<data.size();i+=7) {
        size_t end=std::min(i+7,data.size());Byte high=0;
        for(size_t j=i;j<end;++j)high|=Byte((data[j]>>7)<<(6-(j-i)));
        out.push_back(high);for(size_t j=i;j<end;++j)out.push_back(data[j]&127);
    }
    return out;
}
static std::vector<Byte> convertPrefix(int version,int command) {
    std::vector<Byte> out;out.push_back(67);out.push_back(121);out.push_back(Byte(version));out.push_back(127);out.push_back(Byte(command));return out;
}
static void convertSysex(std::vector<Byte> &out,std::vector<Byte> body) {
    body.push_back(247);out.push_back(240);convertVlq(out,unsigned(body.size()));out.insert(out.end(),body.begin(),body.end());
}
static void convertBank(const char *path,ConvertVoices &voices,std::map<int,std::vector<Byte> > &waves) {
    std::vector<Byte> bytes=readFile(path);Reader r(bytes);bool vm3=r.tag("FMM3");
    if(!vm3 && !r.tag("VOM5"))fail("Conversion bank must be VM3 or VM5");
    r.skip(4);unsigned size=r.be32();r.need(size);size_t end=r.p+size;
    Reader vr(bytes,r.p,end);r.p=end;
    while(vr.remaining()) {
        vr.skip(2);if(!vm3)vr.skip(16);unsigned n=vr.get();vr.need(n);Reader v(bytes,vr.p,vr.p+n);vr.skip(n);
        int msb=v.get(),lsb=v.get(),program=v.get(),note=v.get(),kind=v.get();
        if(msb>127 || lsb>127 || program>127 || note>127 || kind>(vm3?1:3))fail("Invalid conversion bank voice address/type");
        if(vm3)v.skip(16);size_t start=v.p;Patch p;
        if(kind>=2)v.skip(27);
        if(kind==0 || kind==2) {v.get();fmParams(v,p);}else pcmParams(v,p);
        ConvertVoice voice;voice.type=kind;voice.params.assign(bytes.begin()+start,bytes.begin()+v.p);
        voices[convertKey(msb,lsb,program,note)]=voice;
    }
    while(r.remaining()) {
        r.need(8);bool wave=r.tag("WVM3") || r.tag("WVM5"),w5=r.tag("WVM5");r.skip(4);unsigned n=r.be32();r.need(n);
        Reader w(bytes,r.p,r.p+n);r.skip(n);if(!wave)continue;
        while(w.remaining()) {
            int id=w.get();w.skip(16);unsigned length=w.be16();if(id>127)fail("Invalid conversion bank wave ID");
            if(w5) {w.get();if(length==1)fail("Invalid conversion bank empty wave");if(length)--length;}
            std::vector<Byte> data=w.take(length);if(length)waves[id]=data;
        }
    }
}
static int convertSelect(const std::set<int> &choices,int requested) {
    if(requested>=0)return requested;
    if(choices.empty() || choices.count(0))return 0;
    if(choices.size()==1)return *choices.begin();
    fail("Bank has multiple user slots; select --bank-lsb and/or --drum-kit explicitly");return 0;
}
struct ConvertEvent {
    unsigned tick,gate;int status,a,b;bool note;std::vector<Byte> data;
    ConvertEvent(unsigned t,int s,int x,int y=0) : tick(t),gate(0),status(s),a(x),b(y),note(false) {}
};
static void convertControl(std::vector<ConvertEvent> &out,unsigned tick,int ch,int type,int a,int b=0) {
    out.push_back(ConvertEvent(tick,type|ch,a,b));
}
static void convertInitial(std::vector<ConvertEvent> &out,unsigned tick,int lsb,int kit,int version) {
    if(version==6) {
        // Legacy voice levels assume the normal MA master setting. A setup
        // command is ignored by the original loader: this MUST be timed, and
        // repeated after a GM reset (which restores a different master).
        ConvertEvent master(tick,240,0);master.data=convertPrefix(version,0);
        master.data.push_back(100);master.data.push_back(247);out.push_back(master);
    }
    for(int ch=0;ch<16;++ch) {
        convertControl(out,tick,ch,0xb0,0,ch==9?125:124);
        convertControl(out,tick,ch,0xb0,32,ch==9?0:lsb);
        convertControl(out,tick,ch,0xc0,ch==9?kit:0);
    }
}
// Exclusive creation prevents output/input aliases, existing files and races
// from truncating user data. Only a newly created partial output is removed.
static void convertWrite(const char *path,const std::vector<Byte> &bytes) {
#ifdef _WIN32
    int fd=_open(path,_O_WRONLY|_O_CREAT|_O_EXCL|_O_BINARY,_S_IREAD|_S_IWRITE);
    if(fd<0)fail("Cannot create MMF output (already exists or path is unwritable)");
    FILE *f=_fdopen(fd,"wb");if(!f) {_close(fd);std::remove(path);fail("Cannot open MMF output stream");}
#else
    int fd=open(path,O_WRONLY|O_CREAT|O_EXCL,0666);
    if(fd<0)fail("Cannot create MMF output (already exists or path is unwritable)");
    FILE *f=fdopen(fd,"wb");if(!f) {close(fd);std::remove(path);fail("Cannot open MMF output stream");}
#endif
    bool ok=std::fwrite(&bytes[0],1,bytes.size(),f)==bytes.size();
    if(std::fclose(f))ok=false;
    if(!ok) {std::remove(path);fail("Cannot write MMF output");}
}
Song convertMidi(const char *input,const char *output,int target,const char *bank,int melodicLsb,int drumKit) {
    if(!input || !output || (target!=3 && target!=5) || melodicLsb < -1 || melodicLsb>127 || drumKit < -1 || drumKit>127)
        fail("Invalid conversion options (target MA3/MA5; selectors auto or 0..127)");
    std::vector<Byte> midi=readFile(input);Reader mr(midi);if(!mr.tag("MThd"))fail("--convert requires a Standard MIDI file, not MMF/audio");
    Song source;loadSongData(midi,source);int version=target==3?6:7;
    ConvertVoices voices;std::map<int,std::vector<Byte> > waves;
    if(bank && *bank)convertBank(bank,voices,waves);
    std::set<int> melodicChoices,drumChoices;
    for(ConvertVoices::const_iterator i=voices.begin();i!=voices.end();++i) {
        int msb=int(i->first>>24),lsb=int((i->first>>16)&255),program=int((i->first>>8)&255);
        if(msb==124)melodicChoices.insert(lsb);if(msb==125 && lsb==0)drumChoices.insert(program);
    }
    int selectedLsb=convertSelect(melodicChoices,melodicLsb),selectedKit=convertSelect(drumChoices,drumKit);
    int msb[16],lsb[16],program[16];
    for(int ch=0;ch<16;++ch) {msb[ch]=ch==9?125:124;lsb[ch]=ch==9?0:selectedLsb;program[ch]=ch==9?selectedKit:0;}
    std::vector<ConvertEvent> events;convertInitial(events,0,selectedLsb,selectedKit,version);
    std::deque<size_t> pending[16][128];std::set<unsigned> used;bool bendLoss=false,skippedSysex=false,bankLoss=false,unclosed=false;
    // The original MA loader rejects 1/2 ms Mobile timebases; use 4 ms.
    unsigned endTick=std::max(1u,unsigned(std::floor(source.duration*250+.5)));
    for(size_t i=0;i<source.events.size();++i) {
        const Event &e=source.events[i];unsigned tick=unsigned(std::floor(e.time*250+.5));int ch=e.status&15,kind=e.status&240;
        if(e.kind==Event::Exclusive) {
            bool gm=e.data.size()==5 && e.data[0]==126 && e.data[1]==127 && e.data[2]==9 && e.data[3]==1 && e.data[4]==247;
            bool volume=e.data.size()==7 && e.data[0]==127 && e.data[1]==127 && e.data[2]==4 && e.data[3]==1 && e.data[4]<128 && e.data[5]<128 && e.data[6]==247;
            if(!gm && !volume) {skippedSysex=true;continue;}
            ConvertEvent ex(tick,240,0);ex.data=e.data;events.push_back(ex);
            if(gm) {
                for(int c=0;c<16;++c) {
                    for(int n=0;n<128;++n)while(!pending[c][n].empty()) {
                        size_t on=pending[c][n].front();pending[c][n].pop_front();events[on].gate=std::max(1u,tick-events[on].tick);
                    }
                    msb[c]=c==9?125:124;lsb[c]=c==9?0:selectedLsb;program[c]=c==9?selectedKit:0;
                }
                convertInitial(events,tick,selectedLsb,selectedKit,version);
            }
            continue;
        }
        if(kind==0x80 || (kind==0x90 && !e.b)) {
            if(!pending[ch][e.a].empty()) {
                size_t on=pending[ch][e.a].front();pending[ch][e.a].pop_front();events[on].gate=std::max(1u,tick-events[on].tick);
            }
            continue;
        }
        if(kind==0x90) {
            unsigned key=convertKey(msb[ch],lsb[ch],program[ch],e.a);
            if(voices.count(key))used.insert(key);
            else if((msb[ch]==124 && lsb[ch]!=0) || (msb[ch]==125 && (drumKit>=0 || selectedKit!=0)))
                fail("Selected user bank/kit lacks a used instrument or drum key");
            ConvertEvent on(tick,e.status,e.a,e.b);on.note=true;pending[ch][e.a].push_back(events.size());events.push_back(on);continue;
        }
        int a=e.a,b=e.b;
        if(kind==0xb0 && a==0) {
            if(b!=0 && b!=124 && b!=125)bankLoss=true;
            msb[ch]=(b==125 || (ch==9 && b!=124))?125:124;b=msb[ch];
            events.push_back(ConvertEvent(tick,e.status,a,b));
            lsb[ch]=msb[ch]==125?0:selectedLsb;convertControl(events,tick,ch,0xb0,32,lsb[ch]);
            if(msb[ch]==125 && (drumKit>=0 || selectedKit!=0)) {program[ch]=selectedKit;convertControl(events,tick,ch,0xc0,selectedKit);}
            continue;
        }
        if(kind==0xb0 && a==32) {b=msb[ch]==125?0:(melodicLsb>=0 || b==0?selectedLsb:b);lsb[ch]=b;}
        if(kind==0xc0) {if(msb[ch]==125 && (drumKit>=0 || selectedKit!=0))a=selectedKit;program[ch]=a;}
        if(kind==0xe0 && target==5 && a) {a=0;bendLoss=true;}
        if(kind==0xb0 && (a==120 || a==123)) {
            for(int n=0;n<128;++n)while(!pending[ch][n].empty()) {
                size_t on=pending[ch][n].front();pending[ch][n].pop_front();events[on].gate=std::max(1u,tick-events[on].tick);
            }
        }
        events.push_back(ConvertEvent(tick,e.status,a,b));
    }
    for(int c=0;c<16;++c)for(int n=0;n<128;++n)while(!pending[c][n].empty()) {
        size_t on=pending[c][n].front();pending[c][n].pop_front();events[on].gate=std::max(1u,endTick-events[on].tick);unclosed=true;
    }
    std::vector<Byte> setupBytes;convertSysex(setupBytes,convertPrefix(version,127));std::set<int> neededWaves;
    for(std::set<unsigned>::const_iterator i=used.begin();i!=used.end();++i) {
        const ConvertVoice &voice=voices.find(*i)->second;
        if(target==3 && voice.type>=2)fail("MA3 target cannot represent a used MA5 AL voice; use --target ma5 or a plain FM/PCM bank");
        if(voice.type==1 || voice.type==3) {
            size_t offset=voice.type==3?27:0;const std::vector<Byte> &p=voice.params;
            if(!(p[offset+15]&128))neededWaves.insert(p[offset+15]&127);
        }
        std::vector<Byte> body=convertPrefix(version,1);body.push_back(Byte(*i>>24));body.push_back(Byte(*i>>16));body.push_back(Byte(*i>>8));
        body.push_back(Byte((*i>>24)==125?*i&255:0));body.push_back(Byte(voice.type));
        std::vector<Byte> params=target==3?convertPack7(voice.params):voice.params;
        body.insert(body.end(),params.begin(),params.end());convertSysex(setupBytes,body);
    }
    size_t totalWaveBytes=0;
    for(std::set<int>::const_iterator i=neededWaves.begin();i!=neededWaves.end();++i) {
        std::map<int,std::vector<Byte> >::const_iterator w=waves.find(*i);
        if(w==waves.end())fail("Used PCM voice references a missing embedded waveform");
        if(w->second.size()>32768)fail("Used waveform exceeds 32768-byte SMAF limit");
        totalWaveBytes+=w->second.size();
        std::vector<Byte> body=convertPrefix(version,3);body.push_back(Byte(*i));body.push_back(0);
        std::vector<Byte> params=target==3?convertPack7(w->second):w->second;
        body.insert(body.end(),params.begin(),params.end());convertSysex(setupBytes,body);
    }
    std::vector<Byte> sequenceBytes;unsigned previous=0;
    for(size_t i=0;i<events.size();++i) {
        const ConvertEvent &e=events[i];convertVlq(sequenceBytes,e.tick-previous);previous=e.tick;
        sequenceBytes.push_back(Byte(e.status));
        if(e.status==240) {convertVlq(sequenceBytes,unsigned(e.data.size()));sequenceBytes.insert(sequenceBytes.end(),e.data.begin(),e.data.end());}
        else {
            sequenceBytes.push_back(Byte(e.a));int kind=e.status&240;
            if(kind!=0xc0 && kind!=0xd0)sequenceBytes.push_back(Byte(e.b));
            if(e.note)convertVlq(sequenceBytes,e.gate);
        }
        if(e.note)endTick=std::max(endTick,e.tick+e.gate);
    }
    convertVlq(sequenceBytes,endTick-previous);sequenceBytes.push_back(255);sequenceBytes.push_back(47);sequenceBytes.push_back(0);
    std::vector<Byte> track;track.push_back(2);track.push_back(0);track.push_back(2);track.push_back(2);
    for(int ch=0;ch<16;++ch)track.push_back(1);
    convertChunk(track,"Mtsu",setupBytes);convertChunk(track,"Mtsq",sequenceBytes);
    std::vector<Byte> body,content;content.push_back(0);content.push_back(Byte(target==3?50:52));content.push_back(1);content.push_back(248);content.push_back(0);
    convertChunk(body,"CNTI",content);
    if(target==5) {
        // MA5's original file loader expects phrase start/stop metadata.
        std::vector<Byte> phrase,opda;convertBe32(phrase,0);convertBe32(phrase,0);convertBe32(phrase,endTick);
        convertChunk(opda,"Pro\x05",phrase);convertChunk(body,"OPDA",opda);
    }
    convertChunk(body,target==3?"MTR\x05":"MTR\x06",track);
    static const char magic[]="MMMD";
    std::vector<Byte> result;result.insert(result.end(),magic,magic+4);convertBe32(result,unsigned(body.size()+2));result.insert(result.end(),body.begin(),body.end());
    unsigned crc=crc16(result,result.size());result.push_back(Byte(crc>>8));result.push_back(Byte(crc));
    Song parsed;loadSongData(result,parsed);parsed.warnings.insert(parsed.warnings.end(),source.warnings.begin(),source.warnings.end());
    if(bendLoss)parsed.warnings.push_back("MA5 pitch bend quantized to its 7-bit MSB.");
    if(skippedSysex)parsed.warnings.push_back("Non-GM-reset/non-master-volume MIDI SysEx omitted (device-specific definitions are not converted).");
    if(bankLoss)parsed.warnings.push_back("Non-MA MIDI bank MSBs mapped to the selected MA melodic/drum bank; variations are not reproduced.");
    if(unclosed)parsed.warnings.push_back("Unclosed MIDI notes gated at end of song.");
    if(totalWaveBytes>32768)parsed.warnings.push_back("Embedded sample total exceeds 32 KiB; check target device wave RAM capacity.");
    parsed.warnings.push_back("Mobile Standard SMAF: 4 ms timing; all notes retained (target hardware may cut notes when its voice limit is exceeded).");
    convertWrite(output,result);return parsed;
}
