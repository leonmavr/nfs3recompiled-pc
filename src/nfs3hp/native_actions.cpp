#include <nfs3hp.h>
#include "native_actions.h"
#include "native_nitro.h"
#include <SDL3/SDL.h>
#include <cmath>

/* Port: the player's actions, for the HUD's action slot (native_slipstream.cpp
 * draws it).  Each frame, which of them is going on:
 *
 *  - Slipstream: while its air lines show (slipstreamShows, native_surface.cpp).
 *  - Drift: a bending line with the brake on or the tyres slipping.  On the
 *    ground, over kDriftLeastSpeed, turning (the car's spin about its own up,
 *    kDriftYaw or more) and either braking (the brake over kDriftBrake, or the
 *    handbrake) or sliding (kDriftSideways or more across its own line, where
 *    the tyre smoke starts).  Braking in a straight line has no turn, so it
 *    never counts.  It has to last kDriftStart to start, and ends kDriftHold
 *    after it stops.
 *  - Air: off the ground kAirLeastTicks or more (a crest's hop is not air),
 *    shown until kAirHold after landing.
 * The three that last have a time (ActionNow::seconds): how long the
 * slipstream, the slide or the flight has been going, counted only while it is
 * (not through a drift's or a landing's hold).
 *  - Near miss: each one the nitro counts (nitroNearMisses, native_nitro.cpp:
 *    traffic passed close and fast without a touch), shown kNearMissShow.
 *  - Perfect start: the launch with the most pull.  As the countdown lets the
 *    cars go (the race's clock passing kCountdownTo), the throttle at
 *    kPerfectThrottle or more and the engine's revs just under its redline --
 *    kPerfectLow to kPerfectHigh of it, the top of the torque, short of the
 *    limiter's bounce.  Shown kPerfectShow.
 *
 * One at a time: of those going on, the one that started last.  A drift with a
 * slipstream starting in it shows the slipstream; when that ends, the drift if
 * it is still going.  NFS_ACTION_TRACE says each start, and the revs at every
 * launch, to tune the perfect start by. */
namespace nfs3hp
{

bool slipstreamShows(win32::WinApplication* app, x86::reg32 car);   // native_surface.cpp

namespace
{

namespace action
{
// The game's.
constexpr x86::reg32 kPlayerCar = 0x5efa48;      // the first player's car
constexpr x86::reg32 kRaceClock = 0x7d3684;      // 64 ticks a second
constexpr x86::reg32 kThrottle = 0x79c339;       // byte, the first player's, 0 to 255
constexpr x86::reg32 kBrake = 0x79c33a;          // and its brake
constexpr x86::reg32 kHandbrake = 0x79c33b;      // and the handbrake, its bit kHandbrakeBit
constexpr x86::reg8 kHandbrakeBit = 0x04;
constexpr x86::sreg32 kCountdownTo = 0x220;      // the cars are let go here (sub_482620)
constexpr x86::reg32 kVelocity = 0xa4;           // car: floats x, y, z, m/s
constexpr x86::reg32 kRight = 0xc0, kUp = 0xcc, kForward = 0xd8;   // its axes
constexpr x86::reg32 kSpin = 0xe4;               // its spin in the world, rad/s
constexpr x86::reg32 kAir = 0x164;               // word: ticks off the ground
constexpr x86::reg32 kRevs = 0x590;              // the engine's rpm
constexpr x86::reg32 kTable = 0x528;             // its data table: the redline at +0x1c4
constexpr x86::reg32 kRedline = 0x1c4;
constexpr x86::reg32 kGuestLow = 0x400000, kGuestHigh = 0x11000000;   // where a table can be
// The port's.
constexpr float kDriftLeastSpeed = 30.0f / 3.6f;   // m/s
constexpr float kDriftSideways = 1.2f;             // m/s across its line: the tyre smoke's own start
constexpr float kDriftBrake = 0.25f;               // of the brake pedal
constexpr float kDriftYaw = 0.20f;                 // rad/s of turn: a bending line
constexpr float kDriftStart = 0.15f;               // s it has to last to start
constexpr float kDriftHold = 0.40f;                // s it stays after
constexpr x86::reg32 kAirLeastTicks = 20;          // 0.31 s off the ground
constexpr float kAirHold = 0.50f;                  // s after landing
constexpr float kNearMissShow = 1.5f;              // s
constexpr float kPerfectThrottle = 0.90f;          // of the pedal
constexpr float kPerfectLow = 0.85f;               // of the redline
constexpr float kPerfectHigh = 0.99f;
constexpr float kPerfectShow = 2.0f;               // s
}  // namespace action

struct Track
{
    bool on = false;
    unsigned start = 0;   // its start's number
    float seconds = 0.0f; // how long it has been going
};

Track s_tracks[ActionCount];
unsigned s_starts = 0;
float s_driftFor = 0.0f;      // s the slide has lasted
float s_driftLeft = 0.0f;     // s it is still shown for
float s_airLeft = 0.0f;
float s_missLeft = 0.0f;
float s_perfectLeft = 0.0f;
unsigned s_misses = 0;
x86::sreg32 s_lastClock = -1;

float valueAt(win32::WinApplication* app, x86::reg32 at) { return app->getMemory<float>(at); }

float dot(win32::WinApplication* app, x86::reg32 a, x86::reg32 b)
{
    return valueAt(app, a) * valueAt(app, b) + valueAt(app, a + 4) * valueAt(app, b + 4)
           + valueAt(app, a + 8) * valueAt(app, b + 8);
}

bool sliding(win32::WinApplication* app, x86::reg32 car)
{
    using namespace action;
    if (app->getMemory<uint16_t>(car + kAir) != 0)
        return false;
    const float along = dot(app, car + kVelocity, car + kForward);
    const float across = SDL_fabsf(dot(app, car + kVelocity, car + kRight));
    const float speed = std::sqrt(along * along + across * across);
    const float turn = SDL_fabsf(dot(app, car + kSpin, car + kUp));
    const bool braking = float(app->getMemory<x86::reg8>(kBrake)) / 255.0f >= kDriftBrake
                         || (app->getMemory<x86::reg8>(kHandbrake) & kHandbrakeBit) != 0;
    return speed > kDriftLeastSpeed && turn >= kDriftYaw && (braking || across >= kDriftSideways);
}

/* The revs as a share of the car's redline; < 0 when it has no table. */
float revShare(win32::WinApplication* app, x86::reg32 car)
{
    using namespace action;
    const x86::reg32 table = app->getMemory<x86::reg32>(car + kTable);
    if (table < kGuestLow || table >= kGuestHigh)
        return -1.0f;
    const x86::sreg32 redline = app->getMemory<x86::sreg32>(table + kRedline);
    if (redline < 2000 || redline > 20000)
        return -1.0f;
    return float(app->getMemory<x86::sreg32>(car + kRevs)) / float(redline);
}

const char* nameOf(int kind)
{
    static const char* names[ActionCount] = { "slipstream", "drift", "air", "near miss", "perfect start" };
    return kind >= 0 && kind < ActionCount ? names[kind] : "none";
}

}  // namespace

ActionNow actionTick(win32::WinApplication* app, float dt, bool restart)
{
    using namespace action;
    const x86::reg32 car = app->getMemory<x86::reg32>(kPlayerCar);
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    if (restart)
    {
        for (Track& t : s_tracks)
            t = Track();
        s_driftFor = s_driftLeft = s_airLeft = s_missLeft = s_perfectLeft = 0.0f;
        s_misses = nitroNearMisses();
        s_lastClock = -1;
    }
    bool now[ActionCount] = {};
    bool again[ActionCount] = {};   // an event come again while it shows
    bool going[ActionCount] = {};   // what its time counts: the thing itself, not its hold
    if (car)
    {
        now[ActionSlipstream] = going[ActionSlipstream] = slipstreamShows(app, car);

        if (sliding(app, car))
            s_driftFor += dt;
        else
            s_driftFor = 0.0f;
        going[ActionDrift] = s_driftFor >= kDriftStart;
        if (going[ActionDrift])
            s_driftLeft = kDriftHold;
        else
            s_driftLeft = SDL_max(0.0f, s_driftLeft - dt);
        now[ActionDrift] = s_driftLeft > 0.0f;

        going[ActionAir] = app->getMemory<uint16_t>(car + kAir) >= kAirLeastTicks;
        if (going[ActionAir])
            s_airLeft = kAirHold;
        else
            s_airLeft = SDL_max(0.0f, s_airLeft - dt);
        now[ActionAir] = s_airLeft > 0.0f;

        const unsigned misses = nitroNearMisses();
        if (misses != s_misses)
        {
            again[ActionNearMiss] = s_missLeft > 0.0f;
            s_missLeft = kNearMissShow;
        }
        else
            s_missLeft = SDL_max(0.0f, s_missLeft - dt);
        s_misses = misses;
        now[ActionNearMiss] = s_missLeft > 0.0f;

        if (s_lastClock >= 0 && s_lastClock <= kCountdownTo && clock > kCountdownTo)
        {
            const float throttle = float(app->getMemory<x86::reg8>(kThrottle)) / 255.0f;
            const float revs = revShare(app, car);
            const bool perfect = throttle >= kPerfectThrottle && revs >= kPerfectLow && revs <= kPerfectHigh;
            if (perfect)
                s_perfectLeft = kPerfectShow;
            if (SDL_getenv("NFS_ACTION_TRACE"))
                SDL_Log("[ACTION] launch: throttle %.2f, revs %.2f of the redline: %s", double(throttle),
                        double(revs), perfect ? "perfect" : "not perfect");
        }
        else
            s_perfectLeft = SDL_max(0.0f, s_perfectLeft - dt);
        now[ActionPerfectStart] = s_perfectLeft > 0.0f;
    }
    s_lastClock = clock;

    ActionNow shown;
    for (int k = 0; k < ActionCount; ++k)
    {
        Track& t = s_tracks[k];
        if ((now[k] && !t.on) || again[k])
        {
            t.start = ++s_starts;
            // What it took to count as one is part of its time.
            t.seconds = k == ActionDrift ? kDriftStart : k == ActionAir ? float(kAirLeastTicks) / 64.0f : 0.0f;
            if (SDL_getenv("NFS_ACTION_TRACE"))
                SDL_Log("[ACTION] t %d %s", int(clock), nameOf(k));
        }
        t.on = now[k];
        if (going[k])
            t.seconds += dt;
        if (t.on && (shown.kind == ActionNone || t.start > shown.start))
        {
            shown.kind = ActionKind(k);
            shown.start = t.start;
            shown.seconds = t.seconds;
        }
    }
    return shown;
}

}  // namespace nfs3hp
