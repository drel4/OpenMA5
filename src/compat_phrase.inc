// MidRadio's Smaf.dll imports these even for normal MMF file playback. Keep
// loader/initialization availability separate from unsupported phrase synthesis.
int __cdecl Phrase_Initialize() {
    Guard lock;trace("Phrase_Initialize");
    if(!state.core || state.phraseInitialized)return reject("Invalid phrase initialization state",-1);
    state.phraseInitialized=true;state.phraseHandler=NULL;return 0;
}
int __cdecl Phrase_Terminate() {
    Guard lock;trace("Phrase_Terminate");state.phraseInitialized=false;state.phraseHandler=NULL;return 0;
}
int __cdecl Phrase_SetEvHandler(void *handler) {
    Guard lock;trace("Phrase_SetEvHandler");
    if(!state.phraseInitialized)return reject("Phrase subsystem is not initialized",-1);
    state.phraseHandler=handler;return 0;
}
int __cdecl Phrase_SetData(int id,const unsigned char *data,unsigned size,unsigned flags) {
    Guard lock;(void)id;(void)data;(void)size;(void)flags;return reject("Phrase data/playback is not implemented");
}
int __cdecl Phrase_Seek(int id,unsigned position) {
    Guard lock;(void)id;(void)position;return reject("Phrase seeking is not implemented");
}
int __cdecl Phrase_Play(int id,unsigned repeats) {
    Guard lock;(void)id;(void)repeats;return reject("Phrase playback is not implemented");
}
int __cdecl Phrase_Pause(int id) {Guard lock;(void)id;return reject("Phrase playback is not implemented");}
int __cdecl Phrase_Restart(int id) {Guard lock;(void)id;return reject("Phrase playback is not implemented");}
int __cdecl Phrase_Stop(int id) {Guard lock;(void)id;return reject("Phrase playback is not implemented");}
int __cdecl Phrase_GetPosition(int id) {Guard lock;(void)id;return reject("Phrase playback is not implemented");}
int __cdecl Phrase_GetLength(int id) {Guard lock;(void)id;return reject("Phrase data is not implemented");}
void __cdecl Phrase_SetVolume(int id,unsigned volume) {Guard lock;(void)id;(void)volume;reject("Phrase playback is not implemented");}
