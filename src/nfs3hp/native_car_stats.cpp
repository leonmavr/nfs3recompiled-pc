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
// Timing.
constexpr float kEaseSeconds = 0.3f;           // a new car's bars moving to its stats
constexpr Uint64 kShownNs = 200 * SDL_NS_PER_MS;   // no car screen pass for this long: the screen is gone
}  // namespace stats

using Shares = std::array<float, stats::kStats>;

std::map<std::string, Shares> s_shares;   // by folder, lower case
struct Art
{
    std::shared_ptr<OverlayArt> pictures;
    HudFont font;
};
std::unique_ptr<Art> s_art;
bool s_artFailed = false;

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

void addBar(std::vector<OverlayVertex>& vertices, float x0, float x1, float top, float share)
{
    using namespace stats;
    const float width = (x1 - x0 - kSegmentGap * float(kSegments - 1)) / float(kSegments);
    const float fill = x0 + SDL_clamp(share, 0.0f, 1.0f) * (x1 - x0);
    for (int k = 0; k < kSegments; ++k)
    {
        const float s0 = x0 + float(k) * (width + kSegmentGap), s1 = s0 + width;
        addPolygon(vertices, segment(s0, s1, top, kOutline), kEdge, kEdgeAlpha);
        const std::vector<Point> inside = segment(s0, s1, top, 0.0f);
        addPolygon(vertices, inside, kEmpty, kEmptyAlpha);
        if (fill > s0)
            addPolygon(vertices, fill >= s1 + kOutline ? inside : leftOf(inside, fill), kFill, kFillAlpha);
    }
}

void draw(const Art& a, const Shares& shares)
{
    using namespace stats;
    auto overlay = std::make_shared<Overlay>();
    overlay->art = a.pictures;
    const float scale = kLabelCap / a.font.capTexels;   // menu pixels a texel
    float labelW = 0.0f;
    for (const char* label : kLabels)
        labelW = SDL_max(labelW, hudTextAdvance(a.font, label) * scale);
    const float barLeft = kLeft + labelW + kLabelGap;
    for (int row = 0; row < kStats; ++row)
    {
        const float top = kTop + kRowHeight * float(row);
        const float mid = top + kBarHeight * 0.5f;
        addHudText(overlay->quads, *a.pictures, a.font, kLeft, mid - kLabelCap * 0.5f - a.font.capTop * scale, scale,
                   kLabels[row], kLabel, kLabelAlpha);
        addBar(overlay->vertices, barLeft, kRight, top, shares[std::size_t(row)]);
    }
    win32::glide2x::overlayFrame(OverlayMenu, std::move(overlay));
}

}  // namespace

void setCarStatsFolder(const std::string& folder)
{
    s_shares.clear();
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
    const auto found = s_shares.find(carFolderOfPlace(app, int(s_place)));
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
    const float step = SDL_min(dt / stats::kEaseSeconds, 1.0f);
    for (std::size_t k = 0; k < s_drawn.size(); ++k)
        s_drawn[k] += (found->second[k] - s_drawn[k]) * step;
    draw(*a, s_drawn);
}

}  // namespace nfs3hp
