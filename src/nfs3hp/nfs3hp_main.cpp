#include <SDL3/SDL_main.h>
#include <lib/file.h>
#include <lib/registry.h>
#include <lib/gamepad.h>
#include <lib/memmap.h>
#include <lib/timer.h>
#include <nfs3hp.h>
#include <winapi/glide2x.h>
#include "native_feedback.h"
#include <winapi/version.h>
#include <lib/gliderenderer.h>
#include "native_thrash.h"
#include "car_arrays.h"
#include "native_exhausts.h"
#include "native_settings.h"
#include "native_time_of_day.h"
#include "native_track_imports.h"
#include "dynamic_fullscreen.h"
#include <SDL3/SDL.h>
#include <algorithm>
#ifndef _WIN32
#include <csignal>
#include <execinfo.h>
#include <unistd.h>
#endif
#include <array>
#include <atomic>
#include <string>
#include "native_car_handling.h"
#include "native_car_classes.h"
#include "native_car_rev.h"
#include "native_car_stats.h"
#include "native_career.h"
#include "native_vinyl_menu.h"
#include "native_car_view.h"
#include <unordered_map>
#include <vector>
#ifdef __ANDROID__
#include <SDL3/SDL_system.h>
#include <fcntl.h>
#include <jni.h>
#include <unistd.h>
#endif

namespace nfs3hp
{
// menu_data.cpp: the port's versions of menu files, read in place of the game's.
void installMenuData();

/* The MAD player runs on the game thread. Android's UI thread only requests
 * that its normal cleanup path run at the next frame boundary. */
static std::atomic_bool s_moviePlaying{false};
static std::atomic_bool s_movieSkip{false};

void moviePlaying(bool playing)
{
    s_movieSkip.store(false, std::memory_order_release);
    s_moviePlaying.store(playing, std::memory_order_release);
#ifndef __ANDROID__
    /* NFS_SKIP_MOVIES=1: every movie ends as it starts.  A desktop has no
     * launcher and the intro's three films come before the first menu. */
    if (playing)
    {
        const char* skip = SDL_getenv("NFS_SKIP_MOVIES");
        if (skip && *skip && SDL_strcmp(skip, "0") != 0)
            s_movieSkip.store(true, std::memory_order_release);
    }
#endif
}

// native_autorace.cpp: an automatic race (NFS_AUTORACE), a hidden window (NFS_HEADLESS).
bool autoRaceRunning();
bool autoRaceHeadless();

bool movieSkipRequested()
{
    // An automatic race (NFS_AUTORACE) shows no films: each ends as it starts.
    if (autoRaceRunning())
        return true;
    return s_movieSkip.load(std::memory_order_acquire);
}

static bool requestMovieSkip()
{
    if (!s_moviePlaying.load(std::memory_order_acquire)) return false;
    s_movieSkip.store(true, std::memory_order_release);
    return true;
}

/* NFS_CAR_DETAIL_FULL, read once: unset or anything but "0" means on.  The
 * generated code patched by tools/apply_car_detail.py asks it too. */
bool fullCarDetail()
{
    static const bool full = []() {
        const char* value = SDL_getenv("NFS_CAR_DETAIL_FULL");
        return !value || SDL_strcmp(value, "0") != 0;
    }();
    return full;
}

/* The TCP/IP port a race is hosted and joined on (tools/apply_network_port.py):
 * NFS_NET_PORT, read once, 9803 as the Modern Patch has it unless the launcher
 * says 1030, the original's.  Every player of one race needs the same. */
x86::reg32 networkPort()
{
    static const x86::reg32 port = []() {
        const char* value = SDL_getenv("NFS_NET_PORT");
        const int chosen = value ? SDL_atoi(value) : 0;
        return x86::reg32(chosen > 0 && chosen < 65536 ? chosen : 9803);
    }();
    return port;
}

/* Races at the x87's extended precision, as the Modern Patch runs them
 * (tools/apply_race_precision.py): NFS_FPU_EXTENDED, on unless it is 0.  The
 * race loop takes the precision control down to single precision before each
 * race, as a PC of 1998 had it, and so do four functions that call out
 * mid-race; the Modern Patch drops that fldcw and races at the 64 bits fninit
 * leaves.  With it on, the word the game loads keeps its
 * rounding and exception bits and gets its precision control back at 64 bits.
 * Every player of a network race needs the same: the race is simulated on
 * every machine. */
bool extendedRaces()
{
    static const bool on = []() {
        const char* value = SDL_getenv("NFS_FPU_EXTENDED");
        return !(value && SDL_strcmp(value, "0") == 0);
    }();
    return on;
}

x86::reg16 raceControl(x86::reg16 word)
{
    return extendedRaces() ? x86::reg16(word | 0x0300) : word;
}

/* Whether the player is driving.  A race is one call of the game's own -- set
 * up by sub_4a3400, taken down again by sub_4a35d0, each called from one place
 * only -- and tools/apply_race_state.py marks both, so this follows it exactly
 * rather than guessing from the screen or from what the car is doing. */
static bool s_raceRunning = false;
/* The race's loading screen is up: the race is running, but nobody drives it
 * yet, so the touch controls stay hidden (layoutTick). */
static bool s_loadingScreen = false;

void raceRunning(bool running)
{
    s_raceRunning = running;
    /* A load cut short leaves the race without finishing its setup, and so
     * without the end of the loading screen (loadingScreenFit). */
    if (!running)
    {
        win32::glide2x::fitFourThree(false);
        win32::glide2x::unpacedFrames(false);
        s_loadingScreen = false;
    }
}

/* The loading screen at 4:3 in the middle of a wide screen, as the Modern Patch
 * shows it (tools/apply_loading_screen.py): from the start of the loading
 * picture, the whole picture black and everything drawn squeezed into the 4:3
 * rectangle in its middle; once the race is loaded, the whole screen again. */
void loadingScreenFit(win32::WinApplication* app, x86::CPU& cpu, bool on)
{
    {
        // How long a race takes to load, from its loading picture to the race.
        static Uint64 started = 0;
        if (on)
            started = SDL_GetTicks();
        else if (started)
        {
            /* The race's clock (the timer sub_42dcb0 sets going, [0x5efdf8]
             * a tick every two of its calls) must have ticked once by the time
             * the race begins, or sub_4c4e40 takes the race for dead and
             * quits the game -- a load that never waited for a frame can end
             * before it has (its frames let go, the guest was hardly ever let go
             * for the timer's thread).  So the race waits for that first tick,
             * the guest let go meanwhile (at most a second). */
            const Uint64 waitFrom = SDL_GetTicks();
            while (app->getMemory<x86::reg32>(0x5537a4) != 0
                   && x86::sreg32(app->getMemory<x86::reg32>(0x5efdf8)) <= 0 && SDL_GetTicks() - waitFrom < 1000)
            {
                // The timer's thread runs the game's code too: the guest let go meanwhile.
                app->unlockContext(cpu);
                SDL_Delay(2);
                app->lockContext(cpu);
            }
            SDL_Log("[LOAD] the race loaded in %.2f s (clock %d, waited %u ms)", double(SDL_GetTicks() - started) / 1000.0,
                    x86::sreg32(app->getMemory<x86::reg32>(0x5efdf8)), unsigned(SDL_GetTicks() - waitFrom));
            started = 0;
        }
    }
    if (on)
        win32::glide2x::clearPicture(app, cpu);
    win32::glide2x::fitFourThree(on);
    /* The loading picture's flips unpaced (NFS_FAST_LOAD, on; 0 or off for
     * paced): the game flips it as it reads, and each flip waited for its
     * turn at the frame rate -- most of a race's loading time. */
    static const bool fast = [] {
        const char* text = SDL_getenv("NFS_FAST_LOAD");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    win32::glide2x::unpacedFrames(on && fast);
    s_loadingScreen = on;
}

bool loadingScreenUp()
{
    return s_loadingScreen;
}

/* The NFS emblem of a dialog box over a race -- the pause menu's "Quit to:" and
 * the like (tools/apply_widescreen.py, around its draw in sub_4438d0).  The
 * game lays the box out for 640x480 and stretches it over the whole picture,
 * which the box and its buttons bear; the round emblem comes out an oval.  So
 * for its one draw each triangle narrows by the 4:3 factor towards its own left
 * edge, and the emblem is round again where it stands, at the box's corner --
 * the box as the game stretches it, as the Modern Patch has it. */
void dialogEmblem(bool drawing)
{
    win32::glide2x::squeezeToLeft(drawing);
}

void carVerticesDone();  // native_vertices.cpp
void smoothFrameDone(win32::WinApplication* app);  // native_effects.cpp
void headlightsFrameDone();  // native_render.cpp
void skylessFrameDone(win32::WinApplication* app);  // native_render.cpp
void dropListWheel(float notches);  // native_droplist.cpp

bool raceIsRunning()
{
    return s_raceRunning;
}

/* Whether the game is waiting for a name to be typed: the dialog that takes one
 * is up (tools/apply_text_entry.py).  Read once a frame by textEntryTick, which
 * is what raises and lowers the phone's keyboard by it. */
static bool s_takingText = false;

void textEntry(bool taking)
{
    s_takingText = taking;
}

bool takingText()
{
    return s_takingText;
}

/* The depth a Screen Size entry reads (tools/apply_full_colour.py): the mode
 * table's 16 is what the game keeps, but a race is drawn in full colour and,
 * with the game's 32-bit textures taken, in full colour throughout. */
x86::reg32 shownDepth(x86::reg32 depth)
{
    return depth == 16 && win32::glide2x::fullColourTextures() ? 32 : depth;
}

/* View Distance at Full: the player's choice in the Graphics menu, [0x6fbc28],
 * Full to Close as 0 to 3.  At Full the game already draws the track at full
 * detail out to its far distance; tools/apply_track_detail.py has the two below
 * take that distance to 500 wherever the game held it shorter. */
static bool viewDistanceFull(win32::WinApplication* app)
{
    return app->getMemory<x86::reg32>(0x6fbc28) == 0;
}

/* Which table of multipliers sub_41d620 scales the distances by: 0x41a8bc, whose
 * widest row leaves the far distance whole, or 0x41a8b0, whose widest row keeps
 * three quarters of it.  `reduced` is the game's own choice, [0x6fd4c8]; at Full
 * the distance is whole. */
x86::reg32 viewDistanceReduced(win32::WinApplication* app, x86::reg32 reduced)
{
    return viewDistanceFull(app) ? 0u : reduced;
}

/* The far distance of each split-screen view, in 16.16: the game's 440, or at
 * Full the 500 a single view has. */
x86::reg32 splitFarDistance(win32::WinApplication* app, x86::reg32 distance)
{
    return viewDistanceFull(app) ? x86::reg32(500) << 16 : distance;
}

/* NFS_MIRROR_FULL, read once: unset or anything but "0" means the rear-view
 * mirror draws as the main view does (tools/apply_mirror_detail.py). */
static bool fullMirror()
{
    static const bool full = []() {
        const char* value = SDL_getenv("NFS_MIRROR_FULL");
        return !value || SDL_strcmp(value, "0") != 0;
    }();
    return full;
}

/* The rear-view mirror at the main view's distances.  A single-screen race has
 * two views (sub_41d960): the main one from sub_41df10's first template, the
 * mirror from its fourth -- polygons culled beyond 150, the far distance 100,
 * the track's detailed model only to 40 and its middle one to 80, six blocks
 * of track -- so the mirror showed little behind the car, and the low model's
 * holes.  sub_41d620 works out the main view's distances from View Distance;
 * here, before it turns them into floats for every view, the mirror takes the
 * main view's whole set, +0x20 to +0x4c of its 84-byte record (the camera's
 * own record at +0x1c stays).  Split screen has no mirror and is left alone. */
void mirrorFollowsMain(win32::WinApplication* app)
{
    if (!fullMirror() || app->getMemory<x86::reg32>(0x6fd3b0) == 1 || app->getMemory<x86::reg32>(0x5dd0dc) != 2)
        return;
    const x86::reg32 mainView = 0x5dd0e0;
    const x86::reg32 mirror = mainView + 0x54;
    for (x86::reg32 at = 0x20; at < 0x50; at += 4)
        app->getMemory<x86::reg32>(mirror + at) = app->getMemory<x86::reg32>(mainView + at);
}

/* A view pass's kind ([0x7a3d14], 1 for the mirror) where the game asks it to
 * leave something out of the mirror: with the mirror drawn in full, the main
 * view's 0 (tools/apply_mirror_detail.py). */
x86::reg32 mirrorAsMain(x86::reg32 kind)
{
    return kind == 1 && fullMirror() ? 0 : kind;
}

/* The mirror's factor on the car level-of-detail distances and the cars' cull
 * distance (sub_4bb5d0, [0x540138] = 0.6): 1 with the mirror drawn in full, so
 * the cars in it are the ones the main view would draw at that distance. */
double mirrorCarScale(double scale)
{
    return fullMirror() ? 1.0 : scale;
}

/* Wheel spin, per car.  The game turns a car's wheels by the frames elapsed
 * since one stamp shared by every car and every view (0x55fe28), written as
 * each view pass ends, so a car first drawn in a later pass of the same frame
 * -- the second split-screen view, the rear-view mirror -- saw no time pass and
 * its wheels stood still.  tools/apply_car_detail.py routes the three reads of
 * that stamp here: sub_4b9140 and sub_4b9280 for the two wheel angles, and
 * sub_4b90e0, two ways, for the body.  Each keeps its own stamp per car, so a
 * car still advances once per frame, whichever view draws it first. */
x86::reg32 carWheelStamp(win32::WinApplication* app, x86::reg32 car, x86::reg32 which)
{
    static std::unordered_map<x86::reg32, std::array<x86::reg32, 4>> s_stamps;
    const x86::reg32 frame = app->getMemory<x86::reg32>(0x7d3684);
    auto entry = s_stamps.try_emplace(car);
    x86::reg32& stamp = entry.first->second[which & 3];
    x86::reg32 last = entry.second ? app->getMemory<x86::reg32>(0x55fe28) : stamp;
    /* A stamp from an earlier race -- the frame count starts over and car
     * records are reused -- would freeze the wheels until the count caught up,
     * and one from long ago would spin them through hundreds of turns at once. */
    if (last > frame || frame - last > 4)
        last = frame - 1;
    stamp = frame;
    return last;
}

/* Dynamic Fullscreen: a race on the whole screen, whatever its proportions --
 * 16:9, 18:9, 19.5:9, 20:9, a tablet's 16:10 or 4:3, a foldable open or shut.
 * One mode of the Voodoo2 driver's table (kDynamicEntry, the last, so the
 * Graphics menu lists it last) is the port's: its size is worked out from the
 * screen, the height the screen's own up to 1080 and the width the screen's
 * proportion of it, and Glide opens it under kResolutionDynamic.  Nothing of
 * the game's art is redrawn for it: every camera already widens its view to
 * the screen's shape (widescreenHalfAngle) and the HUD keeps its proportions
 * (widescreenHudRect).
 *
 * The size is measured again as each race opens its mode (screenModeNative,
 * sub_4bef50), so a foldable opened or shut between races gets its new shape
 * at the next one; during a race the picture keeps its shape and the
 * presenter puts it between bars.  The Graphics menu shows the mode as
 * "Dynamic Fullscreen", and the settings keep kDynamicFullscreenWidth for it
 * in place of a width, which sub_4bee80 (tools/apply_widescreen.py) turns
 * back into the mode at start, on any screen. */
constexpr x86::reg32 kModeTable = 0xa92018;       // voodoo2a's modes, 40 bytes each
constexpr x86::reg32 kModeResolutions = 0xa922e8; // each mode's Glide resolution id
constexpr x86::reg32 kDynamicEntry = 16;
constexpr x86::reg32 kDynamicMaxHeight = 1080;
static x86::reg32 s_dynamicWidth = 0;
static x86::reg32 s_dynamicHeight = 0;

/* The size of the screen the game is drawn on, in pixels: its window's, or
 * before there is one, the display's. */
static bool screenPixels(int& w, int& h)
{
    w = h = 0;
    int count = 0;
    if (SDL_Window** windows = SDL_GetWindows(&count))
    {
        if (count > 0)
            SDL_GetWindowSizeInPixels(windows[0], &w, &h);
        SDL_free(windows);
    }
    if (w <= 0 || h <= 0)
    {
        if (const SDL_DisplayMode* mode = SDL_GetCurrentDisplayMode(SDL_GetPrimaryDisplay()))
        {
            w = mode->w;
            h = mode->h;
        }
    }
    return w > 0 && h > 0;
}

/* Dynamic Fullscreen's size for the screen as it is now, landscape: the
 * screen's height up to 1080, the width in its proportion, a multiple of 8
 * and no narrower than 4:3. */
static void dynamicFullscreenSize(x86::reg32& width, x86::reg32& height)
{
    int w = 0, h = 0;
    if (!screenPixels(w, h))
    {
        width = 1920;
        height = 1080;
        return;
    }
    const x86::reg32 across = x86::reg32(SDL_max(w, h)), down = x86::reg32(SDL_min(w, h));
    height = SDL_min(down, kDynamicMaxHeight) & ~1u;
    width = ((across * height / down + 4) / 8) * 8;
    width = SDL_max(width, (height * 4 / 3 + 7) / 8 * 8);
}

bool dynamicFullscreenMode(x86::reg32 mode)
{
    return mode == kDynamicEntry && s_dynamicWidth != 0;
}

/* Dynamic Fullscreen's mode measured again and put in the driver's table and
 * Glide's.  True when its size changed. */
bool dynamicFullscreenRefresh(win32::WinApplication* app)
{
    if (s_dynamicWidth == 0)
        return false;
    x86::reg32 width, height;
    dynamicFullscreenSize(width, height);
    if (width == s_dynamicWidth && height == s_dynamicHeight)
        return false;
    SDL_Log("[SCREEN] Dynamic Fullscreen %ux%u -> %ux%u", unsigned(s_dynamicWidth), unsigned(s_dynamicHeight),
            unsigned(width), unsigned(height));
    s_dynamicWidth = width;
    s_dynamicHeight = height;
    app->getMemory<x86::reg32>(kModeTable + kDynamicEntry * 40) = width;
    app->getMemory<x86::reg32>(kModeTable + kDynamicEntry * 40 + 4) = height;
    win32::glide2x::setDynamicResolution(width, height);
    return true;
}

/* Dynamic Fullscreen put in the driver's table at start (main), measured
 * against the display. */
void dynamicFullscreenStart(win32::WinApplication* app)
{
    x86::reg32 width, height;
    dynamicFullscreenSize(width, height);
    s_dynamicWidth = width;
    s_dynamicHeight = height;
    const x86::reg32 mode = kModeTable + kDynamicEntry * 40;
    app->getMemory<x86::reg32>(mode) = width;
    app->getMemory<x86::reg32>(mode + 4) = height;
    app->getMemory<x86::reg32>(mode + 16) = 1;
    app->getMemory<x86::reg32>(kModeResolutions + kDynamicEntry * 4) = win32::glide2x::kResolutionDynamic;
    win32::glide2x::setDynamicResolution(width, height);
    SDL_Log("[SCREEN] Dynamic Fullscreen %ux%u", unsigned(width), unsigned(height));
}

/* The Graphics menu's line for a mode as sub_448210 has just written it (a
 * list entry: the mode at +0, its line from +0x14 on, 0x100 bytes of room):
 * Dynamic Fullscreen's by its name (tools/apply_widescreen.py, 0x448291). */
void dynamicFullscreenLabel(win32::WinApplication* app, x86::reg32 entry)
{
    if (!dynamicFullscreenMode(app->getMemory<x86::reg32>(entry)))
        return;
    char* line = &app->getMemory<char>(entry + 0x14);
    SDL_strlcpy(line, kDynamicFullscreenName, 0x100);
}

/* sub_4bee80's answer for the saved screen size (tools/apply_widescreen.py, at
 * 0x4bef35): Dynamic Fullscreen's mode where the settings keep its marker,
 * the nearest mode of that width otherwise. */
x86::reg32 dynamicSavedMode(x86::reg32 found, x86::reg32 width)
{
    return width == kDynamicFullscreenWidth && s_dynamicWidth != 0 ? kDynamicEntry : found;
}

/* Screen sizes the Graphics menu may list.  sub_4bed90 passes the menu only
 * driver modes whose width is exactly 4/3 of their height, and
 * tools/apply_widescreen.py has it ask here too: an exact 16:9 is taken as
 * well, which is the 1280x720 main() adds to the Voodoo2 driver's table, and
 * Dynamic Fullscreen's size, whatever its shape.  The driver's own 856x480 is
 * not quite 16:9 and stays unlisted. */
bool widescreenMode(x86::reg32 width, x86::reg32 height)
{
    return width * 9 == height * 16 || (s_dynamicWidth != 0 && width == s_dynamicWidth && height == s_dynamicHeight);
}

/* A camera's horizontal half field of view, in whole degrees, for the view it
 * draws into (tools/apply_widescreen.py, in sub_4dbce0).
 *
 * The projection takes both angles and works a focal length out of each --
 * half the width over the tangent of the horizontal, half the height over the
 * tangent of the vertical (sub_4fd2b0, through the game's own sine table).
 * Nothing is distorted only while those two come out equal, which asks that the
 * tangents stand in the ratio of the view's sides.  The game's own rule, the
 * vertical angle being 13/16 of the horizontal one in whole degrees, gives that
 * ratio at a single angle and drifts either side of it: about 1.27 at a
 * horizontal half angle of 30 degrees, 1.35 at 45, 1.52 at 60, where a 4:3
 * screen asks for 1.33.  So the original squeezed its picture at close angles
 * and stretched it at wide ones by a few percent -- little enough to pass on a
 * 4:3 monitor, plain enough to see through the wide cinema cameras of a replay
 * or a finish.
 *
 * The vertical angle stays exactly what the game made it, and the horizontal
 * one becomes the one that view's shape asks for.  On a wide screen that is
 * Hor+ -- the vertical view unchanged, more of the world at the sides -- and on
 * any screen it is the game's proportions put right, at every camera angle,
 * which is what a round wheel wants.  The view is the rectangle being drawn
 * into ([0x7cdba0]), so split screen's halves each get their own shape. */
x86::reg32 widescreenHalfAngle(win32::WinApplication* app, x86::reg32 half, x86::reg32 vertical)
{
    /* Outside a race the view rectangle is stale: a race leaves its own there
     * (1920x1080 on a 1080p race) and the menus never set it again, so the
     * Player Car screen, drawn at 640x480, got Hor+ after the first race --
     * even one quit on its loading screen.  There the screen is the view. */
    const x86::reg32 at = raceIsRunning() ? 0x7cdba0 : 0x7cdae0;
    const x86::sreg32 width = x86::sreg32(app->getMemory<x86::reg32>(at));
    const x86::sreg32 height = x86::sreg32(app->getMemory<x86::reg32>(at + 4));
    const x86::sreg32 down = x86::sreg32(vertical);
    if (width <= 0 || height <= 0 || down <= 0 || down >= 90 || x86::sreg32(half) <= 0 || half >= 90)
        return half;
    const double across = SDL_atan(SDL_tan(double(down) * SDL_PI_D / 180.0) * double(width) / double(height))
                          * 180.0 / SDL_PI_D;
    const x86::sreg32 rounded = x86::sreg32(SDL_lround(across));
    return rounded > 0 && rounded < 90 ? x86::reg32(rounded) : half;
}

/* The half width a zoomed camera's x scale is made of (tools/apply_widescreen.py,
 * in sub_4dbde0).  The replay's and the finish's television cameras set their
 * projection from their zoom rather than an angle: x scale half the view's width
 * times the zoom, y scale half its height times the zoom and times 1.34834
 * ([0x54972c]), the game's 4:3.  Those agree on a 4:3 view; on a 16:9 one the y
 * scale is a quarter short and the cars come out squashed.  On a view wider than
 * 4:3 the x scale takes the y scale's size, half the height times 1.34834, so
 * pixels are square again, the vertical view is the game's and more of the
 * world shows at the sides.  Only an active race gets Hor+; a 4:3 race keeps
 * the game's half width.  (The Player Car screen does not come through here, as
 * a log showed: it takes the angle projection, see widescreenHalfAngle.) */
float zoomHalfWidth(win32::WinApplication* app)
{
    const float halfWidth = app->getMemory<float>(0x5600ac);
    const float halfHeight = app->getMemory<float>(0x5600b0);
    if (!raceIsRunning() || !(halfWidth * 3.0f > halfHeight * 4.0f))
        return halfWidth;
    return float(double(halfHeight) * app->getMemory<double>(0x54972c));
}

/* The rectangle the in-car cabin is drawn in (tools/apply_cabin_fit.py): field
 * 0 to 3 of x, y, width and height.  The game takes the view's own rectangle
 * ([0x7cdb98]), and the cabin picture and the wheel over it are drawn for 4:3, so
 * on a wider screen they stretched with it.  Here the cabin keeps the view's
 * width and takes the height that width has on a 4:3 screen, centred on the view
 * from top to bottom: the dashboard and the wheel keep their proportions and fill
 * the view from side to side, and what no longer fits runs off the top and the
 * bottom alike, where the game's clip window cuts it -- a little of the roof, a
 * little of the dashboard's lower edge.  Standing on the bottom edge instead, the
 * whole of the extra height went upwards and the wheel rose into the road.
 * Centred, a point halfway down the picture stays halfway down the screen, as
 * on 4:3.  How much taller comes from the screen rather than the view, so a
 * split-screen half, which the game squashes to half height on a 4:3 screen too,
 * keeps that look and loses the same share.  A screen no wider than 4:3 keeps the
 * game's own rectangle. */
x86::reg32 cabinRect(win32::WinApplication* app, x86::reg32 field)
{
    const x86::sreg32 x = x86::sreg32(app->getMemory<x86::reg32>(0x7cdb98));
    const x86::sreg32 y = x86::sreg32(app->getMemory<x86::reg32>(0x7cdb9c));
    const x86::sreg32 width = x86::sreg32(app->getMemory<x86::reg32>(0x7cdba0));
    const x86::sreg32 height = x86::sreg32(app->getMemory<x86::reg32>(0x7cdba4));
    const x86::reg32 screenWidth = app->getMemory<x86::reg32>(0x7cdae0);
    const x86::reg32 screenHeight = app->getMemory<x86::reg32>(0x7cdae4);
    x86::sreg32 fitHeight = height;
    if (height > 0 && screenHeight && screenWidth * 3 > screenHeight * 4)
        fitHeight = x86::sreg32(SDL_lround(double(height) * double(screenWidth) * 3.0 / (double(screenHeight) * 4.0)));
    switch (field)
    {
    case 0: return x86::reg32(x);
    case 1: return x86::reg32(y + (height - fitHeight) / 2);
    case 2: return x86::reg32(width);
    default: return x86::reg32(fitHeight);
    }
}

/* The size the HUD works its sizes out from (tools/apply_hud_scale.py).  The
 * game takes them from the screen it draws on -- the frame around each element
 * and its insets, the gap beside it, the text -- as a fraction of its width,
 * which on a 4:3 screen is the same as a fraction of its height.  Any other
 * shape is not, so what those reads get instead is the 4:3 screen that fits in
 * this one: on a wider screen the width that height would have, on a taller one
 * the height that width would have.  A border then stays the thickness it was
 * drawn with and text the size.  Where an element sits is a separate question,
 * answered in widescreenHudRect; these only say how big its parts are. */
x86::reg32 hudReferenceWidth(win32::WinApplication* app)
{
    const x86::reg32 width = app->getMemory<x86::reg32>(0x7cdac8);
    const x86::reg32 height = app->getMemory<x86::reg32>(0x7cdacc);
    if (!height || width * 3 <= height * 4)
        return width;
    return (height * 4) / 3;
}

x86::reg32 hudReferenceHeight(win32::WinApplication* app)
{
    const x86::reg32 width = app->getMemory<x86::reg32>(0x7cdac8);
    const x86::reg32 height = app->getMemory<x86::reg32>(0x7cdacc);
    if (!width || height * 4 <= width * 3)
        return height;
    return (width * 3) / 4;
}

/* How a HUD element is drawn on the screen in use against its layout: whether
 * its left and right edges move or its top and bottom, and by what factor about
 * their centre.  False for an element drawn as laid out -- all of them on a
 * screen no wider than 4:3.  See widescreenHudRect. */
static bool widescreenHudScale(win32::WinApplication* app, x86::reg32 element, bool& across, double& scale)
{
    const x86::reg32 width = app->getMemory<x86::reg32>(0x7cdae0);
    const x86::reg32 height = app->getMemory<x86::reg32>(0x7cdae4);
    if (!height || width * 3 <= height * 4)
        return false;
    const double narrow = double(height) * 4.0 / (double(width) * 3.0);
    /* Element 8 -- the replay bar, which the port's bottle of nitro takes the
     * place of -- is drawn as laid out: a bottle has a shape of its own, and
     * the bottle is drawn in the box the editor shows. */
    if (element == 1 || element == 3 || element == 6)
    {
        across = true;
        scale = narrow;
        return true;
    }
    if (element == 21)
    {
        across = false;
        scale = 1.0 / narrow;
        return true;
    }
    return false;
}

/* HUD elements the game draws as pictures keep their shape on a wide screen
 * (tools/apply_widescreen.py, at the end of sub_480910).  The game lays every
 * element out as a fraction of the screen -- the DashHud .POS files, kept in
 * config.dat -- and sub_480910 turns that into pixels by the screen's width and
 * height, so on 16:9 each came out a third wider than it was drawn.  The analog
 * speedometer and tachometer and the tutorial icon (elements 1, 3 and 6 of the
 * 23 a .POS file lists) are narrowed about their centre by as much as the
 * screen is wider than 4:3, and the spike belt indicator (21) is made taller by
 * as much instead: the elements, and the ways, the Modern Patch settled on.
 * Element 8 -- the replay bar's, which the port's bottle of nitro takes the
 * place of -- is not one of them: a bottle has its own shape and keeps it.  Everything else keeps its layout, still a fraction of the screen.
 * The layout itself stays as laid out, so a 4:3 screen finds the HUD as it was;
 * the HUD editor is told the difference (hudLayoutDesigned, hudLayoutsDrawn).
 * `slot` is the element's offset in the table of pixel rectangles at 0x749758:
 * 23 per player, four ints each -- x0, y0, x1, y1.  How much wider is taken from
 * the screen mode itself, not from the size sub_480910 was handed, which in
 * split screen is one player's half. */
void widescreenHudRect(win32::WinApplication* app, x86::reg32 slot)
{
    bool across;
    double scale;
    if (!widescreenHudScale(app, (slot % (23 * 16)) / 16, across, scale))
        return;
    const x86::reg32 rect = 0x749758 + slot;
    const x86::reg32 first = across ? 0 : 4, second = across ? 8 : 12;  // x0 and x1, or y0 and y1
    const double a = double(x86::sreg32(app->getMemory<x86::reg32>(rect + first)));
    const double b = double(x86::sreg32(app->getMemory<x86::reg32>(rect + second)));
    const double centre = (a + b) / 2.0, half = (b - a) * scale / 2.0;
    app->getMemory<x86::reg32>(rect + first) = x86::reg32(x86::sreg32(SDL_lround(centre - half)));
    app->getMemory<x86::reg32>(rect + second) = x86::reg32(x86::sreg32(SDL_lround(centre + half)));
}

/* The same change on an element's layout, the fractions of the screen the game
 * keeps it at: four floats, top, left, bottom and right (tools/apply_hud_editor.py).
 * By `scale` for as it is drawn, by its inverse for as it is laid out. */
static void scaleHudLayout(win32::WinApplication* app, x86::reg32 rect, bool across, double scale)
{
    const x86::reg32 first = across ? 4 : 0, second = across ? 12 : 8;  // left and right, or top and bottom
    const double a = app->getMemory<float>(rect + first), b = app->getMemory<float>(rect + second);
    const double centre = (a + b) / 2.0, half = (b - a) * scale / 2.0;
    app->getMemory<float>(rect + first) = float(centre - half);
    app->getMemory<float>(rect + second) = float(centre + half);
}

/* The HUD editor writing an element's place into its layout, from the rectangle
 * it moves -- the one drawn: put back as laid out, or every edit would narrow a
 * gauge that drawing then narrows again.  `rect` is the layout's four floats. */
void hudLayoutDesigned(win32::WinApplication* app, x86::reg32 rect, x86::reg32 element)
{
    bool across;
    double scale;
    if (widescreenHudScale(app, element, across, scale))
        scaleHudLayout(app, rect, across, 1.0 / scale);
}

/* The standings table's rectangle made the panel it is drawn as
 * (tools/apply_hud_editor.py, at the end of sub_481c50).  The table's layout is
 * a box half the screen wide and a third high, and sub_481c50 draws the table as
 * a panel only as big as its rows: at the box's left edge, as wide as the widest
 * row ([0x7925c8], or [0x7925cc] for the table's other layout), and from the
 * box's bottom up or its top down, as the table keeps to one or the other -- top
 * and bottom it leaves at [0x724780] and [0x724788] per player.  Nothing else
 * reads the rest of the box, but the HUD editor framed the whole of it and
 * measured every other element against it.  Here the pixel rectangle becomes
 * the panel: the left edge and the edge the panel keeps to do not move, so the
 * table is drawn where it was, and the editor frames what is on the screen.
 * The table is element 13 of the 23 per player at 0x749758, or 20 in its other
 * layout. */
void hudTablePanel(win32::WinApplication* app, x86::reg32 player, bool otherLayout)
{
    const x86::sreg32 width = x86::sreg32(app->getMemory<x86::reg32>(otherLayout ? 0x7925cc : 0x7925c8));
    const x86::sreg32 top = x86::sreg32(app->getMemory<x86::reg32>(0x724780 + player * 4));
    const x86::sreg32 bottom = x86::sreg32(app->getMemory<x86::reg32>(0x724788 + player * 4));
    if (width <= 0 || bottom <= top || player > 1)
        return;
    const x86::reg32 rect = 0x749758 + player * 23 * 16 + (otherLayout ? 20 : 13) * 16;
    const x86::sreg32 left = x86::sreg32(app->getMemory<x86::reg32>(rect));
    app->getMemory<x86::reg32>(rect + 4) = x86::reg32(top);
    app->getMemory<x86::reg32>(rect + 8) = x86::reg32(left + width);
    app->getMemory<x86::reg32>(rect + 12) = x86::reg32(bottom);
}

/* Buffer swaps so far, counted in onSwap: how old a measurement is. */
static x86::reg32 s_swaps = 0;

/* Where each HUD element really is on the screen, as the HUD editor draws it
 * (tools/apply_hud_editor.py, around the call sub_45bcb0 makes to sub_45ab30 for
 * every element, every frame).  An element's layout is a box, and what the game
 * draws in it is often far smaller -- a line of text at one side of it, a panel
 * at one corner -- yet the editor framed the box and measured every other element
 * against it, so an element blinked red over empty space.  What is drawn is
 * measured here instead, from every quad the element queues meanwhile
 * (hudQueueQuad): the game's 2D is queued, text glyph by glyph, and drawn
 * later in the frame, all of it together, so what reaches Glide during an
 * element's turn is somebody else's.  Kept with the element's rectangle at the
 * time, so the same measurement still holds once the element has moved: an
 * element draws the same thing wherever it stands.  An element that queues
 * nothing, or something far bigger than its box -- a strip across the whole
 * screen is not what the player means by the element -- keeps its box, as the
 * game had it. */
struct HudDrawn
{
    x86::reg32  swap = 0;       // s_swaps when measured; 0 is never
    x86::sreg32 x0, y0, x1, y1; // what was drawn, pixels
    x86::sreg32 left, top, right, bottom;  // the element's rectangle then
};
/* Per player, per layout -- the racer's and the cop's -- and per element.  The
 * editor names an element by its place in the pair of layouts, 0 to 45, which
 * is the layout and the element within it; the player it is editing for is what
 * its test is handed (hudLayoutsDrawn), and is kept here for the measuring,
 * which is told only the element.  Split screen edits one player's HUD at a
 * time, and a cop and a racer never share a screen, so one set per player is
 * enough -- but the racer's and the cop's own layouts are different HUDs, and
 * measurements of one said nothing about the other. */
static HudDrawn s_hudDrawn[2][2][23];
static x86::reg32 s_hudPlayer = 0;

static bool hudDrawnFresh(const HudDrawn& drawn)
{
    return drawn.swap && s_swaps - drawn.swap <= 2;
}

/* The quads queued while an element draws: none while nobody measures. */
static bool s_hudMeasuring = false;
static float s_hudX0, s_hudY0, s_hudX1, s_hudY1;

/* One quad into one of the game's 2D queues (tools/apply_hud_editor.py, at the
 * start of sub_49bd30): four vertex numbers into the queue's vertices, 32 bytes
 * each from list+0x10, x and y the first two floats. */
void hudQueueQuad(win32::WinApplication* app, x86::reg32 list, x86::reg32 a, x86::reg32 b, x86::reg32 c, x86::reg32 d)
{
    if (!s_hudMeasuring)
        return;
    for (x86::reg32 vertex : { a, b, c, d })
    {
        if (vertex >= 0x1000)
            continue;
        const float x = app->getMemory<float>(list + 0x10 + vertex * 32);
        const float y = app->getMemory<float>(list + 0x10 + vertex * 32 + 4);
        s_hudX0 = SDL_min(s_hudX0, x);
        s_hudY0 = SDL_min(s_hudY0, y);
        s_hudX1 = SDL_max(s_hudX1, x);
        s_hudY1 = SDL_max(s_hudY1, y);
    }
}

/* When the HUD editor last drew an element's frame: it draws all of them every
 * frame it is open, so a moment ago is one. */
static Uint64 s_hudEditorNs = 0;

/* Whether the HUD editor is on the screen.  The port's own elements are drawn
 * while it is, though the race stands with it, so that what the editor frames
 * and drags is what the player sees. */
bool hudEditorUp()
{
    return s_hudEditorNs && SDL_GetTicksNS() - s_hudEditorNs < 100 * SDL_NS_PER_MS;
}

/* Whether the game has an element of its own to draw in the editor: the bottle
 * of nitro is element 8, the replay bar's, and a race draws nothing there --
 * that is, the bar is not drawn in the editor either, which is where it would
 * only be in the way of the bottle standing in it. */
bool hudEditorDraws(win32::WinApplication* app, x86::reg32 object)
{
    return app->getMemory<x86::reg32>(object + 0x3c) % 23 != 8;
}

void hudEditorDraw(win32::WinApplication* app, x86::reg32 object, bool begin)
{
    s_hudEditorNs = SDL_GetTicksNS();
    if (begin)
    {
        s_hudMeasuring = true;
        s_hudX0 = s_hudY0 = 1e9f;
        s_hudX1 = s_hudY1 = -1e9f;
        return;
    }
    s_hudMeasuring = false;
    const x86::reg32 index = app->getMemory<x86::reg32>(object + 0x3c);
    if (index >= 46)
        return;
    HudDrawn& drawn = s_hudDrawn[s_hudPlayer][index / 23][index % 23];
    const x86::sreg32 left = x86::sreg16(app->getMemory<x86::reg16>(object + 6));
    const x86::sreg32 top = x86::sreg16(app->getMemory<x86::reg16>(object + 8));
    const x86::sreg32 right = x86::sreg32(app->getMemory<x86::reg32>(object + 0x60));
    const x86::sreg32 bottom = x86::sreg32(app->getMemory<x86::reg32>(object + 0x64));
    const int x0 = int(SDL_floor(s_hudX0)), y0 = int(SDL_floor(s_hudY0));
    const int x1 = int(SDL_ceil(s_hudX1)), y1 = int(SDL_ceil(s_hudY1));
    if (x1 <= x0 || y1 <= y0 || x1 - x0 > 2 * (right - left) + 64 || y1 - y0 > 2 * (bottom - top) + 64)
    {
        drawn.swap = 0;
        return;
    }
    /* Said once for each new shape, not for every step of a drag.  The
     * rectangle the game itself drew the element into is said with it: that is
     * what a line of text is centred between (sub_4897f0), and it is the
     * element's layout in pixels (sub_480910) as sub_4800a0 leaves it, not the
     * box the editor moves. */
    const x86::reg32 pixels = 0x749758 + s_hudPlayer * 23 * 16 + (index % 23) * 16;
    if (!drawn.swap || x0 - left != drawn.x0 - drawn.left || y0 - top != drawn.y0 - drawn.top
        || x1 - right != drawn.x1 - drawn.right || y1 - bottom != drawn.y1 - drawn.bottom)
        SDL_Log("[HUDEDIT] element %u drawn at %d,%d-%d,%d in its box %d,%d-%d,%d, the game's %d,%d-%d,%d",
                unsigned(index % 23), x0, y0, x1, y1, int(left), int(top), int(right), int(bottom),
                int(x86::sreg32(app->getMemory<x86::reg32>(pixels))),
                int(x86::sreg32(app->getMemory<x86::reg32>(pixels + 4))),
                int(x86::sreg32(app->getMemory<x86::reg32>(pixels + 8))),
                int(x86::sreg32(app->getMemory<x86::reg32>(pixels + 12))));
    drawn.swap = s_swaps ? s_swaps : 1;
    drawn.x0 = x0;
    drawn.y0 = y0;
    drawn.x1 = x1;
    drawn.y1 = y1;
    drawn.left = left;
    drawn.top = top;
    drawn.right = right;
    drawn.bottom = bottom;
}

/* Whether the HUD editor shows an element at all -- the game's answer (from
 * sub_47bc20, told the element), for the port's own: the bottle of nitro is
 * element 8, the replay bar's, and a race draws nothing there, so the game
 * would never frame it and it could not be moved.  Shown always, so that
 * HUD -> Positions has it among the elements as the map and the list have
 * theirs. */
x86::reg32 hudEditorShown(x86::reg32 shown, x86::reg32 element)
{
    return element == 8 ? 1 : shown;
}

/* How far an element's box reaches past what it draws, on one side -- 0 left,
 * 1 right, 2 top, 3 bottom -- from its last measurement: what the box may lose
 * off the edge of the screen while the drawing stays on it.  The HUD editor
 * keeps the box itself on the screen while an element is dragged
 * (tools/apply_hud_editor.py, sub_45a120's four clamps), so a line of text in
 * the middle of a box half the screen wide could never come near the edge.
 * Negative where the drawing spills out of the box: it stays on the screen
 * then.  0 for an element not measured, which leaves the game's own rule.
 *
 * What made this shake near the left edge was not the slack but what the game
 * did underneath it: it re-decided every frame whether an element's text was
 * centred in it or put against one of its edges, and near an edge a pixel of
 * movement flipped the answer.  It does not any more -- an element's text is
 * always centred in it (tools/apply_hud_editor.py) -- so what an element draws
 * stands in the same place in its box wherever the box goes, which is what
 * makes this measurement worth anything. */
x86::sreg32 hudDragSlack(win32::WinApplication* app, x86::reg32 object, x86::reg32 side)
{
    const x86::reg32 index = app->getMemory<x86::reg32>(object + 0x3c);
    if (index >= 46 || !hudDrawnFresh(s_hudDrawn[s_hudPlayer][index / 23][index % 23]))
        return 0;
    const HudDrawn& measured = s_hudDrawn[s_hudPlayer][index / 23][index % 23];
    switch (side)
    {
    case 0: return measured.x0 - measured.left;
    case 1: return measured.right - measured.x1;
    case 2: return measured.y0 - measured.top;
    default: return measured.bottom - measured.y1;
    }
}

/* Around the frame sub_45bcb0 draws about an element (sub_459440, from the
 * element's rectangle): for the length of the call the rectangle is what was
 * drawn, measured a moment before, then it is put back.  `drawn` before the
 * call, not after it. */
void hudEditorFrame(win32::WinApplication* app, x86::reg32 object, bool drawn)
{
    static x86::reg32 s_object = 0;
    static x86::reg16 s_left, s_top;
    static x86::reg32 s_right, s_bottom;
    if (!drawn)
    {
        if (s_object != object)
            return;
        app->getMemory<x86::reg16>(object + 6) = s_left;
        app->getMemory<x86::reg16>(object + 8) = s_top;
        app->getMemory<x86::reg32>(object + 0x60) = s_right;
        app->getMemory<x86::reg32>(object + 0x64) = s_bottom;
        s_object = 0;
        return;
    }
    const x86::reg32 index = app->getMemory<x86::reg32>(object + 0x3c);
    if (index >= 46 || !hudDrawnFresh(s_hudDrawn[s_hudPlayer][index / 23][index % 23]))
        return;
    const HudDrawn& measured = s_hudDrawn[s_hudPlayer][index / 23][index % 23];
    s_object = object;
    s_left = app->getMemory<x86::reg16>(object + 6);
    s_top = app->getMemory<x86::reg16>(object + 8);
    s_right = app->getMemory<x86::reg32>(object + 0x60);
    s_bottom = app->getMemory<x86::reg32>(object + 0x64);
    app->getMemory<x86::reg16>(object + 6) = x86::reg16(measured.x0);
    app->getMemory<x86::reg16>(object + 8) = x86::reg16(measured.y0);
    app->getMemory<x86::reg32>(object + 0x60) = x86::reg32(measured.x1);
    app->getMemory<x86::reg32>(object + 0x64) = x86::reg32(measured.y1);
}

/* What the HUD editor's test answered, in the log whenever the answer changes
 * ([HUDEDIT]): the element being moved and where to, as fractions of the screen,
 * and the element in its way.  The test hands that one back through the local
 * at [ebp-0x10] of sub_459db0, and only when it found one: an element off the
 * screen, or one refused for split screen's half, is said as such.  Read while
 * the layouts are still as the test saw them. */
static void traceHudLayoutTest(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 element, x86::reg32 rect,
                               x86::reg32 mode, x86::reg32 base)
{
    static int s_last = -2;
    static x86::reg32 s_lastElement = ~0u;
    const bool fits = cpu.eax != 0;
    const float y0 = app->getMemory<float>(rect), x0 = app->getMemory<float>(rect + 4);
    const float y1 = app->getMemory<float>(rect + 8), x1 = app->getMemory<float>(rect + 12);
    int blocker = -1;
    x86::reg32 variant = 0;
    if (!fits && y0 >= 0 && x0 >= 0 && y1 <= 1 && x1 <= 1)
    {
        /* One of the front end's items, 0xbc bytes each from 0x604ee0 (the
         * array sub_459670 searches), or the local was never written. */
        const x86::reg32 other = app->getMemory<x86::reg32>(cpu.ebp - 0x10);
        if (other >= 0x604ee0 && other < 0x604ee0 + 1024 * 0xbc && (other - 0x604ee0) % 0xbc == 0)
            blocker = int(app->getMemory<x86::reg32>(other + 0x3c) % 23);
    }
    const int answer = fits ? -2 : blocker;
    if (answer == s_last && element == s_lastElement)
        return;
    s_last = answer;
    s_lastElement = element;
    if (fits)
        SDL_Log("[HUDEDIT] element %u (mode %u) at top %.3f left %.3f bottom %.3f right %.3f: free",
                unsigned(element), unsigned(mode), y0, x0, y1, x1);
    else if (blocker < 0)
        SDL_Log("[HUDEDIT] element %u (mode %u) at top %.3f left %.3f bottom %.3f right %.3f: refused, no element in the way",
                unsigned(element), unsigned(mode), y0, x0, y1, x1);
    else
        for (variant = 0; variant < 2; ++variant)
        {
            /* Read into floats first: getMemory hands back an accessor, which
             * a variadic call would pass as it is rather than as its value. */
            const x86::reg32 in = base + variant * 0x1a4 + x86::reg32(blocker) * 16;
            const float top = app->getMemory<float>(in), left = app->getMemory<float>(in + 4);
            const float bottom = app->getMemory<float>(in + 8), right = app->getMemory<float>(in + 12);
            SDL_Log("[HUDEDIT] element %u (mode %u) at top %.3f left %.3f bottom %.3f right %.3f: element %d in the way,"
                    " layout %u top %.3f left %.3f bottom %.3f right %.3f (as tested)",
                    unsigned(element), unsigned(mode), y0, x0, y1, x1, blocker, unsigned(variant),
                    top, left, bottom, right);
        }
}

/* Around the HUD editor's test of whether an element may stand where it is
 * (sub_459670), which reads every other element's layout.  Before the test,
 * `drawn` sets the player's two layouts, 0x1a4 apart, as the test should see
 * them, and the call after it puts back exactly what was there -- the test calls
 * nothing that could come back here, so one copy is enough:
 *  - as drawn.  An element the editor measured a moment ago (hudEditorDraw)
 *    stands for what it drew, over the width and the height of the HUD,
 *    [0x7cdac8] and [0x7cdacc], the way the editor turns pixels into its
 *    fractions -- the element being moved too, at its rectangle now, moved as
 *    far as its drawing reached past it when measured, so the test's first
 *    check, that it is on the screen, asks it of what is drawn: the rest of the
 *    box may hang off the edge (hudDragSlack).  An element not measured falls
 *    back on its layout, the ones a wide screen draws narrowed or taller made
 *    so, and the standings table on its panel (hudTablePanel);
 *  - a little inside their frames.  The test counts any overlap at all, and the
 *    places it compares are fractions of the screen worked back from pixels, so
 *    a finger putting two frames edge to edge met them by a pixel or two and the
 *    element blinked red with nothing in its way.  Every other element is taken
 *    in by kSlack of the screen on each side, a quarter of its size at most, so
 *    two frames may touch, or overlap by that much.
 * Before the test cpu holds its arguments: the rectangle being tried in eax, the
 * player in edx, the element in ebx and the editor's mode in ecx; after it, its
 * answer in eax. */
void hudLayoutsDrawn(win32::WinApplication* app, x86::CPU& cpu, bool drawn)
{
    const x86::reg32 kElements = 23;
    const float kSlack = 0.01f;
    static float s_saved[2][kElements][4];
    static float s_savedTried[4];
    static bool s_triedMeasured = false;
    static x86::reg32 s_base = 0, s_element = 0, s_rect = 0, s_mode = 0;
    if (!drawn)
    {
        if (!s_base)
            return;
        traceHudLayoutTest(app, cpu, s_element, s_rect, s_mode, s_base);
        for (x86::reg32 layout = 0; layout < 2; ++layout)
            for (x86::reg32 element = 0; element < kElements; ++element)
                for (x86::reg32 edge = 0; edge < 4; ++edge)
                    app->getMemory<float>(s_base + layout * 0x1a4 + element * 16 + edge * 4) = s_saved[layout][element][edge];
        if (s_triedMeasured)
            for (x86::reg32 edge = 0; edge < 4; ++edge)
                app->getMemory<float>(s_rect + edge * 4) = s_savedTried[edge];
        s_triedMeasured = false;
        s_base = 0;
        return;
    }
    const x86::reg32 player = cpu.edx;
    s_element = cpu.ebx;
    s_rect = cpu.eax;
    s_mode = cpu.ecx;
    const x86::reg32 slot = player + (app->getMemory<x86::reg32>(0x6fd3b0) == 1 ? 1 : 0);
    s_base = 0x6fbc74 + slot * 0x348;
    const x86::reg32 hudWidth = app->getMemory<x86::reg32>(0x7cdac8);
    const x86::reg32 hudHeight = app->getMemory<x86::reg32>(0x7cdacc);
    const bool measurable = player < 2 && hudWidth && hudHeight;
    auto putFractions = [&](x86::reg32 at, x86::sreg32 left, x86::sreg32 top, x86::sreg32 right, x86::sreg32 bottom) {
        app->getMemory<float>(at) = float(top) / float(hudHeight);
        app->getMemory<float>(at + 4) = float(left) / float(hudWidth);
        app->getMemory<float>(at + 8) = float(bottom) / float(hudHeight);
        app->getMemory<float>(at + 12) = float(right) / float(hudWidth);
    };

    s_hudPlayer = player < 2 ? player : 0;
    /* Which of the player's two layouts is being edited -- the racer's or the
     * cop's.  The test is handed the element's place within one of them, 0 to
     * 22, while the item it belongs to names both: its index runs 0 to 45, the
     * racer's elements and then the cop's, and the rectangle being tried is
     * that item's own (object + 0x40).  An element measured in one layout says
     * nothing about the other: they are different HUDs. */
    const x86::reg32 named = app->getMemory<x86::reg32>(s_rect - 0x40 + 0x3c);
    const x86::reg32 variant = named < 46 ? named / 23 : 0;
    if (measurable && s_element < kElements && hudDrawnFresh(s_hudDrawn[player][variant][s_element]))
    {
        for (x86::reg32 edge = 0; edge < 4; ++edge)
            s_savedTried[edge] = app->getMemory<float>(s_rect + edge * 4);
        const HudDrawn& measured = s_hudDrawn[player][variant][s_element];
        const x86::reg32 object = s_rect - 0x40;
        const x86::sreg32 left = x86::sreg16(app->getMemory<x86::reg16>(object + 6));
        const x86::sreg32 top = x86::sreg16(app->getMemory<x86::reg16>(object + 8));
        const x86::sreg32 right = x86::sreg32(app->getMemory<x86::reg32>(object + 0x60));
        const x86::sreg32 bottom = x86::sreg32(app->getMemory<x86::reg32>(object + 0x64));
        putFractions(s_rect, left + measured.x0 - measured.left, top + measured.y0 - measured.top,
                     right + measured.x1 - measured.right, bottom + measured.y1 - measured.bottom);
        s_triedMeasured = true;
    }

    for (x86::reg32 layout = 0; layout < 2; ++layout)
        for (x86::reg32 element = 0; element < kElements; ++element)
        {
            const x86::reg32 rect = s_base + layout * 0x1a4 + element * 16;
            for (x86::reg32 edge = 0; edge < 4; ++edge)
                s_saved[layout][element][edge] = app->getMemory<float>(rect + edge * 4);
            if (measurable && !(layout == variant && element == s_element)
                && hudDrawnFresh(s_hudDrawn[player][layout][element]))
            {
                const HudDrawn& measured = s_hudDrawn[player][layout][element];
                putFractions(rect, measured.x0, measured.y0, measured.x1, measured.y1);
            }
            else if (element == (layout ? 20u : 13u) && measurable)
            {
                const x86::reg32 panel = 0x749758 + player * 23 * 16 + element * 16;
                const x86::sreg32 panelLeft = x86::sreg32(app->getMemory<x86::reg32>(panel));
                const x86::sreg32 panelTop = x86::sreg32(app->getMemory<x86::reg32>(panel + 4));
                const x86::sreg32 panelRight = x86::sreg32(app->getMemory<x86::reg32>(panel + 8));
                const x86::sreg32 panelBottom = x86::sreg32(app->getMemory<x86::reg32>(panel + 12));
                if (panelRight > panelLeft && panelBottom > panelTop)
                    putFractions(rect, panelLeft, panelTop, panelRight, panelBottom);
            }
            else
            {
                bool across;
                double scale;
                if (widescreenHudScale(app, element, across, scale))
                    scaleHudLayout(app, rect, across, scale);
            }
            const float top = app->getMemory<float>(rect), left = app->getMemory<float>(rect + 4);
            const float bottom = app->getMemory<float>(rect + 8), right = app->getMemory<float>(rect + 12);
            const float down = SDL_min(kSlack, (bottom - top) / 4), in = SDL_min(kSlack, (right - left) / 4);
            if (down > 0)
            {
                app->getMemory<float>(rect) = top + down;
                app->getMemory<float>(rect + 8) = bottom - down;
            }
            if (in > 0)
            {
                app->getMemory<float>(rect + 4) = left + in;
                app->getMemory<float>(rect + 12) = right - in;
            }
        }
}

/* A race's music, played from the track's own file rather than from a copy of
 * it (tools/apply_music_stream.py).  The game copied the whole track -- 7 to 14
 * MB -- into a file of its own at every race start and streamed from that; on a
 * phone that is megabytes written to flash and seconds of loading for nothing.
 *
 * The name is the game's own.  sub_4107c0 spells the track out to open its index
 * file -- the audio directory, the track, rock or tech, and ".map" or ".lin" --
 * and then spells the copy's name over it for the stream.  The first is kept
 * here as the game opens it, and put back in place of the second with ".mus"
 * for its extension: the track beside its index.  It goes into the game's own
 * buffer, which held that very name a moment ago and so has the room for it.
 *
 * Anything unexpected -- no name kept, or one with no extension to replace --
 * leaves the game's own name alone, and the stream finds no file where the copy
 * used to be: a race without music rather than a race with the wrong one. */
static char s_musicIndex[256];
void nowPlayingStream(const char* path);              // native_now_playing.cpp
void nowPlayingTick(win32::WinApplication* app);      // and the panel that shows it
const char* nowPlayingOverride();                     // and the next song, while it starts
void nowPlayingSwap(win32::WinApplication* app, x86::CPU& cpu);
void slipstreamTick(win32::WinApplication* app);      // native_slipstream.cpp, the slipstream's icon
void standingsTick(win32::WinApplication* app);       // native_standings.cpp, the opponents' list
void nitroGaugeTick(win32::WinApplication* app);      // native_nitro_gauge.cpp, the bottle of nitro
void empGaugeTick(win32::WinApplication* app);        // native_emp_gauge.cpp, the EMP's charger and flash
void backupGaugeTick(win32::WinApplication* app);     // native_backup_gauge.cpp, the player-cop's backup units
void fpsMeterTick(win32::WinApplication* app);        // native_fps_meter.cpp, NFS_FPS_METER
float nitroBurning();                                 // native_nitro.cpp, how hard it burns, 0 to 1
unsigned nitroIgnitions();                            // and how many times it has lit

void musicIndexOpened(win32::WinApplication* app, x86::reg32 path)
{
    s_musicIndex[0] = '\0';
    for (size_t i = 0; i + 1 < sizeof(s_musicIndex); ++i)
    {
        const char letter = char(app->getMemory<x86::reg8>(path + x86::reg32(i)));
        s_musicIndex[i] = letter;
        s_musicIndex[i + 1] = '\0';
        if (!letter)
        {
            /* The next song asked for (native_now_playing.cpp): its name for
             * the track's, between the folder and the extension, in the
             * game's buffer too -- 0x100 bytes, a name the same length. */
            const char* other = nowPlayingOverride();
            char* slash = SDL_strrchr(s_musicIndex, '\\');
            char* stem = slash ? slash + 1 : s_musicIndex;
            char* dot = SDL_strrchr(stem, '.');
            if (other && dot && size_t(dot - stem) == SDL_strlen(other))
            {
                SDL_memcpy(stem, other, SDL_strlen(other));
                for (size_t k = 0; s_musicIndex[k]; ++k)
                    app->getMemory<x86::reg8>(path + x86::reg32(k)) = x86::reg8(s_musicIndex[k]);
            }
            return;
        }
    }
    /* Longer than any name of the game's: keep none rather than half of one. */
    s_musicIndex[0] = '\0';
}

void musicStreamFile(win32::WinApplication* app, x86::reg32 path)
{
    const size_t length = SDL_strlen(s_musicIndex);
    if (length < 5 || s_musicIndex[length - 4] != '.')
        return;
    SDL_memcpy(s_musicIndex + length - 4, ".mus", 5);
    for (size_t i = 0; i <= length; ++i)
        app->getMemory<x86::reg8>(path + x86::reg32(i)) = x86::reg8(s_musicIndex[i]);
    SDL_Log("[MUSIC] streaming %s", s_musicIndex);
    nowPlayingStream(s_musicIndex);
}

/* A new player's settings (tools/apply_first_settings.py).  With no settings
 * file of its own -- data copied straight off the disc has none, the game makes
 * it the first time it runs -- or none it would take, the game starts its
 * settings over (sub_472980, sub_4723f0), and the first time the front end
 * comes up it chooses what suits the machine (sub_472d10, View Distance among
 * it).  Right after that the port's go over them: on Android NFS3Activity's
 * onFirstSettings lays them on the block the game keeps, 0x20f0 bytes at
 * 0x6fbb40 that are the file word for word, as an import writes them into a
 * settings file that came with the data; on a desktop this function writes
 * the two fields itself.  Returns whether anything changed, for the caller to
 * have the game take up the new bindings and save the file. */
bool firstSettings(win32::WinApplication* app)
{
    /* The settings block the game loads and saves. */
    constexpr x86::reg32 kSettings = 0x6fbb40;

    bool laid = false;
#ifdef __ANDROID__
    const jsize kSize = 0x20f0;
    JNIEnv* env = static_cast<JNIEnv*>(SDL_GetAndroidJNIEnv());
    jobject activity = env ? static_cast<jobject>(SDL_GetAndroidActivity()) : nullptr;
    if (activity)
    {
        jclass cls = env->GetObjectClass(activity);
        jmethodID method = env->GetMethodID(cls, "onFirstSettings", "([B)Z");
        jbyteArray config = method ? env->NewByteArray(kSize) : nullptr;
        if (config)
        {
            void* block = &app->getMemory<void>(kSettings);
            env->SetByteArrayRegion(config, 0, kSize, static_cast<const jbyte*>(block));
            laid = env->CallBooleanMethod(activity, method, config) == JNI_TRUE && !env->ExceptionCheck();
            if (laid)
                env->GetByteArrayRegion(config, 0, kSize, static_cast<jbyte*>(block));
            env->DeleteLocalRef(config);
        }
        if (env->ExceptionCheck())
        {
            env->ExceptionClear();
            laid = false;
        }
        env->DeleteLocalRef(cls);
        env->DeleteLocalRef(activity);
    }
#else
    /* The two fields a new desktop game gets, at the offsets ControlProfile.java
     * uses: Screen Size, kept as a width, and View Distance, Full to Close as
     * 0 to 3.
     *
     * Dynamic Fullscreen, which is the window's own size: a race fills the
     * window at whatever size it was opened or resized to.  View Distance at
     * Full: a desktop has the memory and the pixels for the whole track.
     *
     * The HUD is left as the game arranged it.  The phone's corner layout
     * (ControlProfile.java's hudDefaults) is laid out for a small touch
     * screen; a monitor shows the game's own 640x480 arrangement, scaled. */
    constexpr x86::reg32 kScreenWidth = kSettings + 0xD8;
    constexpr x86::reg32 kViewDistance = kSettings + 0xE8;
    app->getMemory<x86::reg32>(kScreenWidth) = nfs3hp::kDynamicFullscreenWidth;
    app->getMemory<x86::reg32>(kViewDistance) = 0;
    laid = true;
#endif
#ifdef __ANDROID__
    SDL_Log("[SETTINGS] a new player's settings: %s", laid ? "the phone's, over the game's" : "the game's own");
#else
    SDL_Log("[SETTINGS] a new player's settings: %s",
            laid ? "Dynamic Fullscreen and View Distance Full, over the game's" : "the game's own");
#endif
    return laid;
}

// The most of Render_GetTm's buffer a view pass used since the last call
// (native_vertices.cpp, at sub_4bbd70).
x86::reg32 takeArenaPeak();
}

namespace nfs3hp { void windSpeed(float speed); }   // native_mixer.cpp
namespace nfs3hp { void nitroSound(float burning, unsigned ignitions); }   // native_mixer.cpp
namespace nfs3hp { void lakeGrade(float& red, float& green, float& blue, float& saturation, float& contrast); }   // native_ground.cpp
namespace nfs3hp { void lightningTick(win32::WinApplication* app, bool stormy); }   // native_lightning.cpp

namespace
{
/* NFS_CAR_DETAIL_TRACE: once a second while a race is drawn, what car detail
 * the game settled on, read back from its own state after each swap.
 *  - The level every car was last drawn at (car+0x8b4, -1 when it was not
 *    drawn) and what that costs against the budget in sub_4bbad0: 4 minus the
 *    level per car, capped per Car Detail setting by the table at 0x4b7a50.
 *  - The transform buffer behind Render_GetTm (sub_4bbde0), a bump allocator:
 *    base 0x55fe34, cursor 0x55fe38, limit 0x7a3d04.  It starts over for every
 *    3D pass and does not take a failed allocation back, so a cursor past the
 *    limit at swap time means the last pass ran out and left something undrawn.
 *  - The texture atlas's free space.
 * Levels and the buffer describe the frame's last 3D pass, which with the
 * rear-view mirror on need not be the main view. */
struct CarDetailTrace
{
    Uint64 lastLog = 0;
    x86::reg32 peakBuffer = 0;
    x86::reg32 overflowFrames = 0;
    x86::reg32 frames = 0;
};
CarDetailTrace s_carDetailTrace;

void traceCarDetail(win32::WinApplication* app)
{
    CarDetailTrace& trace = s_carDetailTrace;
    const x86::reg32 limit = app->getMemory<x86::reg32>(0x7a3d04);
    const x86::reg32 base = app->getMemory<x86::reg32>(0x55fe34);
    const x86::reg32 cursor = app->getMemory<x86::reg32>(0x55fe38);
    if (base && cursor >= base)
    {
        trace.peakBuffer = SDL_max(trace.peakBuffer, cursor - base);
        if (cursor - base > limit)
            ++trace.overflowFrames;
    }
    ++trace.frames;
    const Uint64 now = SDL_GetTicks();
    if (now - trace.lastLog < 1000)
        return;
    trace.lastLog = now;

    const x86::reg32 count = app->getMemory<x86::reg32>(0x5efd9c);
    int levels[4] = {};
    int hidden = 0;
    int points = 0;
    for (x86::reg32 i = 0; i < count && i < 64; ++i)
    {
        const x86::reg32 car = app->getMemory<x86::reg32>(0x5efac8 + i * 4);
        const x86::sreg32 level = car ? x86::sreg32(app->getMemory<x86::reg32>(car + 0x8b4)) : -1;
        if (level < 0 || level > 3)
        {
            ++hidden;
            continue;
        }
        ++levels[level];
        points += 4 - level;
    }
    const x86::reg32 detail = app->getMemory<x86::reg32>(0x6fbc1c);
    const x86::sreg32 budget = detail < 3 ? x86::sreg32(app->getMemory<x86::reg32>(0x4b7a50 + detail * 4)) : 0;
    x86::reg32 freeTexels = 0, freeTiles = 0, totalTexels = 0;
    win32::glide2x::atlasFreeSpace(freeTexels, freeTiles, totalTexels);
    SDL_Log("[CARDETAIL] detail=%u cars=%u L0=%d L1=%d L2=%d L3=%d hidden=%d points=%d budget=%d"
            " buffer peak=%u/%u overflow=%u/%u frames atlas=%u free=%u%% tiles256=%u",
            unsigned(detail), unsigned(count), levels[0], levels[1], levels[2], levels[3], hidden,
            points, int(budget), unsigned(trace.peakBuffer), unsigned(limit),
            unsigned(trace.overflowFrames), unsigned(trace.frames), unsigned(SDL_sqrt(double(totalTexels))),
            totalTexels ? unsigned(100ull * freeTexels / totalTexels) : 0u, unsigned(freeTiles));
    trace.peakBuffer = 0;
    trace.overflowFrames = 0;
    trace.frames = 0;
}

/* How hard player one's car corners, for the phone's own vibration, about every
 * 40 ms while a race is drawn.  It is the load the game's Body Roll force
 * feedback is made of (sub_4716e0): [car+0x924] against the scale at 0x5efde4,
 * full where the game clamps that effect.  Read from the car rather than taken
 * from the effect, which the game only computes while its Body Roll slider is
 * above zero -- a pad's setting the phone should not depend on.  The car is the
 * one force feedback follows (0x678b54); while its flag at +0x164 is set or
 * +0x15c is negative the game stops its effects, and there is no cornering to
 * feel either. */
void phoneTick(win32::WinApplication* app)
{
    static Uint64 last = 0;
    const Uint64 now = SDL_GetTicks();
    if (now - last < 40)
        return;
    last = now;
    float turn = 0;
    const x86::reg32 car = app->getMemory<x86::reg32>(0x678b54);
    const float scale = app->getMemory<float>(0x5efde4);
    if (car && scale > 0 && app->getMemory<x86::reg16>(car + 0x164) == 0
        && app->getMemory<float>(car + 0x15c) >= 0)
        turn = SDL_min(1.0f, SDL_fabsf(app->getMemory<float>(car + 0x924)) / scale);
    win32::Gamepad::phoneTick(turn);
}

/* The on-screen steering buttons steer the way the game steers for a key.  A
 * car takes the steering it is given as it is while its player's steering is
 * analog, and turns towards it -- to full lock at the car's rate at
 * [params+0x240], back to the centre at +0x244 -- while that player's record
 * says it is digital: [[car+0x220]+0x24], checked at 0x4aa26b, one of the
 * records at 0x6fd52c, 0x6c each.  The game fills that flag at the start of a
 * race from the kind of binding steering has (sub_43c040, then 0x49adba); the
 * control profile binds it to the first slot's axis, so it starts analog.
 * While the buttons are what steers player one it is raised, and the pad's
 * stick lowers it again.  Player one's car is the one force feedback follows
 * (0x678b54, as in phoneTick). */
void steeringTick(win32::WinApplication* app)
{
    static int s_last = -1;
    static x86::reg32 s_raced = 0;
    /* Nothing to do where the on-screen controls are bound as the keyboard they
     * are (NFS_TOUCH_DRIVE): the game sees keys steering the car and raises the
     * flag itself, at the start of the race, where a replay raises it again. */
    static const bool s_keys = []() {
        const char* how = SDL_getenv("NFS_TOUCH_DRIVE");
        return how && SDL_strcmp(how, "keys") == 0;
    }();
    if (s_keys)
        return;
    if (!nfs3hp::raceIsRunning())
    {
        s_last = -1;
        return;
    }
    /* Nor in a race against another machine ([0x6fd3b0] 2 modem, 3 serial, 4
     * network): every machine drives every car from the players' inputs alone,
     * and each learned this flag from the others as the race began (message 9,
     * sub_43da60), so a flag changed here and nowhere else drives this car
     * differently on this machine than on the rest. */
    if (app->getMemory<x86::reg32>(0x6fd3b0) >= 2)
        return;
    const x86::reg32 car = app->getMemory<x86::reg32>(0x678b54);
    if (!car)
        return;
    const x86::reg32 record = app->getMemory<x86::reg32>(car + 0x220);
    if (record < 0x6fd52c || record >= 0x6fd52c + 16 * 0x6c || (record - 0x6fd52c) % 0x6c)
        return;
    /* A replay is the race driven again from what the game recorded of it, so
     * the car is steered the way it was steered then: the flag keeps the value
     * the race left it at rather than following a screen nobody is touching.
     * ([0x6fd3a0] is 2 while a replay runs, as sub_4bcb00 sets it.) */
    const bool replay = app->getMemory<x86::reg32>(0x6fd3a0) == 2;
    const x86::reg32 digital = replay ? s_raced : x86::reg32(win32::Gamepad::touchSteering() ? 1 : 0);
    if (!replay)
        s_raced = digital;
    if (app->getMemory<x86::reg32>(record + 0x24) != digital)
        app->getMemory<x86::reg32>(record + 0x24) = digital;
    if (s_last != int(digital))
    {
        SDL_Log("[STEERING] player %u: %s%s", unsigned((record - 0x6fd52c) / 0x6c),
                digital ? "the game's keyboard steering (touch buttons)" : "analog (pad)",
                replay ? ", as the replay was recorded" : "");
        s_last = int(digital);
    }
}

bool s_traceCarDetail = false;
bool s_tracePointer = false;
bool s_traceTicks = false;
bool s_traceInput = false;

/* NFS_INPUT_TRACE: what player one's car is being driven with and where it has
 * got to, once every eight ticks of the game's clock -- the same eight a replay
 * is recorded by.  A replay is the race run again from what was recorded of it,
 * so a race and its replay should read the same here: the same numbers in the
 * player's record at the same tick, and the car in the same place.  Where the
 * two part company is what makes a replay a different drive, and which of the
 * two columns parts company first says whether it is the input that differs or
 * what the game does with it.  The record is the one at [car+0x220], six of its
 * words from +0x1c: the gearbox, the steering as given, the flag that says
 * whether the car turns towards it, the pedals.  The place is the car's own
 * (+0x98), which is what the ghost recorder writes down too. */
void traceInput(win32::WinApplication* app)
{
    static x86::reg32 s_step = ~x86::reg32(0);
    if (!nfs3hp::raceIsRunning())
    {
        s_step = ~x86::reg32(0);
        return;
    }
    const x86::reg32 step = app->getMemory<x86::reg32>(0x7d3684) >> 3;
    if (step == s_step)
        return;
    s_step = step;
    const x86::reg32 car = app->getMemory<x86::reg32>(0x678b54);
    if (!car)
        return;
    const x86::reg32 record = app->getMemory<x86::reg32>(car + 0x220);
    if (record < 0x6fd52c || record >= 0x6fd52c + 16 * 0x6c || (record - 0x6fd52c) % 0x6c)
        return;
    SDL_Log("[INPUT] step %u mode %u rec %08x %08x %08x %08x %08x %08x at %.1f %.1f %.1f",
            unsigned(step), unsigned(app->getMemory<x86::reg32>(0x6fd3a0)),
            unsigned(app->getMemory<x86::reg32>(record + 0x1c)),
            unsigned(app->getMemory<x86::reg32>(record + 0x20)),
            unsigned(app->getMemory<x86::reg32>(record + 0x24)),
            unsigned(app->getMemory<x86::reg32>(record + 0x28)),
            unsigned(app->getMemory<x86::reg32>(record + 0x2c)),
            unsigned(app->getMemory<x86::reg32>(record + 0x30)),
            double(app->getMemory<float>(car + 0x98)), double(app->getMemory<float>(car + 0x9c)),
            double(app->getMemory<float>(car + 0xa0)));
}

/* NFS_TICK_TRACE: once a second, the game's own clock against real time and
 * against the frames drawn.  [0x7d3684] is that clock -- zeroed as a race is
 * set up (sub_4c4740) and read all over the game, the replay's recorder among
 * them: sub_477c20 keeps one sample of a car for every eight of these, so how
 * fast this counts is how finely a replay remembers a drive, and how fast a
 * replay plays back.  What the trace says is ticks in the second, frames in the
 * second, and the two divided: if the clock counts frames rather than time,
 * that quotient sits at 1 and everything timed by it follows the frame rate. */
/* [VIEW], every two seconds of a race: what drawing further than View
 * Distance's 500 would meet (2026-09-26).
 *   far      the far distance of a single view and of split screen's halves
 *            ([0x5dd108], [0x5dd15c], 16.16)
 *   fog      where the track's vertex fog starts and ends ([0x552e04],
 *            [0x552e08]): past its end the track is the fog's colour alone
 *   buffer   the most of Render_GetTm's buffer one view pass took, against its
 *            size ([0x7a3d04]): past it the rest of the pass is not drawn
 * and once a race, how far the track's own lists of what each block can see
 * reach (block records of 0x5c0 bytes at 0x571370, the centre at +0x78, the
 * list at +0xb4, four bytes an entry, -1 ending it; [0x5dd83c] the last block):
 * a block no list names is never drawn, however far the view reaches. */
bool playerDriving(win32::WinApplication* app);

/* Blocks the track keeps at less detail than their distance asks
 * (NFS_BLOCK_DETAIL).
 *
 * The track is drawn from the list of the block the camera is in (sub_41cdc0,
 * the block record's +0xb4: entries of a 16-bit block and a 16-bit level, -1
 * ending it).  A level of -1 leaves it to the distance (sub_41aa60: 2, all of
 * it, nearer than the view's first middle distance [view+0x40]; 1 nearer than
 * the second, [+0x44]; 0 beyond), and at View Distance Full both middle
 * distances are the far one (tools/apply_track_detail.py), so everything is
 * drawn whole.  But a few entries name a level of their own: on the nine
 * tracks some 100 of them 0 or 1, and those blocks were drawn at their least
 * detail from where those lists are used, whatever the distance -- coarse,
 * pale terrain beside whole terrain as far away.  So once a race every entry at
 * 0 or 1 is left to the distance, as the rest are; 2 is already all of it and
 * stays.  Below Full the distances still decide, as they do for every other
 * block. */
namespace blockdetail
{
constexpr x86::reg32 kBlocks = 0x571370, kBlockSize = 0x5c0;
constexpr x86::reg32 kList = 0xb4;            // entries of 4 bytes: the block (s16), its level (s16)
constexpr x86::reg32 kListMost = 300;
constexpr x86::reg32 kLastBlock = 0x5dd83c;
constexpr x86::sreg32 kBlocksMost = 2000;
constexpr x86::sreg16 kByDistance = -1;
constexpr x86::sreg16 kWhole = 2;              // the level of all the detail
}  // namespace blockdetail

static bool blockDetailOn()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_BLOCK_DETAIL");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

static void blockDetailTick(win32::WinApplication* app)
{
    using namespace blockdetail;
    static bool done = false;
    if (!nfs3hp::raceIsRunning())
    {
        done = false;
        return;
    }
    if (done || !blockDetailOn())
        return;
    done = true;
    const x86::sreg32 last = x86::sreg32(app->getMemory<x86::reg32>(kLastBlock));
    if (last < 0 || last >= kBlocksMost)
        return;
    unsigned raised = 0;
    for (x86::sreg32 block = 0; block <= last; ++block)
    {
        const x86::reg32 list = kBlocks + x86::reg32(block) * kBlockSize + kList;
        for (x86::reg32 i = 0; i < kListMost; ++i)
        {
            const x86::sreg32 other = x86::sreg16(app->getMemory<x86::reg16>(list + i * 4));
            if (other < 0 || other > last)
                break;
            const x86::sreg16 level = x86::sreg16(app->getMemory<x86::reg16>(list + i * 4 + 2));
            if (level >= 0 && level < kWhole)
            {
                app->getMemory<x86::reg16>(list + i * 4 + 2) = x86::reg16(kByDistance);
                ++raised;
            }
        }
    }
    if (raised || SDL_getenv("NFS_VIEW_TRACE"))
        SDL_Log("[VIEW] %u of the blocks' lists' entries held at less detail now left to the distance", raised);
}

void viewTick(win32::WinApplication* app)
{
    blockDetailTick(app);
    static bool reachLogged = false;
    static Uint64 last = 0;
    if (!nfs3hp::raceIsRunning())
    {
        reachLogged = false;
        return;
    }
    if (!reachLogged && playerDriving(app))
    {
        reachLogged = true;
        const x86::sreg32 lastBlock = x86::sreg32(app->getMemory<x86::reg32>(0x5dd83c));
        std::vector<float> reach;
        unsigned longest = 0;
        for (x86::sreg32 block = 0; block <= lastBlock && block < 2000; ++block)
        {
            const x86::reg32 record = 0x571370 + x86::reg32(block) * 0x5c0;
            const float x = app->getMemory<float>(record + 0x78);
            const float z = app->getMemory<float>(record + 0x80);
            float farthest = 0.0f;
            unsigned listed = 0;
            for (; listed < 300; ++listed)
            {
                const x86::sreg32 other = x86::sreg16(app->getMemory<x86::reg16>(record + 0xb4 + listed * 4));
                if (other < 0 || other > lastBlock)
                    break;
                const x86::reg32 at = 0x571370 + x86::reg32(other) * 0x5c0;
                const float dx = app->getMemory<float>(at + 0x78) - x;
                const float dz = app->getMemory<float>(at + 0x80) - z;
                farthest = std::max(farthest, std::sqrt(dx * dx + dz * dz));
            }
            longest = std::max(longest, listed);
            reach.push_back(farthest);
        }
        if (!reach.empty())
        {
            std::sort(reach.begin(), reach.end());
            const std::size_t n = reach.size();
            unsigned under = 0;
            for (float r : reach)
                under += r < 500.0f;
            SDL_Log("[VIEW] %u blocks; what a block's list reaches: least %.0f, a tenth under %.0f, median %.0f, "
                    "most %.0f; %u blocks reach less than 500; longest list %u",
                    unsigned(n), double(reach.front()), double(reach[n / 10]), double(reach[n / 2]),
                    double(reach.back()), under, longest);
        }
    }
    const Uint64 now = SDL_GetTicks();
    if (now - last < 2000)
        return;
    last = now;
    const x86::reg32 peak = nfs3hp::takeArenaPeak();
    SDL_Log("[VIEW] far %.0f, split %.0f; fog %.0f to %.0f; buffer %u of %u KB",
            double(x86::sreg32(app->getMemory<x86::reg32>(0x5dd108))) / 65536.0,
            double(x86::sreg32(app->getMemory<x86::reg32>(0x5dd15c))) / 65536.0,
            double(app->getMemory<float>(0x552e04)), double(app->getMemory<float>(0x552e08)),
            unsigned(peak >> 10), unsigned(app->getMemory<x86::reg32>(0x7a3d04) >> 10));
}

bool s_traceCars = false;

/* NFS_CAR_TRACE: once a second of a race, every car the game keeps, appended to
 * cars.bin in the app's external files, to find the fields that say where each
 * car is and what its driver is doing.  sub_42c700 clears both arrays as a race
 * is set up: 16 cars of 0x9ac bytes at 0x5e1120, and 16 records of 0x4ac bytes
 * at 0x5eabe0 beside them.  Each record: "SCAR", the race clock, the number of
 * cars in the race [0x6fd510], 0, then the two arrays. */
void traceCars(win32::WinApplication* app, x86::reg32 clock)
{
    static SDL_IOStream* s_file = nullptr;
    static bool s_failed = false;
    if (!s_file)
    {
#ifdef __ANDROID__
        const char* root = SDL_GetAndroidExternalStoragePath();
#else
        const char* root = ".";
#endif
        if (s_failed || !root)
            return;
        const std::string path = std::string(root) + "/cars.bin";
        s_file = SDL_IOFromFile(path.c_str(), "wb");
        if (!s_file)
        {
            s_failed = true;
            SDL_Log("[CARS] cannot write %s", path.c_str());
            return;
        }
        SDL_Log("[CARS] writing %s", path.c_str());
    }
    const x86::reg32 header[4] = { 0x52414353, clock, app->getMemory<x86::reg32>(0x6fd510), 0 };
    SDL_WriteIO(s_file, header, sizeof header);
    SDL_WriteIO(s_file, &app->getMemory<x86::reg8>(0x5e1120), 0x9ac0);
    SDL_WriteIO(s_file, &app->getMemory<x86::reg8>(0x5eabe0), 0x4ac0);
    static x86::reg32 s_flushed = 0;
    if (clock / 64 != s_flushed)
    {
        s_flushed = clock / 64;
        SDL_FlushIO(s_file);
    }
}

/* NFS_CAR_TRACE, closer: every frame from 26 to 38 s of the race clock (64
 * ticks a second), where on Aquatica the opponents pile up at the tunnel. */
void traceCarsCloser(win32::WinApplication* app)
{
    const x86::reg32 clock = app->getMemory<x86::reg32>(0x7d3684);
    static x86::reg32 s_last = 0;
    if (clock < 26 * 64 || clock > 38 * 64 || clock == s_last)
        return;
    s_last = clock;
    traceCars(app, clock);
}

struct TickTrace
{
    x86::reg32 clock = 0;
    x86::reg32 swaps = 0;
    Uint64     at = 0;
    // The GPU, looked at every frame: load in percent times clock in MHz.
    double     gpuLoad = 0;
    double     gpuClock = 0;
    double     gpuBusy = 0;
    unsigned   gpuLooks = 0;
    bool       gpuHidden = false;
    /* How many of the game's ticks each frame took, 0 to 4 and more: the
     * race's clock follows a timer the game re-arms itself, and a late timer
     * shows up here as frames that run several ticks at once. */
    x86::reg32 frameClock = 0;
    unsigned   ticksAFrame[5] = {};
};
TickTrace s_ticks;

/* A number the kernel shows in a file of its own, such as "  85%"; -1 where
 * there is no such file or an app may not read it. */
int readKernelNumber(const char* path)
{
#ifdef __ANDROID__
    const int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return -1;
    char text[32];
    const ssize_t length = read(fd, text, sizeof text - 1);
    close(fd);
    if (length <= 0)
        return -1;
    text[length] = 0;
    return int(SDL_strtol(text, nullptr, 10));
#else
    (void)path;
    return -1;
#endif
}

/* How busy the GPU is and how fast the governor runs it, as Samsung's kernels
 * show them to any app (/sys/kernel/gpu); the clock is in kHz there. */
void lookAtGpu()
{
    if (s_ticks.gpuHidden)
        return;
    const int load = readKernelNumber("/sys/kernel/gpu/gpu_busy");
    const int clock = readKernelNumber("/sys/kernel/gpu/gpu_clock");
    if (load < 0 || clock < 0)
    {
        s_ticks.gpuHidden = true;
        return;
    }
    const double megahertz = clock >= 10000 ? clock / 1000.0 : double(clock);
    s_ticks.gpuLoad += load;
    s_ticks.gpuClock += megahertz;
    s_ticks.gpuBusy += load / 100.0 * megahertz;
    ++s_ticks.gpuLooks;
}

void traceTicks(win32::WinApplication* app)
{
    const Uint64 now = SDL_GetTicks();
    const x86::reg32 clock = app->getMemory<x86::reg32>(0x7d3684);
    lookAtGpu();
    if (s_traceCars)
        traceCarsCloser(app);
    if (clock >= s_ticks.frameClock)
        ++s_ticks.ticksAFrame[SDL_min(clock - s_ticks.frameClock, x86::reg32(4))];
    s_ticks.frameClock = clock;
    if (!s_ticks.at || clock < s_ticks.clock)
    {
        s_ticks.clock = clock;
        s_ticks.swaps = nfs3hp::s_swaps;
        s_ticks.at = now;
        s_ticks.gpuLoad = s_ticks.gpuClock = s_ticks.gpuBusy = 0;
        s_ticks.gpuLooks = 0;
        return;
    }
    const Uint64 span = now - s_ticks.at;
    if (span < 1000)
        return;
    const x86::reg32 ticks = clock - s_ticks.clock;
    const x86::reg32 frames = nfs3hp::s_swaps - s_ticks.swaps;
    const win32::GlideCounters glide = win32::GlideRenderer::takeCounters();
    SDL_Log("[TICKS] %u in %llu ms (%.1f/s), %u frames (%.1f/s), %.2f ticks a frame, clock %u, mode %u; "
            "%u triangles a frame, %u fogged, %u fog tables, %u batches (%u empty), %u cut",
            unsigned(ticks), (unsigned long long)span, double(ticks) * 1000.0 / double(span),
            unsigned(frames), double(frames) * 1000.0 / double(span),
            frames ? double(ticks) / double(frames) : 0.0, unsigned(clock),
            unsigned(app->getMemory<x86::reg32>(0x6fd3a0)),
            frames ? glide.triangles / unsigned(frames) : 0u, frames ? glide.fogged / unsigned(frames) : 0u,
            glide.fogTables, frames ? glide.drawCalls / unsigned(frames) : 0u,
            frames ? glide.emptyCalls / unsigned(frames) : 0u, frames ? glide.cut / unsigned(frames) : 0u);
    /* The GPU's side of the same second: its work is the busy share of its
     * clock, so M cycles a frame compares seconds the governor ran at
     * different clocks; the cap is the highest clock it may take just now.
     * depth16 counts the frames drawn with the Voodoo's 16-bit depth steps
     * (NFS_DEPTH16=ab takes turns). */
    if (s_ticks.gpuLooks && frames)
    {
        const int cap = readKernelNumber("/sys/kernel/gpu/gpu_max_clock");
        SDL_Log("[GPU] %.0f%% at %.0f MHz, cap %d MHz, %.2f Mcycles a frame; depth16 %u of %u frames; "
                "night %u, split %u",
                s_ticks.gpuLoad / s_ticks.gpuLooks, s_ticks.gpuClock / s_ticks.gpuLooks,
                cap >= 10000 ? cap / 1000 : cap,
                s_ticks.gpuBusy / s_ticks.gpuLooks / (double(frames) * 1000.0 / double(span)),
                glide.depth16Frames, glide.frames,
                unsigned(app->getMemory<x86::reg32>(0x6fd4c8)), unsigned(app->getMemory<x86::reg32>(0x6fd3b0)));
    }
    /* And the x87's special cases this second, all threads together: compares
     * that met a NaN, and fistp with no integer to store. */
    static unsigned s_unordered = 0, s_indefinite = 0;
    const unsigned unordered = x86::FPU::s_unordered, indefinite = x86::FPU::s_indefinite;
    /* The C runtime's rand() (sub_4eb1fc) keeps its seed at +0xc of the
     * thread's data, which it finds through the pointer at [0x567764]:
     * 0x4ff0ec returns the main thread's block [0x9f642c]; once a thread has
     * been started, 0x51e7a8 looks it up with TlsGetValue([0x567760]). */
    const x86::reg32 threadData = app->getMemory<x86::reg32>(0x9f642c);
    if (ticks)
        SDL_Log("[STEP] frames with 0/1/2/3/4+ ticks: %u/%u/%u/%u/%u; NaN compares %u, fistp indefinite %u; "
                "thread data by %08x, tls %08x, main seed %08x",
                s_ticks.ticksAFrame[0], s_ticks.ticksAFrame[1], s_ticks.ticksAFrame[2], s_ticks.ticksAFrame[3],
                s_ticks.ticksAFrame[4], unordered - s_unordered, indefinite - s_indefinite,
                unsigned(app->getMemory<x86::reg32>(0x567764)), unsigned(app->getMemory<x86::reg32>(0x567760)),
                threadData ? unsigned(app->getMemory<x86::reg32>(threadData + 0xc)) : 0u);
    s_unordered = unordered;
    s_indefinite = indefinite;
    if (ticks && s_traceCars)
    {
        traceCars(app, clock);
        /* The opponents' speed table (sub_40e000): speedsF/R.bin read whole to
         * [0x552558], its second half at [0x55255c]; [0x56f22c] = 1 when it
         * could not be read.  FNV-1a of the first 2152 bytes, the file's size
         * on Aquatica, to compare with the file. */
        const x86::reg32 table = app->getMemory<x86::reg32>(0x552558);
        std::uint32_t hash = 2166136261u;
        if (table)
            for (x86::reg32 i = 0; i < 2152; ++i)
                hash = (hash ^ app->getMemory<x86::reg8>(table + i)) * 16777619u;
        SDL_Log("[AIDATA] speeds %08x, half %08x, missing %u, nodes %d, fnv %08x",
                unsigned(table), unsigned(app->getMemory<x86::reg32>(0x55255c)),
                unsigned(app->getMemory<x86::reg32>(0x56f22c)),
                int(x86::sreg32(app->getMemory<x86::reg32>(0x5dd940))), unsigned(hash));
    }
    SDL_memset(s_ticks.ticksAFrame, 0, sizeof s_ticks.ticksAFrame);
    s_ticks.gpuLoad = s_ticks.gpuClock = s_ticks.gpuBusy = 0;
    s_ticks.gpuLooks = 0;
    s_ticks.clock = clock;
    s_ticks.swaps = nfs3hp::s_swaps;
    s_ticks.at = now;
}

/* A finger on the picture, or a real mouse, as the game's own pointer.
 *
 * The game has no idea where a pointer is: its DirectInput mouse reports how
 * far it moved, and sub_435310 adds that to the cursor it keeps itself at
 * 0x5f38f0 and 0x5f38f4, clamped to the bounds sub_4352d0 set -- the whole
 * 640x480 of a menu, or the race viewport.  Either way the cursor counts in
 * pixels of the picture, so the movement is worked out here from where the
 * pointer is on the screen: that place, less where the cursor stands, is what
 * the game is told it moved.  It arrives through the same buffered queue a
 * mouse fills, in the same order, so the game applies it the same way -- and
 * the cursor is read again every frame, so the game warping it itself
 * (sub_49bfc0, moving it onto a highlighted item) corrects the next answer
 * rather than throwing it off.  A mouse goes the same way rather than by the
 * distance it moved: that distance counts in pixels of the phone's screen, up
 * to three times the 640 a menu spans, and the game's cursor ran away from the
 * system pointer it was meant to follow.
 *
 * Both queue up on the Android UI thread and are turned into movement here, on
 * the game thread, where the guest context is held.  A press waits a frame
 * before its release can follow, so a click too quick to span a frame is still
 * a press the game sees.  When a finger presses at all is TouchPointer.java's
 * to say: only a tap clicks, and a finger held still presses and drags.
 *
 * While the player drives, the finger is no pointer: the race has nothing to
 * point at, and its standings table sits under the steering buttons, where a
 * thumb that slid off one landed on a name and the view went over to that
 * opponent.  Touches that arrive then are dropped, and a press still held from
 * the menu is let go.  The pause menu and everything after the race take it
 * back.  A mouse keeps working in a race, as it does in the original. */
struct PointerInput
{
    int   source;   // kSourceTouch, kSourceMouse, kSourceTouchpad
    int   action;   // a finger: kTouchDown, kTouchMove, kTouchUp
    float x, y;     // window pixels; for the touchpad, how far the finger moved
    int   buttons;  // a mouse: bit 0 left, 1 right, 2 middle; the touchpad: bit 0
};
/* The touchpad is the other way a finger can work the pointer, picked in the
 * launcher (TouchpadPointer.java): the finger moves the cursor by as far as it
 * slides, wherever it is on the screen, rather than putting it under itself --
 * one pixel of the game's cursor for each pixel of the screen, the way it went
 * when it reached the game as a relative mouse, before 0.74.  Its moves add up
 * in the queue, and only the whole pixels go out; the rest waits for the next. */
const int kSourceTouch = 0, kSourceMouse = 1, kSourceTouchpad = 2;
float s_touchpadRestX, s_touchpadRestY;
const int kTouchDown = 0, kTouchMove = 1, kTouchUp = 2;
const int kPointerQueue = 32;

SDL_Mutex*   s_touchMutex;
PointerInput s_pointerQueue[kPointerQueue];
int          s_pointerCount;
bool         s_touchHeld;
int          s_mouseButtons;

x86::sreg32 clampAxis(x86::sreg32 value, x86::sreg32 low, x86::sreg32 high)
{
    return value < low ? low : (value > high ? high : value);
}

/* The player is driving: a race is up, its menu is not open over it
 * (sub_4bc680 keeps [0x7a3d10] set while it is), and what is on the screen is
 * not a replay.  A replay is a race as far as the game is concerned -- the same
 * loop, the same cars, the same HUD -- but nobody is driving: the player's
 * hands are for the replay's own bar, which is worked with the pointer, and for
 * the camera.  The game says which it is in [0x6fd3a0]: 0 a race, 1 split
 * screen, 2 a replay, as sub_4bcb00 sets it while it plays one back. */
bool playerDriving(win32::WinApplication* app)
{
    return nfs3hp::raceIsRunning() && app->getMemory<x86::reg32>(0x7a3d10) == 0
        && app->getMemory<x86::reg32>(0x6fd3a0) != 2;
}

/* NFS3Activity's say in something, by the name of its method taking a boolean;
 * from the game thread, which SDL has attached to the VM.  False while there
 * is no activity to tell yet. */
bool tellActivity(const char* method, bool value)
{
#ifdef __ANDROID__
    JNIEnv* env = static_cast<JNIEnv*>(SDL_GetAndroidJNIEnv());
    jobject activity = static_cast<jobject>(SDL_GetAndroidActivity());
    if (!env || !activity)
        return false;
    jclass cls = env->GetObjectClass(activity);
    jmethodID id = env->GetMethodID(cls, method, "(Z)V");
    if (id)
        env->CallVoidMethod(activity, id, jboolean(value ? JNI_TRUE : JNI_FALSE));
    if (env->ExceptionCheck())
        env->ExceptionClear();
    env->DeleteLocalRef(cls);
    env->DeleteLocalRef(activity);
#else
    (void)method;
    (void)value;
#endif
    return true;
}

bool frontEndTakingText(win32::WinApplication* app);

/* The line the game's name box types into, in the 640x480 its menus are laid
 * out in, as sub_444350 draws its frame.  The box itself is four floats at
 * 0x661050 -- top, left, bottom, right -- that sub_444c20 fits around its text
 * as it opens it; the line is centred across it, as wide as [0x661070] (the
 * widest letter times the letters a name can have, and the cursor, 240 at
 * most), and 20 tall from one above the text, which sits 90 above the box's
 * bottom (the -30 and -60 at 0x538b08).  A finger is no cursor, so the line
 * reaches a little way beyond itself -- short of the prompt above it and of
 * Ok and Cancel below. */
bool textFieldRect(win32::WinApplication* app, x86::sreg32& left, x86::sreg32& top,
                   x86::sreg32& right, x86::sreg32& bottom)
{
    const float boxLeft = app->getMemory<float>(0x661054), boxRight = app->getMemory<float>(0x66105c);
    const float boxBottom = app->getMemory<float>(0x661058);
    const x86::sreg32 width = x86::sreg32(app->getMemory<x86::reg32>(0x661070));
    if (!(boxRight > boxLeft) || width <= 0 || width > 640)
        return false;
    left = x86::sreg32(boxLeft) + (x86::sreg32(boxRight - boxLeft) - width) / 2;
    right = left + width;
    top = x86::sreg32(boxBottom - 90) - 1;
    bottom = top + 20;
    return true;
}

bool inTextField(win32::WinApplication* app, x86::sreg32 x, x86::sreg32 y)
{
    x86::sreg32 left, top, right, bottom;
    return textFieldRect(app, left, top, right, bottom)
        && x >= left - 10 && x <= right + 10 && y >= top - 10 && y <= bottom + 10;
}

/* A press on the picture while the name box is up: on its line the phone's
 * keyboard comes up, anywhere else it goes away (NFS3Activity.onTextFieldTap).
 * The press goes on to the game either way. */
void textFieldPress(win32::WinApplication* app, x86::sreg32 x, x86::sreg32 y)
{
    if (!frontEndTakingText(app))
        return;
    const bool inside = inTextField(app, x, y);
    SDL_Log("[TEXT] press at %d,%d %s the name's line", int(x), int(y), inside ? "on" : "off");
    tellActivity("onTextFieldTap", inside);
}

void pointerTick(win32::WinApplication* app)
{
    if (!s_touchMutex)
        return;
    const bool driving = playerDriving(app);
    if (driving && s_touchHeld)
    {
        win32::Mouse::pressPointer(0, false);
        s_touchHeld = false;
    }
    SDL_LockMutex(s_touchMutex);
    const int count = s_pointerCount;
    PointerInput inputs[kPointerQueue];
    if (count)
        SDL_memcpy(inputs, s_pointerQueue, count * sizeof(PointerInput));
    SDL_UnlockMutex(s_touchMutex);
    if (!count)
        return;

    int rectX, rectY, rectW, rectH, pictureW, pictureH;
    if (!win32::glide2x::screenRect(rectX, rectY, rectW, rectH, pictureW, pictureH))
        return;
    (void)pictureW;
    (void)pictureH;
    /* The cursor counts in whatever space the game gave it, which is the whole
     * of the picture in a race and the 640x480 its menus are laid out in --
     * sub_4352d0 sets the bounds either way.  So a touch is placed in those
     * bounds rather than in pixels of the picture, and follows the menus
     * wherever they are drawn. */
    const x86::sreg32 lowX = x86::sreg32(app->getMemory<x86::reg32>(0x5f38e0));
    const x86::sreg32 lowY = x86::sreg32(app->getMemory<x86::reg32>(0x5f38e4));
    const x86::sreg32 highX = x86::sreg32(app->getMemory<x86::reg32>(0x5f38e8));
    const x86::sreg32 highY = x86::sreg32(app->getMemory<x86::reg32>(0x5f38ec));
    if (highX <= lowX || highY <= lowY)
        return;
    /* Where the game has the cursor now; from here on it is followed in step
     * with what it is told, since it only catches up when the game next reads
     * the queue -- once for everything handed over this frame. */
    x86::sreg32 atX = clampAxis(x86::sreg32(app->getMemory<x86::reg32>(0x5f38f0)), lowX, highX);
    x86::sreg32 atY = clampAxis(x86::sreg32(app->getMemory<x86::reg32>(0x5f38f4)), lowY, highY);

    int taken = 0;
    for (; taken < count; ++taken)
    {
        const PointerInput& input = inputs[taken];
        if (input.source == kSourceTouchpad)
        {
            if (driving)
                continue;
            s_touchpadRestX += input.x;
            s_touchpadRestY += input.y;
            const x86::sreg32 moveX = x86::sreg32(s_touchpadRestX), moveY = x86::sreg32(s_touchpadRestY);
            s_touchpadRestX -= float(moveX);
            s_touchpadRestY -= float(moveY);
            const x86::sreg32 toX = clampAxis(atX + moveX, lowX, highX), toY = clampAxis(atY + moveY, lowY, highY);
            win32::Mouse::movePointer(toX - atX, toY - atY);
            atX = toX;
            atY = toY;
            const bool down = (input.buttons & 1) != 0;
            if (s_tracePointer)
                SDL_Log("[POINTER] touchpad %+.0f,%+.0f button %s -> cursor %d,%d of %dx%d", input.x, input.y,
                        down ? "down" : "up", int(toX), int(toY), int(highX), int(highY));
            if (down && !s_touchHeld)
            {
                textFieldPress(app, toX, toY);
                win32::Mouse::pressPointer(0, true);
                s_touchHeld = true;
                ++taken;
                break;  // as for a finger: the release waits for the next frame
            }
            if (!down && s_touchHeld)
            {
                win32::Mouse::pressPointer(0, false);
                s_touchHeld = false;
            }
            continue;
        }
        const bool touch = input.source == kSourceTouch;
        if (touch && driving)
            continue;
        x86::sreg32 toX = clampAxis(
            lowX + x86::sreg32(SDL_lround(double(input.x - rectX) * double(highX - lowX) / double(rectW))), lowX, highX);
        x86::sreg32 toY = clampAxis(
            lowY + x86::sreg32(SDL_lround(double(input.y - rectY) * double(highY - lowY) / double(rectH))), lowY, highY);
        if (touch && input.action == kTouchDown && !s_touchHeld)
        {
            textFieldPress(app, toX, toY);
        }
        // Preserve the actual hit point: name text can be covered by a dropdown.
        win32::Mouse::movePointer(toX - atX, toY - atY);
        atX = toX;
        atY = toY;
        if (s_tracePointer)
        {
            if (touch)
                SDL_Log("[POINTER] finger %s window %.0f,%.0f -> cursor %d,%d of %dx%d",
                        input.action == kTouchDown ? "down" : (input.action == kTouchUp ? "up" : "move"),
                        input.x, input.y, int(toX), int(toY), int(highX), int(highY));
            else
                SDL_Log("[POINTER] mouse buttons %d window %.0f,%.0f -> cursor %d,%d of %dx%d",
                        input.buttons, input.x, input.y, int(toX), int(toY), int(highX), int(highY));
        }
        if (touch)
        {
            if (input.action == kTouchDown && !s_touchHeld)
            {
                win32::Mouse::pressPointer(0, true);
                s_touchHeld = true;
                ++taken;
                break;  // the release waits for the next frame, so the press is its own poll
            }
            if (input.action == kTouchUp && s_touchHeld)
            {
                win32::Mouse::pressPointer(0, false);
                s_touchHeld = false;
            }
            continue;
        }
        bool pressed = false;
        for (int button = 0; button < 3; ++button)
        {
            const int bit = 1 << button;
            if ((input.buttons ^ s_mouseButtons) & bit)
            {
                const bool down = (input.buttons & bit) != 0;
                win32::Mouse::pressPointer(x86::reg32(button), down);
                pressed = pressed || down;
            }
        }
        s_mouseButtons = input.buttons;
        if (pressed)
        {
            ++taken;
            break;  // likewise
        }
    }

    SDL_LockMutex(s_touchMutex);
    s_pointerCount -= taken;
    if (s_pointerCount > 0)
        SDL_memmove(s_pointerQueue, s_pointerQueue + taken, s_pointerCount * sizeof(PointerInput));
    SDL_UnlockMutex(s_touchMutex);
}

/* One step of a pointer, from the Android UI thread.  A move that follows
 * another move of the same pointer, with nothing in between, replaces it: only
 * the last place reached matters, and a queue that filled up would drop the
 * release at the end of it. */
void queuePointer(const PointerInput& input)
{
    if (!s_touchMutex)
        return;
    SDL_LockMutex(s_touchMutex);
    if (input.source == kSourceTouchpad && s_pointerCount > 0)
    {
        /* The touchpad counts how far, so its moves add up instead. */
        PointerInput& last = s_pointerQueue[s_pointerCount - 1];
        if (last.source == kSourceTouchpad && last.buttons == input.buttons)
        {
            last.x += input.x;
            last.y += input.y;
            SDL_UnlockMutex(s_touchMutex);
            return;
        }
    }
    else if (s_pointerCount > 0)
    {
        const PointerInput& last = s_pointerQueue[s_pointerCount - 1];
        const bool move = input.source == kSourceTouch ? input.action == kTouchMove : true;
        const bool lastMove = last.source == kSourceTouch ? last.action == kTouchMove : true;
        if (move && lastMove && last.source == input.source && last.buttons == input.buttons)
            --s_pointerCount;
    }
    if (s_pointerCount < kPointerQueue)
        s_pointerQueue[s_pointerCount++] = input;
    SDL_UnlockMutex(s_touchMutex);
}

void queueScreenTouch(int action, float x, float y)
{
    PointerInput input = {};
    input.source = kSourceTouch;
    input.action = action;
    input.x = x;
    input.y = y;
    queuePointer(input);
}

/* How far the finger slid on the touchpad, in window pixels, and whether it
 * holds the button. */
void queueTouchpad(float dx, float dy, int buttons)
{
    PointerInput input = {};
    input.source = kSourceTouchpad;
    input.action = kTouchMove;
    input.x = dx;
    input.y = dy;
    input.buttons = buttons & 1;
    queuePointer(input);
}

/* Where a real mouse is, in window pixels, and which of its buttons are down. */
void queueMouse(float x, float y, int buttons)
{
    PointerInput input = {};
    input.source = kSourceMouse;
    input.action = kTouchMove;
    input.x = x;
    input.y = y;
    input.buttons = buttons & 7;
    queuePointer(input);
}

#ifndef __ANDROID__
/* NFS_TOUCH_SCRIPT, desktop diagnostics: touches on the picture at set times, so
 * a run with no hand on the mouse walks the menus exactly the way a finger does
 * on a phone -- through queueScreenTouch, the same path.  "ms@x,y" taps pixel
 * x,y of the game's picture that many milliseconds after startup, and
 * "ms@key:Name" presses a key by its SDL name.  With the mouse,
 * "ms@drag:x,y,x2,y2" drags from one place to another and "ms@wheel:x,y,n"
 * turns the wheel n notches (down for less than 0) over a place.  Steps are separated by ';' and
 * run in order.  Each run is logged as [TOUCHSCRIPT]. */
struct ScriptStep
{
    Uint64      at;
    bool        key;
    float       x, y;
    SDL_Keycode code;
    char        mouse;     // 'd' a drag to x2, y2, 'w' `notches` of the wheel; 0 neither
    float       x2, y2;
    int         notches;
};
std::vector<ScriptStep> s_script;
size_t s_scriptNext = 0;
int s_scriptLift = 0;  // frames until the tap or key in progress lifts
float s_scriptX = 0, s_scriptY = 0;
SDL_Keycode s_scriptKey = SDLK_UNKNOWN;  // the key held, if it is a key
ScriptStep s_scriptMouse = {};           // the drag or wheel in progress, its places in the window's pixels
int s_scriptMouseFrame = 0;

void loadTouchScript()
{
    const char* text = SDL_getenv("NFS_TOUCH_SCRIPT");
    if (!text)
        return;
    std::string all(text);
    size_t start = 0;
    while (start < all.size())
    {
        size_t end = all.find(';', start);
        if (end == std::string::npos)
            end = all.size();
        const std::string step = all.substr(start, end - start);
        start = end + 1;
        const size_t at = step.find('@');
        if (at == std::string::npos)
            continue;
        ScriptStep s = {};
        s.at = Uint64(SDL_strtoull(step.substr(0, at).c_str(), nullptr, 10));
        const std::string what = step.substr(at + 1);
        if (what.compare(0, 4, "key:") == 0)
        {
            s.key = true;
            s.code = SDL_GetKeyFromName(what.substr(4).c_str());
            if (s.code == SDLK_UNKNOWN)
                continue;
        }
        else if (SDL_sscanf(what.c_str(), "drag:%f,%f,%f,%f", &s.x, &s.y, &s.x2, &s.y2) == 4)
            s.mouse = 'd';
        else if (SDL_sscanf(what.c_str(), "wheel:%f,%f,%d", &s.x, &s.y, &s.notches) == 3)
            s.mouse = 'w';
        else if (SDL_sscanf(what.c_str(), "%f,%f", &s.x, &s.y) != 2)
            continue;
        s_script.push_back(s);
    }
    SDL_Log("[TOUCHSCRIPT] %d steps", int(s_script.size()));
}

void pushScriptKey(SDL_Keycode code, bool down)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = down ? SDL_EVENT_KEY_DOWN : SDL_EVENT_KEY_UP;
    event.key.timestamp = SDL_GetTicksNS();
    event.key.key = code;
    event.key.scancode = SDL_GetScancodeFromKey(code, nullptr);
    event.key.down = down;
    SDL_PushEvent(&event);
}

/* A frame of the drag or the wheel in progress: the pointer there, a few frames
 * for the menu to see it, then the button held along the way, or a notch every
 * fourth frame. */
void scriptMouseFrame()
{
    constexpr int kSettle = 6, kDragFrames = 40, kNotchFrames = 4;
    const ScriptStep& s = s_scriptMouse;
    const int frame = s_scriptMouseFrame++ - kSettle;
    if (s.mouse == 'd')
    {
        const float t = SDL_clamp(float(frame) / float(kDragFrames), 0.0f, 1.0f);
        const bool held = frame >= 0 && frame <= kDragFrames;
        queueMouse(s.x + (s.x2 - s.x) * t, s.y + (s.y2 - s.y) * t, held ? 1 : 0);
        if (frame > kDragFrames)
            s_scriptMouse.mouse = 0;
        return;
    }
    queueMouse(s.x, s.y, 0);
    if (frame < 0 || frame % kNotchFrames != 0)
        return;
    if (frame / kNotchFrames >= SDL_abs(s.notches))
    {
        s_scriptMouse.mouse = 0;
        return;
    }
    SDL_Event event;
    SDL_zero(event);
    event.type = SDL_EVENT_MOUSE_WHEEL;
    event.wheel.timestamp = SDL_GetTicksNS();
    event.wheel.y = s.notches < 0 ? -1.0f : 1.0f;
    SDL_PushEvent(&event);
}

/* A key is held for a few frames like a tap: a race reads its keys once a frame
 * rather than from messages, and a press let go in the same frame never
 * registered there. */
void scriptTick()
{
    if (s_scriptLift > 0 && --s_scriptLift == 0)
    {
        if (s_scriptKey != SDLK_UNKNOWN)
            pushScriptKey(s_scriptKey, false);
        else
            queueScreenTouch(kTouchUp, s_scriptX, s_scriptY);
        s_scriptKey = SDLK_UNKNOWN;
    }
    if (s_scriptMouse.mouse != 0)
    {
        scriptMouseFrame();
        return;
    }
    if (s_scriptLift > 0 || s_scriptNext >= s_script.size() || SDL_GetTicks() < s_script[s_scriptNext].at)
        return;
    const ScriptStep& step = s_script[s_scriptNext++];
    if (step.key)
    {
        SDL_Log("[TOUCHSCRIPT] key %s", SDL_GetKeyName(step.code));
        pushScriptKey(step.code, true);
        s_scriptKey = step.code;
        s_scriptLift = 3;
        return;
    }
    int rectX, rectY, rectW, rectH, pictureW, pictureH;
    if (!win32::glide2x::screenRect(rectX, rectY, rectW, rectH, pictureW, pictureH))
        return;
    s_scriptX = float(rectX) + step.x * float(rectW) / float(pictureW);
    s_scriptY = float(rectY) + step.y * float(rectH) / float(pictureH);
    if (step.mouse != 0)
    {
        SDL_Log("[TOUCHSCRIPT] %s at %.0f,%.0f of %dx%d", step.mouse == 'd' ? "drag" : "wheel", step.x, step.y, pictureW, pictureH);
        s_scriptMouse = step;
        s_scriptMouse.x = s_scriptX;
        s_scriptMouse.y = s_scriptY;
        s_scriptMouse.x2 = float(rectX) + step.x2 * float(rectW) / float(pictureW);
        s_scriptMouse.y2 = float(rectY) + step.y2 * float(rectH) / float(pictureH);
        s_scriptMouseFrame = 0;
        return;
    }
    SDL_Log("[TOUCHSCRIPT] tap %.0f,%.0f of %dx%d", step.x, step.y, pictureW, pictureH);
    queueScreenTouch(kTouchDown, s_scriptX, s_scriptY);
    s_scriptLift = 3;
}

/* A key ends a movie, as a tap does on a phone.  The generated player's frame
 * loop asks movieSkipRequested(), which only the Android UI thread could set
 * before this, so a desktop's intro movies could only be watched out.  Escape,
 * Return or Space, and only the press that starts with the movie already
 * playing -- a key still down from the screen before skips nothing unasked.
 *
 * This is an event watch rather than a tick because a movie never swaps: the
 * game's own frame loop is inside the MAD player, so nothing of the port's own
 * runs until it ends, while an event watch runs wherever the queue is pumped. */
bool SDLCALL movieKeyWatch(void*, SDL_Event* event)
{
    if (event->type != SDL_EVENT_KEY_DOWN || event->key.repeat)
        return true;
    switch (event->key.key)
    {
    case SDLK_ESCAPE:
    case SDLK_RETURN:
    case SDLK_KP_ENTER:
    case SDLK_SPACE:
        if (nfs3hp::requestMovieSkip())
            SDL_Log("[MAD] skipped from the keyboard");
        break;
    default:
        break;
    }
    return true;
}

/* The desktop's mouse, placed where it is on the picture, as the phone's mouse
 * is (NFS3Activity.forwardPointer -> queueMouse).  It used to reach the game
 * as the distance it moved, in pixels of the window: on a 1920x1080 screen a
 * menu's 640 across ran three times as fast as the system pointer, the two
 * parted company at once, and the system pointer -- hidden, but still there --
 * stopped at the screen's edge while the game's cursor was short of it, or
 * past it, so parts of the picture could not be reached.  Placed by where it
 * is, the cursor is under the system pointer wherever the picture is drawn
 * (the letterbox included), at any size of window.  SDL counts in the
 * window's points and the picture's rectangle in its pixels, so the place is
 * scaled by the window's pixel density.  The wheel still goes as it did
 * (sdl-backend/gamepad.cpp). */
int s_desktopButtons;

bool SDLCALL desktopMouseWatch(void*, SDL_Event* event)
{
    float x, y;
    SDL_WindowID windowID;
    switch (event->type)
    {
    case SDL_EVENT_MOUSE_WHEEL:
        if (nfs3hp::fe::careerMenuIsOpen())
        {
            nfs3hp::fe::careerMenuWheel(event->wheel.y);
            return true;
        }
        if (nfs3hp::fe::vinylMenuIsOpen())
        {
            nfs3hp::fe::vinylMenuWheel(event->wheel.y, (SDL_GetModState() & SDL_KMOD_SHIFT) != 0);
            return true;
        }
        // A droplist open on a menu scrolls with it (native_droplist.cpp).
        nfs3hp::dropListWheel(event->wheel.y);
        // Over the car screens' car, the camera (native_car_view.cpp).
        nfs3hp::carViewWheel(event->wheel.y);
        return true;
    case SDL_EVENT_MOUSE_MOTION:
        if (event->motion.which == SDL_TOUCH_MOUSEID)
            return true;
        x = event->motion.x;
        y = event->motion.y;
        windowID = event->motion.windowID;
        break;
    case SDL_EVENT_MOUSE_BUTTON_DOWN:
    case SDL_EVENT_MOUSE_BUTTON_UP:
    {
        if (event->button.which == SDL_TOUCH_MOUSEID)
            return true;
        int bit = 0;
        switch (event->button.button)
        {
        case SDL_BUTTON_LEFT:   bit = 1; break;
        case SDL_BUTTON_RIGHT:
            if (nfs3hp::fe::vinylMenuIsOpen())
            {
                if (event->button.down)
                {
                    nfs3hp::fe::vinylMenuRightClick();
                    return true;
                }
                if ((s_desktopButtons & 2) == 0)
                    return true;
            }
            bit = 2;
            break;
        case SDL_BUTTON_MIDDLE: bit = 4; break;
        default: return true;
        }
        if (event->button.down)
            s_desktopButtons |= bit;
        else
            s_desktopButtons &= ~bit;
        x = event->button.x;
        y = event->button.y;
        windowID = event->button.windowID;
        break;
    }
    default:
        return true;
    }
    if (SDL_Window* window = SDL_GetWindowFromID(windowID))
    {
        const float density = SDL_GetWindowPixelDensity(window);
        if (density > 0.f)
        {
            x *= density;
            y *= density;
        }
    }
    queueMouse(x, y, s_desktopButtons);
    return true;
}
#endif

/* Which of the two on-screen layouts belongs on the screen, told to the Android
 * side each time it changes.  The player is driving while a race is up and its
 * menu is not open over it.  That menu is sub_4bc680's to open and close, once a
 * frame of the race: it sets [0x7a3d10] as the menu comes up and clears it as it
 * goes, and nothing else writes it.  (Not [0x559234], which reads as if it
 * should do: the game sets that one for its screens drawn at the race's own
 * resolution, the loading screen among them, and it stays set for the whole of a
 * race that was never paused.)  So the controls follow the game instead of the
 * player pressing a button to say which of the two they are looking at. */
void layoutTick(win32::WinApplication* app)
{
    static int last = -1;
    // Not while the loading screen is still up: nothing to drive yet.
    const bool driving = playerDriving(app) && !nfs3hp::loadingScreenUp();
    /* The pads follow the same signal as the on-screen controls: their buttons
     * are the racing ones while a race is being driven, and the menu's -- one
     * to confirm, one to go back, the D-pad to move -- everywhere else, a
     * replay included.  With the menu open over a race the button that opened
     * it closes it too (Gamepad::Context::Pause). */
    const bool paused = nfs3hp::raceIsRunning() && app->getMemory<x86::reg32>(0x7a3d10) != 0;
    win32::Gamepad::context(driving ? win32::Gamepad::Context::Race
                            : paused ? win32::Gamepad::Context::Pause : win32::Gamepad::Context::Menu);
    if (last == int(driving))
        return;
#ifdef __ANDROID__
    JNIEnv* env = static_cast<JNIEnv*>(SDL_GetAndroidJNIEnv());
    jobject activity = static_cast<jobject>(SDL_GetAndroidActivity());
    if (!env || !activity)
        return;  // nothing to tell yet; asked again next frame
    jclass cls = env->GetObjectClass(activity);
    jmethodID method = env->GetMethodID(cls, "onGameDriving", "(Z)V");
    if (method)
        env->CallVoidMethod(activity, method, jboolean(driving ? JNI_TRUE : JNI_FALSE));
    if (env->ExceptionCheck())
        env->ExceptionClear();
    env->DeleteLocalRef(cls);
    env->DeleteLocalRef(activity);
#endif
    SDL_Log("[LAYOUT] %s, screen %ux%u", driving ? "race" : "menu",
            unsigned(app->getMemory<x86::reg32>(0x7cdae0)), unsigned(app->getMemory<x86::reg32>(0x7cdae4)));
    last = int(driving);
}

/* Which of the racing layout's buttons player one's car has any use for: the
 * gears only with a manual gearbox, the spike strip only in a police car.  The
 * car is the one the game's first view follows (sub_422bd0: [[0x5e10b0]+8]).
 * Its gearbox is its player's record's at +0x1c -- 1 automatic, 0 manual, the
 * car screen's Transmission list ("trans", 0x5561da) as kept for player one at
 * [0x6fd2d4], copied into the record for the race (0x49ad7c) and read by the
 * car when it shifts (0x43149a).  A police car carries bit 0x20 of its flags
 * byte at +0x200: the bit the game tells the siren from the horn by (0x43154e)
 * and picks the pause screen by (0x44d4fb). */
void raceControlsTick(win32::WinApplication* app)
{
    /* NFS_CONTROLS_TRACE=1: twice a second, player one's race controls (the
     * 12 at 0x79c340), the actions they made (0x79c338) and the keys held by
     * scan code (0x564818) -- in the menus too. */
    if (SDL_getenv("NFS_CONTROLS_TRACE"))
    {
        static Uint64 last = 0;
        if (SDL_GetTicks() - last > 500)
        {
            last = SDL_GetTicks();
            char line[512];
            int n = 0;
            for (x86::reg32 k = 0; k < 12; ++k)
                n += SDL_snprintf(line + n, sizeof line - n, " %08x", x86::reg32(app->getMemory<x86::reg32>(0x79c340 + 4 * k)));
            char keys[256];
            int m = 0;
            for (x86::reg32 k = 0; k < 0x80 && m < 200; ++k)
                if (app->getMemory<x86::reg8>(0x564818 + k))
                    m += SDL_snprintf(keys + m, sizeof keys - m, " %02x", k);
            keys[m] = 0;
            SDL_Log("[CTRLTRACE] slots%s | actions %08x | mode %u | keys%s", line, x86::reg32(app->getMemory<x86::reg32>(0x79c338)), x86::reg32(app->getMemory<x86::reg32>(0x7f7488)), keys);
        }
    }
    static int s_last = -1;
    if (!nfs3hp::raceIsRunning())
    {
        s_last = -1;
        return;
    }
    const x86::reg32 view = app->getMemory<x86::reg32>(0x5e10b0);
    const x86::reg32 car = view ? x86::reg32(app->getMemory<x86::reg32>(view + 8)) : 0;
    if (!car)
        return;
    const x86::reg32 record = app->getMemory<x86::reg32>(car + 0x220);
    if (record < 0x6fd52c || record >= 0x6fd52c + 16 * 0x6c || (record - 0x6fd52c) % 0x6c)
        return;
    const bool gears = app->getMemory<x86::reg32>(record + 0x1c) != 1;
    const bool spikes = (app->getMemory<x86::reg8>(car + 0x200) & 0x20) != 0;
    const int state = int(gears) | int(spikes) << 1;
    if (state == s_last)
        return;
#ifdef __ANDROID__
    JNIEnv* env = static_cast<JNIEnv*>(SDL_GetAndroidJNIEnv());
    jobject activity = static_cast<jobject>(SDL_GetAndroidActivity());
    if (!env || !activity)
        return;  // asked again next frame
    jclass cls = env->GetObjectClass(activity);
    jmethodID method = env->GetMethodID(cls, "onRaceControls", "(ZZ)V");
    if (method)
        env->CallVoidMethod(activity, method, jboolean(gears ? JNI_TRUE : JNI_FALSE),
                            jboolean(spikes ? JNI_TRUE : JNI_FALSE));
    if (env->ExceptionCheck())
        env->ExceptionClear();
    env->DeleteLocalRef(cls);
    env->DeleteLocalRef(activity);
#endif
    SDL_Log("[CONTROLS] gears %s, spike strip %s", gears ? "shown (manual)" : "hidden (automatic)",
            spikes ? "shown (police car)" : "hidden");
    s_last = state;
}

/* The phone's keyboard, raised by the game rather than by a button.
 *
 * The game puts up a little box to take a name -- a line of text with Ok and
 * Cancel -- and nothing in it takes focus: on a keyboard you simply type.  So
 * the box itself is the signal that typing is wanted, and where the keyboard
 * comes up from is the player's hands: from a pad at once, from a finger with
 * a tap on the line the box keeps (textFieldPress), never beside a real
 * keyboard (NFS3Activity).  Whichever way, the keyboard goes when the box
 * does, and a race lowers it whatever else is true -- nothing types while
 * driving, and a keyboard left up over one would be a keyboard nobody could
 * put away.  The car screen's own box (tools/apply_text_entry.py) counts as
 * typing too.
 *
 * Android is asked on its own thread, which is where SDL's text input has to be
 * started and stopped from (nativeToggleKeyboard). */
/* Whether the front end has its string box up -- "Please enter your name", a
 * line to type in and Ok and Cancel under it.
 *
 * Every screen that asks for a string asks through one function, sub_444c20:
 * it is handed the buffer, how long a string may be and what to call
 * afterwards, and it puts the box up.  What it sets is what this reads: a byte
 * at [0x558b10] that says a box of some kind is up, and [0x558b14] for which
 * kind -- 2 and 4 are the boxes that only ask a question, 3 is the one that
 * takes typing.  So the answer holds wherever the box was opened from: the
 * player's name in the race setup, the same name on the car screen, anything
 * else that asks for a word.  The items themselves were the wrong place to look
 * -- each screen hands its own handler out, and the first two the port watched
 * were the car screen's, which a player who renames themselves from the main
 * menu never touches. */
bool frontEndTakingText(win32::WinApplication* app)
{
    return app->getMemory<x86::reg8>(0x558b10) != 0
        && app->getMemory<x86::reg32>(0x558b14) == 3;
}

void textEntryTick(win32::WinApplication* app)
{
    static int last = -1;
    const bool racing = nfs3hp::raceIsRunning();
    const int typing = !racing && (nfs3hp::takingText() || frontEndTakingText(app)) ? 1 : 0;
    if (typing == last)
        return;
    last = typing;
    /* Whether the keyboard comes up now is NFS3Activity's to say, by what the
     * box was opened with: at once from a pad, otherwise with a tap on the
     * line (textFieldPress). */
    if (!tellActivity("onTextEntry", typing != 0))
    {
        last = -1;  // asked again next frame
        return;
    }
#ifndef __ANDROID__
    /* The desktop's keyboard types into the box too.  SDL 3 only sends typed
     * text (SDL_EVENT_TEXT_INPUT, the window's WM_CHAR) while text input is
     * started on the window, and nothing started it here -- on a phone that is
     * the launcher's keyboard's to do (nativeToggleKeyboard) -- so Backspace,
     * a key event, deleted, and the letters did nothing.  It is started while
     * the box is up and stopped after, so a race's keys never go through an
     * input method.  On SDL's main thread, where it wants it. */
    SDL_RunOnMainThread([](void* on) {
        SDL_Window* window = SDL_GetKeyboardFocus();
        if (!window)
        {
            int count = 0;
            SDL_Window** windows = SDL_GetWindows(&count);
            if (windows && count > 0)
                window = windows[0];
            SDL_free(windows);
        }
        if (!window)
            return;
        if (on)
            SDL_StartTextInput(window);
        else
            SDL_StopTextInput(window);
    }, typing ? reinterpret_cast<void*>(1) : nullptr, false);
#endif
    x86::sreg32 left, top, right, bottom;
    if (typing && frontEndTakingText(app) && textFieldRect(app, left, top, right, bottom))
        SDL_Log("[TEXT] a name is asked for; its line runs %d..%d across, %d..%d down",
                int(left), int(right), int(top), int(bottom));
    else
        SDL_Log("[TEXT] %s", typing ? "a name is asked for" : "typing over: keyboard down");
}

/* Whether the pads' keys would drive somebody else's car.  A pad's buttons send
 * the keys the launcher's control profile binds (ControlProfile.java), player
 * one's for the first pad and player two's for the second.  A player who keeps
 * the game's own keyboard controls instead -- its defaults, which "Default in
 * game" writes, are what a keyboard player wants -- has split screen's second
 * player on Space, A, Z and S, the first pad's handbrake, gears and spikes, and
 * its first player steering with the arrows both D-pads send.  So while the two
 * of them drive on exactly those tables, the pads keep quiet but for Escape; a
 * pad is set up for a race with Gamepad ON, and the Gamepads screen says so.
 * One player on the defaults has no one to collide with, and a pad drives that
 * car as it did.  The tables live at 0x6fd20c (one player, then split screen's
 * two), and the defaults the game restores them from at 0x490430 (sub_490c40):
 * three tables of thirteen bindings each, compared as they are, so any binding
 * the player changed in the game's own Controls screen lifts it. */
void padKeysTick(win32::WinApplication* app)
{
    bool muted = false;
    if (playerDriving(app) && app->getMemory<x86::reg32>(0x6fd3b0) == 1)
    {
        muted = true;
        for (x86::reg32 i = 0; i < 3 * 13 && muted; ++i)
            muted = app->getMemory<x86::reg32>(0x6fd20c + i * 4) == app->getMemory<x86::reg32>(0x490430 + i * 4);
    }
    static int last = -1;
    if (last != int(muted))
    {
        SDL_Log("[PADKEYS] %s", muted ? "muted: split screen on the game's keyboard controls" : "on");
        last = int(muted);
    }
    win32::Gamepad::muteGameKeys(muted);
}

/* Diagnostics for the bots (2026-09-29): what decides how hard sub_4064f0 lets a
 * bot accelerate.  Past a flag, [0x6fd50c], its force is doubled for a bot 3 to
 * 8 track nodes behind the player or 15 to 30 ahead, and tripled further off
 * either way -- a catch-up, if that is what the flag is.  Every five seconds of a
 * race the flags and, for each bot, how far it is from the player in nodes, the
 * factor that gives, its place and speed. */
void botForceTick(win32::WinApplication* app)
{
    static Uint64 s_last = 0;
    if (!playerDriving(app))
        return;
    const Uint64 now = SDL_GetTicks();
    if (now - s_last < 5000)
        return;
    s_last = now;
    const x86::reg32 player = app->getMemory<x86::reg32>(0x6fd4f4);
    const x86::reg32 playerCar = player < 16 ? x86::reg32(app->getMemory<x86::reg32>(0x5efa48 + player * 4)) : 0u;
    const x86::sreg32 playerNode = playerCar ? x86::sreg32(app->getMemory<x86::reg32>(playerCar + 0x1c)) : 0;
    std::string bots;
    const x86::reg32 cars = app->getMemory<x86::reg32>(0x6fd510);
    for (x86::reg32 i = 0; i < cars && i < 16; ++i)
    {
        const x86::reg32 car = 0x5e1120 + i * 0x9ac;
        if (car == playerCar)
            continue;
        const x86::sreg32 d = x86::sreg32(app->getMemory<x86::reg32>(car + 0x1c)) - playerNode;
        const int factor = (d > -3 && d < 15) ? 1 : (d > -8 && d < 30) ? 2 : 3;
        char one[96];
        SDL_snprintf(one, sizeof one, " #%u:d%d x%d p%u v%.0f/%.0f", unsigned(app->getMemory<x86::reg32>(car + 0x1f0)),
                     int(d), factor, unsigned(app->getMemory<x86::reg32>(car + 0x1fc)),
                     double(app->getMemory<float>(car + 0x7c4)), double(app->getMemory<float>(car + 0x7b0)));
        bots += one;
    }
    SDL_Log("[BOTFORCE] flag50c=%u 4cc=%u 4f0=%u player=%u node=%d 7a22da=%u 518=%u 508=%u 55eb2e=%02x:%s",
            unsigned(app->getMemory<x86::reg32>(0x6fd50c)), unsigned(app->getMemory<x86::reg32>(0x6fd4cc)),
            unsigned(app->getMemory<x86::reg32>(0x6fd4f0)), unsigned(player), int(playerNode),
            unsigned(app->getMemory<x86::reg16>(0x7a22da)), unsigned(app->getMemory<x86::reg32>(0x6fd518)),
            unsigned(app->getMemory<x86::reg32>(0x6fd508)), unsigned(app->getMemory<x86::reg8>(0x55eb2e)),
            bots.c_str());
}

/* Every buffer swap: the finger and the mouse on the picture, which layout the
 * controls should be showing and which of the race's buttons, whether the pads'
 * keys go out, the phone's cornering, how the touch buttons steer, and the car
 * detail trace when asked for (NFS_CAR_DETAIL_TRACE). */
/* Port: the road wet in the rain (thrashrenderer.cpp, setWetRoad).  Weather
 * is the Location screen's ([0x6fd4cc]); what falls is the track's own -- the
 * "type" in its gamedata/tracks/trkNNN/3trNNw.hrz, 1 rain and 2 snow, and
 * snow leaves the road as it is.  Read once for each track a race is on.
 * NFS_WET_ROADS is how wet (1 by default, 0 for never). */
float wetnessSetting()
{
    static const float setting = [] {
        const char* value = SDL_getenv("NFS_WET_ROADS");
        const float parsed = value && *value ? float(SDL_atof(value)) : 1.0f;
        return parsed >= 0.0f && parsed <= 2.0f ? parsed : 1.0f;
    }();
    return setting;
}

/* The file's own: the port's own weather, which native_particles.cpp asks for
 * through trackRains() below. */
bool rainsOn(x86::reg32 track)
{
    static std::string known;
    static bool rains = false;
    // The folder the race reads: an imported track's own in a race on one.
    const std::string folder = nfs3hp::tracks::raceFolder(track);
    if (folder == known)
        return rains;
    known = folder;
    rains = true;
    char name[32];
    SDL_snprintf(name, sizeof name, "/3tr%02xw.hrz", unsigned(track));
    const std::string path = win32::File::dataDirectory() + folder + name;
    size_t size = 0;
    if (char* text = static_cast<char*>(SDL_LoadFile(path.c_str(), &size)))
    {
        const std::string all(text, size);
        SDL_free(text);
        const size_t at = all.find("/* type */");
        if (at != std::string::npos)
            rains = SDL_atoi(all.c_str() + at + 10 + all.substr(at + 10).find_first_not_of(" \t\r\n")) != 2;
    }
    SDL_Log("[WEATHER] track %u (%s): %s", unsigned(track), folder.c_str(), rains ? "rain, the road wet" : "snow");
    return rains;
}

/* A race's road stays wet through this many frames of the weather reading dry
 * in a row (a second): a single frame of it dry made the whole road dry for
 * that frame, the reflection and the darkening gone and back (2026-11-17).
 * The end of a race dries it at once. */
constexpr int kDryAfterFrames = 30;

void wetRoadTick(win32::WinApplication* app)
{
    float wetness = 0.0f;
    const bool racing = nfs3hp::raceIsRunning();
    const x86::reg32 weather = app->getMemory<x86::reg32>(0x6fd4cc);
    if (racing && weather != 0)
        wetness = rainsOn(app->getMemory<x86::reg32>(0x6fd4ac)) ? wetnessSetting() : 0.0f;
    static float s_wet = 0.0f;   // the last wetness a race's frame had
    static int s_dry = 0;        // frames it has read dry since
    static const bool traced = SDL_getenv("NFS_WET_TRACE") != nullptr;
    if (traced && (wetness > 0.0f) != (s_wet > 0.0f && s_dry == 0))
        SDL_Log("[WET] swap %u: %s (race %d, weather %u, track %u)", unsigned(nfs3hp::s_swaps),
                wetness > 0.0f ? "wet" : "dry", int(racing), unsigned(weather),
                unsigned(app->getMemory<x86::reg32>(0x6fd4ac)));
    if (wetness > 0.0f || !racing)
    {
        s_wet = wetness;
        s_dry = 0;
    }
    else if (s_wet > 0.0f && ++s_dry < kDryAfterFrames)
        wetness = s_wet;   // a frame or two of dry: still wet
    else
        s_wet = 0.0f;
    win32::glide2x::wetRoad(wetness);
    win32::glide2x::wetLightsLit(app->getMemory<x86::reg32>(0x6fd4c8) != 0);  // night
    // Lightning at night in the rain (native_lightning.cpp): the track's own rain, not its snow.
    const bool raining = racing && weather != 0 && rainsOn(app->getMemory<x86::reg32>(0x6fd4ac));
    nfs3hp::lightningTick(app, raining && app->getMemory<x86::reg32>(0x6fd4c8) != 0);
}

/* Port: each track's own colour grade (thrashrenderer.cpp, NFS_GRADE), by
 * the track a race is on ([0x6fd4ac], gamedata/tracks/trkNNN) -- slight, so
 * that the place reads the way it should: Hometown's autumn warmer, the
 * desert and the canyons warmer still, the coast and the snow cooler, the
 * woods a touch greener, the city flatter and harder -- and then the light:
 * bluer and greyer at night ([0x6fd4c8]), greyer and softer in the weather
 * ([0x6fd4cc]).  Outside a race, nothing. */
void colourGradeTick(win32::WinApplication* app)
{
    struct Grade { float red, green, blue, saturation, contrast; };
    static const Grade kTracks[] = {
        { 1.04f, 1.00f, 0.94f, 1.08f, 1.04f },   // Hometown
        { 1.06f, 1.00f, 0.92f, 1.10f, 1.06f },   // Redrock Ridge
        { 0.97f, 1.00f, 1.04f, 1.08f, 1.04f },   // Atlantica
        { 0.98f, 1.00f, 1.03f, 1.04f, 1.05f },   // Rocky Pass
        { 0.98f, 1.03f, 0.97f, 1.10f, 1.04f },   // Country Woods
        { 1.07f, 1.00f, 0.90f, 1.08f, 1.06f },   // Lost Canyons
        { 0.96f, 1.02f, 1.04f, 1.06f, 1.04f },   // Aquatica
        { 0.96f, 0.99f, 1.06f, 1.02f, 1.04f },   // The Summit
        { 0.99f, 1.00f, 1.02f, 0.96f, 1.08f },   // Empire City
    };
    Grade grade = { 1.0f, 1.0f, 1.0f, 1.0f, 1.0f };
    if (nfs3hp::raceIsRunning())
    {
        const x86::reg32 track = app->getMemory<x86::reg32>(0x6fd4ac);
        grade = track < sizeof kTracks / sizeof kTracks[0] ? kTracks[track] : Grade{ 1.0f, 1.0f, 1.0f, 1.04f, 1.04f };
        nfs3hp::timeOfDayColourGrade(app, grade.red, grade.green, grade.blue, grade.saturation, grade.contrast);
        if (app->getMemory<x86::reg32>(0x6fd4cc) != 0)
        {
            grade.saturation *= 0.9f;
            grade.contrast *= 0.97f;
        }
        nfs3hp::lakeGrade(grade.red, grade.green, grade.blue, grade.saturation, grade.contrast);   // under a lake
    }
    win32::glide2x::nightLiftScale(nfs3hp::timeOfDayNightLiftScale(app));
    win32::glide2x::raceView(nfs3hp::raceIsRunning());
    /* And how fast the first player goes, for the motion blur
     * (thrashrenderer.cpp, NFS_MOTION_BLUR): its car's speed ([0x5efa48],
     * +0xb8), 0 once the race's clock ([0x7d3684]) has stood a quarter of a
     * second -- a pause, the countdown -- and in split screen, where each view
     * has its own car.  The clock ticks 64 times a second and a frame can come
     * quicker than that: a frame with the clock where the last one left it
     * keeps the last speed, where it used to send 0 -- so at a high frame rate
     * most frames had no blur at all. */
    {
        static x86::reg32 s_clock = 0;
        static float s_speed = 0.0f;
        static Uint64 s_tickedNs = 0;
        const Uint64 now = SDL_GetTicksNS();
        const x86::reg32 clock = app->getMemory<x86::reg32>(0x7d3684);
        const x86::reg32 car = app->getMemory<x86::reg32>(0x5efa48);
        if (!nfs3hp::raceIsRunning() || !car || app->getMemory<x86::reg32>(0x6fd3b0) == 1)
            s_speed = 0.0f;
        else if (clock != s_clock)
        {
            const float speed = SDL_fabsf(app->getMemory<float>(car + 0xb8));
            s_speed = speed == speed ? speed : 0.0f;
            s_tickedNs = now;
        }
        else if (now - s_tickedNs > 250000000)
            s_speed = 0.0f;
        s_clock = clock;
        // And whether it is night ([0x6fd4c8]): the night lift (the motion blur goes on at night too).
        win32::glide2x::motion(s_speed, app->getMemory<x86::reg32>(0x6fd4c8) != 0, nfs3hp::nitroBurning());
        ::nfs3hp::windSpeed(s_speed);   // and the wind's roar (native_mixer.cpp)
        ::nfs3hp::nitroSound(nfs3hp::nitroBurning(), nfs3hp::nitroIgnitions());   // its whoosh and hiss
    }
    win32::glide2x::colourGrade(grade.red, grade.green, grade.blue, grade.saturation, grade.contrast);
}

void onSwap(win32::WinApplication* app)
{
    ++nfs3hp::s_swaps;
    // The cars and cameras carried to the moment the frame was drawn, put back first.
    nfs3hp::smoothFrameDone(app);
    nfs3hp::carVerticesDone();
    nfs3hp::skylessFrameDone(app);
    nfs3hp::headlightsFrameDone();
    wetRoadTick(app);
    colourGradeTick(app);
    nfs3hp::nowPlayingTick(app);
    nfs3hp::slipstreamTick(app);
    nfs3hp::careerHudTick(app);
    nfs3hp::standingsTick(app);
    nfs3hp::nitroGaugeTick(app);
    nfs3hp::empGaugeTick(app);   // after the bottle: it stands beside it
    nfs3hp::backupGaugeTick(app);   // after the charger: it stands beside that
    nfs3hp::fpsMeterTick(app);
    if (!nfs3hp::fe::careerMenuIsOpen())   // the career has its own
        nfs3hp::carStatsTick(app);
#ifndef __ANDROID__
    scriptTick();
#endif
    pointerTick(app);
    layoutTick(app);
    raceControlsTick(app);
    textEntryTick(app);
    padKeysTick(app);
    phoneTick(app);
    steeringTick(app);
    viewTick(app);
    botForceTick(app);
    if (s_traceCarDetail)
        traceCarDetail(app);
    if (s_traceTicks)
        traceTicks(app);
    if (s_traceInput)
        traceInput(app);
}

/* Right after onSwap, where the guest's own code may be called or let run. */
void onSwapGuest(win32::WinApplication* app, x86::CPU& cpu)
{
    nfs3hp::nowPlayingSwap(app, cpu);
    nfs3hp::feedbackSwap(app, cpu);
}

/* Whether a note may stop the race (native_feedback.cpp): the player drives it,
 * and no one else is in it over a network, as backgroundWatch asks. */
bool feedbackMayOpen(win32::WinApplication* app)
{
    return playerDriving(app) && !nfs3hp::loadingScreenUp() && !nfs3hp::autoRaceRunning()
        && app->getMemory<x86::reg32>(0x6fd3b0) < 2;
}

/* The app to the background and back, on the thread that pumps the events.
 *
 * The game's time stands still in the background (win32::suspendTime): before,
 * its timer went on counting while the game itself was stopped, and on the
 * player's return the race made up for every tick at once -- the opponents had
 * driven on meanwhile.  And a race the player was driving comes back paused,
 * as a PC game does when it loses the screen: the game's own pause menu, opened
 * by the game's own key.  Not over a race's loading screen, where Escape would
 * abandon the load, not over a replay or the pause menu itself, and not in a
 * network race ([0x6fd3b0] 2 and more), which no one player may stop. */
bool s_pauseOnReturn = false;

void pushEscape(bool down)
{
    SDL_Event event;
    SDL_zero(event);
    event.type = down ? SDL_EVENT_KEY_DOWN : SDL_EVENT_KEY_UP;
    event.key.timestamp = SDL_GetTicksNS();
    event.key.scancode = SDL_SCANCODE_ESCAPE;
    event.key.key = SDLK_ESCAPE;
    event.key.down = down;
    SDL_PushEvent(&event);
}

/* Held a little while, as the back gesture holds it (NFS3Activity): the game
 * reads the key once a frame and a press shorter than that can go unseen.
 * From SDL's timer thread, outside the event watch that asks for it. */
Uint32 SDLCALL releaseEscape(void*, SDL_TimerID, Uint32)
{
    pushEscape(false);
    return 0;
}

Uint32 SDLCALL pressEscape(void*, SDL_TimerID, Uint32)
{
    pushEscape(true);
    SDL_AddTimer(150, releaseEscape, nullptr);
    return 0;
}

bool SDLCALL backgroundWatch(void* userdata, SDL_Event* event)
{
    win32::WinApplication* app = static_cast<win32::WinApplication*>(userdata);
    // An automatic race or a hidden window (native_autorace.cpp) has no focus to lose: it runs on.
    if (nfs3hp::autoRaceRunning() || nfs3hp::autoRaceHeadless())
        return true;
    // A note being typed holds the game's time, and lets it go itself (native_feedback.cpp).
    if (nfs3hp::feedbackOpen())
        return true;
#ifndef __ANDROID__
    /* A desktop has no background, only focus: another window in front is the
     * same thing to the game, which goes on running -- a race under it at that
     * -- with nothing to draw to.  Same handling as a phone's background, and
     * for the same reasons (see above): the game's time stops, and a race
     * being driven comes back paused. */
    static bool s_lostFocus = false;
    if (event->type == SDL_EVENT_WINDOW_FOCUS_LOST)
    {
        s_lostFocus = true;
        s_pauseOnReturn = playerDriving(app) && !nfs3hp::loadingScreenUp()
                       && app->getMemory<x86::reg32>(0x6fd3b0) < 2;
        win32::suspendTime(true);
        SDL_Log("[TIME] focus lost%s", s_pauseOnReturn ? "; the race comes back paused" : "");
    }
    else if (event->type == SDL_EVENT_WINDOW_FOCUS_GAINED)
    {
        if (!s_lostFocus)
            return true;
        s_lostFocus = false;
        win32::suspendTime(false);
        SDL_Log("[TIME] focus back");
        if (s_pauseOnReturn)
        {
            s_pauseOnReturn = false;
            SDL_AddTimer(50, pressEscape, nullptr);
        }
    }
#endif
    if (event->type == SDL_EVENT_WILL_ENTER_BACKGROUND)
    {
        s_pauseOnReturn = playerDriving(app) && !nfs3hp::loadingScreenUp()
                       && app->getMemory<x86::reg32>(0x6fd3b0) < 2;
        win32::suspendTime(true);
        SDL_Log("[TIME] to the background%s", s_pauseOnReturn ? "; the race comes back paused" : "");
    }
    else if (event->type == SDL_EVENT_DID_ENTER_FOREGROUND)
    {
        win32::suspendTime(false);
        if (s_pauseOnReturn)
        {
            s_pauseOnReturn = false;
            SDL_AddTimer(50, pressEscape, nullptr);
        }
    }
    return true;
}
}

#ifdef __ANDROID__
#include <SDL3/SDL_system.h>
#include <SDL3/SDL.h>
#include <lib/renderer.h>
#include <jni.h>
#endif

static std::string getExeDirectory(const char* argv0)
{
    std::string path(argv0);
    for (auto& c : path)
        if (c == '\\') c = '/';
    auto pos = path.rfind('/');
    if (pos != std::string::npos)
        return path.substr(0, pos + 1);
    return "./";
}

#ifndef __ANDROID__
/* Whether `root` holds an entry called `name`, whatever its case: the disc
 * writes FEDATA and GAMEDATA, the game asks for fedata and gamedata, and the
 * port's file layer matches them either way -- this only has to say whether
 * the data is there at all. */
static bool hasEntry(const std::string& root, const char* name)
{
    struct Search
    {
        const char* name;
        bool found;
    } search{ name, false };
    SDL_EnumerateDirectory(root.c_str(), [](void* userdata, const char*, const char* entry) {
        Search& search = *static_cast<Search*>(userdata);
        if (SDL_strcasecmp(entry, search.name) == 0)
        {
            search.found = true;
            return SDL_ENUM_SUCCESS;
        }
        return SDL_ENUM_CONTINUE;
    }, &search);
    return search.found;
}

/* Said before the game starts, because what it does instead is not much help:
 * with no gamedata it enumerates an empty directory twice and exits without a
 * word about why.  It is the one thing a desktop run has that a phone's does
 * not -- a folder the player assembles -- so it is the one thing likely to be
 * wrong.  Nothing is stopped here; the game decides that itself. */
/* The order the cars are numbered in, kept.
 *
 * The game numbers its cars by the order it finds their folders in
 * `gamedata/carmodel` -- that number is what the car lists, the player's car in
 * the settings (0x6fd2bc), the opponents and every table of car_arrays.h hold --
 * and it finds them in whatever order the filesystem lists them.  On Windows
 * that is the name's order, so a new car slots in among the others by its name;
 * on Linux and Android it is the directory's own (a hash's, on ext4), so a new
 * folder can land anywhere.  Either way every car after it moved up a place:
 * the player's car became another one, an opponent another, as if the new car
 * had taken over an old one's place.
 *
 * So the order is kept in `gamedata/carorder.txt`, a folder name a line: the
 * cars it names keep their places, and a folder it does not name yet -- a car
 * just added -- goes after all of them, in the first place free (but before
 * Knockout, below), and is written into it.  The first time there is no file, the order is the one the game has
 * been using, so nothing that is already chosen moves.  A car taken away gives
 * its place up and the ones after it move down one: the game's numbers have no
 * gaps.  Editing the file reorders the list. */
static std::string lowerCase(std::string text)
{
    for (char& c : text)
        c = char(SDL_tolower(static_cast<unsigned char>(c)));
    return text;
}

static void carFolderOrder(const std::string& directory, std::vector<win32::WIN32_FIND_DATAA>& files)
{
    std::string dir = directory;
    while (!dir.empty() && (dir.back() == '/' || dir.back() == '\\'))
        dir.pop_back();
    const size_t slash = dir.find_last_of("/\\");
    const std::string leaf = lowerCase(slash == std::string::npos ? dir : dir.substr(slash + 1));
    /* The traffic's bodies and the cops' cars (carmodel/traffic and
     * traffic/pursuit) are found by listing their folders too (the cars are
     * named "%straffic\pursuit\%s\%s.viv" from that list), and were left in
     * the directory's own order, which is the filesystem's and so can differ
     * from one machine to the next.  Windows lists them by name, 0000 first,
     * so they are put in that order here, the same everywhere. */
    if (leaf == "traffic" || leaf == "pursuit")
    {
        std::stable_sort(files.begin(), files.end(), [](const win32::WIN32_FIND_DATAA& a, const win32::WIN32_FIND_DATAA& b) {
            return SDL_strcasecmp(a.cFileName, b.cFileName) < 0;
        });
        return;
    }
    if (leaf != "carmodel")
        return;
    const std::string orderPath = (slash == std::string::npos ? std::string(".") : dir.substr(0, slash)) + "/carorder.txt";

    // The folders, as found; "." and ".." and any plain file keep their places at either end.
    std::vector<win32::WIN32_FIND_DATAA> folders, before, after;
    for (const win32::WIN32_FIND_DATAA& file : files)
    {
        if (SDL_strcmp(file.cFileName, ".") == 0 || SDL_strcmp(file.cFileName, "..") == 0)
            before.push_back(file);
        else if (file.dwFileAttributes & 16)
            folders.push_back(file);
        else
            after.push_back(file);
    }

    std::vector<std::string> order;
    bool known = false;
    size_t size = 0;
    if (char* text = static_cast<char*>(SDL_LoadFile(orderPath.c_str(), &size)))
    {
        known = true;
        std::string all(text, size);
        SDL_free(text);
        size_t start = 0;
        while (start <= all.size())
        {
            size_t end = all.find('\n', start);
            if (end == std::string::npos)
                end = all.size();
            std::string line = all.substr(start, end - start);
            while (!line.empty() && (line.back() == '\r' || line.back() == ' ' || line.back() == '\t'))
                line.pop_back();
            size_t first = line.find_first_not_of(" \t");
            if (first != std::string::npos && line[first] != '#')
                order.push_back(lowerCase(line.substr(first)));
            start = end + 1;
        }
    }

    std::vector<win32::WIN32_FIND_DATAA> sorted;
    std::vector<bool> placed(folders.size(), false);
    for (const std::string& name : order)
    {
        for (size_t i = 0; i < folders.size(); ++i)
        {
            if (!placed[i] && lowerCase(folders[i].cFileName) == name)
            {
                sorted.push_back(folders[i]);
                placed[i] = true;
                break;
            }
        }
    }
    std::vector<win32::WIN32_FIND_DATAA> added;
    for (size_t i = 0; i < folders.size(); ++i)
        if (!placed[i])
            added.push_back(folders[i]);
    /* New ones in their names' order, so two added at once always come out
     * the same way round; the first time, the order already in use. */
    if (known)
        std::sort(added.begin(), added.end(), [](const win32::WIN32_FIND_DATAA& a, const win32::WIN32_FIND_DATAA& b) {
            return lowerCase(a.cFileName) < lowerCase(b.cFileName);
        });
    for (const win32::WIN32_FIND_DATAA& folder : added)
    {
        if (known && SDL_strcasecmp(folder.cFileName, "traffic") != 0)
            SDL_Log("[CARS] %s is new: it goes after the cars already there (before knoc, which ends the list)",
                    folder.cFileName);
        sorted.push_back(folder);
    }

    /* Knockout (`knoc`, the car with ID 33) is not a car anyone drives: the
     * car lists are built in place order and stop at it (0x43a435 -- the place
     * it stands at is kept in 0x6fdc30), so every car after it is left out of
     * the Player Car list.  The retail install had it last, as the installer
     * wrote the folders onto a FAT disk; anywhere else, a car that came after
     * it -- an added one, at the end -- was in the game but nowhere to be
     * chosen.  So it is always the last. */
    for (size_t i = 0; i < sorted.size(); ++i)
    {
        if (SDL_strcasecmp(sorted[i].cFileName, "knoc") == 0 && i + 1 != sorted.size())
        {
            const win32::WIN32_FIND_DATAA knockout = sorted[i];
            sorted.erase(sorted.begin() + std::ptrdiff_t(i));
            sorted.push_back(knockout);
            break;
        }
    }

    files.clear();
    files.insert(files.end(), before.begin(), before.end());
    files.insert(files.end(), sorted.begin(), sorted.end());
    files.insert(files.end(), after.begin(), after.end());

    // Written back when something was added or has gone.
    bool same = known && order.size() == sorted.size();
    for (size_t i = 0; same && i < sorted.size(); ++i)
        same = order[i] == lowerCase(sorted[i].cFileName);
    if (same)
        return;
    std::string text =
        "# The order the cars are numbered in -- one gamedata/carmodel folder a line.\n"
        "# A folder not named here yet is a new car and is added at the end, so the\n"
        "# cars already here keep their places (nfs3hp_main.cpp, carFolderOrder).\n";
    for (const win32::WIN32_FIND_DATAA& folder : sorted)
        text += std::string(folder.cFileName) + "\n";
    if (!SDL_SaveFile(orderPath.c_str(), text.data(), text.size()))
        SDL_Log("[CARS] %s could not be written: %s", orderPath.c_str(), SDL_GetError());
    else if (!known)
        SDL_Log("[CARS] the cars' order kept in %s: %zu folders", orderPath.c_str(), sorted.size());
}

static void checkCarArchives(std::string folder);

static void checkGameData(const char* root)
{
    const std::string folder(root ? root : ".");
    const bool fedata = hasEntry(folder, "fedata");
    const bool gamedata = hasEntry(folder, "gamedata");
    const bool install = hasEntry(folder, "install.win");
    if (fedata && gamedata && install)
    {
        SDL_Log("[DATA] %s", folder.c_str());
        nfs3hp::setHandlingFolder(folder);
        nfs3hp::setSubclassFolder(folder);
        nfs3hp::setCarStatsFolder(folder);
        nfs3hp::setCarRevFolder(folder);
        checkCarArchives(folder);
        return;
    }
    SDL_Log("[DATA] %s is not a game folder: %s missing", folder.c_str(),
            !fedata && !gamedata && !install ? "fedata/, gamedata/ and install.win"
            : !fedata ? (gamedata ? "fedata/" : "fedata/")
            : !gamedata ? "gamedata/"
            : "install.win");
    SDL_Log("[DATA] it holds fedata/, gamedata/, install.win and the four executables from nfs3hp/");
    SDL_Log("[DATA] copy FEDATA and GAMEDATA from your disc there; see TECHNICAL.md, Desktop (Linux)");
}

/* The entry names a car's archive holds.  The layout is the game's BIGF, the
 * same one tools/extract_viv.py and tools/car_perf.py read: "BIGF", its size,
 * then the entry count and each entry's offset and size big-endian before a
 * NUL-terminated name.  False when the file cannot be read, which the caller
 * takes as "nothing known" rather than "nothing there". */
static bool archiveEntries(const std::string& path, std::vector<std::string>& names)
{
    SDL_IOStream* file = SDL_IOFromFile(path.c_str(), "rb");
    if (!file)
        return false;
    /* "BIGF", the size, the count and where the first entry's data starts:
     * sixteen bytes before the first entry.  Reading twelve put every entry
     * four bytes early, so the names came out of the wrong bytes and a car
     * whose car.fce was there was reported without one. */
    unsigned char header[16];
    const size_t read = SDL_ReadIO(file, header, sizeof header);
    bool ok = read == sizeof header && std::memcmp(header, "BIGF", 4) == 0;
    const unsigned count = ok ? (unsigned(header[8]) << 24 | unsigned(header[9]) << 16
                              | unsigned(header[10]) << 8 | unsigned(header[11])) : 0;
    for (unsigned i = 0; ok && i != count; ++i)
    {
        unsigned char entry[8];
        if (SDL_ReadIO(file, entry, sizeof entry) != sizeof entry)
        {
            ok = false;
            break;
        }
        std::string name;
        char c;
        while (SDL_ReadIO(file, &c, 1) == 1 && c != '\0')
            name += c;
        names.push_back(name);
    }
    SDL_CloseIO(file);
    return ok;
}

/* Every car the game finds is loaded from its own archive, `<folder>/car.viv`,
 * and a folder without one is a car that cannot load: the game would read
 * through the null it got for the missing archive (tools/apply_car_archive_guard.py
 * is what keeps that from crashing).  So is an archive without `car.fce` in it:
 * every car and every traffic body keeps its model there, and one that does not
 * is drawn with no body at all (native_loading.cpp, modelWalkable, says when it
 * happens; this says which folder).  Naming the folders here is what turns
 * "a car I added is not in the list" into something to fix, so it is said
 * before the game starts rather than left to be worked out. */
static void checkCarArchives(std::string folder)
{
    if (folder.empty() || folder.back() != '/')
        folder += '/';
    const std::string carmodel = folder + "gamedata/carmodel/";
    struct Found
    {
        std::vector<std::string> noArchive;
        std::vector<std::string> noModel;
    } found;
    SDL_EnumerateDirectory(carmodel.c_str(), [](void* userdata, const char* dir, const char* entry) {
        Found& found = *static_cast<Found*>(userdata);
        if (entry[0] == '.')
            return SDL_ENUM_CONTINUE;
        const std::string car = std::string(dir) + entry;
        SDL_PathInfo info;
        if (!SDL_GetPathInfo(car.c_str(), &info) || info.type != SDL_PATHTYPE_DIRECTORY)
            return SDL_ENUM_CONTINUE;
        /* traffic is not a car: it holds one folder per body, each with its
         * own archive. */
        if (SDL_strcasecmp(entry, "traffic") == 0)
            return SDL_ENUM_CONTINUE;
        const std::string archive = car + "/car.viv";
        if (!SDL_GetPathInfo(archive.c_str(), nullptr))
        {
            found.noArchive.push_back(entry);
            return SDL_ENUM_CONTINUE;
        }
        std::vector<std::string> names;
        if (!archiveEntries(archive, names))
            return SDL_ENUM_CONTINUE;
        for (const std::string& name : names)
            if (SDL_strcasecmp(name.c_str(), "car.fce") == 0)
                return SDL_ENUM_CONTINUE;
        found.noModel.push_back(entry);
        return SDL_ENUM_CONTINUE;
    }, &found);
    if (!found.noArchive.empty())
    {
        SDL_Log("[DATA] %zu car folder%s without car.viv, and so not loaded:", found.noArchive.size(),
                found.noArchive.size() == 1 ? "" : "s");
        for (const std::string& car : found.noArchive)
            SDL_Log("[DATA]   gamedata/carmodel/%s", car.c_str());
        SDL_Log("[DATA] every car is loaded from its <folder>/car.viv; tools/extract_viv.py unpacks the disc's");
    }
    if (!found.noModel.empty())
    {
        SDL_Log("[DATA] %zu car archive%s without a model (car.fce), and so drawn with no body:",
                found.noModel.size(), found.noModel.size() == 1 ? "" : "s");
        for (const std::string& car : found.noModel)
            SDL_Log("[DATA]   gamedata/carmodel/%s/car.viv", car.c_str());
        SDL_Log("[DATA] a car.viv holds carp.txt, car.fce and the car's art; tools/extract_viv.py unpacks the disc's");
    }
}

/* Where the game keeps its settings, as the file it reads at the front end. */
static bool settingsPath(const std::string& root, std::string& path)
{
    for (const char* name : { "fedata/config/config.dat", "FEDATA/CONFIG/CONFIG.DAT" })
    {
        path = root + name;
        if (SDL_GetPathInfo(path.c_str(), nullptr))
            return true;
    }
    return false;
}

/* A desktop with no pad attached drives on the keyboard, and says so by having
 * the arrows bound to the car.  A settings file written by another build of the
 * port need not: a control set for a pad binds player one's steering and pedals
 * to the first pad's axes, which on a machine with no pad is a stick that is
 * always centred and a pedal that is never pressed -- a car that does not move
 * however many keys are pressed.  So the four driving entries of the two tables
 * player one uses go back to the keys the game itself gives them, before the
 * front end reads the file.
 *
 * Only when it is an axis that is bound and no pad is attached: a file that
 * binds keys already, and a machine with a pad plugged in, are left alone.
 *
 * The settings are 0x20f0 bytes at 0x6fbb40 in the game, and its tables are at
 * 0x16CC (one player) and 0x1700 (split screen's first player), thirteen
 * dwords each, in this order: steer right, steer left, accelerate, brake, then
 * the nine functions that stay keys.  A key's dword is 4 | scan code << 8 |
 * character << 24; an axis's low byte is 1.  The arrows' scan codes are their
 * Win32 virtual-key codes' -- 0x4D right, 0x4B left, 0x48 up, 0x50 down -- as
 * ControlProfile.java writes them. */
/* The keyboard's brake by default: X (character 'X' << 24, scan code 0x2d << 8,
 * a key's 4), as the game's own defaults have it once patched
 * (keyboardBrakeOnX). */
constexpr x86::reg32 kBrakeX = 0x58002d04;

static void keyboardDrivingIfNoPad(const std::string& root)
{
    int pads = 0;
    if (SDL_JoystickID* ids = SDL_GetJoysticks(&pads))
        SDL_free(ids);
    if (pads > 0)
        return;

    std::string path;
    if (!settingsPath(root, path))
        return;
    size_t size = 0;
    void* loaded = SDL_LoadFile(path.c_str(), &size);
    if (!loaded)
        return;
    if (size != 0x20f0)
    {
        SDL_free(loaded);
        return;
    }

    struct { x86::reg32 offset, steerRight, steerLeft, accelerate, brake; } tables[] = {
        { 0x16CC, 0x4D04, 0x4B04, 0x4804, kBrakeX },  // one player
        { 0x1700, 0x4D04, 0x4B04, 0x4804, kBrakeX },  // split screen, first player
    };
    auto* bytes = static_cast<unsigned char*>(loaded);
    bool changed = false;
    for (const auto& table : tables)
    {
        x86::reg32* entries = reinterpret_cast<x86::reg32*>(bytes + table.offset);
        // Low byte 1 is an axis; anything else already names a key.
        if ((entries[0] & 0xff) != 1)
            continue;
        entries[0] = table.steerRight;
        entries[1] = table.steerLeft;
        entries[2] = table.accelerate;
        entries[3] = table.brake;
        changed = true;
    }
    if (changed)
    {
        if (SDL_SaveFile(path.c_str(), bytes, size))
            SDL_Log("[SETTINGS] no pad attached: the arrows steer and work the pedals (%s)", path.c_str());
        else
            SDL_Log("[SETTINGS] no pad attached, and %s could not be rewritten: %s", path.c_str(), SDL_GetError());
    }
    SDL_free(loaded);
}

/* The cars chosen in the settings, kept when cars come and go.
 *
 * config.dat keeps a car as its number -- its place in gamedata/carmodel's
 * order (carFolderOrder), the traffic folder left out, which the scan skips by
 * name (sub_439d90, "traffic" at 0x5376d0) -- for each player's car and for
 * the opponents' when they are set to one car.  A car taken out moves every
 * one after it down a place, so a saved number then named another car, or one
 * past the end of the list.  So before the game reads the file, each of them
 * is looked up by the folder it named last time (carorder.txt, as the last run
 * left it) and set to where that folder is now; a folder that is gone, or a
 * number that names nothing, is set to the first of kFallbackCars installed
 * (else the first car), and the opponents' to any car of their class.  The
 * order is worked out by carFolderOrder itself, which writes carorder.txt as
 * the game's own listing would a moment later. */
namespace savedcars
{
constexpr std::size_t kSettingsSize = 0x20f0;      // the settings, 0x6fbb40 in the game
constexpr std::size_t kPlayerCars[] = { 0x177c, 0x17e8 };   // 0x6fd2bc, 0x6fd328: each player's car
constexpr std::size_t kOpponentCar = 0x1994;       // 0x6fd4d4: 0 to 3 a class, 4 and up one car (less 4)
constexpr std::int32_t kOpponentCarBase = 4;
constexpr std::int32_t kOpponentAnyCar = 0;
constexpr const char* kSkipped = "traffic";        // not a car: the scan's own exception
constexpr const char* kFallbackCars[] = { "diab", "f355", "cout", "corv" };   // retail cars, in this order
}  // namespace savedcars

static std::vector<std::string> carNumbering(const std::vector<std::string>& folders)
{
    std::vector<std::string> cars;
    for (const std::string& folder : folders)
        if (lowerCase(folder) != savedcars::kSkipped)
            cars.push_back(lowerCase(folder));
    return cars;
}

static void keepSavedCars(const std::string& root)
{
    using namespace savedcars;
    const std::string gamedata = root + "gamedata";
    const std::string carmodel = gamedata + "/carmodel";
    // Last run's numbering, before carFolderOrder rewrites the file.
    std::vector<std::string> before;
    size_t size = 0;
    if (char* text = static_cast<char*>(SDL_LoadFile((gamedata + "/carorder.txt").c_str(), &size)))
    {
        std::string all(text, size);
        SDL_free(text);
        size_t start = 0;
        while (start < all.size())
        {
            size_t end = all.find('\n', start);
            if (end == std::string::npos)
                end = all.size();
            std::string line = all.substr(start, end - start);
            while (!line.empty() && (line.back() == '\r' || line.back() == ' ' || line.back() == '\t'))
                line.pop_back();
            const size_t first = line.find_first_not_of(" \t");
            if (first != std::string::npos && line[first] != '#')
                before.push_back(line.substr(first));
            start = end + 1;
        }
    }
    // This run's, as the game will number them.
    std::vector<win32::WIN32_FIND_DATAA> files;
    SDL_EnumerateDirectory((carmodel + "/").c_str(), [](void* userdata, const char* dir, const char* entry) {
        auto& files = *static_cast<std::vector<win32::WIN32_FIND_DATAA>*>(userdata);
        if (entry[0] == '.')
            return SDL_ENUM_CONTINUE;
        SDL_PathInfo info;
        if (!SDL_GetPathInfo((std::string(dir) + entry).c_str(), &info) || info.type != SDL_PATHTYPE_DIRECTORY)
            return SDL_ENUM_CONTINUE;
        win32::WIN32_FIND_DATAA found = {};
        found.dwFileAttributes = 16;
        SDL_strlcpy(found.cFileName, entry, sizeof found.cFileName);
        files.push_back(found);
        return SDL_ENUM_CONTINUE;
    }, &files);
    if (files.empty())
        return;
    carFolderOrder(carmodel, files);
    std::vector<std::string> folders;
    for (const win32::WIN32_FIND_DATAA& file : files)
        folders.push_back(file.cFileName);
    const std::vector<std::string> was = carNumbering(before), now = carNumbering(folders);

    std::string path;
    if (!settingsPath(root, path))
        return;
    void* loaded = SDL_LoadFile(path.c_str(), &size);
    if (!loaded)
        return;
    if (size != kSettingsSize)
    {
        SDL_free(loaded);
        return;
    }
    auto* bytes = static_cast<unsigned char*>(loaded);
    auto placeOf = [&](const std::string& folder) -> std::int32_t {
        for (size_t i = 0; i < now.size(); ++i)
            if (now[i] == lowerCase(folder))
                return std::int32_t(i);
        return -1;
    };
    std::int32_t fallback = 0;
    for (const char* car : kFallbackCars)
        if (placeOf(car) >= 0)
        {
            fallback = placeOf(car);
            break;
        }
    // A car's number as it is now: by its folder, or -1 when it is gone.
    auto moved = [&](std::int32_t number, std::string& folder) -> std::int32_t {
        folder.clear();
        if (number >= 0 && size_t(number) < was.size())
        {
            folder = was[size_t(number)];
            return placeOf(folder);
        }
        return number >= 0 && size_t(number) < now.size() ? number : -1;
    };
    bool changed = false;
    for (const size_t offset : kPlayerCars)
    {
        std::int32_t number;
        std::memcpy(&number, bytes + offset, 4);
        std::string folder;
        std::int32_t to = moved(number, folder);
        if (to < 0)
        {
            to = fallback;
            SDL_Log("[CARS] the settings' car %d (%s) is not installed: now %s", int(number),
                    folder.empty() ? "past the list" : folder.c_str(), now.empty() ? "?" : now[size_t(to)].c_str());
        }
        else if (to != number)
            SDL_Log("[CARS] the settings' car %s moved from %d to %d", folder.c_str(), int(number), int(to));
        if (to != number)
        {
            std::memcpy(bytes + offset, &to, 4);
            changed = true;
        }
    }
    {
        std::int32_t setting;
        std::memcpy(&setting, bytes + kOpponentCar, 4);
        // 4 to 10 are the sub-class rows; a car chosen by an older version has no row now.
        if (setting >= kOpponentCarBase + nfs3hp::kSubclasses)
        {
            SDL_Log("[CARS] the opponents' setting %d is not a row of the list now: any car instead", int(setting));
            const std::int32_t next = kOpponentAnyCar;
            std::memcpy(bytes + kOpponentCar, &next, 4);
            changed = true;
        }
    }
    if (changed && !SDL_SaveFile(path.c_str(), bytes, size))
        SDL_Log("[CARS] %s could not be rewritten: %s", path.c_str(), SDL_GetError());
    SDL_free(loaded);
}
#endif

/* The car menus' lists are described in the game's data by five records,
 * 20 bytes each from 0x5564ac: the choice a list drives, its name, then the
 * three per-car tables it shows -- each car's name text id, whether it is
 * offered, and its colour (car_arrays.h).  The entries are drawn through
 * those three pointers, so moving the tables to make room for more than fifty
 * cars (tools/apply_car_arrays.py) left all five lists -- cars, car2,
 * carShowcase, carCompare1 and carCompare2 -- pointing at the addresses the
 * game used to keep them at, which no longer hold anything: the Player Car row
 * read text 0 of the language's -- the game's own "BAD TEXT INDEX 0" line --
 * and the car lists scrolled through nothing.  Those pointers are data, out of
 * the reach of the code patches, so they are repointed here. */
/* The keyboard brakes on X by default: the game's defaults (the one player's
 * set at 0x490430, data in the code; the brake its fourth dword) had the down
 * arrow.  "Reset to Defaults" on the Controllers screen and a new settings
 * file take it from there; a settings file already written keeps its own. */
static void keyboardBrakeOnX(win32::WinApplication& app)
{
    if (app.getMemory<x86::reg32>(0x490430 + 12) == 0x5004)
        app.getMemory<x86::reg32>(0x490430 + 12) = 0x58002d04;
}

static void patchCarListDescriptors(win32::WinApplication& app)
{
    const x86::reg32 lists[] = { 0x5564ac, 0x5564c0, 0x5564d4, 0x5564e8, 0x5564fc };
    for (const x86::reg32 list : lists)
    {
        NFS2_ASSERT(app.getMemory<x86::reg32>(list + 8) == 0x554fa8);
        NFS2_ASSERT(app.getMemory<x86::reg32>(list + 12) == 0x55500a);
        NFS2_ASSERT(app.getMemory<x86::reg32>(list + 16) == 0x55506c);
        app.getMemory<x86::reg32>(list + 8) = nfs3hp::kCarArrayA;
        app.getMemory<x86::reg32>(list + 12) = nfs3hp::kCarArrayB;
        app.getMemory<x86::reg32>(list + 16) = nfs3hp::kCarArrayE;
    }

    /* The opponent list ("opcars", 0x556510) names the same kind of three
     * tables -- a row's text id, whether it is offered, and its colour -- and
     * is a table of its own now: None, the classes, the sub-classes. */
    const x86::reg32 opcars = 0x556510;
    NFS2_ASSERT(app.getMemory<x86::reg32>(opcars + 8) == 0x555130);
    NFS2_ASSERT(app.getMemory<x86::reg32>(opcars + 12) == 0x55519a);
    NFS2_ASSERT(app.getMemory<x86::reg32>(opcars + 16) == 0x555204);
    app.getMemory<x86::reg32>(opcars + 8) = nfs3hp::kOpponentText;
    app.getMemory<x86::reg32>(opcars + 12) = nfs3hp::kOpponentOffered;
    app.getMemory<x86::reg32>(opcars + 16) = nfs3hp::kOpponentColour;
    nfs3hp::installOpponentRows(&app);
}

#ifndef _WIN32
/* A crash that says where it was.  The frames name the function that faulted,
 * and for a fault in the game's own code that is the `sub_xxxx` standing for
 * it, which is what there is to go on when no core is kept.
 * NFS_CRASH_GUARD=0 turns it off.  Nothing is recovered: the frames are written
 * to stderr, and the process ends as it would have. */
static volatile sig_atomic_t g_crashing = 0;

static void crashGuard(int signal, siginfo_t* info, void*)
{
    if (g_crashing)
        _exit(128 + signal);
    g_crashing = 1;
    char text[1024];
    int at = SDL_snprintf(text, sizeof text,
                          "\n[CRASH] signal %d (%s) at %p\n",
                          signal,
                          signal == SIGSEGV ? "SIGSEGV" : signal == SIGBUS ? "SIGBUS"
                          : signal == SIGFPE ? "SIGFPE" : signal == SIGILL ? "SIGILL" : "SIGABRT",
                          info ? info->si_addr : nullptr);
#if defined(__GLIBC__)
    void* frames[40];
    const int count = backtrace(frames, 40);
    at += SDL_snprintf(text + at, sizeof text - std::size_t(at), "[CRASH] %d native frames (offsets from the binary):\n", count);
    char** names = backtrace_symbols(frames, count);
    for (int i = 0; i < count && at < int(sizeof text) - 80; ++i)
    {
        at += SDL_snprintf(text + at, sizeof text - std::size_t(at), "[CRASH]   %s\n",
                           names ? names[i] : "?");
    }
#endif
    if (at > 0)
        (void)!write(2, text, std::size_t(at));
    _exit(128 + signal);
}

static void installCrashGuard()
{
    const char* off = SDL_getenv("NFS_CRASH_GUARD");
    if (off && *off == '0')
        return;
    struct sigaction action = {};
    action.sa_sigaction = crashGuard;
    action.sa_flags = SA_SIGINFO | SA_ONSTACK | SA_RESETHAND;
    sigemptyset(&action.sa_mask);
    for (const int signal : { SIGSEGV, SIGBUS, SIGFPE, SIGILL, SIGABRT })
        sigaction(signal, &action, nullptr);
}
#endif

int main(int argc, char* argv[])
{
    std::string dataRoot;
#ifdef __ANDROID__
    /* There is no argv[1]/argv[2] on Android and argv[0] carries no directory
     * (SDL synthesizes it), so getExeDirectory()'s fallback would resolve to
     * the process cwd, not the app's data.  SDL_GetAndroidExternalStoragePath()
     * is Context.getExternalFilesDir() -- app-private but world-readable, which
     * is where the first-run import screen (M3) copies fedata/gamedata/drivers
     * into.  There is no separate "CD" location on Android: both point here. */
    NFS2_USE(argc);
    NFS2_USE(argv);
    const char* dataPath = SDL_GetAndroidExternalStoragePath();
    NFS2_ASSERT(dataPath);
    win32::File::setDataDirectory(dataPath);
    win32::File::setCdDirectory(dataPath);
    dataRoot = dataPath;
#else
    if (argc >= 3)
    {
        win32::File::setDataDirectory(argv[1]);
        win32::File::setCdDirectory(argv[2]);
        checkGameData(argv[1]);
        dataRoot = argv[1];
    }
    else if (argc == 2)
    {
        win32::File::setDataDirectory(argv[1]);
        win32::File::setCdDirectory(argv[1]);
        checkGameData(argv[1]);
        dataRoot = argv[1];
    }
    else
    {
        std::string exeDir = getExeDirectory(argv[0]);
        win32::File::setDataDirectory(exeDir.c_str());
        win32::File::setCdDirectory(exeDir.c_str());
        checkGameData(exeDir.c_str());
        dataRoot = exeDir;
    }
    if (dataRoot.empty() || dataRoot.back() != '/')
        dataRoot += '/';
#endif
    /* The switches: `nfs3hp.ini` beside the game data, set one and all, before
     * anything asks the environment for one (native_settings.cpp). */
#ifndef _WIN32
    installCrashGuard();
#endif
    nfs3hp::settingsLoad(dataRoot);
    win32::FileEnumerator::setListingOrder(carFolderOrder);
    /* NFS_EXHAUSTS_TRACE: every car's exhausts, and the colour its flames burn,
     * read and said before the game starts (native_exhausts.cpp) -- so a file
     * the marking tool wrote can be checked without driving a lap. */
    if (SDL_getenv("NFS_EXHAUSTS_TRACE"))
        nfs3hp::loadCarExhausts();
    /* Tracks past the game's nine: their folders read, and the file layer told
     * where a race on one finds its files (native_track_imports.cpp). */
    nfs3hp::tracks::installImportedTracks();
    nfs3hp::installMenuData();
    /* The game pumps its message queue from a guest thread, which is not
     * the thread SDL considers "main" on Android.  SDL only warns about
     * it, but the warning is a modal dialog that has to be dismissed on
     * every single launch.  Suppress the dialog rather than the check:
     * nothing downstream depends on it, and a real fix means moving the
     * pump onto the SDL main thread, which is a much larger change. */
    SDL_SetHint(SDL_HINT_ASSERT, "always_ignore");
    /* No poll sentinels.  On Android SDL_WaitEvent spins with them: each round
     * of its wait pumps events, the pump puts a sentinel on the queue, and
     * anything put on the queue wakes the waiter -- which is itself.  The
     * game's message pump waits in SDL_WaitEvent for good (GetMessageA), so a
     * profile showed that thread taking most of a core, polling joysticks and
     * the clock without end, and the heat of it pulling the big cores' clock
     * down.  Nothing in the port asks for sentinels: SDL_PollEvent is not
     * used, and the pump wants real events only.  The pads are updated once a
     * frame instead (Gamepad::update). */
    SDL_SetHint(SDL_HINT_POLL_SENTINEL, "0");
    /* Without this the game starts in portrait on Android, and the manifest
     * cannot stop it: SDLActivity.setOrientationBis() calls
     * setRequestedOrientation() at runtime and overrides screenOrientation.
     * It derives what to allow from SDL_HINT_ORIENTATIONS, and with the hint
     * unset it decides nothing is explicitly allowed, which for a resizable
     * window means SCREEN_ORIENTATION_FULL_USER -- i.e. whatever the system
     * auto-rotate setting says.  The game is landscape only; NFS_ORIENTATION
     * just picks whether it may turn over: "auto" allows both landscape
     * directions, anything else pins one.  The hint has to agree with the
     * activity's requested orientation, because setOrientationBis derives the
     * request from the hint and would otherwise undo it. */
    {
        /* SDL maps LandscapeLeft to SCREEN_ORIENTATION_LANDSCAPE and
         * LandscapeRight to its reverse, so naming one of them here is what
         * pins that direction; naming both hands the choice to the sensor. */
        const char* orientation = SDL_getenv("NFS_ORIENTATION");
        const bool autoRotate = orientation && SDL_strcasecmp(orientation, "auto") == 0;
        const bool reversed = orientation && SDL_strcasecmp(orientation, "landscape_reverse") == 0;
        SDL_SetHint(SDL_HINT_ORIENTATIONS,
                    autoRotate ? "LandscapeLeft LandscapeRight"
                    : reversed ? "LandscapeRight" : "LandscapeLeft");
    }
    /* Name the application before SDL initialises, so it is what the desktop's
     * mixer lists and remembers (see the role hint below for why the name has
     * to be unique). */
    SDL_SetAppMetadata("NFS III: Hot Pursuit", "port", "org.nfs3recompiled.nfs3hp");
#if defined(__linux__) && !defined(__ANDROID__)
    /* A PipeWire session manager remembers each stream's volume under a key
     * built from the first of media.role, application.id and application.name
     * it finds (wireplumber's node/state-stream.lua formKey), and SDL always
     * sets media.role -- "Game" unless told otherwise.  Every SDL game on the
     * machine therefore shared the single "Game" bucket, and a stale 13% in it
     * made this port play 17 dB quieter than every other application while its
     * own mix was already peaking at full scale.  A role that names the port
     * gives it a bucket of its own: the mixer starts it at 100% and remembers
     * what the user sets for this port alone. */
    SDL_SetHint(SDL_HINT_AUDIO_DEVICE_STREAM_ROLE, "Game.nfs3hp");
#endif
    /* SDL_INIT_GAMEPAD is what turns raw joysticks into the mapped
     * SDL_EVENT_GAMEPAD_* stream window.cpp translates into keystrokes. */
#ifdef NFS_RELEASE
    /* A release writes nothing to the log: every line below critical -- the
     * port's diagnostics and SDL's own -- is dropped before it is formatted. */
    SDL_SetLogPriorities(SDL_LOG_PRIORITY_CRITICAL);
#endif
    SDL_Init(SDL_INIT_EVENTS|SDL_INIT_VIDEO|SDL_INIT_AUDIO|SDL_INIT_JOYSTICK|SDL_INIT_GAMEPAD);
    /* Window::getMessage consumes key, text, quit and its own registered user
     * events; everything else falls through its switch and is thrown away.  The
     * pad is read by polling its state (Gamepad::update), never from
     * events.  Leaving those event types enabled meant a connected controller,
     * reporting at its native rate, kept the queue non-empty -- so SDL_WaitEvent
     * never actually blocked and the message pump ran SDL_PumpEvents thousands
     * of times a second for nothing.  A simpleperf profile showed that thread
     * burning most of a core inside SDL with zero game code on it. */
    SDL_SetJoystickEventsEnabled(false);
    SDL_SetGamepadEventsEnabled(false);
#ifndef __ANDROID__
    keyboardDrivingIfNoPad(dataRoot);
    keepSavedCars(dataRoot);
#endif
    {
        /* nfs3.exe's own version resource (StringFileInfo 040904b0,
         * FileVersion): the version a network race checks between machines. */
        win32::version::setFileVersion("27, 2.0");
        nfs3hp::Application app("nfs3.exe");
        app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "3D Device Description", new win32::RegistryValue("3Dfx Voodoo 2"));
        app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "3D Card", new win32::RegistryValue("3Dfx Voodoo 2"));
        //app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "Thrash Driver", new win32::RegistryValue("softtri"));
        app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "Thrash Driver", new win32::RegistryValue("voodoo2"));
        app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "Group", new win32::RegistryValue("3Dfx"));
        app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "D3D Device", new win32::RegistryValue(x86::reg32(0)));
        app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "Triple Buffer", new win32::RegistryValue(x86::reg32(0)));
        //app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "Hardware Acceleration", new win32::RegistryValue(x86::reg32(0)));
        app.addRegistryKey(win32::HKEY_LOCAL_MACHINE, "SOFTWARE\\Electronic Arts\\Need For Speed III", "Hardware Acceleration", new win32::RegistryValue(x86::reg32(1)));

        patchCarListDescriptors(app);
        keyboardBrakeOnX(app);

        /* Car detail is chosen by distance alone -- there is no per-car role
         * anywhere in the selection.  The table at 0x55fdf4 holds four floats
         * per "cardetail" setting: three level-of-detail switch distances and a
         * cull distance, and level 0 (High) switches away from the detailed
         * model at 30 while culling only at 300.  The player's car sits inside
         * 30 under every chase camera, which is the whole reason it alone looks
         * detailed; opponents, traffic and the second player drop a level as
         * soon as they are further away than that.
         *
         * Holding the detailed model out to the cull distance makes every car
         * match the player's.  It costs emulated CPU rather than GPU -- Glide
         * takes screen-space vertices, so the game transforms all that geometry
         * itself -- so NFS_CAR_DETAIL_FULL=0 restores the original distances,
         * budget and texture sizes without a rebuild.  Only the High row is
         * touched: Medium and Low stay as they were, and the cull distance
         * itself is left alone so the draw distance does not change. */
        if (nfs3hp::fullCarDetail())
        {
            /* Twice the cull distance rather than the distance itself: split
             * screen scales the three switch distances by 0.75, and the rear-view
             * mirror scales them and the cull distance by 0.6 (sub_4bb5d0), both
             * at once in a split-screen mirror.  Twice the cull distance stays at
             * or beyond the cull distance under all of those, so a car is either
             * on the detailed model or not drawn at all, in every view.  Held at
             * just the cull distance, split screen drew every car beyond 225 as
             * the tiny box. */
            const x86::reg32 highRow = 0x55fdf4;
            const float cull = app.getMemory<float>(highRow + x86::reg32(12));
            for (x86::reg32 level = 0; level < 3; ++level)
                app.getMemory<float>(highRow + level * 4) = cull * 2.0f;
            /* The distances alone did not do it.  Once every car has its level,
             * sub_4bbad0 charges each car it will draw 4 minus that level against
             * a budget per setting -- 10, 8 and 6 in the table at 0x4b7a50 -- and
             * while over, drops the furthest car at medium to low, or failing that
             * the furthest detailed car to medium.  It never touches the car the
             * view follows and never goes below low.  The player's car spends 4
             * of High's 10, so with three other cars in view all of them end up
             * on the low model, whose wheels are part of the body and do not turn,
             * however close they are: detail that fell with the number of cars
             * and, of all places, up close.  The game copies the table on every
             * call, so lifting High's budget here is enough. */
            const x86::reg32 budgetTable = 0x4b7a50;
            app.getMemory<x86::reg32>(budgetTable) = 0x7fffffff;
            /* Every car loads the player's 256x256 texture as well (the patched
             * sub_4b7d30), up to four times the atlas room each.  A 4096 atlas
             * takes about 90 MB of graphics memory, so only where memory is to
             * spare; elsewhere a texture that does not fit is kept a mip level
             * smaller rather than dropped. */
            if (SDL_GetSystemRAM() >= 3072)
                win32::glide2x::setPreferredAtlasSize(4096);
        }
        /* The native THRASH driver draws through a renderer of its own, with
         * no Voodoo2 emulated under it (native_thrash.cpp). */
        win32::glide2x::useThrashRenderer(nfs3hp::thrashRendererWanted());
        const char* detailTrace = SDL_getenv("NFS_CAR_DETAIL_TRACE");
        s_traceCarDetail = detailTrace && *detailTrace && *detailTrace != '0';
        const char* pointerTrace = SDL_getenv("NFS_POINTER_TRACE");
        s_tracePointer = pointerTrace && *pointerTrace && *pointerTrace != '0';
        const char* tickTrace = SDL_getenv("NFS_TICK_TRACE");
        s_traceTicks = tickTrace && *tickTrace && *tickTrace != '0';
        const char* carTrace = SDL_getenv("NFS_CAR_TRACE");
        s_traceCars = carTrace && *carTrace && *carTrace != '0';
        const char* inputTrace = SDL_getenv("NFS_INPUT_TRACE");
        s_traceInput = inputTrace && *inputTrace && *inputTrace != '0';
        /* NFS_FPU_SINGLE=0: races without the x87's single-precision rounding
         * (FPU::s_singlePrecision), for comparing frame rates with and without. */
        const char* single = SDL_getenv("NFS_FPU_SINGLE");
        if (single && SDL_strcmp(single, "0") == 0)
            x86::FPU::s_singlePrecision = 4;
        SDL_Log("[FPU] single-precision rounding where the game asks for it: %s", x86::FPU::s_singlePrecision == 0 ? "on" : "off");
#ifdef WITH_PEDANTIC_FPU
        SDL_Log("[FPU] x87 arithmetic: 80 bits, exact (src/lib/x87soft.cpp); races at %s precision",
                nfs3hp::extendedRaces() ? "extended, as the Modern Patch" : "single, as the original");
#else
        SDL_Log("[FPU] x87 arithmetic: doubles; races at %s precision",
                nfs3hp::extendedRaces() ? "extended (53 bits), as the Modern Patch" : "single, as the original");
#endif
        s_touchMutex = SDL_CreateMutex();
#ifndef __ANDROID__
        loadTouchScript();
#endif
        win32::glide2x::setSwapObserver(onSwap);
        win32::glide2x::setSwapGuestObserver(onSwapGuest);
        nfs3hp::feedbackInstall(&app, feedbackMayOpen);
        SDL_AddEventWatch(backgroundWatch, static_cast<win32::WinApplication*>(&app));
#ifndef __ANDROID__
        SDL_AddEventWatch(movieKeyWatch, nullptr);
        win32::Mouse::setPlacedByPosition(true);
        SDL_AddEventWatch(desktopMouseWatch, nullptr);
#endif

        /* The screen sizes the Graphics menu offers.  The Voodoo2 driver's mode
         * table (0xa92018, 40 bytes a mode: width, height, depth, LFB format,
         * available, then the colour and aux buffer counts sub_a83ac0 works out
         * from the card's memory) holds entries the card never offered, and the
         * last three are sizes no card could open -- 1280x1200, 1600x1200,
         * 400x300 -- so they and the unused 512x256 before them carry the
         * widescreen modes instead, each under a resolution id of the port's
         * own in the table THRASH_setvideomode hands grSstWinOpen (0xa922e8):
         * 1280x720, 1600x900, 1920x1080, then Dynamic Fullscreen last, the
         * order the menu lists them in (dynamicFullscreenStart).  The Graphics menu lists them once
         * tools/apply_widescreen.py lets a 16:9 mode through sub_4bed90, which
         * still applies every other test of its own: 16 bits, at least two
         * colour buffers, and within the driver's memory limit, which at 8 MB
         * leaves 1920x1080 about fifty kilobytes to spare.  The driver's data is
         * in place from construction on -- LoadLibrary does not copy it again --
         * so this sticks.  NFS_WIDESCREEN=0 leaves the three entries alone. */
        const char* widescreen = SDL_getenv("NFS_WIDESCREEN");
        if (!widescreen || SDL_strcmp(widescreen, "0") != 0)
        {
            static const struct { x86::reg32 entry, width, height, resolution; } kWide[] = {
                { 12, 1280, 720, win32::glide2x::kResolution1280x720 },
                { 14, 1600, 900, win32::glide2x::kResolution1600x900 },
                { 15, 1920, 1080, win32::glide2x::kResolution1920x1080 },
            };
            for (const auto& wide : kWide)
            {
                const x86::reg32 mode = 0xa92018 + wide.entry * 40;
                app.getMemory<x86::reg32>(mode) = wide.width;
                app.getMemory<x86::reg32>(mode + 4) = wide.height;
                app.getMemory<x86::reg32>(mode + 16) = 1;
                app.getMemory<x86::reg32>(0xa922e8 + wide.entry * 4) = wide.resolution;
            }
            nfs3hp::dynamicFullscreenStart(&app);
        }
        /* 512x384, the one size the list held below the game's own 640x480.  A
         * phone has pixels to spare and every menu is drawn for 640x480, so it
         * leaves the table the same way the widescreen modes join it: by the
         * available flag. */
        app.getMemory<x86::reg32>(0xa92018 + 6 * 40 + 16) = 0;

#ifndef __ANDROID__
        // Headless driver metadata regression: exercise the real recompiled queries.
        if (SDL_getenv("NFS_CHECK_GLIDE_MODES")) {
            for (const auto entry : {0x504e00u, 0xa83c60u}) {
                x86::CPU cpu{};
                app.runThread(cpu, entry);
                const auto table = app.getMemory<x86::reg32>(cpu.eax + 0x40);
                const auto count = app.getMemory<x86::reg32>(cpu.eax + 0x3c);
                if (count != 16) return 2;
                for (unsigned i = 1; i <= count; ++i) {
                    const auto* mode = &app.getMemory<x86::reg32>(table + i*40);
                    if (mode[2] != 32 || mode[3] != 4) return 3;
                    SDL_Log("[OUTPUT32] driver=%x id=%u %ux%ux%u LFB-format=%u available=%u buffers=%u",
                            entry, i, mode[0], mode[1], mode[2], mode[3], mode[4], mode[5]);
                }
                // Repeat query, including the cached descriptor path.
                app.runThread(cpu, entry);
                if (app.getMemory<x86::reg32>(table + 40 + 8) != 32) return 4;
            }
            SDL_Log("[OUTPUT32] PASS: both drivers and cached queries");
        } else
#endif
        app.execute();
    }
    SDL_Quit();
    return 0;
}

#ifdef __ANDROID__
/* The overlay's keyboard button, both ways.  It goes through SDL rather than
 * SDLActivity.showTextInput() because showing the Android keyboard is only half
 * of it: SDL_SendKeyboardText drops every character while text input is
 * inactive, so a keyboard raised behind SDL's back deletes (backspace is a key
 * event, ungated) but types nothing.  Starting and stopping through SDL also
 * raises the shown/hidden events the renderer listens to, so the picture rises
 * and drops on its own.
 *
 * Called on the Android UI thread; so is SDL's own SDL_StopTextInput from
 * SDLDummyEdit.onKeyPreIme when the system back key closes the keyboard. */
static SDL_Window* keyboardWindow()
{
    SDL_Window* window = SDL_GetKeyboardFocus();
    if (!window)
    {
        int count = 0;
        SDL_Window* const* windows = SDL_GetWindows(&count);
        if (count > 0)
            window = windows[0];
    }
    return window;
}

extern "C" JNIEXPORT void JNICALL
Java_dev_nfs3hp_port_NFS3Activity_nativeToggleKeyboard(JNIEnv*, jclass)
{
    SDL_Window* window = keyboardWindow();
    if (!window)
        return;

    if (SDL_TextInputActive(window))
        SDL_StopTextInput(window);
    else
        SDL_StartTextInput(window);
}
/* Whether the keyboard the overlay's button raises is up, as SDL has it -- the
 * system back key closes it rather than leaving the screen it types into. */
extern "C" JNIEXPORT jboolean JNICALL
Java_dev_nfs3hp_port_NFS3Activity_nativeKeyboardActive(JNIEnv*, jclass)
{
    SDL_Window* window = keyboardWindow();
    return window && SDL_TextInputActive(window) ? JNI_TRUE : JNI_FALSE;
}
/* A finger on the game's picture: where it is, in window pixels, and whether it
 * presses, only points, or lets go.  The overlay takes its own buttons first,
 * and TouchPointer.java decides when a finger presses; what reaches here is
 * what the game's pointer does (see pointerTick).  Called on the Android UI
 * thread. */
extern "C" JNIEXPORT void JNICALL
Java_dev_nfs3hp_port_NFS3Activity_nativeScreenTouch(JNIEnv*, jclass, jint action, jfloat x, jfloat y)
{
    queueScreenTouch(int(action), float(x), float(y));
}
extern "C" JNIEXPORT jboolean JNICALL
Java_dev_nfs3hp_port_NFS3Activity_nativeMoviePlaying(JNIEnv*, jclass)
{
    return nfs3hp::s_moviePlaying.load(std::memory_order_acquire) ? JNI_TRUE : JNI_FALSE;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_dev_nfs3hp_port_NFS3Activity_nativeSkipMovie(JNIEnv*, jclass)
{
    return nfs3hp::requestMovieSkip() ? JNI_TRUE : JNI_FALSE;
}
/* A finger on the touchpad (TouchpadPointer.java): how far it slid, in window
 * pixels, and whether it holds the button, bit 0.  Called on the Android UI
 * thread. */
extern "C" JNIEXPORT void JNICALL
Java_dev_nfs3hp_port_NFS3Activity_nativeTouchpad(JNIEnv*, jclass, jfloat dx, jfloat dy, jint buttons)
{
    queueTouchpad(float(dx), float(dy), int(buttons));
}
/* A real mouse, or a touchpad Android drives as one: where its pointer is, in
 * window pixels, and which buttons are down -- bit 0 left, 1 right, 2 middle.
 * Called on the Android UI thread. */
extern "C" JNIEXPORT void JNICALL
Java_dev_nfs3hp_port_NFS3Activity_nativeMousePointer(JNIEnv*, jclass, jfloat x, jfloat y, jint buttons)
{
    queueMouse(float(x), float(y), int(buttons));
}
/* Which physical pad is Gamepad 1 and which is Gamepad 2, resolved by the
 * launcher's rules (GamepadSlots.java) and sent again whenever Android attaches
 * or detaches an input device.  Called on the Android UI thread; the slots
 * themselves are only touched on the game thread, on the next frame. */
extern "C" JNIEXPORT void JNICALL
Java_dev_nfs3hp_port_NFS3Activity_nativeSetGamepadSlots(JNIEnv* env, jclass, jstring first, jstring second)
{
    const char* a = first ? env->GetStringUTFChars(first, nullptr) : nullptr;
    const char* b = second ? env->GetStringUTFChars(second, nullptr) : nullptr;
    win32::Gamepad::setSlotDescriptors(a, b);
    if (a)
        env->ReleaseStringUTFChars(first, a);
    if (b)
        env->ReleaseStringUTFChars(second, b);
}
#endif

namespace nfs3hp
{
/* Whether the track it names rains or snows, for what the port drops out of the
 * sky as its own (native_particles.cpp's throwWeather). */
bool trackRains(x86::reg32 track)
{
    return rainsOn(track);
}
}  // namespace nfs3hp
