#ifndef OPENMA5_AL_FILTER_H
#define OPENMA5_AL_FILTER_H
namespace openma5 {
// Per-carrier MA5 Analog Lite state. Coefficients are shared read-only data.
class AlFilter {
    const unsigned char *parameters_;
    int band_,low_,stage_,value_,levels_[5],rates_[4],key_,resonance_;
    int brightness_,controlResonance_,rateIndex_,noiseTarget_,noiseValue_,noiseStep_;
    unsigned sampleRate_,phase_,phaseStep_,random_;
    bool noise_;
    void envelope();
public:
    AlFilter();
    void start(const unsigned char *data,unsigned sampleRate,int note,unsigned clock,int brightness,int resonance);
    void controls(int brightness,int resonance);
    void release();
    double process(double sample);
};
}
#endif
