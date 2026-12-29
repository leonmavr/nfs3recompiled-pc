#pragma once
/* Port: what of a track's things a view has to draw (thrashmodels.cpp), so that nobody sees that the rest is left out.
 *
 * Occluders: walls and ground that hide what is behind them, triangles and quads of the world a little inside of what is drawn
 * (a track's occluders.bin, tools/port_city_props.py).  Each view's nearest are drawn into a small depth buffer on the CPU, and a
 * thing whose whole box is behind it is not sent.  What is asked is held to the safe side: the box's rectangle a pixel wider all
 * round, its nearest corner's depth.
 *
 * Thinner meshes (thinner): a model that is small on the screen drawn from fewer triangles: a tree from some of its leaves, each as much
 * larger, a building with its corners moved onto a grid finer than a pixel. */
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <map>
#include <numeric>
#include <random>
#include <unordered_map>
#include <vector>

namespace modelview
{
constexpr int kWide = 256, kHigh = 144;       // the depth buffer
constexpr float kHideFar = 900.0f;            // m: walls further off are not drawn into it
constexpr float kNear = 0.8f;                 // m: nearer is cut off
constexpr float kClear = 1.0f;                // m a thing must be behind them

/* A view: the world's places into it (as thrashmodels.cpp's intoView), then onto the screen, of which it has a rectangle. */
struct View
{
    double matrix[9], move[3], scaleX, scaleY, centreX, centreY, left, top, right, bottom;

    /* Whether a ball, its middle in the view, is out of the rectangle's four sides. */
    bool outside(const double at[3], double reach) const
    {
        for (int side = 0; side < 4; ++side)
        {
            const bool x = side < 2;
            const double edge = side == 0 ? left : side == 1 ? right : side == 2 ? top : bottom;
            const double slope = (edge - (x ? centreX : centreY)) / (x ? scaleX : scaleY);      // x / z at the edge
            // Inwards of it: towards the middle's.
            const double in = ((x ? centreX : centreY) - edge) / (x ? scaleX : scaleY) > 0.0 ? 1.0 : -1.0;
            if ((at[x ? 0 : 1] - slope * std::max(0.0, at[2])) * in < -reach * std::sqrt(1.0 + slope * slope))
                return true;
        }
        return false;
    }
};

class Occluders
{
public:
    /* Quads, their four corners each (a triangle has its last one twice): x y z. */
    void set(const float* corners, std::size_t quads)
    {
        m_quads.assign(corners, corners + quads * 12);
        m_middle.resize(quads * 4);
        for (std::size_t i = 0; i < quads; ++i)
        {
            const float* q = &m_quads[i * 12];
            float reach = 0.0f;
            for (int k = 0; k < 3; ++k)
                m_middle[i * 4 + std::size_t(k)] = 0.25f * (q[k] + q[3 + k] + q[6 + k] + q[9 + k]);
            for (int c = 0; c < 4; ++c)
            {
                float d = 0.0f;
                for (int k = 0; k < 3; ++k)
                    d += (q[c * 3 + k] - m_middle[i * 4 + std::size_t(k)]) * (q[c * 3 + k] - m_middle[i * 4 + std::size_t(k)]);
                reach = std::max(reach, d);
            }
            m_middle[i * 4 + 3] = std::sqrt(reach);
        }
        m_ready = false;
    }
    bool any() const { return !m_quads.empty(); }

    void begin(const View& view)
    {
        m_view = view;
        m_ready = any() && view.right > view.left + 1.0 && view.bottom > view.top + 1.0;
        if (!m_ready)
            return;
        m_depth.assign(std::size_t(kWide) * kHigh, 0.0f);
        const double x = kWide / (view.right - view.left), y = kHigh / (view.bottom - view.top);
        m_sx = float(view.scaleX * x), m_ox = float((view.centreX - view.left) * x);
        m_sy = float(view.scaleY * y), m_oy = float((view.centreY - view.top) * y);
        for (std::size_t i = 0; i < m_middle.size() / 4; ++i)
        {
            const float* m = &m_middle[i * 4];
            float at[3];
            into(m, at);
            if (at[2] < -m[3] || at[2] - m[3] > kHideFar || (at[2] > m[3] && std::fabs(m_sx) * m[3] < at[2]))
                continue;                       // behind, far off, or under two pixels: hides nothing
            const double middle[3] = { double(at[0]), double(at[1]), double(at[2]) };
            if (view.outside(middle, double(m[3])))
                continue;
            quad(&m_quads[i * 12]);
        }
    }

    /* Whether a box (its lowest and highest corner in its own places, and its axes and foot in the view) is wholly hidden. */
    bool hidden(const float low[3], const float high[3], const double foot[3], const double X[3], const double Y[3], const double Z[3]) const
    {
        if (!m_ready)
            return false;
        float x0 = 1e9f, x1 = -1e9f, y0 = 1e9f, y1 = -1e9f, nearest = 1e9f;
        for (int c = 0; c < 8; ++c)
        {
            const double p[3] = { double(c & 1 ? high[0] : low[0]), double(c & 2 ? high[1] : low[1]), double(c & 4 ? high[2] : low[2]) };
            float v[3];
            for (int k = 0; k < 3; ++k)
                v[k] = float(foot[k] + X[k] * p[0] + Y[k] * p[1] + Z[k] * p[2]);
            if (v[2] < kNear + kClear)
                return false;
            const float w = 1.0f / v[2], x = m_ox + m_sx * v[0] * w, y = m_oy + m_sy * v[1] * w;
            x0 = std::min(x0, x), x1 = std::max(x1, x), y0 = std::min(y0, y), y1 = std::max(y1, y);
            nearest = std::min(nearest, v[2]);
        }
        const int a = std::max(0, int(std::floor(x0)) - 1), b = std::min(kWide - 1, int(std::floor(x1)) + 1);
        const int c = std::max(0, int(std::floor(y0)) - 1), d = std::min(kHigh - 1, int(std::floor(y1)) + 1);
        if (a > b || c > d)
            return true;                        // off the picture
        const float w = 1.0f / (nearest - kClear);
        for (int y = c; y <= d; ++y)
        {
            const float* row = &m_depth[std::size_t(y) * kWide];
            for (int x = a; x <= b; ++x)
                if (row[x] < w)
                    return false;
        }
        return true;
    }

private:
    void into(const float p[3], float out[3]) const
    {
        for (int j = 0; j < 3; ++j)
            out[j] = float(m_view.matrix[j] * double(p[0]) + m_view.matrix[3 + j] * double(p[1]) + m_view.matrix[6 + j] * double(p[2]) + m_view.move[j]);
    }

    void quad(const float* corners)
    {
        float v[5][3], cut[8][3];
        int count = 0;
        for (int c = 0; c < 4; ++c)
            into(corners + c * 3, v[c]);
        for (int c = 0; c < 4; ++c)             // cut at the near plane
        {
            const float* a = v[c];
            const float* b = v[(c + 1) & 3];
            if (a[2] >= kNear)
                std::memcpy(cut[count++], a, sizeof cut[0]);
            if ((a[2] >= kNear) != (b[2] >= kNear))
            {
                const float t = (kNear - a[2]) / (b[2] - a[2]);
                for (int k = 0; k < 3; ++k)
                    cut[count][k] = a[k] + (b[k] - a[k]) * t;
                ++count;
            }
        }
        if (count < 3)
            return;
        float s[8][3], area = 0.0f;
        for (int c = 0; c < count; ++c)
        {
            const float w = 1.0f / cut[c][2];
            s[c][0] = m_ox + m_sx * cut[c][0] * w;
            s[c][1] = m_oy + m_sy * cut[c][1] * w;
            s[c][2] = w;
        }
        for (int c = 0; c < count; ++c)
            area += s[c][0] * s[(c + 1) % count][1] - s[(c + 1) % count][0] * s[c][1];
        if (std::fabs(area) < 2.0f)
            return;
        // 1/z over the screen is a plane: from the three corners that span it best.
        int best = 1;
        float most = 0.0f;
        for (int c = 1; c + 1 < count; ++c)
        {
            const float one = std::fabs((s[c][0] - s[0][0]) * (s[c + 1][1] - s[0][1]) - (s[c + 1][0] - s[0][0]) * (s[c][1] - s[0][1]));
            if (one > most)
                most = one, best = c;
        }
        if (most < 0.5f)
            return;
        const float *p0 = s[0], *p1 = s[best], *p2 = s[best + 1];
        const float det = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (p1[1] - p0[1]);
        const float gx = ((p1[2] - p0[2]) * (p2[1] - p0[1]) - (p2[2] - p0[2]) * (p1[1] - p0[1])) / det;
        const float gy = ((p2[2] - p0[2]) * (p1[0] - p0[0]) - (p1[2] - p0[2]) * (p2[0] - p0[0])) / det;
        const float slack = 0.5f * (std::fabs(gx) + std::fabs(gy));      // the furthest within a pixel
        float y0 = 1e9f, y1 = -1e9f, far = 1e9f;
        for (int c = 0; c < count; ++c)
            y0 = std::min(y0, s[c][1]), y1 = std::max(y1, s[c][1]), far = std::min(far, s[c][2]);
        const int top = std::max(0, int(std::ceil(y0 - 0.5f))), foot = std::min(kHigh - 1, int(std::floor(y1 - 0.5f)));
        for (int y = top; y <= foot; ++y)
        {
            const float at = float(y) + 0.5f;
            float x0 = 1e9f, x1 = -1e9f;
            for (int c = 0; c < count; ++c)
            {
                const float *a = s[c], *b = s[(c + 1) % count];
                if ((a[1] <= at) == (b[1] <= at))
                    continue;
                const float x = a[0] + (b[0] - a[0]) * (at - a[1]) / (b[1] - a[1]);
                x0 = std::min(x0, x), x1 = std::max(x1, x);
            }
            const int left = std::max(0, int(std::ceil(x0 - 0.5f))), right = std::min(kWide - 1, int(std::floor(x1 - 0.5f)));
            float* row = &m_depth[std::size_t(y) * kWide];
            float w = p0[2] + gx * (float(left) + 0.5f - p0[0]) + gy * (at - p0[1]) - slack;
            for (int x = left; x <= right; ++x, w += gx)
                row[x] = std::max(row[x], std::max(w, far));
        }
    }

    std::vector<float> m_quads, m_middle, m_depth;
    View m_view{};
    float m_sx = 1.0f, m_sy = 1.0f, m_ox = 0.0f, m_oy = 0.0f;
    bool m_ready = false;
};

/* A mesh from fewer triangles: corners (x y z u v shade) and triangles put after the ones there are.  leaves: a tree, `share` of its cards;
 * else a solid thing, its corners on a grid of `grid` metres. */
inline void thinTree(std::vector<float>& corners, const std::vector<std::uint32_t>& from, float tall, float share, std::vector<std::uint32_t>& out)
{
    constexpr std::size_t kCard = 4;            // triangles: more is a branch
    constexpr float kFill = 0.94f;              // of the area the left out ones had
    const std::size_t count = corners.size() / 6;
    std::vector<std::uint32_t> root(count);
    std::iota(root.begin(), root.end(), 0u);
    const auto find = [&](std::uint32_t a) {
        while (root[a] != a)
            a = root[a] = root[root[a]];
        return a;
    };
    for (std::size_t i = 0; i < from.size(); i += 3)
        for (int k = 1; k < 3; ++k)
            root[find(from[i + std::size_t(k)])] = find(from[i]);
    std::map<std::uint32_t, std::vector<std::uint32_t>> parts;
    for (std::size_t i = 0; i < from.size(); i += 3)
        parts[find(from[i])].insert(parts[find(from[i])].end(), &from[i], &from[i] + 3);
    std::vector<const std::vector<std::uint32_t>*> cards;
    for (const auto& [_, part] : parts)
    {
        if (part.size() / 3 <= kCard)
        {
            cards.push_back(&part);
            continue;
        }
        float low[3] = { 1e9f, 1e9f, 1e9f }, high[3] = { -1e9f, -1e9f, -1e9f }, across = 0.0f;
        for (const std::uint32_t v : part)
            for (int k = 0; k < 3; ++k)
                low[k] = std::min(low[k], corners[v * 6 + std::size_t(k)]), high[k] = std::max(high[k], corners[v * 6 + std::size_t(k)]);
        for (int k = 0; k < 3; ++k)
            across = std::max(across, high[k] - low[k]);
        if (across > tall * (share > 0.2f ? 0.16f : 0.30f))
            out.insert(out.end(), part.begin(), part.end());
    }
    std::mt19937 dice(7);
    std::shuffle(cards.begin(), cards.end(), dice);
    cards.resize(std::max<std::size_t>(std::min<std::size_t>(cards.size(), 12), std::size_t(float(cards.size()) * share)));
    const float grow = std::sqrt(kFill / share);
    for (const std::vector<std::uint32_t>* card : cards)
    {
        float middle[3] = {};
        for (const std::uint32_t v : *card)
            for (int k = 0; k < 3; ++k)
                middle[k] += corners[v * 6 + std::size_t(k)] / float(card->size());
        for (const std::uint32_t v : *card)
        {
            out.push_back(std::uint32_t(corners.size() / 6));
            float c[6];
            std::memcpy(c, &corners[v * 6], sizeof c);
            for (int k = 0; k < 3; ++k)
                c[k] = middle[k] + (c[k] - middle[k]) * grow;
            corners.insert(corners.end(), c, c + 6);
        }
    }
}

inline void thinSolid(std::vector<float>& corners, const std::vector<std::uint32_t>& from, float grid, std::vector<std::uint32_t>& out)
{
    std::map<std::array<std::array<int, 3>, 3>, bool> had;
    for (std::size_t i = 0; i < from.size(); i += 3)
    {
        std::array<std::array<int, 3>, 3> at;
        for (std::size_t c = 0; c < 3; ++c)
            for (std::size_t k = 0; k < 3; ++k)
                at[c][k] = int(std::lround(corners[from[i + c] * 6 + k] / grid));
        if (at[0] == at[1] || at[1] == at[2] || at[0] == at[2])
            continue;
        std::array<std::array<int, 3>, 3> key = at;
        std::sort(key.begin(), key.end());
        if (!had.emplace(key, true).second)
            continue;
        for (std::size_t c = 0; c < 3; ++c)
        {
            out.push_back(std::uint32_t(corners.size() / 6));
            float v[6];
            std::memcpy(v, &corners[from[i + c] * 6], sizeof v);
            for (std::size_t k = 0; k < 3; ++k)
                v[k] = float(at[c][k]) * grid;
            corners.insert(corners.end(), v, v + 6);
        }
    }
}
}  // namespace modelview
