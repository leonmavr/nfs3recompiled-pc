#include <nfs3hp.h>
#include "native_suspension.h"
#include <SDL3/SDL.h>
#include <cmath>
#include <unordered_map>

/* Port: the cars' wheels turn as fast as they roll (NFS_WHEEL_SPIN).
 *
 * The game turns a car's wheels by a quarter of a turn a tick times its speed
 * over 30 m/s, held to a half: right by eye up to 15 m/s (54 km/h), and the
 * same 8 turns a second at any speed past it, a third of what a car at
 * 200 km/h needs.  A wheel spun up under power (+0x594) added 1.6 turns a
 * second, and nothing past the limit.
 *
 * Here each axle's angle ([car+0x938] front, [car+0x934] rear, in turns) is
 * brought on by the speed over the wheel's way round, its radius measured off
 * the car's own model (parts 1 and 3).  Spun up, the tread runs well ahead of
 * the road; locked by the brakes ([car+0x59c] bit 0 front, bit 1 rear) or, at
 * the rear, by the handbrake ([car+0x50d]), it stops -- each eased, a wheel
 * having weight.  Only the picture: nothing the game drives by reads it.
 *
 * carWheelTurn is asked by sub_4b9140 and sub_4b9280 with the ticks since they
 * last turned that axle (tools/apply_wheel_spin.py); taken, they are left no
 * ticks to add of their own, and go on to wrap the angle and make its matrix. */
namespace nfs3hp
{

namespace
{

namespace wheels
{
// The game's.
constexpr x86::reg32 kModel = 0x8a4;                       // the car's model, an FCE as loaded
constexpr x86::reg32 kSpeed = 0x4f4;                       // m/s, signed
constexpr x86::reg32 kGear = 0x50b, kReverse = 0;          // a byte
constexpr x86::reg32 kHandbrake = 0x50d;                   // a byte
constexpr x86::reg32 kLocked = 0x59c;                      // bit 0 the front axle's, bit 1 the rear's
constexpr x86::reg32 kSpunUp[2] = { 0x598, 0x594 };        // front, rear
constexpr x86::reg32 kAngle[2] = { 0x938, 0x934 };         // turns
constexpr x86::reg32 kClock = 0x7d3684;
constexpr float kTicks = 64.0f;                            // a second
// An FCE's tables.
constexpr x86::reg32 kHeader = 0x1f04, kVertices = 0x10, kPartCount = 0xf8;
constexpr x86::reg32 kFirstVertex = 0x3fc, kVertexCount = 0x4fc, kVertexSize = 12;
constexpr x86::reg32 kOrigins = 0xfc;                      // each part's place on the car
constexpr x86::reg32 kFirstPart = 1;                       // its wheels' first, the left front
constexpr x86::reg32 kWheel[2] = { 0, 2 };                 // an axle's left wheel: front, rear

// The port's.
constexpr float kRadius = 0.33f;                           // m, for a model that does not say
constexpr float kSmallest = 0.15f, kLargest = 0.8f;        // m: past these it was no wheel
constexpr x86::reg32 kMostVertices = 20000;
constexpr x86::reg32 kMeasureTicks = 64;                   // a model measured again this often, and up to as much later
constexpr float kSpinTread = 20.0f;                        // m/s: a spun-up tread runs at least this fast
constexpr float kSpinOver = 6.0f;                          // m/s: and this much over the road
constexpr float kSpinUpSeconds = 0.12f, kSpinDownSeconds = 0.25f;
constexpr float kLockSeconds = 0.05f, kReleaseSeconds = 0.12f;
}  // namespace wheels

struct Axle
{
    float over = 0.0f;       // m/s the tread runs ahead of the road
    float rolling = 1.0f;    // 1 rolling, 0 locked
};

bool wheelSpinOn()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_WHEEL_SPIN");
        return !text || (SDL_strcmp(text, "0") != 0 && SDL_strcasecmp(text, "off") != 0);
    }();
    return on;
}

/* A wheel's part of a model measured: its lowest point, its radius and half its
 * width.  False for a model without it, or a part that is no wheel. */
bool measureWheel(win32::WinApplication* app, x86::reg32 model, x86::reg32 part, WheelFoot& out)
{
    if (!model || app->getMemory<x86::reg32>(model + wheels::kPartCount) <= part)
        return false;
    const x86::reg32 count = app->getMemory<x86::reg32>(model + wheels::kVertexCount + part * 4);
    if (count == 0 || count > wheels::kMostVertices)
        return false;
    const x86::reg32 vertices = model + wheels::kHeader + app->getMemory<x86::reg32>(model + wheels::kVertices)
                                + app->getMemory<x86::reg32>(model + wheels::kFirstVertex + part * 4) * wheels::kVertexSize;
    float low[2] = { 1e9f, 1e9f }, high[2] = { -1e9f, -1e9f };   // across, up
    for (x86::reg32 i = 0; i < count; ++i)
        for (x86::reg32 k = 0; k < 2; ++k)
        {
            const float at = app->getMemory<float>(vertices + i * wheels::kVertexSize + k * 4);
            low[k] = SDL_min(low[k], at);
            high[k] = SDL_max(high[k], at);
        }
    out.radius = (high[1] - low[1]) * 0.5f;
    out.halfWidth = (high[0] - low[0]) * 0.5f;
    if (!(out.radius >= wheels::kSmallest && out.radius <= wheels::kLargest))
        return false;
    const x86::reg32 origin = model + wheels::kOrigins + part * 12;
    out.at[0] = app->getMemory<float>(origin) + (low[0] + high[0]) * 0.5f;
    out.at[1] = app->getMemory<float>(origin + 4) + low[1];
    out.at[2] = app->getMemory<float>(origin + 8);
    return true;
}

void ease(float& value, float target, float seconds, float dt)
{
    value += (target - value) * (1.0f - std::exp(-dt / seconds));
}

}  // namespace

/* A wheel (0 to 3) of a car's model, measured now and then: the memory of a
 * model may hold another in the next race. */
bool wheelFoot(win32::WinApplication* app, x86::reg32 model, x86::reg32 wheel, WheelFoot& out)
{
    struct Measured
    {
        WheelFoot foot;
        x86::reg32 at = 0;
        bool known = false, ever = false;
    };
    static std::unordered_map<x86::reg32, Measured> s_measured[kWheels];
    if (!model || wheel >= x86::reg32(kWheels))
        return false;
    Measured& m = s_measured[wheel][model];
    const x86::reg32 clock = app->getMemory<x86::reg32>(wheels::kClock);
    // Not every wheel of every car in the same tick.
    const x86::reg32 until = wheels::kMeasureTicks + ((model >> 4) + wheel * 17) % wheels::kMeasureTicks;
    if (!m.ever || clock - m.at >= until)
    {
        m.known = measureWheel(app, model, wheels::kFirstPart + wheel, m.foot);
        m.at = clock;
        m.ever = true;
    }
    if (m.known)
        out = m.foot;
    return m.known;
}

/* An axle's wheels (0 front, 1 rear) turned for so many ticks.  False to let
 * the game turn them its own way. */
bool carWheelTurn(win32::WinApplication* app, x86::reg32 car, x86::reg32 axle, x86::reg32 ticks)
{
    if (!wheelSpinOn())
        return false;
    if (x86::sreg32(ticks) <= 0)
        return true;   // turned already this frame, for another view
    static std::unordered_map<x86::reg32, Axle> s_axles[2];
    Axle& a = s_axles[axle & 1][car];
    axle &= 1;

    WheelFoot foot;
    const float radius = wheelFoot(app, app->getMemory<x86::reg32>(car + wheels::kModel), wheels::kWheel[axle], foot)
                             ? foot.radius : wheels::kRadius;

    const float dt = float(ticks) / wheels::kTicks;
    const float speed = app->getMemory<float>(car + wheels::kSpeed);
    const bool spunUp = x86::sreg32(app->getMemory<x86::reg32>(car + wheels::kSpunUp[axle])) > 0;
    const bool locked = (app->getMemory<x86::reg8>(car + wheels::kLocked) & (1u << axle)) != 0
                        || (axle == 1 && app->getMemory<x86::reg8>(car + wheels::kHandbrake) != 0);
    float over = 0.0f;
    if (spunUp && !locked)
    {
        const float way = app->getMemory<x86::reg8>(car + wheels::kGear) == wheels::kReverse ? -1.0f : 1.0f;
        over = way * SDL_max(wheels::kSpinTread - way * speed, wheels::kSpinOver);
    }
    ease(a.over, over, over != 0.0f ? wheels::kSpinUpSeconds : wheels::kSpinDownSeconds, dt);
    ease(a.rolling, locked ? 0.0f : 1.0f, locked ? wheels::kLockSeconds : wheels::kReleaseSeconds, dt);

    const float turns = (speed + a.over) * a.rolling * dt / (2.0f * SDL_PI_F * radius);
    const float angle = app->getMemory<float>(car + wheels::kAngle[axle]);
    const float turned = std::fmod(angle + turns, 1.0f);
    app->getMemory<float>(car + wheels::kAngle[axle]) = std::isfinite(turned) ? turned : 0.0f;
    return true;
}

}  // namespace nfs3hp
