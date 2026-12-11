// Sequencer adapter: only the public OpenMA5 C ABI crosses the DLL boundary.
namespace {
FileSlot *file(int unit,int id) {
    if(!state.core || !state.initialized || !state.created || unit!=1)return NULL;
    std::map<int,FileSlot *>::iterator found=state.files.find(id);
    return found==state.files.end()?NULL:found->second;
}
int prepare(FileSlot &slot,unsigned milliseconds) {
    unsigned __int64 target=static_cast<unsigned __int64>(milliseconds)*state.rate/1000;
    if(target>slot.length)return reject("Seek exceeds selected song range",-2);
    int result=OMA5_StartLooped(slot.core);if(result)return forward(result);
    short discard[1024*2];unsigned __int64 left=target;
    while(left) {unsigned n=unsigned(std::min<unsigned __int64>(1024,left));result=OMA5_Render(slot.core,discard,n);if(result)return forward(result);left-=n;}
    slot.position=target;return 0;
}
}
int __cdecl MaSound_Initialize() {
    trace("Initialize");
    Guard lock;if(!state.core || state.initialized)return reject("Invalid sequencer initialization state",-1);
    state.initialized=true;return 0;
}
int __cdecl MaSound_Terminate() {
    Guard lock;
    for(std::map<int,FileSlot *>::iterator i=state.files.begin();i!=state.files.end();++i)delete i->second;
    state.files.clear();state.created=state.initialized=false;return 0;
}
int __cdecl MaSound_Create(int kind) {
    trace("Create %d",kind);
    kind&=255;
    Guard lock;if(!state.initialized || state.created)return reject("Invalid Create state",-1);
    if(kind!=1)return reject("Only SMAF/MIDI song units are implemented");state.created=true;return 1;
}
int __cdecl MaSound_Delete(int unit) {
    Guard lock;if(unit!=1 || !state.created)return reject("Invalid song unit",-1);
    for(std::map<int,FileSlot *>::iterator i=state.files.begin();i!=state.files.end();++i)delete i->second;
    state.files.clear();state.created=false;return 0;
}
int __cdecl MaSound_Load(int unit,const unsigned char *data,unsigned size,int mode,void *callback,int reserved) {
    trace("Load unit=%d bytes=%u mode=%d reserved=%d",unit,size,mode,reserved);
    Guard lock;
    mode&=255;
    if(!state.initialized || !state.created || unit!=1)return reject("Invalid Load state",-1);
    if(!data || !size || reserved || mode<0 || mode>3)return reject("Invalid Load arguments",-2);
    // The callback is a per-file marker callback, not a load-completion callback.
    // Marker notifications are not claimed by this first sequencer subset.
    (void)callback;
    int id=1;while(state.files.count(id))++id;if(id>5)return reject("No free file slots",-1);
    OMA5_Handle h=NULL;int result=OMA5_Create(state.rate,&h);if(result)return reject("Cannot allocate song core",result);
    result=OMA5_LoadSongMemory(h,data,size);
    if(result) {OMA5_GetLastError(h,state.error,sizeof(state.error));trace("Load ERROR %d %s",result,state.error);OMA5_Destroy(h);return result;}
    try {
        OMA5_SongInfo info={0};info.struct_size=sizeof(info);OMA5_GetSongInfo(h,&info);
        FileSlot *slot=new FileSlot(h);slot->length=static_cast<unsigned __int64>(std::floor(info.duration_seconds*state.rate+.5));
        try {state.files.insert(std::make_pair(id,slot));}catch(...) {delete slot;return reject("Cannot allocate file slot",-1);}
        trace("Load OK id=%d duration=%u ms",id,unsigned(slot->length*1000/state.rate));return id;
    }catch(...) {OMA5_Destroy(h);return reject("Cannot allocate file slot",-1);}
}
int __cdecl MaSound_Unload(int unit,int id,int reserved) {
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || reserved)return reject("Invalid Unload arguments/state",-1);
    if(slot->status!=1)return reject("Close the song before unloading",-1);
    delete slot;state.files.erase(id);return 0;
}
int __cdecl MaSound_Open(int unit,int id,int flags,int reserved) {
    trace("Open %d %d %d %d",unit,id,flags,reserved);
    flags&=65535;
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || slot->status!=1 || reserved)return reject("Invalid Open state",-1);
    if(flags)return reject("Open flags are not implemented");slot->status=2;return 0;
}
int __cdecl MaSound_Close(int unit,int id,int reserved) {
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || (slot->status!=2 && slot->status!=3) || reserved)return reject("Invalid Close state",-1);
    OMA5_Stop(slot->core);slot->position=0;slot->status=1;return 0;
}
int __cdecl MaSound_Standby(int unit,int id,int reserved) {
    trace("Standby %d %d %d",unit,id,reserved);
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || slot->status!=2 || reserved)return reject("Invalid Standby state",-1);
    int result=prepare(*slot,0);if(!result)slot->status=3;return result;
}
int __cdecl MaSound_Seek(int unit,int id,unsigned milliseconds,int mode,int reserved) {
    trace("Seek %d %d %u %d %d",unit,id,milliseconds,mode,reserved);
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || slot->status!=3 || reserved)return reject("Seek requires standby",-1);
    if(mode)return reject("Only millisecond/absolute seeking is implemented");return prepare(*slot,milliseconds);
}
int __cdecl MaSound_Start(int unit,int id,unsigned repeats,int reserved) {
    trace("Start %d %d %u %d",unit,id,repeats,reserved);
    repeats&=65535;
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || slot->status!=3 || reserved)return reject("Start requires standby",-1);
    if(!slot->length)return reject("Cannot start an empty playback range",-1);
    if(slot->position==slot->length) {int result=prepare(*slot,0);if(result)return result;}
    slot->repeats=repeats;slot->status=4;return 0;
}
int __cdecl MaSound_Stop(int unit,int id,int reserved) {
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || (slot->status!=4 && slot->status!=5) || reserved)return reject("Stop requires playback",-1);
    int result=prepare(*slot,0);if(!result)slot->status=3;return result;
}
int __cdecl MaSound_Pause(int unit,int id,int reserved) {
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || slot->status!=4 || reserved)return reject("Pause requires playback",-1);
    slot->status=5;return 0;
}
int __cdecl MaSound_Restart(int unit,int id,int reserved) {
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || slot->status!=5 || reserved)return reject("Restart requires pause",-1);
    slot->status=4;return 0;
}
int __cdecl MaSound_Control(int unit,int id,int command,void *data,int reserved) {
    trace("Control %d %d cmd=%d data=%p reserved=%d",unit,id,command,data,reserved);
    command&=255;
    Guard lock;FileSlot *slot=file(unit,id);if(!slot || reserved)return reject("Invalid Control target",-1);
    switch(command) {
    case 4:return slot->status>=2?int(slot->position*1000/state.rate):-1;
    case 5:return int(slot->length*1000/state.rate);
    case 6:return slot->status;
    case 0:
        if(!data || *static_cast<unsigned char *>(data)>127)return reject("Invalid song volume",-2);
        if(slot->status<2)return reject("Volume requires an opened song",-1);
        slot->volume=*static_cast<unsigned char *>(data);
        return 0;
    case 0x1f:
        if(!data)return reject("Missing auxiliary audio volume",-2);
        if(*static_cast<unsigned char *>(data)==127)return 0;
        return reject("Independent auxiliary audio volume is not implemented");
    case 1:case 2:
        if(!data)return reject("Missing playback control value",-2);
        if(*static_cast<unsigned char *>(data)==(command==1?100:0))return 0;
        return reject("Non-default tempo/key-pitch controls are not implemented");
    case 0x20:return reject("Song is not an auxiliary audio-object handle",-25);
    default:return reject("Song control is not implemented");
    }
}
int __cdecl MaSound_DeviceControlEx(int command,unsigned value,const void *data) {
    Guard lock;(void)command;(void)value;(void)data;return reject("Extended device control is not implemented");
}
