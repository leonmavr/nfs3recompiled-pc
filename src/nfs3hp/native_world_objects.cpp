#include <nfs3hp.h>
#include "native_time_of_day.h"
#include "native_track_imports.h"
#include <lib/file.h>
#include <lib/forcefeedback.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <array>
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
 * break-apart animation aligned with the car's travel direction.
 *
 * A track's own (props.txt in its folder; Raceway #3's is written by
 * tools/build_desert_track.py): what the game's track files have no room for or
 * cannot reach, drawn by the renderer from its own models, however far.  A line each,
 * places in the track's own world (a mirrored race turns them round), a model's name
 * being its file under assets/objects without ".nfm":
 *
 *     made <b> <g> <r>                                        the mean of the road's baked light, as made: what the hour
 *                                                             makes of it (night) is what the models are dimmed by
 *     object <name> <x> <y> <z> <yaw> <scale> <far> <fog>     drawn to `far` metres; the haze takes `fog` of it at most
 *     break <name> <x> <y> <z> <yaw> <scale> <half x> <half z> <high> <keep>
 *                                                             a thing of wood: a car that drives into its box goes on with
 *                                                             `keep` of its speed, and it falls to pieces (<name>_fall)
 *     glow <name> <x> <y> <z> <yaw> <scale> <far> <fog>       light alone (windows lit, what they throw about them), from
 *                                                             dusk to dawn; the hour does not dim it ("burn": by day too)
 *                                                             Either may have two more: <clip> <start>, how it moves:
 *                                                             assets/objects/<clip>.move, keyframes in its own places ("seconds
 *                                                             <n>", then a line each: where its x, its y and its z go, and how far
 *                                                             it is moved), over and over, from `start` (0 to 1) of it on
 *     clock <name> <x> <y> <z> <yaw> <scale> <far> <fog>      a clock's hands, an object of twelve frames: each hour's, from 12
 *                                                             on; the race's hour is shown (Raceway #5's tower)
 *     torch <x> <y> <z> <size> [every]                        a flame (native_particles.cpp); with `every`, a burst of fire about so many
 *                                                             seconds apart, and nothing between (a factory's chimney)
 *
 * occluders.bin beside it: walls and ground that hide what is behind them, quads of 12 floats (ThrashRenderer::setOccluders).
 *
 *     air <metres> <most> <metres wet> <most wet>             the track's own fog, for the game's: how far off it has taken
 *                                                             all but 1/e of the most it ever takes, dry and in the rain (trackAir)
 *     mist <x> <z> <long> <wide> <yaw> <y> <thick> <thin>     a valley's mist (ThrashRenderer::setMists)
 */
namespace nfs3hp
{

void throwHayBurst(const float at[3], const float velocity[3]);   // native_particles.cpp
void crashSoftJolt(win32::WinApplication* app, x86::reg32 car, float speed, float side);   // native_crash.cpp
void throwShards(const float at[3], const float velocity[3], float wide, float high, bool board);   // native_particles.cpp
void worldTorches(const float (*torches)[5], int count);   // the same
void timberSound(float strength);   // native_mixer.cpp
bool worldFlipped(win32::WinApplication* app);   // native_ground.cpp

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

/* A track's own things (props.txt). */
struct Prop
{
    std::string name;
    float at[3], yaw, scale, far, fogMost;
    bool breaks;
    float halfX, halfZ, high, keep;
    double hitAt;   // seconds; under 0: it stands
    bool glow = false;
    bool burns = false;   // a glow that is on by day too
    bool clock = false;   // a clock's hands: its frames are the hours
    float c = 1.0f, s = 0.0f;   // its yaw's
    int clip = -1;              // how it moves (s_clips), and from where in it
    float start = 0.0f;
};
/* A thing's way of moving, baked: each frame where its three axes go and how far it is moved, twelve numbers. */
struct Clip
{
    std::string name;
    double seconds = 1.0;
    std::vector<std::array<float, 12>> frames;
};
std::vector<Clip> s_clips;
std::string s_propFolder;
std::vector<float> s_occluders;             // occluders.bin: quads of the world, four corners each
int s_occludersGiven = 0;                   // to the renderer: 0 not yet, else which way round the world was (1, -1)
std::vector<Prop> s_props;
std::vector<std::array<float, 5>> s_torches;
std::vector<std::array<float, 8>> s_mists;
float s_air[4] = {};                        // props.txt's air; 0 metres: the game's fog
float s_made[3] = {};
double s_propSeconds = 0.0;
constexpr float kFallSeconds = 2.6f, kStandsAfter = 40.0f, kStandsAway = 260.0f;   // a wreck is whole again once nobody is near

/* A clip by its name, read once: its number, or -1. */
int clipOf(const std::string& name)
{
    for (std::size_t i = 0; i < s_clips.size(); ++i)
        if (s_clips[i].name == name)
            return s_clips[i].frames.empty() ? -1 : int(i);
    Clip clip;
    clip.name = name;
    const char* base = SDL_GetBasePath();
    std::size_t length = 0;
    if (char* text = static_cast<char*>(SDL_LoadFile((std::string(base ? base : "") + "assets/objects/" + name + ".move").c_str(), &length)))
    {
        const std::string all(text, length);
        SDL_free(text);
        for (std::size_t at = 0; at < all.size();)
        {
            const std::size_t end = std::min(all.find('\n', at), all.size());
            const std::string line = all.substr(at, end - at);
            at = end + 1;
            float seconds = 0.0f;
            std::array<float, 12> f{};
            if (SDL_sscanf(line.c_str(), "seconds %f", &seconds) == 1 && seconds > 0.0f)
                clip.seconds = double(seconds);
            else if (SDL_sscanf(line.c_str(), "%f %f %f %f %f %f %f %f %f %f %f %f", &f[0], &f[1], &f[2], &f[3], &f[4], &f[5], &f[6], &f[7],
                                &f[8], &f[9], &f[10], &f[11]) == 12)
                clip.frames.push_back(f);
        }
    }
    if (clip.frames.empty())
        SDL_Log("[OBJECTS] no way of moving in assets/objects/%s.move: it stands", name.c_str());
    s_clips.push_back(std::move(clip));
    return s_clips.back().frames.empty() ? -1 : int(s_clips.size()) - 1;
}

/* Where a clip has its thing, `seconds` into the race. */
std::array<float, 12> clipAt(const Clip& clip, double seconds, float start)
{
    const double at = std::fmod(std::max(0.0, seconds) / clip.seconds + double(start), 1.0) * double(clip.frames.size());
    const std::size_t a = std::size_t(at) % clip.frames.size(), b = (a + 1) % clip.frames.size();
    const float t = float(at - std::floor(at));
    std::array<float, 12> out;
    for (std::size_t k = 0; k < out.size(); ++k)
        out[k] = clip.frames[a][k] + (clip.frames[b][k] - clip.frames[a][k]) * t;
    return out;
}

void readProps(const std::string& folder)
{
    s_propFolder = folder;
    s_occluders.clear();
    s_occludersGiven = 0;
    {
        std::size_t size = 0;
        if (void* data = SDL_LoadFile((win32::File::dataDirectory() + folder + "/occluders.bin").c_str(), &size))
        {
            s_occluders.resize(size / 48 * 12);
            std::memcpy(s_occluders.data(), data, s_occluders.size() * sizeof(float));
            SDL_free(data);
        }
    }
    s_props.clear();
    s_torches.clear();
    s_mists.clear();
    std::fill(std::begin(s_air), std::end(s_air), 0.0f);
    std::fill(std::begin(s_made), std::end(s_made), 0.0f);
    std::size_t length = 0;
    char* const text = static_cast<char*>(SDL_LoadFile((win32::File::dataDirectory() + folder + "/props.txt").c_str(), &length));
    if (!text)
        return;
    const std::string all(text, length);
    SDL_free(text);
    for (std::size_t at = 0; at < all.size();)
    {
        const std::size_t end = std::min(all.find('\n', at), all.size());
        const std::string line = all.substr(at, end - at);
        at = end + 1;
        char what[16] = {}, name[48] = {};
        float n[10] = {};
        if (SDL_sscanf(line.c_str(), "%15s", what) != 1)
            continue;
        const std::string kind = what;
        const char* const rest = line.c_str() + line.find(kind) + kind.size();
        const std::size_t before = s_props.size();
        if ((kind == "object" || kind == "clock") && SDL_sscanf(rest, "%47s %f %f %f %f %f %f %f", name, &n[0], &n[1], &n[2], &n[3], &n[4], &n[5], &n[6]) == 8)
            {
            s_props.push_back({ name, { n[0], n[1], n[2] }, n[3], n[4], n[5], n[6], false, 0, 0, 0, 1, -1.0 });
            s_props.back().clock = kind == "clock";
        }
        else if ((kind == "glow" || kind == "burn") && SDL_sscanf(rest, "%47s %f %f %f %f %f %f %f", name, &n[0], &n[1], &n[2], &n[3], &n[4], &n[5], &n[6]) == 8)
            s_props.push_back({ name, { n[0], n[1], n[2] }, n[3], n[4], n[5], n[6], false, 0, 0, 0, 1, -1.0, true, kind == "burn" });
        else if (kind == "break"
                 && SDL_sscanf(rest, "%47s %f %f %f %f %f %f %f %f %f", name, &n[0], &n[1], &n[2], &n[3], &n[4], &n[5], &n[6], &n[7], &n[8]) == 10)
            s_props.push_back({ name, { n[0], n[1], n[2] }, n[3], n[4], 480.0f, 1.0f, true, n[5], n[6], n[7], n[8], -1.0 });
        else if (kind == "torch" && SDL_sscanf(rest, "%f %f %f %f %f", &n[0], &n[1], &n[2], &n[3], &n[4]) >= 4)
            s_torches.push_back({ n[0], n[1], n[2], n[3], n[4] });
        else if (kind == "mist"
                 && SDL_sscanf(rest, "%f %f %f %f %f %f %f %f", &n[0], &n[1], &n[2], &n[3], &n[4], &n[5], &n[6], &n[7]) == 8)
            s_mists.push_back({ n[0], n[1], n[2], n[3], n[4] * 3.14159265f / 180.0f, n[5], n[6], n[7] });
        else if (kind == "air" && SDL_sscanf(rest, "%f %f %f %f", &n[0], &n[1], &n[2], &n[3]) == 4)
            std::copy(n, n + 4, s_air);
        else if (kind == "made" && SDL_sscanf(rest, "%f %f %f", &n[0], &n[1], &n[2]) == 3)
            std::copy(n, n + 3, s_made);
        char clip[64] = {};
        float start = 0.0f;
        if (s_props.size() > before && kind != "break" && SDL_sscanf(rest, "%*s %*f %*f %*f %*f %*f %*f %*f %63s %f", clip, &start) == 2)
        {
            s_props.back().clip = clipOf(clip);
            s_props.back().start = start;
        }
    }
    for (Prop& p : s_props)
    {
        p.c = std::cos(p.yaw * 3.14159265f / 180.0f);
        p.s = std::sin(p.yaw * 3.14159265f / 180.0f);
    }
    SDL_Log("[OBJECTS] %s/props.txt: %zu things, %zu torches, %zu mists", folder.c_str(), s_props.size(), s_torches.size(), s_mists.size());
}

}  // namespace

/* The fog of a track that has its own (props.txt's `air`), as the renderer's 64 bytes: how much of what is there the air takes at
 * each of Glide's distances, metres here.  Even with distance, and never the whole: a city seen from a hill fades, it is not
 * covered.  The game's closes within a few hundred metres, to hide where its tracks end; an added track's land goes on. */
bool trackAir(win32::WinApplication* app, x86::reg8 (&table)[64])
{
    if (!app || !tracks::importedChosen() || s_propFolder.empty()
        || s_propFolder != tracks::raceFolder(app->getMemory<x86::reg32>(kTrack)))
        return false;
    float air[4];
    std::copy(s_air, s_air + 4, air);
    static const char* const other = SDL_getenv("NFS_AIR");     // to try: metres most, metres most wet; 0 the game's
    if (other && SDL_sscanf(other, "%f %f %f %f", &air[0], &air[1], &air[2], &air[3]) == 2)
        std::copy(air, air + 2, air + 2);
    const bool wet = app->getMemory<x86::reg32>(0x6fd4cc) != 0;     // rain or snow
    const float metres = air[wet ? 2 : 0], most = std::clamp(air[wet ? 3 : 1], 0.0f, 1.0f);
    if (!(metres > 0.0f))
        return false;
    constexpr float kClear = 50.0f;     // m: none this near, where it would not show and the shader is saved it
    for (int i = 0; i < 64; ++i)
    {
        const float w = std::ldexp(1.0f, 3 + (i >> 2)) / float(8 - (i & 3));
        table[i] = x86::reg8(std::lround(255.0f * most * (1.0f - std::exp(-std::max(w - kClear, 0.0f) / metres))));
    }
    return true;
}

namespace
{

/* What the hour makes of the road's baked light: its mean now over its mean as made, red, green, blue. */
void hourLight(win32::WinApplication* app, float light[3])
{
    constexpr x86::reg32 kBlocks = 0x571370, kBlockSize = 0x5c0, kVertexCount = 0x58, kShading = 0x74;
    light[0] = light[1] = light[2] = 1.0f;
    if (!(s_made[0] > 0.0f))
        return;
    double sum[3] = {};
    unsigned seen = 0;
    for (x86::reg32 b = 0; b < 40; b += 4)
    {
        const x86::reg32 block = kBlocks + b * kBlockSize, count = app->getMemory<x86::reg32>(block + kVertexCount),
                         shading = app->getMemory<x86::reg32>(block + kShading);
        if (shading < 0x400000 || shading >= 0x11000000 || count > 4096)
            continue;
        for (x86::reg32 v = 0; v < count; v += 3, ++seen)
            for (x86::reg32 k = 0; k < 3; ++k)
                sum[k] += double(app->getMemory<x86::reg8>(shading + v * 4 + k));
    }
    if (seen)
        for (int k = 0; k < 3; ++k)
            light[2 - k] = SDL_clamp(float(sum[k] / seen) / s_made[k], 0.02f, 1.0f);
}

/* A car's box over a thing's, both turned: apart along some side of either, or touching. */
bool boxesMeet(const float a[2], const float ax[2], const float az[2], float aw, float al,
               const float b[2], const float bx[2], const float bz[2], float bw, float bl)
{
    const float d[2] = { b[0] - a[0], b[1] - a[1] };
    for (const float* axis : { ax, az, bx, bz })
    {
        const auto along = [axis](const float v[2]) { return std::fabs(v[0] * axis[0] + v[1] * axis[1]); };
        if (along(d) > aw * along(ax) + al * along(az) + bw * along(bx) + bl * along(bz))
            return false;
    }
    return true;
}

void breakProp(win32::WinApplication* app, Prop& p, const float at[3], const float px[2], const float pz[2], double seconds)
{
    const x86::reg32 cars = std::min(x86::reg32(app->getMemory<x86::reg32>(kCarCount)), kMaxCars);
    for (x86::reg32 i = 0; i < cars; ++i)
    {
        const x86::reg32 car = app->getMemory<x86::reg32>(kCarList + i * 4);
        if (car < 0x400000 || car >= 0x11000000)
            continue;
        auto f = [&](x86::reg32 where) { return float(app->getMemory<float>(car + where)); };
        const float c[3] = { f(kCarPosition), f(kCarPosition + 4), f(kCarPosition + 8) };
        if (std::hypot(c[0] - at[0], c[2] - at[2]) > p.halfX + p.halfZ + 6.0f || c[1] < at[1] - 1.5f || c[1] > at[1] + p.high)
            continue;
        const float right[2] = { f(kCarRight), f(kCarRight + 8) }, on[2] = { f(kCarForward), f(kCarForward + 8) };
        const float middle[2] = { c[0], c[2] }, own[2] = { at[0], at[2] };
        if (!boxesMeet(middle, right, on, SDL_clamp(f(kCarHalfWidth), 0.5f, 2.5f), SDL_clamp(f(kCarHalfLength), 1.0f, 4.0f), own, px, pz,
                       p.halfX, p.halfZ))
            continue;
        p.hitAt = seconds;
        const float v[3] = { f(kCarVelocity), f(kCarVelocity + 4), f(kCarVelocity + 8) };
        const float speed = std::hypot(v[0], v[2]);
        app->getMemory<float>(car + kCarVelocity) = v[0] * p.keep;
        app->getMemory<float>(car + kCarVelocity + 8) = v[2] * p.keep;
        // Boards and dust from where the car goes in, and for a house from along its way through it.
        const int bursts = p.halfX > 2.0f ? 4 : 1;
        for (int k = 0; k < bursts; ++k)
        {
            const float ahead = bursts > 1 ? 2.0f + 2.4f * float(k) : 0.6f, side = bursts > 1 ? (float(k % 2) - 0.5f) * 2.6f : 0.0f;
            const float where[3] = { c[0] + on[0] * ahead + right[0] * side, at[1], c[2] + on[1] * ahead + right[1] * side };
            throwShards(where, v, SDL_min(p.halfX, 2.2f), SDL_min(p.high, 3.4f), true);
        }
        if (car == app->getMemory<x86::reg32>(kPlayerCar))
        {
            const float strength = SDL_clamp((1.0f - p.keep) * 5.0f, 0.12f, 1.0f) * SDL_clamp(speed / 25.0f, 0.3f, 1.0f);
            timberSound(strength);
            if (bursts > 1)
                crashSoftJolt(app, car, speed * 0.5f, i & 1 ? 1.0f : -1.0f);
            win32::forcefeedback::pulse(0.15f + 0.35f * strength, 180);
        }
        if (SDL_getenv("NFS_KNOCK_TRACE"))
            SDL_Log("[OBJECTS] %s broken by car %u at %.1f m/s, it keeps %.0f%%", p.name.c_str(), unsigned(i), double(speed), double(p.keep * 100.0f));
        return;
    }
}

/* The track's own things of this view: broken by whoever drives into them, stood up again, and to the renderer. */
void propsOf(win32::WinApplication* app, bool newTick, std::vector<win32::glide2x::WorldObject>& out, double seconds)
{
    const std::string folder = tracks::raceFolder(app->getMemory<x86::reg32>(kTrack));
    if (folder != s_propFolder)
        readProps(folder);
    if (seconds < s_propSeconds)
        for (Prop& p : s_props)
            p.hitAt = -1.0;
    s_propSeconds = seconds;
    const bool flipped = !(s_props.empty() && s_torches.empty() && s_mists.empty()) && worldFlipped(app);
    const float way = flipped ? -1.0f : 1.0f;
    if (s_occludersGiven != int(way))
    {
        std::vector<float> quads = s_occluders;
        for (std::size_t i = 0; flipped && i < quads.size(); i += 3)
            quads[i] = -quads[i];
        win32::glide2x::occluders(quads.data(), int(quads.size() / 12));
        s_occludersGiven = int(way);
    }
    std::vector<std::array<float, 5>> torches = s_torches;
    std::vector<std::array<float, 8>> mists = s_mists;
    for (std::array<float, 5>& t : torches)
        t[0] *= way;
    for (std::array<float, 8>& m : mists)
    {
        m[0] *= way;
        m[4] *= way;
    }
    worldTorches(torches.empty() ? nullptr : reinterpret_cast<const float (*)[5]>(torches.data()), int(torches.size()));
    static const float s_none[1][8] = {};
    win32::glide2x::mists(int(mists.size()), mists.empty() ? s_none : reinterpret_cast<const float (*)[8]>(mists.data()));
    if (s_props.empty())
        return;
    float light[3];
    hourLight(app, light);
    const int hour = activeRaceHour(app);
    const float lamps = isNightHour(hour) ? 1.0f : hour == 6 ? 1.0f : 0.0f;   // 06:00 is a day to the game, and dark blue
    if (newTick && SDL_getenv("NFS_KNOCK_TRACE") && std::fmod(seconds, 10.0) < 0.016)
        SDL_Log("[OBJECTS] the hour's light %.2f %.2f %.2f", double(light[0]), double(light[1]), double(light[2]));
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerCar);
    out.reserve(s_props.size() + 64);
    for (Prop& p : s_props)
    {
        if (p.glow && !p.burns && lamps <= 0.0f)
            continue;
        const float at[3] = { p.at[0] * way, p.at[1], p.at[2] };
        // Its own x and z in the world: turned from x towards z by its yaw, and the world's x the other way round if it is.
        const float c = p.c, s = p.s;
        const float px[2] = { c * way, s }, pz[2] = { -s * way, c };
        if (p.breaks && newTick)
        {
            if (p.hitAt < 0.0)
                breakProp(app, p, at, px, pz, seconds);
            else if (seconds - p.hitAt > double(kStandsAfter) && player >= 0x400000 && player < 0x11000000
                     && std::hypot(float(app->getMemory<float>(player + kCarPosition)) - at[0],
                                   float(app->getMemory<float>(player + kCarPosition + 8)) - at[2]) > kStandsAway)
                p.hitAt = -1.0;
        }
        win32::glide2x::WorldObject o{};
        SDL_strlcpy(o.name, p.name.c_str(), sizeof o.name);
        if (p.breaks)
        {
            if (p.hitAt >= 0.0)
                SDL_strlcat(o.name, "_fall", sizeof o.name);
            else
            {
                // The one that falls is read with the one that stands.
                static std::string s_said;
                if (s_said != s_propFolder)
                {
                    s_said = s_propFolder;
                    for (const Prop& q : s_props)
                        if (q.breaks)
                        {
                            win32::glide2x::WorldObject far{};
                            SDL_strlcpy(far.name, (q.name + "_fall").c_str(), sizeof far.name);
                            far.own = true;
                            far.at[1] = 1e6f;
                            out.push_back(far);
                        }
                }
            }
        }
        for (int k = 0; k < 3; ++k)
        {
            o.at[k] = at[k];
            o.up[k] = k == 1 ? 1.0f : 0.0f;
            o.light[k] = p.burns ? 1.0f : p.glow ? lamps : light[k];
        }
        o.nose[0] = px[0], o.nose[2] = px[1];
        o.across[0] = pz[0], o.across[2] = pz[1];
        if (p.clip >= 0)
        {
            // Its axes and its place as the clip has them, from its own places into the world's.
            const std::array<float, 12> m = clipAt(s_clips[std::size_t(p.clip)], seconds, p.start);
            const auto into = [&](const float* v, float out3[3]) {
                out3[0] = px[0] * v[0] + pz[0] * v[2];
                out3[1] = v[1];
                out3[2] = px[1] * v[0] + pz[1] * v[2];
            };
            float moved[3];
            into(&m[0], o.nose);
            into(&m[3], o.up);
            into(&m[6], o.across);
            into(&m[9], moved);
            for (int k = 0; k < 3; ++k)
                o.at[k] += moved[k] * p.scale;
        }
        o.own = true;
        o.scale = p.scale;
        o.far = p.far;
        o.fogMost = p.fogMost;
        o.phase = p.hitAt < 0.0 ? -1.0f : -(1.001f + 0.999f * SDL_clamp(float(seconds - p.hitAt) / kFallSeconds, 0.0f, 1.0f));
        if (p.clock)   // frame h of twelve, still: 12 o'clock is the model as it stands (-1), 11 the last frame (-2)
            o.phase = -(1.0f + float(((hour % 12) + 12) % 12) / 11.0f);
        out.push_back(o);
    }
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
    propsOf(app, checkHits, out, seconds);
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
