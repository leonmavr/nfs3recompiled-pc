#include <nfs3hp.h>
#include "native_suspension.h"
#include <SDL3/SDL.h>
#include <cmath>
#include <unordered_map>

/* Port: the cars stand on the road, each wheel on its own ground
 * (NFS_SUSPENSION, NFS_TYRE_PATCH).
 *
 * The game rests a car's box on the road (sub_4a2630, sub_4a0580: its centre
 * at the ground's height and half its own, +0x118), but draws its model
 * 14.5 cm above that ([0x540124], sub_4bae00; [0x54012c], sub_4bb200), and its
 * shadow 12.5 cm above the road ([0x53ffc0], sub_4b81a0) so the two meet: the
 * shadow sits right under tyres that touch nothing.  And its wheels do not
 * move by the road at all, only shake at random on rough ground (+0x93c).
 *
 * Here, once a tick, each wheel's lowest point off the car's own model is held
 * against the road under it:
 *   - the car is drawn lower (or higher) by the four gaps' mean, eased
 *     (carRide, in place of the 14.5 cm), so a car whose model stands wrong in
 *     its box is put right too;
 *   - each wheel then goes up or down on its own spring for what is left, at
 *     most kMostTravel (wheelTravel), and hangs by kDroop in the air;
 *   - the shadow lies kShadowRaise over the road (carShadowRaise), the game's
 *     12.5 cm further off, where the depth is coarser;
 *   - a small dark patch lies under each tyre, fading as it leaves the road
 *     (noteCarShadow, carShadowPatches).
 * Only the picture: nothing here is written to a car's record, and no camera
 * is touched.
 *
 * The road under a wheel comes of the game's own four points
 * (car+0x300, sub_4299a0): the box's lower corners at 0.75 of its half width
 * and 0.5 of its half length, moved on by 1/32 s of the car's speed, their
 * height the road's there.  Their slope takes each back to its own wheel.  A
 * car the game moves simply (+0x88) has them stale: the ground is its box's
 * bottom.
 *
 * NFS_WHEEL_TRACE=1 logs the first player's gaps, once a second. */
namespace nfs3hp
{

void wheelContact(win32::WinApplication* app, x86::reg32 car, int wheel, float at[3]);   // native_particles.cpp

namespace
{

namespace ride
{
// The game's.
constexpr x86::reg32 kCars = 0x5e1120, kCarSize = 0x9ac, kSlots = 16;
constexpr x86::reg32 kFirstPlayer = 0x5efa48;
constexpr x86::reg32 kSimple = 0x88;                       // a byte: moved simply, its road points stale
constexpr x86::reg32 kPosition = 0x98, kVelocity = 0xa4, kAxes = 0xc0, kHalfSize = 0x114;
constexpr x86::reg32 kAir = 0x164, kModel = 0x8a4;
constexpr x86::reg32 kClock = 0x7d3684;                    // 64 a second
constexpr x86::reg32 kLift = 0x540124, kShadowLift = 0x53ffc0;
constexpr float kPointAcross = 0.75f, kPointAlong = 0.5f;  // of the box's half width and length
constexpr float kPointAhead = 1.0f / 32.0f;                // s of its speed
constexpr int kPointOf[kWheels] = { 0, 1, 3, 2 };          // the road point at each wheel's corner
// A view's, and the projection.
constexpr x86::reg32 kViewMove = 0x38, kViewTurn = 0x44;
constexpr x86::reg32 kScaleX = 0x56009c, kScaleY = 0x5600a0, kCentreX = 0x5600a4, kCentreY = 0x5600a8;

// The port's.
constexpr float kClearance = 0.0f;                         // m left under a tyre at rest
constexpr float kMostLower = 0.25f, kMostHigher = 0.08f;   // m the whole car is moved at most
constexpr float kRideSeconds = 0.5f;                       // the whole car's height eased over
constexpr float kMostTravel = 0.06f;                       // m a wheel goes up or down
constexpr float kDroop = 0.045f;                           // m a wheel hangs in the air
constexpr float kTravelHz = 6.0f, kTravelDamping = 0.75f;
constexpr float kStep = 1.0f / 240.0f;                     // s
constexpr float kLongestFrame = 0.1f;                      // s: longer is a pause or a jump
constexpr float kStalePoint = 1.0f;                        // m a road point may be off its corner
constexpr float kStaleHeight = 1.0f;                       // m the road may be off the box's bottom
constexpr float kSteepest = 1.5f;                          // the road's slope taken at most
constexpr float kUpright = 0.7f;                           // up's height under this: on its side
constexpr float kShadowRaise = 0.05f;                      // m over the road, near
constexpr float kShadowNear = 15.0f, kShadowFar = 60.0f;   // m: from kShadowRaise to the game's own
// The patches.
constexpr float kPatchRaise = 0.02f;                       // m over the road
constexpr float kPatchWide = 1.35f, kPatchLong = 0.8f;     // of the tyre's half width, of its radius
constexpr float kPatchAlpha = 110.0f;                      // of 255, at its heart (the car's shadow: 111)
constexpr float kPatchGone = 0.12f;                        // m a tyre is off the road for its patch to be gone
constexpr float kPatchFadeNear = 40.0f, kPatchFadeFar = 60.0f;   // m from the camera
constexpr float kPatchNearest = 0.6f;                      // m before the camera
constexpr std::size_t kMostNoted = 256;
}  // namespace ride

struct Ride
{
    x86::reg32 model = 0;
    bool known = false, settled = false, air = false;
    float base = 0.0f;                 // m the whole car is moved, over the game's lift
    float travel[kWheels] = {}, rate[kWheels] = {};
    float gap[kWheels] = {};           // m under each tyre as the game has it
    float road[kWheels][3] = {};       // the road under each
    float slopeX = 0.0f, slopeZ = 0.0f;
    WheelFoot foot[kWheels];
};
Ride s_rides[ride::kSlots];
x86::sreg32 s_clock = -1;
std::unordered_map<x86::reg32, ShadowPatches> s_noted;   // by the shadow's lowest vertex

float strength(const char* name, float most)
{
    const char* text = SDL_getenv(name);
    if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
        return 1.0f;
    const float parsed = float(SDL_atof(text));
    return parsed > 0.0f ? SDL_min(parsed, most) : 0.0f;
}

float suspensionSetting()
{
    static const float value = strength("NFS_SUSPENSION", 3.0f);
    return value;
}

float patchSetting()
{
    static const float value = strength("NFS_TYRE_PATCH", 2.0f);
    return value;
}

int slotOf(x86::reg32 car)
{
    const x86::reg32 off = car - ride::kCars;
    return car >= ride::kCars && off % ride::kCarSize == 0 && off / ride::kCarSize < ride::kSlots
               ? int(off / ride::kCarSize) : -1;
}

struct Car
{
    float at[3], right[3], up[3], forward[3], velocity[3], half[3];
};

Car carAt(win32::WinApplication* app, x86::reg32 car)
{
    Car c;
    for (x86::reg32 i = 0; i < 3; ++i)
    {
        c.at[i] = app->getMemory<float>(car + ride::kPosition + i * 4);
        c.velocity[i] = app->getMemory<float>(car + ride::kVelocity + i * 4);
        c.half[i] = app->getMemory<float>(car + ride::kHalfSize + i * 4);
        c.right[i] = app->getMemory<float>(car + ride::kAxes + i * 4);
        c.up[i] = app->getMemory<float>(car + ride::kAxes + 12 + i * 4);
        c.forward[i] = app->getMemory<float>(car + ride::kAxes + 24 + i * 4);
    }
    return c;
}

/* The road's slope and its height under each wheel (x and z of r.road already
 * the wheel's) from the game's four points.  False when they are stale. */
bool roadFromPoints(win32::WinApplication* app, x86::reg32 car, const Car& c, Ride& r)
{
    if (app->getMemory<x86::reg8>(car + ride::kSimple) != 0)
        return false;
    float point[kWheels][3];   // by wheel
    const float ahead = std::hypot(c.velocity[0], c.velocity[2]) * ride::kPointAhead;
    for (int w = 0; w < kWheels; ++w)
    {
        wheelContact(app, car, ride::kPointOf[w], point[w]);
        const float across = (w & 1 ? 1.0f : -1.0f) * ride::kPointAcross * c.half[0];
        const float along = (w < 2 ? 1.0f : -1.0f) * ride::kPointAlong * c.half[2];
        float corner[3];
        for (int i = 0; i < 3; ++i)
            corner[i] = c.at[i] + c.right[i] * across - c.up[i] * c.half[1] + c.forward[i] * along;
        if (!(std::hypot(point[w][0] - corner[0], point[w][2] - corner[2]) < ahead + ride::kStalePoint)
            || !(std::fabs(point[w][1] - corner[1]) < ride::kStaleHeight))
            return false;
    }
    // Front less rear, right less left: two rises over two runs.
    float a[3], b[3];
    for (int i = 0; i < 3; ++i)
    {
        a[i] = (point[0][i] + point[1][i] - point[2][i] - point[3][i]) * 0.5f;
        b[i] = (point[1][i] + point[3][i] - point[0][i] - point[2][i]) * 0.5f;
    }
    const float det = a[0] * b[2] - a[2] * b[0];
    if (!(std::fabs(det) > 0.1f))
        return false;
    r.slopeX = SDL_clamp((a[1] * b[2] - a[2] * b[1]) / det, -ride::kSteepest, ride::kSteepest);
    r.slopeZ = SDL_clamp((a[0] * b[1] - a[1] * b[0]) / det, -ride::kSteepest, ride::kSteepest);
    for (int w = 0; w < kWheels; ++w)
        r.road[w][1] = point[w][1] + r.slopeX * (r.road[w][0] - point[w][0]) + r.slopeZ * (r.road[w][2] - point[w][2]);
    return true;
}

void updateRide(win32::WinApplication* app, x86::reg32 car, Ride& r, float dt)
{
    const x86::reg32 model = app->getMemory<x86::reg32>(car + ride::kModel);
    if (model != r.model)
    {
        r = Ride{};
        r.model = model;
    }
    r.known = false;
    if (!model)
        return;
    for (int w = 0; w < kWheels; ++w)
        if (!wheelFoot(app, model, x86::reg32(w), r.foot[w]))
            return;
    const Car c = carAt(app, car);
    r.air = app->getMemory<uint16_t>(car + ride::kAir) != 0;
    if (!(c.up[1] > ride::kUpright))
    {
        // On its side or its roof: the wheels back in the middle, no road for them.
        r.air = true;
        for (float& gap : r.gap)
            gap = 1.0f;
    }
    else
    {
        const float lift = app->getMemory<float>(ride::kLift);
        float tyre[kWheels];
        for (int w = 0; w < kWheels; ++w)
        {
            const WheelFoot& foot = r.foot[w];
            float at[3];
            for (int i = 0; i < 3; ++i)
                at[i] = c.at[i] + c.right[i] * foot.at[0] + c.up[i] * foot.at[1] + c.forward[i] * foot.at[2];
            r.road[w][0] = at[0];
            r.road[w][2] = at[2];
            tyre[w] = at[1] + lift;
        }
        if (!roadFromPoints(app, car, c, r))
        {
            r.slopeX = -c.up[0] / c.up[1];
            r.slopeZ = -c.up[2] / c.up[1];
            const float bottom = c.at[1] - c.half[1];
            for (int w = 0; w < kWheels; ++w)
                r.road[w][1] = bottom + r.slopeX * (r.road[w][0] - c.at[0]) + r.slopeZ * (r.road[w][2] - c.at[2]);
        }
        for (int w = 0; w < kWheels; ++w)
            r.gap[w] = tyre[w] - r.road[w][1];
    }
    r.known = true;
    if (!r.air)
    {
        const float mean = (r.gap[0] + r.gap[1] + r.gap[2] + r.gap[3]) * 0.25f;
        const float to = SDL_clamp(ride::kClearance - mean, -ride::kMostLower, ride::kMostHigher);
        if (!r.settled)
            r.base = to;
        else
            r.base += (to - r.base) * (1.0f - std::exp(-dt / ride::kRideSeconds));
        r.settled = true;
    }
    const float most = ride::kMostTravel * suspensionSetting();
    for (int w = 0; w < kWheels; ++w)
    {
        const float to = r.air ? -SDL_min(ride::kDroop * suspensionSetting(), most)
                               : SDL_clamp(ride::kClearance - r.gap[w] - r.base, -most, most);
        const float omega = 6.2832f * ride::kTravelHz;
        for (float left = dt; left > 1e-6f; left -= ride::kStep)
        {
            const float step = SDL_min(left, ride::kStep);
            r.rate[w] += (omega * omega * (to - r.travel[w]) - 2.0f * ride::kTravelDamping * omega * r.rate[w]) * step;
            r.travel[w] += r.rate[w] * step;
        }
        if (!(std::fabs(r.travel[w]) <= most))   // against its stop, or no number at all
        {
            r.travel[w] = std::isfinite(r.travel[w]) ? SDL_clamp(r.travel[w], -most, most) : 0.0f;
            r.rate[w] = 0.0f;
        }
    }
}

void trace(win32::WinApplication* app, x86::sreg32 clock)
{
    static const bool on = SDL_getenv("NFS_WHEEL_TRACE") != nullptr;
    static x86::sreg32 said = -64;
    if (!on || (clock >= said && clock - said < 64))
        return;
    const x86::reg32 car = app->getMemory<x86::reg32>(ride::kFirstPlayer);
    const int slot = slotOf(car);
    if (slot < 0 || !s_rides[slot].known)
        return;
    said = clock;
    const Ride& r = s_rides[slot];
    float left[kWheels];
    for (int w = 0; w < kWheels; ++w)
        left[w] = (r.gap[w] + r.base + r.travel[w]) * 100.0f;
    SDL_Log("[WHEEL] t %d%s gaps as the game draws them LF %.1f RF %.1f LR %.1f RR %.1f cm; car moved %.1f cm; "
            "left under the tyres %.1f %.1f %.1f %.1f cm",
            int(clock), r.air ? " in the air," : "", double(r.gap[0] * 100.0f), double(r.gap[1] * 100.0f),
            double(r.gap[2] * 100.0f), double(r.gap[3] * 100.0f), double(r.base * 100.0f), double(left[0]),
            double(left[1]), double(left[2]), double(left[3]));
}

const Ride* rideOf(x86::reg32 car)
{
    const int slot = suspensionSetting() > 0.0f ? slotOf(car) : -1;
    return slot >= 0 && s_rides[slot].model && s_rides[slot].settled ? &s_rides[slot] : nullptr;
}

/* A point of the world in a view, on the screen as the game projects it. */
bool project(win32::WinApplication* app, x86::reg32 view, const float at[3], ShadowPatches::Corner& out)
{
    float p[3];
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        p[k] = app->getMemory<float>(view + ride::kViewMove + k * 4);
        for (x86::reg32 i = 0; i < 3; ++i)
            p[k] += at[i] * app->getMemory<float>(view + ride::kViewTurn + (i * 3 + k) * 4);
    }
    if (!(p[2] > ride::kPatchNearest))
        return false;
    out.x = app->getMemory<float>(ride::kScaleX) * p[0] / p[2] + app->getMemory<float>(ride::kCentreX);
    out.y = app->getMemory<float>(ride::kScaleY) * p[1] / p[2] + app->getMemory<float>(ride::kCentreY);
    out.z = p[2];
    return true;
}

/* How far before the camera a point is. */
float depthIn(win32::WinApplication* app, x86::reg32 view, const Car& c)
{
    float z = app->getMemory<float>(view + ride::kViewMove + 8);
    for (x86::reg32 i = 0; i < 3; ++i)
        z += c.at[i] * app->getMemory<float>(view + ride::kViewTurn + (i * 3 + 2) * 4);
    return z;
}

float between(float value, float from, float to)
{
    return SDL_clamp((value - from) / (to - from), 0.0f, 1.0f);
}

}  // namespace

/* Every car's ride brought on to now, once a tick: asked as a frame's drawing
 * begins, and by the first car drawn of a frame without a sky. */
void suspensionFrame(win32::WinApplication* app)
{
    if (suspensionSetting() <= 0.0f)
        return;
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(ride::kClock));
    if (clock == s_clock)
        return;
    if (s_clock < 0 || clock < s_clock)
        for (Ride& r : s_rides)
            r = Ride{};   // a new race
    float dt = s_clock < 0 || clock < s_clock ? 0.0f : float(clock - s_clock) / 64.0f;
    s_clock = clock;
    if (dt > ride::kLongestFrame)
        dt = 0.0f;
    for (x86::reg32 k = 0; k < ride::kSlots; ++k)
        updateRide(app, ride::kCars + k * ride::kCarSize, s_rides[k], dt);
    trace(app, clock);
}

/* How far over its place a car's model is drawn: the game's `lift`, and what
 * puts its tyres on the road. */
float carRide(win32::WinApplication* app, x86::reg32 car, float lift)
{
    suspensionFrame(app);
    const Ride* r = rideOf(car);
    return r ? lift + r->base : lift;
}

/* How far up its own axis a wheel (0 to 3: left and right front, left and
 * right rear) is drawn from its place on the car whose axes these are. */
float wheelTravel(win32::WinApplication* app, const float axes[9], int wheel)
{
    if (suspensionSetting() <= 0.0f || wheel < 0 || wheel >= kWheels)
        return 0.0f;
    for (x86::reg32 k = 0; k < ride::kSlots; ++k)
    {
        const Ride& r = s_rides[k];
        if (!r.known || !r.settled)
            continue;
        bool same = true;
        for (x86::reg32 i = 0; i < 9 && same; ++i)
            same = axes[i] == app->getMemory<float>(ride::kCars + k * ride::kCarSize + ride::kAxes + i * 4);
        if (same)
            return r.travel[wheel];
    }
    return 0.0f;
}

/* How far over the road a car's shadow is laid. */
float carShadowRaise(win32::WinApplication* app, x86::reg32 car, x86::reg32 view)
{
    const float game = app->getMemory<float>(ride::kShadowLift);
    if (!rideOf(car) || !view)
        return game;
    const float far = between(depthIn(app, view, carAt(app, car)), ride::kShadowNear, ride::kShadowFar);
    return ride::kShadowRaise + (game - ride::kShadowRaise) * far;
}

/* A car's shadow made for a view, its four vertices at `vertices`: the patches
 * under its tyres worked out in that view, for when THRASH draws it. */
void noteCarShadow(win32::WinApplication* app, x86::reg32 vertices, x86::reg32 car, x86::reg32 view)
{
    if (s_noted.size() > ride::kMostNoted)
        s_noted.clear();
    ShadowPatches& patches = s_noted[vertices];
    patches.count = 0;
    const Ride* r = rideOf(car);
    if (!r || !r->known || !view || patchSetting() <= 0.0f)
        return;
    const Car c = carAt(app, car);
    const float distance = depthIn(app, view, c);
    const float seen = 1.0f - between(distance, ride::kPatchFadeNear, ride::kPatchFadeFar);
    if (seen <= 0.0f)
        return;
    for (int w = 0; w < kWheels; ++w)
    {
        const float off = r->gap[w] + r->base + r->travel[w];
        const float alpha = ride::kPatchAlpha * patchSetting() * seen * (1.0f - between(off, 0.0f, ride::kPatchGone));
        if (!(alpha >= 1.0f))
            continue;
        const WheelFoot& foot = r->foot[w];
        const float wide = foot.halfWidth * ride::kPatchWide, along = foot.radius * ride::kPatchLong;
        // As the shadow's own corners go: left and right front, right and left rear.
        static constexpr float kCorner[4][2] = { { -1, 1 }, { 1, 1 }, { 1, -1 }, { -1, -1 } };
        ShadowPatches::Patch& patch = patches.patch[patches.count];
        bool whole = true;
        for (int k = 0; k < 4 && whole; ++k)
        {
            const float x = c.right[0] * wide * kCorner[k][0] + c.forward[0] * along * kCorner[k][1];
            const float z = c.right[2] * wide * kCorner[k][0] + c.forward[2] * along * kCorner[k][1];
            const float at[3] = { r->road[w][0] + x,
                                  r->road[w][1] + r->slopeX * x + r->slopeZ * z + ride::kPatchRaise, r->road[w][2] + z };
            whole = project(app, view, at, patch.corner[k]);
        }
        if (!whole)
            continue;
        patch.alpha = x86::reg32(SDL_min(alpha, 255.0f));
        ++patches.count;
    }
}

/* The patches of the shadow whose lowest vertex this is, or none. */
const ShadowPatches* carShadowPatches(x86::reg32 vertices)
{
    const auto found = s_noted.find(vertices);
    return found != s_noted.end() && found->second.count > 0 ? &found->second : nullptr;
}

}  // namespace nfs3hp
