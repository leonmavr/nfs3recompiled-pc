#include <nfs3hp.h>
#include "native_guest.h"
#include "native_nitro.h"
#include <SDL3/SDL.h>

/* Port: the race's effects, made more of (tools/apply_native_effects.py).
 *
 * Sparks.  sub_42ac40 runs every frame for each car and makes what its
 * collisions throw up.  What the car touches is in [car+0x170]: 0x40000 in its
 * high word for a wall or a barrier, its material in the low byte; the speed it
 * hit at is [+0x168], its own [+0xb8], how far it is sliding [+0x15c], where
 * [+0x178..+0x180].  A material's particles are the table at 0x553740 --
 * 3 sparks (1, 2 and 4: metal, and the stone walls of Atlantica and the
 * desert's canyons are 4), 2 dust (3, 5, 7), 0 nothing (0, 6).  But the game
 * threw a burst of sparks (sub_4cac20, thirty of particle kind 3 at full
 * strength) only while scraping at over 22 m/s, and a hit made one spark
 * (sub_4cae00 of kind 3) -- so against a wall, nearly never.  Now:
 *
 * - a hit harder than 5 m/s throws a burst as strong as the hit (full at
 *   10 m/s);
 * - scraping a wall from 6 m/s throws them too, as strong as the game's own
 *   above 22 (half the car's speed);
 * - and stone and concrete that the game only dusted (2) spark as well.
 *
 * And every burst has NFS_SPARKS times as many (2 by default: the thirty at
 * [0x560ce4], kind 3's count, made sixty; 1 the game's own; 0 none of the
 * port's added bursts either).  The particles live in the game's pool of 600
 * (0x7ddfd0) and are drawn as its own are. */
namespace nfs3hp
{

namespace
{

constexpr x86::reg32 kSparkCount = 0x560ce4;   // particle kind 3's burst
constexpr x86::reg32 kSparkBurst = 0x4cac20;   // car in eax; x, y, z, strength; stdcall
constexpr x86::reg32 kMaterialParticles = 0x553740;

float sparkSetting()
{
    static const float setting = [] {
        const char* value = SDL_getenv("NFS_SPARKS");
        if (value && (SDL_strcmp(value, "off") == 0))
            return 0.0f;
        const float parsed = value && *value ? float(SDL_atof(value)) : 2.0f;
        return parsed >= 0.0f && parsed <= 6.0f ? parsed : 2.0f;
    }();
    return setting;
}

x86::reg32 asBits(float value)
{
    x86::reg32 bits;
    SDL_memcpy(&bits, &value, sizeof bits);
    return bits;
}

}  // namespace

bool crashHit(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car);   // native_crash.cpp
bool lakeStep(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car);   // native_ground.cpp

/* Walls a car glances off instead of sticking to (NFS_WALL_SLIDE).
 *
 * A wall is tested for each car by sub_4304b0: the first corner of its box in
 * a wall is handed to sub_42ee10, which pushes the car out, takes the corner's
 * speed into the wall away (no bounce: the impulse only stops it) and then
 * calls sub_42e9c0 with the wall's normal.  Together they glued cars to
 * walls: the impulse at a corner -- the front one, in a glancing hit -- turns
 * the nose into the wall, and sub_42e9c0 then, every tick of the race's 64 a
 * second that the car touches, multiplies the spin but along the normal by
 * kGameDamping (0.958), the yaw included, and every other component of the
 * velocity over kGameFast (22 m/s) by the same.  A car nosed into the wall,
 * unable to turn off it, scraped along it losing speed.  (The first try only
 * damped that less and added a small push, 2026-11-26: still sticky.)
 *
 * Here, for a wall only -- the car sub_4304b0 is testing, a level normal
 * (sub_4304b0 zeroes its height) and the car upright against it, the game's
 * other branch being a surface under the car -- the hit is the port's, worked
 * from the car as it was before the wall touched it (wallTest), as if a hand
 * set it a little aside:
 *   - the velocity along the wall kept, less kScrape a tick of contact, and
 *     what went into the wall gone but for a slight push off it, as fast as
 *     it went in up to kPush m/s; up and down the game's;
 *   - the spin as it was before the hit -- the corner's impulse undone, so
 *     the wall turns the car neither into itself nor away: the car keeps the
 *     way it faces.  The spin goes where the game keeps it, the world's
 *     (+0xe4) and the car's own (+0x4f8, +0x4fc, +0x500).
 *   - a glancing hit keeps the car's speed, turned along the wall, rather than
 *     only the part of it that ran along the wall: the walls are straight
 *     pieces from one road slice to the next, and where a curve's pieces meet
 *     -- more where the wall's distance from the road steps between two slices
 *     -- the next piece stands across the car's way by up to tens of degrees.
 *     A car sliding along one piece met the next as a wall hit at that angle:
 *     the part of its speed into it, and much of the speed along, gone at
 *     once -- an abrupt stop in the middle of a slide (2026-12-10).  So up to
 *     kKeepAngle into the wall the whole level speed goes on along it; from
 *     kLoseAngle what ran along it alone, as before; between the two a blend.
 * NFS_WALL_SLIDE (0.8) scales the push, 0/off the game's own.
 * Not in a network race, where every machine must drive alike.
 * NFS_WALL_TRACE logs each hit. */
namespace
{

constexpr x86::reg32 kRaceKind = 0x6fd3b0;   // 2: a network race
constexpr x86::reg32 kCarVelocity = 0xa4;    // three floats, the world's
constexpr x86::reg32 kCarMatrix = 0xc0;      // three rows: right, up, forward
constexpr x86::reg32 kCarSpin = 0xe4;        // three floats, the world's
constexpr x86::reg32 kCarOwnSpin = 0x4f8;    // three floats, the car's own: about right, up, forward
constexpr float kGameUnder = 0.9f;           // [0x5373cc]: up . normal over this is a surface under the car
constexpr float kSlideDefault = 0.8f;        // NFS_WALL_SLIDE's
constexpr float kScrape = 0.997f;            // of the speed along the wall kept, a tick of contact
constexpr float kPush = 0.4f;                // m/s off the wall at most: a hand setting it aside
constexpr float kKeepAngle = 0.52f;          // rad (30 degrees) into the wall or less: the whole speed turned along it
constexpr float kLoseAngle = 0.87f;          // rad (50 degrees) or more: only what ran along it kept

float wallSlideSetting()
{
    static const float value = [] {
        const char* text = SDL_getenv("NFS_WALL_SLIDE");
        if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
            return kSlideDefault;
        if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(text));
        return parsed > 0.0f ? SDL_min(parsed, 1.0f) : kSlideDefault;
    }();
    return value;
}

/* The car sub_4304b0 is testing, its velocity and spin before the wall acted. */
x86::reg32 s_wallCar = 0;
float s_wallBefore[3] = {};
float s_spinBefore[3] = {};
float s_ownSpinBefore[3] = {};

}  // namespace

/* A hit that is not sub_4304b0's -- a track object's, a scenery wall's
 * (native_objects.cpp), both through sub_42efe0 to sub_42ee10 and sub_42e9c0
 * -- is not a wall's: nothing of the wall's test is kept for it.  The car was
 * kept after sub_4304b0 when it touched no wall, and the next tick's object
 * hits went through wallContact and wallFriction as a slice's step: a car
 * meeting an object head on, off the road's middle, was set aside 4 cm with
 * its speed kept along the "wall" -- through it (2026-12-16). */
void wallForget()
{
    s_wallCar = 0;
}

bool groundHold(win32::WinApplication* app, x86::reg32 car, float corner[3], float normal[3], x86::reg32& kind);   // native_ground.cpp

/* sub_4304b0 (eax: the car), its top: noted, and the game's test runs -- or, on a track
 * whose walls are its driven ground's edges, the car's deepest corner is the hit
 * (groundHold): what sub_4304b0 does with a corner it finds, done with that one. */
bool wallTest(win32::WinApplication* app, x86::CPU& cpu)
{
    s_wallCar = 0;
    if (wallSlideSetting() <= 0.0f || app->getMemory<x86::reg32>(kRaceKind) == 2)
        return false;
    s_wallCar = cpu.eax;
    for (int k = 0; k < 3; ++k)
    {
        s_wallBefore[k] = app->getMemory<float>(cpu.eax + kCarVelocity + 4 * k);
        s_spinBefore[k] = app->getMemory<float>(cpu.eax + kCarSpin + 4 * k);
        s_ownSpinBefore[k] = app->getMemory<float>(cpu.eax + kCarOwnSpin + 4 * k);
    }
    const x86::reg32 car = cpu.eax;
    float corner[3], normal[3];
    x86::reg32 kind = 0;
    if (!groundHold(app, car, corner, normal, kind))
        return false;
    const x86::reg32 saved[] = { cpu.eax, cpu.ebx, cpu.ecx, cpu.edx, cpu.esi, cpu.edi, cpu.ebp, cpu.esp };
    const x86::reg32 scratch = (cpu.esp - 0x400) & ~0xfu;   // below the stack, free while this runs
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        app->getMemory<float>(scratch + 4 * k) = corner[k];
        app->getMemory<float>(scratch + 12 + 4 * k) = normal[k];
        app->getMemory<float>(scratch + 24 + 4 * k) = corner[k];   // the point on the wall: wallContact's
    }
    cpu.edx = scratch;
    cpu.ebx = scratch + 12;
    cpu.ecx = scratch + 24;
    cpu.esp = scratch - 0x40;
    bool ran = guest::call(app, cpu, 0x42ee10);
    if (ran && cpu.eax)
    {
        app->getMemory<x86::reg32>(car + 0x170) = kind;
        if (app->getMemory<x86::reg8>(car + 0x200) & 2)
        {
            cpu.eax = car;
            cpu.edx = scratch + 12;
            ran = guest::call(app, cpu, 0x406160);
        }
        if (ran && (app->getMemory<x86::reg8>(car + 0x200) & 4))
        {
            cpu.eax = car;
            ran = guest::call(app, cpu, 0x4aa4f4);
        }
    }
    if (!ran)
        return true;   // the game stopped in it
    cpu.eax = saved[0];
    cpu.ebx = saved[1];
    cpu.ecx = saved[2];
    cpu.edx = saved[3];
    cpu.esi = saved[4];
    cpu.edi = saved[5];
    cpu.ebp = saved[6];
    cpu.esp = saved[7] + 4;   // ret
    return true;
}

/* The road's slices meeting -- a wall that seems to stand across the road.
 *
 * sub_4304b0 tests each corner of the car against the quad of the road it is
 * in (the car's at +0xc: its four corners P0..P3 at +0x30, +0x3c, +0x48,
 * +0x54, 16.16).  sub_41fd60 says which of the quad's four edges the corner
 * is past -- 4 and 8 the two along the road, 1 and 2 the two across it, where
 * the next slice begins -- and an edge counts as a wall when there is no quad
 * past it (sub_41f870 0) or the quad past it is not one a car may be on
 * (sub_430350 1).  The wall's normal is the edge's (sub_430210).  Where the
 * walls step in from one slice to the next, a car sliding along the wall of
 * slice A puts its front corner past A's front edge into a quad of slice B
 * that is outside B's wall: the edge across the road counts as the wall, and
 * its normal points straight back along the road.  sub_42ee10 then pushed the
 * car back by the corner's depth and the wall's friction took the speed into
 * that "wall" -- nearly all of it: a stop in the middle of a slide, as if a
 * wall stood in front.  (When none of the edges passed counts, the game uses
 * the line from the corner to the car's middle as the normal: from a front
 * corner, also mostly backwards.)
 *
 * wallContact, at sub_42ee10's top, for the car sub_4304b0 is testing: a
 * normal within kAcrossCos of the road's own direction (the node's right
 * vector, [0x5dd948] + 36 * [car+0x1c], signed bytes at +0x18 over 128), from
 * a corner kSideBand or more off the road's middle, with the car going along
 * the road (within kAlongSin of it, over kAlongSpeed), is the next slice's wall
 * met from the side: the normal is made the road's sideways one, pointing back
 * to its middle, and the contact point is put so that the car is set aside by
 * kStepPush a tick -- out of the step over a few ticks rather than at once.
 * The wall's friction (wallFriction) then sees a wall along the car's way: the
 * speed is kept but for the scrape.  A wall that truly stands across the road
 * (the nose between a fork's two ways, met head on) is hit as before: the car
 * is not going along the road there, or its corner is near the middle. */
namespace
{
constexpr x86::reg32 kNodes = 0x5dd948;       // the road's nodes, 36 bytes each
constexpr x86::reg32 kNodeSize = 36;
constexpr x86::reg32 kCarNode = 0x1c;         // the node the car is at
constexpr x86::reg32 kNodeRight = 0x18;       // three signed bytes, over 128: the road's sideways
constexpr float kNodeFixed = 1.0f / 65536.0f; // the node's place, 16.16
constexpr float kAcrossCos = 0.34f;           // |normal . sideways| under this: a normal along the road (within 20 degrees)
constexpr float kSideBand = 2.0f;             // m off the road's middle, the corner, at least
constexpr float kAlongSin = 0.64f;            // |velocity . sideways| / speed under this: going along the road (40 degrees)
constexpr float kAlongSpeed = 5.0f;           // m/s, at least
constexpr float kUnderCar = 0.6f;             // of the normal's length, its height: more is a surface under the car, not a wall
constexpr float kEdgePush = 0.35f;            // m at most a tick, back over the driven ground's edge
constexpr float kStepPush = 0.04f;            // m the car is set aside a tick of contact (2.6 m/s at 64 a second)
}  // namespace

/* sub_42ee10 (eax: the car, edx: the corner, ebx: the normal, ecx: the point
 * on the wall; all three float vectors in sub_4304b0's frame): the normal and
 * the point remade for a slice's step (above); the game's code runs on. */
bool groundEdge(win32::WinApplication* app, x86::reg32 car, const float at[3], float out[2], float& deep);   // native_ground.cpp

bool wallContact(win32::WinApplication* app, x86::CPU& cpu)
{
    const x86::reg32 car = cpu.eax;
    if (car && SDL_getenv("NFS_WALL_TRACE") && car == app->getMemory<x86::reg32>(0x5efa48))
    {
        const auto g = [&](x86::reg32 a) { return double(app->getMemory<float>(a)); };
        SDL_Log("[TOUCH] from %x wall %d corner %.2f %.2f %.2f normal %.2f %.2f %.2f point %.2f %.2f %.2f v %.1f %.1f %.1f", unsigned(app->getMemory<x86::reg32>(cpu.esp)), int(car == s_wallCar),
                g(cpu.edx), g(cpu.edx + 4), g(cpu.edx + 8), g(cpu.ebx), g(cpu.ebx + 4), g(cpu.ebx + 8), g(cpu.ecx), g(cpu.ecx + 4), g(cpu.ecx + 8), g(car + kCarVelocity), g(car + kCarVelocity + 4), g(car + kCarVelocity + 8));
    }
    if (!car || car != s_wallCar)
        return false;
    auto f = [&](x86::reg32 a) { return float(app->getMemory<float>(a)); };
    auto put = [&](x86::reg32 a, float value) { app->getMemory<float>(a) = value; };
    const x86::reg32 corner = cpu.edx, normal = cpu.ebx, point = cpu.ecx;
    const x86::reg32 node = app->getMemory<x86::reg32>(kNodes) + kNodeSize * app->getMemory<x86::reg32>(car + kCarNode);
    float rx = float(std::int8_t(app->getMemory<x86::reg8>(node + kNodeRight))) / 128.0f;
    float rz = float(std::int8_t(app->getMemory<x86::reg8>(node + kNodeRight + 2))) / 128.0f;
    const float rLength = SDL_sqrtf(rx * rx + rz * rz);
    float nx = f(normal), nz = f(normal + 8);
    const float nLength = SDL_sqrtf(nx * nx + nz * nz);
    /* A surface under the car: its body on the road at a dip or out of a jump, the car still
     * noted from a wall's test that found none.  On a slope that normal leans along the road and
     * was made a wall's, across it: a car landing at speed was stopped or spun (2026-12-24). */
    if (SDL_fabsf(f(normal + 4)) > kUnderCar * SDL_sqrtf(nLength * nLength + f(normal + 4) * f(normal + 4)))
    {
        s_wallCar = 0;
        return false;
    }
    // A track whose walls are its driven ground's edges: that line (native_ground.cpp).
    {
        const float at[3] = { f(corner), f(corner + 4), f(corner + 8) };
        float out[2], deep = 0.0f;
        if (groundEdge(app, car, at, out, deep))
        {
            const float push = SDL_clamp(deep, kStepPush * 0.5f, kEdgePush);
            put(normal, out[0]);
            put(normal + 4, 0.0f);
            put(normal + 8, out[1]);
            put(point, at[0] + out[0] * push);
            put(point + 4, at[1]);
            put(point + 8, at[2] + out[1] * push);
            return false;
        }
    }
    if (rLength < 0.5f || nLength < 1e-4f)
        return false;
    rx /= rLength;
    rz /= rLength;
    nx /= nLength;
    nz /= nLength;
    if (SDL_fabsf(nx * rx + nz * rz) >= kAcrossCos)
        return false;   // a wall along the road: the game's (and wallFriction's)
    const float vx = f(car + kCarVelocity), vz = f(car + kCarVelocity + 8);
    const float speed = SDL_sqrtf(vx * vx + vz * vz);
    if (speed < kAlongSpeed || SDL_fabsf(vx * rx + vz * rz) >= kAlongSin * speed)
        return false;   // not going along the road: a wall across it, met head on
    const float refX = float(std::int32_t(x86::reg32(app->getMemory<x86::reg32>(node)))) * kNodeFixed;
    const float refZ = float(std::int32_t(x86::reg32(app->getMemory<x86::reg32>(node + 8)))) * kNodeFixed;
    const float side = (f(corner) - refX) * rx + (f(corner + 8) - refZ) * rz;
    if (SDL_fabsf(side) < kSideBand)
        return false;   // near the road's middle: a wall across it
    const float sign = side > 0.0f ? -1.0f : 1.0f;   // back towards the middle
    if (SDL_getenv("NFS_WALL_TRACE"))
        SDL_Log("[WALL] car %08x: a slice's step at %.1f m off the middle, normal (%.2f, %.2f) made (%.2f, %.2f)",
                unsigned(car), double(side), double(nx), double(nz), double(sign * rx), double(sign * rz));
    put(normal, sign * rx);
    put(normal + 4, 0.0f);
    put(normal + 8, sign * rz);
    // The point on the wall: kStepPush beyond the corner, so that is how far it is set aside.
    put(point, f(corner) + sign * rx * kStepPush);
    put(point + 4, f(corner + 4));
    put(point + 8, f(corner + 8) + sign * rz * kStepPush);
    return false;
}

/* sub_42e9c0 (eax: the car, edx: the normal, one float on the stack): for a
 * wall, the port's (above); anything else is the game's. */
bool wallFriction(win32::WinApplication* app, x86::CPU& cpu)
{
    const x86::reg32 car = cpu.eax;
    if (!car || car != s_wallCar)
        return false;
    s_wallCar = 0;
    const float slide = wallSlideSetting();
    float n[3], up[3];
    for (int k = 0; k < 3; ++k)
    {
        n[k] = app->getMemory<float>(cpu.edx + 4 * k);
        up[k] = app->getMemory<float>(car + kCarMatrix + 12 + 4 * k);
    }
    if (slide <= 0.0f || n[1] != 0.0f || n[0] * up[0] + n[1] * up[1] + n[2] * up[2] > kGameUnder)
        return false;
    const float nLength = SDL_sqrtf(n[0] * n[0] + n[2] * n[2]);
    if (nLength < 1e-4f)
        return false;
    const float nx = n[0] / nLength, nz = n[2] / nLength;   // level, out of the wall
    const float strength = slide / kSlideDefault;

    // The velocity: along the wall as before the hit, a slight push off it.
    const float* before = s_wallBefore;
    const float into = -(before[0] * nx + before[2] * nz);
    float tx = before[0] + into * nx, tz = before[2] + into * nz;   // along the wall
    /* A glancing hit -- a slide meeting the next straight piece of a curve's
     * wall -- keeps the whole level speed, turned along the wall. */
    const float level = SDL_sqrtf(before[0] * before[0] + before[2] * before[2]);
    const float along = SDL_sqrtf(tx * tx + tz * tz);
    const float angle = level > 1e-3f ? SDL_asinf(SDL_clamp(into / level, -1.0f, 1.0f)) : 0.0f;
    if (into > 0.0f && along > 1e-3f)
    {
        const float t = SDL_clamp((angle - kKeepAngle) / (kLoseAngle - kKeepAngle), 0.0f, 1.0f);
        const float lose = t * t * (3.0f - 2.0f * t);
        const float speed = level + (along - level) * lose;
        tx *= speed / along;
        tz *= speed / along;
    }
    tx *= kScrape;
    tz *= kScrape;
    float v[3];
    for (int k = 0; k < 3; ++k)
        v[k] = app->getMemory<float>(car + kCarVelocity + 4 * k);
    // Into the wall: pushed off slightly.  Already leaving it: as it was.
    const float away = into > 0.0f ? SDL_min(into, kPush) * strength : -into;
    v[0] = tx + away * nx;
    v[2] = tz + away * nz;

    // The spin as before the hit: the way the car faces, kept.
    float w[3], own[3];
    for (int k = 0; k < 3; ++k)
    {
        w[k] = s_spinBefore[k];
        own[k] = s_ownSpinBefore[k];
    }
    if (SDL_getenv("NFS_WALL_TRACE"))
        SDL_Log("[WALL] car %08x at %.1f m/s, %.0f degrees into the wall (%.1f m/s), off it at %.2f, along it %.1f",
                unsigned(car), double(level), double(angle * 57.2958f), double(into), double(away),
                double(SDL_sqrtf(tx * tx + tz * tz)));
    for (int k = 0; k < 3; ++k)
    {
        app->getMemory<float>(car + kCarVelocity + 4 * k) = v[k];
        app->getMemory<float>(car + kCarSpin + 4 * k) = w[k];
        app->getMemory<float>(car + kCarOwnSpin + 4 * k) = own[k];
    }
    cpu.esp += 4 + 4;   // ret 4: the return address and the hit's speed
    return true;
}

bool skidPedals(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car);   // native_skids.cpp

bool collisionEffects(win32::WinApplication* app, x86::CPU& cpu)
{
    if (!crashHit(app, cpu, cpu.eax))
        return true;  // the game stopped in the port's crash sound
    if (!lakeStep(app, cpu, cpu.eax))
        return true;  // the game stopped putting a car out of a lake
    if (!skidPedals(app, cpu, cpu.eax))
        return true;  // the game stopped laying the port's tyre mark
    const float sparks = sparkSetting();
    {
        // The burst's size, once: kind 3's count as the game has it, times NFS_SPARKS.
        static x86::reg32 original = 0;
        const x86::reg32 count = app->getMemory<x86::reg32>(kSparkCount);
        if (!original && count > 0 && count < 1000)
            original = count;
        if (original)
        {
            const x86::reg32 wanted = x86::reg32(SDL_max(1.0f, float(original) * SDL_max(sparks, 1.0f)) + 0.5f);
            if (count != wanted)
                app->getMemory<x86::reg32>(kSparkCount) = wanted;
        }
    }
    if (sparks <= 0.0f)
        return false;
    const x86::reg32 car = cpu.eax;
    auto word = [&](x86::reg32 a) { return x86::reg32(app->getMemory<x86::reg32>(a)); };
    auto value = [&](x86::reg32 a) { return app->getMemory<float>(a); };
    const x86::reg32 touching = word(car + 0x170);
    if ((touching & 0xefff0000u) != 0x40000u)
        return false;
    const x86::reg32 material = touching & 0xff;
    if (material >= 8)
        return false;
    const x86::reg32 particles = word(kMaterialParticles + material * 4);
    if (particles != 3 && particles != 2)
        return false;
    const float hit = value(car + 0x168);
    const float speed = value(car + 0xb8);
    const float slide = value(car + 0x15c);
    if (!(hit > 0.0f))
        return false;
    float strength = 0.0f;
    if (hit > 5.0f)
        strength = SDL_min(hit * 2.0f, 20.0f);                       // a hit
    if (slide < 3.0f && speed >= 6.0f && (speed < 22.0f || particles != 3))
        strength = SDL_max(strength, speed * 0.5f);                  // scraping along it
    if (strength <= 0.0f)
        return false;
    /* The burst flies off with the car's velocity ([+0xa4], spread by up to
     * 3 m/s): into the wall, behind it, out of sight.  So for the port's own
     * bursts the car's velocity is bounced off the wall first -- the wall's
     * normal level, from the car's centre ([+0x98]) to where it touches --
     * and handed back after: what was going into the wall comes off it at
     * half the speed, what ran along it runs on, and a little up. */
    float velocity[3];
    for (int k = 0; k < 3; ++k)
        velocity[k] = value(car + 0xa4 + 4 * k);
    float normal[3] = { value(car + 0x178) - value(car + 0x98), 0.0f, value(car + 0x180) - value(car + 0xa0) };
    const float length = SDL_sqrtf(normal[0] * normal[0] + normal[2] * normal[2]);
    float bounced[3] = { velocity[0], velocity[1] + 2.0f, velocity[2] };
    if (length > 1e-3f)
    {
        normal[0] /= length;
        normal[2] /= length;
        const float into = velocity[0] * normal[0] + velocity[2] * normal[2];
        if (into > 0.0f)
        {
            bounced[0] -= 1.5f * into * normal[0];
            bounced[2] -= 1.5f * into * normal[2];
        }
    }
    for (int k = 0; k < 3; ++k)
        app->getMemory<float>(car + 0xa4 + 4 * k) = bounced[k];
    const x86::reg32 saved = cpu.eax;
    cpu.eax = car;
    const bool ran = guest::call(app, cpu, kSparkBurst,
                                 { word(car + 0x178), word(car + 0x17c), word(car + 0x180), asBits(strength) });
    for (int k = 0; k < 3; ++k)
        app->getMemory<float>(car + 0xa4 + 4 * k) = velocity[k];
    if (!ran)
        return true;  // the game stopped
    cpu.eax = saved;
    return false;
}

/* Speed you can feel, 1: the chase camera drawn back a little under the
 * throttle (NFS_CAMERA_PULL, how far: 1.2 m by default, 0 or off for none).
 *
 * sub_422850 turns a camera -- its place at eax, its axes at eax+0xc, a row
 * each: right, up and the way it looks -- into the view's matrix; before it
 * does, for the first player's main view ([view] 0, [view+4] 0, view at
 * eax-8) when the camera is a chase camera -- 3 to 15 m from the car it
 * follows ([0x5efa48], +0x98) and looking towards it -- its place is moved
 * back along the way it looks, and up a quarter of that.  How far eases
 * towards the throttle's share of NFS_CAMERA_PULL (the first player's
 * throttle byte, 0x79c339, 0 to 255), out over about a second and in over
 * half of one, by the race's own clock ([0x7d3684], 64 a second), so a
 * replay or a pause holds it still.  Everything drawn after is drawn from
 * there: the matrix, the culling and the copy of the view the game keeps. */
float pullSetting()
{
    static const float setting = [] {
        const char* value = SDL_getenv("NFS_CAMERA_PULL");
        if (value && SDL_strcmp(value, "off") == 0)
            return 0.0f;
        if (value && SDL_strcmp(value, "on") == 0)
            return 1.2f;
        const float parsed = value && *value ? float(SDL_atof(value)) : 1.2f;
        return parsed >= 0.0f && parsed <= 6.0f ? parsed : 1.2f;
    }();
    return setting;
}

void crashShake(win32::WinApplication* app, float place[3], const float right[3], const float up[3]);   // native_crash.cpp

bool raceIsRunning();   // nfs3hp_main.cpp

/* Speed you can feel, 3: the view widens at speed (NFS_SPEED_FOV, how much:
 * 1 by default, 0 or off for none, up to 3).
 *
 * From 150 km/h to 300 the first player's chase view opens up to a tenth wider
 * in the tangent of its angle -- about three degrees either side of a
 * 45-degree half angle -- times the switch, eased in over about 0.6 s and out
 * over 0.8 s by the race's clock, so a pause or a replay's stop holds it.
 * cameraToView works out how much (s_speedFov, a factor on the tangents);
 * projectionSet puts it into the float projection (sub_4bf260) as it is made
 * for that view, by both of its angles, so the picture keeps its proportions.
 * The in-car and bumper views ease back to none; the replay's television
 * cameras take the zoomed projection (no angle) and are never touched. */
float speedFovSetting()
{
    static const float setting = [] {
        const char* value = SDL_getenv("NFS_SPEED_FOV");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(value));
        return parsed >= 0.0f && parsed <= 3.0f ? parsed : 1.0f;
    }();
    return setting;
}

namespace
{
constexpr float kSpeedFovFrom = 150.0f / 3.6f;   // m/s: none below
constexpr float kSpeedFovFull = 300.0f / 3.6f;   // m/s: the whole of it from here
constexpr float kSpeedFovMost = 0.10f;           // the tangents' share added at full speed, NFS_SPEED_FOV 1
float s_speedFov = 1.0f;                         // the factor on the tangents now
}

/* The share of the speed-widened view, 0 to 1: 150 km/h to 300, smoothstepped. */
static float speedFovShare(float speed)
{
    const float t = SDL_clamp((speed - kSpeedFovFrom) / (kSpeedFovFull - kSpeedFovFrom), 0.0f, 1.0f);
    return t * t * (3.0f - 2.0f * t);
}

/* sub_4bf260, the float projection made from a view's rectangle and its two
 * half angles in degrees (on the stack, after the return address: +4 and +8
 * the origin, +0xc and +0x10 the view's width and height, +0x14 and +0x18 the
 * horizontal and vertical half angles, +0x1c a flip).  For the race's main
 * view -- one player on the screen, a view nearly as wide as it, angles not
 * zero -- each angle becomes the one whose tangent is s_speedFov times its own. */
bool projectionSet(win32::WinApplication* app, x86::CPU& cpu)
{
    /* And the nitro's pull-back on top of the speed's widening (nitroPull,
     * native_nitro.cpp): kicked out as the bottle lights, held a little wide
     * while it burns, back to none after. */
    const float fov = s_speedFov * nfs3hp::nitroPull();
    if (fov <= 1.0001f || !raceIsRunning() || app->getMemory<x86::reg32>(0x6fd3b0) == 1)
        return false;
    const x86::reg32 args = cpu.esp;
    const float width = app->getMemory<float>(args + 0xc);
    const float screen = float(app->getMemory<x86::reg32>(0x7cdae0));
    if (!(width >= 0.75f * screen))
        return false;   // the mirror, or a view of its own
    for (const x86::reg32 at : { args + 0x14, args + 0x18 })
    {
        const float angle = app->getMemory<float>(at);
        if (!(angle > 1.0f && angle < 80.0f))
            return false;
    }
    for (const x86::reg32 at : { args + 0x14, args + 0x18 })
    {
        const float angle = app->getMemory<float>(at);
        const double wide = SDL_atan(SDL_tan(double(angle) * SDL_PI_D / 180.0) * double(fov)) * 180.0 / SDL_PI_D;
        app->getMemory<float>(at) = float(SDL_min(wide, 85.0));
    }
    return false;
}

/* Speed you can feel, 4 and 5: the camera's rumble -- at speed
 * (NFS_SPEED_SHAKE, off by default -- 2026-12-10, Leo: the road read as
 * shaking with it; on or 1 for its size, up to 5) and
 * while the bottle of nitro burns (NFS_NITRO_SHAKE, 1.5: against the shared
 * measure, kBump, below; 0 or off for none, up to 5; NFS_NITRO_SHAKE_RATE, 9 a
 * second, from 1 to 30).
 *
 * Both are one steady up and down, one sine a turn at the nitro's rate -- the
 * body's vibration through the camera, not now-and-then bumps: those moved the
 * camera centimetres at a time and read as the whole road jumping
 * (2026-12-04), and the speed's own two sines at 8 and 12 a second, unrelated,
 * still beat into the road shifting back and forth (2026-12-10).  The nitro's
 * is kNitroBoost times what it was; the speed's is kSpeedShare of the nitro's
 * as it was, easing in over kEaseIn above 150 km/h.  Both grow by half again
 * from 150 to 300 km/h (shakeHeight).  They share the one sine, so the larger
 * of the two shows, not their sum.  The first player's own views only (the
 * chase and the in-car), by the race's clock, so a pause or a replay's stop
 * holds it; the camera is moved along its own up. */
namespace speedshake
{
constexpr float kFrom = 150.0f / 3.6f;    // m/s: no rumble at speed below
constexpr float kFull = 300.0f / 3.6f;    // m/s: half again as big from here
constexpr float kSize = 0.012f;           // m: the shared measure (shakeHeight)
constexpr float kBump = 2.5f;             // the measure's size the nitro's is against
constexpr float kEaseIn = 30.0f / 3.6f;   // m/s over kFrom for the speed's to come in fully
constexpr float kSpeedShare = 0.5f;       // the speed's, of the nitro's as it was, NFS_SPEED_SHAKE 1
}  // namespace speedshake

namespace nitrorumble
{
constexpr float kSize = 1.5f;             // times kBump's size, NFS_NITRO_SHAKE
constexpr float kNitroBoost = 1.15f;      // and this much more (2026-12-10)
constexpr float kRate = 9.0f;             // a second, NFS_NITRO_SHAKE_RATE: the speed's too
}  // namespace nitrorumble

static float shakeSetting(const char* name, float otherwise, float least, float most)
{
    const char* value = SDL_getenv(name);
    if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
        return otherwise;
    if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
        return 0.0f;
    const float parsed = float(SDL_atof(value));
    return parsed >= least && parsed <= most ? parsed : otherwise;
}

/* How big a bump is at this car's speed, m: `size` times kSize, and half again
 * from kFrom to kFull. */
static float shakeHeight(win32::WinApplication* app, x86::reg32 car, float size)
{
    const float speed = SDL_fabsf(app->getMemory<float>(car + 0xb8));
    const float share = speed == speed
                            ? SDL_clamp((speed - speedshake::kFrom) / (speedshake::kFull - speedshake::kFrom), 0.0f, 1.0f)
                            : 0.0f;
    return size * speedshake::kSize * (1.0f + share);
}

/* The nitro's rumble's size before kNitroBoost, m: what the speed's is half of. */
static float nitroSize(win32::WinApplication* app, x86::reg32 car)
{
    static const float share = shakeSetting("NFS_NITRO_SHAKE", nitrorumble::kSize, 0.0f, 5.0f);
    return shakeHeight(app, car, speedshake::kBump) * share;
}

/* The speed's rumble's size this frame, m (0 below kFrom). */
static float speedShakeSize(win32::WinApplication* app, x86::reg32 car)
{
    static const float size = [] {
        constexpr float kOff = 0.0f, kOn = 1.0f;   // unset: none; "on": its full size
        const char* text = SDL_getenv("NFS_SPEED_SHAKE");
        if (!text || !*text)
            return kOff;
        return shakeSetting("NFS_SPEED_SHAKE", kOn, 0.0f, 5.0f);
    }();
    const float speed = SDL_fabsf(app->getMemory<float>(car + 0xb8));
    if (size <= 0.0f || !(speed > speedshake::kFrom))
        return 0.0f;
    const float ease = SDL_clamp((speed - speedshake::kFrom) / speedshake::kEaseIn, 0.0f, 1.0f);
    return nitroSize(app, car) * speedshake::kSpeedShare * size * ease * ease * (3.0f - 2.0f * ease);
}

/* The bottle's rumble's size this frame, m: 0 when it is not burning. */
static float nitroRumbleSize(win32::WinApplication* app, x86::reg32 car)
{
    const float burning = nitroBurning();
    if (burning <= 0.001f)
        return 0.0f;
    return nitroSize(app, car) * nitrorumble::kNitroBoost * burning;
}

/* How far the camera is moved up (down when less than 0) this frame: the
 * larger of the two rumbles, on the one sine. */
static float cameraRumble(win32::WinApplication* app, x86::reg32 car, x86::sreg32 tick, float& nitroPart)
{
    static const float rate = shakeSetting("NFS_NITRO_SHAKE_RATE", nitrorumble::kRate, 1.0f, 30.0f);
    nitroPart = 0.0f;
    if (rate <= 0.0f || tick < 0)
        return 0.0f;
    const float nitro = nitroRumbleSize(app, car);
    const float height = SDL_max(nitro, speedShakeSize(app, car));
    const float wave = SDL_sinf(float(tick) / 64.0f * rate * 2.0f * SDL_PI_F);
    nitroPart = nitro * wave;
    return height * wave;
}

/* Port: the world drawn where it is now, not where the last tick left it
 * (NFS_SMOOTH_MOTION, off by default -- 2026-12-10, Leo: the frames came out
 * smoother as the game has them; 1 or on to try it).
 *
 * The race moves in ticks, 64 a second ([0x7d3684]), and a frame shows the
 * state of the last tick it caught up to.  The frames do not come in whole
 * ticks: at 30 to 45 ms a frame, one shows 2 ticks of motion and the next 3,
 * now and then 1 or 4 -- 50% more or less ground covered from one frame to the
 * next at the same speed.  At 300 km/h a tick is 1.3 m, so the road lurched on
 * and held back by a metre or so several times a second: the road shifting back
 * and forth, and the motion blur, made of each frame's own motion, pulsing with
 * it (2026-12-10; the fence of NFS_FRAMES_IN_FLIGHT evened out the frames'
 * lengths, but not the whole ticks in them).
 *
 * So each frame is drawn as of the moment it is drawn.  A steady clock is kept
 * against the real time: its offset (s_lagBase) is the least lag of the race's
 * clock behind the real time seen lately -- the moment just after a tick --
 * creeping up by kBaseRise a second so a slower timer is followed.  How far the
 * frame is past its last tick is the lag now over that, at most kMostAhead.  As
 * the frame's drawing begins (the first camera put into a view, cameraToView),
 * every race car's centre (+0x98), the place its body is drawn at (+0x910) and
 * its four wheels' contacts (the suspension records' +4, 16.16) are moved along its velocity (+0xa4) by that
 * much, and the player's chase camera with its car; at the swap (onSwap,
 * smoothFrameDone) the same amounts are taken off again, before the race's
 * next tick can read them.  The physics, the AI and the collisions never see
 * them.  The cars' turning is not carried forward, only their travel.
 *
 * The first try moved +0x98 alone (2026-12-10): the cars were drawn from
 * +0x910, where they had been, and the cameras carried on ahead of them -- the
 * camera pulled in and out several times a second.
 *
 * NFS_SMOOTH_TRACE logs, once a frame, the ticks the frame moved, how far past
 * its tick it was drawn and the player's car moved by that. */
namespace smooth
{
constexpr x86::reg32 kClock = 0x7d3684;            // the race's ticks, 64 a second
constexpr x86::reg32 kCars = 0x5e1120, kCarSize = 0x9ac, kSlots = 16;
constexpr x86::reg32 kRecords = 0x6fd52c, kRecordSize = 0x6c, kRecord = 0x220;
constexpr x86::reg32 kPosition = 0x98, kVelocity = 0xa4;
/* Where the car is drawn: its centre carried to its body's own (sub_401b50, each
 * tick), which the drawing of its body, its lights and its shadow reads
 * (sub_4b9bc0, carLightsNative), not +0x98. */
constexpr x86::reg32 kDrawPosition = 0x910;
constexpr x86::reg32 kWheels = 0x300, kWheelSize = 0x78, kContact = 4;   // 16.16 fixed
constexpr x86::reg32 kSplit = 0x6fd3b0;            // 1: the frame's views are not the one player's (as the particles take it)
constexpr double kTick = 1.0 / 64.0;               // s
constexpr double kMostAhead = 1.5 * kTick;         // s past the last tick a frame is drawn as of, at most
constexpr double kBaseRise = 0.002;                // s a second the least lag creeps up by
constexpr double kStall = 0.1;                     // s with the clock standing: a pause, nothing carried forward
constexpr float kMostSpeed = 150.0f;               // m/s: past it a velocity is a reset, not motion
constexpr int kCameras = 4;
}  // namespace smooth

namespace
{
bool smoothSetting()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_SMOOTH_MOTION");
        return text && *text && SDL_strcmp(text, "0") != 0 && SDL_strcasecmp(text, "off") != 0;
    }();
    return on;
}

struct SmoothCar
{
    float moved[3];
    x86::sreg32 wheel[3];
};
struct SmoothCamera
{
    x86::reg32 address;
    float moved[3];
};
bool s_smoothApplied = false;                       // this frame's travel is in the cars' records
SmoothCar s_smoothCars[smooth::kSlots];
bool s_smoothMoved[smooth::kSlots];
SmoothCamera s_smoothCameras[smooth::kCameras];
int s_smoothCameraCount = 0;
double s_smoothAhead = 0.0;                         // s this frame is drawn past its tick
double s_lagBase = -1.0;                            // s: the least lag of the clock behind real time, lately
double s_lagSeen = 0.0;                             // the real time it was last worked out at
x86::sreg32 s_smoothClock = -1;
double s_clockMovedAt = 0.0;

bool smoothInRace(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 record = app->getMemory<x86::reg32>(car + smooth::kRecord);
    return record >= smooth::kRecords && record < smooth::kRecords + smooth::kSlots * smooth::kRecordSize
           && (record - smooth::kRecords) % smooth::kRecordSize == 0;
}

/* How far past its last tick the frame drawn now is, s (0 when paused). */
double smoothAhead(win32::WinApplication* app)
{
    const double now = double(SDL_GetTicksNS()) * 1e-9;
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(smooth::kClock));
    if (clock != s_smoothClock)
    {
        if (clock < s_smoothClock || s_smoothClock < 0 || now - s_clockMovedAt > smooth::kStall)
            s_lagBase = -1.0;   // a new race, or out of a pause: the clock's place against real time afresh
        s_smoothClock = clock;
        s_clockMovedAt = now;
    }
    else if (now - s_clockMovedAt > smooth::kStall)
        return 0.0;   // the clock stands: paused, or in a menu
    const double lag = now - double(clock) * smooth::kTick;
    if (s_lagBase < 0.0)
        s_lagBase = lag;
    else
    {
        s_lagBase += smooth::kBaseRise * SDL_max(0.0, now - s_lagSeen);
        s_lagBase = SDL_min(s_lagBase, lag);
    }
    s_lagSeen = now;
    return SDL_clamp(lag - s_lagBase, 0.0, smooth::kMostAhead);
}

/* As the frame's drawing begins: each race car carried forward along its
 * velocity by how far past its tick the frame is. */
void smoothFrameBegin(win32::WinApplication* app)
{
    if (s_smoothApplied || !smoothSetting() || !raceIsRunning() || app->getMemory<x86::reg32>(smooth::kSplit) == 1)
        return;
    s_smoothAhead = smoothAhead(app);
    s_smoothApplied = true;
    s_smoothCameraCount = 0;
    const float ahead = float(s_smoothAhead);
    for (x86::reg32 k = 0; k < smooth::kSlots; ++k)
    {
        const x86::reg32 car = smooth::kCars + k * smooth::kCarSize;
        s_smoothMoved[k] = false;
        if (ahead <= 0.0f || !smoothInRace(app, car))
            continue;
        float v[3];
        bool sane = true;
        for (int i = 0; i < 3; ++i)
        {
            v[i] = app->getMemory<float>(car + smooth::kVelocity + 4 * x86::reg32(i));
            sane = sane && v[i] == v[i] && SDL_fabsf(v[i]) < smooth::kMostSpeed;
        }
        if (!sane)
            continue;
        SmoothCar& s = s_smoothCars[k];
        for (int i = 0; i < 3; ++i)
        {
            s.moved[i] = v[i] * ahead;
            s.wheel[i] = x86::sreg32(s.moved[i] * 65536.0f);
            app->getMemory<float>(car + smooth::kPosition + 4 * x86::reg32(i)) += s.moved[i];
            app->getMemory<float>(car + smooth::kDrawPosition + 4 * x86::reg32(i)) += s.moved[i];
            for (x86::reg32 w = 0; w < 4; ++w)
            {
                app->getMemory<x86::sreg32>(car + smooth::kWheels + w * smooth::kWheelSize + smooth::kContact
                                            + 4 * x86::reg32(i)) += s.wheel[i];
            }
        }
        s_smoothMoved[k] = true;
    }
}

/* The player's car's travel this frame (0 when it was not carried). */
void smoothCarMoved(x86::reg32 car, float moved[3])
{
    moved[0] = moved[1] = moved[2] = 0.0f;
    if (!s_smoothApplied || car < smooth::kCars || (car - smooth::kCars) % smooth::kCarSize)
        return;
    const x86::reg32 k = (car - smooth::kCars) / smooth::kCarSize;
    if (k >= smooth::kSlots || !s_smoothMoved[k])
        return;
    for (int i = 0; i < 3; ++i)
        moved[i] = s_smoothCars[k].moved[i];
}

/* A camera put where it stood carried forward with its car, until the swap. */
void smoothCamera(win32::WinApplication* app, x86::reg32 camera, const float moved[3])
{
    if (s_smoothCameraCount >= smooth::kCameras || (moved[0] == 0.0f && moved[1] == 0.0f && moved[2] == 0.0f))
        return;
    for (int c = 0; c < s_smoothCameraCount; ++c)
        if (s_smoothCameras[c].address == camera)
            return;   // carried already this frame
    SmoothCamera& c = s_smoothCameras[s_smoothCameraCount++];
    c.address = camera;
    for (int i = 0; i < 3; ++i)
    {
        c.moved[i] = moved[i];
        app->getMemory<float>(camera + 4 * x86::reg32(i)) += moved[i];
    }
}
}  // namespace

/* At the swap: what smoothFrameBegin moved, moved back, before the race's next
 * tick (nfs3hp_main.cpp's onSwap). */
void smoothFrameDone(win32::WinApplication* app)
{
    if (!s_smoothApplied)
        return;
    s_smoothApplied = false;
    static const bool s_traced = SDL_getenv("NFS_SMOOTH_TRACE") != nullptr;
    if (s_traced)
    {
        static x86::sreg32 s_tracedClock = -1;
        const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(smooth::kClock));
        const float* m = s_smoothMoved[0] ? s_smoothCars[0].moved : nullptr;
        SDL_Log("[SMOOTH] t %d +%d ticks: drawn %.1f ms past its tick, the player's car carried %.2f m", int(clock),
                s_tracedClock < 0 ? 0 : int(clock - s_tracedClock), s_smoothAhead * 1000.0,
                m ? double(SDL_sqrtf(m[0] * m[0] + m[1] * m[1] + m[2] * m[2])) : 0.0);
        s_tracedClock = clock;
    }
    for (x86::reg32 k = 0; k < smooth::kSlots; ++k)
    {
        if (!s_smoothMoved[k])
            continue;
        s_smoothMoved[k] = false;
        const x86::reg32 car = smooth::kCars + k * smooth::kCarSize;
        const SmoothCar& s = s_smoothCars[k];
        for (int i = 0; i < 3; ++i)
        {
            app->getMemory<float>(car + smooth::kPosition + 4 * x86::reg32(i)) -= s.moved[i];
            app->getMemory<float>(car + smooth::kDrawPosition + 4 * x86::reg32(i)) -= s.moved[i];
            for (x86::reg32 w = 0; w < 4; ++w)
            {
                app->getMemory<x86::sreg32>(car + smooth::kWheels + w * smooth::kWheelSize + smooth::kContact
                                            + 4 * x86::reg32(i)) -= s.wheel[i];
            }
        }
    }
    for (int c = 0; c < s_smoothCameraCount; ++c)
        for (int i = 0; i < 3; ++i)
            app->getMemory<float>(s_smoothCameras[c].address + 4 * x86::reg32(i)) -= s_smoothCameras[c].moved[i];
    s_smoothCameraCount = 0;
}

void lakeCamera(win32::WinApplication* app, x86::reg32 camera);   // native_ground.cpp
void pitCamera(win32::WinApplication* app, x86::reg32 camera, x86::reg32 car, const float moved[3]);   // native_ground.cpp

bool cameraToView(win32::WinApplication* app, x86::CPU& cpu)
{
    lakeCamera(app, cpu.eax);   // over the water, when the car goes into it
    const float most = pullSetting();
    const x86::reg32 camera = cpu.eax;
    const x86::reg32 view = camera - 8;
    auto word = [&](x86::reg32 a) { return x86::reg32(app->getMemory<x86::reg32>(a)); };
    auto value = [&](x86::reg32 a) { return app->getMemory<float>(a); };
    // The frame's cars carried to the moment it is drawn, as its first view is set (NFS_SMOOTH_MOTION).
    smoothFrameBegin(app);
    if (word(view) != 0 || word(view + 4) != 0 || app->getMemory<x86::reg32>(0x6fd3b0) == 1)
    {
        /* Another of the player's views -- the rear-view mirror, at the car --
         * carried with the car too; a camera standing off (a replay's) not. */
        const x86::reg32 player = word(0x5efa48);
        if (player && app->getMemory<x86::reg32>(0x6fd3b0) != 1)
        {
            float moved[3], d2 = 0.0f;
            smoothCarMoved(player, moved);
            for (int k = 0; k < 3; ++k)
            {
                const float d = value(camera + 4 * k) - value(player + 0x98 + 4 * k);
                d2 += d * d;
            }
            if (d2 < 15.0f * 15.0f)
                smoothCamera(app, camera, moved);
        }
        return false;
    }
    const x86::reg32 car = word(0x5efa48);
    if (!car)
        return false;
    {
        float moved[3];
        smoothCarMoved(car, moved);
        pitCamera(app, camera, car, moved);   // over a jump's canyon
    }
    /* NFS_VIEW_FROM="x y z tx ty tz": the main view from that place towards the other, for a
     * picture of the track (tools/make_loading_screen.py). */
    static const char* from = SDL_getenv("NFS_VIEW_FROM");
    float eye[3], to[3];
    if (from && SDL_sscanf(from, "%f %f %f %f %f %f", eye, eye + 1, eye + 2, to, to + 1, to + 2) == 6)
    {
        float look[3] = { to[0] - eye[0], to[1] - eye[1], to[2] - eye[2] };
        const float length = SDL_max(SDL_sqrtf(look[0] * look[0] + look[1] * look[1] + look[2] * look[2]), 0.1f);
        for (float& v : look)
            v /= length;
        const float flat = SDL_max(SDL_sqrtf(look[0] * look[0] + look[2] * look[2]), 1e-3f);
        const float right[3] = { look[2] / flat, 0.0f, -look[0] / flat };
        const float up[3] = { look[1] * right[2] - look[2] * right[1], look[2] * right[0] - look[0] * right[2],
                              look[0] * right[1] - look[1] * right[0] };
        for (x86::reg32 k = 0; k < 3; ++k)
        {
            app->getMemory<float>(camera + 4 * k) = eye[k];
            app->getMemory<float>(camera + 0xc + 4 * k) = right[k];
            app->getMemory<float>(camera + 0x18 + 4 * k) = up[k];
            app->getMemory<float>(camera + 0x24 + 4 * k) = look[k];
        }
        static const bool put = SDL_getenv("NFS_GROUND_TEST") != nullptr;   // which puts the player's car near: it has to run
        for (x86::reg32 k = 0; !put && k < smooth::kSlots; ++k)     // and no cars on it (carDetailNative)
            app->getMemory<x86::reg8>(smooth::kCars + k * smooth::kCarSize + 0x89) = 0;
        return false;
    }
    static float s_pull = 0.0f;
    static x86::sreg32 s_tick = 0;
    const x86::sreg32 tick = x86::sreg32(word(0x7d3684));
    const x86::sreg32 passed = tick - s_tick;
    s_tick = tick;
    if (passed < 0 || passed > 64)
    {
        s_pull = 0.0f;  // a new race, or a long stop
        s_speedFov = 1.0f;
    }
    else if (passed > 0)
    {
        const float throttle = float(app->getMemory<x86::reg8>(0x79c339)) / 255.0f;
        const float wanted = most * throttle;
        const float seconds = wanted > s_pull ? 0.35f : 0.2f;  // time constants: out ~1 s, in ~0.6 s
        const float step = 1.0f - SDL_expf(-float(passed) / (64.0f * seconds));
        s_pull += (wanted - s_pull) * step;
    }
    float place[3], right[3], forward[3], up[3], toCar[3];
    for (int k = 0; k < 3; ++k)
    {
        place[k] = value(camera + 4 * k);
        right[k] = value(camera + 0xc + 4 * k);
        up[k] = value(camera + 0xc + 0xc + 4 * k);
        forward[k] = value(camera + 0xc + 0x18 + 4 * k);
        toCar[k] = value(car + 0x98 + 4 * k) - place[k];
    }
    const float distance = SDL_sqrtf(toCar[0] * toCar[0] + toCar[1] * toCar[1] + toCar[2] * toCar[2]);
    const float ahead = toCar[0] * forward[0] + toCar[1] * forward[1] + toCar[2] * forward[2];
    if (distance > 15.0f || (distance >= 3.0f && ahead < 0.7f * distance))
        return false;  // a television camera of the replay
    const bool chase = distance >= 3.0f;   // not in the car or on its bumper
    /* NFS_CAMERA_TRACE: each frame, the race's ticks it moved, the real time
     * since the last, and where the camera stands from the car -- how far
     * behind it along the way it looks, and up -- before the port moves it:
     * the road shifting back and forth shows here as that distance swinging
     * with the ticks a frame covers. */
    {
        static const bool traced = SDL_getenv("NFS_CAMERA_TRACE") != nullptr;
        if (traced)
        {
            static Uint64 s_lastNs = 0;
            const Uint64 nowNs = SDL_GetTicksNS();
            const float carSpeed = SDL_fabsf(value(car + 0xb8));
            float carUp = 0.0f;
            for (int k = 0; k < 3; ++k)
                carUp += toCar[k] * up[k];
            SDL_Log("[CAMERA] t %d +%d ticks, %.1f ms: %.2f m behind the car, %.2f m over it, %.0f km/h, pull %.2f",
                    int(tick), int(passed), s_lastNs ? double(nowNs - s_lastNs) / 1e6 : 0.0, double(ahead),
                    double(-carUp), double(carSpeed * 3.6f), double(s_pull));
            s_lastNs = nowNs;
        }
    }
    if (passed > 0 && passed <= 64)
    {
        const float speed = SDL_fabsf(value(car + 0xb8));
        const float share = chase && speed == speed ? speedFovShare(speed) : 0.0f;
        const float wanted = 1.0f + kSpeedFovMost * speedFovSetting() * share;
        const float seconds = wanted > s_speedFov ? 0.2f : 0.27f;   // in ~0.6 s, out ~0.8 s
        s_speedFov += (wanted - s_speedFov) * (1.0f - SDL_expf(-float(passed) / (64.0f * seconds)));
    }
    if (chase && s_pull >= 0.001f)
        for (int k = 0; k < 3; ++k)
            place[k] = place[k] - forward[k] * s_pull + up[k] * s_pull * 0.25f;
    // A crash's shake, in any of the player's own views (native_crash.cpp).
    crashShake(app, place, right, up);
    // The rumble at speed and the bottle of nitro's, on one sine (cameraRumble).
    float rumble = 0.0f;
    const float bump = passed >= 0 && passed <= 64 ? cameraRumble(app, car, tick, rumble) : 0.0f;
    /* NFS_NITRO_SHAKE_TRACE: how far the rumble has swung each second, and at
     * what speed -- what to tune the two switches by. */
    if (SDL_getenv("NFS_NITRO_SHAKE_TRACE"))
    {
        static float s_least = 0.0f, s_most = 0.0f;
        static x86::sreg32 s_said = -1000;
        s_least = SDL_min(s_least, rumble);
        s_most = SDL_max(s_most, rumble);
        if (tick - s_said >= 64 || tick < s_said)
        {
            s_said = tick;
            if (s_most > 0.0f || s_least < 0.0f)
                SDL_Log("[NITRO] the rumble %.1f to %.1f cm at %.0f m/s", double(s_least * 100.0f),
                        double(s_most * 100.0f), double(SDL_fabsf(app->getMemory<float>(car + 0xb8))));
            s_least = s_most = 0.0f;
        }
    }
    for (int k = 0; k < 3; ++k)
        place[k] += up[k] * bump;
    for (int k = 0; k < 3; ++k)
        app->getMemory<float>(camera + 4 * k) = place[k];
    // With its car, to the moment the frame is drawn (smoothFrameBegin); taken off at the swap.
    {
        float moved[3];
        smoothCarMoved(car, moved);
        smoothCamera(app, camera, moved);
    }
    return false;
}

// native_particles.cpp: dust and sparks of the port's own.
bool particleTakeOver(win32::WinApplication* app, x86::CPU& cpu);

/* sub_4ca850, a particle made: the kinds the port draws itself are handed to
 * native_particles.cpp (particleTakeOver), the rest made as the game makes them. */
bool particleSpawn(win32::WinApplication* app, x86::CPU& cpu)
{
    return particleTakeOver(app, cpu);
}

}  // namespace nfs3hp
