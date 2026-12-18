#include <nfs3hp.h>
#include <SDL3/SDL.h>
#include <array>
#include <cmath>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

/* Port: the fallen leaves on the road (assets/leaves/ground.txt, written by
 * python3 tools/texture_pack.py ground).
 *
 * The file names, for each track with leaves on its road (Hometown), each
 * picture of the road and its slopes that has leaves on it -- its index in the
 * track's .qfs, and the share of it that is leaves in eight bands across it
 * (its x: the way of the polygon's first edge) -- and each lane polygon (the
 * FRD's chunk 6, the lines painted over the road) that lies on leaves.
 *
 * - The lanes under the leaves (NFS_LANES_UNDER_LEAVES, on; 0 or off: drawn
 *   as the game has them): such a lane polygon is not drawn -- its four
 *   vertex numbers made its first's, a polygon of no size -- so the line goes
 *   under the leaves, not over them.  Checked every frame (a race loads its
 *   blocks again), and only when its picture is the one the file names.
 * - The leaves under a wheel (leavesUnderWheel, for native_particles.cpp's
 *   leavesFromWheels): the road polygon (chunk 4) of the car's block or the
 *   blocks either side under the wheel, seen from above and nearest in
 *   height; its picture's leaves in the band the wheel is in. */
namespace nfs3hp
{

namespace
{

constexpr x86::reg32 kTrack = 0x6fd4ac;
constexpr x86::reg32 kBlocks = 0x571370, kBlockSize = 0x5c0, kBlockCount = 0x5dd83c;
constexpr x86::reg32 kBlockVertexCount = 0x58, kBlockVertices = 0x70;
constexpr x86::reg32 kBlockLevelCounts = 0, kBlockLevelLists = 0x2c;
constexpr x86::reg32 kRoadLevel = 4, kLaneLevel = 6;
constexpr x86::reg32 kPolygonSize = 14, kPolygonPicture = 8, kPictureMask = 0x7ff;
// The track's pictures' records (the FRD's texture blocks, 47 bytes): the .qfs index at +45.
constexpr x86::reg32 kPictures = 0x552df4, kPictureCount = 0x552df8, kPictureSize = 47, kPictureQfs = 45;
constexpr x86::reg32 kCarBlock = 0xc;
constexpr int kBands = 8;
constexpr float kHeightMost = 1.5f;   // m: a wheel this far over or under a polygon at most

struct Lane
{
    x86::reg32 block, polygon, picture;
};

struct Track
{
    std::unordered_map<x86::reg32, std::array<float, kBands>> pictures;   // by .qfs index
    std::vector<Lane> lanes;
};

/* A road polygon with leaves, seen from above: its corners, its height, and
 * its picture's bands. */
struct LeafPolygon
{
    float x[4], z[4];
    float y;
    float edge[2];   // its first edge, x and z
    const std::array<float, kBands>* bands;
};

std::unordered_map<x86::reg32, Track> s_tracks;   // assets/leaves/ground.txt, by the game's track number
bool s_loaded = false;
x86::reg32 s_identity = 0;                        // the blocks loaded (another track, another race: built again)
std::vector<std::vector<LeafPolygon>> s_blocks;   // each block's road polygons with leaves
std::vector<bool> s_built;

x86::reg32 word(win32::WinApplication* app, x86::reg32 a) { return app->getMemory<x86::reg32>(a); }

void load()
{
    if (s_loaded)
        return;
    s_loaded = true;
    const char* base = SDL_GetBasePath();
    const std::string path = std::string(base ? base : "") + "assets/leaves/ground.txt";
    std::size_t length = 0;
    char* text = static_cast<char*>(SDL_LoadFile(path.c_str(), &length));
    if (!text)
    {
        SDL_Log("[LEAVES] no %s: no leaves thrown up off the road, the lanes over them", path.c_str());
        return;
    }
    const std::string all(text, length);
    SDL_free(text);
    Track* track = nullptr;
    std::size_t at = 0;
    int pictures = 0, lanes = 0;
    while (at < all.size())
    {
        std::size_t end = all.find('\n', at);
        if (end == std::string::npos)
            end = all.size();
        const std::string line = all.substr(at, end - at);
        at = end + 1;
        unsigned a = 0, b = 0, c = 0;
        float v[kBands] = {};
        if (SDL_sscanf(line.c_str(), "track %u", &a) == 1)
            track = &s_tracks[a];
        else if (track && SDL_sscanf(line.c_str(), "picture %u %f %f %f %f %f %f %f %f", &a, &v[0], &v[1], &v[2], &v[3],
                                     &v[4], &v[5], &v[6], &v[7]) == 1 + kBands)
        {
            auto& bands = track->pictures[a];
            for (int k = 0; k < kBands; ++k)
                bands[k] = v[k];
            ++pictures;
        }
        else if (track && SDL_sscanf(line.c_str(), "lane %u %u %u", &a, &b, &c) == 3)
        {
            track->lanes.push_back({ a, b, c });
            ++lanes;
        }
    }
    SDL_Log("[LEAVES] %s: %d pictures with leaves, %d lanes under them", path.c_str(), pictures, lanes);
}

const Track* trackNow(win32::WinApplication* app)
{
    load();
    const auto found = s_tracks.find(word(app, kTrack));
    return found == s_tracks.end() ? nullptr : &found->second;
}

bool lanesSetting()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_LANES_UNDER_LEAVES");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

/* The block's road polygons whose pictures have leaves, once a race. */
const std::vector<LeafPolygon>& blockLeaves(win32::WinApplication* app, const Track& track, x86::reg32 number)
{
    const x86::reg32 identity = word(app, kBlocks + kBlockVertices) ^ word(app, kBlockCount) ^ word(app, kTrack);
    if (identity != s_identity)
    {
        s_identity = identity;
        s_blocks.clear();
        s_built.clear();
    }
    if (s_blocks.size() <= number)
    {
        s_blocks.resize(number + 1);
        s_built.resize(number + 1, false);
    }
    std::vector<LeafPolygon>& out = s_blocks[number];
    if (s_built[number])
        return out;
    s_built[number] = true;
    const x86::reg32 block = kBlocks + number * kBlockSize;
    const x86::reg32 vertexCount = word(app, block + kBlockVertexCount), vertices = word(app, block + kBlockVertices);
    const x86::reg32 count = word(app, block + kBlockLevelCounts + 4 * kRoadLevel);
    const x86::reg32 list = word(app, block + kBlockLevelLists + 4 * kRoadLevel);
    const x86::reg32 pictures = word(app, kPictures), pictureCount = word(app, kPictureCount);
    if (!vertices || !list || !pictures || vertexCount > 0x10000 || count > 0x4000)
        return out;
    for (x86::reg32 p = 0; p < count; ++p)
    {
        const x86::reg32 polygon = list + p * kPolygonSize;
        const x86::reg32 picture = app->getMemory<uint16_t>(polygon + kPolygonPicture) & kPictureMask;
        if (picture >= pictureCount)
            continue;
        const x86::reg32 qfs = app->getMemory<uint16_t>(pictures + picture * kPictureSize + kPictureQfs);
        const auto found = track.pictures.find(qfs);
        if (found == track.pictures.end())
            continue;
        LeafPolygon leaf{};
        bool whole = true;
        float y = 0.0f;
        for (x86::reg32 k = 0; k < 4; ++k)
        {
            const x86::sreg32 at = x86::sreg32(int16_t(app->getMemory<uint16_t>(polygon + 2 * k)));
            if (at < 0 || x86::reg32(at) >= vertexCount)
            {
                whole = false;
                break;
            }
            const x86::reg32 v = vertices + x86::reg32(at) * 12;
            leaf.x[k] = app->getMemory<float>(v);
            y += app->getMemory<float>(v + 4);
            leaf.z[k] = app->getMemory<float>(v + 8);
        }
        if (!whole)
            continue;
        leaf.y = y / 4.0f;
        leaf.edge[0] = leaf.x[1] - leaf.x[0];
        leaf.edge[1] = leaf.z[1] - leaf.z[0];
        leaf.bands = &found->second;
        out.push_back(leaf);
    }
    return out;
}

bool inside(const LeafPolygon& q, float x, float z)
{
    int side = 0;
    for (int k = 0; k < 4; ++k)
    {
        const int n = (k + 1) % 4;
        const float cross = (q.x[n] - q.x[k]) * (z - q.z[k]) - (q.z[n] - q.z[k]) * (x - q.x[k]);
        if (std::fabs(cross) < 1e-9f)
            continue;
        const int s = cross > 0.0f ? 1 : -1;
        if (side == 0)
            side = s;
        else if (side != s)
            return false;
    }
    return side != 0;
}

}  // namespace

/* For native_particles.cpp: the share of leaves under a car's wheel (0 to 1),
 * at `at` (where it touches the road). */
float leavesUnderWheel(win32::WinApplication* app, x86::reg32 car, const float at[3])
{
    const Track* track = trackNow(app);
    if (!track || track->pictures.empty())
        return 0.0f;
    const x86::reg32 block = word(app, car + kCarBlock);
    const x86::reg32 blocks = word(app, kBlockCount) + 1;
    if (block < kBlocks || (block - kBlocks) % kBlockSize != 0 || blocks > 1000)
        return 0.0f;
    const x86::reg32 number = (block - kBlocks) / kBlockSize;
    if (number >= blocks)
        return 0.0f;
    float best = kHeightMost, share = 0.0f;
    for (const x86::reg32 next : { number, (number + 1) % blocks, (number + blocks - 1) % blocks })
        for (const LeafPolygon& q : blockLeaves(app, *track, next))
        {
            const float height = std::fabs(q.y - at[1]);
            if (height >= best || !inside(q, at[0], at[2]))
                continue;
            const float length = q.edge[0] * q.edge[0] + q.edge[1] * q.edge[1];
            if (length <= 1e-6f)
                continue;
            const float u = ((at[0] - q.x[0]) * q.edge[0] + (at[2] - q.z[0]) * q.edge[1]) / length;
            const int band = SDL_clamp(int(std::floor(u * kBands)), 0, kBands - 1);
            best = height;
            share = (*q.bands)[band];
        }
    return share;
}

/* Every frame: the lanes on leaves made polygons of no size (not drawn). */
void leafGroundFrame(win32::WinApplication* app)
{
    if (!lanesSetting())
        return;
    const Track* track = trackNow(app);
    if (!track)
        return;
    const x86::reg32 blocks = word(app, kBlockCount) + 1;
    if (blocks > 1000)
        return;
    for (const Lane& lane : track->lanes)
    {
        if (lane.block >= blocks)
            continue;
        const x86::reg32 block = kBlocks + lane.block * kBlockSize;
        const x86::reg32 count = word(app, block + kBlockLevelCounts + 4 * kLaneLevel);
        const x86::reg32 list = word(app, block + kBlockLevelLists + 4 * kLaneLevel);
        if (!list || lane.polygon >= count)
            continue;
        const x86::reg32 polygon = list + lane.polygon * kPolygonSize;
        if ((app->getMemory<uint16_t>(polygon + kPolygonPicture) & kPictureMask) != lane.picture)
            continue;   // not the polygon the file names: left alone
        const uint16_t first = app->getMemory<uint16_t>(polygon);
        for (x86::reg32 k = 1; k < 4; ++k)
            app->getMemory<uint16_t>(polygon + 2 * k) = first;
    }
}

}  // namespace nfs3hp
