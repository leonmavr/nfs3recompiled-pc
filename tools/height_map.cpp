/* A track's height map, from its files (src/nfs3hp/native_height_map.cpp).
 *
 *     g++ -O2 -std=c++20 -Isrc/nfs3hp tools/height_map.cpp src/nfs3hp/native_height_map.cpp -o height_map
 *     ./height_map gamedata/tracks/trk013/tr07 map.bmp [width]
 *
 * reads tr07.frd (each block's most detailed polygons: the ground) and tr07.col
 * (the road's middle).  In a race the same data is in the game's memory: a
 * block's vertices at 0x571370 + block * 0x5c0 + 0x70 (their number at +0x58),
 * its polygons of level 4 at +0x2c + 4 * 4 (their number at +4 * 4; 14 bytes
 * each, four vertex numbers first), the road's nodes at [0x5dd948], 0x24 bytes
 * each, 16.16. */
#include "native_height_map.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>

namespace
{

using Bytes = std::vector<unsigned char>;
using nfs3hp::heightmap::Point;

Bytes readFile(const std::string& path)
{
    std::ifstream in(path, std::ios::binary);
    if (!in)
        throw std::runtime_error("cannot read " + path);
    return Bytes(std::istreambuf_iterator<char>(in), {});
}

struct Reader
{
    const Bytes& data;
    std::size_t at = 0;

    const unsigned char* take(std::size_t count)
    {
        if (at + count > data.size())
            throw std::runtime_error("the file ends too soon");
        at += count;
        return data.data() + at - count;
    }
    template <class T> T get()
    {
        T value;
        std::memcpy(&value, take(sizeof value), sizeof value);
        return value;
    }
};

constexpr int kLevels = 7, kGround = 4;          // a block's polygon levels before its scenery's; the ground's best
constexpr std::size_t kPolygon = 14, kHeader = 28, kPoints = 0x3c, kNeighbours = 0x4b0;

void readGround(const Bytes& file, std::vector<Point>& ground)
{
    Reader r{ file };
    r.take(kHeader);
    const auto blocks = r.get<std::uint32_t>() + 1;
    std::vector<std::vector<Point>> corners(blocks);
    for (auto& v : corners)
    {
        r.take(kPoints);
        v.resize(r.get<std::uint32_t>());
        r.take(0x14);
        for (Point& p : v)
            p = r.get<Point>();
        r.take(v.size() * 4 + kNeighbours + 4);
        std::uint32_t count[7];                  // positions, polygons, vectors, objects, and three lists more
        for (std::uint32_t& c : count)
            c = r.get<std::uint32_t>();
        const std::size_t size[7] = { 8, 8, 12, 20, 20, 16, 16 };
        for (int k = 0; k < 7; ++k)
            r.take(count[k] * size[k]);
    }
    for (const auto& v : corners)
    {
        for (int level = 0; level < kLevels; ++level)
        {
            if (r.get<std::uint32_t>() == 0)
                continue;
            const auto count = r.get<std::uint32_t>();
            for (std::uint32_t k = 0; k < count; ++k)
            {
                std::uint16_t c[4];
                std::memcpy(c, r.take(kPolygon), sizeof c);
                if (level == kGround)
                    for (int corner : { 0, 1, 2, 0, 2, 3 })
                        ground.push_back(v.at(c[corner]));
            }
        }
        for (int list = 0; list < 4; ++list)     // the scenery's
        {
            if (r.get<std::uint32_t>() == 0)
                continue;
            for (auto pieces = r.get<std::uint32_t>(); pieces > 0; --pieces)
                if (r.get<std::uint32_t>() == 1)
                    r.take(r.get<std::uint32_t>() * kPolygon);
        }
    }
}

void readRoad(const Bytes& file, std::vector<Point>& road)
{
    constexpr std::uint16_t kRoad = 15;
    constexpr std::size_t kNode = 36, kStart = 16;
    Reader r{ file };
    r.take(12);
    const auto tables = r.get<std::uint32_t>();
    for (std::uint32_t t = 0; t < tables; ++t)
    {
        r.at = kStart + 4 * t;
        r.at = kStart + r.get<std::uint32_t>();
        r.take(4);
        const auto kind = r.get<std::uint16_t>(), count = r.get<std::uint16_t>();
        for (int k = 0; kind == kRoad && k < count; ++k)
        {
            std::int32_t p[3];
            std::memcpy(p, r.take(kNode), sizeof p);
            road.push_back({ float(p[0]) / 65536.0f, float(p[1]) / 65536.0f, float(p[2]) / 65536.0f });
        }
    }
}

/* The thick lines' heights in a font of 3 x 5 dots: the game has its own. */
void write(nfs3hp::heightmap::Picture& p)
{
    constexpr unsigned short kDigits[10] = { 075557, 026227, 071747, 071717, 055711, 074717, 074757, 071122, 075757, 075717 };
    constexpr int kDot = 2;
    for (const auto& label : p.labels)
    {
        const std::string text = std::to_string(std::abs(label.metres));
        const float c = std::cos(label.angle), s = std::sin(label.angle), wide = float(text.size()) * 4 * kDot;
        auto put = [&](float u, float v, std::uint32_t colour) {
            const int x = int(std::lround(label.x + u * c - v * s)), y = int(std::lround(label.y + u * s + v * c));
            if (x >= 0 && y >= 0 && x < p.width && y < p.height)
                p.pixels[std::size_t(y) * std::size_t(p.width) + std::size_t(x)] = colour;
        };
        for (float v = -5.0f * kDot * .5f - 2; v <= 5.0f * kDot * .5f + 2; v += .5f)
            for (float u = -wide * .5f - 2; u <= wide * .5f; u += .5f)
                put(u, v, 0xfff4f6f8u);
        for (std::size_t k = 0; k < text.size(); ++k)
            for (int row = 0; row < 5; ++row)
                for (int col = 0; col < 3; ++col)
                    if (kDigits[text[k] - '0'] >> (3 * (4 - row) + 2 - col) & 1)
                        for (float v = 0; v < kDot; v += .5f)
                            for (float u = 0; u < kDot; u += .5f)
                                put(-wide * .5f + float(k) * 4 * kDot + float(col * kDot) + u, (float(row) - 2.5f) * kDot + v, 0xff15181du);
    }
}

void writeBmp(const std::string& path, const nfs3hp::heightmap::Picture& p)
{
    const std::uint32_t size = std::uint32_t(p.pixels.size() * 4), whole = 54 + size;
    unsigned char head[54] = { 'B', 'M' };
    auto put = [&](int at, std::uint32_t v) { std::memcpy(head + at, &v, 4); };
    put(2, whole), put(10, 54), put(14, 40), put(18, std::uint32_t(p.width)), put(22, std::uint32_t(-p.height));
    put(26, 1 | 32u << 16), put(34, size);
    std::ofstream out(path, std::ios::binary);
    out.write(reinterpret_cast<const char*>(head), sizeof head);
    out.write(reinterpret_cast<const char*>(p.pixels.data()), std::streamsize(size));
    if (!out)
        throw std::runtime_error("cannot write " + path);
}

}  // namespace

int main(int argc, char** argv)
{
    if (argc < 3)
    {
        std::fprintf(stderr, "height_map <track, without .frd> <picture.bmp> [width]\n");
        return 2;
    }
    try
    {
        nfs3hp::heightmap::Track track;
        nfs3hp::heightmap::Style style;
        if (argc > 3)
            style.width = std::atoi(argv[3]);
        readGround(readFile(std::string(argv[1]) + ".frd"), track.ground);
        readRoad(readFile(std::string(argv[1]) + ".col"), track.road);
        auto picture = nfs3hp::heightmap::draw(track, style);
        write(picture);
        writeBmp(argv[2], picture);
        std::printf("%s: %d x %d, %zu triangles, the road %.0f to %.0f m, %zu labels\n", argv[2], picture.width, picture.height,
                    track.ground.size() / 3, picture.lowest, picture.highest, picture.labels.size());
    }
    catch (const std::exception& e)
    {
        std::fprintf(stderr, "%s\n", e.what());
        return 1;
    }
}
