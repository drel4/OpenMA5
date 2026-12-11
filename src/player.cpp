#include "openma5.h"
#include <cstdio>
#include <cmath>
#include <stdexcept>
#include <algorithm>

namespace openma5 {
Player::Player(Synth &s,const Song &song,double tail,bool loop) : synth_(s),song_(song),event_(0),frame_(0),released_(false),loop_(loop && song.duration>0),repeated_(false) {
    if(tail<0 || tail>30)throw std::runtime_error("Invalid tail duration");
    const bool range=song.loopEnd>song.loopStart;
    const double end=range?song.loopEnd:song.duration;
    end_=static_cast<FrameIndex>(loop_?std::floor(end*s.sampleRate()+.5):std::ceil((end+tail)*s.sampleRate()));
    loopStart_=range?static_cast<FrameIndex>(std::floor(song.loopStart*s.sampleRate()+.5)):0;
    played_=0;tokenOffset_=0;tokenStride_=1;
    if(loop_) {
        std::map<unsigned,double> onsets;
        for(size_t i=0;i<song.events.size();++i) {
            const Event &e=song.events[i];tokenStride_=std::max(tokenStride_,e.token+1);
            if(e.kind==Event::GateOn)onsets[e.token]=e.time;
        }
        for(size_t i=0;i<song.events.size();++i) {
            const Event &e=song.events[i];
            std::map<unsigned,double>::const_iterator on=onsets.find(e.token);
            if(e.kind==Event::GateOff && e.time>end && on!=onsets.end() && on->second<end)spillOffs_.push_back(e);
        }
    }
    synth_.setStreams(song.streams);
    synth_.setProfile(song.profile);
    // Seek points also define the initial playback region. Apply pre-roll
    // controllers/voice setup without rendering potentially minutes of NOPs.
    frame_=loopStart_;
    while(event_<song_.events.size() && static_cast<FrameIndex>(std::floor(song_.events[event_].time*s.sampleRate()+.5))<frame_) {
        const Event &e=song_.events[event_++];
        if(e.kind!=Event::GateOn && e.kind!=Event::GateOff)dispatch(e);
    }
    if(loop_) {
        // Capture the context immediately before the repeat region. At zero,
        // file setup must run first, but timed events (even at the same frame)
        // must keep their original order when replayed on each pass.
        while(event_<song_.events.size() && song_.events[event_].setup &&
              static_cast<FrameIndex>(std::floor(song_.events[event_].time*s.sampleRate()+.5))<=frame_)
            dispatch(song_.events[event_++]);
        synth_.saveLoopState(loopState_);
    }
}
bool Player::finished() const {return !loop_ && frame_>=end_;}
void Player::dispatch(const Event &source) {
    if(repeated_ && source.setup)return;
    if(loop_ && source.token && (source.kind==Event::GateOn || source.kind==Event::GateOff)) {
        Event e=source;e.token+=tokenOffset_;if(!e.token)e.token=tokenStride_;synth_.dispatch(e);
    } else synth_.dispatch(source);
}
unsigned Player::render(short *out,unsigned frames) {
    return renderPcm(out,frames,false);
}
unsigned Player::render24(Byte *out,unsigned frames) {return renderPcm(out,frames,true);}
unsigned Player::renderPcm(void *out,unsigned frames,bool wide) {
    unsigned done=0;unsigned fs=synth_.sampleRate();
    while(done<frames && (loop_ || frame_<end_)) {
        for(size_t i=0;i<pendingOffs_.size();) {
            if(pendingOffs_[i].at<=played_) {synth_.dispatch(pendingOffs_[i].event);pendingOffs_.erase(pendingOffs_.begin()+i);}
            else ++i;
        }
        if(loop_ && frame_==end_) {
            // Deliver due gate-offs before rewinding the score. Each pass
            // receives distinct gate tokens, so old deadlines cannot release
            // a newly triggered same-note voice in the next pass.
            while(event_<song_.events.size() && static_cast<FrameIndex>(std::floor(song_.events[event_].time*fs+.5))<=frame_) {
                const Event &e=song_.events[event_++];if(e.kind==Event::GateOff)dispatch(e);
            }
            if(song_.loopEnd>song_.loopStart) {
                // Gates may extend past MspI's stop point. Keep their original
                // deadlines and voice tokens rather than forcing all keys off.
                for(size_t i=0;i<spillOffs_.size();++i) {
                    const Event &e=spillOffs_[i];PendingOff off;
                    off.at=played_+static_cast<FrameIndex>(std::floor(e.time*fs+.5))-end_;
                    off.event=e;off.event.token+=tokenOffset_;if(!off.event.token)off.event.token=tokenStride_;
                    pendingOffs_.push_back(off);
                }
            } else synth_.endSong();
            synth_.restoreLoopState(loopState_);
            event_=0;frame_=loopStart_;released_=false;repeated_=true;tokenOffset_+=tokenStride_;
            while(event_<song_.events.size() && static_cast<FrameIndex>(std::floor(song_.events[event_].time*fs+.5))<frame_)++event_;
        }
        while(event_<song_.events.size() && static_cast<FrameIndex>(std::floor(song_.events[event_].time*fs+.5))<=frame_) {
            const Event &e=song_.events[event_++];
            // Mtsu is file initialization, not part of the repeating score.
            // It can contain a synth reset and expensive PCM definitions:
            // replaying it kills tails and reloads waves at every boundary.
            // Timed score SysEx (including intentional resets) still repeats.
            dispatch(e);
        }
        FrameIndex releaseAt=static_cast<FrameIndex>(std::ceil((song_.loopEnd>song_.loopStart?song_.loopEnd:song_.duration)*fs));
        if(!released_ && frame_>=releaseAt) {
            synth_.endSong();released_=true;
        }
        FrameIndex next=end_;
        if(event_<song_.events.size())next=std::min(next,static_cast<FrameIndex>(std::floor(song_.events[event_].time*fs+.5)));
        if(!released_)next=std::min(next,releaseAt);
        unsigned count=unsigned(std::min(static_cast<FrameIndex>(frames-done),next-frame_));
        for(size_t i=0;i<pendingOffs_.size();++i)count=unsigned(std::min<FrameIndex>(count,pendingOffs_[i].at-played_));
        if(!count)continue;
        if(wide)synth_.render24(static_cast<Byte *>(out)+done*6,count);
        else synth_.render(static_cast<short *>(out)+done*2,count);
        done+=count;frame_+=count;played_+=count;
    }
    return done;
}
static void le16(FILE *f,unsigned n) {std::fputc(n&255,f);std::fputc((n>>8)&255,f);}
static void le32(FILE *f,unsigned n) {le16(f,n&65535);le16(f,n>>16);}
void writeWav(const char *path,Synth &s,const Song &song,unsigned bits) {
    if(bits!=16 && bits!=24)throw std::runtime_error("Invalid output bit depth");
    const unsigned align=bits/8*2;
    // Render to a sibling temporary file: failures don't overwrite an existing WAV.
    std::string temp=std::string(path)+".openma5.tmp";
    FILE *f=std::fopen(temp.c_str(),"wb");if(!f)throw std::runtime_error("Cannot open WAV output");
    try {
        std::fwrite("RIFF",1,4,f);le32(f,0);std::fwrite("WAVEfmt ",1,8,f);le32(f,16);le16(f,1);le16(f,2);
        le32(f,s.sampleRate());le32(f,s.sampleRate()*align);le16(f,align);le16(f,bits);std::fwrite("data",1,4,f);le32(f,0);
        Player player(s,song);short pcm[1024*3];unsigned bytes=0;
        while(!player.finished()) {
            unsigned n=bits==24?player.render24(reinterpret_cast<Byte *>(pcm),1024):player.render(pcm,1024);
            if(n && std::fwrite(pcm,align,n,f)!=n)throw std::runtime_error("Cannot write WAV samples");bytes+=n*align;
        }
        if(std::fseek(f,4,SEEK_SET))throw std::runtime_error("Cannot finalize WAV");le32(f,bytes+36);
        if(std::fseek(f,40,SEEK_SET))throw std::runtime_error("Cannot finalize WAV");le32(f,bytes);
        if(std::ferror(f))throw std::runtime_error("Cannot finalize WAV");
        int result=std::fclose(f);f=NULL;if(result)throw std::runtime_error("Cannot close WAV");
        // The CLI refuses an existing destination, so rename never deletes user data.
        if(std::rename(temp.c_str(),path))throw std::runtime_error("Cannot move WAV into place (destination may exist)");
    } catch(...) {if(f)std::fclose(f);std::remove(temp.c_str());throw;}
}
}
