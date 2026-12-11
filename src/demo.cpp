#include "openma5.h"
#include <cmath>
#include <algorithm>
namespace openma5 {
static Event message(double time,int status,int a,int b) {Event e;e.time=time;e.status=status;e.a=a;e.b=b;return e;}
Song makeDemo(Synth &s) {
    Song song;song.duration=8;Patch bell;bell.algorithm=3;
    bell.op[0].mul=7;bell.op[0].tl=16;bell.op[1].sl=8;bell.op[2].mul=3;bell.op[2].tl=20;bell.op[3].sl=8;
    for(int i=0;i<4;++i) {bell.op[i].rr=12;bell.op[i].dr=9;}
    s.setPatch(124,0,0,255,bell);
    // A tiny user PCM waveform, independent of Yamaha's ROM.
    std::vector<short> wave(64);for(int i=0;i<64;++i)wave[i]=short(18000*std::sin(i*6.283185307179586/64));s.setWave(0,wave);
    Patch pcm;pcm.type=1;pcm.rate=16000;pcm.loop=0;pcm.end=64;pcm.op[0].sl=0;pcm.op[0].rr=12;s.setPatch(124,0,1,255,pcm);
    song.events.push_back(message(0,0xb0,0,124));song.events.push_back(message(0,0xc0,0,0));song.events.push_back(message(0,0xb0,10,32));
    song.events.push_back(message(0,0xb1,0,124));song.events.push_back(message(0,0xc1,1,0));song.events.push_back(message(0,0xb1,10,96));
    int notes[8]={60,64,67,72,71,67,64,62};
    for(int i=0;i<16;++i) {
        double t=i*.5;int note=notes[i%8];song.events.push_back(message(t,0x90,note,100));song.events.push_back(message(t+.38,0x80,note,0));
        if(i%2==0) {song.events.push_back(message(t,0x91,note-12,85));song.events.push_back(message(t+.8,0x81,note-12,0));}
    }
    // A stable ordering for events at exactly the same time.
    for(size_t i=0;i<song.events.size();++i)song.events[i].order=unsigned(i);
    struct Sort {static bool less(const Event &a,const Event &b) {return a.time<b.time || (a.time==b.time && a.order<b.order);}};
    std::stable_sort(song.events.begin(),song.events.end(),Sort::less);return song;
}
}
