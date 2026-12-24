#include <nfs3hp.h>
#include "native_guest.h"
#include "native_track_imports.h"
#include <lib/file.h>
#include <lib/forcefeedback.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <string>
#include <unordered_map>
#include <vector>

/* Port: what the ground of a track made for the port is, past what the game's
 * files can say: ground.txt in the track's own folder (Raceway #2's is written by
 * tools/build_canyon_track.py; a track without one is as it was).  A line each:
 *
 *     walls surface             a car's walls are the edges of the ground marked as scenery, and nothing else
 *     node <n> <x>              the n-th node of the road, unmirrored: which way round the world lies
 *     lake <level> <x> <z> ...  open water: its height and its shore, a closed line
 *     box <x y z> <ax az> <bx bz> <half a> <half b> <high>     what stops a car as a box: a house, a tower
 *     smash <object> board|sign     a sign (by its global number) that breaks to pieces
 *
 * Walls (groundWall, at sub_430350's top).  The game has a car's corner in a wall
 * when the polygon under it is scenery (its surface 14, or 0) -- or when any
 * corner of that polygon is over the car's own corner by more than -0.6 m.  So on ground that climbs, a polygon a few metres long is a
 * wall across the way where the next one is not: a car sliding along a bank met
 * walls nobody sees, and was turned round.  With "walls surface" the surface
 * alone decides.
 *
 * Lakes (NFS_LAKES, on; 0 or off: only pictures).  A car whose middle is under a
 * lake's level, inside its shore, is in it (lakeStep, for each car each tick, from
 * collisionEffects):
 *   - it throws up a splash, as big as it is fast (throwSplash), with its sound
 *     (splashSound) and a jolt for the player;
 *   - the water holds it: its speed and spin die away, and it goes down no
 *     faster than kSink, so it settles rather than drops;
 *   - it churns the water while it goes down, less and less;
 *   - kSeconds after, the game's own reset (sub_429100, what the Reset key
 *     runs) puts it back on the road.  That says no while a car is being reset
 *     or the race stands; it is asked again until it does it.
 * The camera stays kEyeOver above the water meanwhile (lakeCamera: any nearer and the
 * near plane cuts the water away before it); one that is under it all the same sees
 * the water's colour (lakeGrade).
 *
 * Boxes go to the scenery's walls (groundBoxes, from native_objects.cpp's
 * sceneryOf), smashed signs are native_objects.cpp's too (groundSmash). */
namespace nfs3hp
{

void throwSplash(const float at[3], const float velocity[3], float level, float strength);   // native_particles.cpp
void splashSound(float strength);                                                            // native_mixer.cpp
void crashSoftJolt(win32::WinApplication* app, x86::reg32 car, float speed, float side);     // native_crash.cpp
bool raceIsRunning();

namespace
{

constexpr x86::reg32 kTrack = 0x6fd4ac, kRaceClock = 0x7d3684, kPlayerCar = 0x5efa48;
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24;
constexpr x86::reg32 kCars = 0x5e1120, kCarSize = 0x9ac, kMostCars = 16;
constexpr x86::reg32 kCarCentre = 0x98, kCarVelocity = 0xa4, kCarSpin = 0xe4;   // floats, three each
constexpr x86::reg32 kReset = 0x429100;          // eax the car

constexpr float kSeconds = 2.6f;      // from the splash to the reset
constexpr float kUnder = 0.15f;       // m: the car's middle this far under the level is in
constexpr float kHold = 2.6f;         // of its speed a second, lost to the water
constexpr float kHoldSpin = 3.5f;
constexpr float kSink = 1.1f;         // m/s down at most, once the splash is over
constexpr float kPlunge = 0.25f;      // s: how long it may fall faster
constexpr float kEyeUnder = 0.05f;    // m under the level the camera sees the water's colour

constexpr float kEyeOver = 2.6f;      // m over the level the camera is kept while the player's car is in

constexpr float kLidOver = 2.5f, kLidFlat = 1.8f;   // m over a car's middle, and from its lowest corner to its highest: a ceiling

struct Lake
{
    float level = 0.0f;
    std::vector<float> shore;   // x, z, x, z ...
    float low[2] = {}, high[2] = {};
};

struct Bath
{
    bool in = false;
    x86::sreg32 since = 0, churned = 0;
};

std::string s_folder;
std::vector<Lake> s_lakes;
struct Box
{
    float at[3], a[2], b[2], halfA, halfB, high;
};
std::vector<Box> s_boxes;
std::unordered_map<x86::reg32, bool> s_smash;   // by global number: a board, or a road sign
bool s_surfaceWalls = false;
x86::reg32 s_node = 0;                          // the node, and its x as made: a mirrored race has it negated
float s_nodeX = 0.0f;
Bath s_baths[kMostCars];
x86::sreg32 s_steps[kMostCars] = {};
float s_eye[3] = {};
bool s_eyeKnown = false, s_flipped = false;

bool setting()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_LAKES");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

void read(const std::string& folder)
{
    s_folder = folder;
    s_lakes.clear();
    s_boxes.clear();
    s_smash.clear();
    s_surfaceWalls = false;
    s_nodeX = 0.0f;
    std::fill(std::begin(s_baths), std::end(s_baths), Bath{});
    const std::string path = win32::File::dataDirectory() + folder + "/ground.txt";
    std::size_t size = 0;
    char* text = static_cast<char*>(SDL_LoadFile(path.c_str(), &size));
    if (!text)
        return;
    const std::string all(text, size);
    SDL_free(text);
    for (std::size_t at = 0; at < all.size();)
    {
        const std::size_t end = std::min(all.find('\n', at), all.size());
        const std::string line = all.substr(at, end - at);
        at = end + 1;
        const std::size_t space = line.find(' ');
        if (space == std::string::npos)
            continue;
        const std::string what = line.substr(0, space);
        if (what == "walls")
        {
            s_surfaceWalls = line.find("surface") != std::string::npos;
            continue;
        }
        std::vector<float> n;
        const char* p = line.c_str() + space;
        for (char* next = nullptr;; p = next)
        {
            const double v = SDL_strtod(p, &next);
            if (next == p)
                break;
            n.push_back(float(v));
        }
        if (what == "node" && n.size() >= 2)
        {
            s_node = x86::reg32(n[0]);
            s_nodeX = n[1];
        }
        else if (what == "smash" && !n.empty())
            s_smash[x86::reg32(n[0])] = line.find("board") != std::string::npos;
        else if (what == "box" && n.size() >= 10)
            s_boxes.push_back({ { n[0], n[1], n[2] }, { n[3], n[4] }, { n[5], n[6] }, n[7], n[8], n[9] });
        if (what != "lake" || n.size() < 7 || n.size() % 2 == 0)
            continue;
        Lake lake;
        lake.level = n[0];
        lake.shore.assign(n.begin() + 1, n.end());
        for (int k = 0; k < 2; ++k)
        {
            lake.low[k] = lake.high[k] = lake.shore[std::size_t(k)];
            for (std::size_t i = std::size_t(k); i < lake.shore.size(); i += 2)
            {
                lake.low[k] = SDL_min(lake.low[k], lake.shore[i]);
                lake.high[k] = SDL_max(lake.high[k], lake.shore[i]);
            }
        }
        s_lakes.push_back(std::move(lake));
    }
    SDL_Log("[GROUND] %s: %zu lakes, %zu boxes, %zu signs that break%s", path.c_str(), s_lakes.size(), s_boxes.size(), s_smash.size(),
            s_surfaceWalls ? ", walls by surface" : "");
}

/* The race's track's file, read once it is raced on; whether the world is mirrored. */
void known(win32::WinApplication* app)
{
    const std::string folder = tracks::raceFolder(app->getMemory<x86::reg32>(kTrack));
    if (folder != s_folder)
        read(folder);
    const x86::reg32 nodes = app->getMemory<x86::reg32>(kNodes);
    if (s_nodeX != 0.0f && nodes >= 0x400000 && nodes < 0x11000000 && s_node < app->getMemory<x86::reg32>(kNodeCount))
        s_flipped = float(x86::sreg32(app->getMemory<x86::reg32>(nodes + s_node * kNodeSize))) / 65536.0f * s_nodeX < 0.0f;
}

/* The lake a place is over, or nullptr. */
const Lake* lakeAt(float x, float z)
{
    if (s_flipped)
        x = -x;
    for (const Lake& lake : s_lakes)
    {
        if (x < lake.low[0] || x > lake.high[0] || z < lake.low[1] || z > lake.high[1])
            continue;
        bool in = false;
        const std::vector<float>& s = lake.shore;
        for (std::size_t i = 0, j = s.size() - 2; i < s.size(); j = i, i += 2)
            if ((s[i + 1] > z) != (s[j + 1] > z) && x < (s[j] - s[i]) * (z - s[i + 1]) / (s[j + 1] - s[i + 1]) + s[i])
                in = !in;
        if (in)
            return &lake;
    }
    return nullptr;
}

}  // namespace

/* sub_430350 (eax: a car, edx: the polygon a corner of it is over): whether that
 * is a wall, by its surface alone. */
bool groundWall(win32::WinApplication* app, x86::CPU& cpu)
{
    known(app);
    if (!s_surfaceWalls)
        return false;
    const x86::reg32 polygon = cpu.edx;
    const x86::reg32 record = app->getMemory<x86::reg32>(polygon + 0x18);   // as sub_4207e0 has it
    bool wall = app->getMemory<x86::reg32>(polygon + 0x14) == 0 || record == 0 || app->getMemory<x86::reg32>(polygon + 0x6c) != 0;
    if (!wall)
    {
        const x86::reg8 surface = app->getMemory<x86::reg8>(record + 1) & 0x3f;
        wall = surface == 0 || surface == 0xe;
    }
    if (wall && record)
    {
        /* A tunnel's ceiling lies over its road: seen from above a corner is over both, and
         * where the search from the last slice's end fails it leaves the ceiling as the answer
         * -- a wall across a clear road.  A lid well over the car is none. */
        float low = 1e9f, high = -1e9f;
        for (x86::reg32 k = 0; k < 4; ++k)
        {
            const float y = float(x86::sreg32(app->getMemory<x86::reg32>(polygon + 0x28 + 12 * k))) / 65536.0f;
            low = SDL_min(low, y);
            high = SDL_max(high, y);
        }
        if (low > app->getMemory<float>(cpu.eax + kCarCentre + 4) + kLidOver && high - low < kLidFlat)
            wall = false;
    }
    cpu.eax = wall ? 1 : 0;
    cpu.esp += 4;   // ret
    return true;
}

/* Where the walls are the driven ground's edges, that edge as the wall a corner is
 * past: the line through the nodes' wall distances, which the track has where its
 * driven ground ends.  The game takes the edge of the one polygon the car's middle is
 * over, and only if nothing can be driven on past it; a corner two polygons away --
 * a strip narrower than half a car lies between -- has none that counts, and the
 * wall's way out is then from the corner to the car's middle: against its way.  A car
 * sliding along was stopped and turned round by it.
 * `at`: the corner; `out`: the way back to the road, level; `deep`: how far past the
 * line it is, under 0 inside it.  False on a track without them. */
bool groundEdge(win32::WinApplication* app, x86::reg32 car, const float at[3], float out[2], float& deep)
{
    if (!s_surfaceWalls)
        return false;
    const x86::reg32 nodes = app->getMemory<x86::reg32>(kNodes);
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount)), here = x86::sreg32(app->getMemory<x86::reg32>(car + 0x1c));
    if (nodes < 0x400000 || nodes >= 0x11000000 || count < 4 || here < 0 || here >= count)
        return false;
    struct Slice { float x, z, rx, rz, left, right; };
    const auto slice = [&](x86::sreg32 k) {
        const x86::reg32 record = nodes + x86::reg32((k % count + count) % count) * kNodeSize;
        const auto fixed = [&](x86::reg32 o) { return float(x86::sreg32(app->getMemory<x86::reg32>(record + o))) / 65536.0f; };
        const auto part = [&](x86::reg32 o) { return float(x86::sreg8(app->getMemory<x86::reg8>(record + o))) / 128.0f; };
        const float rx = part(0x18), rz = part(0x1a), length = SDL_max(std::hypot(rx, rz), 0.1f);
        return Slice{ fixed(0), fixed(8), rx / length, rz / length, fixed(0x1c), fixed(0x20) };
    };
    const Slice mine = slice(here);
    const bool right = (at[0] - mine.x) * mine.rx + (at[2] - mine.z) * mine.rz > 0.0f;
    float best = 1e9f;
    for (x86::sreg32 k = here - 2; k <= here + 2; ++k)
    {
        const Slice a = slice(k), b = slice(k + 1);
        const float wa = right ? a.right : -a.left, wb = right ? b.right : -b.left;
        const float ax = a.x + a.rx * wa, az = a.z + a.rz * wa, dx = b.x + b.rx * wb - ax, dz = b.z + b.rz * wb - az;
        const float length2 = dx * dx + dz * dz;
        if (length2 < 0.01f)
            continue;
        const float t = SDL_clamp(((at[0] - ax) * dx + (at[2] - az) * dz) / length2, 0.0f, 1.0f);
        const float ox = at[0] - ax - dx * t, oz = at[2] - az - dz * t, off = ox * ox + oz * oz;
        if (off >= best)
            continue;
        best = off;
        float nx = -dz, nz = dx;
        if (nx * (a.x - ax) + nz * (a.z - az) < 0.0f)
        {
            nx = -nx;
            nz = -nz;
        }
        const float length = std::sqrt(length2);
        out[0] = nx / length;
        out[1] = nz / length;
        deep = -((at[0] - ax) * out[0] + (at[2] - az) * out[1]);
    }
    return best < 1e8f;
}

/* The boxes nearest to node numbers first to last: each one's four walls, their corners. */
void groundBoxes(win32::WinApplication* app, x86::reg32 first, x86::reg32 last, std::vector<std::array<std::array<float, 3>, 4>>& walls)
{
    known(app);
    const x86::reg32 nodes = app->getMemory<x86::reg32>(kNodes), count = app->getMemory<x86::reg32>(kNodeCount);
    const float way = s_flipped ? -1.0f : 1.0f;
    for (const Box& box : s_boxes)
    {
        const float x = way * box.at[0];
        x86::reg32 nearest = 0;
        float best = 1e18f;
        for (x86::reg32 k = 0; k < count; ++k)
        {
            const float dx = float(x86::sreg32(app->getMemory<x86::reg32>(nodes + k * kNodeSize))) / 65536.0f - x;
            const float dz = float(x86::sreg32(app->getMemory<x86::reg32>(nodes + k * kNodeSize + 8))) / 65536.0f - box.at[2];
            if (dx * dx + dz * dz < best)
            {
                best = dx * dx + dz * dz;
                nearest = k;
            }
        }
        if (nearest < first || nearest > last)
            continue;
        const auto corner = [&](float i, float j, float up) {
            return std::array<float, 3>{ x + way * (box.a[0] * box.halfA * i + box.b[0] * box.halfB * j), box.at[1] + up,
                                         box.at[2] + box.a[1] * box.halfA * i + box.b[1] * box.halfB * j };
        };
        const float round[5][2] = { { -1, -1 }, { 1, -1 }, { 1, 1 }, { -1, 1 }, { -1, -1 } };
        for (int k = 0; k < 4; ++k)
            walls.push_back({ corner(round[k][0], round[k][1], -1.0f), corner(round[k + 1][0], round[k + 1][1], -1.0f),
                              corner(round[k + 1][0], round[k + 1][1], box.high), corner(round[k][0], round[k][1], box.high) });
    }
}

/* Whether a sign (its global number) breaks: 0 not, 1 a road sign, 2 a wooden board. */
int groundSmash(win32::WinApplication* app, x86::reg32 global)
{
    known(app);
    const auto it = s_smash.find(global);
    return it == s_smash.end() ? 0 : it->second ? 2 : 1;
}

/* A car's tick; false when the game stopped in its reset. */
bool lakeStep(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car)
{
    if (!setting() || car < kCars || car >= kCars + kMostCars * kCarSize)
        return true;
    known(app);
    if (s_lakes.empty())
        return true;
    const x86::reg32 slot = (car - kCars) / kCarSize;
    if (const char* test = SDL_getenv("NFS_GROUND_TEST"); test && car == app->getMemory<x86::reg32>(kPlayerCar))
    {
        /* Test only: "node across x z speed", more of them after a ';': every 3 s of the
         * clock from the 9th (the race is on) the player's car is put that far to the right of
         * the node, at that speed towards (x, z), each in turn. */
        static unsigned turn = 0;
        static x86::sreg32 next = 0;
        const x86::sreg32 now = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
        unsigned node = 0;
        float across = 0.0f, x = 0.0f, z = 0.0f, speed = 0.0f;
        if (now < 64)
            next = 9 * 64;
        const char* one = test;
        for (unsigned k = 0, count = 1 + unsigned(std::count(test, test + SDL_strlen(test), ';')); k < turn % count; ++k)
            one = SDL_strchr(one, ';') + 1;
        if (now >= next && next && SDL_sscanf(one, "%u %f %f %f %f", &node, &across, &x, &z, &speed) == 5)
        {
            next = now + 3 * 64;
            ++turn;
            const x86::reg32 record = app->getMemory<x86::reg32>(kNodes) + node * kNodeSize;
            const auto fixed = [&](x86::reg32 k) { return float(x86::sreg32(app->getMemory<x86::reg32>(record + k))) / 65536.0f; };
            const auto side = [&](x86::reg32 k) { return float(x86::sreg8(app->getMemory<x86::reg8>(record + 0x18 + k))) / 128.0f; };
            const float from[3] = { fixed(0) + side(0) * across, fixed(4) + 0.6f, fixed(8) + side(2) * across };
            const float length = SDL_max(std::hypot(x - from[0], z - from[2]), 0.1f), fx = (x - from[0]) / length, fz = (z - from[2]) / length;
            const float set[] = { from[0], from[1], from[2], fx * speed, 0.0f, fz * speed };
            for (x86::reg32 k = 0; k < 6; ++k)
                app->getMemory<float>(car + kCarCentre + 4 * k) = set[k];
            const float way[] = { fz, 0.0f, -fx, 0.0f, 1.0f, 0.0f, fx, 0.0f, fz };
            for (x86::reg32 k = 0; k < 9; ++k)
                app->getMemory<float>(car + 0xc0 + 4 * k) = way[k];
        }
    }
    Bath& bath = s_baths[slot];
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    const x86::sreg32 ticks = clock - s_steps[slot];
    s_steps[slot] = clock;
    if (ticks < 0 || ticks > 64)
        bath = Bath{};   // another race, or a car long out of it

    float at[3], v[3];
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        at[k] = app->getMemory<float>(car + kCarCentre + 4 * k);
        v[k] = app->getMemory<float>(car + kCarVelocity + 4 * k);
    }
    static float s_speed = 0.0f;
    const bool player_ = car == app->getMemory<x86::reg32>(kPlayerCar);
    const bool lost = player_ && std::hypot(v[0], v[2]) < s_speed - 2.0f;
    if (player_)
        s_speed = std::hypot(v[0], v[2]);
    if (player_ && SDL_getenv("NFS_GROUND_TEST") && (lost || clock % 16 == 0))
        SDL_Log("[GROUND] t %d at %.1f %.2f %.1f, %.1f m/s, touch %x", int(clock), double(at[0]), double(at[1]), double(at[2]),
                double(std::hypot(v[0], v[2])), unsigned(app->getMemory<x86::reg32>(car + 0x170)));
    const Lake* lake = lakeAt(at[0], at[2]);
    if (!lake || at[1] > lake->level + 1.5f)
    {
        bath = Bath{};
        return true;
    }
    const bool player = car == app->getMemory<x86::reg32>(kPlayerCar);
    if (!bath.in)
    {
        if (at[1] > lake->level - kUnder)
            return true;
        bath.in = true;
        bath.since = bath.churned = clock;
        const float speed = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
        const float strength = SDL_clamp(0.45f + speed / 22.0f, 0.45f, 1.6f);
        throwSplash(at, v, lake->level, strength);
        if (player)
        {
            splashSound(strength);
            crashSoftJolt(app, car, SDL_max(speed, 12.0f), (clock & 1) ? 1.0f : -1.0f);
            win32::forcefeedback::pulse(0.25f + 0.2f * SDL_min(strength, 1.0f), 260);
        }
        SDL_Log("[LAKES] car %u goes in at %.1f m/s, clock %d", unsigned(slot), double(speed), int(clock));
    }
    const float seconds = float(clock - bath.since) / 64.0f;
    const float dt = float(SDL_clamp(ticks, 0, 8)) / 64.0f;
    const float keep = std::exp(-kHold * dt), keepSpin = std::exp(-kHoldSpin * dt);
    v[0] *= keep;
    v[2] *= keep;
    if (seconds > kPlunge)
        v[1] = SDL_clamp(v[1], -kSink, 0.4f);
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        app->getMemory<float>(car + kCarVelocity + 4 * k) = v[k];
        app->getMemory<float>(car + kCarSpin + 4 * k) = app->getMemory<float>(car + kCarSpin + 4 * k) * keepSpin;
    }
    if (clock - bath.churned >= 6 && seconds < kSeconds - 0.3f)
    {
        bath.churned = clock;
        throwSplash(at, v, lake->level, 0.32f * (1.0f - seconds / kSeconds) + 0.05f);
    }
    if (seconds < kSeconds)
        return true;
    const x86::reg32 eax = cpu.eax, ebx = cpu.ebx, ecx = cpu.ecx, edx = cpu.edx, esi = cpu.esi, edi = cpu.edi;
    cpu.eax = car;
    if (!guest::call(app, cpu, kReset))
        return false;
    cpu.eax = eax;
    cpu.ebx = ebx;
    cpu.ecx = ecx;
    cpu.edx = edx;
    cpu.esi = esi;
    cpu.edi = edi;
    const float moved = std::hypot(app->getMemory<float>(car + kCarCentre) - at[0], app->getMemory<float>(car + kCarCentre + 8) - at[2]);
    if (moved > 2.0f)
    {
        bath = Bath{};
        SDL_Log("[LAKES] car %u back on the road, %.0f m away, after %.1f s", unsigned(slot), double(moved), double(seconds));
    }
    return true;
}

/* A camera about to be put into a view (cameraToView; its place, three floats). */
void lakeCamera(win32::WinApplication* app, x86::reg32 camera)
{
    static float s_lift = 0.0f;   // eased in and out: 0 not held, 1 held
    static Uint64 s_was = 0;
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerCar);
    if (s_lakes.empty() || player < kCars || player >= kCars + kMostCars * kCarSize)
        return;
    const Uint64 now = SDL_GetTicksNS();
    const float seconds = SDL_min(float(now - s_was) * 1e-9f, 0.1f);
    s_was = now;
    const bool in = s_baths[(player - kCars) / kCarSize].in;
    s_lift = in ? SDL_min(1.0f, s_lift + seconds * 5.0f) : 0.0f;
    if (s_lift <= 0.0f)
        return;
    const float x = app->getMemory<float>(camera), y = app->getMemory<float>(camera + 4), z = app->getMemory<float>(camera + 8);
    if (std::hypot(x - app->getMemory<float>(player + kCarCentre), z - app->getMemory<float>(player + kCarCentre + 8)) > 15.0f)
        return;
    const Lake* lake = lakeAt(app->getMemory<float>(player + kCarCentre), app->getMemory<float>(player + kCarCentre + 8));
    if (lake && y < lake->level + kEyeOver)
        app->getMemory<float>(camera + 4) = y + (lake->level + kEyeOver - y) * s_lift;
}

/* Where the main view's camera is, each frame (particlesFrame). */
void lakeEye(const float at[3])
{
    for (int k = 0; k < 3; ++k)
        s_eye[k] = at[k];
    s_eyeKnown = true;
}

/* The water's colour over the picture while the camera is under it. */
void lakeGrade(float& red, float& green, float& blue, float& saturation, float& contrast)
{
    if (!setting() || !s_eyeKnown || s_lakes.empty())
        return;
    const Lake* lake = lakeAt(s_eye[0], s_eye[2]);
    if (!lake || s_eye[1] > lake->level - kEyeUnder)
        return;
    const float deep = SDL_min(1.0f, 0.55f + (lake->level - s_eye[1]) * 0.35f);
    red *= 1.0f - 0.86f * deep;
    green *= 1.0f - 0.62f * deep;
    blue *= 1.0f - 0.50f * deep;
    saturation *= 0.8f;
    contrast *= 0.9f;
}

}  // namespace nfs3hp
