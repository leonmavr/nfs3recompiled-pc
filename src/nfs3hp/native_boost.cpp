#include <nfs3hp.h>
#include "native_boost.h"
#include <SDL3/SDL.h>
#include <cmath>

/* Port: two pushes of the player's own, on the race's clock (from
 * surfaceFrame, after the slipstream's).  The opponents get neither.
 *
 * The slingshot (NFS_SLINGSHOT, 1: its strength, up to 3; 0 or off for none).
 * Tucked in a slipstream (slipstreamShows, native_surface.cpp) for
 * NFS_SLINGSHOT_FOLLOW seconds or more, the moment the player pulls out of it
 * -- the slipstream ending, on the ground, over kLeastSpeed and off the brake --
 * the car is thrown forward: NFS_SLINGSHOT_PUSH m/s2 along its own way, wearing
 * down to none over NFS_SLINGSHOT_SECONDS.  Followed for NFS_SLINGSHOT_FULL
 * seconds, all of it; less, that share of it.  Braking or leaving the ground
 * ends it.  Since the slipstream ends however the cars part, the car ahead
 * pulling away throws it too -- the follow it took is what earns it.
 *
 * The launch (NFS_LAUNCH, 1: its strength, up to 3; 0 or off for none).  As
 * the countdown lets the cars go (the race's clock passing kCountdownTo), the
 * throttle at NFS_LAUNCH_THROTTLE or more and the revs NFS_LAUNCH_REVS_LOW to
 * NFS_LAUNCH_REVS_HIGH of the car's redline is a perfect start:
 * NFS_LAUNCH_PUSH m/s2, worn down over NFS_LAUNCH_SECONDS.  The revs over
 * NFS_LAUNCH_REVS_HIGH -- on the limiter -- spin the wheels: NFS_LAUNCH_SPIN
 * m/s2 held back over NFS_LAUNCH_SPIN_SECONDS, never into going backwards.
 * Under the window is only a slow start of the game's own.
 *
 * Pushes, as the nitro's: the velocity's x and z (+0xa4, +0xac) along the
 * car's forward, the vertical left alone.  NFS_ACTION_TRACE logs every launch,
 * with its revs, and every slingshot. */
namespace nfs3hp
{

bool slipstreamShows(win32::WinApplication* app, x86::reg32 car);   // native_surface.cpp

namespace
{

namespace boost
{
// The game's.
constexpr x86::reg32 kPlayerCar = 0x5efa48;
constexpr x86::reg32 kRaceClock = 0x7d3684;      // 64 ticks a second
constexpr x86::reg32 kSplitScreen = 0x6fd3b0;    // 1: two players
constexpr x86::reg32 kThrottle = 0x79c339;       // byte, the first player's, 0 to 255
constexpr x86::reg32 kBrake = 0x79c33a;          // and its brake
constexpr x86::reg32 kHandbrake = 0x79c33b;      // the handbrake, its bit kHandbrakeBit
constexpr x86::reg8 kHandbrakeBit = 0x04;
constexpr x86::sreg32 kCountdownTo = 0x220;      // the cars are let go here (sub_482620)
constexpr x86::reg32 kVelocity = 0xa4;           // car: floats x, y, z, m/s
constexpr x86::reg32 kForward = 0xd8;
constexpr x86::reg32 kAir = 0x164;               // word: ticks off the ground
constexpr x86::reg32 kRevs = 0x590;              // the engine's rpm
constexpr x86::reg32 kTable = 0x528;             // its data table: the redline at +0x1c4
constexpr x86::reg32 kRedline = 0x1c4;
constexpr x86::reg32 kGuestLow = 0x400000, kGuestHigh = 0x11000000;
// The port's: the switches' defaults and their most.
constexpr float kSlingshot = 1.0f, kSlingshotMost = 3.0f;
constexpr float kSlingshotPush = 6.0f, kSlingshotPushMost = 15.0f;          // m/s2 at its start
constexpr float kSlingshotSeconds = 2.5f, kSlingshotSecondsMost = 10.0f;    // to wear down to none
constexpr float kSlingshotFollow = 0.75f, kSlingshotFollowMost = 10.0f;      // s in a slipstream to earn one
constexpr float kSlingshotFull = 2.5f, kSlingshotFullMost = 20.0f;          // s in it for all of it
constexpr float kLaunch = 1.0f, kLaunchMost = 3.0f;
constexpr float kLaunchPush = 3.0f, kLaunchPushMost = 15.0f;                // m/s2
constexpr float kLaunchSeconds = 1.5f, kLaunchSecondsMost = 5.0f;
constexpr float kLaunchRevsLow = 0.85f, kLaunchRevsHigh = 0.99f;            // of the redline
constexpr float kLaunchThrottle = 0.90f;                                    // of the pedal
constexpr float kLaunchSpin = 3.0f, kLaunchSpinMost = 15.0f;                // m/s2 held back
constexpr float kLaunchSpinSeconds = 0.6f, kLaunchSpinSecondsMost = 3.0f;
constexpr float kLeastSpeed = 60.0f / 3.6f;      // m/s: slower, pulling out throws nothing
constexpr float kBraking = 0.25f;                // of the brake pedal: braking
constexpr float kTicksPerSecond = 64.0f;
}  // namespace boost

/* A switch: unset or `on` its default, `0` or `off` none, else 0 to `most`. */
float settingOf(const char* name, float otherwise, float most)
{
    const char* text = SDL_getenv(name);
    if (!text || !*text || !SDL_strcasecmp(text, "on"))
        return otherwise;
    if (!SDL_strcasecmp(text, "off"))
        return 0.0f;
    const float parsed = float(SDL_atof(text));
    return parsed >= 0.0f && parsed <= most ? parsed : otherwise;
}

struct Settings
{
    float slingshot, slingshotPush, slingshotSeconds, slingshotFollow, slingshotFull;
    float launch, launchPush, launchSeconds, revsLow, revsHigh, throttle, spin, spinSeconds;
};

const Settings& settings()
{
    using namespace boost;
    static const Settings s = {
        settingOf("NFS_SLINGSHOT", kSlingshot, kSlingshotMost),
        settingOf("NFS_SLINGSHOT_PUSH", kSlingshotPush, kSlingshotPushMost),
        settingOf("NFS_SLINGSHOT_SECONDS", kSlingshotSeconds, kSlingshotSecondsMost),
        settingOf("NFS_SLINGSHOT_FOLLOW", kSlingshotFollow, kSlingshotFollowMost),
        settingOf("NFS_SLINGSHOT_FULL", kSlingshotFull, kSlingshotFullMost),
        settingOf("NFS_LAUNCH", kLaunch, kLaunchMost),
        settingOf("NFS_LAUNCH_PUSH", kLaunchPush, kLaunchPushMost),
        settingOf("NFS_LAUNCH_SECONDS", kLaunchSeconds, kLaunchSecondsMost),
        settingOf("NFS_LAUNCH_REVS_LOW", kLaunchRevsLow, 1.5f),
        settingOf("NFS_LAUNCH_REVS_HIGH", kLaunchRevsHigh, 1.5f),
        settingOf("NFS_LAUNCH_THROTTLE", kLaunchThrottle, 1.0f),
        settingOf("NFS_LAUNCH_SPIN", kLaunchSpin, kLaunchSpinMost),
        settingOf("NFS_LAUNCH_SPIN_SECONDS", kLaunchSpinSeconds, kLaunchSpinSecondsMost),
    };
    return s;
}

struct State
{
    x86::reg32 car = 0;
    x86::sreg32 lastClock = -1;
    bool slipping = false;
    float followed = 0.0f;        // s in this slipstream
    float slingLeft = 0.0f;       // s of the slingshot left
    float slingPush = 0.0f;       // m/s2 at its start
    float launchLeft = 0.0f;      // s of the launch's push left
    float spinLeft = 0.0f;        // s of the wheelspin left
    unsigned slingshots = 0;
    unsigned perfectStarts = 0;
};
State s_state;

float valueAt(win32::WinApplication* app, x86::reg32 at) { return app->getMemory<float>(at); }

/* `accel` m/s2 for `dt` s along the car's own way, x and z; a negative one never
 * takes it backwards. */
void push(win32::WinApplication* app, x86::reg32 car, float accel, float dt)
{
    using namespace boost;
    const float f[3] = { valueAt(app, car + kForward), valueAt(app, car + kForward + 4), valueAt(app, car + kForward + 8) };
    float v[3] = { valueAt(app, car + kVelocity), valueAt(app, car + kVelocity + 4), valueAt(app, car + kVelocity + 8) };
    float step = accel * dt;
    if (step < 0.0f)
    {
        const float along = v[0] * f[0] + v[2] * f[2];
        step = -SDL_min(-step, SDL_max(along, 0.0f));
    }
    v[0] += f[0] * step;
    v[2] += f[2] * step;
    app->getMemory<float>(car + kVelocity) = v[0];
    app->getMemory<float>(car + kVelocity + 8) = v[2];
}

float revShare(win32::WinApplication* app, x86::reg32 car)
{
    using namespace boost;
    const x86::reg32 table = app->getMemory<x86::reg32>(car + kTable);
    if (table < kGuestLow || table >= kGuestHigh)
        return -1.0f;
    const x86::sreg32 redline = app->getMemory<x86::sreg32>(table + kRedline);
    if (redline < 2000 || redline > 20000)
        return -1.0f;
    return float(app->getMemory<x86::sreg32>(car + kRevs)) / float(redline);
}

}  // namespace

void boostFrame(win32::WinApplication* app, int ticks)
{
    using namespace boost;
    const Settings& set = settings();
    const x86::reg32 car = app->getMemory<x86::reg32>(kPlayerCar);
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    State& s = s_state;
    if (car != s.car || clock < s.lastClock)
    {
        const unsigned slingshots = s.slingshots, perfect = s.perfectStarts;
        s = State();   // a new race
        s.car = car;
        s.slingshots = slingshots;
        s.perfectStarts = perfect;
    }
    const x86::sreg32 before = s.lastClock;
    s.lastClock = clock;
    if (!car || ticks <= 0 || app->getMemory<x86::reg32>(kSplitScreen) == 1)
        return;
    const float dt = float(ticks) / kTicksPerSecond;
    const bool trace = SDL_getenv("NFS_ACTION_TRACE") != nullptr;
    const bool grounded = app->getMemory<uint16_t>(car + kAir) == 0;
    const bool braking = float(app->getMemory<x86::reg8>(kBrake)) / 255.0f >= kBraking
                         || (app->getMemory<x86::reg8>(kHandbrake) & kHandbrakeBit) != 0;
    const float v[3] = { valueAt(app, car + kVelocity), valueAt(app, car + kVelocity + 4), valueAt(app, car + kVelocity + 8) };
    const float speed = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);

    // The launch, once, as the cars are let go.
    if (set.launch > 0.0f && before >= 0 && before <= kCountdownTo && clock > kCountdownTo)
    {
        const float throttle = float(app->getMemory<x86::reg8>(kThrottle)) / 255.0f;
        const float revs = revShare(app, car);
        const char* what = "slow";
        if (throttle >= set.throttle && revs > set.revsHigh)
        {
            s.spinLeft = set.spinSeconds;
            what = "wheelspin";
        }
        else if (throttle >= set.throttle && revs >= set.revsLow)
        {
            s.launchLeft = set.launchSeconds;
            ++s.perfectStarts;
            what = "perfect";
        }
        if (trace)
            SDL_Log("[ACTION] launch: throttle %.2f, revs %.3f of the redline (perfect %.2f to %.2f): %s",
                    double(throttle), double(revs), double(set.revsLow), double(set.revsHigh), what);
    }
    if (s.launchLeft > 0.0f)
    {
        push(app, car, set.launch * set.launchPush * s.launchLeft / SDL_max(set.launchSeconds, 0.01f), dt);
        s.launchLeft = SDL_max(0.0f, s.launchLeft - dt);
    }
    if (s.spinLeft > 0.0f)
    {
        push(app, car, -set.launch * set.spin, dt);
        s.spinLeft = SDL_max(0.0f, s.spinLeft - dt);
    }

    // The slingshot: earned in a slipstream, thrown as it ends.
    const bool slipping = slipstreamShows(app, car);
    if (slipping)
        s.followed += dt;
    else if (s.slipping)
    {
        if (set.slingshot > 0.0f && s.followed >= set.slingshotFollow && grounded && !braking && speed >= kLeastSpeed)
        {
            const float share = SDL_min(1.0f, s.followed / SDL_max(set.slingshotFull, 0.01f));
            s.slingPush = set.slingshot * set.slingshotPush * share;
            s.slingLeft = set.slingshotSeconds;
            ++s.slingshots;
            if (trace)
                SDL_Log("[ACTION] slingshot: followed %.1f s, %.2f m/s2 over %.1f s at %.0f km/h", double(s.followed),
                        double(s.slingPush), double(s.slingLeft), double(speed * 3.6f));
        }
        s.followed = 0.0f;
    }
    s.slipping = slipping;
    if (s.slingLeft > 0.0f)
    {
        if (braking || !grounded)
            s.slingLeft = 0.0f;   // braking or a jump ends it
        else
        {
            push(app, car, s.slingPush * s.slingLeft / SDL_max(set.slingshotSeconds, 0.01f), dt);
            s.slingLeft = SDL_max(0.0f, s.slingLeft - dt);
        }
    }
}

unsigned boostSlingshots() { return s_state.slingshots; }
float boostSlingshotLeft() { return s_state.slingLeft; }
unsigned boostPerfectStarts() { return s_state.perfectStarts; }

}  // namespace nfs3hp
