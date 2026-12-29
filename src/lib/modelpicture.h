#pragma once
/* Port: a model's picture as the graphics card has it: its smaller levels (pictureLevels), and the file that holds them
 * packed (BC7, four times smaller; tools/compress_textures.cpp makes it, readPicture in thrashmodels.cpp reads it).
 *
 * <picture>.bc7, beside the .png: "BC7Q", the side in pixels (32 bits; kOpaque with it if nothing of it is seen through), the picture's own file's hash (64 bits, fileHash),
 * then each level from the whole one to 1 x 1: 16 bytes for every 4 x 4 pixels, rows of them.  A file whose hash is not the
 * .png's is of another picture, and is not used. */
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <utility>
#include <vector>

namespace modelpicture
{
using Levels = std::vector<std::vector<unsigned char>>;
constexpr float kAlphaRef = 0.5f;   // the leaves cut out where their alpha is below
constexpr char kMagic[4] = { 'B', 'C', '7', 'Q' };
constexpr std::uint32_t kOpaque = 0x80000000u;
constexpr unsigned char kSolid = 248;   // an alpha from here on is opaque (the tower's 250 keeps the grain off it)
constexpr std::size_t kHead = 16;

inline std::uint64_t fileHash(const void* data, std::size_t size)
{
    std::uint64_t h = 1469598103934665603ull ^ size;
    const unsigned char* p = static_cast<const unsigned char*>(data);
    for (; size >= 8; size -= 8, p += 8)
    {
        std::uint64_t w;
        std::memcpy(&w, p, 8);
        h = (h ^ w) * 1099511628211ull;
        h ^= h >> 29;
    }
    for (; size; --size, ++p)
        h = (h ^ *p) * 1099511628211ull;
    return h;
}

inline bool opaque(const std::vector<unsigned char>& rgba)
{
    for (std::size_t i = 3; i < rgba.size(); i += 4)
        if (rgba[i] < kSolid)
            return false;
    return true;
}

/* How many bytes a level is, packed. */
inline std::size_t packedSize(int side)
{
    const std::size_t blocks = std::size_t(std::max(1, (side + 3) / 4));
    return blocks * blocks * 16;
}

/* The picture (RGBA, side x side, a power of two) and its smaller levels, each keeping as much of the leaves as
 * the whole one does at the alpha test's level (a plain average thins a cut-out to nothing far off): its alpha
 * scaled until the share above kAlphaRef is the whole picture's. */
inline Levels pictureLevels(std::vector<unsigned char> whole, int side)
{
    Levels levels;
    const unsigned char ref = (unsigned char)(kAlphaRef * 255.0f);
    auto coverage = [ref](const std::vector<unsigned char>& texels, double scale) {
        std::size_t above = 0, count = texels.size() / 4;
        for (std::size_t i = 0; i < count; ++i)
            above += double(texels[i * 4 + 3]) * scale > double(ref);
        return count ? double(above) / double(count) : 0.0;
    };
    const double wanted = coverage(whole, 1.0);
    levels.push_back(std::move(whole));
    for (int at = side / 2; at >= 1; at /= 2)
    {
        const std::vector<unsigned char>& up = levels.back();
        const int from = at * 2;
        std::vector<unsigned char> next(std::size_t(at) * at * 4);
        for (int y = 0; y < at; ++y)
            for (int x = 0; x < at; ++x)
            {
                double sum[4] = {}, weight = 0;
                for (int k = 0; k < 4; ++k)
                {
                    const unsigned char* p = &up[(std::size_t(y * 2 + k / 2) * from + std::size_t(x * 2 + k % 2)) * 4];
                    const double a = p[3] / 255.0 + 1e-3;   // the see-through ones' colour counts a little
                    for (int c = 0; c < 3; ++c)
                        sum[c] += p[c] * a;
                    sum[3] += p[3];
                    weight += a;
                }
                unsigned char* q = &next[(std::size_t(y) * at + std::size_t(x)) * 4];
                for (int c = 0; c < 3; ++c)
                    q[c] = (unsigned char)std::lround(std::min(255.0, sum[c] / weight));
                q[3] = (unsigned char)std::lround(sum[3] / 4.0);
            }
        // The scale whose share above the test is the whole picture's (by halves).
        // Only for cut-out textures: an all-opaque picture (wanted == 1.0) would
        // otherwise shrink alpha from 255 down to 128 on every smaller level.
        if (wanted < 1.0)
        {
            double low = 0.5, high = 4.0;
            for (int step = 0; step < 14; ++step)
            {
                const double mid = 0.5 * (low + high);
                (coverage(next, mid) < wanted ? low : high) = mid;
            }
            for (std::size_t i = 0; i < next.size() / 4; ++i)
                next[i * 4 + 3] = (unsigned char)std::min(255.0, std::round(next[i * 4 + 3] * high));
        }
        levels.push_back(std::move(next));
    }
    return levels;
}
}  // namespace modelpicture
