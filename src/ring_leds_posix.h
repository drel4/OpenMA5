#ifndef OPENMA5_RING_LEDS_POSIX_H
#define OPENMA5_RING_LEDS_POSIX_H
// Optional Linux-host presentation only. No hardware access in the synth core.
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>
#include <cstdio>
#include <stdexcept>
#include <string>

class RingLeds {
    int fd_[3][3];
    unsigned rotation_;
    bool on_;
    RingLeds(const RingLeds &);RingLeds &operator=(const RingLeds &);
    static void brightness(int fd,bool on) {
        const char *value=on?"255\n":"0\n";size_t size=on?4:2;
        if(lseek(fd,0,SEEK_SET)<0)throw std::runtime_error("Cannot seek LED brightness");
        ssize_t n;do {n=::write(fd,value,size);}while(n<0 && errno==EINTR);
        if(n!=static_cast<ssize_t>(size))throw std::runtime_error("Cannot set LED brightness");
    }
    void off() {for(int r=0;r<3;++r)for(int c=0;c<3;++c)brightness(fd_[r][c],false);}
    void closeAll() {for(int r=0;r<3;++r)for(int c=0;c<3;++c)if(fd_[r][c]>=0) {close(fd_[r][c]);fd_[r][c]=-1;}}
public:
    explicit RingLeds(const std::string &root="/sys/class/leds") : rotation_(0),on_(false) {
        for(int r=0;r<3;++r)for(int c=0;c<3;++c)fd_[r][c]=-1;
        static const char *colors[3]={"red","green","blue"};
        try {
            for(int r=0;r<3;++r)for(int c=0;c<3;++c) {
                char name[64];std::sprintf(name,"/micro:%s:ring%d/brightness",colors[c],r+1);
                fd_[r][c]=open((root+name).c_str(),O_WRONLY|O_CLOEXEC);
                if(fd_[r][c]<0)throw std::runtime_error("Cannot open ring LED brightness");
            }
            off();
        }catch(...) {closeAll();throw;}
    }
    ~RingLeds() {
        // Shutdown and interrupted playback must not leave the rings lit.
        for(int r=0;r<3;++r)for(int c=0;c<3;++c)if(fd_[r][c]>=0) {
            lseek(fd_[r][c],0,SEEK_SET);ssize_t result=::write(fd_[r][c],"0\n",2);(void)result;
        }
        closeAll();
    }
    void update(bool on) {
        if(on==on_)return;
        off();
        if(on) {
            // All three rings share one color. Advance only on OFF -> ON,
            // so the next pulse cannot repeat the previous pulse's color.
            for(int r=0;r<3;++r)brightness(fd_[r][rotation_],true);
            rotation_=(rotation_+1)%3;
        }
        on_=on;
    }
};
#endif
