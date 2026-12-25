#include "native_height_map.h"

#include <algorithm>
#include <cmath>
#include <cstddef>

/* The height map, in five steps, all on one grid of a cell a pixel:
 *
 *   1. heightField   the ground's triangles seen from straight above, the
 *                    highest kept: a height for each cell, or none;
 *   2. close, spread the hairline gaps between two strips filled, and the land
 *                    carried on a little past its edge, so that smoothing
 *                    does not pull the edge down (that drew false lines there);
 *   3. shade         the sculpture: each cell's slope against a low light from
 *                    the upper left, two weaker ones to soften it, over a tint
 *                    that goes from dark at the lowest to bright at the highest;
 *   4. lines         a contour is where the height crosses a multiple of the
 *                    step.  A cell is |h - nearest multiple| / |slope| from it,
 *                    in pixels, so a line is one comparison a cell, of an even
 *                    width whatever the slope, and smooth-edged -- no tracing;
 *   5. road, labels  the road by its distance to each cell, and a height every
 *                    so far along the thick lines.
 *
 * 0.2 s at 1024 wide for Raceway #2's 59,000 triangles, its files' reading with it:
 * once a track, off the race's own thread. */
namespace nfs3hp::heightmap
{

namespace
{

constexpr float kPi = 3.14159265f;
constexpr int kCloseCells = 5;            // gaps up to twice this wide are filled
constexpr int kSpreadCells = 10;          // how far the land is carried on past its edge
constexpr float kFillLight = 0.25f, kBackLight = 0.13f;   // the two weaker lights' shares
constexpr float kAmbient = 0.42f, kLit = 0.80f;           // of the tint
constexpr float kThin = 0.45f, kThick = 1.1f;             // half of a line's width, pixels
constexpr float kThinInk = 0.55f, kThickInk = 0.95f;
constexpr float kFlat = 0.004f;                           // m a pixel: flatter has no line to draw
constexpr int kLabelApart = 130;                          // pixels between two labels
constexpr int kLabelClear = 14;                           // from the land's edge

struct Grid
{
    int w = 0, h = 0;
    std::vector<float> v;
    std::vector<std::uint8_t> known;

    std::size_t at(int x, int y) const { return std::size_t(y) * std::size_t(w) + std::size_t(x); }
};

float smoothStep(float a, float b, float x)
{
    const float t = std::clamp((x - a) / (b - a), 0.0f, 1.0f);
    return t * t * (3.0f - 2.0f * t);
}

/* `over`, opaque, laid that much over `under`, which may be clear paper (Style::paper's alpha). */
std::uint32_t blend(std::uint32_t under, std::uint32_t over, float much)
{
    much = std::clamp(much, 0.0f, 1.0f);
    const float there = float(under >> 24) / 255.0f, whole = much + there * (1.0f - much);
    if (whole <= 0.0f)
        return under;
    std::uint32_t out = std::uint32_t(std::lround(whole * 255.0f)) << 24;
    for (int shift : { 0, 8, 16 })
    {
        const float a = float((under >> shift) & 0xff), b = float((over >> shift) & 0xff);
        out |= std::uint32_t(std::lround(a + (b - a) * much / whole)) << shift;
    }
    return out;
}

std::uint32_t grey(float g)
{
    const auto b = std::uint32_t(std::lround(std::clamp(g, 0.0f, 1.0f) * 255.0f));
    return 0xff000000u | b << 16 | b << 8 | b;
}

void heightField(Grid& g, const Track& track, const Picture& p)
{
    for (std::size_t t = 0; t + 2 < track.ground.size(); t += 3)
    {
        float x[3], y[3], h[3];
        for (int k = 0; k < 3; ++k)
        {
            const Point& q = track.ground[t + std::size_t(k)];
            toPicture(p, q.x, q.z, x[k], y[k]);
            h[k] = q.y;
        }
        const float area = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0]);
        if (std::fabs(area) < 1e-6f)
            continue;
        const int x0 = std::max(0, int(std::floor(std::min({ x[0], x[1], x[2] })))), x1 = std::min(g.w - 1, int(std::ceil(std::max({ x[0], x[1], x[2] }))));
        const int y0 = std::max(0, int(std::floor(std::min({ y[0], y[1], y[2] })))), y1 = std::min(g.h - 1, int(std::ceil(std::max({ y[0], y[1], y[2] }))));
        for (int py = y0; py <= y1; ++py)
            for (int px = x0; px <= x1; ++px)
            {
                const float cx = float(px) + 0.5f, cy = float(py) + 0.5f;
                const float a = ((x[1] - cx) * (y[2] - cy) - (x[2] - cx) * (y[1] - cy)) / area;
                const float b = ((x[2] - cx) * (y[0] - cy) - (x[0] - cx) * (y[2] - cy)) / area;
                const float c = 1.0f - a - b;
                if (a < -1e-4f || b < -1e-4f || c < -1e-4f)
                    continue;
                const float height = a * h[0] + b * h[1] + c * h[2];
                const std::size_t i = g.at(px, py);
                if (!g.known[i] || height > g.v[i])
                {
                    g.v[i] = height;
                    g.known[i] = 1;
                }
            }
    }
}

/* The known land grown by a cell at a time, a new cell the mean of its known neighbours. */
void grow(Grid& g, int cells)
{
    std::vector<std::size_t> edge;
    std::vector<float> value;
    for (int round = 0; round < cells; ++round)
    {
        edge.clear();
        value.clear();
        for (int y = 0; y < g.h; ++y)
            for (int x = 0; x < g.w; ++x)
            {
                if (g.known[g.at(x, y)])
                    continue;
                float sum = 0.0f;
                int n = 0;
                for (int dy = -1; dy <= 1; ++dy)
                    for (int dx = -1; dx <= 1; ++dx)
                    {
                        const int nx = x + dx, ny = y + dy;
                        if (nx < 0 || ny < 0 || nx >= g.w || ny >= g.h || !g.known[g.at(nx, ny)])
                            continue;
                        sum += g.v[g.at(nx, ny)];
                        ++n;
                    }
                if (n > 0)
                {
                    edge.push_back(g.at(x, y));
                    value.push_back(sum / float(n));
                }
            }
        for (std::size_t i = 0; i < edge.size(); ++i)
        {
            g.v[edge[i]] = value[i];
            g.known[edge[i]] = 1;
        }
    }
}

void shrink(std::vector<std::uint8_t>& mask, int w, int h, int cells)
{
    std::vector<std::uint8_t> next;
    for (int round = 0; round < cells; ++round)
    {
        next = mask;
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w; ++x)
            {
                const std::size_t i = std::size_t(y) * std::size_t(w) + std::size_t(x);
                const bool inside = x > 0 && y > 0 && x < w - 1 && y < h - 1 && mask[i - 1] && mask[i + 1]
                                    && mask[i - std::size_t(w)] && mask[i + std::size_t(w)];
                next[i] = mask[i] && inside;
            }
        mask.swap(next);
    }
}

/* A Gaussian over the known cells alone, one way and then the other. */
void blur(Grid& g, float sigma)
{
    if (sigma <= 0.0f)
        return;
    const int reach = int(std::ceil(sigma * 3.0f));
    std::vector<float> weight(std::size_t(reach) + 1);
    for (int k = 0; k <= reach; ++k)
        weight[std::size_t(k)] = std::exp(-float(k * k) / (2.0f * sigma * sigma));
    std::vector<float> out(g.v.size());
    for (int pass = 0; pass < 2; ++pass)
    {
        const int dx = pass == 0, dy = pass == 1;
        for (int y = 0; y < g.h; ++y)
            for (int x = 0; x < g.w; ++x)
            {
                float sum = 0.0f, all = 0.0f;
                if (g.known[g.at(x, y)])
                    for (int k = -reach; k <= reach; ++k)
                    {
                        const int nx = x + k * dx, ny = y + k * dy;
                        if (nx < 0 || ny < 0 || nx >= g.w || ny >= g.h || !g.known[g.at(nx, ny)])
                            continue;
                        const float w = weight[std::size_t(std::abs(k))];
                        sum += g.v[g.at(nx, ny)] * w;
                        all += w;
                    }
                out[g.at(x, y)] = all > 0.0f ? sum / all : 0.0f;
            }
        g.v.swap(out);
    }
}

/* The slope at a cell, metres a pixel, across and down; 0 where the land ends. */
void slope(const Grid& g, int x, int y, float& sx, float& sy)
{
    auto height = [&](int nx, int ny) {
        nx = std::clamp(nx, 0, g.w - 1);
        ny = std::clamp(ny, 0, g.h - 1);
        const std::size_t i = g.at(nx, ny);
        return g.known[i] ? g.v[i] : g.v[g.at(x, y)];
    };
    sx = (height(x + 1, y) - height(x - 1, y)) * 0.5f;
    sy = (height(x, y + 1) - height(x, y - 1)) * 0.5f;
}

float lightFrom(float sx, float sy, float bearing, float high)
{
    // The surface's normal is (-sx, sy, 1): the picture's y runs down, north is up.
    const float a = bearing * kPi / 180.0f, e = high * kPi / 180.0f;
    const float dot = -sx * std::sin(a) * std::cos(e) + sy * std::cos(a) * std::cos(e) + std::sin(e);
    return std::clamp(dot / std::sqrt(1.0f + sx * sx + sy * sy), 0.0f, 1.0f);
}

void drawRoad(Picture& p, const std::vector<Point>& road, const Style& style)
{
    if (road.size() < 2)
        return;
    const float half = style.roadWidth * 0.5f, edge = half + 1.3f;
    std::vector<float> away(p.pixels.size(), 1e9f);     // each cell's distance to the road
    const int reach = int(std::ceil(edge)) + 1;
    for (std::size_t s = 0; s < road.size(); ++s)
    {
        float ax, ay, bx, by;
        toPicture(p, road[s].x, road[s].z, ax, ay);
        toPicture(p, road[(s + 1) % road.size()].x, road[(s + 1) % road.size()].z, bx, by);
        const float dx = bx - ax, dy = by - ay, length2 = std::max(dx * dx + dy * dy, 1e-6f);
        for (int y = std::max(0, int(std::min(ay, by)) - reach); y <= std::min(p.height - 1, int(std::max(ay, by)) + reach); ++y)
            for (int x = std::max(0, int(std::min(ax, bx)) - reach); x <= std::min(p.width - 1, int(std::max(ax, bx)) + reach); ++x)
            {
                const float cx = float(x) + 0.5f, cy = float(y) + 0.5f;
                const float t = std::clamp(((cx - ax) * dx + (cy - ay) * dy) / length2, 0.0f, 1.0f);
                const float d = std::hypot(cx - ax - dx * t, cy - ay - dy * t);
                float& kept = away[std::size_t(y) * std::size_t(p.width) + std::size_t(x)];
                kept = std::min(kept, d);
            }
    }
    for (std::size_t i = 0; i < away.size(); ++i)
        if (away[i] < edge + 1.0f)
        {
            p.pixels[i] = blend(p.pixels[i], 0xffffffffu, 1.0f - smoothStep(edge - 0.5f, edge + 0.5f, away[i]));
            p.pixels[i] = blend(p.pixels[i], style.roadColour, 1.0f - smoothStep(half - 0.5f, half + 0.5f, away[i]));
        }
}

}  // namespace

Picture draw(const Track& track, const Style& style)
{
    Picture p;
    if (track.ground.empty() || style.width < 16)
        return p;

    float x0 = 1e30f, x1 = -1e30f, z0 = 1e30f, z1 = -1e30f;
    for (const Point& q : track.ground)
    {
        x0 = std::min(x0, q.x), x1 = std::max(x1, q.x);
        z0 = std::min(z0, q.z), z1 = std::max(z1, q.z);
    }
    x0 -= style.margin, x1 += style.margin, z0 -= style.margin, z1 += style.margin;
    p.width = style.width;
    p.metresPerPixel = (x1 - x0) / float(style.width);
    p.height = std::max(16, int(std::ceil((z1 - z0) / p.metresPerPixel)));
    p.originX = x0;
    p.originZ = z1;
    p.lowest = 1e30f, p.highest = -1e30f;
    for (const Point& q : track.road)
        p.lowest = std::min(p.lowest, q.y), p.highest = std::max(p.highest, q.y);

    Grid g;
    g.w = p.width, g.h = p.height;
    g.v.assign(std::size_t(g.w) * std::size_t(g.h), 0.0f);
    g.known.assign(g.v.size(), 0);
    heightField(g, track, p);
    grow(g, kCloseCells);
    std::vector<std::uint8_t> land = g.known;
    shrink(land, g.w, g.h, kCloseCells);
    grow(g, kSpreadCells);
    blur(g, style.smooth);

    float low = 1e30f, high = -1e30f;
    for (std::size_t i = 0; i < land.size(); ++i)
        if (land[i])
            low = std::min(low, g.v[i]), high = std::max(high, g.v[i]);
    low = std::min(low, 0.0f);
    const float span = std::max(high - low, 1.0f), middle = 0.5f * (low + high);

    p.pixels.assign(land.size(), style.paper);
    struct Spot { int x, y; };
    std::vector<Spot> labelled;
    for (int y = 0; y < g.h; ++y)
        for (int x = 0; x < g.w; ++x)
        {
            const std::size_t i = g.at(x, y);
            if (!land[i])
                continue;
            const float h = g.v[i];
            float sx, sy;
            slope(g, x, y, sx, sy);
            const float k = style.exaggerate / p.metresPerPixel;
            const float light = lightFrom(sx * k, sy * k, style.sunFrom, style.sunHigh) * (1.0f - kFillLight - kBackLight)
                                + lightFrom(sx * k, sy * k, style.sunFrom - 45.0f, style.sunHigh) * kFillLight
                                + lightFrom(sx * k, sy * k, style.sunFrom + 45.0f, style.sunHigh) * kBackLight;
            const float tint = style.darkest + (style.brightest - style.darkest) * (h - low) / span;
            p.pixels[i] = grey(tint * (kAmbient + kLit * light));

            const float steep = std::hypot(sx, sy);
            if (steep < kFlat)
                continue;
            const long line = std::lround(h / style.step);
            const float away = std::fabs(h - float(line) * style.step) / steep;    // pixels from the line
            const bool thick = line % style.thickEvery == 0;
            const float half = thick ? kThick : kThin;
            const float ink = (1.0f - smoothStep(half - 0.3f, half + 0.7f, away)) * (thick ? kThickInk : kThinInk);
            if (ink > 0.0f)
                p.pixels[i] = blend(p.pixels[i], h > middle ? 0xff15181du : 0xfff4f6f8u, ink);   // dark on bright land, light on dark
            if (thick && away < 0.5f && x > kLabelClear && y > kLabelClear && x < g.w - kLabelClear && y < g.h - kLabelClear
                && land[g.at(x - kLabelClear, y)] && land[g.at(x + kLabelClear, y)]
                && std::none_of(labelled.begin(), labelled.end(),
                                [&](const Spot& s) { return std::abs(s.x - x) + std::abs(s.y - y) < kLabelApart; }))
            {
                float angle = std::atan2(sx, -sy);      // along the line: across its slope
                if (angle > kPi / 2) angle -= kPi;
                if (angle < -kPi / 2) angle += kPi;
                p.labels.push_back({ float(x), float(y), angle, int(line * std::lround(style.step)) });
                labelled.push_back({ x, y });
            }
        }
    drawRoad(p, track.road, style);
    return p;
}

}  // namespace nfs3hp::heightmap
