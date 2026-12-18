#include <nfs3hp.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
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
 * from its start. */
namespace nfs3hp
{

namespace
{

constexpr x86::reg32 kTrack = 0x6fd4ac;
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24, kNodeRight = 0x18;

struct Placement
{
    x86::reg32 track, node;
    float across, along, up, yaw, scale;
    float phase;   // where in its animation's cycle it starts, 0 to 1
    std::string name;
};

std::vector<Placement> s_placements;
bool s_read = false;

bool setting()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_WORLD_OBJECTS");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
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
    std::vector<win32::glide2x::WorldObject> out;
    const x86::reg32 track = app->getMemory<x86::reg32>(kTrack);
    const x86::reg32 nodes = app->getMemory<x86::reg32>(kNodes);
    const x86::reg32 count = app->getMemory<x86::reg32>(kNodeCount);
    if (nodes >= 0x400000 && nodes < 0x11000000 && count >= 2 && count <= 50000)
        for (const Placement& p : s_placements)
        {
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
            win32::glide2x::WorldObject o{};
            SDL_strlcpy(o.name, p.name.c_str(), sizeof o.name);
            for (int k = 0; k < 3; ++k)
            {
                o.at[k] = middle[k] + right[k] * p.across + on[k] * p.along;
                o.nose[k] = right[k] * std::cos(yaw) + on[k] * std::sin(yaw);
                o.up[k] = k == 1 ? 1.0f : 0.0f;
            }
            o.at[1] += p.up;
            o.scale = p.scale;
            o.phase = p.phase;
            out.push_back(o);
        }
    const double seconds = double(app->getMemory<x86::reg32>(kRaceClock)) / 64.0;
    win32::glide2x::worldObjects(out.data(), int(out.size()), seconds);
}

}  // namespace nfs3hp
