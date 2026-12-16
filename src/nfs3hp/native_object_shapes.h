#ifndef NFS3HP_NATIVE_OBJECT_SHAPES_H
#define NFS3HP_NATIVE_OBJECT_SHAPES_H
#include <algorithm>
#include <array>
#include <cmath>
#include <vector>

/* A car's box against a track object's own walls, across the ground: the
 * geometry of native_objects.cpp's objectTouch, kept apart from the guest so
 * tools/object_shape_checks.cpp can check it.  Everything is in the ground's
 * plane, x and z. */
namespace nfs3hp
{
namespace shapes
{

struct Point
{
    float x, z;
};

// A car's box: its centre, its right and forward axes (unit), half its width and length.
struct Box
{
    Point centre;
    Point right, forward;
    float halfWidth, halfLength;
};

// Where a box and a piece of wall overlap least: the way out of the wall (unit,
// from the wall to the box), how deep the box is, and how far the wall reaches
// along that way (the plane the box is pushed back to).
struct Touch
{
    Point out;
    float depth;
    float reach;
};

/* A polygon's part between the heights `low` and `high` (Sutherland-Hodgman,
 * one height at a time), seen from above: its points across the ground. */
inline std::vector<Point> slice(const std::vector<std::array<float, 3>>& polygon, float low, float high)
{
    std::vector<std::array<float, 3>> in = polygon, out;
    auto cut = [&](float height, bool keepAbove) {
        out.clear();
        const size_t n = in.size();
        for (size_t i = 0; i < n; ++i)
        {
            const auto& a = in[i];
            const auto& b = in[(i + 1) % n];
            const bool aIn = keepAbove ? a[1] >= height : a[1] <= height;
            const bool bIn = keepAbove ? b[1] >= height : b[1] <= height;
            if (aIn)
                out.push_back(a);
            if (aIn != bIn)
            {
                const float t = (height - a[1]) / (b[1] - a[1]);
                out.push_back({ a[0] + (b[0] - a[0]) * t, height, a[2] + (b[2] - a[2]) * t });
            }
        }
        in.swap(out);
    };
    cut(low, true);
    if (!in.empty())
        cut(high, false);
    std::vector<Point> points;
    points.reserve(in.size());
    for (const auto& p : in)
        points.push_back({ p[0], p[2] });
    return points;
}

/* The convex hull of `points` (Andrew's monotone chain), anticlockwise; two
 * points for a piece seen edge on (a wall straight up), one or none for less. */
inline std::vector<Point> hull(std::vector<Point> points)
{
    constexpr float kSame = 1e-4f;   // m: points this near are one
    std::sort(points.begin(), points.end(), [](const Point& a, const Point& b) {
        return a.x < b.x || (a.x == b.x && a.z < b.z);
    });
    points.erase(std::unique(points.begin(), points.end(), [](const Point& a, const Point& b) {
                     return std::fabs(a.x - b.x) < kSame && std::fabs(a.z - b.z) < kSame;
                 }),
                 points.end());
    if (points.size() < 3)
        return points;
    auto turn = [](const Point& o, const Point& a, const Point& b) {
        return (a.x - o.x) * (b.z - o.z) - (a.z - o.z) * (b.x - o.x);
    };
    std::vector<Point> h(2 * points.size());
    size_t k = 0;
    for (size_t i = 0; i < points.size(); ++i)
    {
        while (k >= 2 && turn(h[k - 2], h[k - 1], points[i]) <= 0.0f)
            --k;
        h[k++] = points[i];
    }
    for (size_t i = points.size() - 1, t = k + 1; i > 0; --i)
    {
        while (k >= t && turn(h[k - 2], h[k - 1], points[i - 1]) <= 0.0f)
            --k;
        h[k++] = points[i - 1];
    }
    h.resize(k - 1);
    return h;
}

/* Whether `box` overlaps the convex `piece` (two points or more), and if so
 * the way out that is shortest (separating axes: the box's two and the
 * piece's edges' normals) -- for a wall seen edge on, out on the side the
 * box's centre is. */
inline bool overlap(const Box& box, const std::vector<Point>& piece, Touch& touch)
{
    constexpr float kShortest = 1e-4f;   // m: an edge shorter gives no axis
    if (piece.size() < 2)
        return false;
    std::vector<Point> axes = { box.right, box.forward };
    const size_t edges = piece.size() == 2 ? 1 : piece.size();
    for (size_t i = 0; i < edges; ++i)
    {
        const Point& a = piece[i];
        const Point& b = piece[(i + 1) % piece.size()];
        const float dx = b.x - a.x, dz = b.z - a.z, length = std::sqrt(dx * dx + dz * dz);
        if (length > kShortest)
            axes.push_back({ -dz / length, dx / length });
    }
    bool found = false;
    for (const Point& axis : axes)
    {
        const float centre = box.centre.x * axis.x + box.centre.z * axis.z;
        const float reachOfBox = box.halfWidth * std::fabs(box.right.x * axis.x + box.right.z * axis.z)
                               + box.halfLength * std::fabs(box.forward.x * axis.x + box.forward.z * axis.z);
        float low = 1e30f, high = -1e30f;
        for (const Point& p : piece)
        {
            const float d = p.x * axis.x + p.z * axis.z;
            low = std::min(low, d);
            high = std::max(high, d);
        }
        // How far the box is to be moved back along the axis, or on along it, to be clear.
        const float back = centre + reachOfBox - low, on = high - (centre - reachOfBox);
        if (back <= 0.0f || on <= 0.0f)
            return false;
        const float depth = std::min(back, on);
        if (!found || depth < touch.depth)
        {
            touch.out = back < on ? Point{ -axis.x, -axis.z } : axis;
            touch.depth = depth;
            touch.reach = back < on ? -low : high;
            found = true;
        }
    }
    return found;
}

}  // namespace shapes
}  // namespace nfs3hp
#endif
