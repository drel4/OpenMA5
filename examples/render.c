#include "openma5_c.h"
#include <stdio.h>
/* VS2010 Native Tools prompt, from the repository root:
   cl /nologo /TC /Iinclude examples\render.c /Febuild\render-example.exe /link build\OpenMA5.lib
   build\render-example.exe input.mmf new-output.wav
*/
int main(int argc,char **argv)
{
    OMA5_Handle engine=0;
    char error[512];
    int result;
    if(argc!=3) {puts("Usage: render-example input.mmf new-output.wav");return 2;}
    result=OMA5_Create(48000,&engine);
    if(result) {puts("Cannot initialize OpenMA5");return 1;}
    result=OMA5_LoadSong(engine,argv[1]);
    if(!result)result=OMA5_WriteWav(engine,argv[2]);
    if(result) {OMA5_GetLastError(engine,error,sizeof(error));puts(error);}
    OMA5_Destroy(engine);
    return result?1:0;
}
