#include <jni.h>
#include "openma5.h"
#include <stdexcept>
#include <sstream>
#include <cstring>

namespace {
struct Engine {
    openma5::Synth synth;
    openma5::Song song;
    openma5::Player *player;
    std::vector<short> pcm;
    Engine(unsigned rate) : synth(rate),player(NULL),pcm(8192) {}
    ~Engine() {delete player;}
};
void error(JNIEnv *env,const char *message) {
    jclass type=env->FindClass("java/lang/IllegalStateException");
    if(type)env->ThrowNew(type,message);
}
Engine *engine(jlong handle) {return reinterpret_cast<Engine *>(handle);}
}
extern "C" JNIEXPORT jlong JNICALL Java_org_openma5_player_NativeEngine_open(JNIEnv *env,jclass,jbyteArray data,jint rate,jint fm,jint pcm,jboolean loop) {
    Engine *e=NULL;
    try {
        if(!data || env->GetArrayLength(data)<8 || env->GetArrayLength(data)>32*1024*1024)
            throw std::runtime_error("Choose an MMF or MIDI file smaller than 32 MiB");
        e=new Engine(rate);e->synth.loadBuiltinBanks(fm);e->synth.setVoiceLimits(fm,pcm);
        std::vector<openma5::Byte> bytes(env->GetArrayLength(data));
        env->GetByteArrayRegion(data,0,jsize(bytes.size()),reinterpret_cast<jbyte *>(&bytes[0]));
        if(env->ExceptionCheck()) {delete e;return 0;}
        openma5::loadSongData(bytes,e->song);
        e->player=new openma5::Player(e->synth,e->song,0,loop!=JNI_FALSE);
        return reinterpret_cast<jlong>(e);
    } catch(const std::exception &ex) {delete e;error(env,ex.what());}
      catch(...) {delete e;error(env,"Cannot initialize the synthesizer");}
    return 0;
}
extern "C" JNIEXPORT jint JNICALL Java_org_openma5_player_NativeEngine_render(JNIEnv *env,jclass,jlong handle,jshortArray out,jint frames) {
    try {
        Engine *e=engine(handle);
        if(!e || !out || frames<0 || frames>4096 || env->GetArrayLength(out)<frames*2)
            throw std::runtime_error("Invalid audio render buffer");
        unsigned n=e->player->render(&e->pcm[0],frames);
        if(n)env->SetShortArrayRegion(out,0,n*2,&e->pcm[0]);
        return jint(n);
    } catch(const std::exception &ex) {error(env,ex.what());}
      catch(...) {error(env,"Audio rendering failed");}
    return -1;
}
extern "C" JNIEXPORT jdouble JNICALL Java_org_openma5_player_NativeEngine_duration(JNIEnv *,jclass,jlong handle) {
    Engine *e=engine(handle);return e?e->song.playbackDuration():0;
}
extern "C" JNIEXPORT jint JNICALL Java_org_openma5_player_NativeEngine_deviceState(JNIEnv *,jclass,jlong handle) {
    Engine *e=engine(handle);return e?jint(e->synth.deviceState()):0;
}
extern "C" JNIEXPORT jstring JNICALL Java_org_openma5_player_NativeEngine_warnings(JNIEnv *env,jclass,jlong handle) {
    try {
        Engine *e=engine(handle);std::ostringstream text;
        if(e) {
            for(size_t i=0;i<e->song.warnings.size();++i) {if(i)text<<"\n";text<<e->song.warnings[i];}
            if(e->synth.missingPcm())text<<"\nSome PCM samples are unavailable.";
            if(e->synth.unsupportedSysex())text<<"\nSome score commands are unsupported.";
        }
        return env->NewStringUTF(text.str().c_str());
    } catch(...) {error(env,"Cannot read song information");return NULL;}
}
extern "C" JNIEXPORT void JNICALL Java_org_openma5_player_NativeEngine_close(JNIEnv *,jclass,jlong handle) {delete engine(handle);}
