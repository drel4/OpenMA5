#include "openma5.h"
#include <cmath>
#include <algorithm>
#include <stdexcept>

namespace openma5 {
struct SharedPcm::Storage {
    unsigned refs;
    size_t length;
    double peak;
    std::vector<short> samples;
    explicit Storage(const std::vector<short> &source) : refs(1),length(source.size()),peak(0) {
        samples.reserve(length+1);samples.assign(source.begin(),source.end());
        for(size_t i=0;i<length;++i)peak=std::max(peak,std::fabs(source[i]/32768.0));
        // Guard frame for Yamaha's accepted one-frame EP overhang. It is not
        // part of the reported sample length, and costs no per-note allocation.
        if(length)samples.push_back(samples.back());
    }
};
SharedPcm::SharedPcm() : storage_(NULL) {}
SharedPcm::SharedPcm(const std::vector<short> &samples) : storage_(samples.empty()?NULL:new Storage(samples)) {}
SharedPcm::SharedPcm(const SharedPcm &other) : storage_(other.storage_) {if(storage_)++storage_->refs;}
void SharedPcm::release() {if(storage_ && !--storage_->refs)delete storage_;}
SharedPcm::~SharedPcm() {release();}
SharedPcm &SharedPcm::operator=(const SharedPcm &other) {
    Storage *next=other.storage_;if(next)++next->refs;release();storage_=next;return *this;
}
size_t SharedPcm::size() const {return storage_?storage_->length:0;}
const short *SharedPcm::data() const {return storage_?&storage_->samples[0]:NULL;}
double SharedPcm::peak() const {return storage_?storage_->peak:0;}
#include "gain_response.inc"
#include "legacy_gain_response.inc"
#include "system_expression.inc"
#include "al_coefficients.inc"
#include "hps_gain_response.inc"
#include "fm_pitch_profiles.inc"
static const double pi = 3.14159265358979323846;
static int alLimit(int value) {return std::max(-524288,std::min(524287,value));}
static int alMultiply(int a,int b) {return int((static_cast<long long>(a)*b)>>13);}
AlFilter::AlFilter() : parameters_(NULL),band_(0),low_(0),stage_(0),value_(0),key_(0),resonance_(0),brightness_(-1),controlResonance_(-1),rateIndex_(3),noiseTarget_(0),noiseValue_(0),noiseStep_(0),sampleRate_(48000),phase_(0),phaseStep_(0),random_(0),noise_(false) {
    for(int i=0;i<5;++i)levels_[i]=0;for(int i=0;i<4;++i)rates_[i]=0;
}
void AlFilter::start(const unsigned char *data,unsigned fs,int note,unsigned clock,int brightness,int resonance) {
    parameters_=data;sampleRate_=fs;rateIndex_=fs==22050?0:(fs==32000?1:(fs==44100?2:3));
    key_=(data[26]&1)?alKey[std::max(0,std::min(127,note))]:alKey[0];
    double scale=(fs==22050 || fs==32000 || fs==44100 || fs==48000)?1:48000.0/fs;
    for(int i=0;i<4;++i)rates_[i]=int(alRates[rateIndex_][data[12+i]&31]*scale);
    noise_=(data[16]&8)!=0;phaseStep_=unsigned(alLfoRates[rateIndex_][data[16]&7]*scale)*(noise_?2:1);
    phase_=((data[25]&64) && !noise_)?0:clock*phaseStep_;
    noiseStep_=int(alRates[rateIndex_][31]*scale);noiseTarget_=noiseValue_=0;random_=0;
    band_=low_=0;stage_=2;brightness_=controlResonance_=-1;controls(brightness,resonance);
}
void AlFilter::controls(int brightness,int resonance) {
    if(!parameters_ || (brightness_==brightness && controlResonance_==resonance))return;
    brightness_=brightness;controlResonance_=resonance;
    for(int i=0;i<5;++i) {
        int level=((parameters_[2+i*2]&63)<<7)|(parameters_[3+i*2]&127);
        if(i==3)level+=alController[brightness]*128;
        levels_[i]=std::max(8,std::min(8184,level+key_))*131072;
    }
    int index=std::max(0,std::min(31,(parameters_[1]&31)+alController[resonance]/2));
    resonance_=int(alResonance[index]);
}
void AlFilter::release() {if(parameters_ && stage_!=0)stage_=1;}
void AlFilter::envelope() {
    if(stage_==2) {value_=levels_[0];stage_=3;return;}
    if(stage_==3 || stage_==4) {
        int step=rates_[stage_-3],target=levels_[stage_-2];
        if(step) {
            if(value_<target) {value_+=step;if(value_>=target)++stage_;}
            else if(value_>target) {value_-=step;if(value_<=target)++stage_;}
            else ++stage_;
        }
    } else if(stage_==5 || stage_==1) {
        int target=levels_[stage_==5?3:4],step=rates_[stage_==5?2:3];
        if(value_<target)value_+=step;else if(value_>target)value_-=step;
    }
}
double AlFilter::process(double sample) {
    if(!parameters_)return sample;
    unsigned before=phase_;bool begin=stage_==2;envelope();if(!begin)phase_+=phaseStep_;
    int depth=(parameters_[16]>>4)&7;long long cutoff=value_;
    if(noise_) {
        if(phase_<before && depth) {
            unsigned old=random_;random_=(((old>>29)^old)>>2 | unsigned(old==0)) + old*2;
            noiseTarget_=int(static_cast<short>(old>>16))*(1<<(depth+7));
        }
        if(noiseValue_<noiseTarget_)noiseValue_+=noiseStep_;else noiseValue_-=noiseStep_;
        cutoff+=noiseValue_;
    } else cutoff+=static_cast<long long>(alLfo[depth][phase_>>20])*131072;
    int index=std::max(8,std::min(8184,int(cutoff>>17)));
    int f=alCutoff[rateIndex_][index];
    if(sampleRate_!=22050 && sampleRate_!=32000 && sampleRate_!=44100 && sampleRate_!=48000)
        f=std::min(16000,int(f*48000.0/sampleRate_));
    int input=int(std::max(-32768.0,std::min(32767.0,sample*32768)));
    int high=alLimit(alMultiply(resonance_,band_)+(input>>1));
    int sum=alLimit(low_+high);
    band_=alLimit(band_+alMultiply(-f,sum));
    low_=alLimit(low_+alMultiply(band_,f));
    return std::max(-32768,std::min(32767,low_*2))/32768.0;
}
// Recovered by chromatic single-carrier renders, independently cross-checked
// through packed MMF and expanded live MIDI. Not equal-tempered 440 Hz math:
// note 69 / MUL=1 is 878.90625 Hz on the measured MA5 build at 48 kHz.
static int melodicPitchProfile(int program) {
    if(program>=115 && program<=117)return program-114;
    if(program==118 || program==119)return 4;
    if(program==122 || program==127)return 5;
    if(program==123 || program==126)return 6;
    if(program==124 || program==125)return 7;
    return 0;
}
static int fmPitchCode(int note,int &block,int octave,int profile=0) {
    static const int fnum[12]={714,756,801,849,900,953,1010,1070,1134,1200,1272,1348};
    if(profile) {
        // SMW selects a program-specific key response even for user FM voices.
        // Keep the word's original block, then apply the normal hardware BO.
        int word=fmProgramPitch[profile-1][std::max(0,std::min(127,note))];
        block=std::max(0,std::min(7,(word>>10)+1-octave));return word&1023;
    }
    // SMW first bounds the MIDI FNUM/block. The HW voice then adds BO's
    // {+1,0,-1,-2} block offset and clamps AGAIN, rather than transposing MIDI.
    int value=fnum[note%12];block=note/12-2;
    if(block<0) {int shift=-block;value=(value+(1<<(shift-1)))>>shift;block=0;}
    if(value>1023) {value/=2;++block;}
    block=std::max(0,std::min(7,block));
    block=std::max(0,std::min(7,block+1-octave));
    return value;
}
static double fmFrequency(int note,int octave,int profile=0) {int block;int value=fmPitchCode(note,block,octave,profile);return value*(48000.0/1048576.0)*(1<<block);}
static double legacyFrequency(int raw,int octave) {
    int value=raw&1023;if(!value)return 0;
    // Native legacy direct-pitch path uses a different input scale than MIDI.
    // Controlled raw-word sweeps verify this conversion and rounded rollover.
    int block=(raw>>10)&7;value=((value+2)*33)>>5;
    if(value>1023) {value=(value+1)>>1;++block;}
    block=std::min(7,block);block=std::max(0,std::min(7,block+1-octave));
    return value*(48000.0/1048576.0)*(1<<block);
}
static const double fmMultiple[16]={.5,1,2,3,4,5,6,7,8,9,10,10,12,12,15,15};
static const double feedbackScale[8]={0,1.0/256,1.0/128,1.0/64,1.0/32,1.0/16,1.0/8,1.0/4};
static double fmDetuneHz(int note,int detune,int octave,int profile=0) {
    // Key-code-indexed Hz offsets, hypothesized from native rate setup and
    // verified with signed DT sweeps across five octaves. Applied BEFORE MUL.
    static const unsigned char hundredths[3][32]={
        {0,0,0,0,5,5,5,5,5,5,5,5,9,9,9,9,9,14,14,14,18,18,18,23,23,27,27,32,37,37,37,37},
        {5,5,5,5,9,9,9,9,9,14,14,14,18,18,18,23,23,27,27,32,37,37,41,46,50,55,59,64,73,73,73,73},
        {9,9,9,9,14,14,14,14,18,18,18,23,23,28,28,32,37,37,41,46,50,55,59,64,73,78,87,91,100,100,100,100}};
    int depth=detune&3;if(!depth)return 0;int block;int code=fmPitchCode(note,block,octave,profile)>>6;
    int fraction=code<7?0:(code==7?1:(code==8?2:3));
    int key=std::max(0,std::min(31,block*4+fraction));
    return hundredths[depth-1][key]*(detune&4?-.01:.01);
}
static double triangle(double t) {
    return t<.25?4*t:(t<.75?2-4*t:4*t-4);
}
// Analytic reconstructions verified against low-frequency, AR0-modulator
// isolation renders. No waveform/ROM sample tables are copied from Yamaha.
static double fmWaveform(int wave,double t) {
    if(wave==15 || wave==23 || wave==31)return 0; // external wave RAM: not loaded
    if(wave==6)return t<.5?1:-1;
    if(wave==7)return t<.5?std::pow(2.0,-32*t):-std::pow(2.0,-32*(1-t));
    if(wave==14)return t<.5?1:0;
    if(wave==22)return std::fmod(t,.5)<.25?1:0;
    if(wave==30)return t<.25?1:0;
    if(wave==27)return t<.125?2*t:(t>=.5 && t<.75?4*(t-.5):0);
    if(wave>=24) {
        if(wave==24)return t<.5?2*t:2*t-2;
        if(wave==25)return t<.5?2*t:0;
        if(wave==26)return std::fmod(2*t,1.0);
        if(wave==28)return t<.5?(t<.25?4*t:4*t-2):0;
        return t<.5?std::fmod(4*t,1.0):0; // 29
    }
    int shape=wave&7;bool tri=wave>=16;
    double base=tri?triangle(t):std::sin(2*pi*t),value=base;
    if(shape==1)value=t<.5?base:0;
    else if(shape==2)value=std::fabs(base);
    else if(shape==3)value=std::fmod(t,.5)<.25?std::fabs(base):0;
    else if(shape==4 || shape==5) {
        value=t<.5?(tri?triangle(2*t):std::sin(4*pi*t)):0;
        if(shape==5)value=std::fabs(value);
    }
    if(wave>=8 && wave<14)value=std::max(-1.0,std::min(1.0,value*std::sqrt(2.0)));
    return value;
}
// Measured 0.5 dB attenuation steps, relative to velocity 127. This compact
// response data is from controlled output, not extracted waveform/ROM assets.
static double fmVelocityGain(int velocity) {
    static const unsigned char halfDb[128]={
        255,138,138,138,102,102,102,102,85,85,85,85,74,74,74,74,
        66,66,66,66,59,59,59,59,54,54,54,54,49,49,49,49,
        45,45,45,45,41,41,41,41,38,38,38,38,35,35,35,35,
        32,32,32,32,29,29,29,29,27,27,27,27,24,24,24,22,
        22,22,22,22,22,20,20,20,20,18,18,16,16,16,16,15,
        15,15,15,15,13,13,13,13,13,12,12,12,10,10,10,10,
        10,9,9,9,7,7,7,6,6,6,6,6,6,5,5,5,
        3,3,3,2,2,2,2,1,1,1,1,1,1,1,0,0};
    return velocity?std::pow(10.0,-halfDb[velocity]/40.0):0;
}
static double fmControllerGain(int value,bool expression) {
    (void)expression;
    return modernControllerLevels[modernControllerIndex[value][127]];
}
static double fmPanGain(int position) {
    static const double curve[9]={1,.97858,.91721,.81012,.70779,.54626,.3585,.1569,0};
    if(position>=127)return 0;if(position<=0)return 1;
    int i=position/16;double t=double(position-i*16)/(i==7?15:16);
    return curve[i]+t*(curve[i+1]-curve[i]);
}
static double pcmInstrumentPan(int position) {
    static const unsigned char halfDb[32]={0,0,0,0,0,1,1,1,1,2,2,3,3,4,5,6,6,7,9,10,11,13,14,16,18,21,24,28,33,40,52,192};
    return position>=31?0:std::pow(10.0,-halfDb[position]/40.0);
}
static double ma3VelocityGain(int value,bool fm) {
    static const int x[5]={0,16,64,100,127};
    static const double pcm[5]={0,.1495,.56224,.84129,1};
    static const double synth[5]={0,.16731,.56185,.84123,1};
    const double *y=fm?synth:pcm;
    for(int i=1;i<5;++i)if(value<=x[i])return y[i-1]+(y[i]-y[i-1])*(value-x[i-1])/(x[i]-x[i-1]);
    return 1;
}
static double masterGain(int value,int profile,bool pcm) {
    if(value<0)return 1;
    if(profile!=6)return fmControllerGain(value,false)/fmControllerGain(100,false);
    static const int x[10]={0,16,32,48,64,80,96,100,112,127};
    static const double fm[10]={.003726,.124907,.530406,1,1.884391,2.819519,4.219567,4.469506,5.960447,7.504377};
    static const double wave[10]={.0011,.14106,.50111,1.12209,1.99557,2.3718,2.3718,2.3718,2.3718,2.3718};
    const double *y=pcm?wave:fm;
    for(int i=1;i<10;++i)if(value<=x[i])return y[i-1]+(y[i]-y[i-1])*(value-x[i-1])/(x[i]-x[i-1]);
    return y[9];
}
static int fmKeyCode(int note,int octave,int profile=0) {int block;int fnum=fmPitchCode(note,block,octave,profile);return std::max(0,std::min(31,block*2+(fnum>>9)));}
static int fmRateIndex(int rate,int keyScale) {return rate?std::min(63,rate*4+keyScale):0;}
static double fmAttackStep(int rate,int keyScale,unsigned fs) {
    int index=fmRateIndex(rate,keyScale);if(!index)return 0;if(index>=60)return 1;
    double seconds=3.072*std::pow(2.0,-(index-4)/4)/(1+.25*(index&3));
    if(index>=52)seconds*=.555; // measured fast-attack segment, sub-ms approximation
    return 1/(fs*seconds);
}
static double fmDecayCoefficient(int rate,int keyScale,unsigned fs) {
    int index=std::min(60,fmRateIndex(rate,keyScale));if(!index)return 1;
    double tau=3.89125*std::pow(2.0,-(index-4)/4)/(1+.25*(index&3));
    return std::exp(-1/(fs*tau));
}
static unsigned key(int m, int l, int p, int n) {
    return ((m & 127) << 24) | ((l & 127) << 17) | ((p & 127) << 10) | (n & 255);
}
Operator::Operator() : ar(15),dr(7),sr(0),rr(8),sl(5),tl(0),mul(1),detune(0),wave(0),feedback(0),ksl(0),dam(0),dvb(0),sustain(true),am(false),vib(false),ksr(false),xof(false) {}
Patch::Patch() : type(0),algorithm(0),drumKey(60),rate(16000),loop(0),end(0),wave(0),lfo(0),sourceVersion(7),octave(0),pan(0),pcmFormat(0),rom(false),panEnabled(false),alEnabled(false) {for(int i=0;i<27;++i)alData[i]=0;}
Event::Event() : kind(Midi),time(0),order(0),token(0),status(0),a(0),b(0),channel(-1),setup(false) {}
Synth::Channel::Channel() : msb(0),lsb(0),program(0),volume(100),expression(127),pan(64),bend(8192),range(2),mod(0),rpnMSB(127),rpnLSB(127),rawPitch(-1),rawLow(0),rawHigh(0),lastNote(-1),brightness(64),resonance(64),sustain(false),hps(false),mono(false),deviceFlags(0) {}
Synth::Envelope::Envelope() : level(0),attack(0),decay(0),sustainRate(0),release(0),sustainLevel(0),stage(4) {}
void Synth::Envelope::start(const Operator &o, unsigned fs,int note,bool isFm,int octave,double pcmRate,int pitchProfile) {
    level = o.ar == 15 ? 1 : 0;
    stage = o.ar == 15 ? 1 : 0;
    int key;
    if(isFm) {key=fmKeyCode(note,octave,pitchProfile);if(!o.ksr)key>>=2;}
    else {
        // PCM's rate setup uses the same quantized envelope tables, with the
        // PCM FNUM/block key code always divided by four (HW 100138c0).
        double fixed=pcmRate*65536.0/48000.0;int block=0;
        while(fixed>=4096 && block<7) {fixed*=.5;++block;}
        int fnum=std::max(0,std::min(1023,int(fixed*.5)-1024));
        key=(block*2+(fnum>>9))>>2;
    }
    attack=fmAttackStep(o.ar,key,fs);decay=fmDecayCoefficient(o.dr,key,fs);
    sustainRate=fmDecayCoefficient(o.sr,key,fs);release=fmDecayCoefficient(o.rr,key,fs);
    sustainLevel=std::pow(10.0,-(o.sl==15?93.0:o.sl*3.0)/20.0);
}
double Synth::Envelope::tick() {
    if(stage==0) {level+=attack;if(level>=.999999) {level=1;stage=1;}}
    else if(stage==1) { level*=decay; if(level<=sustainLevel) {level=sustainLevel;stage=2;} }
    else if(stage==2) level*=sustainRate;
    else if(stage==3) level*=release;
    if(stage!=0 && level<.00003) {level=0;stage=4;}
    return level;
}
Synth::Voice::Voice() : active(false),allocated(false),held(false),stream(false),keyReleased(false),audioTrack(false),rawVoice(false),hasLfo(false),alNoise(false),percussion(false),channel(0),note(0),pitchNote(0),velocity(0),profile(7),pcmChannels(1),pitchProfile(0),token(0),age(0),lfoTicks(0),lfoIndex(0),noiseRandom(0),queueAge(0),position(0),velocityGain(0),streamGain(0),masterLevel(1),fixedLeft(1),fixedRight(1),pcmPeak(0),samples(NULL) {
    for(int i=0;i<4;++i) phase[i]=previous[i]=previous2[i]=increment[i]=gain[i]=feedbackGain[i]=0;
}
Synth::Synth(unsigned sampleRate) : rate_(sampleRate),age_(0),missingPcm_(0),unsupportedSysex_(0),fmLimit_(32),pcmLimit_(16),allocationClock_(0),lfo_(0) {
    if(rate_<8000 || rate_>192000) throw std::runtime_error("Sample rate must be 8000..192000");
    for(int wave=0;wave<32;++wave)for(int i=0;i<1024;++i)table_[wave][i]=fmWaveform(wave,double(i)/1024);
    static const double amDepth[4]={1.3,2.8,5.8,11.8},vibDepth[4]={3.4,6.7,13.5,26.8};
    for(int depth=0;depth<4;++depth)for(int i=0;i<1024;++i) {
        double phase=double(i)/1024;
        amTable_[depth][i]=std::pow(10.0,-amDepth[depth]*(phase<.5?2*phase:2-2*phase)/20);
        vibTable_[depth][i]=std::pow(2.0,vibDepth[depth]*triangle(phase)/1200);
    }
    loadBuiltinDrums();loadBuiltinBanks();reset();
}
void Synth::reset() {
    for(int i=0;i<ChannelCount;++i) channels_[i]=Channel();
    for(int i=0;i<VoiceCount;++i) voices_[i]=Voice();
    lfo_=0;frameClock_=0;profile_=7;master_=-1;systemMaster_=-1;streamModes_.clear(); age_=0;allocationClock_=0; missingPcm_=unsupportedSysex_=0;
}
void Synth::setVoiceLimits(unsigned fm,unsigned pcm) {
    if((fm!=16 && fm!=32) || (pcm!=6 && pcm!=7 && pcm!=8 && pcm!=16 && pcm!=32))
        throw std::runtime_error("Voice limits must be FM 16/32 and PCM 6/7/8/16/32");
    fmLimit_=fm;pcmLimit_=pcm;
    for(unsigned i=fm;i<32;++i)voices_[i]=Voice();
    for(unsigned i=pcm;i<32;++i)voices_[PcmBase+i]=Voice();
}
void Synth::saveLoopState(LoopState &state) const {
    for(int ch=0;ch<ChannelCount;++ch) {
        state.channels[ch]=channels_[ch];
        state.channels[ch].deviceNotes.clear(); // gates belong to live playback
    }
    state.profile=profile_;state.master=master_;state.systemMaster=systemMaster_;
    state.streamModes=streamModes_;
}
void Synth::restoreLoopState(const LoopState &state) {
    for(int ch=0;ch<ChannelCount;++ch) {
        // Restoring pedal-up must release sustained notes, not leave a voice
        // held forever after its original score gate has already expired.
        if(channels_[ch].sustain && !state.channels[ch].sustain)
            for(int i=0;i<VoiceCount;++i)if(voices_[i].channel==ch && voices_[i].held)release(voices_[i]);
        std::map<unsigned,int> notes;
        notes.swap(channels_[ch].deviceNotes);
        channels_[ch]=state.channels[ch];
        channels_[ch].deviceNotes.swap(notes);
    }
    profile_=state.profile;master_=state.master;systemMaster_=state.systemMaster;
    streamModes_=state.streamModes;
    // Deliberately keep voices, allocation order, oscillator/filter/LFO phase,
    // decoded waves and stream positions. Only the channel/control context rewinds.
}
int Synth::effectiveExpression(int channel) const {
    const int value=channels_[channel].expression;
    // Native Universal Master Volume reapplies the first 16 channels'
    // expression through its logarithmic control mapper, not a mix multiplier.
    if(systemMaster_<0 || channel>=16)return value;
    unsigned attenuation=masterControlAttenuation[value]+masterControlAttenuation[systemMaster_];
    return masterAttenuationControl[std::min(192u,attenuation)];
}
void Synth::setPatch(int m,int l,int p,int n,const Patch &patch) {
    if(m<0 || m>127 || l<0 || l>127 || p<0 || p>127 || (n!=255 && (n<0 || n>127)) ||
       patch.type<0 || patch.type>1 || patch.algorithm<0 || patch.algorithm>7 || patch.rate<=0 || patch.rate>65535 ||
       patch.loop<0 || patch.end<0 || patch.loop>patch.end || patch.end>65536 || patch.wave<0 || patch.wave>127 || patch.drumKey<0 || patch.drumKey>127 || patch.lfo<0 || patch.lfo>3 || patch.octave<0 || patch.octave>3 || patch.pan<0 || patch.pan>31 || patch.pcmFormat<0 || patch.pcmFormat>3)
        throw std::runtime_error("Invalid patch parameters");
    for(int i=0;i<4;++i) {
        const Operator &o=patch.op[i];
        if(o.ar<0 || o.ar>15 || o.dr<0 || o.dr>15 || o.sr<0 || o.sr>15 || o.rr<0 || o.rr>15 ||
           o.sl<0 || o.sl>15 || o.tl<0 || o.tl>63 || o.mul<0 || o.mul>15 || o.detune<0 || o.detune>7 ||
           o.wave<0 || o.wave>31 || o.feedback<0 || o.feedback>7 || o.ksl<0 || o.ksl>3 || o.dam<0 || o.dam>7 || o.dvb<0 || o.dvb>7)throw std::runtime_error("Invalid FM operator parameters");
    }
    patches_[key(m,l,p,n)]=patch;
}
void Synth::setWave(int id,const std::vector<short> &pcm) {
    waves_[id]=SharedPcm(pcm);encodedWaves_.erase(id);
    for(int format=0;format<4;++format)waveCache_.erase(unsigned(id*4+format));
}
void Synth::setStreams(const std::map<int,Song::Stream> &streams) {
    std::map<int,StreamInfo> next;
    for(std::map<int,Song::Stream>::const_iterator i=streams.begin();i!=streams.end();++i) {
        StreamInfo &s=next[i->first];s.rate=i->second.rate;s.channels=i->second.channels;
        s.audioTrack=i->second.audioTrack;s.enabled=i->second.enabled;s.pcm=SharedPcm(i->second.pcm);
    }
    streams_.swap(next);
}
static double streamVelocityGain(int velocity) {
    return streamVelocityResponse[velocity];
}
static int percussionGroup(int note) {
    // Native MA5 101bc3a0 / 101bc1a0: exclusive groups, not all drum notes.
    if(note==42 || note==44 || note==46)return 1;
    if(note==71 || note==72)return 2;
    if(note==73 || note==74)return 3;
    if(note==78 || note==79)return 4;
    if(note==80 || note==81)return 5;
    return 0;
}
Patch Synth::fallback(int program,bool drum,int note) const {
    // Original, ROM-free starter sounds. These are not the Yamaha GM bank.
    Patch p;p.octave=1;int family=program/8;
    p.op[0].tl=12; p.op[0].mul=2;
    p.op[0].sl=9; p.op[0].dr=9;
    p.op[1].sl=4; p.op[1].dr=6;
    if(family==1) {p.op[0].mul=7;p.op[0].tl=8;p.op[1].sustain=false;}
    if(family==2) {p.algorithm=1;p.op[0].mul=2;p.op[0].tl=8;p.op[0].sl=p.op[1].sl=0;}
    if(family==3 || family==4) {p.op[0].mul=1;p.op[0].tl=8;p.op[0].feedback=3;}
    if(family==5 || family==6) {p.op[0].tl=20;p.op[1].ar=9;p.op[1].sl=0;}
    if(family==7) {p.op[0].mul=1;p.op[0].tl=5;p.op[1].sl=0;}
    if(family>=10) {p.op[0].mul=3;p.op[0].tl=18;p.op[1].ar=10;}
    if(drum) {
        p.op[0].mul=note<40?1:11;p.op[0].tl=0;p.op[0].feedback=7;
        for(int i=0;i<2;++i) {p.op[i].dr=12;p.op[i].sr=12;p.op[i].sl=15;p.op[i].rr=12;p.op[i].sustain=false;}
    }
    return p;
}
void Synth::noteOn(int ch,int note,int velocity,unsigned token) {
    if(!velocity) {noteOff(ch,note,0);return;}
    // Yamaha bank 124 explicitly selects melodic voices, even on MIDI ch10.
    // GM bank 0 retains the conventional channel-10 percussion behavior.
    Channel &c=channels_[ch];
    if(c.deviceFlags)c.deviceNotes[token?token:(0x80000000u|unsigned(note))]=note;
    if(c.mono)for(int i=0;i<VoiceCount;++i)if(voices_[i].channel==ch)voices_[i].active=voices_[i].allocated=false;
    bool drum=c.msb==125 || (ch==9 && c.msb!=124);
    // The native GM percussion channel keeps its standard kit when PC changes
    // (including program 24 in BriBUMER 2). Explicit Yamaha bank 125 still
    // selects its numbered kits; an exact user patch above the alias wins.
    int defaultProgram=drum && c.msb==0?0:c.program;
    for(int i=0;i<VoiceCount;++i)if(voices_[i].active && voices_[i].channel==ch && voices_[i].rawVoice)voices_[i].active=voices_[i].allocated=false;
    c.lastNote=note;
    std::map<unsigned,Patch>::const_iterator found=patches_.find(key(c.msb,c.lsb,c.program,drum?note:255));
    if(found==patches_.end()) found=patches_.find(key(c.msb,c.lsb,c.program,255));
    // Local Yamaha banks use 124/125; make them useful for ordinary GM MIDI.
    if(found==patches_.end() && c.msb==0) found=patches_.find(key(drum?125:124,0,defaultProgram,drum?note:255));
    const bool userPatch=found!=patches_.end();
    bool hasPatch=userPatch;Patch p=hasPatch?found->second:fallback(defaultProgram,drum,note);
    if(!hasPatch) {
        const std::map<unsigned,Patch> &bank=defaults_[profile_==6?0:1];
        std::map<unsigned,Patch>::const_iterator preset=bank.find(key(c.msb,c.lsb,defaultProgram,drum?note:255));
        if(preset==bank.end() && c.msb==0)preset=bank.find(key(drum?125:124,0,defaultProgram,drum?note:255));
        if(preset!=bank.end()) {p=preset->second;hasPatch=true;}
    }
    if(!hasPatch && drum && (c.msb==0 || c.msb==125) && defaultProgram!=1 && defaultProgram<=10) {
        std::map<int,Patch>::const_iterator preset=builtinDrums_.find(note);
        if(preset!=builtinDrums_.end()) {p=preset->second;hasPatch=true;}
    }
    // Factory voices belong to the score/reset profile, not to the VM table's
    // storage representation. MA3 defaults use legacy velocity/controller and
    // latched-master curves for BOTH FM and PCM. Explicit user definitions
    // retain their own version (including decoded VM banks/live API patches).
    if(!userPatch)p.sourceVersion=profile_;
    // Percussion's reserved note ranges select Mwa regardless of kit program.
    // 0..12 -> IDs 1..13; 92..110 -> IDs 14..32. Notes 13..91 remain
    // instruments even when an unrelated Mwa ID with note+1 exists.
    bool audioTrack=ch>=AudioBase;
    int streamId=audioTrack?note+1:(note>=92?note-78:note+1);
    bool stream=audioTrack || (drum && (note<13 || note>=92));
    std::map<int,StreamInfo>::const_iterator audio=streams_.find(streamId);
    if(stream) {
        if(audio!=streams_.end() && !audio->second.enabled)return;
        if((!audioTrack && streamId>32) || audio==streams_.end() || audio->second.pcm.empty() || (audio->second.channels!=1 && audio->second.channels!=2) || audio->second.pcm.size()%audio->second.channels) {++missingPcm_;return;}
        p=Patch();p.type=1;p.rate=audio->second.rate;p.end=int(audio->second.pcm.size()/audio->second.channels);p.loop=p.end;
        p.op[0].ar=15;p.op[0].dr=p.op[0].sr=p.op[0].sl=0;p.op[0].rr=15;
    }
    // Register banks are separate resources. HPS commands address a channel's
    // fixed register slot; modern notes go through the matching FM/PCM pool.
    int first=p.type?PcmBase:0,count=int(p.type?pcmLimit_:fmLimit_);
    bool fixed=c.hps && !stream;
    if(!fixed && !stream)for(int i=0;i<StreamBase;++i) {
        Voice &old=voices_[i];
        if(!old.allocated || old.keyReleased || old.channel!=ch)continue;
        // Replacing a keyed note across synthesis banks keys off its old slot.
        // Percussion groups are scoped to the channel in the recovered modern
        // mode, and release the previous member before allocating the new one.
        bool crossType=old.note==note && old.patch.type!=p.type;
        int group=drum?percussionGroup(note):0;
        if(crossType || (group && old.percussion && percussionGroup(old.note)==group))release(old);
    }
    if(stream) {first=audioTrack?AtrBase+ch-AudioBase:StreamBase;count=audioTrack?1:StreamVoices;}
    else if(fixed) {first+=(ch&15);count=1;}
    int slot=-1;
    if(!fixed && !stream)for(int i=first;i<first+count;++i) {
        const Voice &old=voices_[i];
        if(old.allocated && !old.keyReleased && old.channel==ch && old.note==note) {slot=i;break;}
    }
    if(slot<0) {
        int best=3;
        for(int i=first;i<first+count;++i) {
            const Voice &old=voices_[i];
            int priority=!old.allocated?0:(old.keyReleased?1:2);
            if(slot<0 || priority<best || (priority==best && old.queueAge<voices_[slot].queueAge)) {
                slot=i;best=priority;
            }
        }
    }
    // A still-gated melodic HPS slot updates pitch/level without re-keying its
    // operators. After gate-off, the next note starts a fresh envelope in place.
    Voice previous;
    bool legato=fixed && !drum && voices_[slot].active && !voices_[slot].keyReleased;
    if(legato)previous=voices_[slot];
    Voice &v=voices_[slot];v=Voice();v.patch=p;v.channel=ch;v.note=note;v.pitchNote=drum && hasPatch && !stream?p.drumKey:note;v.velocity=velocity;v.token=token;v.age=++age_;v.queueAge=++allocationClock_;
    if(!drum && !c.hps && !p.type)v.pitchProfile=melodicPitchProfile(c.program);
    v.stream=stream;
    v.percussion=drum;
    v.audioTrack=stream && audio->second.audioTrack;
    v.profile=v.audioTrack?7:(stream?profile_:p.sourceVersion);
    if(!stream)c.rawPitch=-1; // a new score note supplies a fresh MIDI pitch
    v.masterLevel=masterGain(master_,v.profile,p.type!=0);
    v.velocityGain=stream?streamVelocityGain(velocity)*streamVelocityScale:fmVelocityGain(velocity);
    if(v.profile==6)v.velocityGain=ma3VelocityGain(velocity,p.type==0)*(p.type?(stream?1.4722*.19856:.193):.205);
    if(v.audioTrack)v.velocityGain=1; // Atsq has volume controls, not note velocity
    if(stream) {
        // Stream audio does not use the score channel's CC7/11 volume. Its
        // trigger velocity is independent; using instrument gain here pumps
        // clips whenever the score automates an instrument on that channel.
        double gain=2.66*fmControllerGain(100,false);
        std::map<int,int>::const_iterator mode=streamModes_.find(streamId);
        if(mode!=streamModes_.end() && mode->second==2)gain*=std::sqrt(2.0);
        v.streamGain=gain;
    }
    if(p.type==1) {
        if(stream) {v.pcm=audio->second.pcm;v.pcmChannels=audio->second.channels;}
        else if(p.alEnabled && (p.alData[0]&2)) {
            // AL PCM's NG bit selects the hardware noise generator, not ROM.
            v.alNoise=true;v.noiseRandom=0;v.pcmPeak=1;v.patch.loop=0;v.patch.end=1;
        } else {
            const SharedPcm *pcm=NULL;
            if(p.rom)pcm=romWave(p.wave);
            else pcm=ramWave(p.wave,p.pcmFormat);
            // Yamaha accepts the one-frame boundary overhang found in Hello.mmf.
            // Bound padding to one frame; do not hide missing/truncated waves.
            if(!pcm || pcm->empty() || p.end<=0 || size_t(p.end)>pcm->size()+1 || p.loop>p.end) {++missingPcm_;return;}
            v.pcm=*pcm;
            v.pcmPeak=v.pcm.peak();
        }
        v.samples=v.pcm.data();
    }
    v.fixedLeft=pcmInstrumentPan(p.pan);v.fixedRight=pcmInstrumentPan(31-p.pan);
    double pcmRate=p.rate*(stream?1:std::pow(2.0,(v.pitchNote-60)/12.0+(c.bend-8192)/8192.0*c.range/12.0));
    for(int i=0;i<4;++i) {
        bool feedbackNode=i==0 || (i==2 && (p.algorithm==2 || p.algorithm==5));
        v.feedbackGain[i]=feedbackNode?feedbackScale[p.op[i].feedback]:0;
        if(i<(p.algorithm<2?2:4) && (p.op[i].am || p.op[i].vib))v.hasLfo=true;
        v.env[i].start(p.op[i],rate_,v.pitchNote,p.type==0,p.octave,pcmRate,v.pitchProfile);
        static const double keySlope[4]={0,.25,.125,.5};
        double keyDb=p.type?0:keySlope[p.op[i].ksl]*std::max(0,v.pitchNote-12*p.octave-18);
        v.gain[i]=std::pow(10.0,-(p.op[i].tl*.75+keyDb)/20.0);
        if(p.alEnabled)v.al[i].start(v.patch.alData,rate_,note,frameClock_,c.brightness,c.resonance);
    }
    if(legato) {
        for(int op=0;op<4;++op) {
            v.env[op]=previous.env[op];v.phase[op]=previous.phase[op];
            v.previous[op]=previous.previous[op];v.previous2[op]=previous.previous2[op];
            v.al[op]=previous.al[op];
        }
        v.position=previous.position;
        // A mid-gate program/wave change can select a shorter PCM definition.
        // Preserve position only inside the new sample's valid frame range.
        if(p.type && v.position>=v.patch.end) {
            v.position=v.patch.loop<v.patch.end?v.patch.loop+std::fmod(v.position-v.patch.loop,double(v.patch.end-v.patch.loop)):double(v.patch.end-1);
        }
        v.lfoTicks=previous.lfoTicks;v.lfoIndex=previous.lfoIndex;
    }
    v.active=v.allocated=true;
}
void Synth::release(Voice &v) {v.held=false;if(!v.keyReleased)v.queueAge=++allocationClock_;v.keyReleased=true;if(v.stream) {v.active=v.allocated=false;return;}for(int i=0;i<4;++i) {if(v.patch.alEnabled)v.al[i].release();if(v.env[i].stage!=4 && !v.patch.op[i].xof)v.env[i].stage=3;}}
void Synth::noteOff(int ch,int note,unsigned token) {
    std::map<unsigned,int> &notes=channels_[ch].deviceNotes;
    for(std::map<unsigned,int>::iterator n=notes.begin();n!=notes.end();) {
        if(n->second==note && (!token || n->first==token))notes.erase(n++);else ++n;
    }
    for(int i=0;i<VoiceCount;++i) {
        Voice &v=voices_[i];
        if(v.allocated && v.channel==ch && v.note==note && (!token || v.token==token)) {
            if(channels_[ch].sustain) v.held=true; else release(v);
        }
    }
}
void Synth::midi(int status,int a,int b) {
    if(status<0x80 || status>=0xf0 || a<0 || a>127 || b<0 || b>127) return;
    channelMidi(status&15,status&0xf0,a,b);
}
void Synth::channelMidi(int ch,int type,int a,int b) {
    if(ch<0 || ch>=ChannelCount || a<0 || a>127 || b<0 || b>127)return;
    Channel &c=channels_[ch];
    switch(type) {
    case 0x80:noteOff(ch,a,0);break;
    case 0x90:noteOn(ch,a,b,0);break;
    case 0xc0:c.program=a;break;
    case 0xe0:c.bend=a+(b<<7);c.rawPitch=-1;break;
    case 0xb0:
        switch(a) {
        case 0:c.msb=b;break;case 32:c.lsb=b;break;
        case 1:c.mod=b;break;case 7:c.volume=b;break;case 10:c.pan=b;break;case 11:c.expression=b;break;
        case 15:c.range=b;break;case 101:c.rpnMSB=b;break;case 100:c.rpnLSB=b;break;
        case 6:if(!c.rpnMSB && !c.rpnLSB)c.range=b;break;
        case 64:
            c.sustain=b>=64;
            if(!c.sustain)for(int i=0;i<VoiceCount;++i)if(voices_[i].channel==ch && voices_[i].held)release(voices_[i]);
            break;
        case 120:c.deviceNotes.clear();for(int i=0;i<VoiceCount;++i)if(voices_[i].channel==ch)voices_[i].active=voices_[i].allocated=false;break;
        case 123:c.deviceNotes.clear();for(int n=0;n<128;++n)noteOff(ch,n,0);break;
        case 71:c.resonance=b;break;
        case 74:c.brightness=b;break;
        case 126:if(b==1)c.mono=true;break;
        case 127:if(b==0)c.mono=false;break;
        case 121:
            c.expression=127;c.pan=64;c.bend=8192;c.rawPitch=-1;c.mod=0;c.sustain=false;c.rpnMSB=c.rpnLSB=127;
            for(int i=0;i<VoiceCount;++i)if(voices_[i].channel==ch && voices_[i].held)release(voices_[i]);
            break;
        }
    }
}
void Synth::dispatch(const Event &e) {
    int ch=e.channel<0?e.status&15:e.channel;
    if(ch<0 || ch>=ChannelCount)return;
    if(e.kind==Event::DeviceInit)channels_[ch].deviceFlags=e.a&3;
    else if(e.kind==Event::HpsInit) {channels_[ch].hps=true;channels_[ch].volume=127;}
    else if(e.kind==Event::Exclusive) exclusive(e.data,e.channel<0?0:e.channel);
    else if(e.kind==Event::GateOn) noteOn(ch,e.a,e.b,e.token);
    else if(e.kind==Event::GateOff) noteOff(ch,e.a,e.token);
    else channelMidi(ch,e.status&0xf0,e.a,e.b);
}
void Synth::legacyPitch(int ch,int part,int value) {
    Channel &c=channels_[ch];
    if(part==0xb0)c.rawLow=value;else c.rawHigh=value;
    int raw=((c.rawHigh&31)<<8)|c.rawLow;
    if(c.rawHigh&32) {
        // The high-byte key flag can restart a note after its score gate ends.
        // Repeated pitch writes keep an already-keyed voice, rather than
        // allocating/retriggering a new oscillator at every slide step.
        Voice *v=NULL;
        for(int i=0;i<VoiceCount;++i)if(voices_[i].active && voices_[i].channel==ch && !voices_[i].stream && (!v || voices_[i].age>v->age))v=&voices_[i];
        if(!v) {
            noteOn(ch,c.lastNote<0?60:c.lastNote,127,0);
            for(int i=0;i<VoiceCount;++i)if(voices_[i].active && voices_[i].age==age_) {v=&voices_[i];break;}
        } else if(v->keyReleased) {
            v->keyReleased=false;v->held=false;v->velocity=127;
            v->velocityGain=v->profile==6?ma3VelocityGain(127,v->patch.type==0)*(v->patch.type?.193:.205):1;
            for(int i=0;i<4;++i)v->env[i].start(v->patch.op[i],rate_,v->pitchNote,v->patch.type==0,v->patch.octave,v->patch.rate,v->pitchProfile);
        }
        if(v)v->rawVoice=true;
    }
    c.rawPitch=raw;
}
void Synth::endSong() {
    for(int ch=0;ch<ChannelCount;++ch) {channels_[ch].sustain=false;channels_[ch].deviceNotes.clear();}
    for(int i=0;i<VoiceCount;++i)if(voices_[i].allocated)release(voices_[i]);
}
unsigned Synth::deviceState() const {
    unsigned state=0;
    for(int ch=0;ch<ChannelCount;++ch)if(!channels_[ch].deviceNotes.empty())state|=channels_[ch].deviceFlags;
    return state;
}
void Synth::clearDevices() {
    for(int ch=0;ch<ChannelCount;++ch) {channels_[ch].deviceFlags=0;channels_[ch].deviceNotes.clear();}
}
inline double Synth::oscillator(Voice &v,int i,double modulation) {
    const Operator &o=v.patch.op[i];
    double step=v.increment[i];
    const Channel &channel=channels_[v.channel];
    if(o.vib && channel.mod)step*=vibTable_[channel.mod>>5][v.lfoIndex];
    // Feedback belongs to operators 0 and (where the algorithm permits) 2,
    // not to every operator whose voice record contains an FB field.
    // Native index arithmetic corresponds to four cycles per full-scale
    // modulator, and a two-sample feedback sum with shifts 8..2 (FB=1..7).
    double fb=v.feedbackGain[i]?(v.previous[i]+v.previous2[i])*v.feedbackGain[i]:0;
    double t=v.phase[i]+4*(modulation+fb);
    // Floor the table index directly, then wrap its power-of-two address.
    // Avoid a libm floor plus a separate float-to-integer conversion per op.
    double address=t*1024;
#if defined(__aarch64__)
    // ARMv8 has a scalar round-toward-minus-infinity instruction. Unlike
    // x87's library floor, this avoids the truncate/convert-back/compare path.
    int index=int(std::floor(address));
#else
    int index=int(address);if(address<index)--index;
#endif
    double sample=table_[o.wave][index&1023];
    v.phase[i]+=step;
#if defined(__aarch64__)
    v.phase[i]-=std::floor(v.phase[i]);
#else
    if(v.phase[i]>=1) {v.phase[i]-=1;if(v.phase[i]>=1)v.phase[i]-=std::floor(v.phase[i]);}
    else if(v.phase[i]<0)v.phase[i]-=std::floor(v.phase[i]);
#endif
    double gain=v.env[i].tick()*v.gain[i];
    if(o.am)gain*=amTable_[o.dam&3][v.lfoIndex];
    v.previous2[i]=v.previous[i];return v.previous[i]=sample*gain;
}
double Synth::carrier(Voice &v,int index,double modulation) {
    double sample=oscillator(v,index,modulation);
    return v.patch.alEnabled?v.al[index].process(sample):sample;
}
double Synth::pcmSample(Voice &v,unsigned a,unsigned b,double fraction,double gain) {
    if(!v.alNoise)return (v.samples[a]+(v.samples[b]-v.samples[a])*fraction)/32768.0*gain;
    unsigned old=v.noiseRandom;
    v.noiseRandom=(((old>>29)^old)>>2 | unsigned(old==0))+old*2;
    return static_cast<short>(old>>16)/32768.0*gain;
}
#if defined(__aarch64__)
template<int Algorithm>
void Synth::renderFmBlock(Voice &v,double *left,double *right,unsigned frames,double level,double leftGain,double rightGain) {
    const int count=Algorithm<2?2:4;
    bool modulated=v.hasLfo;
    unsigned rendered=0;
    for(unsigned frame=0;frame<frames && v.active;++frame) {
        if(modulated) {
            if(!(v.lfoTicks&31)) {
                static const double lfoHz[4]={1.9,4.2,6.1,7.2};
                double phase=std::fmod(lfoHz[v.patch.lfo]*v.lfoTicks/rate_,1.0);
                v.lfoIndex=unsigned(phase*1024);
            }
            ++v.lfoTicks;
        }
        ++rendered;
        double s,a,b,d;
        if(Algorithm==0) {a=oscillator(v,0,0);s=carrier(v,1,a);}
        else if(Algorithm==1)s=carrier(v,0,0)+carrier(v,1,0);
        else if(Algorithm==2)s=carrier(v,0,0)+carrier(v,1,0)+carrier(v,2,0)+carrier(v,3,0);
        else if(Algorithm==3) {a=oscillator(v,0,0);b=oscillator(v,1,0);d=oscillator(v,2,b);s=carrier(v,3,a+d);}
        else if(Algorithm==4) {a=oscillator(v,0,0);b=oscillator(v,1,a);d=oscillator(v,2,b);s=carrier(v,3,d);}
        else if(Algorithm==5) {a=oscillator(v,0,0);b=carrier(v,1,a);d=oscillator(v,2,0);s=b+carrier(v,3,d);}
        else if(Algorithm==6) {a=carrier(v,0,0);b=oscillator(v,1,0);d=oscillator(v,2,b);s=a+carrier(v,3,d);}
        else {a=carrier(v,0,0);b=oscillator(v,1,0);s=a+carrier(v,2,b)+carrier(v,3,0);}
        bool alive=false;
        for(int i=0;i<count;++i)if(v.env[i].stage!=4)alive=true;
        if(!alive)v.active=false;
        s*=level;left[frame]+=s*leftGain;right[frame]+=s*rightGain;
    }
    if(!modulated)v.lfoTicks+=rendered;
}
#endif
static void outputSample(void *out,unsigned index,double sample,bool wide) {
    if(!wide) {static_cast<short *>(out)[index]=short(std::max(-32768.0,std::min(32767.0,sample*32767)));return;}
    // Quantize directly from the floating-point mix, not from PCM16.
    int value=int(std::max(-8388608.0,std::min(8388607.0,sample*8388607)));
    unsigned bits=unsigned(value);Byte *p=static_cast<Byte *>(out)+index*3;
    p[0]=Byte(bits);p[1]=Byte(bits>>8);p[2]=Byte(bits>>16);
}
void Synth::render(short *out,unsigned frames) {renderPcm(out,frames,false);}
void Synth::render24(Byte *out,unsigned frames) {renderPcm(out,frames,true);}
void Synth::renderPcm(void *out,unsigned frames,bool wide) {
    if(!frames)return;
    frameClock_+=frames;
    int active[VoiceCount],activeCount=0;bool used[ChannelCount]={false},pcmVibrato=false;
    for(int j=0;j<VoiceCount;++j)if(voices_[j].active) {
        active[activeCount++]=j;used[voices_[j].channel]=true;
        if(voices_[j].patch.type==1 && !voices_[j].stream && channels_[voices_[j].channel].mod)pcmVibrato=true;
    }
    // Controller-dependent pitch/gain is calculated once per render block.
    double pitch[ChannelCount],left[2][ChannelCount],right[2][ChannelCount],pcmGain[2][ChannelCount],fmLeft[2][ChannelCount],fmRight[2][ChannelCount],pcmStep[VoiceCount],masters[2][2],streamLeft[ChannelCount],streamRight[ChannelCount];
    double voiceLevel[VoiceCount],voiceLeft[VoiceCount],voiceRight[VoiceCount],pcmAdvance[VoiceCount];
    bool varyingPcm[VoiceCount];const double lfoAdvance=5.0/rate_;
    for(int p=0;p<2;++p)for(int pcm=0;pcm<2;++pcm)masters[p][pcm]=masterGain(master_,p+6,pcm!=0);
    for(int c=0;c<ChannelCount;++c) {
        if(!used[c])continue;
        Channel &ch=channels_[c];
        int expression=effectiveExpression(c);
        pitch[c]=std::pow(2.0,(ch.bend-8192)/8192.0*ch.range/12.0);
        streamLeft[c]=std::cos(ch.pan/127.0*pi*.5);streamRight[c]=std::sin(ch.pan/127.0*pi*.5);
        for(int p=0;p<2;++p) {
            // Yamaha combines CC7/11 before quantizing the resulting level;
            // multiplying two independently interpolated curves is not equivalent.
            double response=ch.hps?hpsVolumeResponse[ch.volume]*fmControllerGain(expression,true):
                (p?modernControllerLevels[modernControllerIndex[ch.volume][expression]]:
                legacyControllerLevels[legacyControllerIndex[ch.volume][expression]]);
            double gain=2.66*response;
            pcmGain[p][c]=gain;
            left[p][c]=gain*std::cos(ch.pan/127.0*pi*.5);right[p][c]=gain*std::sin(ch.pan/127.0*pi*.5);
            double fmGain=(ch.hps?1:.661)*response;
            fmLeft[p][c]=fmGain*fmPanGain(ch.pan);fmRight[p][c]=fmGain*fmPanGain(128-ch.pan);
        }
    }
    for(int k=0;k<activeCount;++k) {
        int j=active[k];Voice &v=voices_[j];
        int c=v.channel,p=v.profile-6;
        if(v.patch.alEnabled)for(int i=0;i<(v.patch.type?1:(v.patch.algorithm<2?2:4));++i)
            v.al[i].controls(channels_[c].brightness,channels_[c].resonance);
        voiceLevel[j]=v.velocityGain*(v.stream || v.profile==6?v.masterLevel:masters[p][v.patch.type?1:0]);
        double streamGain=v.audioTrack?pcmGain[p][c]*(std::sqrt(2.0)/2.66):v.streamGain;
        voiceLeft[j]=v.stream?streamGain*streamLeft[c]:(v.patch.type?(v.patch.panEnabled?pcmGain[p][c]*v.fixedLeft:left[p][c]):fmLeft[p][c]);
        voiceRight[j]=v.stream?streamGain*streamRight[c]:(v.patch.type?(v.patch.panEnabled?pcmGain[p][c]*v.fixedRight:right[p][c]):fmRight[p][c]);
        if(v.patch.type) {
            double ratio=std::pow(2.0,(v.pitchNote-60)/12.0)*pitch[c];
            pcmStep[j]=v.patch.rate*(v.stream?1:ratio);
            pcmAdvance[j]=std::min(48000.0,pcmStep[j])/rate_;
            varyingPcm[j]=!v.stream && channels_[c].mod!=0;
            continue;
        }
        double frequency=fmFrequency(v.pitchNote,v.patch.octave,v.pitchProfile)*pitch[c];
        int raw=channels_[v.channel].rawPitch;
        if(!v.patch.type && raw>=0)frequency=legacyFrequency(raw,v.patch.octave);
        for(int i=0;i<(v.patch.type?0:(v.patch.algorithm<2?2:4));++i) {
            const Operator &o=v.patch.op[i];
            v.increment[i]=(frequency+fmDetuneHz(v.pitchNote,o.detune,v.patch.octave,v.pitchProfile))*fmMultiple[o.mul]/rate_;
        }
    }
#if defined(__aarch64__)
    // Keep one voice's operator/envelope state hot in the A53's small L1 cache.
    // Every output frame still accumulates voices in the original slot order.
    const unsigned quantum=128;
    double mixedLeft[quantum],mixedRight[quantum],pcmLfo[quantum];
    for(unsigned offset=0;offset<frames;offset+=quantum) {
        unsigned count=std::min(quantum,frames-offset);
        for(unsigned i=0;i<count;++i) {
            mixedLeft[i]=mixedRight[i]=0;
            pcmLfo[i]=pcmVibrato?std::sin(lfo_*2*pi):0;
            lfo_+=lfoAdvance;if(lfo_>=1)lfo_-=1;
        }
        for(int k=0;k<activeCount;++k) {
            int j=active[k];Voice &v=voices_[j];if(!v.active)continue;
            if(v.patch.type==1) {
                int c=v.channel;
                for(unsigned frame=0;frame<count && v.active;++frame) {
                    double vibrato=v.stream?1:1+pcmLfo[frame]*channels_[c].mod/127.0*.0277;
                    unsigned pos=unsigned(v.position),next=pos+1;
                    if(next>=unsigned(v.patch.end))next=v.patch.loop<v.patch.end?v.patch.loop:pos;
                    unsigned a=pos*v.pcmChannels,b=next*v.pcmChannels;
                    double gain=v.env[0].tick()*v.gain[0],fraction=v.position-pos;
                    double s=pcmSample(v,a,b,fraction,gain);
                    double other=v.pcmChannels==2?(v.samples[a+1]+(v.samples[b+1]-v.samples[a+1])*fraction)/32768.0*gain:s;
                    if(v.patch.alEnabled)s=v.al[0].process(s);
                    v.position+=varyingPcm[j]?std::min(48000.0,pcmStep[j]*vibrato)/rate_:pcmAdvance[j];
                    if(v.position>=v.patch.end) {
                        if(v.patch.loop<v.patch.end)v.position=v.patch.loop+std::fmod(v.position-v.patch.loop,double(v.patch.end-v.patch.loop));
                        else if(v.stream)v.active=v.allocated=false;
                        else v.position=double(v.patch.end-1);
                    }
                    if(v.env[0].stage==4)v.active=false;
                    s*=voiceLevel[j];other*=voiceLevel[j];
                    mixedLeft[frame]+=s*voiceLeft[j];mixedRight[frame]+=(v.stream?other:s)*voiceRight[j];
                }
            } else {
                switch(v.patch.algorithm) {
                case 0:renderFmBlock<0>(v,mixedLeft,mixedRight,count,voiceLevel[j],voiceLeft[j],voiceRight[j]);break;
                case 1:renderFmBlock<1>(v,mixedLeft,mixedRight,count,voiceLevel[j],voiceLeft[j],voiceRight[j]);break;
                case 2:renderFmBlock<2>(v,mixedLeft,mixedRight,count,voiceLevel[j],voiceLeft[j],voiceRight[j]);break;
                case 3:renderFmBlock<3>(v,mixedLeft,mixedRight,count,voiceLevel[j],voiceLeft[j],voiceRight[j]);break;
                case 4:renderFmBlock<4>(v,mixedLeft,mixedRight,count,voiceLevel[j],voiceLeft[j],voiceRight[j]);break;
                case 5:renderFmBlock<5>(v,mixedLeft,mixedRight,count,voiceLevel[j],voiceLeft[j],voiceRight[j]);break;
                case 6:renderFmBlock<6>(v,mixedLeft,mixedRight,count,voiceLevel[j],voiceLeft[j],voiceRight[j]);break;
                default:renderFmBlock<7>(v,mixedLeft,mixedRight,count,voiceLevel[j],voiceLeft[j],voiceRight[j]);break;
                }
            }
        }
        for(unsigned frame=0;frame<count;++frame) {
            outputSample(out,(offset+frame)*2,mixedLeft[frame],wide);
            outputSample(out,(offset+frame)*2+1,mixedRight[frame],wide);
        }
    }
#else
    for(unsigned frame=0;frame<frames;++frame) {
        double l=0,r=0,lfo=pcmVibrato?std::sin(lfo_*2*pi):0;
        lfo_+=lfoAdvance;if(lfo_>=1)lfo_-=1;
        for(int k=0;k<activeCount;++k) {
            int j=active[k];
            Voice &v=voices_[j];if(!v.active)continue;
            int c=v.channel;double s=0,streamRightSample=0;
            if(v.patch.type==1) {
                double vibrato=v.stream?1:1+lfo*channels_[c].mod/127.0*.0277;
                unsigned pos=unsigned(v.position),next=pos+1;
                if(next>=unsigned(v.patch.end))next=v.patch.loop<v.patch.end?v.patch.loop:pos;
                unsigned a=pos*v.pcmChannels,b=next*v.pcmChannels;
                double gain=v.env[0].tick()*v.gain[0],fraction=v.position-pos;
                s=pcmSample(v,a,b,fraction,gain);
                streamRightSample=v.pcmChannels==2?(v.samples[a+1]+(v.samples[b+1]-v.samples[a+1])*fraction)/32768.0*gain:s;
                if(v.patch.alEnabled)s=v.al[0].process(s);
                v.position+=varyingPcm[j]?std::min(48000.0,pcmStep[j]*vibrato)/rate_:pcmAdvance[j];
                if(v.position>=v.patch.end) {
                    if(v.patch.loop<v.patch.end)v.position=v.patch.loop+std::fmod(v.position-v.patch.loop,double(v.patch.end-v.patch.loop));
                    else if(v.stream)v.active=v.allocated=false;
                    // Instrument PCM holds its final sample until the envelope
                    // dies or key-off releases it. Streams remain finite clips.
                    else v.position=double(v.patch.end-1);
                }
                if(v.env[0].stage==4)v.active=false;
            } else {
                // Per-voice LFO reset, native 32-frame control-rate hold. AM
                // is independent of CC1. CC1 gates VIB; its four ranges override
                // voice DVB depth in
                // the measured SMW live-MIDI path. DAM retains its low 2 bits.
                if(v.hasLfo && !(v.lfoTicks&31)) {
                    static const double lfoHz[4]={1.9,4.2,6.1,7.2};
                    double phase=std::fmod(lfoHz[v.patch.lfo]*v.lfoTicks/rate_,1.0);
                    v.lfoIndex=unsigned(phase*1024);
                }
                ++v.lfoTicks;
                double a,b,d;
                switch(v.patch.algorithm) {
                case 0:a=oscillator(v,0,0);s=carrier(v,1,a);break;
                case 1:s=carrier(v,0,0)+carrier(v,1,0);break;
                case 2:s=carrier(v,0,0)+carrier(v,1,0)+carrier(v,2,0)+carrier(v,3,0);break;
                case 3:a=oscillator(v,0,0);b=oscillator(v,1,0);d=oscillator(v,2,b);s=carrier(v,3,a+d);break;
                case 4:a=oscillator(v,0,0);b=oscillator(v,1,a);d=oscillator(v,2,b);s=carrier(v,3,d);break;
                case 5:a=oscillator(v,0,0);b=carrier(v,1,a);d=oscillator(v,2,0);s=b+carrier(v,3,d);break;
                case 6:a=carrier(v,0,0);b=oscillator(v,1,0);d=oscillator(v,2,b);s=a+carrier(v,3,d);break;
                default:a=carrier(v,0,0);b=oscillator(v,1,0);s=a+carrier(v,2,b)+carrier(v,3,0);break;
                }
                bool alive=false;int count=v.patch.algorithm<2?2:4;
                for(int i=0;i<count;++i)if(v.env[i].stage!=4)alive=true;
                if(!alive)v.active=false;
            }
            s*=voiceLevel[j];streamRightSample*=voiceLevel[j];
            l+=s*voiceLeft[j];
            r+=(v.stream?streamRightSample:s)*voiceRight[j];
        }
        outputSample(out,frame*2,l,wide);
        outputSample(out,frame*2+1,r,wide);
    }
#endif
}
}
