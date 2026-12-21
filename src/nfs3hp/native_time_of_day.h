#ifndef NFS3HP_NATIVE_TIME_OF_DAY_H_
#define NFS3HP_NATIVE_TIME_OF_DAY_H_

#include <x86.h>

namespace win32
{
class WinApplication;
}

namespace nfs3hp
{

constexpr int kTimeOfDayHours = 24;
constexpr int kDefaultTimeOfDayHour = 12;
/* Language-text ids for "00:00" .. "23:00" (specialText answers them),
 * clear of paint (0x900), imported tracks (0x920..0x93f), cars (0x940..0xb0f)
 * and sub-classes (0xc00..0xc14). */
constexpr x86::reg32 kTimeOfDayTextFirst = 0x1000;

/* Selected hour (0..23) and helpers. */
int timeOfDayHour();
void setTimeOfDayHour(int hour, bool save = true);
bool isNightHour(int hour);
int activeRaceHour(win32::WinApplication* app);

/* Language text lookup for specialText (native_frontend_text.cpp). */
x86::reg32 timeOfDayText(x86::reg32 id);

/* Track-load hooks (disassembly/nfs3hp.19.cpp). */
void applyTimeOfDayOnTrackLoad(win32::WinApplication* app);
bool timeOfDayEnsureSunLoaded(win32::WinApplication* app);
x86::reg32 timeOfDaySunQuadColor(win32::WinApplication* app);

/* Per-frame rendering hooks (native_render.cpp, native_thrash.cpp, nfs3hp_main.cpp). */
void tintCloudDomeVertices(win32::WinApplication* app);
void timeOfDayLightDir(win32::WinApplication* app, float dir[3]);
float timeOfDayGlareIntensity(win32::WinApplication* app);
void timeOfDayGlareTint(win32::WinApplication* app, float rgb[3]);
float timeOfDayShadowScale(win32::WinApplication* app);
void timeOfDayColourGrade(win32::WinApplication* app, float& r, float& g, float& b, float& sat, float& contrast);
float timeOfDayNightLiftScale(win32::WinApplication* app);

/* High-res 2D parallax horizon backdrop hooks (disassembly/nfs3hp.19.cpp, native_render.cpp). */
bool queueTimeOfDayBackdrop(win32::WinApplication* app, x86::reg32 view);
void flushTimeOfDayBackdrop();
x86::reg32 timeOfDayHorizonVertexColor(win32::WinApplication* app);

}  // namespace nfs3hp

#endif /* !NFS3HP_NATIVE_TIME_OF_DAY_H_ */
