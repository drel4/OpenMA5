#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <mmsystem.h>
#include <process.h>
#include <cstring>
#include <cstdio>

void compatMix(short *pcm,unsigned frames);
namespace {
HWAVEOUT output=NULL;
HANDLE thread=NULL,stopEvent=NULL;
unsigned rate=48000;
FILE *capture=NULL;
unsigned __stdcall captureRun(void *) {
    short pcm[480*2];unsigned frames=rate/100;
    while(WaitForSingleObject(stopEvent,10)==WAIT_TIMEOUT) {
        compatMix(pcm,frames);
        if(std::fwrite(pcm,4,frames,capture)!=frames)break;
    }
    std::fflush(capture);return 0;
}
unsigned __stdcall run(void *) {
    const unsigned frames=rate/100;
    short samples[4][480*2];WAVEHDR headers[4];std::memset(headers,0,sizeof(headers));
    unsigned prepared=0;
    for(unsigned i=0;i<4;++i) {
        headers[i].lpData=reinterpret_cast<LPSTR>(samples[i]);headers[i].dwBufferLength=frames*4;
        if(waveOutPrepareHeader(output,&headers[i],sizeof(WAVEHDR))!=MMSYSERR_NOERROR)break;
        ++prepared;
    }
    unsigned slot=0;
    while(prepared==4 && WaitForSingleObject(stopEvent,0)==WAIT_TIMEOUT) {
        WAVEHDR &header=headers[slot];
        if(header.dwFlags&WHDR_INQUEUE) {WaitForSingleObject(stopEvent,1);continue;}
        compatMix(samples[slot],frames);
        if(waveOutWrite(output,&header,sizeof(header))!=MMSYSERR_NOERROR)break;
        slot=(slot+1)&3;
    }
    waveOutReset(output);
    for(unsigned i=0;i<prepared;++i)waveOutUnprepareHeader(output,&headers[i],sizeof(WAVEHDR));
    return 0;
}
}
int compatAudioStart(unsigned sampleRate) {
    if(thread || output)return -2;
    char path[MAX_PATH];DWORD size=GetEnvironmentVariableA("OPENMA5_COMPAT_CAPTURE",path,MAX_PATH);
    if(size) {
        if(size>=MAX_PATH)return -3;
        capture=std::fopen(path,"wb");if(!capture)return -3;
        rate=sampleRate;stopEvent=CreateEvent(NULL,TRUE,FALSE,NULL);
        if(stopEvent)thread=reinterpret_cast<HANDLE>(_beginthreadex(NULL,0,captureRun,NULL,0,NULL));
        if(!thread) {if(stopEvent)CloseHandle(stopEvent);stopEvent=NULL;std::fclose(capture);capture=NULL;return -3;}
        return 0;
    }
    WAVEFORMATEX format;std::memset(&format,0,sizeof(format));
    rate=sampleRate;format.wFormatTag=WAVE_FORMAT_PCM;format.nChannels=2;format.nSamplesPerSec=rate;
    format.wBitsPerSample=16;format.nBlockAlign=4;format.nAvgBytesPerSec=rate*4;
    if(waveOutOpen(&output,WAVE_MAPPER,&format,0,0,CALLBACK_NULL)!=MMSYSERR_NOERROR) {output=NULL;return -3;}
    stopEvent=CreateEvent(NULL,TRUE,FALSE,NULL);
    if(stopEvent)thread=reinterpret_cast<HANDLE>(_beginthreadex(NULL,0,run,NULL,0,NULL));
    if(!thread) {if(stopEvent)CloseHandle(stopEvent);stopEvent=NULL;waveOutClose(output);output=NULL;return -3;}
    return 0;
}
void compatAudioStop() {
    if(thread) {SetEvent(stopEvent);WaitForSingleObject(thread,INFINITE);CloseHandle(thread);thread=NULL;}
    if(stopEvent) {CloseHandle(stopEvent);stopEvent=NULL;}
    if(output) {waveOutClose(output);output=NULL;}
    if(capture) {std::fclose(capture);capture=NULL;}
}
