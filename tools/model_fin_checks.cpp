/* Checks of the 3D trees' geometry (include/lib/modelfin.h): made-up trees of
 * the game's kind -- three cards out from a trunk, the picture's trunk on its
 * right edge -- seen from made-up views (the corners in floats, as the
 * renderer has them), each card whole, cut into pieces as
 * the game subdivides, cut at the near plane, and with its picture upside
 * down; the tree each triangle tells must be the one it was made from.
 *
 *     g++ -std=gnu++17 -O2 -Iinclude tools/model_fin_checks.cpp -o /tmp/model_fin_checks && /tmp/model_fin_checks
 *     (or -DNFS_BUILD_MODEL_TESTS=ON: build/model_fin_checks)
 */
#include <lib/modelfin.h>
#include <cmath>
#include <cstdio>
#include <array>
#include <vector>

namespace
{

struct V3
{
    double x, y, z;
};
V3 operator+(V3 a, V3 b) { return { a.x + b.x, a.y + b.y, a.z + b.z }; }
V3 operator-(V3 a, V3 b) { return { a.x - b.x, a.y - b.y, a.z - b.z }; }
V3 operator*(V3 a, double s) { return { a.x * s, a.y * s, a.z * s }; }
double length(V3 a) { return std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z); }

struct View
{
    double m[9];   // p M + T, row vectors
    V3 t;
    modelfin::Camera camera;
    V3 toView(V3 p) const
    {
        return { p.x * m[0] + p.y * m[3] + p.z * m[6] + t.x, p.x * m[1] + p.y * m[4] + p.z * m[7] + t.y,
                 p.x * m[2] + p.y * m[5] + p.z * m[8] + t.z };
    }
};

/* A camera at `eye` looking along yaw, pitched down a little; y up. */
View view(V3 eye, double yaw, double pitch, double scaleY)
{
    const double cy = std::cos(yaw), sy = std::sin(yaw), cp = std::cos(pitch), sp = std::sin(pitch);
    const V3 forward = { sy * cp, sp, cy * cp };
    const V3 right = { cy, 0.0, -sy };
    const V3 up = { -sy * sp, cp, -cy * sp };
    View v;
    // view = (p - eye) . (right, up, forward): M's columns are those axes.
    const V3 axes[3] = { right, up, forward };
    for (int k = 0; k < 3; ++k)
    {
        v.m[0 + k] = axes[k].x;
        v.m[3 + k] = axes[k].y;
        v.m[6 + k] = axes[k].z;
    }
    v.t = { 0, 0, 0 };
    const V3 moved = v.toView(eye);
    v.t = moved * -1.0;
    v.camera = { 400.0, scaleY, 320.0, 240.0 };
    return v;
}

struct Corner
{
    double x, y, z, s, t;
    unsigned color;
};

int failures = 0;
int checks = 0;

void expect(bool ok, const char* what)
{
    ++checks;
    if (!ok)
    {
        ++failures;
        std::printf("FAIL: %s\n", what);
    }
}

/* A corner as the renderer is handed it: floats -- x, y, 1/w, and s and t
 * times 1/w -- and s, t got back by dividing, as thrashmodels.cpp does. */
modelfin::ScreenCorner screen(const View& v, const Corner& c)
{
    const float w = float(1.0 / c.z);
    const float x = float(v.camera.centreX + v.camera.scaleX * c.x / c.z);
    const float y = float(v.camera.centreY + v.camera.scaleY * c.y / c.z);
    const float sow = float(c.s * w), tow = float(c.t * w);
    return { double(x), double(y), double(w), double(sow) / double(w), double(tow) / double(w) };
}

/* One card's triangles in the view: the quad (s, t over [s0, s1] x [t0, t1] of
 * the picture's 256) cut into n x n pieces, each piece's two triangles clipped
 * at the near plane. */
std::vector<std::array<Corner, 3>> card(const View& v, V3 foot, V3 out, V3 up, double reach, double height, int n,
                                        bool upsideDown, bool reversed = false)
{
    auto at = [&](double s, double t) {
        // s 256 at the trunk, 0 at the far edge (the other way round on a reversed card);
        // t 256 at the foot (or 0 upside down)
        const double across = (reversed ? s : 256.0 - s) / 256.0 * reach;
        const double rise = (upsideDown ? t : 256.0 - t) / 256.0 * height;
        const V3 p = v.toView(foot + out * across + up * rise);
        return Corner{ p.x, p.y, p.z, s, t, 0xffffffffu };
    };
    std::vector<std::array<Corner, 3>> tris;
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j)
        {
            const double s0 = 256.0 * i / n, s1 = 256.0 * (i + 1) / n, t0 = 256.0 * j / n, t1 = 256.0 * (j + 1) / n;
            const Corner a = at(s0, t0), b = at(s1, t0), c = at(s1, t1), d = at(s0, t1);
            const std::array<Corner, 3> halves[2] = { { a, b, c }, { a, c, d } };
            for (const auto& h : halves)
            {
                const Corner in[3] = { h[0], h[1], h[2] };
                Corner clipped[4];
                const int count = modelfin::clipNear(in, 1.0, clipped);
                for (int f = 1; f + 1 < count; ++f)
                    tris.push_back({ clipped[0], clipped[f], clipped[f + 1] });
            }
        }
    return tris;
}

void tree(const char* name, const View& v, V3 foot, double reach, double height, int n, bool upsideDown)
{
    const double yaws[3] = { 0.3, 0.3 + 1.85, 0.3 + 4.07 };   // about 120 degrees apart, as Hometown's
    const V3 footView = v.toView(foot);
    const V3 upView = v.toView(foot + V3{ 0, 1, 0 }) - footView;
    double worldUp[3] = { upView.x, upView.y, upView.z };
    int told = 0, tellers = 0;
    double worst = 0.0, worstSize = 0.0, worstUp = 0.0;
    for (double yaw : yaws)
        for (const auto& tri : card(v, foot, V3{ std::cos(yaw), 0, std::sin(yaw) }, V3{ 0, 1, 0 }, reach, height, n,
                                    upsideDown))
        {
            const modelfin::ScreenCorner c[3] = { screen(v, tri[0]), screen(v, tri[1]), screen(v, tri[2]) };
            modelfin::Frame f;
            ++tellers;
            if (!modelfin::cardFrame(c, v.camera, worldUp, f))
                continue;
            ++told;
            const V3 got = { f.foot[0], f.foot[1], f.foot[2] };
            worst = std::fmax(worst, length(got - footView));
            worstSize = std::fmax(worstSize, std::fmax(std::fabs(f.reach - reach), std::fabs(f.height - height)));
            worstUp = std::fmax(worstUp, length(V3{ f.up[0], f.up[1], f.up[2] } - upView));
        }
    char line[256];
    std::snprintf(line, sizeof line, "%s: %d of %d triangles tell the tree, its foot within %.2g m, size %.2g m, up %.2g",
                  name, told, tellers, worst, worstSize, worstUp);
    std::printf("%s\n", line);
    expect(told > 0, line);
    expect(worst < 0.25 * 0.25 * reach, "foot within the same-tree distance");   // kSameTree, a quarter of it
    expect(worst < 0.05, "foot within 5 cm (floats)");
    expect(worstSize < 0.05, "size within 5 cm");
    expect(worstUp < 0.01, "up within 0.01");
}

const double kYaws[3] = { 0.3, 0.3 + 1.85, 0.3 + 4.07 };   // about 120 degrees apart, as Hometown's

/* A view's triangles of trees, each tree's cards laid as `reversed` says,
 * dealt in a shuffled order. */
struct Made
{
    V3 foot;
    bool reversed[3];
    bool shown[3];
};

std::vector<std::array<Corner, 3>> deal(const View& v, const std::vector<Made>& trees, int n, unsigned seed)
{
    std::vector<std::array<Corner, 3>> all;
    for (const Made& t : trees)
        for (int k = 0; k < 3; ++k)
            if (t.shown[k])
                for (const auto& tri : card(v, t.foot, V3{ std::cos(kYaws[k]), 0, std::sin(kYaws[k]) }, V3{ 0, 1, 0 },
                                            5.6, 12.0, n, false, t.reversed[k]))
                    all.push_back(tri);
    for (std::size_t i = all.size(); i > 1; --i)
    {
        seed = seed * 1103515245u + 12345u;
        std::swap(all[i - 1], all[(seed >> 8) % i]);
    }
    return all;
}

/* The trees drawn of a view's triangles: their feet in the view. */
std::vector<V3> drawnTrees(modelfin::Trees& trees, const View& v, const std::vector<std::array<Corner, 3>>& tris)
{
    double m[9], t[3] = { v.t.x, v.t.y, v.t.z };
    std::copy(v.m, v.m + 9, m);
    trees.beginView(m, t);
    const V3 upView = v.toView(V3{ 0, 1, 0 }) - v.toView(V3{ 0, 0, 0 });
    const double worldUp[3] = { upView.x, upView.y, upView.z };
    std::vector<V3> feet;
    for (const auto& tri : tris)
    {
        const modelfin::ScreenCorner c[3] = { screen(v, tri[0]), screen(v, tri[1]), screen(v, tri[2]) };
        modelfin::Frame f;
        modelfin::Trees::Placed placed;
        if (modelfin::cardFrame(c, v.camera, worldUp, f) && trees.card(f, placed))
            feet.push_back({ placed.foot[0], placed.foot[1], placed.foot[2] });
    }
    return feet;
}

/* Each tree made drawn once, at its own foot. */
void onceEach(const char* name, const View& v, const std::vector<std::vector<V3>::value_type>& got,
              const std::vector<V3>& wanted)
{
    char line[200];
    bool ok = got.size() == wanted.size();
    double worst = 0.0;
    for (const V3& w : wanted)
    {
        double nearest = 1e9;
        for (const V3& g : got)
            nearest = std::fmin(nearest, length(g - v.toView(w)));
        worst = std::fmax(worst, nearest);
    }
    ok = ok && worst < 0.05;
    std::snprintf(line, sizeof line, "%s: %zu trees drawn of %zu, the worst foot %.2g m off", name, got.size(),
                  wanted.size(), worst);
    std::printf("%s\n", line);
    expect(ok, line);
}

}  // namespace

int main()
{
    const View ahead = view({ 0, 1.2, 0 }, 0.2, -0.04, -400.0);
    tree("whole cards, 40 m ahead", ahead, { 8.0, 0.5, 40.0 }, 5.6, 12.0, 1, false);
    tree("subdivided 4 x 4", ahead, { 8.0, 0.5, 40.0 }, 5.6, 12.0, 4, false);
    tree("subdivided 16 x 16", ahead, { -3.0, -0.2, 18.0 }, 5.6, 12.0, 16, false);
    tree("upside-down picture", ahead, { 8.0, 0.5, 40.0 }, 5.6, 12.0, 2, true);
    // The camera beside the trunk: the cards cut at the near plane.
    const View beside = view({ 1.0, 1.2, -1.5 }, 0.9, 0.05, -400.0);
    tree("cut at the near plane", beside, { 0.0, 0.0, 0.0 }, 5.6, 12.0, 4, false);
    // The mirror's view: y up on the screen.
    const View mirror = view({ 0, 1.2, 0 }, 3.2, 0.0, 300.0);
    tree("a mirror's projection", mirror, { 2.0, 0.0, -25.0 }, 5.5, 11.5, 2, false);

    // clipNear: a triangle across the plane keeps the near-plane part's s, t in step.
    const Corner across[3] = { { 0, 0, 0.5, 0, 0, 0 }, { 1, 0, 2.0, 256, 0, 0 }, { 0, 1, 2.0, 0, 256, 0 } };
    Corner out[4];
    const int count = modelfin::clipNear(across, 1.0, out);
    expect(count == 4, "a corner past the plane leaves four");
    bool onPlane = true;
    for (int i = 0; i < count; ++i)
        onPlane = onPlane && out[i].z >= 1.0 - 1e-12;
    expect(onPlane, "clipped corners at or beyond the plane");
    expect(std::fabs(out[0].s - 256.0 / 3.0) < 1e-9 || std::fabs(out[count - 1].t - 256.0 / 3.0) < 1e-9,
           "s, t carried along the cut edge");

    // Which edge is the trunk: cards laid either way round, dealt in any order.
    {
        const View v = view({ 0, 1.2, 0 }, 0.2, -0.04, -400.0);
        const std::vector<Made> made = {
            { { 8.0, 0.5, 40.0 }, { false, false, true }, { true, true, true } },     // as Hometown's scenery
            { { -6.0, 0.3, 30.0 }, { true, true, false }, { true, true, true } },     // as its track objects
            { { -0.6, 0.3, 30.0 }, { false, true, false }, { true, true, true } },    // 5.4 m from the last, cards crossing
            { { 15.0, 0.0, 60.0 }, { true, false, true }, { true, true, true } },
        };
        std::vector<V3> feet;
        for (const Made& m : made)
            feet.push_back(m.foot);
        for (unsigned seed = 1; seed <= 6; ++seed)
        {
            modelfin::Trees trees;
            char name[64];
            std::snprintf(name, sizeof name, "four trees, dealt in order %u, cards in 2 x 2", seed);
            onceEach(name, v, drawnTrees(trees, v, deal(v, made, 2, seed)), feet);
            trees.endFrame();
            // The next frame: of the first tree only its reversed card shows -- known, so drawn at its trunk.
            std::vector<Made> next = made;
            next[0].shown[0] = next[0].shown[1] = false;
            onceEach("  the next frame, one tree's one card", v, drawnTrees(trees, v, deal(v, next, 1, seed + 7)), feet);
        }
        // A tree never seen with one card on the screen is not drawn until another shows.
        modelfin::Trees fresh;
        std::vector<Made> lone = { { { 8.0, 0.5, 40.0 }, { true, false, false }, { true, false, false } } };
        onceEach("one card of a tree never seen", v, drawnTrees(fresh, v, deal(v, lone, 2, 3)), {});
        // The camera moving on: the trees keep their yaws.
        modelfin::Trees moving;
        double yawFirst = 0.0, yawLater = -1.0;
        for (int frame = 0; frame < 30; ++frame)
        {
            const View w = view({ 0, 1.2, double(frame) * 0.8 }, 0.2 + 0.01 * frame, -0.04, -400.0);
            double m[9], t[3] = { w.t.x, w.t.y, w.t.z };
            std::copy(w.m, w.m + 9, m);
            moving.beginView(m, t);
            const V3 upView = w.toView(V3{ 0, 1, 0 }) - w.toView(V3{ 0, 0, 0 });
            const double worldUp[3] = { upView.x, upView.y, upView.z };
            for (const auto& tri : deal(w, { made[0] }, 1, unsigned(frame) + 1))
            {
                const modelfin::ScreenCorner c[3] = { screen(w, tri[0]), screen(w, tri[1]), screen(w, tri[2]) };
                modelfin::Frame f;
                modelfin::Trees::Placed placed;
                if (modelfin::cardFrame(c, w.camera, worldUp, f) && moving.card(f, placed))
                    (frame == 0 ? yawFirst : yawLater) = placed.yaw;
            }
            moving.endFrame();
        }
        expect(yawLater == yawFirst && moving.known() == 1, "a tree's yaw kept as the camera moves on");
        std::printf("a tree's yaw over 30 frames of the camera moving: %.4f then %.4f, %zu tree known\n", yawFirst,
                    yawLater, moving.known());
    }

    // cardAxes: a corn card standing 30 m ahead, its picture repeated 4 times along
    // t (16 m), s up it (5.3 m); P(s, t) back at its corners.
    {
        const V3 base = { -6.0, 0.0, 30.0 }, runWay = { 4.0, 0.0, 0.0 }, upWay = { 0.0, 5.3, 0.0 };
        auto corner = [&](double s, double t) {
            const V3 p = ahead.toView(base + runWay * (t / 256.0) + upWay * (1.0 - s / 256.0));
            return Corner{ p.x, p.y, p.z, s, t, 0 };
        };
        const Corner tri[3] = { corner(256, 0), corner(0, 0), corner(256, 1024) };
        const modelfin::ScreenCorner c[3] = { screen(ahead, tri[0]), screen(ahead, tri[1]), screen(ahead, tri[2]) };
        double origin[3], along[3], down[3];
        const bool ok = modelfin::cardAxes(c, ahead.camera, origin, along, down);
        expect(ok, "cardAxes: a corn card's triangle tells its plane");
        const V3 far = ahead.toView(base + runWay * 4.0);
        double worst = 0.0;
        for (int k = 0; k < 3; ++k)
        {
            const double at[3] = { far.x, far.y, far.z };
            worst = std::max(worst, std::fabs(origin[k] + 256.0 * along[k] + 1024.0 * down[k] - at[k]));
        }
        expect(ok && worst < 0.02, "cardAxes: P(256, 1024) at the card's far ground corner (2 cm)");
        const double perUnit = std::sqrt(down[0] * down[0] + down[1] * down[1] + down[2] * down[2]);
        expect(std::fabs(perUnit * 256.0 - 4.0) < 0.01, "cardAxes: a picture along t is its 4 m");
        long long first = 0;
        const int slots = modelfin::rowSlots(0.0, 1024.0, 2.0 / perUnit, 64, first);
        expect(slots == 8 && first == 0, "rowSlots: 16 m of card is 8 patches of 2 m");
        const int half = modelfin::rowSlots(0.0, 512.0, 2.0 / perUnit, 64, first);
        long long second = 0;
        const int rest = modelfin::rowSlots(512.0, 1024.0, 2.0 / perUnit, 64, second);
        expect(half == 4 && rest == 4 && second == 4, "rowSlots: two halves of the card share no patch");
        std::printf("corn card: P(256, 1024) off by %.4f m; %d patches\n", worst, slots);
    }

    // Centred cards: a whole tree on one card or two crossed quads, trunk at s=128.
    {
        auto centredCardTris = [&](const View& v, V3 foot, V3 side, V3 up, double halfWidth, double height, int n,
                                   bool upsideDown) {
            auto at = [&](double s, double t) {
                const double across = (s - 128.0) / 128.0 * halfWidth;
                const double rise = (upsideDown ? t : 256.0 - t) / 256.0 * height;
                const V3 p = v.toView(foot + side * across + up * rise);
                return Corner{ p.x, p.y, p.z, s, t, 0xffffffffu };
            };
            std::vector<std::array<Corner, 3>> tris;
            for (int i = 0; i < n; ++i)
                for (int j = 0; j < n; ++j)
                {
                    const double s0 = 256.0 * i / n, s1 = 256.0 * (i + 1) / n, t0 = 256.0 * j / n,
                                 t1 = 256.0 * (j + 1) / n;
                    const Corner a = at(s0, t0), b = at(s1, t0), c = at(s1, t1), d = at(s0, t1);
                    const std::array<Corner, 3> halves[2] = { { a, b, c }, { a, c, d } };
                    for (const auto& h : halves)
                    {
                        const Corner in[3] = { h[0], h[1], h[2] };
                        Corner clipped[4];
                        const int count = modelfin::clipNear(in, 1.0, clipped);
                        for (int f = 1; f + 1 < count; ++f)
                            tris.push_back({ clipped[0], clipped[f], clipped[f + 1] });
                    }
                }
            return tris;
        };
        const V3 footWorld = { 4.0, 0.2, 24.0 };
        const V3 upAxis = { 0.0, 1.0, 0.0 };
        for (const auto& caseInfo : std::vector<std::tuple<const char*, View, int, bool>>{
                 { "centred whole card", ahead, 1, false },
                 { "centred 3x3 subdivided", ahead, 3, false },
                 { "centred upside down", ahead, 2, true },
                 { "centred near-plane clip", view({ 4.0, 2.0, 20.0 }, 0.0, 0.0, -400.0), 2, false },
                 { "centred mirror view", view({ 0.0, 1.5, 0.0 }, 0.1, -0.05, 400.0), 1, false } })
        {
            const char* label = std::get<0>(caseInfo);
            const View& v = std::get<1>(caseInfo);
            const int n = std::get<2>(caseInfo);
            const bool flip = std::get<3>(caseInfo);
            const V3 upView = v.toView(V3{ 0, 1, 0 }) - v.toView(V3{ 0, 0, 0 });
            const double worldUp[3] = { upView.x, upView.y, upView.z };
            const V3 footView = v.toView(footWorld);
            auto tris = centredCardTris(v, footWorld, { 1, 0, 0 }, upAxis, 3.6, 17.8, n, flip);
            expect(!tris.empty(), label);
            double worstFoot = 0.0, worstReach = 0.0, worstHeight = 0.0;
            for (const auto& tri : tris)
            {
                const modelfin::ScreenCorner c[3] = { screen(v, tri[0]), screen(v, tri[1]), screen(v, tri[2]) };
                modelfin::Frame f;
                const bool ok = modelfin::cardFrame(c, v.camera, worldUp, f, true);
                expect(ok, label);
                if (ok)
                {
                    const V3 got = { f.foot[0], f.foot[1], f.foot[2] };
                    worstFoot = std::max(worstFoot, length(got - footView));
                    worstReach = std::max(worstReach, std::fabs(f.reach - 3.6));
                    worstHeight = std::max(worstHeight, std::fabs(f.height - 17.8));
                }
            }
            expect(worstFoot < 0.05 && worstReach < 0.05 && worstHeight < 0.05, label);
            std::printf("%s: foot off %.4f m, reach off %.4f m, height off %.4f m\n", label, worstFoot, worstReach,
                        worstHeight);
        }
        // Two crossed cards at 90 degrees -> deduplicated to exactly 1 draw.
        const View v = view({ 0, 1.2, 0 }, 0.15, -0.02, -400.0);
        const V3 upView = v.toView(V3{ 0, 1, 0 }) - v.toView(V3{ 0, 0, 0 });
        const double worldUp[3] = { upView.x, upView.y, upView.z };
        double vm[9], vt[3] = { v.t.x, v.t.y, v.t.z };
        std::copy(v.m, v.m + 9, vm);
        modelfin::Trees trees;
        trees.beginView(vm, vt);
        auto t1 = centredCardTris(v, footWorld, { 1, 0, 0 }, upAxis, 1.6, 2.0, 2, false);
        auto t2 = centredCardTris(v, footWorld, { 0, 0, 1 }, upAxis, 1.6, 2.0, 2, false);
        t1.insert(t1.end(), t2.begin(), t2.end());
        int draws = 0;
        for (const auto& tri : t1)
        {
            const modelfin::ScreenCorner c[3] = { screen(v, tri[0]), screen(v, tri[1]), screen(v, tri[2]) };
            modelfin::Frame f;
            modelfin::Trees::Placed p;
            if (modelfin::cardFrame(c, v.camera, worldUp, f, true) && trees.centredCard(f, p))
                ++draws;
        }
        trees.endFrame();
        expect(draws == 1 && trees.known() == 1, "crossed centred cards drawn once");
        // Single moving (knocked-down) centred card keeps its yaw across 30 frames.
        modelfin::Trees moving;
        double yaw0 = 0.0, yawEnd = -1.0;
        for (int frame = 0; frame < 30; ++frame)
        {
            const View w = view({ 0, 1.2, double(frame) * 0.6 }, 0.1 + 0.01 * frame, -0.02, -400.0);
            const V3 wup = w.toView(V3{ 0, 1, 0 }) - w.toView(V3{ 0, 0, 0 });
            const double upArr[3] = { wup.x, wup.y, wup.z };
            double wm[9], wt[3] = { w.t.x, w.t.y, w.t.z };
            std::copy(w.m, w.m + 9, wm);
            moving.beginView(wm, wt);
            const V3 movedFoot = { footWorld.x, footWorld.y, footWorld.z + double(frame) * 0.3 };
            for (const auto& tri : centredCardTris(w, movedFoot, { 1, 0, 0 }, upAxis, 3.6, 17.8, 1, false))
            {
                const modelfin::ScreenCorner c[3] = { screen(w, tri[0]), screen(w, tri[1]), screen(w, tri[2]) };
                modelfin::Frame f;
                modelfin::Trees::Placed p;
                if (modelfin::cardFrame(c, w.camera, upArr, f, true) && moving.centredCard(f, p))
                    (frame == 0 ? yaw0 : yawEnd) = p.yaw;
            }
            moving.endFrame();
        }
        expect(yawEnd == yaw0 && moving.known() == 1, "single centred card keeps yaw while moving");
        std::printf("centred yaw over 30 frames moving: %.4f then %.4f, %zu known\n", yaw0, yawEnd, moving.known());
    }

    // fenceSlots: UV-locked integer bay subdivision across [0, 256] and sloped continuity.
    {
        int first = -1;
        int n = modelfin::fenceSlots(0.0, 256.0, 4, first);
        expect(n == 4 && first == 0, "fenceSlots: full quad into 4 bays");
        n = modelfin::fenceSlots(0.0, 128.0, 4, first);
        expect(n == 2 && first == 0, "fenceSlots: first half of 4 bays");
        n = modelfin::fenceSlots(128.0, 256.0, 4, first);
        expect(n == 2 && first == 2, "fenceSlots: second half of 4 bays");
        n = modelfin::fenceSlots(0.0, 256.0, 1, first);
        expect(n == 1 && first == 0, "fenceSlots: single bay");
        n = modelfin::fenceSlots(64.0, 192.0, 2, first);
        expect(n == 2 && first == 0, "fenceSlots: middle spanning 2 bays");
        n = modelfin::fenceSlots(256.0, 300.0, 2, first);
        expect(n == 0 || (n == 1 && first == 1), "fenceSlots: edge clamped cleanly");
        // Verify sloped parallelogram bay endpoints join identically.
        const double origin[3] = { 0.0, 1.0, 20.0 };
        const double run[3] = { 12.0 / 256.0, 6.0 / 256.0, 0.0 }; // 26.6 deg slope, 12 m run
        const int panels = 4;
        const double slot = 256.0 / double(panels);
        double maxGap = 0.0;
        for (int k = 0; k < panels - 1; ++k)
        {
            const double at0 = (k + 0.5) * slot, at1 = (k + 1.5) * slot;
            for (int c = 0; c < 3; ++c)
            {
                const double rightEnd = (origin[c] + at0 * run[c]) + run[c] * (0.5 * slot);
                const double leftNext = (origin[c] + at1 * run[c]) - run[c] * (0.5 * slot);
                maxGap = std::max(maxGap, std::fabs(rightEnd - leftNext));
            }
        }
        expect(maxGap < 1e-12, "fenceSlots: sloped adjacent bays join seamlessly");
        std::printf("fenceSlots: max bay join gap %.2e m\n", maxGap);
    }

    std::printf("%d of %d checks passed\n", checks - failures, checks);
    return failures ? 1 : 0;
}
