#include <nfs3hp.h>
#include "native_track_imports.h"
#include <lib/forcefeedback.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

/* Port: the world's own animated objects (NFS_WORLD_OBJECTS, on; 0 or off: none).
 *
 * assets/objects/placements.txt places them, a line each:
 *
 *     <track> <node> <across> <along> <up> <yaw> <scale> <name> [<phase>]
 *
 * the game's track number ([0x6fd4ac]: 0 Hometown), a node of its road (the
 * nodes at [0x5dd948], 0x24 bytes each: the middle as three 16.16 at +0, the
 * road's right as signed bytes at +0x18), metres to the road's right of it,
 * along the road and up, degrees its nose is turned from the road's right
 * (towards the road's way on: 90 faces along the road), its size (1 as
 * made), its model's name in assets/objects/objects.txt (the renderer's,
 * src/lib/thrashmodels.cpp), and where in its animation's cycle it starts (0
 * to 1; left out, drawn at random from where it stands, the same every race:
 * a herd is not in step).  Each view of a race (from native_render.cpp's
 * view pass) they go to the renderer with the race's seconds (its clock, 64
 * ticks a second), which runs their animation: standing with the race, and
 * from its start.
 *
 * Breakable props ("haystack"): checked once per race tick against every car's
 * oriented footprint; on hit, the car's horizontal momentum is reduced, straw
 * particles burst outward (throwHayBurst), and the haystack plays its one-shot
 * break-apart animation aligned with the car's travel direction. */
namespace nfs3hp
{

void throwHayBurst(const float at[3], const float velocity[3]);   // native_particles.cpp
void crashSoftJolt(win32::WinApplication* app, x86::reg32 car, float speed, float side);   // native_crash.cpp

namespace
{

constexpr x86::reg32 kTrack = 0x6fd4ac;
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24, kNodeRight = 0x18;
constexpr x86::reg32 kPlayerCar = 0x5efa48;
constexpr x86::reg32 kCarList = 0x5efc48, kCarCount = 0x5efda0, kMaxCars = 16;
constexpr x86::reg32 kCarPosition = 0x98, kCarVelocity = 0xa4;
constexpr x86::reg32 kCarRight = 0xc0, kCarForward = 0xd8;
constexpr x86::reg32 kCarHalfWidth = 0x114, kCarHalfLength = 0x11c;

constexpr float kHayRadius = 1.2f;              // m: cylindrical haystack radius at scale 1
constexpr float kHayBreakSeconds = 1.4f;        // s: matches haystack.mesh anim period
constexpr float kHayRespawnSeconds = 10.0f;     // s: broken haystack begins reassembling
constexpr float kHayReassembleSeconds = 0.8f;   // s: smooth reverse reassembly duration
constexpr float kCarMass = 1400.0f;             // kg: reference car mass for momentum loss
constexpr float kHayMass = 505.0f;              // kg: ~26.5% speed reduction at scale 1 (1.5x previous 17.65%)

struct Placement
{
    x86::reg32 track, node;
    float across, along, up, yaw, scale;
    float phase;   // where in its animation's cycle it starts, 0 to 1
    std::string name;
};

struct BreakState
{
    bool broken = false;
    double hitAt = 0.0;
    float dir[2] = { 1.0f, 0.0f };
};

std::vector<Placement> s_placements;
std::vector<BreakState> s_breaks;
bool s_read = false;
x86::reg32 s_lastClock = 0;
x86::reg32 s_lastTick = 0xffffffffu;
x86::reg32 s_lastTrack = 0xffffffffu;

bool setting()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_WORLD_OBJECTS");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

bool carHitsCircle(const float cx, const float cz, const float rx, const float rz,
                   const float fx, const float fz, const float halfW, const float halfL,
                   const float hx, const float hz, const float radius)
{
    const float dx = hx - cx, dz = hz - cz;
    const float localX = dx * rx + dz * rz;
    const float localZ = dx * fx + dz * fz;
    const float clX = SDL_clamp(localX, -halfW, halfW);
    const float clZ = SDL_clamp(localZ, -halfL, halfL);
    const float ex = localX - clX, ez = localZ - clZ;
    return ex * ex + ez * ez <= radius * radius;
}

void read()
{
    s_read = true;
    const char* base = SDL_GetBasePath();
    const std::string path = std::string(base ? base : "") + "assets/objects/placements.txt";
    std::size_t length = 0;
    char* text = static_cast<char*>(SDL_LoadFile(path.c_str(), &length));
    if (!text)
        return;
    const std::string all(text, length);
    SDL_free(text);
    std::size_t at = 0;
    while (at < all.size())
    {
        std::size_t end = all.find('\n', at);
        if (end == std::string::npos)
            end = all.size();
        const std::string line = all.substr(at, end - at);
        at = end + 1;
        Placement p{};
        unsigned track = 0, node = 0;
        char name[64] = {};
        if (line.empty() || line[0] == '#'
            || SDL_sscanf(line.c_str(), "%u %u %f %f %f %f %f %63s", &track, &node, &p.across, &p.along, &p.up, &p.yaw,
                          &p.scale, name) != 8)
            continue;
        p.track = track;
        p.node = node;
        p.name = name;
        /* Its place in its animation's cycle: a ninth column (0 to 1) if given,
         * else drawn from where it stands -- each its own, the same every race. */
        float given = -1.0f;
        const std::size_t hash = line.find('#');
        const std::string fields = line.substr(0, hash);
        if (SDL_sscanf(fields.c_str(), "%*u %*u %*f %*f %*f %*f %*f %*63s %f", &given) == 1 && given >= 0.0f)
            p.phase = std::fmod(given, 1.0f);
        else
        {
            std::uint32_t h = 2166136261u;
            for (const float f : { float(track), float(node), p.across, p.along, p.up, p.yaw })
            {
                std::uint32_t bits;
                std::memcpy(&bits, &f, sizeof bits);
                h = (h ^ bits) * 16777619u;
            }
            p.phase = float(h % 10000u) / 10000.0f;
        }
        s_placements.push_back(p);
    }
    s_breaks.assign(s_placements.size(), BreakState{});
    SDL_Log("[OBJECTS] %s: %zu placed", path.c_str(), s_placements.size());
}

}  // namespace

/* A view of the race: this frame's objects to the renderer. */
void worldObjectsFrame(win32::WinApplication* app)
{
    if (!setting())
        return;
    if (!s_read)
        read();
    if (s_breaks.size() != s_placements.size())
        s_breaks.assign(s_placements.size(), BreakState{});

    const x86::reg32 track = app->getMemory<x86::reg32>(kTrack);
    const x86::reg32 clock = app->getMemory<x86::reg32>(kRaceClock);
    const double seconds = double(clock) / 64.0;
    if (clock < s_lastClock || track != s_lastTrack)
    {
        std::fill(s_breaks.begin(), s_breaks.end(), BreakState{});
        s_lastTick = 0xffffffffu;
    }
    s_lastClock = clock;
    s_lastTrack = track;
    const bool checkHits = clock != s_lastTick;
    s_lastTick = clock;

    std::vector<win32::glide2x::WorldObject> out;
    const x86::reg32 nodes = app->getMemory<x86::reg32>(kNodes);
    const x86::reg32 count = app->getMemory<x86::reg32>(kNodeCount);
    const x86::reg32 carCount = std::min(x86::reg32(app->getMemory<x86::reg32>(kCarCount)), kMaxCars);
    if (!tracks::importedChosen() && nodes >= 0x400000 && nodes < 0x11000000 && count >= 2 && count <= 50000)
        for (std::size_t idx = 0; idx < s_placements.size(); ++idx)
        {
            const Placement& p = s_placements[idx];
            if (p.track != track || p.node >= count)
                continue;
            const x86::reg32 record = nodes + p.node * kNodeSize;
            auto fixed = [&](x86::reg32 a) { return float(x86::sreg32(app->getMemory<x86::reg32>(a))) / 65536.0f; };
            const float middle[3] = { fixed(record), fixed(record + 4), fixed(record + 8) };
            float right[3] = { float(x86::sreg8(app->getMemory<x86::reg8>(record + kNodeRight))), 0.0f,
                               float(x86::sreg8(app->getMemory<x86::reg8>(record + kNodeRight + 2))) };
            const float length = std::hypot(right[0], right[2]);
            if (!(length > 0.0f))
                continue;
            right[0] /= length;
            right[2] /= length;
            // The road's way on: its right turned a quarter about up (y).
            const float on[3] = { -right[2], 0.0f, right[0] };
            const float yaw = p.yaw * 3.14159265f / 180.0f;
            float at[3];
            for (int k = 0; k < 3; ++k)
                at[k] = middle[k] + right[k] * p.across + on[k] * p.along;
            at[1] += p.up;

            const bool isHay = p.name == "haystack";
            BreakState& b = s_breaks[idx];
            if (isHay && checkHits && !b.broken && carCount > 0)
            {
                const float rHay = kHayRadius * SDL_max(p.scale, 0.25f);
                for (x86::reg32 ci = 0; ci < carCount; ++ci)
                {
                    const x86::reg32 car = app->getMemory<x86::reg32>(kCarList + ci * 4);
                    if (car < 0x400000 || car >= 0x11000000)
                        continue;
                    const float cx = app->getMemory<float>(car + kCarPosition);
                    const float cy = app->getMemory<float>(car + kCarPosition + 4);
                    const float cz = app->getMemory<float>(car + kCarPosition + 8);
                    if (std::fabs(cy - at[1]) >= 2.2f * SDL_max(p.scale, 0.25f))
                        continue;
                    float crx = app->getMemory<float>(car + kCarRight);
                    float crz = app->getMemory<float>(car + kCarRight + 8);
                    float cfx = app->getMemory<float>(car + kCarForward);
                    float cfz = app->getMemory<float>(car + kCarForward + 8);
                    const float rLen = std::hypot(crx, crz);
                    const float fLen = std::hypot(cfx, cfz);
                    if (!(rLen > 1e-4f) || !(fLen > 1e-4f))
                        continue;
                    crx /= rLen; crz /= rLen;
                    cfx /= fLen; cfz /= fLen;
                    float halfW = app->getMemory<float>(car + kCarHalfWidth);
                    float halfL = app->getMemory<float>(car + kCarHalfLength);
                    if (!(halfW >= 0.5f && halfW <= 2.5f))
                        halfW = 0.95f;
                    if (!(halfL >= 1.0f && halfL <= 4.0f))
                        halfL = 2.2f;
                    if (!carHitsCircle(cx, cz, crx, crz, cfx, cfz, halfW, halfL, at[0], at[2], rHay))
                        continue;

                    b.broken = true;
                    b.hitAt = seconds;
                    const float vx = app->getMemory<float>(car + kCarVelocity);
                    const float vy = app->getMemory<float>(car + kCarVelocity + 4);
                    const float vz = app->getMemory<float>(car + kCarVelocity + 8);
                    const float speed = std::hypot(vx, vz);
                    if (speed >= 1.0f)
                    {
                        b.dir[0] = vx / speed;
                        b.dir[1] = vz / speed;
                    }
                    else
                    {
                        const float ax = at[0] - cx, az = at[2] - cz;
                        const float al = std::hypot(ax, az);
                        if (al > 1e-4f)
                        {
                            b.dir[0] = ax / al;
                            b.dir[1] = az / al;
                        }
                        else
                        {
                            b.dir[0] = cfx;
                            b.dir[1] = cfz;
                        }
                    }
                    const float mass = kHayMass * SDL_clamp(p.scale, 0.5f, 2.0f);
                    const float keep = kCarMass / (kCarMass + mass);
                    const float carVel[3] = { vx, vy, vz };
                    app->getMemory<float>(car + kCarVelocity) = vx * keep;
                    app->getMemory<float>(car + kCarVelocity + 8) = vz * keep;
                    throwHayBurst(at, carVel);
                    if (car == app->getMemory<x86::reg32>(kPlayerCar))
                    {
                        const float across = (at[0] - cx) * crx + (at[2] - cz) * crz;
                        const float side = across > 0.2f ? -1.0f : across < -0.2f ? 1.0f : (clock & 1) ? 1.0f : -1.0f;
                        crashSoftJolt(app, car, speed, side);
                        win32::forcefeedback::pulse(0.20f + 0.20f * SDL_clamp(speed / 45.0f, 0.0f, 1.0f), 160);
                    }
                    SDL_Log("[OBJECTS] haystack hit at node %u: car keeps %.0f%% speed", unsigned(p.node),
                            keep * 100.0f);
                    break;
                }
            }

            win32::glide2x::WorldObject o{};
            SDL_strlcpy(o.name, p.name.c_str(), sizeof o.name);
            for (int k = 0; k < 3; ++k)
            {
                o.at[k] = at[k];
                o.nose[k] = right[k] * std::cos(yaw) + on[k] * std::sin(yaw);
                o.up[k] = k == 1 ? 1.0f : 0.0f;
            }
            o.scale = p.scale;
            if (isHay)
            {
                if (!b.broken)
                    o.phase = -1.0f;
                else
                {
                    const double elapsed = seconds - b.hitAt;
                    if (elapsed >= double(kHayRespawnSeconds + kHayReassembleSeconds))
                    {
                        b.broken = false;
                        o.phase = -1.0f;
                    }
                    else if (elapsed >= double(kHayRespawnSeconds))
                    {
                        const float u = SDL_clamp(float((elapsed - kHayRespawnSeconds) / kHayReassembleSeconds),
                                                  0.0f, 1.0f);
                        const float s = u * u * (3.0f - 2.0f * u);
                        const float t = 1.0f - s;
                        o.phase = -(1.0f + t);
                        o.nose[0] = b.dir[0];
                        o.nose[1] = 0.0f;
                        o.nose[2] = b.dir[1];
                    }
                    else
                    {
                        const float t = SDL_clamp(float(elapsed / kHayBreakSeconds), 0.0f, 1.0f);
                        o.phase = -(1.0f + t);
                        o.nose[0] = b.dir[0];
                        o.nose[1] = 0.0f;
                        o.nose[2] = b.dir[1];
                    }
                }
            }
            else
                o.phase = p.phase;
            out.push_back(o);
        }
    win32::glide2x::worldObjects(out.data(), int(out.size()), seconds);
}

}  // namespace nfs3hp
