#ifndef LIB_MODELFIN_H_
#define LIB_MODELFIN_H_

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

/* The 3D trees' geometry (src/lib/thrashmodels.cpp), on its own so that
 * tools/model_fin_checks.cpp can hold it to made-up cards and views.
 *
 * A card of the game's tree reaches the renderer as triangles on the screen:
 * each corner's x, y, 1/w and its texture coordinates s, t (Glide's, 0 to 256
 * over the picture).  Back in the view -- z = 1/w, x and y through the
 * projection (sub_4bf4c0's: screen = centre + scale * view / z) -- the card's
 * plane is P(s, t) = O + s A + t B, from any three corners that span some of
 * the picture: a whole card, or a piece the game cut or subdivided.  The
 * picture's trunk is on its right edge, its foot on the bottom one: P(256,
 * 256), up -B, 256 |B| tall, the card reaching 256 |A| from it.  But the game
 * lays the picture on a third of Hometown's cards the other way round, the
 * trunk at the card's far edge (the polygon's corners in the other order, its
 * flags the same: 191 of its 557), so a card alone cannot say which of its
 * two upright edges the trunk stands on -- P(256, 256) or P(0, 256).  The edge
 * it shares with another card of the tree is the trunk (Trees, below). */
namespace modelfin
{

constexpr double kGlideSpan = 256.0;
constexpr double kLeastDet = 1e-3;     // three corners whose s, t span no area tell nothing
constexpr double kLeastSize = 0.3;     // m: a card smaller is no tree
constexpr double kMostSize = 80.0;     // m: nor one larger
constexpr double kUpsideDown = -0.5;   // the card's up this much against the world's: its picture runs the other way

struct Camera
{
    double scaleX, scaleY, centreX, centreY;
};

struct ScreenCorner
{
    double x, y, oow, s, t;
};

struct Frame
{
    double foot[3];     // the picture's trunk's foot, P(256, 256)
    double other[3];    // the card's other upright edge's, P(0, 256): the trunk's on a card laid the other way
    double up[3];       // unit
    double reach;       // m, from one edge to the other
    double height;      // m
};

inline double dot(const double a[3], const double b[3]) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }

/* The tree a card's triangle tells; false for a triangle that tells none (at
 * the eye, spanning none of the picture, or a size no tree has).  worldUp, the
 * world's up in the view (unit), turns a card whose picture runs upside down;
 * null for none known. */
inline bool cardFrame(const ScreenCorner (&c)[3], const Camera& camera, const double* worldUp, Frame& out,
                      bool centred = false)
{
    double p[3][3];
    for (int i = 0; i < 3; ++i)
    {
        if (!(c[i].oow > 0.0))
            return false;
        const double z = 1.0 / c[i].oow;
        p[i][0] = (c[i].x - camera.centreX) * z / camera.scaleX;
        p[i][1] = (c[i].y - camera.centreY) * z / camera.scaleY;
        p[i][2] = z;
    }
    const double m[3][3] = { { 1.0, c[0].s, c[0].t }, { 1.0, c[1].s, c[1].t }, { 1.0, c[2].s, c[2].t } };
    const double det = m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                     + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
    if (!(std::fabs(det) > kLeastDet))
        return false;
    double inv[3][3];
    inv[0][0] = (m[1][1] * m[2][2] - m[1][2] * m[2][1]) / det;
    inv[0][1] = (m[0][2] * m[2][1] - m[0][1] * m[2][2]) / det;
    inv[0][2] = (m[0][1] * m[1][2] - m[0][2] * m[1][1]) / det;
    inv[1][0] = (m[1][2] * m[2][0] - m[1][0] * m[2][2]) / det;
    inv[1][1] = (m[0][0] * m[2][2] - m[0][2] * m[2][0]) / det;
    inv[1][2] = (m[0][2] * m[1][0] - m[0][0] * m[1][2]) / det;
    inv[2][0] = (m[1][0] * m[2][1] - m[1][1] * m[2][0]) / det;
    inv[2][1] = (m[0][1] * m[2][0] - m[0][0] * m[2][1]) / det;
    inv[2][2] = (m[0][0] * m[1][1] - m[0][1] * m[1][0]) / det;
    double origin[3], along[3], down[3];
    for (int k = 0; k < 3; ++k)
    {
        origin[k] = inv[0][0] * p[0][k] + inv[0][1] * p[1][k] + inv[0][2] * p[2][k];
        along[k] = inv[1][0] * p[0][k] + inv[1][1] * p[1][k] + inv[1][2] * p[2][k];
        down[k] = inv[2][0] * p[0][k] + inv[2][1] * p[1][k] + inv[2][2] * p[2][k];
    }
    out.reach = std::sqrt(dot(along, along)) * (centred ? 0.5 * kGlideSpan : kGlideSpan);
    out.height = std::sqrt(dot(down, down)) * kGlideSpan;
    if (!(out.reach > kLeastSize && out.reach < kMostSize && out.height > kLeastSize && out.height < kMostSize))
        return false;
    const double length = out.height / kGlideSpan;
    for (int k = 0; k < 3; ++k)
        out.up[k] = -down[k] / length;
    // The foot on the picture's bottom edge (t 256) -- its top (t 0) when it is laid upside down.
    double bottom = kGlideSpan;
    if (worldUp && dot(out.up, worldUp) < kUpsideDown)
    {
        bottom = 0.0;
        for (int k = 0; k < 3; ++k)
            out.up[k] = -out.up[k];
    }
    if (centred)
    {
        for (int k = 0; k < 3; ++k)
            out.foot[k] = out.other[k] = origin[k] + 0.5 * kGlideSpan * along[k] + bottom * down[k];
    }
    else
    {
        for (int k = 0; k < 3; ++k)
        {
            out.foot[k] = origin[k] + kGlideSpan * along[k] + bottom * down[k];
            out.other[k] = origin[k] + bottom * down[k];
        }
    }
    return true;
}

/* A card's plane in the view from one of its triangles: P(s, t) = origin +
 * s along + t down, s and t the picture's (0 to kGlideSpan a picture, more
 * where the card repeats it).  False for a triangle at the eye or spanning
 * none of the picture. */
inline bool cardAxes(const ScreenCorner (&c)[3], const Camera& camera, double origin[3], double along[3], double down[3])
{
    double p[3][3];
    for (int i = 0; i < 3; ++i)
    {
        if (!(c[i].oow > 0.0))
            return false;
        const double z = 1.0 / c[i].oow;
        p[i][0] = (c[i].x - camera.centreX) * z / camera.scaleX;
        p[i][1] = (c[i].y - camera.centreY) * z / camera.scaleY;
        p[i][2] = z;
    }
    const double m[3][3] = { { 1.0, c[0].s, c[0].t }, { 1.0, c[1].s, c[1].t }, { 1.0, c[2].s, c[2].t } };
    const double det = m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                     + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
    if (!(std::fabs(det) > kLeastDet))
        return false;
    const double inv[3][3] = {
        { (m[1][1] * m[2][2] - m[1][2] * m[2][1]) / det, (m[0][2] * m[2][1] - m[0][1] * m[2][2]) / det,
          (m[0][1] * m[1][2] - m[0][2] * m[1][1]) / det },
        { (m[1][2] * m[2][0] - m[1][0] * m[2][2]) / det, (m[0][0] * m[2][2] - m[0][2] * m[2][0]) / det,
          (m[0][2] * m[1][0] - m[0][0] * m[1][2]) / det },
        { (m[1][0] * m[2][1] - m[1][1] * m[2][0]) / det, (m[0][1] * m[2][0] - m[0][0] * m[2][1]) / det,
          (m[0][0] * m[1][1] - m[0][1] * m[1][0]) / det },
    };
    for (int k = 0; k < 3; ++k)
    {
        origin[k] = inv[0][0] * p[0][k] + inv[0][1] * p[1][k] + inv[0][2] * p[2][k];
        along[k] = inv[1][0] * p[0][k] + inv[1][1] * p[1][k] + inv[1][2] * p[2][k];
        down[k] = inv[2][0] * p[0][k] + inv[2][1] * p[1][k] + inv[2][2] * p[2][k];
    }
    return true;
}

/* A field's row of plants along a card (a "row" model): where along the run
 * (the picture's coordinate across the plants' way up, rowFrom to rowTo over
 * the triangle) a slot of `slot` (in the same coordinate) stands, its middle
 * at (k + 0.5) slot: the first k and the count, at most `most`. */
inline int rowSlots(double rowFrom, double rowTo, double slot, int most, long long& first)
{
    if (!(slot > 0.0) || !(rowTo > rowFrom))
        return 0;
    first = (long long)std::ceil(rowFrom / slot - 0.5);
    const long long last = (long long)std::ceil(rowTo / slot - 0.5) - 1;
    const long long count = last - first + 1;
    return count <= 0 ? 0 : int(count > most ? most : count);
}

/* A UV-locked fence quad subdivided into `panels` equal integer bays across
 * [0, kGlideSpan]: returns how many bays intersect the triangle's run span
 * [runFrom, runTo] and sets `first` to the lowest bay index (0..panels-1). */
inline int fenceSlots(double runFrom, double runTo, int panels, int& first)
{
    if (panels <= 0 || !(runTo >= runFrom))
        return 0;
    const double slot = kGlideSpan / double(panels);
    const double eps = 1e-3 * slot;
    const double lo = std::max(0.0, std::min(kGlideSpan, runFrom + eps));
    const double hi = std::max(0.0, std::min(kGlideSpan, runTo - eps));
    if (runTo <= 0.0 || runFrom >= kGlideSpan)
        return 0;
    first = std::max(0, std::min(panels - 1, int(std::floor(lo / slot))));
    const int last = std::max(0, std::min(panels - 1, int(std::ceil(hi / slot)) - 1));
    if (last < first)
        return 0;
    return last - first + 1;
}

/* A triangle in the view cut where it comes nearer than `nearest` (z): the
 * polygon left, 0 to 4 corners, each carrying its attributes along the edge it
 * was cut on.  Corner: x, y, z, s, t and a colour. */
template <typename Corner>
int clipNear(const Corner (&in)[3], double nearest, Corner (&out)[4])
{
    int count = 0;
    for (int i = 0; i < 3; ++i)
    {
        const Corner& a = in[i];
        const Corner& b = in[(i + 1) % 3];
        const bool aIn = a.z >= nearest, bIn = b.z >= nearest;
        if (aIn)
            out[count++] = a;
        if (aIn != bIn)
        {
            const double f = (nearest - a.z) / (b.z - a.z);
            Corner c = a;
            c.x = a.x + (b.x - a.x) * f;
            c.y = a.y + (b.y - a.y) * f;
            c.z = nearest;
            c.s = a.s + (b.s - a.s) * f;
            c.t = a.t + (b.t - a.t) * f;
            out[count++] = c;
        }
    }
    return count;
}

/* The trees of the views drawn: which card's edge is a tree's trunk, which
 * tree is drawn already, and each tree's yaw from frame to frame.
 *
 * A view (beginView) draws each tree once: the first card that says where its
 * trunk stands.  A card's two upright edges are the candidates; one is the
 * trunk when it is a tree's of an earlier frame (within kFollow in the world,
 * where the tree is followed as it moves -- one knocked down) or when it is
 * an edge of another card of this view (within kShared of its reach): the
 * three cards of a tree meet at the trunk and nowhere else.  A card that says
 * neither waits for the next card of its tree; a tree whose one card alone is
 * on the screen and was never seen before is not drawn until another shows.
 * A card with an edge at a tree drawn already (within kSameTree of its
 * reach) is part of it and draws nothing.  Trees not seen for kForgetFrames
 * are forgotten.  The world is the view's inverse: a point p of the view is
 * (p - T) M^T there (setModelView's M and T). */
class Trees
{
public:
    static constexpr double kSameTree = 0.25;      // of the reach: an edge this near a drawn tree's foot is its
    static constexpr double kShared = 0.05;        // of the reach: two cards' edges this near are one edge
    static constexpr double kFollow = 1.5;         // m: a tree this near last frame's is that one
    static constexpr std::uint32_t kForgetFrames = 300;

    struct Placed
    {
        double foot[3];
        double up[3];
        double reach, height;
        double yaw;             // radians, the tree's own
    };

    void beginView(const double matrix[9], const double move[3])
    {
        std::copy(matrix, matrix + 9, m_matrix);
        std::copy(move, move + 3, m_move);
        m_drawn.clear();
        m_waiting.clear();
    }

    void endFrame()
    {
        m_drawn.clear();
        m_waiting.clear();
        ++m_frame;
        if (m_frame % 64 == 0)
            m_known.erase(std::remove_if(m_known.begin(), m_known.end(),
                                         [&](const Known& k) { return m_frame - k.seen > kForgetFrames; }),
                          m_known.end());
    }

    std::size_t known() const { return m_known.size(); }

    /* A card: true and the tree to draw when it is to be drawn now. */
    bool card(const Frame& f, Placed& placed)
    {
        const double* edges[2] = { f.foot, f.other };
        for (const Drawn& d : m_drawn)
            for (const double* e : edges)
                if (near(e, d.foot, kSameTree * d.reach))
                    return false;
        // A tree of an earlier frame at one of the edges.
        int trunk = -1;
        Known* known = nullptr;
        double best = kFollow * kFollow;
        for (int k = 0; k < 2; ++k)
        {
            double world[3];
            toWorld(edges[k], world);
            for (Known& i : m_known)
            {
                const double d[3] = { world[0] - i.world[0], world[1] - i.world[1], world[2] - i.world[2] };
                if (dot(d, d) < best)
                {
                    best = dot(d, d);
                    known = &i;
                    trunk = k;
                }
            }
        }
        // Or an edge another card of this view has too -- another card: a piece
        // of this one (its other half, or a piece the game cut) has both.
        bool waiting = false;
        if (trunk < 0)
            for (std::size_t w = 0; w < m_waiting.size() && trunk < 0; ++w)
            {
                const double within = kShared * f.reach;
                if (near(edges[0], m_waiting[w].edges[0], within) && near(edges[1], m_waiting[w].edges[1], within))
                {
                    waiting = true;
                    continue;
                }
                for (int k = 0; k < 2 && trunk < 0; ++k)
                    for (int j = 0; j < 2; ++j)
                        if (near(edges[k], m_waiting[w].edges[j], within))
                        {
                            trunk = k;
                            break;
                        }
            }
        if (trunk < 0)
        {
            if (waiting)
                return false;
            Waiting w;
            for (int k = 0; k < 3; ++k)
            {
                w.edges[0][k] = f.foot[k];
                w.edges[1][k] = f.other[k];
            }
            m_waiting.push_back(w);
            return false;
        }
        double world[3];
        toWorld(edges[trunk], world);
        if (!known)
        {
            m_known.push_back({ { world[0], world[1], world[2] }, yawOf(world), m_frame });
            known = &m_known.back();
        }
        std::copy(world, world + 3, known->world);
        known->seen = m_frame;
        std::copy(edges[trunk], edges[trunk] + 3, placed.foot);
        std::copy(f.up, f.up + 3, placed.up);
        placed.reach = f.reach;
        placed.height = f.height;
        placed.yaw = known->yaw;
        m_drawn.push_back({ { placed.foot[0], placed.foot[1], placed.foot[2] }, f.reach });
        return true;
    }

    /* A whole-card or crossed-card tree (its trunk at the picture's middle,
     * cardFrame's centred mode): drawn at once from its first card, with later
     * triangles or crossed quads at the same foot skipped. */
    bool centredCard(const Frame& f, Placed& placed)
    {
        for (const Drawn& d : m_drawn)
            if (near(f.foot, d.foot, kSameTree * d.reach))
                return false;
        double world[3];
        toWorld(f.foot, world);
        Known* known = nullptr;
        double best = kFollow * kFollow;
        for (Known& i : m_known)
        {
            const double d[3] = { world[0] - i.world[0], world[1] - i.world[1], world[2] - i.world[2] };
            if (dot(d, d) < best)
            {
                best = dot(d, d);
                known = &i;
            }
        }
        if (!known)
        {
            m_known.push_back({ { world[0], world[1], world[2] }, yawOf(world), m_frame });
            known = &m_known.back();
        }
        std::copy(world, world + 3, known->world);
        known->seen = m_frame;
        std::copy(f.foot, f.foot + 3, placed.foot);
        std::copy(f.up, f.up + 3, placed.up);
        placed.reach = f.reach;
        placed.height = f.height;
        placed.yaw = known->yaw;
        m_drawn.push_back({ { placed.foot[0], placed.foot[1], placed.foot[2] }, f.reach });
        return true;
    }

private:
    struct Drawn
    {
        double foot[3];
        double reach;
    };
    struct Waiting
    {
        double edges[2][3];
    };
    struct Known
    {
        double world[3];
        double yaw;
        std::uint32_t seen;
    };

    static bool near(const double a[3], const double b[3], double within)
    {
        const double d[3] = { a[0] - b[0], a[1] - b[1], a[2] - b[2] };
        return dot(d, d) < within * within;
    }

    void toWorld(const double view[3], double world[3]) const
    {
        for (int j = 0; j < 3; ++j)
            world[j] = (view[0] - m_move[0]) * m_matrix[j * 3 + 0] + (view[1] - m_move[1]) * m_matrix[j * 3 + 1]
                     + (view[2] - m_move[2]) * m_matrix[j * 3 + 2];
    }

    /* A new tree's yaw, from where it stands (half-metre cells): the same tree
     * the same yaw, race after race. */
    static double yawOf(const double world[3])
    {
        std::uint32_t hash = 2166136261u;
        for (int k = 0; k < 3; ++k)
        {
            const std::int32_t cell = std::int32_t(std::lround(world[k] * 2.0));
            for (int b = 0; b < 4; ++b)
                hash = (hash ^ std::uint32_t((cell >> (8 * b)) & 0xff)) * 16777619u;
        }
        return double(hash % 3600u) * (3.14159265358979323846 / 1800.0);
    }

    double m_matrix[9] = { 1, 0, 0, 0, 1, 0, 0, 0, 1 };
    double m_move[3] = {};
    std::vector<Drawn> m_drawn;
    std::vector<Waiting> m_waiting;
    std::vector<Known> m_known;
    std::uint32_t m_frame = 0;
};

}  // namespace modelfin

#endif
