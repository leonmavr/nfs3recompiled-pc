#include "native_car_stats.h"
#include "native_car_classes.h"
#include "native_hud_font.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <array>
#include <map>
#include <memory>
#include <string>
#include <vector>

/* Port: a car's stats under the turning car on the car screens (car1, car2).
 *
 * Three rows -- ACCELERATION, TOP SPEED, HANDLING -- each a label in the HUD's
 * font and a bar of kSegments pointed segments side by side,
 * <=====><=====><=====>, filled from the left, triangles and all, by the stat:
 * a share of the best any installed car has, 1 for that car, so a full bar is
 * the best car in the game and an empty one is 0.  The shares, and how each is
 * measured from the car's carp.txt, are tools/car_stats.py's, written to
 * gamedata/carstats.txt; a car not in it shows no bars.
 *
 * The screen's own handler (onCarFrame, native_frontend_cars.cpp) names the car
 * each pass (carStatsShown); the bars are drawn while it does, as the overlay's
 * menu layer (OverlayMenu, include/lib/overlay.h), over the finished menu
 * frame.  The menus are 640x480 at 4:3, so the overlay's units are the menu's
 * pixels.  A new car's bars move to its stats over kEaseSeconds. */
namespace nfs3hp
{
namespace
{

namespace stats
{
constexpr int kStats = 3;
constexpr const char* kLabels[kStats] = { "ACCELERATION", "TOP SPEED", "HANDLING" };
constexpr const char* kFile = "gamedata/carstats.txt";
// Layout, menu pixels (640x480): under the turning car, over the car's logo, above RACE.
constexpr float kLeft = 300.0f;        // the labels' left edge
constexpr float kRight = 600.0f;       // the bars' right end
constexpr float kTop = 372.0f;         // the first row's top
constexpr float kRowHeight = 15.0f;    // from a row's top to the next one's
constexpr float kBarHeight = 9.0f;
constexpr float kLabelCap = 7.0f;      // a capital's height
constexpr float kLabelGap = 8.0f;      // between the longest label and the bars
constexpr int kSegments = 3;
constexpr float kSegmentGap = 1.0f;    // between one segment's tip and the next one's
constexpr float kPoint = 0.5f;         // a tip's depth, a share of the bar's height
constexpr float kOutline = 1.0f;       // the edge round each segment
// Colours, 0 to 1, and opacities.
constexpr float kFill[3] = { 1.0f, 0.80f, 0.12f };       // the stat: the HUD's yellow
constexpr float kEmpty[3] = { 0.07f, 0.06f, 0.20f };     // the rest: the HUD's navy
constexpr float kEdge[3] = { 0.55f, 0.62f, 0.95f };
constexpr float kLabel[3] = { 1.0f, 1.0f, 1.0f };
constexpr float kFillAlpha = 1.0f, kEmptyAlpha = 0.75f, kEdgeAlpha = 0.85f, kLabelAlpha = 1.0f;
// The tuning screen (cedbasic): the same rows at its top right, over its
// title's row, the car's own stat in yellow and the tuning's change past it --
// green where it gains, red where it loses -- with the change in per cent.
constexpr float kTuneLeft = 392.0f;
constexpr float kTuneRight = 590.0f;
constexpr float kTuneTop = 18.0f;
constexpr float kGain[3] = { 0.30f, 0.95f, 0.40f };
constexpr float kLoss[3] = { 0.95f, 0.25f, 0.20f };
constexpr float kChangeGap = 5.0f;             // between a bar's end and its per cent
constexpr float kChangeLeast = 0.005f;         // a change smaller than this is none
// Timing.
constexpr float kEaseSeconds = 0.3f;           // a new car's bars moving to its stats
constexpr Uint64 kShownNs = 200 * SDL_NS_PER_MS;   // no car screen pass for this long: the screen is gone
}  // namespace stats

using Shares = std::array<float, stats::kStats>;

/* The game's car tuning (sub_4a78d6 applies it as a race starts, to the car's
 * physics at car+0x528), the seven sliders in the order the Car Tuning screen
 * and the race record (+0x40) keep them: engine 0..2, brake balance -0.2..0.2,
 * steering 0.8..1.2, gear ratio 0.85..1.15, suspension 0.5..1.5, aero 0..2,
 * tires 0..2 (defaults 1, 0, 1, 1, 1, 1, 1: [0x55d024]).  What changes the two
 * bars it can:
 *   engine  each point i of the torque curve (41, 256 rpm apart) plus
 *           (e - 1) x -0.1 x torque x (mid - i) / (top - mid), mid the point
 *           of (minimum rpm + redline) / 2 and top the redline's (each >> 8,
 *           + 3): low end down and top end up for e over 1; top speed times
 *           1 + (e - 1) x 0.1 ([0x53dc68..70]);
 *   gears   every gear ratio times g, top speed over g;
 *   aero    top speed over 1 + (a - 1) x 0.05, downforce times
 *           1 + (a - 1) x 0.25 ([0x53dc5c..64]).
 * The others -- brakes, steering, suspension, downforce, tires -- shape the
 * handling, whose stat (tools/car_handling.py's corner model) is not worked
 * out here: its bar stays the car's own. */
namespace tune
{
constexpr int kSliders = 7;
constexpr int kEngine = 0, kGears = 3, kAero = 5;
constexpr float kDefaults[kSliders] = { 1.0f, 0.0f, 1.0f, 1.0f, 1.0f, 1.0f, 1.0f };
constexpr float kEngineTilt = -0.1f;      // [0x53dc6c]
constexpr float kEngineSpeed = 0.1f;      // [0x53dc70]
constexpr float kAeroSpeed = 0.05f;       // [0x53dc64]
constexpr int kTorquePoints = 41;
constexpr float kTorqueStep = 256.0f;     // rpm between the game's points
constexpr int kPointBias = 3;             // the tilt's points: (rpm >> 8) + 3
constexpr float kSpeedStep = 0.5f;        // m/s: the pull summed in steps this wide
}  // namespace tune

using Tuning = std::array<float, tune::kSliders>;

/* What the estimate needs of a car's carp.txt: its forward gears' rpm per m/s
 * (field 7, from the third: reverse and neutral first) and efficiencies (9),
 * its torque curve made the game's 41 points (10: 41 at 256 rpm or 21 at
 * 500), minimum rpm (12), redline (13) and top speed (14). */
struct Engine
{
    std::vector<float> v2r, efficiency;
    float torque[tune::kTorquePoints] = {};
    float minRpm = 0.0f, redline = 0.0f, vmax = 0.0f;
    bool ok = false;
};

std::map<std::string, Shares> s_shares;   // by folder, lower case
struct Art
{
    std::shared_ptr<OverlayArt> pictures;
    HudFont font;
};
std::unique_ptr<Art> s_art;
bool s_artFailed = false;

std::string s_root;                         // the game's folder, as setCarStatsFolder had it
std::map<std::string, Engine> s_engines;    // by folder, as read
Tuning s_tuning{};
Uint64 s_tuningNs = 0;                      // the tuning screen's last pass
x86::reg32 s_place = 0;
bool s_placeKnown = false;
Uint64 s_shownNs = 0;          // the car screen's last pass
Uint64 s_lastTickNs = 0;
Shares s_drawn{};              // the bars as drawn, easing to the car's shares
bool s_drawnValid = false;

std::string lower(std::string text)
{
    for (char& c : text)
        if (c >= 'A' && c <= 'Z')
            c = char(c - 'A' + 'a');
    return text;
}

const Art* art()
{
    if (s_art || s_artFailed)
        return s_art.get();
    auto made = std::make_unique<Art>();
    made->pictures = std::make_shared<OverlayArt>();
    if (!readHudFont(*made->pictures, made->font))
    {
        s_artFailed = true;
        SDL_Log("[CARS] stats: the HUD's font not read; no bars");
        return nullptr;
    }
    s_art = std::move(made);
    return s_art.get();
}

struct Point
{
    float x, y;
};

/* A convex polygon's part left of x = `cut` (Sutherland-Hodgman, one edge). */
std::vector<Point> leftOf(const std::vector<Point>& polygon, float cut)
{
    std::vector<Point> out;
    for (std::size_t i = 0; i < polygon.size(); ++i)
    {
        const Point a = polygon[i], b = polygon[(i + 1) % polygon.size()];
        const bool aIn = a.x <= cut, bIn = b.x <= cut;
        if (aIn)
            out.push_back(a);
        if (aIn != bIn)
        {
            const float t = (cut - a.x) / (b.x - a.x);
            out.push_back({ cut, a.y + (b.y - a.y) * t });
        }
    }
    return out;
}

/* A convex polygon as a fan of flat triangles. */
void addPolygon(std::vector<OverlayVertex>& vertices, const std::vector<Point>& polygon, const float colour[3],
                float alpha)
{
    for (std::size_t i = 1; i + 1 < polygon.size(); ++i)
        for (const Point& p : { polygon[0], polygon[i], polygon[i + 1] })
            vertices.push_back({ p.x, p.y, 0.0f, 0.0f, colour[0], colour[1], colour[2], alpha, OverlayQuad::Flat });
}

/* A segment, <=====>, from x0 to x1, grown by `grow` all round. */
std::vector<Point> segment(float x0, float x1, float top, float grow)
{
    using namespace stats;
    const float tip = kBarHeight * kPoint;
    const float mid = top + kBarHeight * 0.5f;
    const float t = top - grow, b = top + kBarHeight + grow;
    return { { x0 - grow, mid }, { x0 + tip, t }, { x1 - tip, t }, { x1 + grow, mid }, { x1 - tip, b },
             { x0 + tip, b } };
}

std::vector<float> numbers(const std::string& line)
{
    std::vector<float> out;
    const char* at = line.c_str();
    while (*at)
    {
        char* end = nullptr;
        const float value = SDL_strtod(at, &end) ;
        if (end == at)
        {
            ++at;
            continue;
        }
        out.push_back(value);
        at = end;
    }
    return out;
}

/* A car's carp.txt (the loose copy tools/extract_viv.py unpacks and
 * tools/car_perf.py keeps in step with car.viv's), read once. */
const Engine& engineOf(const std::string& folder)
{
    const auto known = s_engines.find(folder);
    if (known != s_engines.end())
        return known->second;
    Engine e;
    std::size_t size = 0;
    const std::string path = s_root + "gamedata/carmodel/" + folder + "/carp.txt";
    if (char* loaded = static_cast<char*>(SDL_LoadFile(path.c_str(), &size)))
    {
        const std::string all(loaded, size);
        SDL_free(loaded);
        std::map<int, std::vector<float>> fields;
        std::map<int, std::string> labels;
        std::size_t start = 0;
        std::string label;
        int field = -1;
        while (start < all.size())
        {
            std::size_t end = all.find('\n', start);
            if (end == std::string::npos)
                end = all.size();
            std::string line = all.substr(start, end - start);
            start = end + 1;
            while (!line.empty() && (line.back() == '\r' || line.back() == ' '))
                line.pop_back();
            const std::size_t open = line.rfind('(');
            if (!line.empty() && line.back() == ')' && open != std::string::npos)
            {
                field = SDL_atoi(line.c_str() + open + 1);
                labels[field] = line;
                continue;
            }
            if (field >= 0)
                fields[field] = numbers(line);
            field = -1;
        }
        auto has = [&](int f, std::size_t n) { return fields.count(f) && fields[f].size() >= n; };
        if (has(3, 1) && has(7, 3) && has(9, 3) && has(10, 2) && has(12, 1) && has(13, 1) && has(14, 1))
        {
            const int gears = int(fields[3][0]) - 2;   // reverse and neutral first
            for (int g = 0; g < gears && 2 + g < int(fields[7].size()) && 2 + g < int(fields[9].size()); ++g)
            {
                e.v2r.push_back(fields[7][std::size_t(2 + g)]);
                e.efficiency.push_back(fields[9][std::size_t(2 + g)]);
            }
            // the torque curve at the game's points: its own step from its label
            const std::vector<float>& curve = fields[10];
            const std::string& torqueLabel = labels[10];
            const float step = torqueLabel.find("500") != std::string::npos ? 500.0f : tune::kTorqueStep;
            for (int i = 0; i < tune::kTorquePoints; ++i)
            {
                const float at = float(i) * tune::kTorqueStep / step;
                const int k = SDL_min(int(at), int(curve.size()) - 1);
                const float f = at - float(k);
                const float next = curve[std::size_t(SDL_min(k + 1, int(curve.size()) - 1))];
                e.torque[i] = curve[std::size_t(k)] + (next - curve[std::size_t(k)]) * SDL_min(f, 1.0f);
            }
            e.minRpm = fields[12][0];
            e.redline = fields[13][0];
            e.vmax = fields[14][0];
            e.ok = !e.v2r.empty() && e.redline > e.minRpm && e.vmax > 0.0f;
        }
    }
    if (!e.ok)
        SDL_Log("[CARS] stats: %s's carp.txt not read for the tuning's estimate", folder.c_str());
    return s_engines.emplace(folder, e).first->second;
}

/* The top speed the tuning gives, as a share of the car's own. */
float topSpeedFactor(const Tuning& t)
{
    using namespace tune;
    return (1.0f + (t[kEngine] - 1.0f) * kEngineSpeed) / (1.0f + (t[kAero] - 1.0f) * kAeroSpeed) / t[kGears];
}

/* How hard the car pulls, tuned: the engine's torque at the best gear for each
 * speed (torque x efficiency x rpm per m/s, which is the force up to one factor
 * every car shares) summed from rest to `upTo`.  Only the ratio of two of these
 * is used, over the same speeds: a higher gear ratio pulls harder at each speed
 * but runs out sooner, and summed to each one's own top speed the two would all
 * but cancel. */
float pull(const Engine& e, const Tuning& t, float upTo)
{
    using namespace tune;
    float torque[kTorquePoints];
    const int mid = (int((e.minRpm + e.redline) * 0.5f) >> 8) + kPointBias;
    const int top = (int(e.redline) >> 8) + kPointBias;
    for (int i = 0; i < kTorquePoints; ++i)
    {
        torque[i] = e.torque[i];
        if (top != mid)
            torque[i] += (t[kEngine] - 1.0f) * kEngineTilt * e.torque[i] * float(mid - i) / float(top - mid);
    }
    auto torqueAt = [&](float rpm) {
        const float at = SDL_clamp(rpm / kTorqueStep, 0.0f, float(kTorquePoints - 1));
        const int k = SDL_min(int(at), kTorquePoints - 2);
        return torque[k] + (torque[k + 1] - torque[k]) * (at - float(k));
    };
    float sum = 0.0f;
    for (float v = kSpeedStep * 0.5f; v < upTo; v += kSpeedStep)
    {
        float best = 0.0f;
        for (std::size_t g = 0; g < e.v2r.size(); ++g)
        {
            const float v2r = e.v2r[g] * t[kGears];
            const float rpm = v * v2r;
            if (rpm > e.redline)
                continue;
            best = SDL_max(best, torqueAt(SDL_max(rpm, e.minRpm)) * e.efficiency[g] * v2r);
        }
        sum += best * kSpeedStep;
    }
    return sum;
}

/* The car's shares, tuned: acceleration by the tuned pull against the
 * untuned, from rest to the lower of their two top speeds; top speed by the
 * tuned top speed; handling as it is. */
Shares tunedShares(const Shares& own, const Engine& e, const Tuning& t)
{
    Shares out = own;
    if (!e.ok)
        return out;
    Tuning untuned;
    for (int i = 0; i < tune::kSliders; ++i)
        untuned[std::size_t(i)] = tune::kDefaults[i];
    const float upTo = e.vmax * SDL_min(1.0f, topSpeedFactor(t));
    const float before = pull(e, untuned, upTo);
    if (before > 0.0f)
        out[0] = own[0] * pull(e, t, upTo) / before;
    out[1] = own[1] * topSpeedFactor(t);
    return out;
}

/* A bar filled to `share`; with a `base` (0 or more), yellow to the lesser of
 * the two and green (a gain) or red (a loss) between them. */
void addBar(std::vector<OverlayVertex>& vertices, float x0, float x1, float top, float share, float base = -1.0f)
{
    using namespace stats;
    const float width = (x1 - x0 - kSegmentGap * float(kSegments - 1)) / float(kSegments);
    const bool change = base >= 0.0f && SDL_fabsf(share - base) >= kChangeLeast;
    const float lesser = change ? SDL_min(share, base) : share;
    const float greater = change ? SDL_max(share, base) : share;
    const float fill = x0 + SDL_clamp(lesser, 0.0f, 1.0f) * (x1 - x0);
    const float reach = x0 + SDL_clamp(greater, 0.0f, 1.0f) * (x1 - x0);
    const float* delta = share > base ? kGain : kLoss;
    for (int k = 0; k < kSegments; ++k)
    {
        const float s0 = x0 + float(k) * (width + kSegmentGap), s1 = s0 + width;
        addPolygon(vertices, segment(s0, s1, top, kOutline), kEdge, kEdgeAlpha);
        const std::vector<Point> inside = segment(s0, s1, top, 0.0f);
        addPolygon(vertices, inside, kEmpty, kEmptyAlpha);
        if (change && reach > s0)
            addPolygon(vertices, reach >= s1 + kOutline ? inside : leftOf(inside, reach), delta, kFillAlpha);
        if (fill > s0)
            addPolygon(vertices, fill >= s1 + kOutline ? inside : leftOf(inside, fill), kFill, kFillAlpha);
    }
}

void draw(const Art& a, const Shares& shares, const Shares* base = nullptr)
{
    using namespace stats;
    const float left = base ? kTuneLeft : kLeft, right = base ? kTuneRight : kRight;
    const float first = base ? kTuneTop : kTop;
    auto overlay = std::make_shared<Overlay>();
    overlay->art = a.pictures;
    const float scale = kLabelCap / a.font.capTexels;   // menu pixels a texel
    float labelW = 0.0f;
    for (const char* label : kLabels)
        labelW = SDL_max(labelW, hudTextAdvance(a.font, label) * scale);
    const float barLeft = left + labelW + kLabelGap;
    for (int row = 0; row < kStats; ++row)
    {
        const float top = first + kRowHeight * float(row);
        const float mid = top + kBarHeight * 0.5f;
        const float textTop = mid - kLabelCap * 0.5f - a.font.capTop * scale;
        addHudText(overlay->quads, *a.pictures, a.font, left, textTop, scale, kLabels[row], kLabel, kLabelAlpha);
        const float share = shares[std::size_t(row)];
        if (!base)
        {
            addBar(overlay->vertices, barLeft, right, top, share);
            continue;
        }
        const float own = (*base)[std::size_t(row)];
        addBar(overlay->vertices, barLeft, right, top, share, own);
        if (own > 0.0f && SDL_fabsf(share - own) >= kChangeLeast)
        {
            char text[16];
            SDL_snprintf(text, sizeof text, "%+d%%", int(SDL_lroundf((share / own - 1.0f) * 100.0f)));
            addHudText(overlay->quads, *a.pictures, a.font, right + kChangeGap, textTop, scale, text,
                       share > own ? kGain : kLoss, kLabelAlpha);
        }
    }
    win32::glide2x::overlayFrame(OverlayMenu, std::move(overlay));
}

}  // namespace

void setCarStatsFolder(const std::string& folder)
{
    s_shares.clear();
    s_engines.clear();
    s_root = folder.empty() || folder.back() == '/' ? folder : folder + "/";
    const std::string path = (folder.empty() || folder.back() == '/' ? folder : folder + "/") + stats::kFile;
    std::size_t size = 0;
    char* loaded = static_cast<char*>(SDL_LoadFile(path.c_str(), &size));
    if (!loaded)
    {
        SDL_Log("[CARS] stats: %s not read (tools/car_stats.py --write makes it); no bars", path.c_str());
        return;
    }
    const std::string all(loaded, size);
    SDL_free(loaded);
    std::size_t start = 0;
    while (start < all.size())
    {
        std::size_t end = all.find('\n', start);
        if (end == std::string::npos)
            end = all.size();
        const std::string line = all.substr(start, end - start);
        start = end + 1;
        if (line.empty() || line[0] == '#')
            continue;
        char name[64] = {};
        Shares shares{};
        if (SDL_sscanf(line.c_str(), "%63s %f %f %f", name, &shares[0], &shares[1], &shares[2]) == 1 + stats::kStats)
            s_shares[lower(name)] = shares;
    }
    SDL_Log("[CARS] stats: %d cars in %s", int(s_shares.size()), stats::kFile);
}

void carStatsShown(win32::WinApplication* app, x86::reg32 place)
{
    (void)app;
    s_place = place;
    s_placeKnown = true;
    s_shownNs = SDL_GetTicksNS();
}

void carStatsTuning(win32::WinApplication* app, x86::reg32 place, const float tuning[7])
{
    carStatsShown(app, place);
    for (int i = 0; i < tune::kSliders; ++i)
        s_tuning[std::size_t(i)] = tuning[i];
    s_tuningNs = s_shownNs;
}

void carStatsTick(win32::WinApplication* app)
{
    const Uint64 now = SDL_GetTicksNS();
    const float dt = s_lastTickNs ? float(now - s_lastTickNs) / float(SDL_NS_PER_SECOND) : 0.0f;
    s_lastTickNs = now;
    if (!s_placeKnown || now - s_shownNs > stats::kShownNs || s_shares.empty())
    {
        s_drawnValid = false;
        return;
    }
    const std::string folder = carFolderOfPlace(app, int(s_place));
    const auto found = s_shares.find(folder);
    if (found == s_shares.end())
        return;   // a car with no stats: no bars, and the next car's start from empty
    const Art* a = art();
    if (!a)
        return;
    if (!s_drawnValid)
    {
        s_drawn = Shares{};
        s_drawnValid = true;
    }
    const bool tuning = s_tuningNs == s_shownNs;   // this pass was the tuning screen's
    const Shares target = tuning ? tunedShares(found->second, engineOf(folder), s_tuning) : found->second;
    const float step = SDL_min(dt / stats::kEaseSeconds, 1.0f);
    for (std::size_t k = 0; k < s_drawn.size(); ++k)
        s_drawn[k] += (target[k] - s_drawn[k]) * step;
    draw(*a, s_drawn, tuning ? &found->second : nullptr);
}

}  // namespace nfs3hp
