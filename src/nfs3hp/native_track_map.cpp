#include "native_track_imports.h"
#include <lib/file.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

/* Port: an added track's 3D map in the menus, made from the track itself
 * (native_track_imports.h; TECHNICAL.md, "The added tracks' maps").
 *
 * The game's maps are models, fedata/art/track/trkgo.viv: goNN.fce, a ribbon
 * of road over a floor, and goNN00.tga, the floor's picture with the ribbon's
 * shadow painted in it and the ribbon's colours beside it.  An added track had
 * the map of the track it is raced as.  Its own is built here, in the same
 * form, when the menus are about to load it:
 *
 *   the road      the nodes of the .col (block 15), north the game's way;
 *   yellow        bridges: the road over itself, or a "bridge" of the track's
 *                 props.txt under it;
 *   orange        tunnels, an arch over the road: a low ceiling in simhts.dat, or
 *                 "covered" in the track's buildings.txt;
 *   light blue    buildings (the game's own are the floor's blue), larger than they are and moved off the road: the boxes
 *                 of ground.txt and the things of props.txt a car breaks, when of a
 *                 house's size, and "building" in buildings.txt (tools/map_buildings.py
 *                 for the imported tracks, tools/build_track.py);
 *   chequered     the finish line, a banner over it;
 *   the floor     the game's, its picture freed of the shadows by taking, for
 *                 each pixel, the second lightest of the maps laid out alike.
 *
 * It is written to the port's cache as an archive with the two files under
 * the base's names, and the game reads that in place of trkgo.viv.  It is made
 * again whenever one of the track's files is another than the last time. */
namespace nfs3hp
{
namespace tracks
{
namespace
{

using Bytes = std::vector<std::uint8_t>;

constexpr const char* kArchive = "fedata/art/track/trkgo.viv";
constexpr int kFloorTrack = 5;                     // whose model gives the header and the floor
constexpr int kAlike[] = { 1, 3, 4, 5, 6, 8 };     // the pictures whose floors lie alike
constexpr std::size_t kFceHeader = 0x1f04;
constexpr std::size_t kTriangleBytes = 0x38;
constexpr int kSide = 256;                         // the picture's
constexpr int kFloorWide = 239;                    // its floor's columns; the colours are right of them
constexpr std::size_t kTgaHeader = 18, kTgaBytes = kTgaHeader + std::size_t(kSide) * kSide * 4;

// The model's measures, as the game's nine have them.
constexpr float kFloorHalfX = 1.151f, kFloorHalfZ = 1.139f;
constexpr float kRoadReach = 1.0f;                 // the road's farther half side
constexpr float kRoadHalf = 0.021f;                // half the ribbon's width
constexpr float kRoadThick = 0.014f;
constexpr float kBridgeHalf = 0.027f, kBridgeThick = 0.026f;
constexpr float kRim = 0.031f;                     // the floor's edge under its face
constexpr float kClear = 0.03f;                    // the lowest road over the floor
constexpr float kSteeper = 1.5f;                   // heights against the ground's scale...
constexpr float kTallest = 0.55f;                  // ... but no more than this in all
constexpr float kStep = 0.013f;                    // a piece of road, about
constexpr int kMostPieces = 640;
constexpr int kSmoothings = 3;                     // each piece drawn to the middle of its neighbours, this often

// The track's.
constexpr float kTunnelCeiling = 9.0f;             // metres; 10 is the game's open road
constexpr float kOverWithin = 11.0f, kOverBy = 4.0f;   // a bridge: this near another stretch, this far over it
constexpr float kOverApart = 120.0f;               // ... that is this far along the road
constexpr float kBridgeEnds = 26.0f;               // drawn this much longer each way
constexpr float kPropWithin = 30.0f;
constexpr float kArchRadius = 0.036f;              // a tunnel's
constexpr int kArchSides = 8;
constexpr float kLineHalf = 0.016f;                // the finish line, along the road
constexpr float kBannerHalf = 0.08f, kBannerLow = 0.075f, kBannerHigh = 0.145f;
constexpr float kPost = 0.007f;
constexpr int kLineSquares = 4;                    // its squares across, two deep: the menus are drawn 640 by 480

constexpr float kHouseLeast = 2.4f;                // metres: a box at least this from its middle both ways is a house
constexpr float kBreaksLeast = 3.0f;               // ... and a thing that breaks, a wagon being none
constexpr float kHouseLarger = 1.6f;               // drawn so much larger than it is
constexpr float kHouseHalf = 0.026f, kHouseMost = 0.12f, kHouseTall = 0.052f;   // the model's: least, most, height at least
constexpr float kHouseClear = 0.012f;              // from the road's edge
constexpr float kHouseLevel = 0.12f;               // road further up or down than this is not in its way

enum Colour { Red, Yellow, Orange, Blue, Sky, White, Black, Colours };
constexpr std::uint8_t kColours[Colours][3] = { { 255, 0, 0 }, { 255, 255, 0 }, { 255, 128, 0 }, { 0, 0, 255 }, { 90, 190, 255 },
                                                 { 255, 255, 255 }, { 16, 16, 16 } };
enum Mark : char { Open, Bridge, Tunnel };

struct Point { float x, y, z; };

bool readFile(const std::string& path, Bytes& out)
{
    std::size_t size = 0;
    void* data = SDL_LoadFile(path.c_str(), &size);
    if (!data)
        return false;
    out.assign(static_cast<const std::uint8_t*>(data), static_cast<const std::uint8_t*>(data) + size);
    SDL_free(data);
    return true;
}

template <typename T> T get(const Bytes& data, std::size_t at)
{
    T value{};
    if (at + sizeof value <= data.size())
        std::memcpy(&value, data.data() + at, sizeof value);
    return value;
}

template <typename T> void put(Bytes& data, std::size_t at, T value)
{
    std::memcpy(data.data() + at, &value, sizeof value);
}

template <typename T> void append(Bytes& data, T value)
{
    data.resize(data.size() + sizeof value);
    put(data, data.size() - sizeof value, value);
}

std::uint32_t big(const Bytes& data, std::size_t at)
{
    return SDL_Swap32BE(get<std::uint32_t>(data, at));
}

Bytes entry(const Bytes& archive, const std::string& wanted)
{
    if (archive.size() < 16 || std::memcmp(archive.data(), "BIGF", 4) != 0)
        return Bytes();
    std::size_t at = 16;
    for (std::uint32_t left = big(archive, 8); left > 0 && at + 9 <= archive.size(); --left)
    {
        const std::size_t offset = big(archive, at), size = big(archive, at + 4);
        const auto end = std::find(archive.begin() + std::ptrdiff_t(at) + 8, archive.end(), std::uint8_t(0));
        const std::string name(archive.begin() + std::ptrdiff_t(at) + 8, end);
        if (SDL_strcasecmp(name.c_str(), wanted.c_str()) == 0)
            return offset + size <= archive.size()
                ? Bytes(archive.begin() + std::ptrdiff_t(offset), archive.begin() + std::ptrdiff_t(offset + size)) : Bytes();
        at += 9 + name.size();
    }
    return Bytes();
}

/* The road's middle, metres: the .col's block of nodes. */
std::vector<Point> readRoad(const Bytes& col)
{
    std::vector<Point> road;
    const std::uint32_t blocks = get<std::uint32_t>(col, 12);
    for (std::uint32_t k = 0; k < blocks && k < 64; ++k)
    {
        const std::size_t at = 16 + std::size_t(get<std::uint32_t>(col, 16 + 4 * k));
        if (at + 8 > col.size() || col[at + 4] != 15)
            continue;
        const std::size_t count = get<std::uint16_t>(col, at + 6);
        if (at + 8 + count * 36 > col.size())
            break;
        for (std::size_t i = 0; i < count; ++i)
        {
            const std::size_t node = at + 8 + i * 36;
            road.push_back({ float(get<std::int32_t>(col, node)) / 65536.0f, float(get<std::int32_t>(col, node + 4)) / 65536.0f,
                             float(get<std::int32_t>(col, node + 8)) / 65536.0f });
        }
    }
    return road;
}

/* Each line of a track's text file. */
template <typename Each> void lines(const std::string& path, Each each)
{
    Bytes text;
    if (!readFile(path, text))
        return;
    std::size_t at = 0;
    while (at < text.size())
    {
        const auto end = std::find(text.begin() + std::ptrdiff_t(at), text.end(), std::uint8_t('\n'));
        const std::string line(text.begin() + std::ptrdiff_t(at), end);
        at += line.size() + 1;
        each(line.c_str());
    }
}

/* A building, metres: its foot's middle, one side's direction, half its sizes along
 * that side and across it, its height. */
struct House { Point at; float ax, az, halfA, halfB, high; };

std::vector<House> readHouses(const std::string& folder)
{
    std::vector<House> houses;
    House h{};
    float bx = 0.0f, bz = 0.0f;
    lines(folder + "buildings.txt", [&](const char* line) {
        if (SDL_sscanf(line, "building %f %f %f %f %f %f %f %f", &h.at.x, &h.at.y, &h.at.z, &h.ax, &h.az, &h.halfA, &h.halfB, &h.high) == 8)
            houses.push_back(h);
    });
    lines(folder + "ground.txt", [&](const char* line) {
        if (SDL_sscanf(line, SDL_strncmp(line, "case", 4) == 0 ? "case %f %f %f %f %f %f %f %f %f %f" : "box %f %f %f %f %f %f %f %f %f %f", &h.at.x, &h.at.y, &h.at.z, &h.ax, &h.az, &bx, &bz, &h.halfA, &h.halfB,
                       &h.high) == 10 && SDL_min(h.halfA, h.halfB) >= kHouseLeast)
            houses.push_back(h);
    });
    lines(folder + "props.txt", [&](const char* line) {
        char name[96];
        float turn = 0.0f, size = 1.0f;
        if (SDL_sscanf(line, "break %95s %f %f %f %f %f %f %f %f", name, &h.at.x, &h.at.y, &h.at.z, &turn, &size, &h.halfA, &h.halfB,
                       &h.high) != 9 || SDL_min(h.halfA, h.halfB) < kBreaksLeast)
            return;
        h.ax = std::cos(turn * 3.14159265f / 180.0f);
        h.az = -std::sin(turn * 3.14159265f / 180.0f);
        houses.push_back(h);
    });
    // The largest first: where there is no room for all, the small ones are left out.
    std::stable_sort(houses.begin(), houses.end(), [](const House& a, const House& b) { return a.halfA * a.halfB > b.halfA * b.halfB; });
    return houses;
}

/* Each node's Mark. */
std::vector<char> raisedOrCovered(const std::vector<Point>& road, const std::vector<float>& along, const std::string& folder)
{
    const std::size_t n = road.size();
    std::vector<char> bridge(n, 0);
    const float length = along[n];
    for (std::size_t i = 0; i < n; ++i)
        for (std::size_t j = 0; j < n; ++j)
        {
            if (road[i].y - road[j].y < kOverBy || std::hypot(road[i].x - road[j].x, road[i].z - road[j].z) > kOverWithin)
                continue;
            const float apart = std::fabs(along[i] - along[j]);
            if (SDL_min(apart, length - apart) > kOverApart)
            {
                bridge[i] = 1;
                break;
            }
        }
    lines(folder + "props.txt", [&](const char* line) {
        char name[96];
        Point p;
        if (SDL_sscanf(line, "object %95s %f %f %f", name, &p.x, &p.y, &p.z) == 4 && SDL_strstr(name, "bridge"))
            for (std::size_t i = 0; i < n; ++i)
                if (std::hypot(road[i].x - p.x, road[i].z - p.z) < kPropWithin && road[i].y > p.y + kOverBy)
                    bridge[i] = 1;
    });
    std::vector<char> marked(n, Open);
    for (std::size_t i = 0; i < n; ++i)
        if (bridge[i])
            for (const std::size_t way : { std::size_t(1), n - 1 })
                for (std::size_t k = i, walked = 0; walked < n; ++walked)
                {
                    const float apart = std::fabs(along[k] - along[i]);
                    if (SDL_min(apart, length - apart) > kBridgeEnds)
                        break;
                    marked[k] = Bridge;
                    k = (k + way) % n;
                }
    Bytes ceilings;
    if (readFile(folder + "simhts.dat", ceilings) && ceilings.size() >= n * 4)
        for (std::size_t i = 0; i < n; ++i)
            if (get<float>(ceilings, i * 4) < kTunnelCeiling)
                marked[i] = Tunnel;
    lines(folder + "buildings.txt", [&](const char* line) {
        unsigned from = 0, to = 0;
        if (SDL_sscanf(line, "covered %u %u", &from, &to) == 2)
            for (std::size_t i = from; i <= to && i < n; ++i)
                marked[i] = Tunnel;
    });
    return marked;
}

/* The model being made, its two parts one after the other. */
struct Model
{
    std::vector<Point> vertices, normals;
    Bytes triangles;
    std::uint32_t count = 0;

    std::uint32_t vertex(Point at, Point normal)
    {
        vertices.push_back(at);
        normals.push_back(normal);
        return std::uint32_t(vertices.size() - 1);
    }
    void triangle(std::uint32_t a, std::uint32_t b, std::uint32_t c, std::uint32_t flags, float u, float v)
    {
        for (const std::uint32_t value : { 0u, a, b, c, 0xff00ff00u, 0xff00ff00u, 0xff00ff00u, flags })
            append(triangles, value);
        for (int k = 0; k < 6; ++k)
            append(triangles, k < 3 ? u : v);
        ++count;
    }
    void quad(std::uint32_t a, std::uint32_t b, std::uint32_t c, std::uint32_t d, float u, float v)
    {
        // Drawn from both sides (4) and opaque (1): seen from under the road too.
        triangle(a, b, c, 5, u, v);
        triangle(a, c, d, 5, u, v);
    }
};

float swatchU() { return (float(kFloorWide + kSide) / 2.0f + 0.5f) / float(kSide); }
float swatchV(int colour) { return (float(colour) + 0.5f) / float(Colours); }

/* A piece of the road, as the model has it. */
struct Piece
{
    Point at;
    float rightX, rightZ;
    int colour;         // from here to the next
    bool covered;
};

/* The floor's picture with `pieces`' shadow: straight down, softer the higher the road. */
Bytes picture(const Bytes& archive, const std::vector<Piece>& pieces, float floor)
{
    std::vector<Bytes> alike;
    for (const int track : kAlike)
    {
        char name[16];
        SDL_snprintf(name, sizeof name, "go%02d00.tga", track);
        Bytes tga = entry(archive, name);
        // Its pixels 32 bit, nothing between them and the header.
        if (tga.size() < kTgaBytes || tga[0] != 0 || tga[2] != 2 || get<std::uint16_t>(tga, 12) != kSide
            || get<std::uint16_t>(tga, 14) != kSide || tga[16] != 32)
            return Bytes();
        if (!alike.empty() && tga[17] != alike[0][17])
            return Bytes();
        alike.push_back(std::move(tga));
    }
    Bytes made = alike[0];
    const bool topDown = (made[17] & 0x20) != 0;
    std::vector<float> shadow(std::size_t(kSide) * kSide, 0.0f);
    for (std::size_t i = 0; i < pieces.size(); ++i)
    {
        const Point &a = pieces[i].at, &b = pieces[(i + 1) % pieces.size()].at;
        const float toU = (float(kFloorWide) - 0.5f) / (2.0f * kFloorHalfX), toV = (float(kSide) - 0.5f) / (2.0f * kFloorHalfZ);
        const float ax = (a.x + kFloorHalfX) * toU, ay = (kFloorHalfZ - a.z) * toV;
        const float bx = (b.x + kFloorHalfX) * toU, by = (kFloorHalfZ - b.z) * toV;
        const float high = SDL_clamp((a.y - floor) / kTallest, 0.0f, 1.0f);
        const float core = kRoadHalf * toU * 0.8f, soft = 1.0f + 5.0f * high, dark = 0.85f - 0.45f * high;
        const float reach = core + soft;
        const int x0 = SDL_max(int(SDL_min(ax, bx) - reach), 0), x1 = SDL_min(int(SDL_max(ax, bx) + reach) + 1, kFloorWide - 1);
        const int y0 = SDL_max(int(SDL_min(ay, by) - reach), 0), y1 = SDL_min(int(SDL_max(ay, by) + reach) + 1, kSide - 1);
        const float dx = bx - ax, dy = by - ay, square = SDL_max(dx * dx + dy * dy, 1e-6f);
        for (int y = y0; y <= y1; ++y)
            for (int x = x0; x <= x1; ++x)
            {
                const float px = float(x) + 0.5f - ax, py = float(y) + 0.5f - ay;
                const float t = SDL_clamp((px * dx + py * dy) / square, 0.0f, 1.0f);
                const float off = std::hypot(px - t * dx, py - t * dy);
                const float s = SDL_clamp((reach - off) / (2.0f * soft), 0.0f, 1.0f);
                float& pixel = shadow[std::size_t(y) * kSide + std::size_t(x)];
                pixel = SDL_max(pixel, dark * s * s * (3.0f - 2.0f * s));
            }
    }
    for (int y = 0; y < kSide; ++y)
        for (int x = 0; x < kSide; ++x)
        {
            const std::size_t at = kTgaHeader + 4 * (std::size_t(topDown ? y : kSide - 1 - y) * kSide + std::size_t(x));
            const float light = 1.0f - shadow[std::size_t(y) * kSide + std::size_t(x)];
            for (std::size_t c = 0; c < 3; ++c)   // blue, green, red
            {
                if (x >= kFloorWide)
                {
                    made[at + c] = kColours[y * Colours / kSide][2 - c];
                    continue;
                }
                std::uint8_t first = 0, second = 0;
                for (const Bytes& tga : alike)
                {
                    const std::uint8_t value = tga[at + c];
                    if (value >= first)
                    {
                        second = first;
                        first = value;
                    }
                    else
                        second = SDL_max(second, value);
                }
                made[at + c] = std::uint8_t(float(second) * light + 0.5f);
            }
            made[at + 3] = 255;
        }
    return made;
}

/* The map's archive for the track in `folder`, raced as `base`; empty when a
 * file is missing or not as expected. */
Bytes makeMap(const std::string& folder, unsigned base)
{
    Bytes archive, col;
    char name[32];
    SDL_snprintf(name, sizeof name, "tr%02u.col", base);
    if (!readFile(win32::File::dataDirectory() + kArchive, archive) || !readFile(folder + name, col))
        return Bytes();
    const std::vector<Point> road = readRoad(col);
    const std::size_t n = road.size();
    SDL_snprintf(name, sizeof name, "go%02d.fce", kFloorTrack);
    const Bytes pattern = entry(archive, name);
    if (n < 8 || pattern.size() < kFceHeader || get<std::uint32_t>(pattern, 0xf8) != 2)
        return Bytes();

    Point low = road[0], high = road[0];
    std::vector<float> along(n + 1, 0.0f);
    for (std::size_t i = 0; i < n; ++i)
    {
        const Point &p = road[i], &q = road[(i + 1) % n];
        low = { SDL_min(low.x, p.x), SDL_min(low.y, p.y), SDL_min(low.z, p.z) };
        high = { SDL_max(high.x, p.x), SDL_max(high.y, p.y), SDL_max(high.z, p.z) };
        along[i + 1] = along[i] + std::hypot(q.x - p.x, q.z - p.z);
    }
    const float span = SDL_max(high.x - low.x, high.z - low.z);
    if (!(span > 1.0f) || !(along[n] > 1.0f))
        return Bytes();
    const float scale = 2.0f * kRoadReach / span;
    const float tall = SDL_min((high.y - low.y) * scale * kSteeper, kTallest);
    const float steep = high.y - low.y > 0.1f ? tall / (high.y - low.y) : 0.0f;
    const float half = (kRim + kClear + tall + kBannerHigh) / 2.0f;     // the whole model's half height
    const float floor = kRim - half;

    // The road in pieces of one length, each a place between two nodes.
    const std::vector<char> marked = raisedOrCovered(road, along, folder);
    const int count = SDL_clamp(int(along[n] * scale / kStep), 24, kMostPieces);
    std::vector<Piece> pieces;
    std::size_t node = 0;
    int bridges = 0, tunnels = 0, houses = 0;
    for (int i = 0; i < count; ++i)
    {
        const float at = along[n] * float(i) / float(count), next = along[n] * float(i + 1) / float(count);
        while (node + 1 < n && along[node + 1] <= at)
            ++node;
        const Point &p = road[node], &q = road[(node + 1) % n];
        const float t = SDL_clamp((at - along[node]) / SDL_max(along[node + 1] - along[node], 1e-4f), 0.0f, 1.0f);
        Piece piece{};
        // The game's maps are turned half round from the world.
        piece.at = { -((p.x + (q.x - p.x) * t) - (low.x + high.x) / 2.0f) * scale,
                     floor + kClear + ((p.y + (q.y - p.y) * t) - low.y) * steep,
                     -((p.z + (q.z - p.z) * t) - (low.z + high.z) / 2.0f) * scale };
        piece.colour = Red;
        for (std::size_t k = node; k < n && along[k] < next; ++k)
        {
            if (marked[k] == Bridge)
                piece.colour = Yellow;
            piece.covered = piece.covered || marked[k] == Tunnel;
        }
        bridges += piece.colour == Yellow;
        tunnels += piece.covered;
        pieces.push_back(piece);
    }
    for (int pass = 0; pass < kSmoothings; ++pass)
    {
        const std::vector<Piece> was = pieces;
        for (std::size_t i = 0; i < was.size(); ++i)
        {
            const Point &a = was[(i + was.size() - 1) % was.size()].at, &b = was[i].at, &c = was[(i + 1) % was.size()].at;
            pieces[i].at = { (a.x + 2.0f * b.x + c.x) / 4.0f, (a.y + 2.0f * b.y + c.y) / 4.0f, (a.z + 2.0f * b.z + c.z) / 4.0f };
        }
    }
    for (std::size_t i = 0; i < pieces.size(); ++i)
    {
        const Point &a = pieces[(i + pieces.size() - 1) % pieces.size()].at, &b = pieces[(i + 1) % pieces.size()].at;
        const float x = b.x - a.x, z = b.z - a.z, length = SDL_max(std::hypot(x, z), 1e-6f);
        pieces[i].rightX = z / length;
        pieces[i].rightZ = -x / length;
    }

    Model model;
    for (std::size_t i = 0; i < pieces.size(); ++i)
    {
        const Piece &a = pieces[i], &b = pieces[(i + 1) % pieces.size()];
        const bool wide = a.colour != Red;
        const float reach = wide ? kBridgeHalf : kRoadHalf, thick = wide ? kBridgeThick : kRoadThick;
        const float u = swatchU(), v = swatchV(a.colour);
        const float under = -kRoadThick, over = thick - kRoadThick;
        auto corner = [&](const Piece& p, float side, float up, Point normal) {
            return model.vertex({ p.at.x + p.rightX * reach * side, p.at.y + up, p.at.z + p.rightZ * reach * side }, normal);
        };
        const Point top{ 0, 1, 0 }, bottom{ 0, -1, 0 };
        model.quad(corner(a, -1, over, top), corner(b, -1, over, top), corner(b, 1, over, top), corner(a, 1, over, top), u, v);
        model.quad(corner(a, 1, under, bottom), corner(b, 1, under, bottom), corner(b, -1, under, bottom), corner(a, -1, under, bottom), u, v);
        for (const float side : { -1.0f, 1.0f })
        {
            const Point out{ a.rightX * side, 0, a.rightZ * side }, outNext{ b.rightX * side, 0, b.rightZ * side };
            const std::uint32_t c0 = corner(a, side, over, out), c1 = corner(b, side, over, outNext),
                                c2 = corner(b, side, under, outNext), c3 = corner(a, side, under, out);
            if (side > 0)
                model.quad(c0, c1, c2, c3, u, v);
            else
                model.quad(c1, c0, c3, c2, u, v);
        }
        // The ends of a thicker piece, where a thinner one goes on.
        for (const bool last : { false, true })
        {
            const Piece& beside = pieces[(i + (last ? 1 : pieces.size() - 1)) % pieces.size()];
            if (!wide || beside.colour != Red)
                continue;
            const Piece& end = last ? b : a;
            const float way = last ? 1.0f : -1.0f;
            const Point normal{ -end.rightZ * way, 0, end.rightX * way };
            model.quad(corner(end, -way, over, normal), corner(end, way, over, normal), corner(end, way, under, normal),
                       corner(end, -way, under, normal), u, v);
        }
    }
    // The tunnels: an arch over the road, open at its ends.
    for (std::size_t i = 0; i < pieces.size(); ++i)
    {
        const Piece &a = pieces[i], &b = pieces[(i + 1) % pieces.size()];
        if (!a.covered)
            continue;
        auto arch = [&](const Piece& p, int side) {
            const float turn = 3.14159265f * float(side) / float(kArchSides), x = std::cos(turn), y = std::sin(turn);
            return model.vertex({ p.at.x + p.rightX * x * kArchRadius, p.at.y - kRoadThick + y * (kArchRadius + kRoadThick),
                                  p.at.z + p.rightZ * x * kArchRadius }, { p.rightX * x, y, p.rightZ * x });
        };
        for (int side = 0; side < kArchSides; ++side)
            model.quad(arch(a, side), arch(b, side), arch(b, side + 1), arch(a, side + 1), swatchU(), swatchV(Orange));
    }
    // The buildings: blocks under a ridged roof, a long one's flat.
    struct Block { float x, z, reach; };
    std::vector<Block> blocks;
    for (const House& house : readHouses(folder))
    {
        const float ax = -house.ax, az = -house.az, bx = -az, bz = ax;   // turned half round as the road is
        const float w = SDL_clamp(house.halfA * scale * kHouseLarger, kHouseHalf, kHouseMost);
        const float d = SDL_clamp(house.halfB * scale * kHouseLarger, kHouseHalf, kHouseMost);
        float x = -(house.at.x - (low.x + high.x) / 2.0f) * scale, z = -(house.at.z - (low.z + high.z) / 2.0f) * scale;
        const float y = SDL_clamp(floor + kClear + (house.at.y - low.y) * steep, floor + 0.01f, half - 2.0f * kHouseTall) - kRoadThick;
        // Off the road it now stands on: straight away from it, a few times over for a bend.
        bool clear = false;
        for (int push = 0; push < 12 && !clear; ++push)
        {
            clear = true;
            float worst = 0.0f, toX = 0.0f, toZ = 0.0f;
            for (const Piece& piece : pieces)
            {
                const float dx = x - piece.at.x, dz = z - piece.at.z, away = SDL_max(std::hypot(dx, dz), 1e-5f);
                if (std::fabs(piece.at.y - y) > kHouseLevel)
                    continue;
                const float nx = dx / away, nz = dz / away;
                const float reach = SDL_min(w / SDL_max(std::fabs(nx * ax + nz * az), 1e-4f), d / SDL_max(std::fabs(nx * bx + nz * bz), 1e-4f));
                const float road = (piece.covered ? kArchRadius : piece.colour == Red ? kRoadHalf : kBridgeHalf) + kHouseClear;
                const float missing = reach + road - away;
                if (missing > worst + 1e-4f)
                {
                    worst = missing;
                    toX = nx;
                    toZ = nz;
                }
            }
            if (worst > 0.0f)
            {
                clear = false;
                x += toX * (worst + 1e-3f);
                z += toZ * (worst + 1e-3f);
            }
        }
        const float reach = SDL_min(w, d);
        bool room = clear && std::fabs(x) < kFloorHalfX - reach && std::fabs(z) < kFloorHalfZ - reach;
        for (const Block& other : blocks)
            room = room && std::hypot(x - other.x, z - other.z) > (reach + other.reach) * 1.15f;
        if (!room)
            continue;
        // A long one keeps others off its whole length.
        const float longer = SDL_max(w, d);
        for (float s = -longer + reach; s <= longer - reach + 1e-4f; s += reach)
            blocks.push_back({ x + (w > d ? ax : bx) * s, z + (w > d ? az : bz) * s, reach });
        ++houses;

        const float wall = SDL_clamp(house.high * scale * kHouseLarger, kHouseTall, 2.0f * kHouseTall) * 0.65f;
        const bool ridged = longer < 2.5f * reach;
        const float ridge = ridged ? wall / 0.65f : wall;
        auto at = [&](float a, float up, float b, Point normal) {
            return model.vertex({ x + ax * w * a + bx * d * b, y + up, z + az * w * a + bz * d * b }, normal);
        };
        const Point top{ 0, 1, 0 };
        const float v = swatchV(Sky);
        for (const float side : { -1.0f, 1.0f })
        {
            const Point outA{ ax * side, 0, az * side }, outB{ bx * side, 0, bz * side };
            const Point slope{ bx * side * 0.6f, 0.8f, bz * side * 0.6f };
            model.quad(at(side, 0, -1, outA), at(side, 0, 1, outA), at(side, wall, 1, outA), at(side, wall, -1, outA), swatchU(), v);
            model.quad(at(-1, 0, side, outB), at(1, 0, side, outB), at(1, wall, side, outB), at(-1, wall, side, outB), swatchU(), v);
            if (!ridged)
                continue;
            model.quad(at(-1, wall, side, slope), at(1, wall, side, slope), at(1, ridge, 0, slope), at(-1, ridge, 0, slope), swatchU(), v);
            model.triangle(at(side, wall, -1, outA), at(side, wall, 1, outA), at(side, ridge, 0, outA), 5, swatchU(), v);
        }
        if (!ridged)
            model.quad(at(-1, wall, -1, top), at(1, wall, -1, top), at(1, wall, 1, top), at(-1, wall, 1, top), swatchU(), v);
    }
    // The finish line: squares on the road, and on a banner over it.
    {
        const Piece& line = pieces[0];
        const float onX = -line.rightZ, onZ = line.rightX;   // along the road
        auto at = [&](float across, float up, float on, Point normal) {
            return model.vertex({ line.at.x + line.rightX * across + onX * on, line.at.y + up,
                                  line.at.z + line.rightZ * across + onZ * on }, normal);
        };
        const Point top{ 0, 1, 0 }, facing = top;   // lit from above, or the banner's back would be dark
        for (int row = 0; row < 2; ++row)
            for (int square = 0; square < kLineSquares; ++square)
            {
                const float v = swatchV((row + square) % 2 ? Black : White), s = float(square) / float(kLineSquares), s1 = float(square + 1) / float(kLineSquares);
                const float x0 = (2.0f * s - 1.0f) * kBridgeHalf, x1 = (2.0f * s1 - 1.0f) * kBridgeHalf;
                const float z0 = kLineHalf * float(row - 1), z1 = kLineHalf * float(row);
                model.quad(at(x0, 0.003f, z0, top), at(x0, 0.003f, z1, top), at(x1, 0.003f, z1, top), at(x1, 0.003f, z0, top), swatchU(), v);
                const float w0 = (2.0f * s - 1.0f) * kBannerHalf, w1 = (2.0f * s1 - 1.0f) * kBannerHalf;
                const float y0 = kBannerLow + (kBannerHigh - kBannerLow) * float(row) / 2.0f, y1 = y0 + (kBannerHigh - kBannerLow) / 2.0f;
                model.quad(at(w0, y0, 0, facing), at(w1, y0, 0, facing), at(w1, y1, 0, facing), at(w0, y1, 0, facing), swatchU(), v);
            }
        for (const float side : { -kBannerHalf, kBannerHalf })
            for (const bool turned : { false, true })   // two crossed strips: a post from every side
            {
                const float x = turned ? 0.0f : kPost, z = turned ? kPost : 0.0f;
                model.quad(at(side - x, -kRoadThick, -z, facing), at(side + x, -kRoadThick, z, facing), at(side + x, kBannerHigh, z, facing),
                           at(side - x, kBannerHigh, -z, facing), swatchU(), swatchV(White));
            }
    }
    const std::uint32_t roadVertices = std::uint32_t(model.vertices.size()), roadTriangles = model.count;

    // The floor, the pattern's second part, at this model's height.
    const std::size_t vertexAt = kFceHeader + get<std::uint32_t>(pattern, 0x10), normalAt = kFceHeader + get<std::uint32_t>(pattern, 0x14),
                      triangleAt = kFceHeader + get<std::uint32_t>(pattern, 0x18);
    const std::uint32_t firstVertex = get<std::uint32_t>(pattern, 0x400), floorVertices = get<std::uint32_t>(pattern, 0x500),
                        firstTriangle = get<std::uint32_t>(pattern, 0x600), floorTriangles = get<std::uint32_t>(pattern, 0x700);
    if (floorVertices == 0 || floorVertices > 256 || floorTriangles == 0 || floorTriangles > 256
        || vertexAt + (std::size_t(firstVertex) + floorVertices) * 12 > pattern.size()
        || normalAt + (std::size_t(firstVertex) + floorVertices) * 12 > pattern.size()
        || triangleAt + (std::size_t(firstTriangle) + floorTriangles) * kTriangleBytes > pattern.size())
        return Bytes();
    float face = -1e30f;
    for (std::uint32_t i = 0; i < floorVertices; ++i)
        face = SDL_max(face, get<float>(pattern, vertexAt + (std::size_t(firstVertex) + i) * 12 + 4));
    for (std::uint32_t i = 0; i < floorVertices; ++i)
    {
        const std::size_t v = vertexAt + (std::size_t(firstVertex) + i) * 12, w = normalAt + (std::size_t(firstVertex) + i) * 12;
        model.vertex({ get<float>(pattern, v), get<float>(pattern, v + 4) - face + floor, get<float>(pattern, v + 8) },
                     { get<float>(pattern, w), get<float>(pattern, w + 4), get<float>(pattern, w + 8) });
    }
    for (std::uint32_t i = 0; i < floorTriangles; ++i)
    {
        const auto from = pattern.begin() + std::ptrdiff_t(triangleAt + (std::size_t(firstTriangle) + i) * kTriangleBytes);
        Bytes triangle(from, from + std::ptrdiff_t(kTriangleBytes));
        if (get<float>(triangle, 0x20) * float(kSide) > float(kFloorWide)
            || get<float>(triangle, 0x24) * float(kSide) > float(kFloorWide))   // the rim, of the colours' column
            for (std::size_t k = 0; k < 3; ++k)
            {
                put(triangle, 0x20 + 4 * k, swatchU());
                put(triangle, 0x2c + 4 * k, swatchV(Blue));
            }
        model.triangles.insert(model.triangles.end(), triangle.begin(), triangle.end());
        ++model.count;
    }

    // The file: the header, vertices, normals, triangles, and the three areas the renderer works in.
    const std::uint32_t vertices = std::uint32_t(model.vertices.size());
    Bytes fce(pattern.begin(), pattern.begin() + std::ptrdiff_t(kFceHeader));
    put(fce, 0x04, model.count);
    put(fce, 0x08, vertices);
    std::uint32_t offset = 0;
    const std::uint32_t sizes[] = { vertices * 12, vertices * 12, std::uint32_t(model.triangles.size()), vertices * 32,
                                    vertices * 12, vertices * 12 };
    for (std::size_t k = 0; k < std::size(sizes); ++k)
    {
        put(fce, 0x10 + 4 * k, offset);
        offset += sizes[k];
    }
    // As in the game's maps: the parts half a half height down, the header's half that too.
    put(fce, 0x28, kFloorHalfX + 0.022f);
    put(fce, 0x2c, half / 2.0f);
    put(fce, 0x30, kFloorHalfZ + 0.022f);
    for (std::size_t part = 0; part < 2; ++part)
        put(fce, 0x100 + 12 * part, -half / 2.0f);
    put(fce, 0x3fc, 0u);
    put(fce, 0x400, roadVertices);
    put(fce, 0x4fc, roadVertices);
    put(fce, 0x500, floorVertices);
    put(fce, 0x5fc, 0u);
    put(fce, 0x600, roadTriangles);
    put(fce, 0x6fc, roadTriangles);
    put(fce, 0x700, floorTriangles);
    for (const auto* list : { &model.vertices, &model.normals })
        for (const Point& p : *list)
            for (const float value : { p.x, p.y, p.z })
                append(fce, value);
    fce.insert(fce.end(), model.triangles.begin(), model.triangles.end());
    fce.resize(kFceHeader + offset, 0);

    const Bytes tga = picture(archive, pieces, floor);
    if (tga.empty())
        return Bytes();

    // The archive, its numbers big-endian.
    Bytes out;
    const char* magic = "BIGF";
    out.insert(out.end(), magic, magic + 4);
    char names[2][16];
    SDL_snprintf(names[0], sizeof names[0], "go%02u.fce", base);
    SDL_snprintf(names[1], sizeof names[1], "go%02u00.tga", base);
    const Bytes* files[2] = { &fce, &tga };
    std::uint32_t start = 16;
    for (const char* file : names)
        start += 8 + std::uint32_t(SDL_strlen(file)) + 1;
    append(out, SDL_Swap32BE(std::uint32_t(start + fce.size() + tga.size())));
    append(out, SDL_Swap32BE(2u));
    append(out, SDL_Swap32BE(start));
    for (std::size_t k = 0; k < 2; ++k)
    {
        append(out, SDL_Swap32BE(start));
        append(out, SDL_Swap32BE(std::uint32_t(files[k]->size())));
        out.insert(out.end(), names[k], names[k] + SDL_strlen(names[k]) + 1);
        start += std::uint32_t(files[k]->size());
    }
    for (const Bytes* file : files)
        out.insert(out.end(), file->begin(), file->end());
    SDL_Log("[MAP] %s: %zu nodes, %.0f m long, heights %.0f to %.0f m; %d pieces, %d of them bridge, %d tunnel; %d buildings; %u triangles",
            folder.c_str(), n, double(along[n]), double(low.y), double(high.y), count, bridges, tunnels, houses, unsigned(model.count));
    return out;
}

/* What the track's files were when a map was made of them. */
std::string stateOf(const std::string& folder, unsigned base)
{
    char col[16];
    SDL_snprintf(col, sizeof col, "tr%02u.col", base);
    std::string state;
    for (const char* name : { static_cast<const char*>(col), "simhts.dat", "props.txt", "ground.txt", "buildings.txt" })
    {
        SDL_PathInfo info{};
        if (SDL_GetPathInfo((folder + name).c_str(), &info))
            state += std::to_string(info.size) + "/" + std::to_string(info.modify_time);
        state += ";";
    }
    return state;
}

}  // namespace

std::string makeTrackMap(const std::string& folder, const std::string& key, unsigned base, const std::string& cache)
{
    struct Made { std::string folder, state, path; };
    static std::vector<Made> s_made;
    const std::string state = stateOf(folder, base);
    auto known = std::find_if(s_made.begin(), s_made.end(), [&](const Made& made) { return made.folder == folder; });
    if (known != s_made.end() && known->state == state)
        return known->path;
    std::string path;
    if (!cache.empty())
        if (const Bytes map = makeMap(folder, base); !map.empty())
        {
            // Put in place whole: another copy of the game may be reading the last one.
            path = cache + "trackmap-" + key + ".viv";
            const std::string part = path + ".new";
            if (!SDL_SaveFile(part.c_str(), map.data(), map.size()) || !SDL_RenamePath(part.c_str(), path.c_str()))
            {
                SDL_Log("[MAP] cannot write %s: %s", path.c_str(), SDL_GetError());
                path.clear();
            }
        }
    if (path.empty())
        SDL_Log("[MAP] %s: no map of its own, its base's is shown", folder.c_str());
    if (known == s_made.end())
        s_made.push_back({ folder, state, path });
    else
        *known = { folder, state, path };
    return path;
}

}  // namespace tracks
}  // namespace nfs3hp
