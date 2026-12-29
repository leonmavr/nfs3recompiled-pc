#include "native_ai.h"
#include "native_ai_brain.h"
#include "native_nitro.h"
#include "native_emp.h"
#include "native_car_handling.h"
#include "native_car_classes.h"
#include "native_guest.h"
#include "car_arrays.h"
#include <nfs3hp.h>
#include <SDL3/SDL.h>
#include <cmath>
#include <vector>
#include <cstring>

/* The opponents' driving, decompiled (native_ai.h), entered from the top of
 * the generated sub_4064f0 and sub_4070c0 (tools/apply_native_ai.py).  They
 * come out as the generated code does to the bit, in every precision the race
 * runs at (tools/native_ai_checks.py), so they change nothing the game does:
 * they are the two functions written to be read -- and to be changed, the
 * opponents' pull and steering being here as C++.  NFS_NATIVE_AI=0 leaves the
 * generated code to run instead.  sub_408600, an opponent's every frame, is
 * entered here first too (aiDrive), and the port's changes to how the
 * opponents drive -- below, NFS_AI_TUNE -- are made around these, never in
 * them: native_ai.h stays the game's to the bit. */
namespace nfs3hp
{

float groundRoadWall(win32::WinApplication* app, x86::reg32 record, bool right);   // native_ground.cpp

struct HardObject { float x, z, radius; const float* outline; int points; };   // as in native_objects.cpp
int hardObjects(win32::WinApplication* app, x86::reg32 block, HardObject* out, int max);

namespace
{

bool aiNativesOn()
{
    static const bool on = []() {
        const char* value = SDL_getenv("NFS_NATIVE_AI");
        return !(value && SDL_strcmp(value, "0") == 0);
    }();
    return on;
}

/* Port: the opponents' driving, made a little better (NFS_AI_TUNE=0 for the
 * game's own).  What the original does, read from the generated code:
 *
 * - Every frame sub_4088f0 sends a racer to sub_408600, which picks how it
 *   drives: sub_4076b0 at speed, sub_407c30 slowly or in reverse (while
 *   [car+0x7d4] is 1), sub_407fa0 off its line or sideways; sub_4071a0 then
 *   turns the force and torque those leave into velocity (+0xa4) and spin
 *   (+0xe4) -- an opponent is pushed, not driven through its wheels.
 * - It reverses (sub_405fd0: [+0x7d4] 1, [+0x620] bit 0x40 and a time to stop
 *   at in [+0x7d0], [+0x658] counting the tries) only when a collision says so
 *   (sub_406120, sub_406160, sub_42b900, sub_430da0), and a collision while it
 *   reverses with no time set turns it forward again: two cars touching flip
 *   each other forward and back and never part -- the clumps that sat there.
 *   Nose against a wall with nothing touching it at the side, it pushed on.
 * - It is put back on the road (sub_429100) after nine tries at reversing, or
 *   off the road after 1000 frames under 3 m/s ([+0x7d8]) -- half a minute.
 *
 * So the port watches each opponent's progress along the track (its node,
 * [+0x1c]) and, when one has stopped getting anywhere -- slow and stuck at the
 * same node, or facing well away from the road -- has it reverse out for a
 * set time, as the game's own reverse does but with the timer it ignores
 * collisions under; each driver for a different time, so a clump comes apart.
 * Stuck past that, the game's own counters are run up so that it puts the car
 * back on the road at once instead of half a minute later.
 *
 * Each driver -- the racer in its slot, [+0x1f0], one driver to a slot -- has
 * a character of its own (kDrivers): how hard it pulls away (its engine's
 * pull, aiPull), how soon it gives up on a position it is stuck in and how
 * long it backs off.  On top of that every opponent pulls NFS_AI_PACE harder
 * (1.06 by default), the difficulty a notch up.  Network races are left alone:
 * every machine has to drive the opponents alike.  All of it runs off the
 * race's own clock, so a replay drives as the race did. */
constexpr x86::reg32 kCars = 0x5e1120;
constexpr x86::reg32 kCarSize = 0x9ac;
constexpr int kMaxCars = 16;
constexpr x86::reg32 kRaceClock = 0x7d3684;   // the race's ticks, 64 a second
constexpr int kTicksPerSecond = 64;
/* Turned more than this off the road (turns of a circle: 0.18 is 65 degrees)
 * and slower than this, with nothing coming of it, an opponent is put back on
 * the road instead of left to fight the wall it is pressed against (unstick).
 * A racing car's heading error stays well inside this -- it is measured
 * against the way it wants to go, which turns with the road -- and its speed
 * is well above it; a car spun across the road and crawling is neither. */
constexpr float kCrookedTurns = 0.18f;
constexpr float kCrookedSpeed = 6.0f;    // m/s, 22 km/h
constexpr float kCrookedSeconds = 3.0f;  // of that before the car is put back
constexpr float kRecoveredSpeed = 8.0f;  // m/s: driving again, so it came round
constexpr float kRecoveredTurns = 0.1f;  // and pointing along the road (36 degrees)
/* The opponents' bottle (aiNitro, NFS_NITRO_AI and NFS_NITRO_AI_FILL): it fills
 * at a steady rate, a full one every kAiFill seconds, and each use takes a sip
 * of kSip of it where the road runs straight and clear ahead.  The bends are
 * read from the track's own nodes: the worst turn within kLookLong metres of a
 * car, in turns of a circle, has to be under kRunBend for a straight (and under
 * kShortBend within kLookShort for a crawl out of a corner); a bend over
 * kStopBend within kStopLook puts out a bottle already burning.  Nothing within
 * kClearAhead metres ahead, and the car has to be pointing along the road
 * (kLitHeading, and kStopHeading once burning) -- which is what keeps an
 * opponent from lighting it into a wall it cannot see round. */
constexpr float kAiFill = 20.0f;         // s for a full bottle, NFS_NITRO_AI_FILL
constexpr float kSip = 0.2f;             // of the bottle, one use
constexpr float kCooldown = 0.0f;        // s between two sips: a fifth a bottle is a
                                         // bottle every 6 s at most, the refill's own rate
constexpr float kSettle = 3.0f;          // s off the line before any of it is spent, and
constexpr float kStagger = 0.6f;         // s more for each slot: no field of them all
                                         // lighting it on the same frame at the start
constexpr x86::sreg32 kGo = 0x220;       // the clock the cars are let go at (sub_482620)
constexpr float kRunBend = 0.055f;       // turns within kLookLong: 20 degrees
constexpr float kFastRunBend = 0.03f;    // and 11 for a car at speed (kAtSpeed)
constexpr float kLookLong = 70.0f;       // m of road to be straight ahead
constexpr float kShortBend = 0.03f;      // turns within kLookShort: 11 degrees
constexpr float kLookShort = 25.0f;
constexpr float kStopBend = 0.09f;       // turns within kStopLook puts it out
constexpr float kStopLook = 40.0f;
constexpr float kClearAhead = 18.0f;     // m: no other car this close in front
constexpr float kLeastSpeed = 8.0f;      // m/s: a car just away from the line has the engine's own
constexpr float kTooFast = 0.95f;        // of its aim: nothing left to gain
constexpr float kAtSpeed = 35.0f;        // m/s: a car this quick is racing, not crawling,
                                         // and has to have kLookLong of straight -- a
                                         // field let go together is not all one road
constexpr float kCrawlSpeed = 40.0f;     // m/s: 90 km/h, a hairpin's exit -- out of a
                                         // corner, where the push is worth the most, and
constexpr float kSlowShare = 0.78f;      // under this share of its aim too; not a car
                                         // three seconds off the line at 30 m/s
constexpr float kLitHeading = 0.08f;     // turns off the road it may light it on
constexpr float kStopHeading = 0.14f;    // and stay lit under
/* And three moments a sip is taken for besides (boostWhy): back on the road
 * after a reset -- its place jumping kResetJump metres or more from one frame
 * to the next, the game's resets and the port's (putBack) alike -- for
 * kBoostWithin seconds after; off the line, from kStartStagger seconds a slot
 * after the cars are let go to kStartWindow seconds; and a sudden loss of
 * speed, kLossShare of its recent speed gone (that speed falling back at most
 * kRecentFall m/s a second) and kLossLeast m/s at least, still under
 * kLossAim of the speed it aims for -- braking for a corner it is not.  Each
 * only with the car lined up with the road (kBoostHeading), on its wheels,
 * out of reverse, touching nothing, no car within kClearAhead in front and no
 * bend within kLookShort -- kLookLong for the loss of speed, which happens at
 * speed -- so it is never lit into a wall; and kBoostRest seconds after the
 * last sip at least, not the cooldown of the rest. */
constexpr float kResetJump = 6.0f;       // m in one frame
constexpr float kBoostWithin = 4.0f;     // s after a reset
constexpr float kStartStagger = 0.15f;   // s a slot
constexpr float kStartWindow = 3.0f;     // s after the cars are let go
constexpr float kLossShare = 0.3f;
constexpr float kLossLeast = 6.0f;       // m/s
constexpr float kRecentFall = 4.0f;      // m/s a second
constexpr float kLossAim = 0.8f;
constexpr float kBoostHeading = 0.035f;  // turns: 13 degrees
constexpr float kBoostRest = 0.0f;       // s
/* Two more moments, for the race itself: a racer ahead -- the nearest one, in
 * the road ahead, kChaseNear to kChaseFar metres on -- is chased down, and
 * a car much slower than the aim just ahead on a straight is passed; both
 * only from a bottle over kChaseReserve, so that the start, a reset and a
 * corner exit always have theirs. */
constexpr float kChaseNear = 22.0f, kChaseFar = 160.0f;
constexpr float kChaseReserve = 0.3f;
/* While a sip burns the aim speed is lifted by kLiftAim -- on straights only,
 * where the bends do not cut it -- or the game's own driver would lift off
 * the throttle at the speed it was going to anyway and the push be wasted. */
constexpr float kLiftAim = 1.12f;
/* The start and a reset are spent in one go, whatever the sip is: from the
 * moment the cars are let go a share of the bottle, kStartShare plus up to
 * kStartSpan more (each car its own, at random), and after a reset kResetShare
 * of it -- burnt whenever it is on the road, lined up and clear (aiNitro), a
 * moment at a time if something puts it out, till the share is gone. */
constexpr float kStartShare = 0.5f, kStartSpan = 0.1f, kResetShare = 0.25f;
constexpr float kBoostLeastSpeed = 1.0f; // m/s: moving off

/* Going at speed and stopped dead, nose into a wall or a track object (not
 * another car): put back on the road at once (unstick).  From kSuddenFrom to
 * under kSuddenStop inside kSuddenWithin is over 2 g -- no brakes do that, only
 * a hit.  What the car touched is the game's own, [+0x170] (native_crash.cpp:
 * 0x4xxxx a wall or barrier, 0x6xxxx a track object, the rest another car),
 * and where, [+0x178..+0x180]: ahead of the car's middle, along its forward
 * axis (+0xd8). */
constexpr float kSuddenFrom = 8.3f;      // m/s, 30 km/h: it was going
constexpr float kSuddenStop = 1.5f;      // m/s, 5 km/h: and now it is not
constexpr float kPutBackJump = 12.0f;    // m moved in one frame: it was put back, not driven
constexpr float kSuddenWithin = 0.6f;    // seconds between the two
constexpr x86::reg32 kCarTouch = 0x170, kCarTouchAt = 0x178;
constexpr x86::reg32 kTouchKind = 0xefff0000u, kTouchWall = 0x40000u, kTouchObject = 0x60000u;
constexpr x86::reg8 kFlagCop = 0x20;     // [+0x200] (sub_428700)

struct Driver
{
    const char* character;
    float pull;        // the engine's pull against the others'
    float corners;     // the speed it takes the track at against the game's
    float patience;    // seconds stuck before it backs off
    float backOff;     // seconds it reverses for
};

/* By slot.  The game names its seven racers by slot too. */
constexpr Driver kDrivers[] = {
    { "player",      1.00f, 1.000f, 1.6f, 1.2f },
    { "hothead",     1.05f, 1.020f, 1.0f, 0.9f },   // flat out everywhere, quick to retry
    { "smooth",      0.99f, 1.030f, 1.6f, 1.3f },   // gentle on the throttle, quick through corners
    { "late braker", 1.01f, 1.035f, 1.3f, 1.0f },   // carries speed deep into corners
    { "steady",      1.00f, 1.000f, 1.9f, 1.5f },
    { "bully",       1.04f, 1.010f, 0.9f, 0.8f },   // pushes, shoves its way out
    { "cautious",    0.98f, 0.985f, 2.1f, 1.7f },
    { "opportunist", 1.03f, 1.015f, 1.2f, 1.1f },
};

/* The speed it aims for, [+0x7b0], is the track's for that place times the
 * game's factors (sub_409330); each frame, before it drives, the port takes
 * it up by the driver's corners and a part of NFS_AI_PACE -- once for each
 * value the game wrote, so that it never builds up. */

struct Opponent
{
    x86::sreg32 node = 0;        // the furthest track node reached
    x86::sreg32 progressAt = 0;  // the race tick it got there
    x86::sreg32 stuckFrom = -1;  // since when it has been stuck, or -1
    x86::sreg32 crookedFrom = -1; // since when it has been turned across the road and crawling, or -1
    x86::sreg32 fastAt = -1;     // the last tick it was going at kSuddenFrom or more, or -1
    float fastSpeed = 0.0f;      // and how fast
    x86::sreg32 hitAt = -1;      // the last tick it touched a wall or object ahead of it, or -1
    x86::sreg32 lastTick = 0;
    int tries = 0;               // backing off since it last got going
    x86::sreg32 avoidUntil = -1; // till when it keeps to avoidLateral
    float wantWritten = 0.0f;    // the aim [+0x7b0] as the port last left it
    float placeX = 0.0f, placeZ = 0.0f; // where it was last frame, to see it put back elsewhere
    bool placed = false;
    float laneBase = 0.0f;       // the lane [+0x7b4] the game gave it, and
    float laneWritten = 1e9f;    // as the racing line moved it
    float wantCapped = 0.0f;     // and as bendCap last cut it for the bend ahead
    x86::sreg32 wallAt = -1000000; // the tick of the last wall hit at speed it logged (NFS_AI_TRACE)
    float avoidLateral = 0.0f;   // the line it keeps to, across the road
    float heading = 0.0f;        // the last heading error aiHeading worked out
    float want = 0.0f;           // and the way it wants to go, in turns ([0x56ec5c])
    float facing = 0.0f;         // and the way it points, in turns ([0x56ec64])
    x86::sreg32 realignUntil = -1; // till when it is turned back after a knock (realign), or -1
    x86::sreg32 realignTick = -1;  // the tick realign last ran
    float dodgeNow = 1e9f;       // the lane it steers to round an object in the road, as eased (dodge), or 1e9
    float dodgeChosen = 1e9f;    // the way round it chose, kept so that it does not change its mind
    float dodgeSlow = 1.0f;      // the share of its speed it holds while an object is close
    x86::sreg32 dodgeLogAt = -1000;   // when it last logged that it found no way round an object (NFS_AI_TRACE)
    x86::sreg32 dodgeTick = 0;
    float gyroHeading = 0.0f;    // its heading last frame, to learn which way the yaw rate turns it (gyroTick)
    bool gyroKnown = false;
    x86::sreg32 hazardAt = -1000;  // when it last told of one
    float tow = 0.0f;            // the speed it is towed up to, or 0 (rubberTick)
    float flawless = 0.0f;       // 0 to 1: driven through the track, not left to the game (rubberTick)
    float rubber = 0.0f;         // 0 to 1: how far behind the player, to catch up (rubberTick)
    x86::sreg32 rubberAt = 0;
    x86::sreg32 gripTick = 0;
    x86::sreg32 gyroTick = 0;    // the tick the extra grip (gripTick) last ran
    x86::sreg32 copHitUntil = 0; // no gyro till this tick: a cop has hit it (copContact)
    x86::sreg32 forkPast = -1;   // keeping off a split in the road till past this node, or -1
    x86::sreg32 behindFrom = -1; // since when it has been held up behind the player, or -1
    x86::sreg32 behindLast = -1; // the last tick it was
    x86::sreg32 flashFrom = -1;  // since when it has been flashing its lights, or -1
    x86::reg32 flashKept = 0;    // its lights, [+0x660], as they were before
    float behindWait = 2.0f;     // seconds held up before it flashes
    float nitro = 1.0f;          // its bottle of nitro, 0 (empty) to 1 (full)
    float budget = 0.0f;         // what of the bottle it is still to burn for the start or a reset (aiNitro)
    bool budgeted = false;       // burning that
    bool startDone = false;      // the start's share of it is given
    float sip = 0.0f;            // how much of it what it is burning now may take
    float burn = 0.0f;           // how hard it burns, 0 to 1, eased: for the flames
    bool lit = false;            // burning this frame
    x86::sreg32 nitroAt = 0;     // the tick its bottle was last filled at
    x86::sreg32 nitroRest = 0;   // the tick it may light it again
    x86::sreg32 boostRest = 0;   // the tick it may light it again for a moment (boostWhy)
    x86::sreg32 resetUntil = -1; // till when it is just back on the road
    float lastPlace[3] = {};     // where it was the frame before, and whether known
    bool placeKnown = false;
    float recentSpeed = 0.0f;    // its speed of late, falling back at most kRecentFall a second
};
Opponent s_opponents[kMaxCars];

int opponentIndex(x86::reg32 car)
{
    if (car < kCars || (car - kCars) % kCarSize != 0)
        return -1;
    const x86::reg32 i = (car - kCars) / kCarSize;
    return i < kMaxCars ? int(i) : -1;
}

bool aiTracing()
{
    static const bool on = []() {
        const char* value = SDL_getenv("NFS_AI_TRACE");
        return value && *value && SDL_strcmp(value, "0") != 0;
    }();
    return on;
}

bool aiTuned()
{
    static const bool on = []() {
        const char* value = SDL_getenv("NFS_AI_TUNE");
        return !(value && SDL_strcmp(value, "0") == 0);
    }();
    return on;
}

float aiPace()
{
    static const float pace = []() {
        const char* value = SDL_getenv("NFS_AI_PACE");
        const float parsed = value && *value ? float(SDL_atof(value)) : 1.06f;
        return parsed >= 0.5f && parsed <= 2.0f ? parsed : 1.06f;
    }();
    return pace;
}

bool networkRace(win32::WinApplication* app)
{
    return app->getMemory<x86::reg32>(0x6fd3b0) == 2;
}

constexpr x86::reg32 kSkill = 0x6fd4f0;     // Skill Level: 1 Beginner, 0 Expert
constexpr x86::reg32 kWeather = 0x6fd4cc;   // nonzero: rain or snow
constexpr x86::reg32 kBeginner = 1, kExpert = 0;
constexpr float kBeginnerPaceDefault = 1.23f;
constexpr float kExpertPaceDefault = 1.12f;
constexpr float kBeginnerWetCorners = 0.6f; // the share of it they take the corners with in the wet

/* NFS_AI_RAIN (0.5 by default; 0.1 to 1): how much of the rain the opponents
 * feel, 1 the game's whole -- the wet pull (sub_4064f0 takes a tenth off it
 * below 45 m/s), the corners only kBeginnerWetCorners of the way (above) and a
 * tyre that lets go -- and 0.1 a tenth of it.  They were weak in the rain: the
 * share not felt is given back, wherever it is known -- the pull (rainPull),
 * the share of the pace the corners are taken with (beginnerCorners), and
 * grip (gripNow, kRainGrip more of it at 0.1) -- in the dry nothing here
 * does anything. */
constexpr float kRainGrip = 0.4f;           // more grip a car has at NFS_AI_RAIN=0, in the wet, for the slide the rain brings
constexpr float kWetPull = 0.9f;            // what sub_4064f0 takes it to in the wet below 45 m/s

float aiRain()
{
    static const float value = []() {
        const char* text = SDL_getenv("NFS_AI_RAIN");
        const float parsed = text && *text ? float(SDL_atof(text)) : 0.5f;
        return parsed >= 0.1f && parsed <= 1.0f ? parsed : parsed > 1.0f ? 1.0f : parsed > 0.0f ? 0.1f : 0.5f;
    }();
    return value;
}

/* The share of the rain's effect given back to a racer now: 0 in the dry and at
 * NFS_AI_RAIN=1, up to 0.9. */
float rainRecover(win32::WinApplication* app)
{
    return app->getMemory<x86::reg32>(0x6fd4cc) != 0 ? 1.0f - aiRain() : 0.0f;
}

constexpr float kRubberFrom = 350.0f, kRubberFull = 1100.0f;   // m behind: where the player's speed is not known
constexpr float kRubberFromS = 4.0f, kRubberFullS = 9.0f;      // s behind the player, at his speed: help from, all of it at
/* The tow.  The aim and the pull were not enough -- a car's own top speed and
 * drag are what hold it, and a racer 12 to 30 s behind (2026-11-28, Hometown,
 * a class A car against AA) stayed there -- so a racer far behind is pushed
 * along its own way like a bottle of nitro (the velocity along its forward
 * axis, x and z) up to the speed that closes the gap in kCatchSeconds: the
 * player's speed and the gap over that, at least kCatchLeast and at most
 * kCatchMost m/s more, never over what the bends allow (bendCap, forced), and
 * never past a racer in front (its speed and kCatchBehind more). */
constexpr float kCatchSeconds = 20.0f, kCatchLeast = 4.0f, kCatchMost = 30.0f;   // s; m/s over the player's
constexpr float kTowAccel = 60.0f;     // m/s^2 at the whole help
constexpr float kCatchBehind = 3.0f;
constexpr float kRubberAim = 0.22f, kRubberPull = 0.25f, kRubberGrip = 0.5f;
constexpr float kRubberEase = 0.6f;                              // of the whole, a second
constexpr float kDrivenFrom = 0.05f;         // of o.flawless: from here it is driven through
constexpr float kTowOverMax = 1.1f, kHandMost = 25.0f;
constexpr float kSharpShare = 0.5f;   // a bend that asks for less than this of the aim is a corner to brake for in full
constexpr float kRubberSlowest = 0.5f;       // never below this share of the aim for a bend, then
constexpr float kRubberCar = 60.0f, kRubberTouch = 18.0f;       // m: no help for a racer on the tail of another

float aiRubber()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_RUBBER");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(value));
        return parsed >= 0.0f && parsed <= 2.0f ? parsed : 1.0f;
    }();
    return setting;
}


/* NFS_AI_BEGINNER: how much quicker Beginner opponents are (1.23 by default, by play:
 * their engines' pull and the speed they aim for at each point of the track,
 * so they take the corners quicker too -- in the wet only kBeginnerWetCorners
 * of that through the corners); 1, 0 or off for the game's Beginner, up to
 * 1.5.  Expert has its own, NFS_AI_EXPERT. */
float beginnerPace(win32::WinApplication* app)
{
    static const float pace = []() {
        const char* value = SDL_getenv("NFS_AI_BEGINNER");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return kBeginnerPaceDefault;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 1.0f;
        const float parsed = float(SDL_atof(value));
        return parsed >= 1.0f && parsed <= 1.5f ? parsed : kBeginnerPaceDefault;
    }();
    /* NFS_AI_EXPERT: the same for Expert (1.12 by default; 1 or off for what
     * the game gives them), as they were still too slow. */
    static const float expert = []() {
        const char* value = SDL_getenv("NFS_AI_EXPERT");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return kExpertPaceDefault;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 1.0f;
        const float parsed = float(SDL_atof(value));
        return parsed >= 1.0f && parsed <= 1.5f ? parsed : kExpertPaceDefault;
    }();
    if (!aiTuned() || networkRace(app))
        return 1.0f;
    return app->getMemory<x86::reg32>(kSkill) == kBeginner ? pace : expert;
}

/* The same through the corners: the aim's share of it, less in the wet. */
float beginnerCorners(win32::WinApplication* app)
{
    const float pace = beginnerPace(app);
    if (app->getMemory<x86::reg32>(kWeather) != 0)
        return 1.0f + (pace - 1.0f) * (kBeginnerWetCorners + (1.0f - kBeginnerWetCorners) * rainRecover(app));
    return pace;
}

/* The cars in the race ([0x6fd510]): racers, cops and traffic, which with a
 * full grid and traffic (raceGrid below) go past the first eight. */
int carsInRace(win32::WinApplication* app)
{
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(0x6fd510));
    return count < 8 ? 8 : count > kMaxCars ? kMaxCars : int(count);
}

const Driver& driverOf(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 slot = app->getMemory<x86::reg32>(car + 0x1f0);
    return kDrivers[slot < sizeof kDrivers / sizeof kDrivers[0] ? slot : 0];
}

/* What is around a car, from the cars' positions (+0x98) against its own
 * heading (+0xd8, the forward row of its matrix): another car nose to tail
 * in front of it, or one right behind it that reversing would back into. */
struct Surroundings
{
    bool blockedAhead = false;
    bool blockedBehind = false;
    float aheadAcross = 0.0f;    // the nearest one ahead: how far to its right
    float aheadAlong = 1e9f;
};

Surroundings around(win32::WinApplication* app, x86::reg32 car, int self)
{
    Surroundings result;
    const float px = app->getMemory<float>(car + 0x98), py = app->getMemory<float>(car + 0x9c),
                pz = app->getMemory<float>(car + 0xa0);
    const float fx = app->getMemory<float>(car + 0xd8), fy = app->getMemory<float>(car + 0xdc),
                fz = app->getMemory<float>(car + 0xe0);
    const float rx = app->getMemory<float>(car + 0xc0), ry = app->getMemory<float>(car + 0xc4),
                rz = app->getMemory<float>(car + 0xc8);
    for (int k = 0; k < carsInRace(app); ++k)
    {
        if (k == self)
            continue;
        const x86::reg32 other = kCars + kCarSize * x86::reg32(k);
        const float dx = app->getMemory<float>(other + 0x98) - px;
        const float dy = app->getMemory<float>(other + 0x9c) - py;
        const float dz = app->getMemory<float>(other + 0xa0) - pz;
        const float along = dx * fx + dy * fy + dz * fz;
        const float across = dx * rx + dy * ry + dz * rz;
        if (!(across > -2.6f && across < 2.6f))
            continue;
        if (along > 0.0f && along < 7.0f)
        {
            if (along < result.aheadAlong)
            {
                result.aheadAlong = along;
                result.aheadAcross = across;
            }
            result.blockedAhead = true;
        }
        if (along < 0.0f && along > -7.0f)
            result.blockedBehind = true;
    }
    return result;
}

constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24;

/* One of the track's nodes ([0x5dd948], 0x24 bytes each), a place of it in
 * metres: axis 0 x, 1 height, 2 z, each 16.16 (the map reads them the same). */
float nodeAt(win32::WinApplication* app, x86::reg32 node, int axis)
{
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    return float(x86::sreg32(app->getMemory<x86::reg32>(base + node * kNodeSize + x86::reg32(axis) * 4))) / 65536.0f;
}

/* How far off straight the road runs ahead of a car: the biggest angle, in
 * turns of a circle, between the way the track goes at its own node and the way
 * it goes at any node within `metres` of it (0.25 a right angle).  One when
 * there is no track to read, so that no bottle is lit on it. */
float bendAhead(win32::WinApplication* app, x86::sreg32 node, float metres)
{
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    /* Where the port maps guest memory (memmap.cpp): anything else is not the
     * track, and reading it would fault. */
    if (base < 0x400000 || base >= 0x11000000 || count < 8 || count > 50000 || node < 0 || node >= count)
        return 1.0f;
    auto along = [&](x86::sreg32 k, int axis) { return nodeAt(app, x86::reg32(k % count), axis); };
    const float x0 = along(node + 1, 0) - along(node, 0), z0 = along(node + 1, 2) - along(node, 2);
    if (!(x0 * x0 + z0 * z0 > 1e-4f))
        return 1.0f;
    float walked = 0.0f, worst = 0.0f;
    for (x86::sreg32 k = node; k < node + count; ++k)
    {
        const float dx = along(k + 1, 0) - along(k, 0), dz = along(k + 1, 2) - along(k, 2);
        walked += std::sqrt(dx * dx + dz * dz);
        if (walked > metres)
            break;
        const float cross = x0 * dz - z0 * dx, dot = x0 * dx + z0 * dz;
        worst = SDL_max(worst, SDL_fabsf(std::atan2(cross, dot)) / 6.28318531f);
    }
    return worst;
}

/* NFS_AI_BEND (1; 0 off, up to 2 for earlier braking): braking for the bend
 * ahead.  The aim [+0x7b0] is cut so that the car is down to the speed a bend
 * allows by the time it gets there: for every node within a few seconds' drive
 * the angle turned since here, over the distance walked, gives the bend's
 * curvature, and so the speed it may be taken at (kBendGrip, m/s^2 sideways, more than the first guess as the cars now cut
 * the bends, racingLine);
 * braking (kBendBrake) brings it down from further out.  The game's own aim
 * knows the bend only from the node it is at, and the port's pace and corner
 * factors take it higher still. */
constexpr float kBendGrip = 40.0f, kBendBrake = 12.0f, kBendSeconds = 3.5f;   // a car whose carp.txt is not known
constexpr float kBendLookMin = 50.0f, kBendLookMax = 450.0f, kBendAngle = 0.2f, kBendFloor = 18.0f;
constexpr float kBendWindow = 24.0f;      // m of track a bend's radius is taken over
constexpr float kBendBrakeUse = 0.75f;    // the share of its brake decel it counts on (the game's braking is gentler)
constexpr float kBendReaction = 0.25f;    // seconds of drive before the braking starts
constexpr float kBendMargin = 1.0f;
constexpr float kBendGripGain = 2.2f;    // the model's grip is for a road car on the road: the game's cars are pushed, and take bends it would not
constexpr float kBendSlowest = 0.7f;     // never below this share of the speed it would aim for anyway      // the share of the grip's speed it aims at, times the driver's corners
constexpr int kBendPoints = 400;

/* NFS_AI_FAST (1; 0 off): the opponents drive the bends the way the game's own
 * aim has them, flat out -- no braking of their own for the bend ahead
 * (aiBend) -- as they did before bendCap, quick and now and then into a side
 * wall (the put-back after a hard hit, suddenStop, gets them going again at
 * once).  NFS_AI_FAST=0 is the careful driving: they brake for what the bend
 * allows and rarely touch a wall, and are slower for it.  NFS_AI_BEND set
 * decides the braking by itself, whatever this says. */
bool aiFast()
{
    static const bool fast = []() {
        const char* value = SDL_getenv("NFS_AI_FAST");
        return !(value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0));
    }();
    return fast;
}

/* NFS_AI_GRIP (2.5 by default; 0 off; up to 3): more grip for every opponent racer, by that
 * multiple -- 1 and under is the car as it is, 3 three times the sideways grip.
 * Where the game keeps a car's grip is not known (native_car_handling.h), so
 * it is done to what the grip does: each tick the sideways speed of the car
 * (along its right, [+0xc0]) -- what the tyres have not held -- is taken
 * away by a share of kGripRate a second for each multiple over 1, so a slide
 * is caught at once, the car stays on its line and can be steered round
 * things, and the speed that is scrubbed off in doing it is what a slide
 * costs.  The bend braking (bendCap) knows the car holds that much more.
 * Not in the air or in reverse, never a player's own car, a cop or traffic. */
constexpr float kGripRate = 3.0f;   // 1/s of the sideways speed, for each multiple over 1
constexpr float kGripMostTick = 0.5f;
constexpr float kGripDefault = 2.5f;   // NFS_AI_GRIP unset

float aiGrip()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_GRIP");
        if (!value || !*value)
            return kGripDefault;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 1.0f;
        const float parsed = float(SDL_atof(value));
        return parsed > 1.0f ? SDL_min(parsed, 3.0f) : 1.0f;
    }();
    return setting;
}

/* The grip multiple now: aiGrip's, and in the wet more of it for what the rain
 * leaves unfelt (rainRecover). */
float gripNow(win32::WinApplication* app)
{
    return SDL_min(4.0f, aiGrip() * (1.0f + kRainGrip * rainRecover(app)));
}

float aiBend()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_BEND");
        if (!value || !*value)
            return aiFast() ? 0.0f : 1.0f;
        if (SDL_strcasecmp(value, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(value));
        return parsed >= 0.0f && parsed <= 2.0f ? parsed : 1.0f;
    }();
    return setting;
}

/* NFS_AI_MARGIN (1; 0 off): the port's pace and corner boosts fade out for
 * aims above kMarginFrom m/s, to nothing by kMarginTo: at 250 km/h a few
 * percent more is a lot of metres of braking. */
constexpr float kMarginFrom = 45.0f, kMarginTo = 70.0f;

float aiMargin()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_MARGIN");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(value));
        return parsed >= 0.0f && parsed <= 1.0f ? parsed : 1.0f;
    }();
    return setting;
}

/* The folder a car's body is made from ([+0x1e4], `diab`), the name its archive
 * and carp.txt are looked up by. */
std::string carBody(win32::WinApplication* app, x86::reg32 car)
{
    std::string name;
    for (x86::reg32 k = 0; k < 24; ++k)
    {
        const char c = char(app->getMemory<x86::reg8>(car + 0x1e4 + k));
        if (c == '\0')
            break;
        if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'z') && !(c >= 'A' && c <= 'Z') && c != '_' && c != '-')
            return std::string();
        name += c;
    }
    return name;
}

/* The fastest this car may be going, for the bends within reach, or a huge
 * number when none needs it.
 *
 * Along the track ahead each stretch of kBendWindow metres has the heading it
 * turns by, so a radius (the turn over the length); the speed that radius allows
 * is the car's own lateral grip (carp.txt: grip and downforce, native_car_handling)
 * times kBendMargin, and the car must be down to it by where the stretch starts,
 * braking as its own brakes (carp.txt's brake decel, kBendBrakeUse of it) allow,
 * from kBendReaction metres/seconds earlier: so it brakes in the straight before
 * the bend, not in it.  A car whose carp.txt is not known gets the constants. */
float bendCap(win32::WinApplication* app, x86::sreg32 node, float speed, const CarHandling& car, float margin, float forced = 0.0f)
{
    const float setting = forced > 0.0f ? forced : aiBend();   // forced: a racer driven through (o.flawless)
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    if (setting <= 0.0f || base < 0x400000 || base >= 0x11000000 || count < 8 || count > 50000 || node < 0
        || node >= count)
        return 1e9f;
    auto along = [&](x86::sreg32 k, int axis) { return nodeAt(app, x86::reg32(k % count), axis); };
    const float brake = (car.known ? car.brake : kBendBrake) * kBendBrakeUse;
    const float look = SDL_clamp(SDL_max(speed * kBendSeconds, 1.2f * speed * speed / (2.0f * brake) + 30.0f),
                                 kBendLookMin, kBendLookMax);
    const float reaction = speed * kBendReaction + 5.0f;
    float walked[kBendPoints], heading[kBendPoints];
    int points = 0;
    float turned = 0.0f, previous = 0.0f, cap = 1e9f;
    float distance = 0.0f;
    for (x86::sreg32 k = node; k < node + count && points < kBendPoints; ++k)
    {
        const float dx = along(k + 1, 0) - along(k, 0), dz = along(k + 1, 2) - along(k, 2);
        const float length = std::sqrt(dx * dx + dz * dz);
        if (!(length > 0.01f))
            continue;
        const float angle = std::atan2(dz, dx);
        if (points)
        {
            float step = angle - previous;
            step -= 6.28318531f * std::floor((step + 3.14159265f) / 6.28318531f);
            turned += step;
        }
        previous = angle;
        walked[points] = distance;
        heading[points] = turned;
        ++points;
        distance += length;
        if (distance > look)
            break;
    }
    int from = 0;
    for (int k = 1; k < points; ++k)
    {
        while (from + 1 < k && walked[k] - walked[from + 1] >= kBendWindow)
            ++from;
        const float across = walked[k] - walked[from];
        if (across < kBendWindow * 0.5f)
            continue;
        const float turn = SDL_fabsf(heading[k] - heading[from]);
        if (turn < kBendAngle)
            continue;
        const float radius = across / turn;
        float through = car.known ? std::sqrt(kBendGripGain * lateralLimit(car, 30.0f) * gripNow(app) * radius) : std::sqrt(kBendGrip * radius);
        if (car.known)   // downforce gives more the faster it goes: once more with the speed found
            through = std::sqrt(kBendGripGain * lateralLimit(car, through) * gripNow(app) * radius);
        through *= margin * (setting > 0.0f ? SDL_min(1.0f / setting, 2.0f) : 1.0f);
        const float room = SDL_max(walked[from] - reaction, 0.0f);
        cap = SDL_min(cap, std::sqrt(through * through + 2.0f * brake * room));
    }
    return SDL_max(cap, kBendFloor);
}

/* Whether another car is nose to tail in front of this one within `metres`, the
 * width around() looks in: what its nitro must not be lit into. */
bool carAhead(win32::WinApplication* app, x86::reg32 car, int self, float metres)
{
    const float px = app->getMemory<float>(car + 0x98), py = app->getMemory<float>(car + 0x9c),
                pz = app->getMemory<float>(car + 0xa0);
    const float fx = app->getMemory<float>(car + 0xd8), fy = app->getMemory<float>(car + 0xdc),
                fz = app->getMemory<float>(car + 0xe0);
    const float rx = app->getMemory<float>(car + 0xc0), ry = app->getMemory<float>(car + 0xc4),
                rz = app->getMemory<float>(car + 0xc8);
    for (int k = 0; k < carsInRace(app); ++k)
    {
        if (k == self)
            continue;
        const x86::reg32 other = kCars + kCarSize * x86::reg32(k);
        const float dx = app->getMemory<float>(other + 0x98) - px;
        const float dy = app->getMemory<float>(other + 0x9c) - py;
        const float dz = app->getMemory<float>(other + 0xa0) - pz;
        const float along = dx * fx + dy * fy + dz * fz;
        const float across = dx * rx + dy * ry + dz * rz;
        if (along > 0.0f && along < metres && across > -2.6f && across < 2.6f)
            return true;
    }
    return false;
}

/* NFS_AI_LINE (1; 0 off, up to 1.5): the racing line.  The game keeps a car to
 * the lane [+0x7b4] it gives it, about the middle; on a bend ahead the port
 * moves that lane towards the inside of the bend, by how much of a bend it is
 * (all the way from kLineFull radians), so that a gentle bend is cut through
 * nearly straight and the car can keep its speed.  Not where the road is
 * shared (a car ahead, a fork, getting out of trouble) and not slowly. */
constexpr float kLineFull = 0.3f, kLineShare = 0.6f, kLineSlowest = 20.0f, kLineEdge = 2.2f;
constexpr float kLineSeconds = 3.0f, kLineMin = 40.0f, kLineMax = 250.0f;

float aiLine()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_LINE");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(value));
        return parsed >= 0.0f && parsed <= 1.5f ? parsed : 1.0f;
    }();
    return setting;
}

float s_positive = 1.0f;   // which way [+0x7b8] counts against the car's right (found out as it goes)

/* The lane the game has given the car, moved to the inside of the bend ahead.
 * `lane` is the game's; the answer is the lane to drive. */
float racingLine(win32::WinApplication* app, x86::reg32 car, int self, x86::sreg32 node, float speed, float lane)
{
    const float setting = aiLine();
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    if (setting <= 0.0f || speed < kLineSlowest || base < 0x400000 || base >= 0x11000000 || count < 8 || count > 50000
        || node < 0 || node >= count)
        return lane;
    auto along = [&](x86::sreg32 k, int axis) { return nodeAt(app, x86::reg32(k % count), axis); };
    const float x0 = along(node + 1, 0) - along(node, 0), z0 = along(node + 1, 2) - along(node, 2);
    if (!(x0 * x0 + z0 * z0 > 1e-4f))
        return lane;
    const float look = SDL_clamp(speed * kLineSeconds, kLineMin, kLineMax);
    float walked = 0.0f, worst = 0.0f, side = 0.0f;
    const float rx = app->getMemory<float>(car + 0xc0), rz = app->getMemory<float>(car + 0xc8);
    for (x86::sreg32 k = node; k < node + count; ++k)
    {
        const float dx = along(k + 1, 0) - along(k, 0), dz = along(k + 1, 2) - along(k, 2);
        walked += std::sqrt(dx * dx + dz * dz);
        if (walked > look)
            break;
        const float angle = SDL_fabsf(std::atan2(x0 * dz - z0 * dx, x0 * dx + z0 * dz));
        if (angle > worst)
        {
            worst = angle;
            side = dx * rx + dz * rz;   // which way the road bends: to the car's right when positive
        }
    }
    if (worst < 0.03f || side == 0.0f)
        return lane;
    /* Which way [+0x7b8] counts: against the car's own right, from the middle
     * of the road (found out as it goes, kept for the rest). */
    float& positive = s_positive;
    const float offset = (app->getMemory<float>(car + 0x98) - along(node, 0)) * rx
                         + (app->getMemory<float>(car + 0xa0) - along(node, 2)) * rz;
    const float lateral = app->getMemory<float>(car + 0x7b8);
    if (SDL_fabsf(offset) > 2.0f && SDL_fabsf(lateral) > 2.0f)
        positive = (offset > 0.0f) == (lateral > 0.0f) ? 1.0f : -1.0f;
    if (carAhead(app, car, self, 35.0f))
        return lane;
    const x86::reg32 record = base + x86::reg32(node) * 0x24;
    const float left = groundRoadWall(app, record, false);
    const float right = groundRoadWall(app, record, true);
    const float half = app->getMemory<float>(car + 0x114);
    const float lowest = -left + half * kLineEdge, highest = right - half * kLineEdge;
    if (!(highest > lowest))
        return lane;
    const float inside = (side > 0.0f) == (positive > 0.0f) ? highest : lowest;
    const float share = SDL_min(1.0f, worst / kLineFull) * SDL_min(1.0f, kLineShare * setting);
    return lane + (inside - lane) * share;
}


/* Whether this is a player's own car ([0x5efa48], one for each player racing,
 * [0x6fd518]): those drive themselves, with their own bottle (native_nitro.cpp),
 * and are given nothing here. */
bool playersCar(win32::WinApplication* app, x86::reg32 car)
{
    const x86::sreg32 players = x86::sreg32(app->getMemory<x86::reg32>(0x6fd518));
    for (x86::sreg32 p = 0; p < players && p < 2; ++p)
        if (app->getMemory<x86::reg32>(0x5efa48 + x86::reg32(p) * 4) == car)
            return true;
    return false;
}

/* The game's own reverse (sub_405fd0, way 0), with a time to stop at so that
 * collisions do not turn it forward again. */
void backOff(win32::WinApplication* app, x86::reg32 car, x86::sreg32 tick, float seconds)
{
    app->getMemory<x86::reg32>(car + 0x7d4) = 1;
    app->getMemory<x86::reg32>(car + 0x658) = app->getMemory<x86::reg32>(car + 0x658) + 1;
    app->getMemory<x86::reg32>(car + 0x7d0) = x86::reg32(tick + x86::sreg32(seconds * kTicksPerSecond));
    app->getMemory<x86::reg8>(car + 0x620) = x86::reg8(app->getMemory<x86::reg8>(car + 0x620) | 0x40);
}

/* Back to driving forward after a reset.  The game's own reset (sub_429100)
 * puts the car back on the road facing along it, but leaves the reverse it was
 * in -- [+0x7d4] 1, its time [+0x7d0], bit 0x40 of [+0x620], the tries
 * [+0x658], the frames under 3 m/s [+0x7d8] -- so the car sat on the road
 * and drove backwards for the time it had left, then turned round. */
void driveForward(win32::WinApplication* app, x86::reg32 car)
{
    app->getMemory<x86::reg32>(car + 0x7d4) = 0;
    app->getMemory<x86::reg32>(car + 0x7d0) = 0;
    app->getMemory<x86::reg32>(car + 0x658) = 0;
    app->getMemory<x86::reg32>(car + 0x7d8) = 0;
    app->getMemory<x86::reg8>(car + 0x620) = x86::reg8(app->getMemory<x86::reg8>(car + 0x620) & ~0x40);
}

/* The game's own reset (sub_429100): what it does when a car has failed nine
 * tries at reversing ([+0x658]) or has spent a thousand frames under 3 m/s
 * ([+0x7d8]), and what the port runs up early when nothing else has worked.
 * The car is put back on the road, facing along it. */
void putBack(win32::WinApplication* app, x86::reg32 car, Opponent& o, x86::sreg32 tick)
{
    app->getMemory<x86::reg32>(car + 0x658) = 9;
    app->getMemory<x86::reg32>(car + 0x7d8) = 1001;
    o.progressAt = tick;
    o.stuckFrom = -1;
    o.crookedFrom = -1;
    o.fastAt = -1;
    o.tries = 0;
}

/* Learned hazards.  Some walls and posts are in neither the node data nor the
 * objects' lists (the collision mesh alone), so no look ahead can see them --
 * but the first car to drive into one can tell the rest where it is: the
 * point it touched, at speed, is kept, and dodge() steers every opponent round
 * it like an object.  Hits within a few metres of each other are one hazard,
 * which grows a little with each. */
struct Hazard { float x, z, radius; int hits; };
constexpr int kMaxHazards = 16;
constexpr float kHazardFrom = 5.0f, kHazardMerge = 3.0f, kHazardRadius = 2.5f, kHazardMost = 4.5f;
Hazard s_hazards[kMaxHazards];
int s_hazardCount = 0;
x86::sreg32 s_hazardNodes = -1;

void learnHazard(win32::WinApplication* app, x86::reg32 car)
{
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(0x5dd940));
    if (count != s_hazardNodes)
    {
        s_hazardNodes = count;   // another track
        s_hazardCount = 0;
    }
    const float x = app->getMemory<float>(car + kCarTouchAt), z = app->getMemory<float>(car + kCarTouchAt + 8);
    for (int k = 0; k < s_hazardCount; ++k)
        if ((s_hazards[k].x - x) * (s_hazards[k].x - x) + (s_hazards[k].z - z) * (s_hazards[k].z - z) < kHazardMerge * kHazardMerge)
        {
            ++s_hazards[k].hits;
            s_hazards[k].radius = SDL_min(kHazardMost, s_hazards[k].radius + 0.3f);
            return;
        }
    if (s_hazardCount < kMaxHazards)
    {
        s_hazards[s_hazardCount++] = { x, z, kHazardRadius, 1 };
        if (aiTracing())
            SDL_Log("[AI] hazard %d learned at %.0f, %.0f (a car hit it at %.1f m/s)", s_hazardCount, double(x), double(z),
                    double(app->getMemory<float>(car + 0x4f4)));
    }
}

/* Stopped dead against a wall or a track object in front of it (kSuddenFrom
 * and on, above). */
bool hitObstacleAhead(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 kind = app->getMemory<x86::reg32>(car + kCarTouch) & kTouchKind;
    if (kind != kTouchWall && kind != kTouchObject)
        return false;
    float along = 0.0f;
    for (x86::reg32 q = 0; q < 3; ++q)
        along += (app->getMemory<float>(car + kCarTouchAt + 4 * q) - app->getMemory<float>(car + 0x98 + 4 * q))
                 * app->getMemory<float>(car + 0xd8 + 4 * q);
    return along > 0.0f;
}

/* Splits in the road, ahead of time.  Each track node's word at +0xc is the
 * road across it in slices, a bit to each: set where there is road to drive
 * on, the lowest set bit at the right-hand edge ([node+0x20] across) and the
 * highest at the left-hand one ([+0x1c], the negative side of [car+0x7b8]).
 * Most nodes are one run of set bits; where the road splits -- a fork, an
 * island, a pillar between the two ways -- there is a gap in it (the game's
 * camera looks for just that, sub_423fe0, and the opponents never did).  So
 * every opponent looks a couple of seconds down the road, and when the line
 * it is aiming for runs into the gap it picks the nearer way round and keeps
 * to it till it is past. */
struct RoadAcross
{
    unsigned mask = 0;
    int lo = 0, hi = -1;
    float left = 0.0f, right = 0.0f, width = 0.0f;   // width: of a slice
    bool split() const
    {
        if (hi < lo)
            return false;
        const unsigned run = ((2u << hi) - 1u) & ~((1u << lo) - 1u);
        return (mask & run) != run;
    }
    int sliceAt(float lateral) const
    {
        const int k = hi - int((lateral + left) / width);
        return k < lo ? lo : k > hi ? hi : k;
    }
    float edgeOf(int slice) const { return -left + float(hi - slice) * width; }  // its left-hand edge
};

RoadAcross roadAcross(win32::WinApplication* app, x86::sreg32 node)
{
    RoadAcross road;
    const x86::reg32 record = app->getMemory<x86::reg32>(0x5dd948) + x86::reg32(node) * 0x24;
    road.mask = app->getMemory<x86::reg16>(record + 0xc);
    road.left = groundRoadWall(app, record, false);
    road.right = groundRoadWall(app, record, true);
    for (int k = 0; k < 16; ++k)
        if (road.mask >> k & 1u)
        {
            if (road.hi < road.lo)
                road.lo = k;
            road.hi = k;
        }
    if (road.hi >= road.lo)
        road.width = (road.left + road.right) / float(road.hi - road.lo + 1);
    if (!(road.width > 0.5f))
        road.hi = road.lo - 1;
    return road;
}

float nodeDistance(win32::WinApplication* app, x86::sreg32 a, x86::sreg32 b)
{
    const x86::reg32 nodes = app->getMemory<x86::reg32>(0x5dd948);
    float sum = 0.0f;
    for (int q = 0; q < 3; ++q)
    {
        const float d = float(x86::sreg32(app->getMemory<x86::reg32>(nodes + x86::reg32(a) * 0x24 + q * 4))
                              - x86::sreg32(app->getMemory<x86::reg32>(nodes + x86::reg32(b) * 0x24 + q * 4))) / 65536.0f;
        sum += d * d;
    }
    return SDL_sqrtf(sum);
}

/* NFS_AI_FORK (1; 0/off for the driving as it was): a split in the road with
 * something in the middle of it -- a boulder, a pillar, the end of a divider --
 * is passed on one side or the other instead of driven into.  Two things were
 * wrong with it:
 *  - forkAhead stopped looking at the first split node the car's line was clear
 *    of, so a gap that widens into the line a few nodes on (the wedge of a fork)
 *    was only seen when it was the next node;
 *  - dodge only tried the lanes a full margin (two car half-widths and 0.8 m
 *    beside the object, 1.7 half-widths from the road's edge and the slices of
 *    the road's gap) away from the object, and a way round a boulder in a fork
 *    is often narrower than that: with none of them free it did nothing but
 *    ease off to 60% and drive into it.  Now, with no lane free by the full
 *    margins, it takes the lane through the widest gap left between the objects,
 *    the road's edges and its gaps (squeeze), that the car fits in with
 *    kSqueezeClear to spare, nearest the lane it had; and drives through the
 *    middle of a gap with less play than kSqueezeCenter.  Only the object
 *    itself, not its margins, then counts as being on it (the easing off). */
constexpr float kSqueezeClear = 0.3f;    // m between the car's side and what it passes, in a squeeze
constexpr float kSqueezeCenter = 1.0f;   // m of play in a gap under which the car takes its middle
constexpr float kSqueezeSpan = 30.0f;    // m along the road: objects this near the one it is on are passed together
constexpr float kSqueezeTight = 0.6f;    // the share of its speed it holds where nothing fits

float aiFork()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_FORK");
        if (value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0))
            return 0.0f;
        return 1.0f;
    }();
    return setting;
}

void forkAhead(win32::WinApplication* app, x86::reg32 car, int i, x86::sreg32 node, x86::sreg32 tick)
{
    Opponent& o = s_opponents[i];
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(0x5dd940));
    if (count <= 0 || node < 0 || node >= count)
        return;
    auto ahead = [&](x86::sreg32 from, x86::sreg32 to) {   // nodes from `from` on to `to`
        const x86::sreg32 d = to - from;
        return d < -count / 2 ? d + count : d > count / 2 ? d - count : d;
    };
    if (o.forkPast >= 0)
    {
        if (ahead(node, o.forkPast) >= 0 && tick < o.avoidUntil)
            return;
        o.forkPast = -1;
        o.avoidUntil = -1;
    }
    if (o.avoidUntil >= 0)
        return;   // stepping out of trouble already (unstick)
    const float forward = app->getMemory<float>(car + 0x4f4);
    const float reach = SDL_max(30.0f, (forward < 0.0f ? -forward : forward) * 2.5f);
    const float half = app->getMemory<float>(car + 0x114);
    const float aim = app->getMemory<float>(car + 0x7b4);
    float along = 0.0f;
    x86::sreg32 previous = node;
    for (int step = 0; step <= 40 && along <= reach; ++step)
    {
        const x86::sreg32 m = (node + step) % count;
        along += step ? nodeDistance(app, previous, m) : 0.0f;
        previous = m;
        const RoadAcross road = roadAcross(app, m);
        if (!road.split())
            continue;
        // The slices its car would cover, there.
        const int from = road.sliceAt(aim + half), to = road.sliceAt(aim - half);
        bool clear = true;
        for (int k = from; k <= to; ++k)
            clear = clear && (road.mask >> k & 1u);
        if (clear)
        {
            if (aiFork() > 0.0f)
                continue;   // clear here: the gap may widen into its line further on
            return;
        }
        // The nearer run of road, and in it the line nearest the one it had.
        float best = 0.0f, bestOff = 1e9f;
        for (int k = road.lo; k <= road.hi; ++k)
        {
            if (!(road.mask >> k & 1u) || (k > road.lo && (road.mask >> (k - 1) & 1u)))
                continue;
            int top = k;
            while (top < road.hi && (road.mask >> (top + 1) & 1u))
                ++top;
            const float low = road.edgeOf(top) + half * 2.2f, high = road.edgeOf(k) + road.width - half * 2.2f;
            const float line = high > low ? (aim < low ? low : aim > high ? high : aim) : (road.edgeOf(top) + road.edgeOf(k) + road.width) * 0.5f;
            const float off = line > aim ? line - aim : aim - line;
            if (off < bestOff)
            {
                bestOff = off;
                best = line;
            }
        }
        if (bestOff > 1e8f)
            return;
        x86::sreg32 past = m;
        for (int k = 0; k < 40 && roadAcross(app, (past + 1) % count).split(); ++k)
            past = (past + 1) % count;
        o.avoidLateral = best;
        o.avoidUntil = tick + 8 * kTicksPerSecond;
        o.forkPast = past;
        if (aiTracing())
            SDL_Log("[AI] car %d at node %d: road splits at %d..%d (%.0f m on), aiming %.1f: keeps to %.1f", i, int(node),
                    int(m), int(past), double(along), double(aim), double(best));
        return;
    }
}

/* Flashing the player out of the way.  An opponent held up right behind the
 * player -- in its slipstream, wanting to go faster than it is -- for two
 * seconds flicks its lights between full beam and what they were, [+0x660]
 * (1 dipped, 2 full beam, 0 off: set at the start of the race by
 * sub_42bcb0 and not touched again for an opponent), four times, then waits;
 * three seconds on and still held up, it does it again. */
constexpr x86::sreg32 kFlashTicks = 6;   // each on or off
constexpr int kFlashes = 4;

void signal(win32::WinApplication* app, x86::reg32 car, int i)
{
    Opponent& o = s_opponents[i];
    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    float brainWait = 2.0f;
    const bool useBrain = aiBrainOn() && !networkRace(app) && !playersCar(app, car);
    if (useBrain)
        aiWantsFlash(i, brainWait);
    if (o.flashFrom >= 0)
    {
        const x86::sreg32 phase = (tick - o.flashFrom) / kFlashTicks;
        if (phase >= 0 && phase < 2 * kFlashes)
        {
            const x86::reg32 bright = o.flashKept == 2 ? 1 : 2;
            app->getMemory<x86::reg32>(car + 0x660) = phase % 2 == 0 ? bright : o.flashKept;
            return;
        }
        app->getMemory<x86::reg32>(car + 0x660) = o.flashKept;
        o.flashFrom = -1;
        o.behindFrom = tick;
        o.behindWait = useBrain ? brainWait * 1.5f : 3.0f;
    }
    if (tick < x86::sreg32(app->getMemory<x86::reg32>(car + 0x65c)))
        return;
    const float px = app->getMemory<float>(car + 0x98), py = app->getMemory<float>(car + 0x9c),
                pz = app->getMemory<float>(car + 0xa0);
    const float fx = app->getMemory<float>(car + 0xd8), fy = app->getMemory<float>(car + 0xdc),
                fz = app->getMemory<float>(car + 0xe0);
    const float rx = app->getMemory<float>(car + 0xc0), ry = app->getMemory<float>(car + 0xc4),
                rz = app->getMemory<float>(car + 0xc8);
    auto relative = [&](x86::reg32 other, float& along, float& across) {
        const float dx = app->getMemory<float>(other + 0x98) - px, dy = app->getMemory<float>(other + 0x9c) - py,
                    dz = app->getMemory<float>(other + 0xa0) - pz;
        along = dx * fx + dy * fy + dz * fz;
        across = dx * rx + dy * ry + dz * rz;
    };
    // The player's car, [0x5efa48]; with two on one screen ([0x6fd3b0] 1) the
    // second's too, the nearer of them in front.
    float along = 1e9f, across = 0.0f;
    x86::reg32 target = 0;
    for (x86::reg32 p = 0; p < (app->getMemory<x86::reg32>(0x6fd3b0) == 1 ? 2u : 1u); ++p)
    {
        const x86::reg32 player = app->getMemory<x86::reg32>(0x5efa48 + p * 4);
        float a = 0.0f, c = 0.0f;
        if (!player || player == car)
            continue;
        relative(player, a, c);
        if (!target || (a > 0.0f && (along < 0.0f || a < along)))
        {
            target = player;
            along = a;
            across = c;
        }
    }
    if (!target)
        return;
    const float speed = app->getMemory<float>(car + 0x4f4);
    const float want = app->getMemory<float>(car + 0x7b0);
    const float facing = fx * app->getMemory<float>(target + 0xd8) + fy * app->getMemory<float>(target + 0xdc)
                         + fz * app->getMemory<float>(target + 0xe0);
    bool behind = along > 3.0f && along < 16.0f && across > -2.5f && across < 2.5f && facing > 0.9f
                  && speed > 10.0f && want > speed + 1.0f && app->getMemory<x86::reg32>(car + 0x7d4) != 1;
    // Held up by the player, not by another opponent in between.
    for (int k = 0; behind && k < carsInRace(app); ++k)
    {
        const x86::reg32 other = kCars + kCarSize * x86::reg32(k);
        if (k == i || other == target)
            continue;
        float a = 0.0f, c = 0.0f;
        relative(other, a, c);
        if (a > 0.0f && a < along && c > -2.5f && c < 2.5f)
            behind = false;
    }
    if (behind)
    {
        if (o.behindFrom < 0)
            o.behindFrom = tick;
        o.behindLast = tick;
    }
    else if (o.behindFrom >= 0 && tick - o.behindLast > kTicksPerSecond / 2)
    {
        o.behindFrom = -1;
        o.behindWait = useBrain ? brainWait : 2.0f;
    }
    if (behind && o.behindFrom >= 0 && float(tick - o.behindFrom) >= o.behindWait * kTicksPerSecond)
    {
        o.flashKept = app->getMemory<x86::reg32>(car + 0x660);
        o.flashFrom = tick;
        if (aiTracing())
            SDL_Log("[AI] car %d held up %.1fs behind the player (%.1f m): flashes its lights", i,
                    double(tick - o.behindFrom) / kTicksPerSecond, double(along));
    }
}

/* Turned back after a knock (NFS_AI_REALIGN, 1; up to 2, 0/off none).
 *
 * An opponent is pushed, not driven through its wheels (sub_4071a0), and the
 * torque that turns it towards the way it wants to go is gentle: knocked off
 * line by a wall or a car, it went on the way it was left pointing, into the
 * wall again or across the road, as if it had not noticed.  So for
 * kRealignSeconds after it last touched anything ([car+0x170] nonzero) a racer
 * still going (kRealignSpeed or more forwards, on its wheels, not reversing)
 * and turned off the way it wants to go -- the heading error aiHeading works
 * out, kRealignLeast to kRealignMostOff of a turn -- has its spin about its
 * up eased towards turning it back: kRealignRate times the angle, at most
 * kRealignMost rad/s, in kRealignEase seconds.  Which way: the way it wants to
 * go ([0x56ec5c], in turns) against its right (+0xc0) -- a positive spin about
 * up turns the car towards its right (native_surface.cpp, airSteer).  Whether
 * a turn's angle is atan2 of x over z or of z over x is read off the car's own
 * heading ([0x56ec64], the same reckoning), whichever of the two gives its
 * forward axis (+0xd8); neither, and nothing is done.  A car already turning back faster is left to it.  The spin goes
 * where the game keeps it, the world's (+0xe4) and the car's own (+0x4fc).
 * More than kRealignMostOff off -- turned across the road -- is the crooked
 * reset's (unstick, below). */
constexpr float kRealignSeconds = 1.5f;
constexpr float kRealignSpeed = 4.0f;      // m/s forwards
constexpr float kRealignLeast = 0.015f;    // of a turn: 5 degrees
constexpr float kRealignMostOff = 0.25f;   // of a turn: 90 degrees
constexpr float kRealignRate = 3.0f;       // per second, times the angle
constexpr float kRealignMost = 1.5f;       // rad/s
constexpr float kRealignEase = 0.2f;       // s

float realignSetting()
{
    static const float value = [] {
        const char* text = SDL_getenv("NFS_AI_REALIGN");
        if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(text));
        return parsed > 0.0f ? SDL_min(parsed, 2.0f) : 1.0f;
    }();
    return value;
}

void realign(win32::WinApplication* app, x86::reg32 car, int i)
{
    const float setting = realignSetting();
    if (setting <= 0.0f)
        return;
    Opponent& o = s_opponents[i];
    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    const x86::sreg32 last = o.realignTick;
    o.realignTick = tick;
    if (tick < last)
        o.realignUntil = -1;   // a new race
    if (app->getMemory<x86::reg32>(car + kCarTouch) != 0)
        o.realignUntil = tick + x86::sreg32(kRealignSeconds * kTicksPerSecond);
    if (tick > o.realignUntil || last < 0 || tick <= last)
        return;
    if (tick < x86::sreg32(app->getMemory<x86::reg32>(car + 0x65c)) || app->getMemory<x86::reg16>(car + 0x164) != 0
        || app->getMemory<x86::reg32>(car + 0x7d4) == 1 || app->getMemory<float>(car + 0x4f4) < kRealignSpeed)
        return;   // not yet racing, in the air, reversing, or all but stopped
    const float off = o.heading < 0.0f ? -o.heading : o.heading;
    if (off < kRealignLeast || off > kRealignMostOff)
        return;
    float right[3], up[3], forward[3], w[3];
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        right[k] = app->getMemory<float>(car + 0xc0 + 4 * k);
        up[k] = app->getMemory<float>(car + 0xcc + 4 * k);
        forward[k] = app->getMemory<float>(car + 0xd8 + 4 * k);
        w[k] = app->getMemory<float>(car + 0xe4 + 4 * k);
    }
    // A turn's angle as a level direction: x = sin, z = cos (atan2 of x over z), or the other way.
    const float fLength = SDL_sqrtf(forward[0] * forward[0] + forward[2] * forward[2]);
    if (fLength < 0.5f)
        return;
    const float facing = o.facing * 6.2831853f;
    const float xz = (SDL_sinf(facing) * forward[0] + SDL_cosf(facing) * forward[2]) / fLength;
    const float zx = (SDL_cosf(facing) * forward[0] + SDL_sinf(facing) * forward[2]) / fLength;
    const bool xOverZ = xz > 0.9f;
    if (!xOverZ && zx <= 0.9f)
        return;
    const float wantAngle = o.want * 6.2831853f;
    const float wantX = xOverZ ? SDL_sinf(wantAngle) : SDL_cosf(wantAngle);
    const float wantZ = xOverZ ? SDL_cosf(wantAngle) : SDL_sinf(wantAngle);
    const float toRight = wantX * right[0] + wantZ * right[2];
    const float sign = toRight >= 0.0f ? 1.0f : -1.0f;
    const float target = sign * SDL_min(kRealignRate * off * 6.2831853f, kRealignMost) * setting;
    const float yaw = w[0] * up[0] + w[1] * up[1] + w[2] * up[2];
    if (sign * yaw >= sign * target)
        return;   // already turning back as fast
    const float dt = float(tick - last) / kTicksPerSecond;
    const float step = (target - yaw) * SDL_min(1.0f, dt / kRealignEase);
    for (x86::reg32 k = 0; k < 3; ++k)
        app->getMemory<float>(car + 0xe4 + 4 * k) = w[k] + up[k] * step;
    app->getMemory<float>(car + 0x4fc) = app->getMemory<float>(car + 0x4fc) + step;
    if (aiTracing())
        SDL_Log("[AI] car %d knocked %+.2f turns off: yaw %+.2f towards %+.2f", i, double(o.heading), double(yaw),
                double(target));
}

/* NFS_AI_DODGE (1; 0 off): objects in the road.  The opponents knew nothing of
 * the solid things that stand on the track -- a boulder where the road splits
 * round it, a wall or a pillar in the middle -- and drove into them (they are
 * not in the node data, only in each block's list of objects, and a car steers
 * for its lane whatever is on it).  Here each opponent looks ahead, kDodgeLook
 * seconds, at the objects of the blocks it is in and the two after
 * (native_objects.cpp hardObjects: the ones that stay put, not the trees and
 * lamp posts, which it just knocks down), puts each one across the road as
 * lanes it must keep out of -- the object's reach and the car's own width
 * either side, with room to spare -- and when the lane it is steering for falls
 * in one moves it to the nearest free lane in the road (not across a gap of
 * the road, not into another object), and holds to that choice till it is
 * past.  The lane eases there at the pace the distance leaves it, never in a
 * snap, so the car is not unsettled; and only if it is still on the object when
 * it is close does it ease off, so that it never has to swerve at speed. */
constexpr float kDodgeLook = 3.0f, kDodgeMin = 40.0f, kDodgeMax = 170.0f;
constexpr float kDodgeLeastSpeed = 1.5f;   // m/s: even a car crawling off a wall steers round it
constexpr float kDodgeRoom = 2.0f;      // car half-widths either side of an object
constexpr float kDodgeEdge = 1.7f;      // and from the road's edge
constexpr float kDodgeSlowest = 3.0f, kDodgeFastest = 12.0f;   // m/s the lane moves at


/* NFS_AI_CARS (1; 0 off): the opponents' keeping off one another.  The cars
 * in the road ahead -- up to kCarsLook metres, and those it is catching up
 * with -- are lanes to keep out of like the objects are (dodge), the car's own
 * width and theirs and half a metre between; a soft priority: the lane is
 * moved only where there is room to drive on the road, and never at the cost
 * of an object or a wall -- if the cars leave no way round the objects, the
 * cars are left out of it -- and a car right in front is only eased up for. */
constexpr float kCarsLook = 45.0f;

float aiAvoidCars()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_CARS");
        if (value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0))
            return 0.0f;
        return 1.0f;
    }();
    return setting;
}

float aiDodge()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_DODGE");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        return 1.0f;
    }();
    return setting;
}

/* The lane of [+0x7b4] written (written, in and out), moved round the objects ahead. */
void dodge(win32::WinApplication* app, x86::reg32 car, int i, x86::sreg32 node, x86::sreg32 tick, float& lane)
{
    Opponent& o = s_opponents[i];
    constexpr x86::reg32 kBlocks = 0x571370, kBlockSize = 0x5c0, kLastBlock = 0x5dd83c;
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    const float dt = SDL_clamp(float(tick - o.dodgeTick) / kTicksPerSecond, 0.0f, 0.1f);
    o.dodgeTick = tick;
    float target = lane;
    float slow = 1.0f;
    bool active = false;
    const float fwd = app->getMemory<float>(car + 0x4f4);
    const float speed = fwd < 0.0f ? -fwd : fwd;
    if (aiDodge() > 0.0f && base >= 0x400000 && base < 0x11000000 && count >= 8 && count <= 50000 && node >= 0
        && node < count && speed > kDodgeLeastSpeed && app->getMemory<x86::reg32>(car + 0x7d4) != 1)
    {
        const float px = app->getMemory<float>(car + 0x98), pz = app->getMemory<float>(car + 0xa0);
        float fx = app->getMemory<float>(car + 0xd8), fz = app->getMemory<float>(car + 0xe0);
        const float rx = app->getMemory<float>(car + 0xc0), rz = app->getMemory<float>(car + 0xc8);
        const float flen = SDL_max(1e-3f, std::sqrt(fx * fx + fz * fz));
        fx /= flen;
        fz /= flen;
        const float half = app->getMemory<float>(car + 0x114);
        const float look = SDL_clamp(speed * kDodgeLook, kDodgeMin, kDodgeMax);
        // Which way [+0x7b8] counts (as racingLine finds out).
        {
            const float offset = (px - nodeAt(app, x86::reg32(node), 0)) * rx + (pz - nodeAt(app, x86::reg32(node), 2)) * rz;
            const float lateral = app->getMemory<float>(car + 0x7b8);
            if (SDL_fabsf(offset) > 2.0f && SDL_fabsf(lateral) > 2.0f)
                s_positive = (offset > 0.0f) == (lateral > 0.0f) ? 1.0f : -1.0f;
        }
        // The road ahead: its nodes, and how far along each is.
        struct Step { x86::sreg32 node; float along, x, z, rx, rz, tx, tz; };
        Step steps[64];
        int n = 0;
        float along = 0.0f;
        for (int k = 0; k < 64 && along <= look + 30.0f; ++k)
        {
            const x86::sreg32 m = (node + k) % count, next = (m + 1) % count;
            if (k)
                along += nodeDistance(app, (node + k - 1) % count, m);
            float tx = nodeAt(app, x86::reg32(next), 0) - nodeAt(app, x86::reg32(m), 0);
            float tz = nodeAt(app, x86::reg32(next), 2) - nodeAt(app, x86::reg32(m), 2);
            const float tl = SDL_max(1e-3f, std::sqrt(tx * tx + tz * tz));
            tx /= tl;
            tz /= tl;
            // The road's right, the way the car's right is to its forward.
            const float turn = (rx * fz - rz * fx) >= 0.0f ? -1.0f : 1.0f;   // sign of right = turn * (fz, -fx)
            steps[n++] = { m, along, nodeAt(app, x86::reg32(m), 0), nodeAt(app, x86::reg32(m), 2), -turn * tz, turn * tx, tx, tz };
        }
        struct Block { float lo, hi, along; int step; float room; };
        Block blocked[40];
        int blocks = 0;
        const x86::reg32 own = app->getMemory<x86::reg32>(car + 0xc);
        const x86::reg32 total = app->getMemory<x86::reg32>(kLastBlock) + 1;
        if (own >= kBlocks && total > 0 && total < 4096 && own < kBlocks + total * kBlockSize && n > 1)
        {
            const x86::reg32 first = (own - kBlocks) / kBlockSize;
            for (x86::reg32 b = 0; b < 3 && blocks < 24; ++b)
            {
                HardObject found[24 + kMaxHazards];
                int objects = hardObjects(app, kBlocks + ((first + b) % total) * kBlockSize, found, 24);
                if (b == 0)
                    for (int q = 0; q < s_hazardCount; ++q)
                        found[objects++] = { s_hazards[q].x, s_hazards[q].z, s_hazards[q].radius, nullptr, 0 };
                for (int q = 0; q < objects && blocks < 24; ++q)
                {
                    const HardObject& h = found[q];
                    if ((h.x - px) * fx + (h.z - pz) * fz < -h.radius - 3.0f)
                        continue;   // behind it
                    int best = -1;
                    float nearest = 1e18f;
                    for (int k = 0; k < n; ++k)
                    {
                        const float d = (h.x - steps[k].x) * (h.x - steps[k].x) + (h.z - steps[k].z) * (h.z - steps[k].z);
                        if (d < nearest)
                        {
                            nearest = d;
                            best = k;
                        }
                    }
                    if (best < 0)
                        continue;
                    // Across the road from its middle there, by the lane's own count.
                    const Step& s = steps[best];
                    const float across = ((h.x - s.x) * s.rx + (h.z - s.z) * s.rz) * s_positive;
                    /* Its own outline, across the road and along it: a divider
                     * between two ways is long and thin, and a circle round it
                     * would cover the whole road. */
                    float reachLo = -h.radius, reachHi = h.radius, reach = h.radius;
                    if (h.points > 1)
                    {
                        reachLo = 1e9f;
                        reachHi = -1e9f;
                        reach = 0.0f;
                        for (int v = 0; v < h.points; ++v)
                        {
                            const float vx = h.outline[2 * v], vz = h.outline[2 * v + 1];
                            const float lat = (vx * s.rx + vz * s.rz) * s_positive;
                            reachLo = SDL_min(reachLo, lat);
                            reachHi = SDL_max(reachHi, lat);
                            reach = SDL_max(reach, SDL_fabsf(vx * s.tx + vz * s.tz));
                        }
                    }
                    if (s.along - reach > look)
                        continue;
                    const x86::reg32 record = base + x86::reg32(s.node) * kNodeSize;
                    const float left = groundRoadWall(app, record, false);
                    const float right = groundRoadWall(app, record, true);
                    if (across + reachHi < -left || across + reachLo > right)
                        continue;   // off the road
                    if (std::sqrt(nearest) > h.radius + SDL_max(left, right) + 4.0f)
                        continue;   // too far from the road to be on it
                    const float room = half * kDodgeRoom + 0.8f + SDL_min(speed, 80.0f) * 0.012f;   // wider at speed: the lane is not held to the centimetre
                    blocked[blocks++] = { across + reachLo - room, across + reachHi + room, SDL_max(0.0f, s.along - reach), best, room };
                }
            }
        }
        const int hard = blocks;   // the objects; the cars, which it keeps off if it can, come after
        if (aiAvoidCars() > 0.0f && n > 1)
        {
            for (int k = 0; k < carsInRace(app) && blocks < 40; ++k)
            {
                if (k == i)
                    continue;
                const x86::reg32 other = kCars + kCarSize * x86::reg32(k);
                const float dx = app->getMemory<float>(other + 0x98) - px, dz = app->getMemory<float>(other + 0xa0) - pz;
                const float aheadBy = dx * fx + dz * fz, across = dx * rx + dz * rz;
                const float theirs = app->getMemory<float>(other + 0x4f4);
                if (aheadBy < -2.0f || aheadBy > SDL_min(look, kCarsLook) || SDL_fabsf(across) > 7.0f)
                    continue;
                if (aheadBy > 8.0f && theirs > speed - 1.0f)
                    continue;   // not catching it up
                const float theirHalf = SDL_max(half, app->getMemory<float>(other + 0x114));
                const float where = app->getMemory<float>(car + 0x7b8) + s_positive * across * (rx * rx + rz * rz > 0.5f ? 1.0f : 0.0f);
                int step = 0;
                for (int q = 1; q < n; ++q)
                    if (SDL_fabsf(steps[q].along - aheadBy) < SDL_fabsf(steps[step].along - aheadBy))
                        step = q;
                const float room = half + theirHalf + 0.5f;
                blocked[blocks++] = { where - room, where + room, SDL_max(0.0f, aheadBy - 3.0f), step, 0.0f };
            }
        }
        if (blocks)
        {
            int usable = blocks;   // all of them, or the objects alone if the cars leave no way round
            // The lane it has now (kept, once chosen) against each object's.
            const float held = o.dodgeChosen < 1e8f ? o.dodgeChosen : lane;
            auto blockedAt = [&](float at, int skip) {
                for (int b = 0; b < usable; ++b)
                    if (b != skip && at > blocked[b].lo && at < blocked[b].hi)
                        return true;
                return false;
            };
            auto driveable = [&](float at, const Block& b) {
                const Step& s = steps[b.step];
                const x86::reg32 record = base + x86::reg32(s.node) * kNodeSize;
                const float left = groundRoadWall(app, record, false);
                const float right = groundRoadWall(app, record, true);
                if (at < -left + half * kDodgeEdge || at > right - half * kDodgeEdge)
                    return false;
                const RoadAcross road = roadAcross(app, s.node);
                if (road.hi < road.lo)
                    return true;
                for (int k = road.sliceAt(at + half); k <= road.sliceAt(at - half); ++k)
                    if (!(road.mask >> k & 1u))
                        return false;
                return true;
            };
            float bestLane = 0.0f, bestCost = 1e18f;
            auto search = [&]() {
                bestCost = 1e18f;
                for (int b = 0; b < usable; ++b)
                    for (int side = 0; side < 2; ++side)
                    {
                        const float at = side ? blocked[b].hi : blocked[b].lo;
                        if (blockedAt(at, b) && !(at <= blocked[b].lo || at >= blocked[b].hi))
                            continue;
                        bool free = true;
                        for (int c = 0; c < usable && free; ++c)
                            free = !(at > blocked[c].lo + 1e-3f && at < blocked[c].hi - 1e-3f);
                        if (!free || !driveable(at, blocked[b]))
                            continue;
                        const float cost = SDL_fabsf(at - held);
                        if (cost < bestCost)
                        {
                            bestCost = cost;
                            bestLane = at;
                        }
                    }
            };
            /* NFS_AI_FORK: no lane free by the full margins -- the lane through
             * the widest gap between the objects (the cores, without their
             * margins), the road's edges and the gaps in its slices at the
             * object it is on, nearest the lane it had. */
            bool tight = false;
            auto squeeze = [&]() -> bool {
                int critical = -1;
                for (int b = 0; b < hard; ++b)
                    if (lane > blocked[b].lo && lane < blocked[b].hi && (critical < 0 || blocked[b].along < blocked[critical].along))
                        critical = b;
                if (critical < 0)
                    return false;
                const Step& s = steps[blocked[critical].step];
                const x86::reg32 record = base + x86::reg32(s.node) * kNodeSize;
                const float left = groundRoadWall(app, record, false);
                const float right = groundRoadWall(app, record, true);
                struct Wall { float lo, hi; };
                Wall walls[48];
                int w = 0;
                for (int b = 0; b < hard && w < 40; ++b)
                    if (SDL_fabsf(blocked[b].along - blocked[critical].along) <= kSqueezeSpan
                        && blocked[b].hi - blocked[b].room > blocked[b].lo + blocked[b].room)
                        walls[w++] = { blocked[b].lo + blocked[b].room, blocked[b].hi - blocked[b].room };
                const RoadAcross road = roadAcross(app, s.node);
                for (int k = road.lo; k <= road.hi && w < 48; ++k)
                    if (!(road.mask >> k & 1u))
                        walls[w++] = { road.edgeOf(k), road.edgeOf(k) + road.width };
                for (int a = 1; a < w; ++a)   // by their near edge
                {
                    const Wall t = walls[a];
                    int c = a - 1;
                    for (; c >= 0 && walls[c].lo > t.lo; --c)
                        walls[c + 1] = walls[c];
                    walls[c + 1] = t;
                }
                const float need = 2.0f * half + 2.0f * kSqueezeClear;
                float fitAt = 0.0f, fitCost = 1e18f, widest = -1.0f, widestAt = 0.0f;
                auto gap = [&](float g0, float g1) {
                    const float width = g1 - g0;
                    if (width > widest)
                    {
                        widest = width;
                        widestAt = (g0 + g1) * 0.5f;
                    }
                    if (width < need)
                        return;
                    const float from = g0 + half + kSqueezeClear, to = g1 - half - kSqueezeClear;
                    const float at = to - from < kSqueezeCenter ? (from + to) * 0.5f : SDL_clamp(held, from, to);
                    if (SDL_fabsf(at - held) < fitCost)
                    {
                        fitCost = SDL_fabsf(at - held);
                        fitAt = at;
                    }
                };
                float cursor = -left;
                for (int q = 0; q < w; ++q)
                {
                    if (walls[q].lo > cursor)
                        gap(cursor, walls[q].lo);
                    cursor = SDL_max(cursor, walls[q].hi);
                }
                if (right > cursor)
                    gap(cursor, right);
                if (fitCost < 1e17f)
                {
                    bestLane = fitAt;
                    bestCost = fitCost;
                    return true;
                }
                if (widest < 0.0f)
                    return false;
                bestLane = widestAt;   // nothing fits: through the widest at least
                bestCost = SDL_fabsf(widestAt - held);
                tight = true;
                return true;
            };
            bool needed = blockedAt(lane, -1);
            bool squeezed = false;
            if (needed)
            {
                search();
                if (bestCost >= 1e17f && usable > hard)
                {
                    usable = hard;   // no way round the cars as well: the objects come first
                    needed = blockedAt(lane, -1);
                    if (needed)
                        search();
                }
                if (needed && bestCost >= 1e17f && aiFork() > 0.0f)
                    squeezed = squeeze();
            }
            if (needed)
            {
                if (bestCost < 1e17f)
                {
                    target = bestLane;
                    active = true;
                    if (o.dodgeChosen > 1e8f && aiTracing())
                        SDL_Log("[AI] car %d at node %d: object ahead (%d in the road, lanes %.1f..%.1f from %.0f m), lane %.1f -> %.1f", i,
                                int(node), blocks, double(blocked[0].lo), double(blocked[0].hi), double(blocked[0].along),
                                double(lane), double(bestLane));
                    o.dodgeChosen = bestLane;
                    if (squeezed && tight)
                        slow = SDL_min(slow, kSqueezeTight);
                }
                else
                {
                    slow = 0.6f;   // nowhere to go: at least slower
                    if (aiTracing() && tick - o.dodgeLogAt > kTicksPerSecond)
                    {
                        o.dodgeLogAt = tick;
                        SDL_Log("[AI] car %d at node %d: no way round the object ahead (lane %.1f in %.1f..%.1f from %.0f m, %d in the road)%s", i,
                                int(node), double(lane), double(blocked[0].lo), double(blocked[0].hi), double(blocked[0].along), blocks,
                                aiFork() > 0.0f ? "" : " -- NFS_AI_FORK=1 would squeeze through the widest gap");
                    }
                }
            }
            else if (o.dodgeChosen < 1e8f)
            {
                target = o.dodgeChosen;   // clear of it by the lane it had, keep the way it chose
                active = blockedAt(o.dodgeChosen, -1) ? false : true;
            }
            // Still on one when it is close: ease off.
            const float at = app->getMemory<float>(car + 0x7b8);
            for (int b = 0; b < blocks; ++b)
            {
                // Squeezing through: only the object itself (and the car's own width) counts as being on it.
                const float inset = squeezed && b < hard ? SDL_max(0.0f, blocked[b].room - half) : 0.0f;
                if (at > blocked[b].lo + inset && at < blocked[b].hi - inset)
                {
                    const float time = blocked[b].along / SDL_max(speed, 1.0f);
                    if (b < hard)
                        slow = SDL_min(slow, time < 0.7f ? 0.55f : time < 1.3f ? 0.75f : time < 2.0f ? 0.9f : 1.0f);
                    else
                        slow = SDL_min(slow, time < 0.5f ? 0.92f : 1.0f);   // a car: just not into its back
                }
            }
        }
        else
        {
            o.dodgeChosen = 1e9f;
        }
        if (!active && blocks && o.dodgeChosen < 1e8f)
            active = true;
        if (!blocks)
            active = false;
    }
    o.dodgeSlow = slow;
    if (!active)
        o.dodgeChosen = 1e9f;
    if (o.dodgeNow > 1e8f)
    {
        if (!active)
            return;   // nothing to do: the lane is left as it is
        o.dodgeNow = lane;
    }
    // Ease to the target at the pace the way ahead leaves it.
    const float goal = active ? target : lane;
    const float step = SDL_clamp(SDL_fabsf(goal - o.dodgeNow) / 0.6f, kDodgeSlowest, kDodgeFastest) * dt;
    const float gap = goal - o.dodgeNow;
    o.dodgeNow = SDL_fabsf(gap) <= step ? goal : o.dodgeNow + (gap > 0.0f ? step : -step);
    lane = o.dodgeNow;
    if (!active && SDL_fabsf(lane - goal) < 0.05f)
        o.dodgeNow = 1e9f;
    app->getMemory<float>(car + 0x7b4) = lane;
}

/* A hit against an immovable thing, head on: put back on the road at once.
 * Going kSuddenFrom (30 km/h) or more, then within kSuddenWithin its forward
 * speed gone to under a third of it (or whatever it bounced back at, still
 * under that) after a touch of a wall or track object ahead of it
 * (hitObstacleAhead: the point it touched is in front of its middle, anywhere
 * in the 180 degrees ahead, the 70 either way of a head-on hit among them) --
 * not a car, which the step aside and the reverse (unstick) are for, and not a
 * cop.  The touch is remembered for kSuddenWithin too: it is over by the time
 * the speed is, and the game's own reverse has begun by then. */
bool suddenStop(win32::WinApplication* app, x86::reg32 car, int i, x86::sreg32 node, x86::sreg32 tick)
{
    Opponent& o = s_opponents[i];
    if (tick < x86::sreg32(app->getMemory<x86::reg32>(car + 0x65c)) || (app->getMemory<x86::reg8>(car + 0x200) & kFlagCop))
        return false;
    const float forward = app->getMemory<float>(car + 0x4f4);
    const float within = kSuddenWithin * kTicksPerSecond;
    if (forward >= kSuddenFrom)
    {
        o.fastAt = tick;
        o.fastSpeed = forward;
    }
    if (hitObstacleAhead(app, car))
    {
        o.hitAt = tick;
        if (forward >= kHazardFrom && tick - o.hazardAt > 2 * kTicksPerSecond)
        {
            o.hazardAt = tick;
            learnHazard(app, car);
        }
    }
    if (o.fastAt < 0 || o.hitAt < 0 || float(tick - o.fastAt) > within || float(tick - o.hitAt) > within
        || o.hitAt + x86::sreg32(within) < o.fastAt || forward >= SDL_max(kSuddenStop, 0.3f * o.fastSpeed))
        return false;
    if (aiTracing())
        SDL_Log("[AI] car %d (%s) stopped dead (%.1f m/s, from %.1f m/s %.2fs before) against %s at node %d: put back on the road",
                i, driverOf(app, car).character, double(forward), double(o.fastSpeed), double(tick - o.fastAt) / kTicksPerSecond,
                (app->getMemory<x86::reg32>(car + kCarTouch) & kTouchKind) == kTouchWall ? "a wall" : "an object", int(node));
    o.hitAt = -1;
    putBack(app, car, o, tick);
    return true;
}

void unstick(win32::WinApplication* app, x86::reg32 car, int i)
{
    Opponent& o = s_opponents[i];
    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    const x86::sreg32 node = x86::sreg32(app->getMemory<x86::reg32>(car + 0x1c));
    // A new race, or the car put back somewhere else: start over.
    if (tick < o.lastTick || tick - o.lastTick > kTicksPerSecond || node < o.node - 30 || node > o.node + 30)
    {
        if (o.flashFrom >= 0 && tick >= o.lastTick)
            app->getMemory<x86::reg32>(car + 0x660) = o.flashKept;
        if (tick >= o.lastTick && app->getMemory<x86::reg32>(car + 0x7d4) == 1 && o.lastTick != 0)
            driveForward(app, car);   // put back far away (the game's reset)
        o = Opponent();
        o.node = node;
        o.progressAt = tick;
    }
    {
        /* Put back somewhere else (the game's reset, or putBack's): drive on. */
        const float x = app->getMemory<float>(car + 0x98), z = app->getMemory<float>(car + 0xa0);
        const float dx = x - o.placeX, dz = z - o.placeZ;
        if (o.placed && dx * dx + dz * dz > kPutBackJump * kPutBackJump && tick >= o.lastTick)
        {
            if (app->getMemory<x86::reg32>(car + 0x7d4) == 1)
            {
                if (aiTracing())
                    SDL_Log("[AI] car %d put back %.0f m away, still in reverse: driving forward", i,
                            double(std::sqrt(dx * dx + dz * dz)));
                driveForward(app, car);
            }
            o.progressAt = tick;
            o.stuckFrom = -1;
            o.crookedFrom = -1;
            o.tries = 0;
        }
        o.placeX = x;
        o.placeZ = z;
        o.placed = true;
    }
    o.lastTick = tick;
    const bool brainManaged = aiBrainOn() && !networkRace(app) && !playersCar(app, car);
    if (!brainManaged)
    {
        forkAhead(app, car, i, node, tick);
        /* After getting stuck it keeps to another line across the road for a
         * while (unstick, below): the lane the game gives it, [+0x7b4], set each
         * frame before sub_408870 steers it there. */
        if (o.avoidUntil >= 0)
        {
            if (tick < o.avoidUntil)
                app->getMemory<float>(car + 0x7b4) = o.avoidLateral;
            else
                o.avoidUntil = -1;
        }
        else if (o.forkPast < 0 && !playersCar(app, car))
        {
            /* The racing line (racingLine): from the lane the game gave. */
            const float lane = app->getMemory<float>(car + 0x7b4);
            if (lane != o.laneWritten)
                o.laneBase = lane;
            const float fwd = app->getMemory<float>(car + 0x4f4);
            o.laneWritten = racingLine(app, car, i, node, fwd < 0.0f ? -fwd : fwd, o.laneBase);
            app->getMemory<float>(car + 0x7b4) = o.laneWritten;
            dodge(app, car, i, node, tick, o.laneWritten);   // round the objects in the road
        }
        if (o.avoidUntil >= 0 && o.forkPast >= 0 && !playersCar(app, car))
        {
            float lane = app->getMemory<float>(car + 0x7b4);
            dodge(app, car, i, node, tick, lane);
        }
    }
    if (node > o.node)
    {
        o.node = node;
        o.progressAt = tick;
        o.tries = 0;
    }
    if (!brainManaged)
    {
        const float want = app->getMemory<float>(car + 0x7b0);
        if (want != o.wantWritten && want != o.wantCapped && want > 0.0f)
        {
            float boost = driverOf(app, car).corners * (1.0f + (aiPace() - 1.0f) * 0.5f) * beginnerCorners(app);
            const float fade = SDL_clamp((want - kMarginFrom) / (kMarginTo - kMarginFrom), 0.0f, 1.0f) * aiMargin();
            boost = 1.0f + (boost - 1.0f) * (1.0f - fade);
            o.wantWritten = want * boost;
            o.wantCapped = 0.0f;
            app->getMemory<float>(car + 0x7b0) = o.wantWritten;
        }
        const float aim = app->getMemory<float>(car + 0x7b0);
        if (o.wantWritten > 0.0f && (aim == o.wantWritten || aim == o.wantCapped))
        {
            const float fwd = app->getMemory<float>(car + 0x4f4);
            const CarHandling& handling = carHandling(carBody(app, car));
            /* Far behind the player (rubberTick): every bend braked for as it
             * allows, whatever NFS_AI_FAST says, down to kRubberSlowest of the
             * aim -- it is driven through the track, not left to the game's
             * aim and the walls. */
            const bool driven = o.flawless > kDrivenFrom;
            const float capped = bendCap(app, node, fwd < 0.0f ? -fwd : fwd, handling,
                                         kBendMargin * driverOf(app, car).corners, driven ? 1.0f : 0.0f);
            /* The floor of a share of the aim keeps them from crawling through
             * ordinary bends; a hairpin or a right angle (a cap under kSharpShare
             * of the aim) is braked for in full, or the car spins in it. */
            const float floorShare = capped < kSharpShare * o.wantWritten ? 0.0f : (driven ? kRubberSlowest : kBendSlowest);
            float cut = SDL_max(floorShare * o.wantWritten, SDL_min(o.wantWritten, capped));
            cut = SDL_min(cut, o.wantWritten * o.dodgeSlow);   // an object in the road still ahead of it (dodge)
            if (o.lit && cut >= o.wantWritten * 0.999f)
                cut = o.wantWritten * kLiftAim;   // a sip burning on a straight (aiNitro)
            cut = SDL_max(cut * (1.0f + kRubberAim * o.rubber * aiRubber()), o.tow * 1.03f);   // far behind the player (rubberTick)
            if (cut != aim)
            {
                if (aiTracing() && cut < o.wantWritten && aim == o.wantWritten)
                    SDL_Log("[AI] car %d braking for a bend: aim %.1f -> %.1f m/s at %.1f, node %d", i, double(aim),
                            double(cut), double(fwd), int(node));
                app->getMemory<float>(car + 0x7b0) = cut;
            }
            o.wantCapped = cut;
        }
    }
    if (aiTracing() && (app->getMemory<x86::reg32>(car + kCarTouch) & kTouchKind) == kTouchWall
        && tick - o.wallAt > 2 * kTicksPerSecond)
    {
        const float fwd = app->getMemory<float>(car + 0x4f4);
        if (SDL_fabsf(fwd) >= 20.0f)
        {
            o.wallAt = tick;
            static int hits = 0;
            SDL_Log("[AI] WALL HIT #%d car %d at %.0f km/h (aim %.1f) node %d, bend %.2f", ++hits, i,
                    double(SDL_fabsf(fwd) * 3.6f), double(app->getMemory<float>(car + 0x7b0)), int(node),
                    double(bendAhead(app, node, 100.0f)));
        }
    }
    // Hit head-on at speed: back on the road now, even in the air or in reverse.
    if (suddenStop(app, car, i, node, tick))
        return;
    // Not yet racing, or airborne.
    if (tick < x86::sreg32(app->getMemory<x86::reg32>(car + 0x65c)) || app->getMemory<x86::reg16>(car + 0x164) != 0)
        return;
    const Driver& driver = driverOf(app, car);
    const float forward = app->getMemory<float>(car + 0x4f4);
    const float speed = forward < 0.0f ? -forward : forward;
    const float turned = o.heading < 0.0f ? -o.heading : o.heading;
    const float still = float(tick - o.progressAt) / kTicksPerSecond;
    const bool reversing = app->getMemory<x86::reg32>(car + 0x7d4) == 1;
    const bool stuck = (speed < 3.0f && still > driver.patience)
                       || (turned > 0.3f && speed < 8.0f && still > driver.patience * 0.75f);
    /* Turned well across the road and barely moving -- nose into a wall or a
     * post, or backing into whatever is behind it -- it is not going to drive
     * itself round, and neither the step aside nor the reverse below is going
     * to do it; the game's own reset is a thousand frames of that away.  A few
     * seconds of it and the car goes back on the road, whatever the driver's
     * patience.  The timer is kept through the tries below -- a reverse is
     * slower than kCrookedSpeed too -- and cleared only once the car is
     * driving and pointing along the road again. */
    if (turned > kCrookedTurns && speed < kCrookedSpeed)
    {
        if (o.crookedFrom < 0)
            o.crookedFrom = tick;
        else if (float(tick - o.crookedFrom) >= kCrookedSeconds * kTicksPerSecond)
        {
            if (aiTracing())
                SDL_Log("[AI] car %d (%s) %+.2f turns off the road at %.1f m/s for %.1fs at node %d: put back on the road",
                        i, driver.character, double(o.heading), double(speed),
                        double(tick - o.crookedFrom) / kTicksPerSecond, int(node));
            putBack(app, car, o, tick);
            return;
        }
    }
    else if (speed > kRecoveredSpeed && turned < kRecoveredTurns)
        o.crookedFrom = -1;
    if (!stuck)
    {
        o.stuckFrom = -1;
        return;
    }
    if (o.stuckFrom < 0)
        o.stuckFrom = tick;
    const float stuckFor = float(tick - o.stuckFrom) / kTicksPerSecond;
    // Nothing has helped: the game's own reset, now rather than in 30 s.
    if (stuckFor > 3.0f * (driver.backOff + 1.0f) || o.tries >= 3)
    {
        if (aiTracing())
            SDL_Log("[AI] car %d stuck %.1fs at node %d: put back on the road", i, double(stuckFor), int(node));
        putBack(app, car, o, tick);
        return;
    }
    /* In a clump the one in front drives away and the ones behind make room:
     * each steps aside from the car ahead of it before it backs off.  The road runs from
     * -left to right across ([node+0x1c] and [+0x20], 16.16), the car half as
     * wide as [+0x114]. */
    const Surroundings near = around(app, car, i);
    const x86::reg32 record = app->getMemory<x86::reg32>(0x5dd948) + x86::reg32(node) * 0x24;
    const float left = groundRoadWall(app, record, false);
    const float right = groundRoadWall(app, record, true);
    const float half = app->getMemory<float>(car + 0x114);
    const float lateral = app->getMemory<float>(car + 0x7b8);
    auto keepTo = [&](float target, const char* why) {
        const float lowest = -left + half * 1.5f, highest = right - half * 1.5f;
        if (!(highest > lowest))
            return;
        o.avoidLateral = target < lowest ? lowest : target > highest ? highest : target;
        o.avoidUntil = tick + 4 * kTicksPerSecond;
        o.forkPast = -1;
        if (aiTracing())
            SDL_Log("[AI] car %d %s at node %d across %.1f (road %.1f..%.1f): keeps to %.1f", i, why, int(node),
                    double(lateral), double(-left), double(right), double(o.avoidLateral));
    };
    if (o.avoidUntil < 0 || o.forkPast >= 0)
    {
        if (near.blockedAhead)
            keepTo(lateral + (near.aheadAcross > 0.0f ? -1.0f : 1.0f) * 4.0f * half, "behind a car");
        else if (turned < 0.12f)
        {
            /* Facing the right way, nothing ahead but the road itself: a wall,
             * a post, the island between the two ways of a fork that the
             * look ahead (forkAhead) did not know of.  A few metres aside,
             * to where there is more road first, the other way next try --
             * not across to the far edge, which on a wide stretch is the
             * kerb and the buildings. */
            const bool roomier = lateral < (right - left) * 0.5f;
            const bool toRight = o.tries % 2 == 0 ? roomier : !roomier;
            keepTo(lateral + (toRight ? 1.0f : -1.0f) * 5.0f * half, "against a wall");
        }
    }
    if (o.tries < 2 && (near.blockedAhead || near.blockedBehind || turned < 0.3f))
    {
        /* The step aside first, twice, and backing off only when that has
         * not worked: reversing at once, in a crowd or in the wet, only
         * backs into the next car or spins on the spot (the races with it
         * so came out slower). */
        ++o.tries;
        o.progressAt = tick + kTicksPerSecond;
        return;
    }
    if (!reversing)
    {
        // Each try a little longer; each slot on its own time.
        const float seconds = driver.backOff * (1.0f + 0.35f * float(o.tries)) + 0.1f * float(i % 4);
        backOff(app, car, tick, seconds);
        ++o.tries;
        o.progressAt = tick + x86::sreg32(seconds * kTicksPerSecond);  // give it the reverse and a moment after
        if (aiTracing())
            SDL_Log("[AI] car %d (%s) stuck at node %d, speed %.1f, heading %+.2f: backs off %.1fs (try %d)"
                    " [ahead %d behind %d]", i, driver.character, int(node), double(speed), double(o.heading),
                    double(seconds), o.tries, int(near.blockedAhead), int(near.blockedBehind));
    }
}

/* Port: the opponents' nitro (NFS_NITRO_AI, on; `0` or `off` for none;
 * NFS_NITRO_AI_FILL, 30 s for a full bottle).  They never go looking for a
 * refill: theirs fills at a steady rate, whoever they are and however the race
 * has gone, so a car that has spun and lost half a minute still has one to
 * spend.  Each use is a sip -- kSip of the bottle -- taken where it does some
 * good and no harm:
 *
 * - The push is the player's own (nitroPush, less the faster the car goes), so
 *   it is worth most low down: a car crawling out of a corner (under
 *   kCrawlSpeed and under kSlowShare of the speed it aims for, [+0x7b0]) spends
 *   one where the road runs kLookShort metres straight, and a car already at
 *   speed spends one on the straight it is on, which must run kLookLong metres
 *   straight.
 * - Never into a corner, a car or a wall: the bends are the track's own nodes
 *   (bendAhead), the other cars are looked for kClearAhead metres ahead, and the
 *   car must be pointing along the road ([0x56ec60], the way it wants to go
 *   against the way it points, aiHeading), off the ground (+0x164), out of
 *   reverse (+0x7d4) and not touching anything (+0x170).  A bend coming up
 *   within kStopLook puts out a bottle already burning, so a sip taken on the
 *   straight does not go into the corner with it.
 *
 * How hard it burns is left for the flames (aiNitroBurn, native_particles.cpp).
 * Racers only, and never a player's own car; network races are left alone. */
/* NFS_AI_GYRO (1; 0 off; up to 2): a gyroscope for the opponents, the way a boat
 * is kept upright on the waves, for the turning of the car.  A racer that slides
 * or spins off its line ends up across the road and loses the seconds it takes
 * to come back (or a reset).  Each frame a controller -- a PD one, on the car's
 * heading against the way the track runs there -- pulls its yaw rate, the
 * angular velocity about the world's up ([+0xe8]), towards what keeps it along
 * the track: the rate the track itself turns at (speed times its curvature
 * over the next kGyroLook metres: the feed-forward) plus kGyroKp times the
 * error, and what it has beyond kGyroYawDead of spin on top of that is taken
 * out.  It does not fight the steering: an error under kGyroDead (7 degrees:
 * lane changes, dodging, a car cutting a bend) is left alone, and only what is
 * over it counts.  And it lets go of a car that has been turned a long way --
 * full strength to kGyroFull, none at kGyroGone -- so a really big hit (a
 * head-on, a roll) still turns it, and the put-back and realign (unstick,
 * realign) deal with it as before.  The pull is kGyroRate a second of the
 * difference, at most half of it a frame.  Which way the yaw rate turns the
 * heading is learned from the cars themselves (a few seconds of racing) rather
 * than assumed, and nothing is done till it is sure: with it wrong the
 * controller would spin the cars.  A cop's hit takes it away for a moment
 * (copContact): a pursuit's ram is meant to move the car. */
constexpr float kGyroDead = 0.12f, kGyroYawDead = 0.7f;    // rad, rad/s left alone
constexpr float kGyroKp = 3.0f, kGyroMaxYaw = 1.6f;        // 1/s on the error; rad/s at most asked of it
constexpr float kGyroRate = 9.0f;                           // 1/s of the difference taken out
constexpr float kGyroFull = 1.2f, kGyroGone = 2.0f;         // rad: strength falls off between them
constexpr float kGyroLook = 12.0f, kGyroSlowest = 6.0f;     // m of track for its turn; m/s the car is going at least

/* A cop's hit takes the gyro away: while a racer touches another car
 * ([+0x170] nonzero and neither a wall nor a track object) with a cop's centre
 * within kCopTouchReach of its own -- the game says what kind of thing it
 * touched, not which car -- and kCopTouchHold after, so the push plays out. */
constexpr float kCopTouchReach = 7.0f;       // m, centre to centre: touching, near enough
constexpr float kCopTouchHold = 1.0f;        // s after the touch with no gyro

bool copContact(win32::WinApplication* app, x86::reg32 car, Opponent& o, x86::sreg32 tick)
{
    const x86::reg32 touch = app->getMemory<x86::reg32>(car + kCarTouch);
    const x86::reg32 kind = touch & kTouchKind;
    if (touch != 0 && kind != kTouchWall && kind != kTouchObject)
    {
        const float x = app->getMemory<float>(car + 0x98), y = app->getMemory<float>(car + 0x9c),
                    z = app->getMemory<float>(car + 0xa0);
        for (int k = 0; k < kMaxCars; ++k)
        {
            const x86::reg32 other = kCars + kCarSize * x86::reg32(k);
            if (other == car || !(app->getMemory<x86::reg8>(other + 0x200) & kFlagCop))
                continue;
            const float dx = app->getMemory<float>(other + 0x98) - x, dy = app->getMemory<float>(other + 0x9c) - y,
                        dz = app->getMemory<float>(other + 0xa0) - z;
            if (dx * dx + dy * dy + dz * dz <= kCopTouchReach * kCopTouchReach)
            {
                if (aiTracing() && tick >= o.copHitUntil)
                    SDL_Log("[AI] car %x hit by cop %d: no gyro for %.1f s", unsigned(car), k, double(kCopTouchHold));
                o.copHitUntil = tick + x86::sreg32(kCopTouchHold * kTicksPerSecond);
                break;
            }
        }
    }
    // Only inside the window it was set for: a new race's clock starts again from 0.
    const x86::sreg32 hold = x86::sreg32(kCopTouchHold * kTicksPerSecond);
    return tick < o.copHitUntil && tick >= o.copHitUntil - hold;
}

float aiGyro()
{
    static const float setting = []() {
        const char* value = SDL_getenv("NFS_AI_GYRO");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(value));
        return parsed >= 0.0f && parsed <= 2.0f ? parsed : 1.0f;
    }();
    return setting;
}

float wrapAngle(float a)
{
    return a - 6.28318531f * std::floor((a + 3.14159265f) / 6.28318531f);
}

void gyroTick(win32::WinApplication* app, x86::reg32 car, int i)
{
    static float s_turns = 0.0f;   // sum of (heading change) x (yaw rate): its sign is the way the yaw turns the heading
    Opponent& o = s_opponents[i];
    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    const float dt = SDL_clamp(float(tick - o.gyroTick) / kTicksPerSecond, 0.0f, 0.1f);
    o.gyroTick = tick;
    const float fx = app->getMemory<float>(car + 0xd8), fz = app->getMemory<float>(car + 0xe0);
    const float heading = std::atan2(fx, fz);
    const float change = wrapAngle(heading - o.gyroHeading);
    const bool known = o.gyroKnown;
    o.gyroHeading = heading;
    o.gyroKnown = true;
    const float forward = app->getMemory<float>(car + 0x4f4);
    const float speed = forward < 0.0f ? -forward : forward;
    float yaw = app->getMemory<float>(car + 0xe8);
    if (!known || dt <= 0.0f || app->getMemory<x86::reg16>(car + 0x164) != 0 || speed < kGyroSlowest)
        return;
    // Learn which way the yaw turns the heading, from a turn that is slow enough not to jump.
    if (SDL_fabsf(change) < 0.3f && SDL_fabsf(yaw) > 0.05f && SDL_fabsf(yaw) < 3.0f)
        s_turns = SDL_clamp(s_turns + change * yaw * 4.0f, -400.0f, 400.0f);
    const float setting = aiGyro();
    if (setting <= 0.0f || SDL_fabsf(s_turns) < 1.0f || (app->getMemory<x86::reg8>(car + 0x200) & (kFlagCop | 0x10))
        || app->getMemory<x86::reg32>(car + 0x7d4) == 1 || copContact(app, car, o, tick))
        return;
    const float sign = s_turns > 0.0f ? 1.0f : -1.0f;
    if (aiTracing())
    {
        static bool said = false;
        if (!said)
        {
            said = true;
            SDL_Log("[AI] gyro: the yaw rate [+0xe8] %s the heading (evidence %.1f)", sign > 0.0f ? "turns" : "turns against", double(s_turns));
        }
    }
    const x86::sreg32 node = x86::sreg32(app->getMemory<x86::reg32>(car + 0x1c));
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    if (base < 0x400000 || base >= 0x11000000 || count < 8 || count > 50000 || node < 0 || node >= count)
        return;
    auto tangent = [&](x86::sreg32 k) {
        const x86::reg32 a = x86::reg32(k % count), b = x86::reg32((k + 1) % count);
        return std::atan2(nodeAt(app, b, 0) - nodeAt(app, a, 0), nodeAt(app, b, 2) - nodeAt(app, a, 2));
    };
    const float here = tangent(node);
    float walked = 0.0f, ahead = here;
    for (int k = 1; k < 24 && walked < kGyroLook; ++k)
    {
        walked += nodeDistance(app, (node + k - 1) % count, (node + k) % count);
        ahead = tangent(node + k);
    }
    const float curvature = walked > 1.0f ? wrapAngle(ahead - here) / walked : 0.0f;   // rad of heading a metre
    const float feed = speed * curvature;                                               // rad/s of heading the track turns at
    /* Driven through (rubberTick): the heading it is steered to is the track's,
     * turned towards the lane it is to keep (pure pursuit: the more lane to
     * make up, the more it points to it, to 0.35 rad), and the controller has
     * nearly no dead zone and a harder pull -- the car is on rails. */
    float aimHeading = here, dead = kGyroDead, kp = kGyroKp, rate = kGyroRate;
    if (o.flawless > kDrivenFrom)
    {
        const float lane = app->getMemory<float>(car + 0x7b4), at = app->getMemory<float>(car + 0x7b8);
        const float turn = SDL_clamp((lane - at) * 0.08f, -0.35f, 0.35f);
        const float dx = std::sin(here) + s_positive * app->getMemory<float>(car + 0xc0) * turn;
        const float dz = std::cos(here) + s_positive * app->getMemory<float>(car + 0xc8) * turn;
        aimHeading = std::atan2(dx, dz);
        dead = kGyroDead * (1.0f - 0.85f * o.flawless);
        kp = kGyroKp * (1.0f + o.flawless);
        rate = kGyroRate * (1.0f + o.flawless);
    }
    const float error = wrapAngle(aimHeading - heading);
    const float fade = SDL_clamp((kGyroGone - SDL_fabsf(error)) / (kGyroGone - kGyroFull), 0.0f, 1.0f);
    if (fade <= 0.0f)
        return;
    const float over = error > dead ? error - dead : error < -dead ? error + dead : 0.0f;
    const float turning = sign * yaw;   // the yaw rate as the heading's own
    const float extra = SDL_clamp(turning - feed, -kGyroYawDead, kGyroYawDead);
    const float want = feed + extra + SDL_clamp(kp * over, -kGyroMaxYaw, kGyroMaxYaw);
    const float share = SDL_min(0.5f, rate * dt * setting) * fade;
    const float next = turning + (want - turning) * share;
    yaw = sign * next;
    app->getMemory<float>(car + 0xe8) = yaw;
}

/* One racer's tick of the extra grip (aiGrip). */
void gripTick(win32::WinApplication* app, x86::reg32 car, int i)
{
    Opponent& o = s_opponents[i];
    const float multiple = SDL_min(4.0f, gripNow(app) * (1.0f + kRubberGrip * o.rubber * aiRubber()));
    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    const float dt = SDL_clamp(float(tick - o.gripTick) / kTicksPerSecond, 0.0f, 0.1f);
    o.gripTick = tick;
    if (multiple <= 1.0f || dt <= 0.0f || app->getMemory<x86::reg16>(car + 0x164) != 0
        || app->getMemory<x86::reg32>(car + 0x7d4) == 1 || (app->getMemory<x86::reg8>(car + 0x200) & (kFlagCop | 0x10)))
        return;
    const float rx = app->getMemory<float>(car + 0xc0), rz = app->getMemory<float>(car + 0xc8);
    const float vx = app->getMemory<float>(car + 0xa4), vz = app->getMemory<float>(car + 0xac);
    const float sideways = vx * rx + vz * rz;
    const float share = SDL_min(kGripMostTick, kGripRate * (multiple - 1.0f) * dt);
    app->getMemory<float>(car + 0xa4) = vx - sideways * share * rx;
    app->getMemory<float>(car + 0xac) = vz - sideways * share * rz;
}

/* NFS_AI_RUBBER (1; 0 off; up to 2 for more): a racer left far behind the
 * player is helped to catch up -- never the other way: nobody is slowed for
 * being ahead -- so that the race is not run alone by those at the front.  The
 * gap is the track's, in metres (the nodes between the two, as the track's
 * length shares them out; round a lap the shorter way), against the trailing
 * player's when there are two.  From kRubberFrom metres behind, rising to the
 * whole of it at kRubberFull, a racer gets
 *   - the speed it aims for, and the pull of its engine, up to kRubberAim and
 *     kRubberPull more -- both only on the road, never into a wall (the
 *     bends and the dodging cut it as they did),
 *   - up to kRubberGrip more grip (gripTick), so it stays on the road and its
 *     line while it goes quicker than it should,
 * and it eases in and out (kRubberEase a second), so it is never a jolt.
 * The order of the racers is not shuffled: the help is taken back as a racer
 * comes up behind another (racerAhead, within kRubberCar metres: none at
 * kRubberTouch), so it follows what is in front instead of passing it; and it
 * dies away as the gap closes under kRubberFrom, so it never reaches the
 * player. */
float racerAhead(win32::WinApplication* app, x86::reg32 car, int self, float far, float& theirSpeed);

/* The track's length in metres, worked out once for each track (its nodes'
 * count says which). */
float trackLength(win32::WinApplication* app)
{
    static x86::sreg32 counted = -1;
    static float length = 0.0f;
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    if (count < 8 || count > 50000 || base < 0x400000 || base >= 0x11000000)
        return 0.0f;
    if (count != counted)
    {
        counted = count;
        length = 0.0f;
        for (x86::sreg32 k = 0; k < count; ++k)
            length += nodeDistance(app, k, (k + 1) % count);
    }
    return length;
}

/* How far behind the player a racer is, m, round the shorter way: 0 or under
 * when it is level or ahead of the trailing player (of both, in split screen);
 * 1e9 when it cannot be told. */
float gapToPlayer(win32::WinApplication* app, x86::reg32 car, float* refSpeed = nullptr)
{
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    const float length = trackLength(app);
    if (!(length > 100.0f))
        return 1e9f;
    const float perNode = length / float(count);
    const x86::sreg32 players = x86::sreg32(app->getMemory<x86::reg32>(0x6fd518));
    float least = 1e9f;
    const x86::sreg32 mine = x86::sreg32(app->getMemory<x86::reg32>(car + 0x1c));
    for (x86::sreg32 p = 0; p < players && p < 2; ++p)
    {
        const x86::reg32 player = app->getMemory<x86::reg32>(0x5efa48 + x86::reg32(p) * 4);
        if (!player)
            continue;
        x86::sreg32 d = x86::sreg32(app->getMemory<x86::reg32>(player + 0x1c)) - mine;
        d = d < -count / 2 ? d + count : d > count / 2 ? d - count : d;
        if (float(d) * perNode < least)
        {
            least = float(d) * perNode;
            if (refSpeed)
                *refSpeed = SDL_fabsf(app->getMemory<float>(player + 0x4f4));
        }
    }
    return least;
}

void rubberTick(win32::WinApplication* app, x86::reg32 car, int i)
{
    Opponent& o = s_opponents[i];
    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    const float dt = SDL_clamp(float(tick - o.rubberAt) / kTicksPerSecond, 0.0f, 0.1f);
    o.rubberAt = tick;
    float want = 0.0f, guide = 0.0f, gap = 0.0f, reference = 0.0f, ahead = 1e9f, theirSpeed = 0.0f;
    const float strength = aiRubber();
    const bool racing = strength > 0.0f && tick >= kGo && app->getMemory<x86::reg16>(car + 0x164) == 0
                        && !(app->getMemory<x86::reg8>(car + 0x200) & (kFlagCop | 0x10));
    if (racing)
    {
        gap = gapToPlayer(app, car, &reference);
        // Seconds behind, at the player's speed (at least a slow crawl's).
        const float seconds = gap / SDL_max(reference, 25.0f);
        if (gap > kRubberFrom * 0.5f && gap < 1e8f && seconds > kRubberFromS)
        {
            want = SDL_clamp((seconds - kRubberFromS) / (kRubberFullS - kRubberFromS), 0.0f, 1.0f);
            guide = SDL_min(1.0f, want * 2.0f);   // driven through from half way to the whole help
            // Not past another racer: it follows what is in front.
            ahead = racerAhead(app, car, i, kRubberCar, theirSpeed);
            if (ahead < kRubberCar && theirSpeed > 8.0f)   // one stopped ahead is dodged, not waited for
                want *= SDL_clamp((ahead - kRubberTouch) / (kRubberCar - kRubberTouch), 0.0f, 1.0f);
        }
    }
    const float step = kRubberEase * dt * 2.0f;
    o.rubber += SDL_clamp(want - o.rubber, -step, step);
    if (o.rubber < 0.0f)
        o.rubber = 0.0f;
    o.flawless += SDL_clamp(guide - o.flawless, -step, step);
    if (o.flawless < 0.0f)
        o.flawless = 0.0f;
    // The tow.
    o.tow = 0.0f;
    if (racing && o.rubber > 0.02f && dt > 0.0f)
    {
        const float forward = app->getMemory<float>(car + 0x4f4);
        const float speed = forward < 0.0f ? -forward : forward;
        float target = reference + SDL_clamp(gap / kCatchSeconds, kCatchLeast, kCatchMost);
        const CarHandling& handling = carHandling(carBody(app, car));
        const x86::sreg32 node = x86::sreg32(app->getMemory<x86::reg32>(car + 0x1c));
        const float uncapped = target;
        target = SDL_min(target, bendCap(app, node, SDL_max(speed, reference * 0.8f), handling, kBendMargin * driverOf(app, car).corners, 1.0f));
        // The player gets through the same bends at its speed: never towed slower than most of it.
        target = SDL_max(target, SDL_min(uncapped, reference * 1.0f));
        if (o.wantWritten > 0.0f)
            target = SDL_min(target, o.wantWritten * kTowOverMax);   // up to 110% of what it is meant to reach
        // Behind a racer that is itself going somewhere; a stopped or crawling one is dodged, not followed.
        if (ahead < kRubberCar && theirSpeed > 0.4f * SDL_max(speed, 10.0f))
            target = SDL_min(target, SDL_max(theirSpeed, 0.0f) + kCatchBehind);
        o.tow = target;
        if (speed < target && forward > 0.0f && app->getMemory<x86::reg32>(car + 0x7d4) != 1 && SDL_fabsf(o.heading) < 0.5f)
        {
            const float push = SDL_min(kTowAccel * o.rubber * dt * aiRubber(), target - speed);
            for (int k = 0; k < 3; k += 2)
            {
                const x86::reg32 at = car + 0xa4 + 4 * x86::reg32(k);
                app->getMemory<float>(at) = app->getMemory<float>(at) + app->getMemory<float>(car + 0xd8 + 4 * x86::reg32(k)) * push;
            }
            /* The invisible hand: the velocity alone is eaten by the game's wheels
             * and drag, so a car far back is also carried the distance it is short
             * of the target speed, along its own heading (kHandMost m/s at most),
             * unless it is touching something. */
            const x86::reg32 touching = app->getMemory<x86::reg32>(car + kCarTouch) & kTouchKind;
            if (!touching && o.flawless > 0.3f)
            {
                const float carry = SDL_min(target - speed, kHandMost) * o.rubber * dt * aiRubber();
                for (int k = 0; k < 3; k += 2)
                {
                    const x86::reg32 at = car + 0x98 + 4 * x86::reg32(k);
                    app->getMemory<float>(at) = app->getMemory<float>(at) + app->getMemory<float>(car + 0xd8 + 4 * x86::reg32(k)) * carry;
                }
            }
        }
    }
    if (aiTracing() && want > 0.0f)
    {
        static x86::sreg32 said[kMaxCars] = {};
        if (tick - said[i] > 2 * kTicksPerSecond || tick < said[i])
        {
            said[i] = tick;
            SDL_Log("[AI] car %d catching up: %.0f m behind (%.1f s), help %.2f (wants %.2f), towed to %.1f m/s (player %.1f)", i,
                    double(gap), double(gap / SDL_max(reference, 25.0f)), double(o.rubber), double(want), double(o.tow),
                    double(reference));
        }
    }
}

/* The distance to the nearest racing car -- not a cop -- ahead of this one in
 * the road, up to `far` metres, and how fast it is going (its forward speed,
 * [+0x4f4]); 1e9 when there is none. */
float racerAhead(win32::WinApplication* app, x86::reg32 car, int self, float far, float& theirSpeed)
{
    const float px = app->getMemory<float>(car + 0x98), pz = app->getMemory<float>(car + 0xa0);
    const float fx = app->getMemory<float>(car + 0xd8), fz = app->getMemory<float>(car + 0xe0);
    const float rx = app->getMemory<float>(car + 0xc0), rz = app->getMemory<float>(car + 0xc8);
    float best = 1e9f;
    for (int k = 0; k < carsInRace(app); ++k)
    {
        if (k == self)
            continue;
        const x86::reg32 other = kCars + kCarSize * x86::reg32(k);
        if (app->getMemory<x86::reg8>(other + 0x200) & kFlagCop)
            continue;
        const float dx = app->getMemory<float>(other + 0x98) - px, dz = app->getMemory<float>(other + 0xa0) - pz;
        const float along = dx * fx + dz * fz, across = dx * rx + dz * rz;
        if (along > 0.0f && along < far && across > -7.0f && across < 7.0f && along < best)
        {
            best = along;
            theirSpeed = app->getMemory<float>(other + 0x4f4);
        }
    }
    return best;
}

void aiNitro(win32::WinApplication* app, x86::reg32 car, int i)
{
    static const bool on = [] {
        const char* value = SDL_getenv("NFS_NITRO_AI");
        return !(value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0));
    }();
    static const float fill = [] {
        const char* value = SDL_getenv("NFS_NITRO_AI_FILL");
        const float parsed = value && *value ? float(SDL_atof(value)) : kAiFill;
        return parsed >= 2.0f && parsed <= 300.0f ? parsed : kAiFill;
    }();
    if (!on)
        return;
    Opponent& o = s_opponents[i];
    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    /* The bottle fills at a steady rate, a full one every `fill` seconds -- on
     * the race's clock, so a pause fills nothing.  A new race (the clock gone
     * back) starts from where it is, and full: Opponent()'s own bottle. */
    if (tick < o.nitroAt || tick - o.nitroAt > 2 * kTicksPerSecond)
    {
        o.nitroAt = tick;
        o.placeKnown = false;   // a new race, or back from a long pause
        o.startDone = false;
        o.budget = 0.0f;
        o.budgeted = false;
        o.resetUntil = -1;
        o.recentSpeed = 0.0f;
    }
    const float dt = float(tick - o.nitroAt) / kTicksPerSecond;
    o.nitroAt = tick;
    // Back on the road after a reset: its place jumped.
    {
        float place[3];
        for (int k = 0; k < 3; ++k)
            place[k] = app->getMemory<float>(car + 0x98 + 4 * x86::reg32(k));
        if (o.placeKnown)
        {
            const float dx = place[0] - o.lastPlace[0], dy = place[1] - o.lastPlace[1], dz = place[2] - o.lastPlace[2];
            if (dx * dx + dy * dy + dz * dz > kResetJump * kResetJump)
            {
                o.resetUntil = tick + x86::sreg32(kBoostWithin * kTicksPerSecond);
                if (tick >= kGo)
                    o.budget = SDL_max(o.budget, kResetShare);
            }
        }
        for (int k = 0; k < 3; ++k)
            o.lastPlace[k] = place[k];
        o.placeKnown = true;
    }
    if (tick < kGo)
        return;   // the start's countdown
    if (!o.startDone)
    {
        o.startDone = true;
        o.budget = kStartShare + kStartSpan * SDL_randf();
        if (aiTracing())
            SDL_Log("[AI] car %d burns %.0f%% of its nitro off the line", i, double(o.budget) * 100.0);
    }
    const bool startWindow = tick >= kGo + x86::sreg32(kStartStagger * float(i) * kTicksPerSecond)
                             && tick < kGo + x86::sreg32(kStartWindow * kTicksPerSecond);
    const bool settling = tick < kGo + x86::sreg32((kSettle + kStagger * float(i)) * kTicksPerSecond);
    if (settling && !startWindow && !o.lit && o.budget <= 0.0f)
        return;   // a moment after the start: no field of them lighting it for the straight at once
    const float fillEffective = (aiBrainOn() && !networkRace(app)) ? aiNitroFillSeconds(app, i) : fill;
    o.nitro = SDL_min(1.0f, o.nitro + dt / SDL_max(2.0f, fillEffective));

    const x86::sreg32 node = x86::sreg32(app->getMemory<x86::reg32>(car + 0x1c));
    const float forward = app->getMemory<float>(car + 0x4f4);
    const float speed = forward < 0.0f ? -forward : forward;
    const float aim = app->getMemory<float>(car + 0x7b0);
    const bool air = app->getMemory<x86::reg16>(car + 0x164) != 0;
    const bool reversing = app->getMemory<x86::reg32>(car + 0x7d4) == 1;
    const bool touching = app->getMemory<x86::reg32>(car + kCarTouch) != 0;
    const float turned = SDL_fabsf(o.heading);
    const bool clear = !carAhead(app, car, i, kClearAhead);
    const float bend = bendAhead(app, node, o.lit ? kStopLook : kLookLong);
    const bool overAim = aim > 0.0f && speed > kTooFast * aim;
    const bool wasLit = o.lit;
    // Its speed of late, for a sudden loss of it.
    const float recent = o.recentSpeed;
    o.recentSpeed = SDL_max(speed, o.recentSpeed - kRecentFall * dt);
    float theirSpeed = 0.0f;
    const float gap = racerAhead(app, car, i, kChaseFar, theirSpeed);
    const char* boostWhy = nullptr;
    bool chasing = false;
    bool atSpeed = false;   // the loss of speed's: the road straight for kLookLong, not kLookShort
    if (tick < o.resetUntil)
        boostWhy = "back on the road";
    else if (startWindow)
        boostWhy = "off the line";
    else if (recent - speed > SDL_max(kLossLeast, kLossShare * recent) && aim > 0.0f && speed < kLossAim * aim)
    {
        boostWhy = "after losing speed";
        atSpeed = true;
    }
    else if (o.rubber > 0.25f && speed > kLeastSpeed)
    {
        boostWhy = "to catch up with the player";   // far behind: the bottle is for this
        atSpeed = chasing = true;
    }
    else if (o.nitro >= kChaseReserve && gap >= kChaseNear && speed > kLeastSpeed && aim > 0.0f)
    {
        // Behind a racer on the road: to catch it, or to get past it.
        const float closing = speed - theirSpeed;
        if (gap > 60.0f && closing < 6.0f)
        {
            boostWhy = "to catch the car ahead";
            atSpeed = chasing = true;
        }
        else if (gap <= 60.0f && closing > -2.0f)
        {
            boostWhy = "to pass the car ahead";
            atSpeed = chasing = true;
        }
    }

    const float cooldownSec = (aiBrainOn() && !networkRace(app))
                                  ? kCooldown / SDL_clamp(aiNitroAggression(i), 0.7f, 1.35f)
                                  : kCooldown;
    if (!o.lit && o.budget > 0.0f && o.budget < 0.025f)
        o.budget = 0.0f;
    if (o.lit)
    {
        if (o.sip <= 0.0f || o.nitro <= 0.0f || air || reversing || touching || turned > kStopHeading
            || bend > kStopBend || !clear)
            o.lit = false;
    }
    else if (o.budget >= 0.025f && o.nitro >= SDL_min(o.budget, 0.10f) && !air && !reversing && !touching && clear && speed > kBoostLeastSpeed
             && turned < kBoostHeading && bendAhead(app, node, kLookShort) < kShortBend)
    {
        o.lit = true;
        o.budgeted = true;
        o.sip = SDL_min(o.budget, o.nitro);
        o.boostRest = tick + x86::sreg32(kBoostRest * kTicksPerSecond);
        o.nitroRest = tick + x86::sreg32(cooldownSec * kTicksPerSecond);
        if (tick < o.resetUntil)
            o.resetUntil = -1;
        if (aiTracing())
            SDL_Log("[AI] car %d (%s) lights its nitro for its share (%.0f%% to burn)", i, driverOf(app, car).character,
                    double(o.budget) * 100.0);
    }
    else if (boostWhy && o.nitro >= kSip && tick >= o.boostRest && !air && !reversing && !touching && clear
             && (!overAim || chasing) && speed > kBoostLeastSpeed && turned < kBoostHeading
             && bendAhead(app, node, atSpeed ? kLookLong : kLookShort) < (atSpeed ? kRunBend : kShortBend))
    {
        o.lit = true;
        o.sip = kSip;
        o.boostRest = tick + x86::sreg32(kBoostRest * kTicksPerSecond);
        o.nitroRest = tick + x86::sreg32(cooldownSec * kTicksPerSecond);
        if (tick < o.resetUntil)
            o.resetUntil = -1;   // one sip for it
        if (aiTracing())
            SDL_Log("[AI] car %d (%s) lights its nitro %s", i, driverOf(app, car).character, boostWhy);
    }
    else if (o.nitro >= kSip && tick >= o.nitroRest && !air && !reversing && !touching && clear && !overAim
             && speed > kLeastSpeed && turned < kLitHeading)
    {
        const bool crawling = speed < kCrawlSpeed && aim > 0.0f && speed < kSlowShare * aim
                              && bendAhead(app, node, kLookShort) < kShortBend;
        const bool straight = bend < (speed < kAtSpeed ? kRunBend : kFastRunBend);
        if (crawling || straight)
        {
            o.lit = true;
            o.sip = kSip;
            o.nitroRest = tick + x86::sreg32(cooldownSec * kTicksPerSecond);
        }
    }
    if (o.lit)
    {
        /* Its share of the bottle, at the player's own rate (nitroSeconds), and
         * the push along its own way -- x and z only, never the vertical. */
        const float share = dt / SDL_max(nitroSeconds(), 0.1f);
        o.nitro = SDL_max(0.0f, o.nitro - share);
        o.sip -= share;
        if (o.budgeted)
            o.budget = SDL_max(0.0f, o.budget - share);
        const float taper = SDL_clamp(1.0f - speed / nitroTaper(), 0.0f, 1.0f);
        const float step = nitroPush() * nitroClassScale(app, car) * taper * dt;   // less for a class B or C car
        for (int k = 0; k < 3; k += 2)
        {
            const x86::reg32 at = car + 0xa4 + 4 * x86::reg32(k);
            app->getMemory<float>(at) = app->getMemory<float>(at)
                                        + app->getMemory<float>(car + 0xd8 + 4 * x86::reg32(k)) * step;
        }
    }
    if (!o.lit)
        o.budgeted = false;
    o.burn += ((o.lit ? 1.0f : 0.0f) - o.burn) * SDL_min(1.0f, dt * 12.0f);
    if (aiTracing() && o.lit != wasLit)
        SDL_Log("[AI] car %d (%s) %s its nitro: t %d, %.0f m/s of an aim of %.0f, road bend %.3f, bottle %.2f, sip %.2f",
                i, driverOf(app, car).character, o.lit ? "lights" : "puts out", int(tick), double(speed),
                double(aim), double(bend), double(o.nitro), double(SDL_max(o.sip, 0.0f)));
}

}  // namespace

/* The skill level (Skill Level: Beginner 1, Expert 0, [0x6fd4f0]) as sub_407fa0
 * reads it to push a sliding racer back onto its line
 * (tools/apply_ai_wet_recovery.py).  Every half second of the race's clock a
 * racer off its line or sliding has its force times 10 and its turning times
 * 50 -- or, at Beginner, times 1.1, next to nothing.  In the rain or snow
 * ([0x6fd4cc]) Beginner opponents slid, could not come back, turned 90 or 180
 * degrees, all but stopped, and lost the race getting going again; and since
 * they are quicker (beginnerPace) they slide in the dry too.  So the
 * comparison is told Expert, in any weather: Beginner opponents get Expert's
 * push back from a slide.  Off with NFS_AI_TUNE=0, and in a network race,
 * where every machine has to drive the opponents alike. */
x86::reg32 aiSlideSkill(win32::WinApplication* app)
{
    const x86::reg32 skill = app->getMemory<x86::reg32>(kSkill);
    const bool wet = app->getMemory<x86::reg32>(kWeather) != 0;
    const bool helped = skill == kBeginner && aiTuned() && !networkRace(app);
    static x86::reg32 s_said = 0xffffffffu;
    const x86::reg32 said = skill * 2 + (wet ? 1 : 0);
    if (said != s_said)
    {
        s_said = said;
        SDL_Log("[AI] skill level %u (%s), weather %s: a sliding racer gets %s's push back; pace x%.2f, corners x%.2f",
                unsigned(skill), skill == kBeginner ? "Beginner" : "Expert", wet ? "on" : "off",
                skill == kBeginner && !helped ? "Beginner" : "Expert", double(beginnerPace(app)),
                double(beginnerCorners(app)));
    }
    return helped ? kExpert : skill;
}

/* Port: traffic lighter (NFS_TRAFFIC_WEIGHT, 0.5 by default), so a car that
 * hits it is not stopped dead, and the cops heavier (NFS_COP_WEIGHT, 1.25), so
 * they shove harder; 0 or off for the game's.  A car's mass is at [+0xb0]
 * with its inverse at [+0xb4], its three moments of inertia at +0xf0 .. +0xf8
 * with theirs at +0xfc .. +0x104 (the masses read from a race: 1472 the
 * player's car, 1700 a traffic van, each beside 1 over it); all are scaled
 * together, so the car turns as one of that weight would.  The game's own
 * driving of these cars (sub_4071a0) never reads the mass -- they are pushed
 * by their pull, not driven through their wheels -- so only how they hit and
 * are hit changes, not how fast they go.  Done the first time a traffic car
 * ([+0x200] & 0x10, sub_428700) or a cop ([+0x200] & 0x20) is driven here,
 * and again whenever its mass is not the one set (a new race, a car made
 * again). */
bool pursuitHolds(win32::WinApplication* app, x86::reg32 car);  // native_pursuit.cpp

/* Port: the cops' cars tuned up (NFS_COP_PACE; 0 or off for the game's), so
 * they can catch what they chase.  An opponent -- a cop too -- is pushed by a
 * pull it reads from its car's table by its speed (sub_4064f0: [car+0x528] +
 * 0x2ec, a float for each m/s up to 111, at [car+0x7c4]), and aims for a
 * speed the game sets ([+0x7b0]).  A tuned cop's pull is the table read at its
 * speed over `top` -- the curve stretched up the speeds, so it keeps pulling
 * where the stock car runs out -- times `pull`, and its aim is times `top`:
 *
 *   the Pursuit Corvette (traffic/pursuit/0005)   pull 1.20, top 1.12
 *   the Pursuit Diablo (traffic/pursuit/0001)     pull 1.15, top 1.15
 *   the rest of the force (0000, 0002-0004)       pull 1.10, top 1.08
 *
 * Which is which by the folder the race gave the car ([+0x1e4], "0005").  A
 * cop is [+0x200] & 0x20 (sub_428700); the player's own cop car is not
 * driven here. */
struct CopTune
{
    float pull = 1.0f, top = 1.0f;
};

static CopTune copTune(win32::WinApplication* app, x86::reg32 car)
{
    static const float pace = [] {
        const char* value = SDL_getenv("NFS_COP_PACE");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(value));
        return parsed > 0.0f && parsed <= 3.0f ? parsed : 1.0f;
    }();
    CopTune tune;
    if (pace <= 0.0f || !(app->getMemory<x86::reg8>(car + 0x200) & 0x20))
        return tune;
    char name[5] = {};
    for (int q = 0; q < 4; ++q)
        name[q] = char(app->getMemory<x86::reg8>(car + 0x1e4 + x86::reg32(q)));
    if (SDL_strcmp(name, "0005") == 0)
        tune = { 1.20f, 1.12f };
    else if (SDL_strcmp(name, "0001") == 0)
        tune = { 1.15f, 1.15f };
    else
        tune = { 1.10f, 1.08f };
    // NFS_COP_PACE a number: how much of the tuning, 1 the above.
    tune.pull = 1.0f + (tune.pull - 1.0f) * pace;
    tune.top = 1.0f + (tune.top - 1.0f) * pace;
    return tune;
}


static float weightSetting(const char* name, float otherwise)
{
    const char* value = SDL_getenv(name);
    if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
        return otherwise;
    if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
        return 1.0f;
    const float parsed = float(SDL_atof(value));
    return parsed >= 0.1f && parsed <= 3.0f ? parsed : otherwise;
}

static void weigh(win32::WinApplication* app, x86::reg32 car, int i)
{
    static const float traffic = weightSetting("NFS_TRAFFIC_WEIGHT", 0.5f);
    static const float cops = weightSetting("NFS_COP_WEIGHT", 1.25f);
    static float s_set[kMaxCars] = {};
    const x86::reg8 kind = app->getMemory<x86::reg8>(car + 0x200);
    const float weight = (kind & 0x10) ? traffic : (kind & 0x20) ? cops : 1.0f;
    if (weight == 1.0f || networkRace(app))
        return;
    const float mass = app->getMemory<float>(car + 0xb0);
    if (!(mass > 0.0f) || mass == s_set[i])
        return;
    for (x86::reg32 o : { 0xb0u, 0xf0u, 0xf4u, 0xf8u })
        app->getMemory<float>(car + o) = app->getMemory<float>(car + o) * weight;
    for (x86::reg32 o : { 0xb4u, 0xfcu, 0x100u, 0x104u })
        app->getMemory<float>(car + o) = app->getMemory<float>(car + o) / weight;
    s_set[i] = app->getMemory<float>(car + 0xb0);
    if (aiTracing())
        SDL_Log("[AI] car %d is %s: %.0f kg, now %.0f", i, (kind & 0x10) ? "traffic" : "a cop", double(mass),
                double(s_set[i]));
}

bool copBackupStep(win32::WinApplication* app, x86::CPU& cpu);   // native_backup.cpp
bool careerHeld(x86::reg32 car);                                 // native_career_race.cpp
bool backupPutOnRoad(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, x86::sreg32 node);   // native_backup.cpp

bool aiDrive(win32::WinApplication* app, x86::CPU& cpu)
{
    // The player's cop's backup (native_backup.cpp): the registers kept; a benched cop not driven.
    if (copBackupStep(app, cpu) || cpu.terminate)
        return true;
    const x86::reg32 car = cpu.eax;
    const int i = opponentIndex(car);
    if (i < 0)
        return false;
    /* The tuning is for the racers: the game drives its traffic (and cops)
     * through here too, and backing off, looking for forks and flashing are
     * not for them -- a racer's flag in [+0x200] is 8 (sub_428700). */
    const bool racer = (app->getMemory<x86::reg8>(car + 0x200) & 8) != 0;
    weigh(app, car, i);
    if (careerHeld(car))
        return false;   // out of a career race (native_career_race.cpp)
    if (pursuitHolds(app, car))
        return false;   // a cop standing by its spike strip (native_pursuit.cpp)
    if (!networkRace(app))
    {
        // A tuned cop aims faster (copTune): once for each aim the game wrote.
        const CopTune tune = copTune(app, car);
        if (tune.top != 1.0f)
        {
            Opponent& o = s_opponents[i];
            const float want = app->getMemory<float>(car + 0x7b0);
            if (want != o.wantWritten && want != 0.0f)
            {
                o.wantWritten = want * tune.top;
                app->getMemory<float>(car + 0x7b0) = o.wantWritten;
            }
        }
    }
    /* Port: under an EMP (native_emp.cpp), its aim no faster than the cap. */
    {
        const float cap = empSpeedCap(car);
        if (cap > 0.0f && app->getMemory<float>(car + 0x7b0) > cap)
            app->getMemory<float>(car + 0x7b0) = cap;
    }
    const bool useBrain = aiBrainOn() && aiTuned() && !networkRace(app) && racer && !playersCar(app, car);
    if (aiTuned() && !networkRace(app) && racer)
    {
        unstick(app, car, i);
        signal(app, car, i);
        if (!playersCar(app, car) && !useBrain)
            realign(app, car, i);
    }
    /* After the unstick, which starts a new race's state over (a full bottle
     * with it). */
    if (!networkRace(app) && racer && !playersCar(app, car))
    {
        if (useBrain)
        {
            if (aiBrainDrive(app, cpu, car, i))
            {
                aiNitro(app, car, i);
                return true;
            }
        }
        aiNitro(app, car, i);
        if (!useBrain)
        {
            rubberTick(app, car, i);
            gripTick(app, car, i);
            gyroTick(app, car, i);
        }
    }
    if (aiTracing())
    {
        Opponent& o = s_opponents[i];
        // Which car it is, once a race: the folder name the race gave it, [+0x1e4].
        static x86::sreg32 s_named[kMaxCars] = {};
        const x86::sreg32 now = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
        if (now < s_named[i] || s_named[i] == 0)
        {
            char name[9] = {};
            for (int q = 0; q < 8; ++q)
                name[q] = char(x86::reg8(app->getMemory<x86::reg8>(car + 0x1e4 + q)));
            SDL_Log("[AI] car %d is %s (driver: %s)", i, name, driverOf(app, car).character);
        }
        s_named[i] = now > 0 ? now : 1;
        static x86::sreg32 s_last[kMaxCars] = {};
        const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
        if (tick - s_last[i] >= kTicksPerSecond || tick < s_last[i])
        {
            s_last[i] = tick;
            SDL_Log("[AI] %ums car %d node %d speed %.1f want %.1f heading %+.2f reverse %u tries %d still %.1fs", unsigned(SDL_GetTicks()), i,
                    int(app->getMemory<x86::reg32>(car + 0x1c)), double(app->getMemory<float>(car + 0x7c4)),
                    double(app->getMemory<float>(car + 0x7b0)), double(o.heading),
                    unsigned(app->getMemory<x86::reg32>(car + 0x7d4)), o.tries,
                    double(tick - o.progressAt) / kTicksPerSecond);
            // With the first opponent, the cars past the racers ([0x6fd514]): cops, traffic.
            const int racers = int(app->getMemory<x86::reg32>(0x6fd514));
            for (int k = racers; i == 1 && k < carsInRace(app); ++k)
            {
                const x86::reg32 other = kCars + kCarSize * x86::reg32(k);
                SDL_Log("[AI] %ums car %d (not racing) node %d speed %.1f", unsigned(SDL_GetTicks()), k,
                        int(app->getMemory<x86::reg32>(other + 0x1c)), double(app->getMemory<float>(other + 0xb8)));
            }
        }
    }
    return false;
}

/* Each step of the race: an opponent that has come to a stand is put back on the road, whatever holds it there.
 *
 * The rescues above are asked for in the car's own driving (aiDrive), and the game answers them in sub_4070c0.  It has
 * neither for a car that has done its laps ([+0x2c4] 3): sub_409c00 keeps that in its state 4, where the reset's six
 * seconds never run out, and sub_408600 drives it without sub_4070c0 -- so the reverse a crash had put it in ([+0x7d4] 1)
 * never ended, its aim stayed 0, and putBack's request was never read.  The opponents are done long before a player who
 * takes his time, go on round the track, and the one he then ran into stood there for good (Raceway #5, 2026-12-27).
 *
 * So the place is watched from outside: kStoodWithin metres for kStoodSeconds, or a request to be put back that nobody
 * has read for kAskedSeconds, and it is put at a node with no car by it, further on each time it is needed again. */
constexpr float kStoodWithin = 8.0f, kStoodSeconds = 10.0f, kAskedSeconds = 1.0f, kReverseSeconds = 1.5f, kRoomAtNode = 7.0f;
constexpr x86::reg32 kCarLaps = 0x2c4;   // 3 its laps done, 4 arrested
constexpr x86::sreg32 kFirstRescue = 0x480;

void aiRescueStep(win32::WinApplication* app, x86::CPU& cpu)
{
    struct Stand { float x = 0.0f, z = 0.0f; x86::sreg32 since = -1, asked = -1, reverse = 0; int times = 0; };
    static Stand s_stand[kMaxCars];
    static x86::sreg32 s_last = 0;
    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    if (tick == s_last)
        return;
    if (tick < s_last || tick - s_last > kTicksPerSecond)
        for (Stand& stand : s_stand)
            stand = Stand();
    s_last = tick;
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(0x5dd940));
    if (!aiTuned() || networkRace(app) || tick < kFirstRescue || count < 8)
        return;
    const auto value = [&](x86::reg32 at) { return float(app->getMemory<float>(at)); };
    for (int i = 0; i < SDL_min(carsInRace(app), kMaxCars); ++i)
    {
        const x86::reg32 car = kCars + kCarSize * x86::reg32(i);
        Stand& stand = s_stand[i];
        const x86::reg32 state = app->getMemory<x86::reg32>(car + 0x6e0);
        // Not the cops and the traffic, nor who is held: out of a career race, or stopped by the cops.
        if (!(app->getMemory<x86::reg8>(car + 0x200) & 8) || playersCar(app, car) || careerHeld(car)
            || tick < x86::sreg32(app->getMemory<x86::reg32>(car + 0x65c)) || app->getMemory<x86::reg32>(car + kCarLaps) == 4
            || state == 5 || state == 6)
        {
            stand = Stand();
            continue;
        }
        const float x = value(car + 0x98), z = value(car + 0xa0);
        const float dx = x - stand.x, dz = z - stand.z;
        if (stand.since < 0 || dx * dx + dz * dz > kStoodWithin * kStoodWithin)
        {
            if (stand.since >= 0 && tick - stand.since < 2 * kTicksPerSecond)
                stand.times = 0;   // on its way
            stand.x = x;
            stand.z = z;
            stand.since = tick;
        }
        // Only of a car whose laps are done: the game reads the others' itself.  One that got away by itself takes it back.
        const bool done = app->getMemory<x86::reg32>(car + kCarLaps) == 3;
        const float speed = std::hypot(value(car + 0xa4), value(car + 0xac));
        if (done && speed > kRecoveredSpeed && app->getMemory<x86::reg32>(car + 0x7d8) > 1000)
            driveForward(app, car);
        // Nor does anything end its reverse: the time it was given, or kReverseSeconds of one with none.
        if (!done || app->getMemory<x86::reg32>(car + 0x7d4) != 1)
            stand.reverse = tick;
        else if (const x86::sreg32 until = x86::sreg32(app->getMemory<x86::reg32>(car + 0x7d0));
                 tick >= (until >= stand.reverse ? until : stand.reverse + x86::sreg32(kReverseSeconds * kTicksPerSecond)))
        {
            app->getMemory<x86::reg32>(car + 0x7d4) = 0;
            app->getMemory<x86::reg32>(car + 0x7d0) = 0;
            app->getMemory<x86::reg8>(car + 0x620) = x86::reg8(app->getMemory<x86::reg8>(car + 0x620) & ~0x40);
        }
        const bool asked = done && app->getMemory<x86::reg32>(car + 0x7d8) > 1000;
        if (!asked)
            stand.asked = -1;
        else if (stand.asked < 0)
            stand.asked = tick;
        const bool unread = asked && float(tick - stand.asked) >= kAskedSeconds * kTicksPerSecond;
        if (!unread && float(tick - stand.since) < kStoodSeconds * kTicksPerSecond)
            continue;
        const x86::sreg32 way = app->getMemory<x86::reg32>(0x6fd4c0) != 0 ? -1 : 1;
        const x86::sreg32 from = x86::sreg32(app->getMemory<x86::reg32>(car + 0x1c));
        const auto clear = [&](x86::sreg32 node) {
            const float nx = nodeAt(app, x86::reg32(node), 0), nz = nodeAt(app, x86::reg32(node), 2);
            for (int k = 0; k < carsInRace(app); ++k)
            {
                const x86::reg32 other = kCars + kCarSize * x86::reg32(k);
                const float ox = value(other + 0x98) - nx, oz = value(other + 0xa0) - nz;
                if (k != i && ox * ox + oz * oz < kRoomAtNode * kRoomAtNode)
                    return false;
            }
            return true;
        };
        x86::sreg32 node = 0;
        for (int k = 0; k < 12; ++k)
        {
            node = ((from + way * 4 * (stand.times + k)) % count + count) % count;
            if (clear(node))
                break;
        }
        if (aiTracing())
            SDL_Log("[AI] car %d stood %.1f s at node %d%s%s: put on the road at node %d", i, double(tick - stand.since) / kTicksPerSecond,
                    int(from), done ? ", its laps done" : "", unread ? ", nobody read its request" : "", int(node));
        const x86::reg32 kept[] = { cpu.eax, cpu.ebx, cpu.ecx, cpu.edx, cpu.esi, cpu.edi, cpu.ebp };
        if (!backupPutOnRoad(app, cpu, car, node))
            return;
        cpu.eax = kept[0], cpu.ebx = kept[1], cpu.ecx = kept[2], cpu.edx = kept[3], cpu.esi = kept[4], cpu.edi = kept[5], cpu.ebp = kept[6];
        driveForward(app, car);
        const int times = SDL_min(stand.times + 1, 16);
        stand = Stand();
        stand.reverse = tick;
        stand.times = times;
    }
}

int aiLearnedHazards(win32::WinApplication* app, BrainHazard* out, int maxCount)
{
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(0x5dd940));
    if (count != s_hazardNodes)
        return 0;
    const int n = SDL_min(s_hazardCount, maxCount);
    for (int k = 0; k < n; ++k)
        out[k] = { s_hazards[k].x, s_hazards[k].z, s_hazards[k].radius };
    return n;
}

/* How hard an opponent's nitro burns, 0 to 1 (aiNitro, above): for the flames
 * out of its exhausts (native_particles.cpp's engineFlames).  The player's own
 * bottle is not one of these (nitroBurning, native_nitro.cpp). */
float aiNitroBurn(x86::reg32 car)
{
    const int i = opponentIndex(car);
    return i >= 0 ? s_opponents[i].burn : 0.0f;
}

bool aiPull(win32::WinApplication* app, x86::CPU& cpu)
{
    if (!aiNativesOn())
        return false;
    const x86::reg32 car = cpu.eax;
    ai::aiPull(app, cpu);
    // Port: a cop's car tuned up (copTune): its curve stretched up the speeds.
    if (!networkRace(app))
    {
        const CopTune tune = copTune(app, car);
        float p;
        std::memcpy(&p, &cpu.eax, 4);
        if (tune.pull != 1.0f && p > 0.0f)
        {
            const float speed = app->getMemory<float>(car + 0x7c4);
            const x86::reg32 table = app->getMemory<x86::reg32>(car + 0x528) + 0x2ec;
            auto at = [&](float v) {
                const int k = SDL_max(0, SDL_min(0x6f, int(std::floor(v - 0.5f + 0.5f))));
                return app->getMemory<float>(table + x86::reg32(k) * 4);
            };
            const float stock = at(speed), stretched = at(speed / tune.top);
            if (stock > 0.0f)
            {
                p *= stretched / stock * tune.pull;
                std::memcpy(&cpu.eax, &p, 4);
                cpu.fpu.st(0) = x86::Float(p);
            }
        }
    }
    // Port: the difficulty a notch up, each driver's own pull (above), and
    // Beginner's opponents quicker (beginnerPace).  Racers only ([+0x200] & 8),
    // not the traffic or the cops.  Disabled when NFS_AI_BRAIN is on so real
    // car acceleration curves and top speeds are respected.
    if (aiTuned() && !aiBrainOn() && !networkRace(app) && opponentIndex(car) >= 0 && (app->getMemory<x86::reg8>(car + 0x200) & 8))
    {
        float scale = aiPace() * driverOf(app, car).pull * beginnerPace(app);
        // The rain's tenth off the pull, given back as NFS_AI_RAIN says (rainPull).
        scale *= 1.0f + kRubberPull * s_opponents[opponentIndex(car)].rubber * aiRubber();   // far behind (rubberTick)
        if (app->getMemory<float>(car + 0x7c4) < 45.5f && rainRecover(app) > 0.0f)
            scale *= std::pow(1.0f / kWetPull, rainRecover(app));
        float p;
        std::memcpy(&p, &cpu.eax, 4);
        if (p > 0.0f && scale != 1.0f)
        {
            p *= scale;
            std::memcpy(&cpu.eax, &p, 4);
            cpu.fpu.st(0) = x86::Float(p);
        }
    }
    /* Port: under an EMP (native_emp.cpp): no pull at or over the cap. */
    const float cap = empSpeedCap(car);
    if (cap > 0.0f && app->getMemory<float>(car + 0x7c4) >= cap)
    {
        const float none = 0.0f;
        std::memcpy(&cpu.eax, &none, 4);
        cpu.fpu.st(0) = x86::Float(none);
    }
    return true;
}

bool aiHeading(win32::WinApplication* app, x86::CPU& cpu)
{
    if (!aiNativesOn())
        return false;
    const x86::reg32 car = cpu.eax;
    ai::aiHeading(app, cpu);
    const int i = opponentIndex(car);
    if (i >= 0)
    {
        s_opponents[i].heading = app->getMemory<float>(0x56ec60);
        s_opponents[i].want = app->getMemory<float>(0x56ec5c);
        s_opponents[i].facing = app->getMemory<float>(0x56ec64);
    }
    return true;
}

/* Port: the grid, as a race is set up.
 *
 * sub_473bf0 sets up a single race's cars, 0x6c-byte records from 0x6fd52c,
 * sixteen at most: the players ([0x6fd518]), the opponents ([0x6fd520]: with
 * a full grid, [0x6fd4d0] 2, eight less the players, else one or none), then,
 * with traffic on ([0x6fd4e8] 0), traffic ([0x6fd528]) to make eight cars in
 * all -- none, with a full grid, and the menu greys traffic out for it
 * (onOpponentFrame).  NFS_GRID_TRAFFIC (on; 0 or off for the game's) lets a
 * full grid have traffic, a third of what one opponent would have had (eight
 * less the players less one): two cars for one player.  gridTraffic runs as the
 * count is made (tools/apply_race_grid.py), the cars made after it as the game
 * makes them.
 *
 * sub_474640 sets up Hot Pursuit's: a racer has one opponent, up to six cops
 * and some traffic; the menu forces the opponents to "full grid" and greys the
 * number out (fitRaceSettings, onOpponentFrame).  The cops chase every racer
 * there is -- with the player as the cop there are six of them -- so
 * NFS_PURSUIT_GRID (on; 0 or off for the game's) lets the number be chosen,
 * and a full grid makes the player one of five racers and the cops eight
 * (kPursuitRacers, kPursuitCops), the traffic what is left of the sixteen
 * (three).
 * pursuitGrid runs as the counts are made, before any car is.  Neither in a
 * network race, whose machines must all set up alike. */
namespace
{

bool gridSetting(const char* name)
{
    const char* value = SDL_getenv(name);
    return !(value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0));
}

constexpr x86::reg32 kRaceType = 0x6fd3b8;     // 0 a single race, 3 Hot Pursuit
constexpr x86::reg32 kOpponentNumber = 0x6fd4d0;  // 0 none, 1 one, 2 a full grid
constexpr x86::reg32 kPlayersRacing = 0x6fd518, kPlayersCops = 0x6fd51c;
constexpr x86::reg32 kOpponentCount = 0x6fd520, kCopCount = 0x6fd524, kTrafficCount = 0x6fd528;
constexpr x86::sreg32 kSlots = 16;
/* Hot Pursuit's full grid: five racers, the players among them, and eight cops
 * (each car that is not a cop gets a bank of the cops' radio calls about it,
 * sub_40a010, banks 0xf to 0x16, so seven racers would be the most; a ninth
 * cop stops the game in the cops' driving, sub_403df0 under sub_4032e0, so
 * eight is the most of those).  Of the eight, the last four are the force's
 * best -- two Pursuit Corvettes and two Pursuit Diablos (copModel) -- for the
 * heat to call in. */
constexpr x86::sreg32 kPursuitRacers = 5;
constexpr x86::sreg32 kPursuitCops = 8;
bool s_pursuitGrid = false;    // this race's cops are a full grid's (copModel)
int s_copsMade = 0;

}  // namespace

static x86::reg32 word0(win32::WinApplication* app, x86::reg32 at)
{
    return app->getMemory<x86::reg32>(at);
}

bool gridTrafficOn()
{
    static const bool on = gridSetting("NFS_GRID_TRAFFIC");
    return on;
}

bool pursuitGridOn()
{
    static const bool on = gridSetting("NFS_PURSUIT_GRID");
    return on;
}

bool careerGrid(win32::WinApplication* app);                 // native_career_race.cpp
x86::reg32 careerCopModel(int number);
int careerOpponent(win32::WinApplication* app);
bool careerHeld(x86::reg32 car);

void gridOpponents(win32::WinApplication* app)
{
    if (word0(app, kRaceType) == 0)
        careerGrid(app);
}

void gridTraffic(win32::WinApplication* app)
{
    if (word0(app, kRaceType) == 0 && careerGrid(app))
        return;   // the career's races have their own
    auto word = [app](x86::reg32 address) -> decltype(auto) { return app->getMemory<x86::reg32>(address); };
    if (!gridTrafficOn() || networkRace(app) || word(kRaceType) != 0 || word(kOpponentNumber) != 2)
        return;
    const x86::sreg32 players = x86::sreg32(word(kPlayersRacing));
    const x86::sreg32 racers = players + x86::sreg32(word(kOpponentCount));
    const x86::sreg32 alone = 8 - players - 1;   // the traffic with one opponent
    x86::sreg32 traffic = (alone + 1) / 3;
    traffic = SDL_max(0, SDL_min(traffic, kSlots - racers));
    word(kTrafficCount) = x86::reg32(traffic);
    SDL_Log("[GRID] a full grid of %d with %d of traffic", int(racers), int(traffic));
}

void backupGrid(win32::WinApplication* app);   // native_backup.cpp

void pursuitGrid(win32::WinApplication* app)
{
    backupGrid(app);   // the player a cop: its backup's cops (native_backup.cpp)
    s_copsMade = 0;
    if (word0(app, kRaceType) == 3 && word0(app, kPlayersCops) == 0 && careerGrid(app))
        return;
    auto word = [app](x86::reg32 address) -> decltype(auto) { return app->getMemory<x86::reg32>(address); };
    if (!pursuitGridOn() || networkRace(app) || word(kRaceType) != 3 || word(kOpponentNumber) != 2)
        return;
    const x86::sreg32 players = x86::sreg32(word(kPlayersRacing));
    if (players < 1 || word(kPlayersCops) != 0 || x86::sreg32(word(kOpponentCount)) < 1)
        return;   // the player a cop, or no racer to race
    const x86::sreg32 opponents = kPursuitRacers - players;
    const x86::sreg32 cops = kPursuitCops;
    const x86::sreg32 traffic =
        SDL_max(0, SDL_min(x86::sreg32(word(kTrafficCount)), kSlots - players - opponents - cops));
    SDL_Log("[GRID] Hot Pursuit: %d opponents (the game's %d), %d cops, %d of traffic (the game's %d)",
            int(opponents), int(word(kOpponentCount)), int(cops), int(traffic), int(word(kTrafficCount)));
    word(kOpponentCount) = x86::reg32(opponents);
    word(kCopCount) = x86::reg32(cops);
    word(kTrafficCount) = x86::reg32(traffic);
    s_pursuitGrid = true;
    s_copsMade = 0;
}

/* sub_473890, a cop's record made: its car, [rec+0x14], just chosen: 0x1f4
 * and on are the cars of traffic/pursuit (their folders listed by name,
 * nfs3hp_main.cpp's carFolderOrder, as Windows lists them).  Read from races:
 * 0x1f5 is 0002, Redrock's own; 0x1f8 0005, the Pursuit Corvette; 0x1f9 0001,
 * the Pursuit Diablo.  The game gives the region's car (by the track, 0x1f4 to
 * 0x1f7) and every fourth one 0x1f8, or 0x1f9 at [0x55eb2e] & 0x20.
 * In a full grid's Hot Pursuit (pursuitGrid) the last four cops are the
 * force's best: two Pursuit Corvettes, then two Pursuit Diablos. */
bool backupCopModel(win32::WinApplication* app, x86::reg32 record);   // native_backup.cpp

void copModel(win32::WinApplication* app, x86::reg32 record)
{
    if (backupCopModel(app, record))
        return;   // the player-cop's backup: the track's own car
    if (const x86::reg32 model = careerCopModel(s_copsMade))
    {
        ++s_copsMade;
        app->getMemory<x86::reg32>(record + 0x14) = model;   // the career's last run
        return;
    }
    if (!s_pursuitGrid)
        return;
    const int k = s_copsMade++;
    if (k >= kPursuitCops - 1)
        s_pursuitGrid = false;   // the last of this race's
    const x86::reg32 was = app->getMemory<x86::reg32>(record + 0x14);
    if (k == kPursuitCops - 4 || k == kPursuitCops - 3)
        app->getMemory<x86::reg32>(record + 0x14) = 0x1f8;   // 0005, the Pursuit Corvette
    else if (k >= kPursuitCops - 2)
        app->getMemory<x86::reg32>(record + 0x14) = 0x1f9;   // 0001, the Pursuit Diablo
    if (aiTracing())
    {
        const x86::reg32 now = app->getMemory<x86::reg32>(record + 0x14);
        SDL_Log("[GRID] cop %d: car %x, now %x", k, unsigned(was), unsigned(now));
    }
}

/* Port: the opponents' cars, any car of their class (NFS_OPPONENT_CARS).
 *
 * With the opponents set to a class (or to any car, [0x6fd4d4] 0 to 3), each
 * one's car is drawn by sub_4734d0 from that class's list (kCarGroupTable,
 * the count at 0x5555f8 for each), the least used of it from a random place
 * (sub_473360, the uses at 0x678c00's second row, cleared each race by
 * sub_473340).  The lists are built each race by sub_43a580, a car going in
 * when sub_43a4f0 says so: not a cop's (+0x380 & 0x10, or & 0x20 in Hot
 * Pursuit), and one an opponent may drive (& 0x40), not barred (& 1, & 4) --
 * and a retail car (sub_439610: an ID under 50, from the car's own text),
 * which no added car is.  Or the player's car, whatever it is.  So the
 * opponents had the retail cars and a copy of the player's.
 *
 * opponentCarListed is sub_43a4f0 without the retail test: every car the
 * game would let an opponent drive goes in, its class kept.  And since a list
 * that long need not draw the player's car at all, opponentCarDrawn makes the
 * first opponent drawn in a race the player's own, as a full grid of the
 * retail cars all but always had it; the rest are the game's own draw, which
 * takes the least used first, so the player's is not drawn twice before every
 * other car of the class has been.  Network races are the game's: every
 * machine sets the race up alike. */
namespace
{

constexpr x86::reg32 kOpponentSetting = 0x6fd4d4;   // 0 any car, 1 to 3 a class, 4 on a chosen car
constexpr x86::reg32 kPlayerCar = 0x6fd2bc, kSecondPlayerCar = 0x6fd328;
constexpr x86::reg32 kPlayersKind = 0x6fd3b0;       // 0 one player, 1 split screen, 2 a network race
constexpr x86::reg32 kRaceMode = 0x6fd3b8;          // 3 Hot Pursuit
constexpr x86::reg32 kGroupCounts = 0x5555f8;
constexpr x86::reg32 kOpponentUses = 0x678c00 + 0x100;   // sub_473360's second row, a byte for each place in the list
constexpr x86::reg32 kCarRecordOf = 0x439a50;       // eax a car's place: eax its record
constexpr x86::reg32 kCarFlags = 0x380;
constexpr x86::reg32 kCarFlagBarredA = 0x1, kCarFlagBarredB = 0x4, kCarFlagCop = 0x10, kCarFlagPursuitCop = 0x20,
                     kCarFlagOpponent = 0x40;
constexpr x86::reg32 kGroupsWithClass = 4;

bool opponentCarsOn()
{
    static const bool on = gridSetting("NFS_OPPONENT_CARS");
    return on;
}

/* A car's record (sub_439a50), the registers kept. */
x86::reg32 carRecord(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, bool& ok)
{
    const x86::reg32 saved[] = { cpu.eax, cpu.ebx, cpu.ecx, cpu.edx, cpu.esi, cpu.edi };
    cpu.eax = car;
    ok = guest::call(app, cpu, kCarRecordOf);
    const x86::reg32 record = cpu.eax;
    cpu.eax = saved[0];
    cpu.ebx = saved[1];
    cpu.ecx = saved[2];
    cpu.edx = saved[3];
    cpu.esi = saved[4];
    cpu.edi = saved[5];
    return ok ? record : 0;
}

}  // namespace

/* sub_43a4f0 (eax: a car's place): whether it goes in the opponents' lists. */
bool opponentCarListed(win32::WinApplication* app, x86::CPU& cpu)
{
    const x86::reg32 players = app->getMemory<x86::reg32>(kPlayersKind);
    if (!opponentCarsOn() || players >= 2)
        return false;
    const x86::reg32 car = cpu.eax;
    bool ok = false;
    const x86::reg32 record = carRecord(app, cpu, car, ok);
    if (!ok || !record)
        return false;
    const x86::reg32 flags = app->getMemory<x86::reg32>(record + kCarFlags);
    bool listed;
    if ((app->getMemory<x86::reg32>(kRaceMode) == 3 && (flags & kCarFlagPursuitCop)) || (flags & kCarFlagCop))
        listed = false;
    else if (!(flags & (kCarFlagBarredA | kCarFlagBarredB)) && (flags & kCarFlagOpponent))
        listed = true;   // the game's, less its retail test
    else if (players == 0)
        listed = car == app->getMemory<x86::reg32>(kPlayerCar);
    else
        listed = car == app->getMemory<x86::reg32>(kPlayerCar) || car == app->getMemory<x86::reg32>(kSecondPlayerCar);
    cpu.eax = listed ? 1 : 0;
    cpu.esp += 4;   // ret
    return true;
}

/* Port: sub-classes on the opponent list (tools/car_classes.py, subclasses.txt).
 *
 * The list is a table of its own (car_arrays.h) -- None, "Class A - all", B, C,
 * then Class AAA, AA, A, BB, B, CC, C -- and no individual cars.  A sub-class
 * row is the setting [0x6fd4d4], 4 to 10, and sub_4734d0 draws for it: the
 * least used car of the class's list whose sub-class it is, a random one of
 * those used least.  The game's code that steps through the list (wrapping a
 * row round, finding a row of the player's class) is told its length and a
 * row's class (tools/apply_car_subclasses.py), and the screens that show one
 * car are given the first of the sub-class (opponentPlace). */
namespace
{
constexpr x86::reg32 kClassTexts = 0xA9D000;   // the rows' strings, 24 bytes each, in the port's own section
constexpr x86::reg32 kClassTextBytes = 24;
constexpr x86::reg32 kClassTextCount = kSubclasses + 3 + kSubclasses;
constexpr x86::reg32 kPlaceOfEntry = 0x43a6b0;   // eax: an entry of a class's list, edx: the class; eax: the car's place
constexpr x86::reg32 kOpponentListBase = 4;      // None, then the three classes
constexpr x86::reg32 kRowColour = 0xff649dfd;

x86::reg32 s_rows = 0;   // the opponent list's length: 4 and the seven sub-classes, or 4 when there are none

x86::reg32 placeOfEntry(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 entry, x86::reg32 group)
{
    const x86::reg32 saved[] = { cpu.eax, cpu.ebx, cpu.ecx, cpu.edx, cpu.esi, cpu.edi };
    cpu.eax = entry;
    cpu.edx = group;
    const bool ok = guest::call(app, cpu, kPlaceOfEntry);
    const x86::reg32 place = ok ? cpu.eax : ~x86::reg32(0);
    cpu.eax = saved[0];
    cpu.ebx = saved[1];
    cpu.ecx = saved[2];
    cpu.edx = saved[3];
    cpu.esi = saved[4];
    cpu.edi = saved[5];
    return place;
}
}  // namespace

x86::reg32 classTextAddress(x86::reg32 id)
{
    if (id < kSubclassText || id >= kSubclassText + kClassTextCount)
        return 0;
    return kClassTexts + (id - kSubclassText) * kClassTextBytes;
}

int opponentSubclassRow(x86::reg32 setting)
{
    if (s_rows <= kOpponentListBase || setting < kOpponentListBase || setting >= s_rows)
        return -1;
    return int(setting - kOpponentListBase);
}

x86::reg32 opponentPlace(win32::WinApplication* app, x86::reg32 setting)
{
    const int row = opponentSubclassRow(setting);
    if (row < 0)
        return setting - kOpponentListBase;
    for (int place = 0; place < int(kCarSlots); ++place)
        if (subclassOfPlace(app, place) == row)
            return x86::reg32(place);
    return 0;
}

x86::reg32 opponentSettingForModel(win32::WinApplication* app)
{
    const x86::reg32 setting = app->getMemory<x86::reg32>(kOpponentSetting);
    const int row = opponentSubclassRow(setting);
    return row >= 0 ? x86::reg32(subclassGroup(row)) : setting;
}

x86::reg32 classRowText(x86::reg32 id)
{
    return s_rows && id >= 0xbe && id <= 0xc0 ? kClassAllText + (id - 0xbe) : id;
}

x86::reg32 opponentRowCount()
{
    return s_rows ? s_rows : kOpponentListBase;
}

x86::reg32 opponentRowClass(win32::WinApplication*, x86::reg32 index)
{
    return index < kSubclasses ? x86::reg32(subclassGroup(int(index)) - 1) : 0;
}

/* The list: None, "Class A - all", B, C, then the sub-classes; a zero text id
 * ends it.  The first four are the game's own rows (it writes their text and
 * flags when it builds the lists, sub_43a2xx, into the same table); with
 * sub-classes they are renamed. */
void installOpponentRows(win32::WinApplication* app)
{
    s_rows = 0;
    if (!subclassesKnown())
        return;
    for (x86::reg32 i = 0; i < kClassTextCount; ++i)
    {
        char text[kClassTextBytes] = {};
        if (i < kSubclasses)
            SDL_snprintf(text, sizeof text, "Class %s", subclassName(int(i)));
        else if (i >= kSubclasses + 3)
            SDL_snprintf(text, sizeof text, "%s", subclassName(int(i - kSubclasses - 3)));
        else
            SDL_snprintf(text, sizeof text, "Class %c - all", char('A' + (i - kSubclasses)));
        for (x86::reg32 b = 0; b < kClassTextBytes; ++b)
            app->getMemory<x86::reg8>(kClassTexts + i * kClassTextBytes + b) = x86::reg8(text[b]);
    }
    // The game's own writes (None 0xc1, Class A 0xbe, ...) come when it builds its lists; these ids stand in for them, now and after.
    app->getMemory<x86::reg16>(kOpponentText) = 0xc1;
    for (x86::reg32 j = 0; j < 3; ++j)
    {
        app->getMemory<x86::reg16>(kOpponentText + 2 + j * 2) = x86::reg16(kClassAllText + j);
        app->getMemory<x86::reg16>(kOpponentOffered + 2 + j * 2) = 1;
    }
    app->getMemory<x86::reg16>(kOpponentOffered) = 1;
    for (x86::reg32 i = 0; i < 4 + kSubclasses; ++i)
        app->getMemory<x86::reg32>(kOpponentColour + i * 4) = kRowColour;
    for (x86::reg32 i = 0; i < kSubclasses; ++i)
    {
        app->getMemory<x86::reg16>(kOpponentText + (kOpponentListBase + i) * 2) = x86::reg16(kSubclassText + i);
        app->getMemory<x86::reg16>(kOpponentOffered + (kOpponentListBase + i) * 2) = 1;
    }
    app->getMemory<x86::reg16>(kOpponentText + (kOpponentListBase + kSubclasses) * 2) = 0;
    s_rows = kOpponentListBase + kSubclasses;
    SDL_Log("[CARS] the opponent list: None, Class A/B/C - all, and the seven sub-classes (rows 4 to %u)", unsigned(s_rows - 1));
}

namespace
{
/* sub_4734d0 for a sub-class row: the least used car of the sub-class. */
bool drawBySubclass(win32::WinApplication* app, x86::CPU& cpu, int sub)
{
    const x86::reg32 group = x86::reg32(subclassGroup(sub));
    const x86::reg32 count = SDL_min(app->getMemory<x86::reg32>(kGroupCounts + group * 4), kCarGroupSlots);
    struct Candidate
    {
        x86::reg32 entry, place;
        int uses;
    };
    std::vector<Candidate> exact, all;
    for (x86::reg32 k = 0; k < count; ++k)
    {
        const x86::reg32 place = placeOfEntry(app, cpu, k, group);
        if (place == ~x86::reg32(0))
            continue;
        const Candidate c = { k, place, int(app->getMemory<x86::reg8>(kOpponentUses + k)) };
        all.push_back(c);
        int own = subclassOfPlace(app, int(place));
        if (own < 0)
            own = plainSubclass(int(group));
        if (own == sub)
            exact.push_back(c);
    }
    std::vector<Candidate>& from = exact.empty() ? all : exact;
    if (from.empty())
        return false;
    int least = from[0].uses;
    for (const Candidate& c : from)
        least = SDL_min(least, c.uses);
    std::vector<const Candidate*> ties;
    for (const Candidate& c : from)
        if (c.uses == least)
            ties.push_back(&c);
    const Candidate& chosen = *ties[size_t(SDL_rand(int(ties.size())))];
    app->getMemory<x86::reg8>(kOpponentUses + chosen.entry) = x86::reg8(SDL_min(chosen.uses + 2, 250));
    if (aiTracing())
        SDL_Log("[GRID] opponent's car: Class %s, %s (%u of %u of the class, %u of the sub-class)", subclassName(sub),
                carFolderOfPlace(app, int(chosen.place)).c_str(), unsigned(chosen.entry), unsigned(count), unsigned(exact.size()));
    cpu.eax = chosen.place;
    cpu.esp += 4;   // ret
    return true;
}
}  // namespace

/* sub_4734d0 (eax: the opponent's slot): its car.  The first drawn in a race
 * is the player's own; the rest are the game's draw. */
bool opponentCarDrawn(win32::WinApplication* app, x86::CPU& cpu)
{
    if (const int place = careerOpponent(app); place >= 0)
    {
        cpu.eax = x86::reg32(place);
        cpu.esp += 4;   // ret
        return true;
    }
    const int row = opponentSubclassRow(app->getMemory<x86::reg32>(kOpponentSetting));
    if (row >= 0 && drawBySubclass(app, cpu, row))
        return true;
    const x86::reg32 group = app->getMemory<x86::reg32>(kOpponentSetting);
    if (!opponentCarsOn() || group >= kGroupsWithClass || app->getMemory<x86::reg32>(kPlayersKind) >= 2)
        return false;
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerCar);
    bool ok = false;
    const x86::reg32 record = carRecord(app, cpu, player, ok);
    if (!ok || !record)
        return false;
    const x86::reg32 count = SDL_min(app->getMemory<x86::reg32>(kGroupCounts + group * 4), kCarGroupSlots);
    const x86::reg32 list = kCarGroupTable + group * kCarGroupStride;
    for (x86::reg32 k = 0; k < count; ++k)
    {
        if (app->getMemory<x86::reg32>(list + k * 4) != record)
            continue;
        if (app->getMemory<x86::reg8>(kOpponentUses + k) != 0)
            return false;   // already drawn this race: the game's draw
        app->getMemory<x86::reg8>(kOpponentUses + k) = x86::reg8(2);   // as the game's two counts for a car drawn (sub_473360, sub_4733b0)
        if (aiTracing())
            SDL_Log("[GRID] opponent's car: the player's own, %u, of %u in the list", unsigned(player), unsigned(count));
        cpu.eax = player;
        cpu.esp += 4;   // ret
        return true;
    }
    return false;
}

}  // namespace nfs3hp
