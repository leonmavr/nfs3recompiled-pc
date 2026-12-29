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
 *     case <the same>           a box in the road's own way, which the opponents steer round (groundCases)
 *     smash <object> board|sign     a sign (by its global number) that breaks to pieces
 *     island <x> <z> ...        what stands between two roads of a split: a closed line, its walls
 *     open <a> <b> <side>       from node a to b the road's own wall on that side (0 left, 1 right) is off: a lane meets
 *                               the road there (Raceway #5, tools/port_city_lanes.py), and islands say where a car may not go
 *     width <node> <side> <m>   how far the road's edge is there: the nodes themselves have it far out, as what the game
 *                               keeps a car within (groundRoadWall: the opponents' road goes on as it is)
 *     cell <node> <n> <x z> x4  a lane's quad, or the road's where lanes go off it: the n-th polygon of that node's slice, its
 *                               corners (groundLane)
 *     pit <level> <a> <b> <half> <deep> <speed>     a canyon jumped from node a to node b (either way): the
 *                               lips' height, how far to each side, how deep, and the speed that clears it, m/s
 *     stream <level> <x> <z> ...    shallow water over the road: slippery
 *     shallows <level> <x> <z> ...  water to drive through beside it: it holds a car back more, but the wheels keep some grip
 *
 * Walls (groundWall, at sub_430350's top).  The game has a car's corner in a wall
 * when the polygon under it is scenery (its surface 14, or 0) -- or when any
 * corner of that polygon is over the car's own corner by more than -0.6 m.  So on ground that climbs, a polygon a few metres long is a
 * wall across the way where the next one is not: a car sliding along a bank met
 * walls nobody sees, and was turned round.  With "walls surface" the surface
 * alone decides.
 *
 * Lakes (NFS_LAKES, on; 0 or off: only pictures).  A car whose underside is kUnder
 * below a lake's level, inside its shore, is in it (lakeStep, for each car each tick,
 * from collisionEffects).  The ice and the shore are over the level, so a car on them is not:
 *   - it throws up a splash, as big as it is fast (throwSplash), with its sound
 *     (splashSound) and a jolt for the player;
 *   - the water holds it: its speed and spin die away, the faster it goes the
 *     harder (kHold, kHoldFast), and it goes down no faster than kSink, so it settles
 *     rather than drops.  It is off its wheels meanwhile, and airSpeed
 *     (native_surface.cpp) must not give the speed back: it asks lakeHolds;
 *   - it churns the water while it goes down, less and less;
 *   - kSeconds after, the game's own reset (sub_429100, what the Reset key
 *     runs) puts it back on the road.  That says no while a car is being reset
 *     or the race stands; it is asked again until it does it.
 * The camera stays kEyeOver above the water meanwhile (lakeCamera: any nearer and the
 * near plane cuts the water away before it); one that is under it all the same sees
 * the water's colour (lakeGrade).
 *
 * Pits (pitStep; Raceway #3's canyon).  A car under the lips' level that meets the far
 * face hits the rock: it is thrown back, falls, and kPitSeconds later is put back
 * kPitBack before the jump, the way it came, to try again.  Between the faces it is kept
 * off them, so the steep ground there never lifts it out.  Every car but the player's is
 * helped up to the speed that clears it on the run up (the opponents' own driving wants
 * it too: groundJumpSpeed, native_ai_brain.cpp).
 *
 * A "leap" is one that is not on the road's nodes at all (Raceway #5's unfinished bridge): it names its lips' places.
 *
 * The canyon's wall is steep ground, and the wheels' springs and dampers took hold of it
 * beside the lip: a car lost a third of its speed as it left the ramp.  So from the one lip to
 * the other its velocity is the one it came with, and gravity's (Flight).
 *
 * Streams: a car on its wheels in one has next to no grip (streamUnder, for
 * native_surface.cpp) and throws up water (streamStep).
 *
 * Boxes go to the scenery's walls (groundBoxes, from native_objects.cpp's
 * sceneryOf), smashed signs are native_objects.cpp's too (groundSmash). */
namespace nfs3hp
{

void throwSplash(const float at[3], const float velocity[3], float level, float strength);   // native_particles.cpp
void throwWash(const float at[3], const float velocity[3], float level, float strength);     // the same
void splashSound(float strength);                                                            // native_mixer.cpp
void crashSoftJolt(win32::WinApplication* app, x86::reg32 car, float speed, float side);     // native_crash.cpp
bool raceIsRunning();
bool placeOnRoad(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, x86::sreg32 node, x86::sreg32 way);   // native_backup.cpp

namespace
{

constexpr x86::reg32 kTrack = 0x6fd4ac, kRaceClock = 0x7d3684, kPlayerCar = 0x5efa48;
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24;
constexpr x86::reg32 kCars = 0x5e1120, kCarSize = 0x9ac, kMostCars = 16;
constexpr x86::reg32 kCarCentre = 0x98, kCarVelocity = 0xa4, kCarSpin = 0xe4;   // floats, three each
constexpr x86::reg32 kCarHalfHigh = 0x118;       // float: half its box's height
constexpr x86::reg32 kReset = 0x429100;          // eax the car
constexpr x86::reg32 kGroundSearch = 0x41e990;   // eax a place, edx the search's state

constexpr float kSeconds = 2.6f;      // from the splash to the reset
constexpr float kUnder = 0.15f;       // m: the car's underside this far under the level is in
constexpr float kHold = 2.6f;         // of its speed a second, lost to the water
constexpr float kHoldFast = 0.08f;    // ... and as much more for each m/s: 50 m/s are gone in some 12 m
constexpr float kHoldSpin = 3.5f;
constexpr float kSink = 1.5f;         // m/s down at most, once the splash is over
constexpr float kRise = 0.4f;         // m/s up at most: it does not skip off the water or its bed
constexpr float kPlunge = 0.25f;      // s: how long it may fall faster
constexpr float kEyeUnder = 0.05f;    // m under the level the camera sees the water's colour

constexpr float kEyeOver = 2.6f;      // m over the level the camera is kept while the player's car is in

constexpr float kLidOver = 2.5f, kLidFlat = 1.8f;   // m over a car's middle, and from its lowest corner to its highest: a ceiling

struct Lake
{
    float level = 0.0f;
    std::vector<float> shore;   // x, z, x, z ...
    float low[2] = {}, high[2] = {};
    bool shallows = false;
};

struct Pit
{
    float level, half, deep, speed;
    x86::reg32 from, to;   // the lips' nodes
    float aside = 0.0f;    // m: on a split's second road, how far that is to the right of the nodes'
    // A bridge's gap ("leap"), away from the road: its lips' own places, how steep its ramps are, the nodes a car that fell is put back at.
    bool free = false;
    float lip[4] = {}, rise = 0.0f;
    x86::sreg32 again[2] = {};
};

/* A car that has fallen into one. */
struct Fall
{
    const Pit* pit = nullptr;
    x86::sreg32 since = 0, way = 1;
    float v[3] = {};
};

/* A car on its way over one: as it was a car's length before the lip, and falling since. */
struct Flight
{
    const Pit* pit = nullptr;
    float v[3] = {}, spin[3] = {};
    float from[2] = {};   // where its velocity was first taken: how far along, how high
    bool off = false;     // over the lip
};

constexpr float kFlightEdge = 4.0f;       // m before the first lip to after the other: the flight is the port's
constexpr float kFlightNote = 9.0f;       // m before that, where its velocity is taken from
constexpr float kFlightLeast = 6.0f;      // m/s: a slower car just drops off
constexpr float kGravity = 9.81f;
constexpr float kPitSeconds = 2.0f, kPitBack = 235.0f;   // from the fall to the reset; m before the jump
constexpr float kNose = 2.2f;                            // m from a car's middle to its front
constexpr float kFaceClear = 0.8f;                       // m kept off a face: nearer and the springs take hold of it
constexpr float kPitRun = 7.0f;                          // m/s2: how the others are helped up to a jump's speed
constexpr float kStreamOver = 0.45f;                     // m: a car's underside this far over a stream is still in it

struct Bath
{
    bool in = false;
    x86::sreg32 since = 0, churned = 0;
};

std::string s_folder;
std::vector<Lake> s_lakes, s_streams, s_islands;   // (an island has no level)
bool s_sea = false;
float s_seaLevel = 0.0f;
std::vector<Pit> s_pits;
Fall s_falls[16];
Flight s_flights[16];
x86::sreg32 s_wetSince[16] = {}, s_sprayed[16] = {};
/* The ways cars went through the streams: straight stretches, the oldest used again. */
struct Wake
{
    x86::reg32 slot = 0;
    float from[2] = {}, to[2] = {}, strength = 0.0f;
    x86::sreg32 since = 0, last = 0;
    bool live = false;
};
constexpr float kWakeSeconds = 3.0f, kWakeAhead = 1.2f;       // how long one shows; its tip, before the car's middle
Wake s_wakes[8];
struct Box
{
    float at[3], a[2], b[2], halfA, halfB, high;
    bool known;   // to the opponents ("case")
    mutable x86::reg32 node = 0, of = 0;   // boxNode's, of a road of so many nodes (0: not looked for yet)
};
std::vector<Box> s_boxes;
/* A lane's quads, which no search along the road finds: whose they are, which one of that slice's, where. */
struct Cell
{
    x86::reg32 node, number;
    float x[4], z[4], low[2], high[2];
};
std::vector<Cell> s_cells;
constexpr float kCellGrid = 16.0f;
std::unordered_map<std::int64_t, std::vector<std::uint32_t>> s_cellsAt;   // by the square of the ground they lie over
struct Open { x86::sreg32 from, to; bool right; };
std::vector<Open> s_open;
std::unordered_map<x86::reg32, float> s_width;    // node * 2 + side
std::int64_t cellKey(int i, int j) { return (std::int64_t(i) << 32) ^ std::int64_t(std::uint32_t(j)); }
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
    s_streams.clear();
    s_islands.clear();
    s_pits.clear();
    std::fill(std::begin(s_falls), std::end(s_falls), Fall{});
    std::fill(std::begin(s_flights), std::end(s_flights), Flight{});
    s_boxes.clear();
    s_cells.clear();
    s_cellsAt.clear();
    s_open.clear();
    s_width.clear();
    s_smash.clear();
    s_surfaceWalls = s_sea = false;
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
        else if ((what == "box" || what == "case") && n.size() >= 10)
            s_boxes.push_back({ { n[0], n[1], n[2] }, { n[3], n[4] }, { n[5], n[6] }, n[7], n[8], n[9], what == "case" });
        else if (what == "open" && n.size() >= 3)
            s_open.push_back({ x86::sreg32(n[0]), x86::sreg32(n[1]), n[2] != 0.0f });
        else if (what == "width" && n.size() >= 3)
            s_width[x86::reg32(n[0]) * 2 + (n[1] != 0.0f ? 1 : 0)] = n[2];
        else if (what == "cell" && n.size() >= 10)
        {
            Cell cell{ x86::reg32(n[0]), x86::reg32(n[1]), {}, {}, { 1e9f, 1e9f }, { -1e9f, -1e9f } };
            for (std::size_t k = 0; k < 4; ++k)
            {
                cell.x[k] = n[2 + 2 * k];
                cell.z[k] = n[3 + 2 * k];
                cell.low[0] = SDL_min(cell.low[0], cell.x[k]), cell.high[0] = SDL_max(cell.high[0], cell.x[k]);
                cell.low[1] = SDL_min(cell.low[1], cell.z[k]), cell.high[1] = SDL_max(cell.high[1], cell.z[k]);
            }
            for (int i = int(std::floor(cell.low[0] / kCellGrid)); i <= int(std::floor(cell.high[0] / kCellGrid)); ++i)
                for (int j = int(std::floor(cell.low[1] / kCellGrid)); j <= int(std::floor(cell.high[1] / kCellGrid)); ++j)
                    s_cellsAt[cellKey(i, j)].push_back(std::uint32_t(s_cells.size()));
            s_cells.push_back(cell);
        }
        else if (what == "pit" && n.size() >= 6)
            s_pits.push_back({ n[0], n[3], n[4], n[5], x86::reg32(n[1]), x86::reg32(n[2]), n.size() > 6 ? n[6] : 0.0f });
        else if (what == "leap" && n.size() >= 11)
        {
            Pit pit{ n[0], n[5], n[6], n[7], 0, 0 };
            pit.free = true;
            std::copy(n.begin() + 1, n.begin() + 5, pit.lip);
            pit.rise = n[8];
            pit.again[0] = x86::sreg32(n[9]);
            pit.again[1] = x86::sreg32(n[10]);
            s_pits.push_back(pit);
        }
        else if (what == "sea" && !n.empty())
        {
            s_sea = true;
            s_seaLevel = n[0];
        }
        if (what == "island")
            n.insert(n.begin(), 0.0f);
        if ((what != "lake" && what != "stream" && what != "shallows" && what != "island") || n.size() < 7 || n.size() % 2 == 0)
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
        lake.shallows = what == "shallows";
        (what == "lake" ? s_lakes : what == "island" ? s_islands : s_streams).push_back(std::move(lake));
    }
    SDL_Log("[GROUND] %s: %zu lakes, %zu boxes, %zu signs that break, %zu islands, %zu jumps, %zu streams%s", path.c_str(), s_lakes.size(), s_boxes.size(), s_smash.size(),
            s_islands.size(), s_pits.size(), s_streams.size(),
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

/* Which of some closed lines a place is inside of, or nullptr. */
const Lake* insideOf(const std::vector<Lake>& lakes, float x, float z)
{
    if (s_flipped)
        x = -x;
    for (const Lake& lake : lakes)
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

/* The lake a place is over, or nullptr. */
const Lake* lakeAt(float x, float z) { return insideOf(s_lakes, x, z); }

/* The stream a car stands in, or nullptr. */
const Lake* streamOf(win32::WinApplication* app, x86::reg32 car)
{
    if (s_streams.empty())
        return nullptr;
    const Lake* stream = insideOf(s_streams, app->getMemory<float>(car + kCarCentre), app->getMemory<float>(car + kCarCentre + 8));
    const float under = app->getMemory<float>(car + kCarCentre + 4) - app->getMemory<float>(car + kCarHalfHigh);
    return stream && under < stream->level + kStreamOver && under > stream->level - 2.0f ? stream : nullptr;
}

/* A place across a jump: `along` from node `from` to node `to`, `across` from that line; how long it is, and which way. */
struct Leap
{
    float along, across, length, way[2];
};

Leap leapOf(win32::WinApplication* app, const Pit& pit, float x, float z)
{
    const x86::reg32 nodes = app->getMemory<x86::reg32>(kNodes);
    const auto fixed = [&](x86::reg32 node, x86::reg32 o) { return float(x86::sreg32(app->getMemory<x86::reg32>(nodes + node * kNodeSize + o))) / 65536.0f; };
    const float mirror = s_flipped ? -1.0f : 1.0f;
    const float ax = pit.free ? mirror * pit.lip[0] : fixed(pit.from, 0), az = pit.free ? pit.lip[1] : fixed(pit.from, 8);
    const float dx = (pit.free ? mirror * pit.lip[2] : fixed(pit.to, 0)) - ax, dz = (pit.free ? pit.lip[3] : fixed(pit.to, 8)) - az;
    Leap leap{};
    leap.length = SDL_max(std::hypot(dx, dz), 0.1f);
    leap.way[0] = dx / leap.length;
    leap.way[1] = dz / leap.length;
    leap.along = (x - ax) * leap.way[0] + (z - az) * leap.way[1];
    leap.across = (z - az) * leap.way[0] - (x - ax) * leap.way[1] + (s_flipped ? -pit.aside : pit.aside);
    return leap;
}

/* A car's tick at the jumps; false when the game stopped in its reset. */
bool pitStep(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, x86::sreg32 clock, x86::sreg32 ticks)
{
    const x86::reg32 slot = (car - kCars) / kCarSize;
    Fall& fall = s_falls[slot];
    const x86::reg32 count = app->getMemory<x86::reg32>(kNodeCount);
    const bool player = car == app->getMemory<x86::reg32>(kPlayerCar);
    const float dt = float(SDL_clamp(ticks, 0, 8)) / 64.0f;
    const auto value = [&](x86::reg32 o) -> float { return app->getMemory<float>(car + o); };
    const auto put = [&](x86::reg32 o, float v) { app->getMemory<float>(car + o) = v; };
    if (ticks < 0 || ticks > 64)
        fall = Fall{}, s_flights[slot] = Flight{};
    Flight& flight = s_flights[slot];
    for (const Pit& pit : s_pits)
    {
        if (pit.from >= count || pit.to >= count)
            continue;
        const Leap leap = leapOf(app, pit, value(kCarCentre), value(kCarCentre + 8));
        float speed = value(kCarVelocity) * leap.way[0] + value(kCarVelocity + 8) * leap.way[1];
        const float gone = speed > 0.0f ? leap.along : leap.length - leap.along;   // past the lip it comes to
        const bool there = std::fabs(leap.across) < pit.half && !fall.pit;
        if (there && gone > -kFlightEdge - kFlightNote && gone < -kFlightEdge && std::fabs(speed) > kFlightLeast)
        {
            if (flight.pit != &pit || flight.off)
            {
                flight.from[0] = gone;
                flight.from[1] = value(kCarCentre + 4);
            }
            flight.pit = &pit;
            flight.off = false;
            for (x86::reg32 k = 0; k < 3; ++k)
            {
                flight.v[k] = value(kCarVelocity + 4 * k);
                flight.spin[k] = value(kCarSpin + 4 * k);
            }
        }
        else if (flight.pit == &pit)
        {
            if (there && leap.along > -kFlightEdge && leap.along < leap.length + kFlightEdge)
            {
                if (!flight.off)
                {
                    // Up as steep as the ramp's last slice: the springs lag behind it, more one way than the other.
                    flight.off = true;
                    const x86::reg32 nodes = app->getMemory<x86::reg32>(kNodes);
                    const auto high = [&](x86::reg32 node) { return float(x86::sreg32(app->getMemory<x86::reg32>(nodes + (node + count) % count * kNodeSize + 4))) / 65536.0f; };
                    const float step = leap.length / float(SDL_max(1, x86::sreg32(pit.to) - x86::sreg32(pit.from)));
                    // A split's second road is not the nodes': there it is how steeply the car itself came up.
                    const float rise = pit.free ? pit.rise
                                     : pit.aside != 0.0f ? (value(kCarCentre + 4) - flight.from[1]) / SDL_max(gone - flight.from[0], 1.0f)
                                                         : (speed > 0.0f ? high(pit.from) - high(pit.from - 1) : high(pit.to) - high(pit.to + 1)) / step;
                    flight.v[1] = SDL_max(flight.v[1], SDL_clamp(rise, 0.0f, 0.3f) * std::fabs(speed));
                }
                static const bool traced = SDL_getenv("NFS_JUMP_TRACE") != nullptr;
                if (traced)
                    SDL_Log("[JUMP] car %u %.1f of %.1f m over, %.1f m/s, %.2f up, %.2f m over the lips, clock %d", unsigned(slot), double(gone),
                            double(leap.length), double(std::fabs(speed)), double(flight.v[1]), double(value(kCarCentre + 4) - value(kCarHalfHigh) - pit.level), int(clock));
                if (gone > 0.0f)
                    flight.v[1] -= kGravity * dt;
                for (x86::reg32 k = 0; k < 3; ++k)
                {
                    put(kCarVelocity + 4 * k, flight.v[k]);
                    if (std::fabs(value(kCarSpin + 4 * k) - flight.spin[k]) > 0.25f)
                        put(kCarSpin + 4 * k, flight.spin[k]);   // the wall's push, not the air's
                    flight.spin[k] = value(kCarSpin + 4 * k) * (1.0f - 0.6f * dt);
                }
                speed = flight.v[0] * leap.way[0] + flight.v[2] * leap.way[1];
            }
            else
                flight = Flight{};
        }
        const float under = pit.level - (value(kCarCentre + 4) - value(kCarHalfHigh));
        const bool over = leap.along > 0.0f && leap.along < leap.length && std::fabs(leap.across) < pit.half;
        if (!player && !fall.pit && std::fabs(leap.across) < 13.0f && std::fabs(speed) > 2.0f && under < 8.0f)
        {
            // The run up, as fast as clears it at the lip.
            const float left = speed > 0.0f ? -leap.along : leap.along - leap.length;
            const float want = std::sqrt(SDL_max(0.0f, pit.speed * pit.speed - 2.0f * kPitRun * left));
            if (left > -1.0f && left < 120.0f && std::fabs(speed) < want)
            {
                const float add = SDL_min(want - std::fabs(speed), 2.2f * kPitRun * dt) * (speed > 0.0f ? 1.0f : -1.0f);
                put(kCarVelocity, value(kCarVelocity) + leap.way[0] * add);
                put(kCarVelocity + 8, value(kCarVelocity + 8) + leap.way[1] * add);
            }
        }
        if (!fall.pit && over && under > 0.6f)
        {
            const float left = (speed > 0.0f ? leap.length - leap.along : leap.along) - kNose - kFaceClear - 6.0f * under / pit.deep;
            const bool hit = left < 0.0f;
            if (!hit && under < 5.0f)
                continue;
            fall.pit = &pit;
            flight = Flight{};
            fall.since = clock;
            fall.way = speed > 0.0f ? 1 : -1;
            for (x86::reg32 k = 0; k < 3; ++k)
                fall.v[k] = value(kCarVelocity + 4 * k);
            if (hit)
            {
                const float back = -1.22f * speed;                   // off the rock, a fifth of its speed
                fall.v[0] += leap.way[0] * back;
                fall.v[2] += leap.way[1] * back;
                fall.v[1] = SDL_min(fall.v[1], 0.0f);
                if (player)
                {
                    crashSoftJolt(app, car, SDL_max(std::fabs(speed), 12.0f), (clock & 1) ? 1.0f : -1.0f);
                    win32::forcefeedback::pulse(0.7f, 320);
                }
            }
            SDL_Log("[JUMP] car %u %s at node %u, %.1f m/s, %.1f m under the lip, clock %d", unsigned(slot), hit ? "hits the rock" : "falls",
                    unsigned(app->getMemory<x86::reg32>(car + 0x1c)), double(std::fabs(speed)), double(under), int(clock));
        }
        if (fall.pit != &pit)
            continue;
        // Off both faces, which lean apart towards the lips.
        const float clear = kNose + kFaceClear + 6.0f * SDL_clamp(under / pit.deep, 0.0f, 1.0f);
        const float to = SDL_clamp(leap.along, clear, SDL_max(leap.length - clear, clear));
        put(kCarCentre, value(kCarCentre) + leap.way[0] * (to - leap.along));
        put(kCarCentre + 8, value(kCarCentre + 8) + leap.way[1] * (to - leap.along));
        const float now = fall.v[0] * leap.way[0] + fall.v[2] * leap.way[1];
        if ((to > leap.along && now < 0.0f) || (to < leap.along && now > 0.0f))
        {
            fall.v[0] -= leap.way[0] * now;
            fall.v[2] -= leap.way[1] * now;
        }
        if (under < pit.deep - 4.0f)   // free of the ground's hold till the canyon's floor
        {
            fall.v[1] -= kGravity * dt;
            for (x86::reg32 k = 0; k < 3; ++k)
                put(kCarVelocity + 4 * k, fall.v[k]);
        }
        if (float(clock - fall.since) / 64.0f < kPitSeconds)
            continue;
        const x86::sreg32 nodes = x86::sreg32(count);
        const float step = leap.length / float(SDL_max(1, x86::sreg32(pit.to) - x86::sreg32(pit.from)));
        const x86::sreg32 back = x86::sreg32(kPitBack / step);
        const x86::sreg32 node = pit.free ? pit.again[fall.way > 0 ? 0 : 1] % nodes
                                          : ((fall.way > 0 ? x86::sreg32(pit.from) - back : x86::sreg32(pit.to) + back) % nodes + nodes) % nodes;
        const x86::reg32 kept[] = { cpu.eax, cpu.ebx, cpu.ecx, cpu.edx, cpu.esi, cpu.edi };
        if (!placeOnRoad(app, cpu, car, node, fall.way))
            return false;
        cpu.eax = kept[0];
        cpu.ebx = kept[1];
        cpu.ecx = kept[2];
        cpu.edx = kept[3];
        cpu.esi = kept[4];
        cpu.edi = kept[5];
        SDL_Log("[JUMP] car %u put back at node %d", unsigned(slot), int(node));
        fall = Fall{};
        return true;
    }
    return true;
}

/* The stretch of water a car opens: the last one goes on while the car goes straight, or a new one starts at its end. */
void wakeStep(x86::reg32 slot, const float at[3], const float v[3], float speed, x86::sreg32 clock)
{
    const float x = at[0] + v[0] / speed * kWakeAhead, z = at[2] + v[2] / speed * kWakeAhead;
    Wake* last = nullptr;
    Wake* oldest = &s_wakes[0];
    for (Wake& wake : s_wakes)
    {
        if (wake.live && wake.slot == slot && clock >= wake.last && clock - wake.last < 12 && (!last || wake.last > last->last || wake.since > last->since))
            last = &wake;
        if (!wake.live || (oldest->live && wake.last < oldest->last))
            oldest = &wake;
    }
    const float strength = SDL_clamp(0.55f + speed / 35.0f, 0.55f, 1.0f);
    if (last && std::hypot(x - last->to[0], z - last->to[1]) > 6.0f)      // put somewhere else: a reset
        last = nullptr;
    if (last)
    {
        const float dx = last->to[0] - last->from[0], dz = last->to[1] - last->from[1], length = std::hypot(dx, dz);
        if (length < 1.5f || dx * v[0] + dz * v[2] > 0.985f * length * speed)     // within 10 degrees
        {
            last->to[0] = x;
            last->to[1] = z;
            last->last = clock;
            last->strength = SDL_max(last->strength, strength);
            return;
        }
    }
    Wake next;
    next.slot = slot;
    next.from[0] = last ? last->to[0] : x;
    next.from[1] = last ? last->to[1] : z;
    next.since = last ? last->last : clock;
    next.to[0] = x;
    next.to[1] = z;
    next.last = clock;
    next.strength = strength;
    next.live = true;
    *oldest = next;
}

/* A car's tick in the streams: the water it throws up. */
void streamStep(win32::WinApplication* app, x86::reg32 car, x86::sreg32 clock)
{
    const x86::reg32 slot = (car - kCars) / kCarSize;
    const Lake* stream = streamOf(app, car);
    if (!stream)
    {
        s_wetSince[slot] = 0;
        return;
    }
    float at[3], v[3];
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        at[k] = app->getMemory<float>(car + kCarCentre + 4 * k);
        v[k] = app->getMemory<float>(car + kCarVelocity + 4 * k);
    }
    const float speed = std::hypot(v[0], v[2]);
    if (speed > 1.0f)
        wakeStep(slot, at, v, speed, clock);
    if (speed < 2.5f)
        return;
    const bool first = s_wetSince[slot] == 0;
    if (first)
        s_wetSince[slot] = SDL_max(clock, 1);
    if (!first && clock >= s_sprayed[slot] && clock - s_sprayed[slot] < 4)
        return;
    s_sprayed[slot] = clock;
    const float strength = SDL_clamp(speed / 40.0f, 0.08f, 1.0f);
    if (first)
        throwSplash(at, v, stream->level, 0.4f * strength);
    throwWash(at, v, stream->level, strength);
    if (first && car == app->getMemory<x86::reg32>(kPlayerCar))
    {
        splashSound(0.35f + 0.6f * strength);
        win32::forcefeedback::pulse(0.12f + 0.15f * strength, 180);
        SDL_Log("[STREAM] the player's car in at %.1f m/s, clock %d", double(speed), int(clock));
    }
}

}  // namespace

/* The ways cars went through the streams lately, for the water's shader (glide2x::waterWakes). */
int streamWakes(win32::WinApplication* app, float out[8][8])
{
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    int count = 0;
    for (Wake& wake : s_wakes)
    {
        if (!wake.live)
            continue;
        if (clock < wake.last || float(clock - wake.last) / 64.0f > kWakeSeconds)
        {
            wake.live = false;
            continue;
        }
        const float all[8] = { wake.from[0], wake.from[1], wake.to[0], wake.to[1], float(clock - wake.since) / 64.0f,
                               float(clock - wake.last) / 64.0f, wake.strength, 0.0f };
        std::copy(std::begin(all), std::end(all), out[count++]);
    }
    return count;
}

/* Whether a car stands in a stream (native_surface.cpp). */
bool streamUnder(win32::WinApplication* app, x86::reg32 car)
{
    known(app);
    return streamOf(app, car) != nullptr;
}

/* ... and whether that is water it drives through, not a stream over the road. */
bool shallowsUnder(win32::WinApplication* app, x86::reg32 car)
{
    const Lake* stream = streamOf(app, car);
    return stream && stream->shallows;
}

/* The speed an opponent at `node` must have for a jump ahead of it, or 0 (native_ai_brain.cpp). */
float groundJumpSpeed(win32::WinApplication* app, x86::sreg32 node)
{
    known(app);
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    const bool backwards = app->getMemory<x86::reg32>(0x6fd4c0) != 0;
    for (const Pit& pit : s_pits)
    {
        if (pit.aside != 0.0f || pit.free)   // a short cut's: the opponents' road goes round it
            continue;
        const x86::sreg32 left = ((backwards ? node - x86::sreg32(pit.to) : x86::sreg32(pit.from) - node) % count + count) % count;
        if (left <= 28 || left >= count - 8)
            return pit.speed * 1.12f;
    }
    return 0.0f;
}

bool groundKeeps(win32::WinApplication* app, float x, float z);   // below

/* Whether a place is where lanes go off the road (ground.txt's cells): what stops a car there is the edges alone (groundEdge).
 * The game's search for the ground under a corner goes from slice to slice, and where a lane's quads belong to others than the
 * road's beside them it finds none -- which counts as a wall: nobody sees it, and it is there one way and not the other. */
bool laneNear(float x, float z)
{
    return !s_cells.empty() && s_cellsAt.count(cellKey(int(std::floor((s_flipped ? -x : x) / kCellGrid)), int(std::floor(z / kCellGrid)))) != 0;
}

/* sub_430350 (eax: a car, edx: the polygon a corner of it is over): whether that
 * is a wall, by its surface alone. */
bool groundWall(win32::WinApplication* app, x86::CPU& cpu)
{
    known(app);
    if (!s_surfaceWalls)
        return false;
    if (laneNear(app->getMemory<float>(cpu.eax + kCarCentre), app->getMemory<float>(cpu.eax + kCarCentre + 8)))
    {
        cpu.eax = 0;
        cpu.esp += 4;   // ret
        return true;
    }
    const x86::reg32 polygon = cpu.edx;
    const x86::reg32 record = app->getMemory<x86::reg32>(polygon + 0x18);   // as sub_4207e0 has it
    bool wall = app->getMemory<x86::reg32>(polygon + 0x14) == 0 || record == 0 || app->getMemory<x86::reg32>(polygon + 0x6c) != 0;
    if (!wall)
    {
        const x86::reg8 surface = app->getMemory<x86::reg8>(record + 1) & 0x3f;
        wall = surface == 0 || surface == 0xe;
    }
    if (wall && !s_cells.empty() && app->getMemory<x86::reg32>(polygon + 0x6c) != 0)
        wall = false;   // nothing found under the corner: past the edge, which groundHold sees to (the second roads there are 70 m off their nodes)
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
    if (SDL_getenv("NFS_WALL_TRACE") && wall && cpu.eax == app->getMemory<x86::reg32>(kPlayerCar))
    {
        const auto w = [&](x86::reg32 o) { return app->getMemory<x86::reg32>(polygon + o); };
        const auto f = [&](x86::reg32 o) { return double(x86::sreg32(w(o))) / 65536.0; };
        SDL_Log("[WALL] poly %x: 10 %x 14 %x rec %x 6c %x 70 %x surf %x; (%.1f %.1f)(%.1f %.1f)(%.1f %.1f)(%.1f %.1f) car %.1f %.1f", unsigned(polygon), unsigned(w(0x10)), unsigned(w(0x14)), unsigned(record), unsigned(w(0x6c)), unsigned(w(0x70)),
                record ? unsigned(app->getMemory<x86::reg8>(record + 1)) : 0u, f(0x28), f(0x30), f(0x34), f(0x3c), f(0x40), f(0x48), f(0x4c), f(0x54), double(app->getMemory<float>(cpu.eax + kCarCentre)), double(app->getMemory<float>(cpu.eax + kCarCentre + 8)));
    }
    cpu.eax = wall ? 1 : 0;
    cpu.esp += 4;   // ret
    return true;
}

/* sub_41f330's top (eax: a place, edx: the state of the search): the ground under a place no slice near by has.  The game
 * looks in the slices about the nearest node; a lane's quads (tools/port_city_lanes.py) can be any slice's.  It is found by
 * its place, and the game's own search is run again from the quad itself: that one looks at it first, and fills the state. */
bool groundLane(win32::WinApplication* app, x86::CPU& cpu)
{
    if (s_cells.empty())
        return false;
    known(app);
    const x86::reg32 at = cpu.eax, state = cpu.edx;
    const float place = float(x86::sreg32(app->getMemory<x86::reg32>(at))) / 65536.0f, z = float(x86::sreg32(app->getMemory<x86::reg32>(at + 8))) / 65536.0f;
    const float x = s_flipped ? -place : place;
    const auto here = s_cellsAt.find(cellKey(int(std::floor(x / kCellGrid)), int(std::floor(z / kCellGrid))));
    if (here == s_cellsAt.end())
        return false;
    for (const std::uint32_t i : here->second)
    {
        const Cell& cell = s_cells[i];
        if (x < cell.low[0] || x > cell.high[0] || z < cell.low[1] || z > cell.high[1])
            continue;
        bool in = true;
        for (int k = 0; k < 4 && in; ++k)
        {
            const int e = (k + 1) & 3;
            in = (cell.x[e] - cell.x[k]) * (z - cell.z[k]) - (cell.z[e] - cell.z[k]) * (x - cell.x[k]) <= 0.002f;
        }
        if (!in)
            continue;
        const x86::reg32 kept[] = { cpu.eax, cpu.ebx, cpu.ecx, cpu.edx, cpu.esi, cpu.edi, cpu.ebp }, node = app->getMemory<x86::reg32>(state + 0x10);
        app->getMemory<x86::reg32>(state + 0x10) = cell.node;
        app->getMemory<x86::reg32>(state + 0x70) = cell.number;
        app->getMemory<x86::reg32>(state + 0x6c) = 0;
        if (!guest::call(app, cpu, kGroundSearch))
            return false;
        const bool found = cpu.eax != 0;
        cpu.ebx = kept[1], cpu.ecx = kept[2], cpu.edx = kept[3], cpu.esi = kept[4], cpu.edi = kept[5], cpu.ebp = kept[6];
        if (found)
        {
            cpu.eax = 1;
            cpu.esp += 4;   // ret
            return true;
        }
        cpu.eax = kept[0];
        app->getMemory<x86::reg32>(state + 0x10) = node;
    }
    return false;
}

/* Where the walls are the driven ground's edges, that edge as the wall a corner is
 * past: the line through the nodes' wall distances, which the track has where its
 * driven ground ends.  The game takes the edge of the one polygon the car's middle is
 * over, and only if nothing can be driven on past it; a corner two polygons away --
 * a strip narrower than half a car lies between -- has none that counts, and the
 * wall's way out is then from the corner to the car's middle: against its way.  A car
 * sliding along was stopped and turned round by it.
 * `at`: the corner; `out`: the way back to the road, level; `deep`: how far past the
 * line it is, under 0 inside it.  False on a track without them.
 *
 * Where the nearest place of the edge is a corner of it, two pieces are as near, and only the
 * one that faces the place more squarely says which side of the wall it is on: the other's line,
 * run on past its end, can cross the road.  Raceway #2's edge steps 27 m in at node 1532 (the
 * lake's shore ends), and that step's line was a wall nobody saw across the road (2026-12-26). */
constexpr float kSameCorner = 1e-3f;   // of the square of the distance: two pieces this alike meet at the place's nearest corner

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
        const x86::sreg32 from = (k % count + count) % count;
        if (std::any_of(s_open.begin(), s_open.end(), [&](const Open& o) { return o.right == (right != s_flipped) && from >= o.from && from < o.to; }))
            continue;
        const Slice a = slice(k), b = slice(k + 1);
        const float wa = right ? a.right : -a.left, wb = right ? b.right : -b.left;
        const float ax = a.x + a.rx * wa, az = a.z + a.rz * wa, dx = b.x + b.rx * wb - ax, dz = b.z + b.rz * wb - az;
        const float length2 = dx * dx + dz * dz;
        if (length2 < 0.01f)
            continue;
        const float t = SDL_clamp(((at[0] - ax) * dx + (at[2] - az) * dz) / length2, 0.0f, 1.0f);
        const float ox = at[0] - ax - dx * t, oz = at[2] - az - dz * t, off = ox * ox + oz * oz;
        const float alike = kSameCorner * (1.0f + off);
        if (off >= best + alike)
            continue;
        float nx = -dz, nz = dx;
        if (nx * (a.x - ax) + nz * (a.z - az) < 0.0f)
        {
            nx = -nx;
            nz = -nz;
        }
        const float length = std::sqrt(length2);
        nx /= length;
        nz /= length;
        const float past = -((at[0] - ax) * nx + (at[2] - az) * nz);
        if (off > best - alike && std::fabs(past) <= std::fabs(deep))
            continue;   // the same corner, seen more from its side
        best = SDL_min(best, off);
        out[0] = nx;
        out[1] = nz;
        deep = past;
    }
    // The rock between two roads, where that is nearer: out of it, whichever side of it the corner is.
    const float x = s_flipped ? -at[0] : at[0], z = at[2];
    for (const Lake& island : s_islands)
    {
        if (x < island.low[0] - 6.0f || x > island.high[0] + 6.0f || z < island.low[1] - 6.0f || z > island.high[1] + 6.0f)
            continue;
        const std::vector<float>& s = island.shore;
        const bool in = insideOf(s_islands, at[0], at[2]) == &island;
        float near = 36.0f, ex = 0.0f, ez = 0.0f;
        for (std::size_t i = 0, j = s.size() - 2; i < s.size(); j = i, i += 2)
        {
            const float dx = s[i] - s[j], dz = s[i + 1] - s[j + 1], length2 = dx * dx + dz * dz;
            if (length2 < 0.01f)
                continue;
            const float t = SDL_clamp(((x - s[j]) * dx + (z - s[j + 1]) * dz) / length2, 0.0f, 1.0f);
            const float ox = s[j] + dx * t - x, oz = s[j + 1] + dz * t - z, off = ox * ox + oz * oz;   // to the line
            if (off < near)
            {
                near = off;
                ex = ox;
                ez = oz;
            }
        }
        const float off = std::sqrt(near);
        if (near >= 36.0f || (!in && best < 1e8f && deep > -off))
            continue;
        const float sign = (in ? 1.0f : -1.0f) / SDL_max(off, 1e-3f);
        if (off < 1e-3f)
            continue;
        out[0] = ex * sign * (s_flipped ? -1.0f : 1.0f);
        out[1] = ez * sign;
        deep = in ? off : -off;
        return true;
    }
    return best < 1e8f;
}

/* How far a node's wall is, for the opponents: the road's own edge where a lane goes off it. */
float groundRoadWall(win32::WinApplication* app, x86::reg32 record, bool right)
{
    if (!s_width.empty())
    {
        const auto own = s_width.find((record - app->getMemory<x86::reg32>(kNodes)) / kNodeSize * 2 + (right != s_flipped ? 1 : 0));
        if (own != s_width.end())
            return own->second;
    }
    return float(x86::sreg32(app->getMemory<x86::reg32>(record + (right ? 0x20 : 0x1c)))) / 65536.0f;
}

/* Whether this track's walls are its driven ground's edges.  sub_4304b0 is then run every
 * tick (0x431237 in sub_4311d0): the game runs it only while the polygon under the car's
 * middle has 0x80 in its surface, which the added tracks' ground beside the road has not --
 * a car sliding along there had only the scenery's faces to stop it, and went into the
 * rock by up to 2 m (2026-12-25). */
bool groundWalled(win32::WinApplication* app)
{
    known(app);
    return s_surfaceWalls;
}

/* Before sub_4304b0 (wallTest, native_effects.cpp): the car set back so that no corner of
 * its box is more than kTouching past the wall.  The game handles the first corner it finds,
 * and a turned car has another one deeper.  The deepest is taken first, and again, as one
 * corner's way out can leave another's in.  Whether it was; then `corner` is where the last
 * one taken stands now, `normal` the way out of the wall there and `kind` the wall's (the
 * node's, sub_4304b0's 0x4xxxx): the hit, which wallTest gives the game. */
bool groundHold(win32::WinApplication* app, x86::reg32 car, float corner_[3], float normal[3], x86::reg32& kind)
{
    constexpr float kTouching = 0.02f, kDeepest = 3.0f;   // m; deeper than a car can get in is no wall of its own
    if (!groundWalled(app))
        return false;
    const auto value = [&](x86::reg32 o) { return float(app->getMemory<float>(car + o)); };
    const float hw = value(0x114), hl = value(0x11c);
    float at[3] = { value(kCarCentre), value(kCarCentre + 4), value(kCarCentre + 8) }, out[2] = {}, deep = 0.0f;
    if (groundKeeps(app, at[0], at[2]) || !groundEdge(app, car, at, out, deep) || deep > 0.0f || deep < -std::hypot(hw, hl) - 1.0f)
        return false;   // over a jump's canyon, outside altogether (the reset's), or well clear
    bool moved = false;
    for (int turn = 0; turn < 3; ++turn)
    {
        float most = kTouching, way[2] = {};
        for (int k = 0; k < 4; ++k)
        {
            const float side = k & 1 ? hw : -hw, front = k & 2 ? hl : -hl;
            float corner[3];
            for (x86::reg32 i = 0; i < 3; ++i)
                corner[i] = at[i] + value(0xc0 + 4 * i) * side + value(0xd8 + 4 * i) * front;
            if (groundEdge(app, car, corner, out, deep) && deep > most && deep < kDeepest)
            {
                most = deep;
                way[0] = out[0];
                way[1] = out[1];
                SDL_memcpy(corner_, corner, sizeof corner);
            }
        }
        if (most <= kTouching)
            break;
        const float back = most - kTouching * 0.5f;
        at[0] += way[0] * back;
        at[2] += way[1] * back;
        corner_[0] += way[0] * back;
        corner_[2] += way[1] * back;
        normal[0] = way[0];
        normal[1] = 0.0f;
        normal[2] = way[1];
        moved = true;
    }
    if (!moved)
        return false;
    if (SDL_getenv("NFS_WALL_TRACE") && car == app->getMemory<x86::reg32>(kPlayerCar))
        SDL_Log("[HOLD] corner %.2f %.2f normal %.2f %.2f node %u", double(corner_[0]), double(corner_[2]), double(normal[0]), double(normal[2]), unsigned(app->getMemory<x86::reg32>(car + 0x1c)));
    const x86::reg32 node = app->getMemory<x86::reg32>(kNodes) + app->getMemory<x86::reg32>(car + 0x1c) * kNodeSize;
    const x86::reg32 kinds = app->getMemory<x86::reg8>(node + 0xe);
    const float across = normal[0] * float(x86::sreg8(app->getMemory<x86::reg8>(node + 0x18))) + normal[2] * float(x86::sreg8(app->getMemory<x86::reg8>(node + 0x1a)));
    kind = 0x40000u | (across > 0.0f ? kinds & 0xf : kinds >> 4);   // out of the wall to the right: the left one's
    app->getMemory<float>(car + kCarCentre) = at[0];
    app->getMemory<float>(car + kCarCentre + 8) = at[2];
    return true;
}

/* The node a box is nearest to. */
x86::reg32 boxNode(win32::WinApplication* app, const Box& box)
{
    const x86::reg32 nodes = app->getMemory<x86::reg32>(kNodes), count = app->getMemory<x86::reg32>(kNodeCount);
    if (count && box.of == count)
        return box.node;
    const float x = (s_flipped ? -1.0f : 1.0f) * box.at[0];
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
    box.node = nearest;
    box.of = count;
    return nearest;
}

/* A box's corner (i, j: -1 or 1 along its two ways), `up` over its foot. */
std::array<float, 3> boxCorner(const Box& box, float i, float j, float up)
{
    const float way = s_flipped ? -1.0f : 1.0f;
    return { way * (box.at[0] + box.a[0] * box.halfA * i + box.b[0] * box.halfB * j), box.at[1] + up,
             box.at[2] + box.a[1] * box.halfA * i + box.b[1] * box.halfB * j };
}

constexpr float kRound[5][2] = { { -1, -1 }, { 1, -1 }, { 1, 1 }, { -1, 1 }, { -1, -1 } };

/* The boxes nearest to node numbers first to last: each one's four walls, their corners. */
void groundBoxes(win32::WinApplication* app, x86::reg32 first, x86::reg32 last, std::vector<std::array<std::array<float, 3>, 4>>& walls)
{
    known(app);
    for (const Box& box : s_boxes)
    {
        const x86::reg32 nearest = boxNode(app, box);
        if (nearest < first || nearest > last)
            continue;
        for (int k = 0; k < 4; ++k)
            walls.push_back({ boxCorner(box, kRound[k][0], kRound[k][1], -1.0f), boxCorner(box, kRound[k + 1][0], kRound[k + 1][1], -1.0f),
                              boxCorner(box, kRound[k + 1][0], kRound[k + 1][1], box.high), boxCorner(box, kRound[k][0], kRound[k][1], box.high) });
    }
}

/* Of those the ones the opponents are to steer round: each one's foot, its four corners. */
void groundCases(win32::WinApplication* app, x86::reg32 first, x86::reg32 last, std::vector<std::array<std::array<float, 3>, 4>>& feet)
{
    known(app);
    for (const Box& box : s_boxes)
    {
        if (!box.known)
            continue;
        const x86::reg32 nearest = boxNode(app, box);
        if (nearest >= first && nearest <= last)
            feet.push_back({ boxCorner(box, -1, -1, 0.0f), boxCorner(box, 1, -1, 0.0f), boxCorner(box, 1, 1, 0.0f), boxCorner(box, -1, 1, 0.0f) });
    }
}

/* Whether the race's track has any of those. */
bool groundCased(win32::WinApplication* app)
{
    known(app);
    return std::any_of(s_boxes.begin(), s_boxes.end(), [](const Box& box) { return box.known; });
}

/* Whether what stands at a place is this file's own to stop a car: a jump's canyon (pitStep), a split's rock
 * (groundEdge).  Not a wall of the scenery's then (native_objects.cpp's sceneryOf). */
bool groundKeeps(win32::WinApplication* app, float x, float z)
{
    known(app);
    for (const Pit& pit : s_pits)
    {
        const Leap leap = leapOf(app, pit, x, z);
        if (leap.along > -1.5f && leap.along < leap.length + 1.5f && std::fabs(leap.across) < pit.half)
            return true;
    }
    return insideOf(s_islands, x, z) != nullptr;
}

/* Whether the race's track stands in the open sea, and at what height that is (ground.txt's "sea"). */
bool trackSea(win32::WinApplication* app, float& level)
{
    known(app);
    level = s_seaLevel;
    return s_sea;
}

/* Whether the race's world is mirrored: x the other way round from the track as made (props.txt's places). */
bool worldFlipped(win32::WinApplication* app)
{
    known(app);
    return s_flipped;
}

/* Whether a sign (its global number) breaks: 0 not, 1 a road sign, 2 a wooden board. */
int groundSmash(win32::WinApplication* app, x86::reg32 global)
{
    known(app);
    const auto it = s_smash.find(global);
    return it == s_smash.end() ? 0 : it->second ? 2 : 1;
}

/* Whether a car is in a lake, or fallen into a canyon: its speed is not to be given back. */
bool lakeHolds(x86::reg32 car)
{
    return car >= kCars && car < kCars + kMostCars * kCarSize
           && (s_baths[(car - kCars) / kCarSize].in || s_falls[(car - kCars) / kCarSize].pit);
}

/* A car's tick; false when the game stopped in its reset. */
bool lakeStep(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car)
{
    if (!setting() || car < kCars || car >= kCars + kMostCars * kCarSize)
        return true;
    known(app);
    if (s_lakes.empty() && s_pits.empty() && s_streams.empty())
        return true;
    const x86::reg32 slot = (car - kCars) / kCarSize;
    if (const char* test = SDL_getenv("NFS_GROUND_TEST"); test && car == app->getMemory<x86::reg32>(kPlayerCar))
    {
        /* Test only: "node across x z speed", more of them after a ';': every 3 s of the
         * clock from the 9th (the race is on) the player's car is put that far to the right of
         * the node, at that speed towards (x, z), each in turn; a sixth number: how many
         * degrees its nose is turned from the way it goes, for a slide; a seventh: its height (a bridge). */
        static unsigned turn = 0;
        static x86::sreg32 next = 0;
        const x86::sreg32 now = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
        unsigned node = 0;
        float across = 0.0f, x = 0.0f, z = 0.0f, speed = 0.0f, turned = 0.0f, high = 0.0f;
        if (now < 64)
            next = 9 * 64;
        const char* one = test;
        for (unsigned k = 0, count = 1 + unsigned(std::count(test, test + SDL_strlen(test), ';')); k < turn % count; ++k)
            one = SDL_strchr(one, ';') + 1;
        if (now >= next && next && SDL_sscanf(one, "%u %f %f %f %f %f %f", &node, &across, &x, &z, &speed, &turned, &high) >= 5)
        {
            next = now + x86::sreg32((SDL_getenv("NFS_GROUND_TEST_SECONDS") ? SDL_atof(SDL_getenv("NFS_GROUND_TEST_SECONDS")) : 3.0) * 64.0);
            ++turn;
            const x86::reg32 record = app->getMemory<x86::reg32>(kNodes) + node * kNodeSize;
            const auto fixed = [&](x86::reg32 k) { return float(x86::sreg32(app->getMemory<x86::reg32>(record + k))) / 65536.0f; };
            const auto side = [&](x86::reg32 k) { return float(x86::sreg8(app->getMemory<x86::reg8>(record + 0x18 + k))) / 128.0f; };
            const float from[3] = { fixed(0) + side(0) * across, high != 0.0f ? high : fixed(4) + 0.6f, fixed(8) + side(2) * across };
            const float length = SDL_max(std::hypot(x - from[0], z - from[2]), 0.1f), fx = (x - from[0]) / length, fz = (z - from[2]) / length;
            const float set[] = { from[0], from[1], from[2], fx * speed, 0.0f, fz * speed };
            for (x86::reg32 k = 0; k < 6; ++k)
                app->getMemory<float>(car + kCarCentre + 4 * k) = set[k];
            const float c = std::cos(turned * 0.0174533f), n = std::sin(turned * 0.0174533f), hx = fx * c + fz * n, hz = fz * c - fx * n;
            const float way[] = { hz, 0.0f, -hx, 0.0f, 1.0f, 0.0f, hx, 0.0f, hz };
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
    if (!pitStep(app, cpu, car, clock, ticks))
        return false;
    streamStep(app, car, clock);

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
    if (static const bool traced = SDL_getenv("NFS_WALL_TRACE") != nullptr; traced && player_ && s_surfaceWalls)
    {
        // How far each corner of its box is past the wall (front left, front right, back right, back left).
        const float hw = app->getMemory<float>(car + 0x114), hl = app->getMemory<float>(car + 0x11c);
        float past[4] = {}, most = 0.0f;
        for (int k = 0; k < 4; ++k)
        {
            const float side = k == 0 || k == 3 ? -hw : hw, front = k < 2 ? hl : -hl;
            float corner[3], out[2], deep = -99.0f;
            for (x86::reg32 i = 0; i < 3; ++i)
                corner[i] = at[i] + app->getMemory<float>(car + 0xc0 + 4 * i) * side + app->getMemory<float>(car + 0xd8 + 4 * i) * front;
            if (groundEdge(app, car, corner, out, deep))
                past[k] = deep;
            most = SDL_max(most, past[k]);
        }
        if (most > 0.0f)
            SDL_Log("[WALL] t %d the box's corners %.2f %.2f %.2f %.2f m past the wall (box %.2f x %.2f), %.1f m/s, slice %x", int(clock), double(past[0]), double(past[1]),
                    double(past[2]), double(past[3]), double(2.0f * hw), double(2.0f * hl), double(std::hypot(v[0], v[2])), unsigned(app->getMemory<x86::reg32>(car + 0x188)));
    }
    const Lake* lake = lakeAt(at[0], at[2]);
    if (!lake || at[1] > lake->level + 1.5f)
    {
        bath = Bath{};
        return true;
    }
    const bool player = car == app->getMemory<x86::reg32>(kPlayerCar);
    if (!bath.in)
    {
        if (at[1] - app->getMemory<float>(car + kCarHalfHigh) > lake->level - kUnder)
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
    const float keep = std::exp(-(kHold + kHoldFast * std::hypot(v[0], v[2])) * dt), keepSpin = std::exp(-kHoldSpin * dt);
    v[0] *= keep;
    v[2] *= keep;
    if (seconds > kPlunge)
        v[1] = SDL_max(v[1], -kSink);
    v[1] = SDL_min(v[1], kRise);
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

/* The main view's camera (its place, then its axes: right, up, forward) over a jump's canyon.  The
 * game's keeps its height over the ground under it, so over the drop it went down there and looked up
 * at the car's floor.  While the player's car flies, it stays where it was from the car before the lip;
 * once the car has fallen it stands over the lip and looks after it.  `moved`: how far the car is drawn
 * from where it is, which the caller adds to the camera's place. */
void pitCamera(win32::WinApplication* app, x86::reg32 camera, x86::reg32 car, const float moved[3])
{
    static float s_from[3] = {}, s_axes[9] = {}, s_stand[3] = {}, s_ease = 0.0f;
    static bool s_known = false, s_fallen = false;
    static Uint64 s_was = 0;
    if (s_pits.empty() || car < kCars || car >= kCars + kMostCars * kCarSize)
        return;
    const Uint64 now = SDL_GetTicksNS();
    const float seconds = SDL_min(float(now - s_was) * 1e-9f, 0.1f);
    s_was = now;
    const x86::reg32 slot = (car - kCars) / kCarSize;
    const Pit* fallen = s_falls[slot].pit;
    float at[3], off[3], axes[9];
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        at[k] = app->getMemory<float>(car + kCarCentre + 4 * k) - moved[k];
        off[k] = app->getMemory<float>(camera + 4 * k) - at[k];
    }
    for (x86::reg32 k = 0; k < 9; ++k)
        axes[k] = app->getMemory<float>(camera + 0xc + 4 * k);
    const float distance = std::sqrt(off[0] * off[0] + off[1] * off[1] + off[2] * off[2]);
    bool over = false;
    for (const Pit& pit : s_pits)
    {
        const Leap leap = leapOf(app, pit, at[0], at[2]);
        // From the first lip until the camera behind it is over the ground again, whichever way.
        const float speed = app->getMemory<float>(car + kCarVelocity) * leap.way[0] + app->getMemory<float>(car + kCarVelocity + 8) * leap.way[1];
        const float before = speed > 0.0f ? 1.0f : 14.0f, after = speed > 0.0f ? 14.0f : 1.0f;
        over = over || (leap.along > -before && leap.along < leap.length + after && std::fabs(leap.across) < pit.half);
    }
    if (!over && !fallen)
    {
        s_fallen = false;
        if (s_ease <= 0.0f || distance > 15.0f)
        {
            s_ease = 0.0f;
            s_known = distance > 3.0f && distance < 15.0f && off[1] > 0.5f;   // a chase camera, where it belongs
            std::copy(off, off + 3, s_from);
            std::copy(axes, axes + 9, s_axes);
            return;
        }
        s_ease = SDL_max(0.0f, s_ease - seconds * 2.0f);     // and back to the game's own
    }
    else
        s_ease = 1.0f;
    if (!s_known)
        return;
    if (fallen)
    {
        if (!s_fallen)
        {
            for (int k = 0; k < 3; ++k)
                s_stand[k] = at[k] + s_from[k];
            s_fallen = true;
        }
        // To the lip it came over, which looks at the far rock rather than straight down.
        const Leap leap = leapOf(app, *fallen, at[0], at[2]);
        const float edge = (s_falls[slot].way > 0 ? -2.0f : leap.length + 2.0f) - leap.along;
        const float to[3] = { at[0] + leap.way[0] * edge, fallen->level + 3.2f, at[2] + leap.way[1] * edge };
        const float share = 1.0f - std::exp(-seconds * 5.0f);
        for (int k = 0; k < 3; ++k)
            s_stand[k] += (to[k] - s_stand[k]) * share;
        float look[3] = { at[0] - s_stand[0], at[1] - s_stand[1], at[2] - s_stand[2] };
        look[1] = SDL_max(look[1], -1.0f * std::hypot(look[0], look[2]));   // 45 degrees down at most
        const float length = SDL_max(std::sqrt(look[0] * look[0] + look[1] * look[1] + look[2] * look[2]), 0.1f);
        for (float& v : look)
            v /= length;
        // Its right, level, on the side the game has it; its up square to both.
        const float flat = SDL_max(std::hypot(look[0], look[2]), 1e-3f);
        float right[3] = { look[2] / flat, 0.0f, -look[0] / flat };
        if (right[0] * s_axes[0] + right[2] * s_axes[2] < 0.0f)
            right[0] = -right[0], right[2] = -right[2];
        float up[3] = { look[1] * right[2] - look[2] * right[1], look[2] * right[0] - look[0] * right[2], look[0] * right[1] - look[1] * right[0] };
        const float sign = up[1] < 0.0f ? -1.0f : 1.0f;
        for (x86::reg32 k = 0; k < 3; ++k)
        {
            app->getMemory<float>(camera + 4 * k) = s_stand[k] - moved[k];
            app->getMemory<float>(camera + 0xc + 4 * k) = right[k];
            app->getMemory<float>(camera + 0x18 + 4 * k) = up[k] * sign;
            app->getMemory<float>(camera + 0x24 + 4 * k) = look[k];
        }
        return;
    }
    const float ease = s_ease * s_ease * (3.0f - 2.0f * s_ease);
    for (x86::reg32 k = 0; k < 3; ++k)
        app->getMemory<float>(camera + 4 * k) = at[k] + off[k] + (s_from[k] - off[k]) * ease;
    for (int row = 0; row < 3; ++row)
    {
        float v[3], length = 0.0f;
        for (int k = 0; k < 3; ++k)
        {
            v[k] = axes[row * 3 + k] + (s_axes[row * 3 + k] - axes[row * 3 + k]) * ease;
            length += v[k] * v[k];
        }
        length = SDL_max(std::sqrt(length), 1e-3f);
        for (int k = 0; k < 3; ++k)
            app->getMemory<float>(camera + 0xc + 4 * x86::reg32(row * 3 + k)) = v[k] / length;
    }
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
