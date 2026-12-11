#ifndef OPENMA5_H
#define OPENMA5_H
// C++03 API: deliberately compatible with Visual C++ 2010.
#include <vector>
#include <map>
#include <string>
#include "al_filter.h"

namespace openma5 {
typedef unsigned char Byte;
#ifdef _MSC_VER
typedef unsigned __int64 FrameIndex;
#else
typedef unsigned long long FrameIndex;
#endif
// Immutable, reference-counted PCM snapshots. Replacing a wave cannot change
// active voices; copying a voice does not copy or rescan its sample data.
class SharedPcm {
    struct Storage;
    Storage *storage_;
    void release();
public:
    SharedPcm();
    explicit SharedPcm(const std::vector<short> &samples);
    SharedPcm(const SharedPcm &other);
    ~SharedPcm();
    SharedPcm &operator=(const SharedPcm &other);
    size_t size() const;
    bool empty() const {return !size();}
    const short *data() const;
    double peak() const;
};
struct Operator {
    int ar, dr, sr, rr, sl, tl, mul, detune, wave, feedback;
    int ksl, dam, dvb;
    bool sustain, am, vib, ksr, xof;
    Operator();
};
struct Patch {
    int type, algorithm, drumKey, rate, loop, end, wave, lfo, sourceVersion, octave,pan,pcmFormat;
    bool rom,panEnabled,alEnabled;
    Byte alData[27];
    Operator op[4];
    Patch();
};
struct Event {
    enum Kind { Midi, GateOn, GateOff, Exclusive, HpsInit, DeviceInit } kind;
    double time;
    unsigned order, token;
    int status, a, b,channel; // -1 uses the standard MIDI status channel
    bool setup;
    std::vector<Byte> data;
    Event();
};
struct Song {
    struct Stream {
        int rate,channels;
        bool audioTrack,enabled;
        std::vector<short> pcm; // interleaved sample frames
        Stream() : rate(0),channels(1),audioTrack(false),enabled(true) {}
    };
    std::map<int, Stream> streams;
    std::vector<Event> events;
    std::vector<std::string> warnings;
    double duration, loopStart, loopEnd;
    int profile;
    Song() : duration(0),loopStart(0),loopEnd(-1),profile(7) {}
    double playbackDuration() const {return loopEnd>loopStart?loopEnd-loopStart:duration;}
};
// Throws std::runtime_error on malformed or unsupported input, never guesses
// an unknown event length. Existing output Song is unchanged on failure.
void loadSong(const char *path, Song &song);
void loadSongData(const std::vector<Byte> &bytes,Song &song);
// Converts SMF 0/1 to uncompressed Mobile Standard SMAF, embedding used bank
// voices/waves. -1 selectors choose the bank's sole address (or factory zero).
// Returns the parsed result, including conversion warnings; never overwrites.
Song convertMidi(const char *input,const char *output,int target,const char *bank=NULL,int melodicLsb=-1,int drumKit=-1);
std::vector<Byte> readFile(const char *path);
std::vector<short> decodeAdpcm(const std::vector<Byte> &data);

class Synth {
public:
    explicit Synth(unsigned sampleRate = 48000);
    void reset(); // clears notes/controllers; keeps loaded patches and waves
    void loadBank(const char *path,bool fmOnly=false);
    void loadDefaultBank(const char *path,int profile);
    void loadBuiltinBanks(unsigned voices=32);
    void setVoiceLimits(unsigned fm,unsigned pcm);
    void setPatch(int msb, int lsb, int program, int note, const Patch &patch);
    void setWave(int id, const std::vector<short> &pcm);
    void setStreams(const std::map<int, Song::Stream> &streams);
    void setProfile(int profile) { profile_=profile==6?6:7; }
    void midi(int status, int a, int b);
    void dispatch(const Event &event);
    void endSong();
    unsigned deviceState() const;
    void clearDevices();
    void render(short *stereo, unsigned frames);
    void render24(Byte *stereo, unsigned frames);
    unsigned sampleRate() const { return rate_; }
    unsigned missingPcm() const { return missingPcm_; }
    unsigned unsupportedSysex() const { return unsupportedSysex_; }
private:
    friend class Player;
    struct Channel {
        int msb, lsb, program, volume, expression, pan, bend, range, mod, rpnMSB, rpnLSB;
        int rawPitch,rawLow,rawHigh,lastNote,brightness,resonance;
        bool sustain,hps,mono;
        unsigned deviceFlags;
        std::map<unsigned,int> deviceNotes; // independent of synth voice stealing
        Channel();
    };
    struct Envelope {
        double level, attack, decay, sustainRate, release, sustainLevel;
        int stage;
        Envelope();
        void start(const Operator &op, unsigned rate, int note, bool isFm, int octave,double pcmRate,int pitchProfile=0);
        double tick();
    };
    struct Voice {
        bool active, allocated, held, stream, keyReleased,audioTrack,rawVoice,hasLfo,alNoise,percussion;
        int channel, note, pitchNote, velocity, profile,pcmChannels,pitchProfile;
        unsigned token, age, lfoTicks, lfoIndex,noiseRandom;
        FrameIndex queueAge;
        Patch patch;
        Envelope env[4];
        double phase[4], previous[4], previous2[4], increment[4], gain[4], feedbackGain[4], position, velocityGain;
        AlFilter al[4];
        double streamGain,masterLevel,fixedLeft,fixedRight,pcmPeak;
        SharedPcm pcm;
        const short *samples;
        Voice();
    };
    unsigned rate_, age_, missingPcm_, unsupportedSysex_;
    unsigned fmLimit_,pcmLimit_;
    FrameIndex allocationClock_;
    int profile_,master_,systemMaster_;
    double lfo_;
    unsigned frameClock_;
    enum { ScoreChannels=32,AudioBase=32,ChannelCount=48 };
    enum { PcmBase=32,StreamBase=64,StreamVoices=2,AtrBase=66,VoiceCount=82 };
    struct LoopState {
        Channel channels[ChannelCount];
        int profile,master,systemMaster;
        std::map<int,int> streamModes;
    };
    void saveLoopState(LoopState &state) const;
    void restoreLoopState(const LoopState &state);
    Channel channels_[ChannelCount];
    Voice voices_[VoiceCount];
    std::map<unsigned, Patch> patches_;
    std::map<unsigned, Patch> defaults_[2];
    std::map<int, SharedPcm> waves_;
    std::map<int, std::vector<Byte> > encodedWaves_;
    std::map<unsigned, SharedPcm> waveCache_;
    std::map<int, SharedPcm> romWaves_;
    std::map<int, Patch> builtinDrums_;
    struct StreamInfo {
        int rate,channels;
        bool audioTrack,enabled;
        SharedPcm pcm;
        StreamInfo() : rate(0),channels(1),audioTrack(false),enabled(true) {}
    };
    std::map<int, StreamInfo> streams_;
    std::map<int, int> streamModes_;
    double table_[32][1024];
    double amTable_[4][1024],vibTable_[4][1024];
    void noteOn(int ch, int note, int velocity, unsigned token);
    void channelMidi(int ch,int type,int a,int b);
    void legacyPitch(int ch,int part,int value);
    void noteOff(int ch, int note, unsigned token);
    void release(Voice &v);
    void exclusive(const std::vector<Byte> &data,int channelBase=0);
    void loadBuiltinDrums();
    const SharedPcm *romWave(int id);
    const SharedPcm *ramWave(int id,int format);
    double oscillator(Voice &v, int index, double modulation);
    double carrier(Voice &v,int index,double modulation);
    double pcmSample(Voice &v,unsigned a,unsigned b,double fraction,double gain);
    int effectiveExpression(int channel) const;
    void renderPcm(void *stereo,unsigned frames,bool wide);
#if defined(__aarch64__)
    template<int Algorithm> void renderFmBlock(Voice &v,double *left,double *right,unsigned frames,double level,double leftGain,double rightGain);
#endif
    Patch fallback(int program, bool drum, int note) const;
};

class Player {
public:
    Player(Synth &synth, const Song &song, double tail = 2.0, bool loop = false);
    unsigned render(short *stereo, unsigned frames);
    unsigned render24(Byte *stereo, unsigned frames);
    bool finished() const;
private:
    Synth &synth_;
    const Song &song_;
    Synth::LoopState loopState_;
    size_t event_;
    FrameIndex frame_, end_;
    FrameIndex loopStart_, played_;
    unsigned tokenOffset_, tokenStride_;
    struct PendingOff {FrameIndex at;Event event;};
    std::vector<PendingOff> pendingOffs_;
    std::vector<Event> spillOffs_;
    bool released_, loop_, repeated_;
    void dispatch(const Event &event);
    unsigned renderPcm(void *stereo,unsigned frames,bool wide);
    Player(const Player &);Player &operator=(const Player &);
};
void writeWav(const char *path, Synth &synth, const Song &song,unsigned bits=16);
}
#endif
