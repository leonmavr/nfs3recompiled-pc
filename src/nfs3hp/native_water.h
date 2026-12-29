#ifndef NFS3HP_NATIVE_WATER_H_
#define NFS3HP_NATIVE_WATER_H_

#include <x86.h>

namespace win32
{
class WinApplication;
}

namespace nfs3hp
{

/* Whether the race's track stands in the sea, whose colours its "earth" has (native_time_of_day.cpp). */
bool seaTrack(win32::WinApplication* app);
/* A view's sky is drawn: its sea over it, and how high the eye is for the waterfalls (native_render.cpp). */
void drawWaterOfView(win32::WinApplication* app, x86::reg32 view);

/* How far a view's sky is moved up for its horizon to stand at the eye's height (native_render.cpp). */
float skyLift(win32::WinApplication* app, x86::reg32 view);

/* The hour's light on the sea (native_time_of_day.cpp). */
struct SeaLight
{
    float lightDir[3], sun[3], deep[3], shallow[3], foam[3];
    float zenith[3], horizonSun[3], horizonSide[3], horizonOpp[3];
};
SeaLight seaLight(win32::WinApplication* app);

}  // namespace nfs3hp

#endif /* !NFS3HP_NATIVE_WATER_H_ */
