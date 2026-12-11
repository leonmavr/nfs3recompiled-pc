#include <nfs3hp.h>
#include "native_hud_font.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <array>
#include <cmath>
#include <cstdio>
#include <memory>

/* Port: a frame rate meter for working on the port (NFS_FPS_METER, off): the
 * picture's top right corner, over everything else of a race -- the frames a
 * second now, and a line of the last kWindowSeconds as a heart monitor's,
 * from 0 at its bottom to kTopFps at its top (higher held at the top).
 *
 * The rate is the game thread's: a frame each onSwap, which hands the frame to
 * the GL thread -- the rate the picture changes at.  The line is drawn from
 * bins of kBinSeconds, each its frames over its time; the number is the last
 * kNumberSeconds'. */
namespace nfs3hp
{

namespace
{

namespace meter
{
constexpr x86::reg32 kScreenWidth = 0x7cdae0;    // the screen mode's pixels (layoutTick's [LAYOUT])
constexpr x86::reg32 kScreenHeight = 0x7cdae4;
constexpr float kWindowSeconds = 30.0f;          // the line's span
constexpr float kBinSeconds = 0.25f;             // a point of the line
constexpr int kBins = int(kWindowSeconds / kBinSeconds);
constexpr float kNumberSeconds = 0.5f;           // the number's average
constexpr float kTopFps = 30.0f;                 // the line's top; more is held there
constexpr float kLongestGap = 1.0f;              // s: a longer one (a load, a pause) starts the bins again
// Where and how big, HUD units (the picture 480 high).
constexpr float kMargin = 8.0f;
constexpr float kWidth = 150.0f;
constexpr float kHeight = 66.0f;
constexpr float kPad = 5.0f;
constexpr float kTextCap = 9.0f;                 // the number's capitals
constexpr float kLineWidth = 1.4f;
constexpr float kGridWidth = 0.6f;
// Colours.
constexpr float kPanel[4] = { 0.0f, 0.03f, 0.02f, 0.62f };
constexpr float kGrid[4] = { 0.2f, 0.55f, 0.3f, 0.35f };
constexpr float kLine[3] = { 0.25f, 1.0f, 0.45f };      // as a heart monitor's
constexpr float kLow[3] = { 1.0f, 0.3f, 0.2f };         // the number under kLowFps
constexpr float kText[3] = { 0.85f, 1.0f, 0.88f };
constexpr float kLowFps = 20.0f;
}  // namespace meter

using namespace meter;

struct Art
{
    std::shared_ptr<OverlayArt> pictures;   // the font
    HudFont font;
};

std::unique_ptr<Art> s_art;
bool s_artTried = false;

// The line's bins, oldest first from s_first; s_count of them.
std::array<float, kBins> s_bins{};
int s_first = 0, s_count = 0;
Uint64 s_lastNs = 0;
float s_binTime = 0.0f;
int s_binFrames = 0;
// The number's: the frames and their time since it was last worked out.
float s_numberTime = 0.0f;
int s_numberFrames = 0;
float s_shown = 0.0f;

bool enabled()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_FPS_METER");
        return text && *text && SDL_strcmp(text, "0") != 0 && SDL_strcasecmp(text, "off") != 0;
    }();
    return on;
}

const Art* art()
{
    if (s_art || s_artTried)
        return s_art.get();
    s_artTried = true;
    auto made = std::make_unique<Art>();
    made->pictures = std::make_shared<OverlayArt>();
    if (!readHudFont(*made->pictures, made->font))
        return nullptr;
    s_art = std::move(made);
    return s_art.get();
}

void push(float fps)
{
    if (s_count < kBins)
        s_bins[std::size_t((s_first + s_count++) % kBins)] = fps;
    else
    {
        s_bins[std::size_t(s_first)] = fps;
        s_first = (s_first + 1) % kBins;
    }
}

void flat(Overlay& o, float x0, float y0, float x1, float y1, const float rgba[4])
{
    o.quads.push_back({ x0, y0, x1, y1, 0.0f, 0.0f, 0.0f, 0.0f, rgba[0], rgba[1], rgba[2], rgba[3], OverlayQuad::Flat });
}

/* A segment as a strip of two triangles, its edges faded over a pixel (u). */
void segment(Overlay& o, float ax, float ay, float bx, float by, float width, const float rgb[3], float alpha)
{
    const float dx = bx - ax, dy = by - ay;
    const float length = std::sqrt(dx * dx + dy * dy);
    if (length <= 0.0f)
        return;
    const float nx = -dy / length * width * 0.5f, ny = dx / length * width * 0.5f;
    const OverlayVertex corners[4] = {
        { ax + nx, ay + ny, -1.0f, 0.0f, rgb[0], rgb[1], rgb[2], alpha, OverlayQuad::Flat },
        { ax - nx, ay - ny, 1.0f, 0.0f, rgb[0], rgb[1], rgb[2], alpha, OverlayQuad::Flat },
        { bx - nx, by - ny, 1.0f, 0.0f, rgb[0], rgb[1], rgb[2], alpha, OverlayQuad::Flat },
        { bx + nx, by + ny, -1.0f, 0.0f, rgb[0], rgb[1], rgb[2], alpha, OverlayQuad::Flat },
    };
    for (int k : { 0, 1, 2, 0, 2, 3 })
        o.vertices.push_back(corners[k]);
}

}  // namespace

/* Once a frame (onSwap): counted, and the meter laid over the race. */
void fpsMeterTick(win32::WinApplication* app)
{
    if (!enabled())
        return;
    const Uint64 now = SDL_GetTicksNS();
    const float since = s_lastNs ? float(double(now - s_lastNs) * 1e-9) : 0.0f;
    s_lastNs = now;
    if (since > kLongestGap)
    {
        s_count = s_first = 0;
        s_binTime = s_numberTime = 0.0f;
        s_binFrames = s_numberFrames = 0;
    }
    else if (since > 0.0f)
    {
        s_binTime += since;
        ++s_binFrames;
        if (s_binTime >= kBinSeconds)
        {
            push(float(s_binFrames) / s_binTime);
            s_binTime = 0.0f;
            s_binFrames = 0;
        }
        s_numberTime += since;
        ++s_numberFrames;
        if (s_numberTime >= kNumberSeconds)
        {
            s_shown = float(s_numberFrames) / s_numberTime;
            s_numberTime = 0.0f;
            s_numberFrames = 0;
        }
    }
    const Art* a = art();
    if (!a)
        return;
    const float screenW = float(app->getMemory<x86::reg32>(kScreenWidth));
    const float screenH = float(app->getMemory<x86::reg32>(kScreenHeight));
    const float wide = screenW > 0.0f && screenH > 0.0f ? kOverlayUnits * screenW / screenH : kOverlayUnits * 4.0f / 3.0f;

    auto overlay = std::make_shared<Overlay>();
    Overlay& o = *overlay;
    o.art = a->pictures;
    const float x1 = wide - kMargin, x0 = x1 - kWidth, y0 = kMargin, y1 = y0 + kHeight;
    flat(o, x0, y0, x1, y1, kPanel);

    // The number, over the line.
    char text[32];
    std::snprintf(text, sizeof text, "FPS %.0f", double(s_shown));
    const float scale = kTextCap / a->font.capTexels;
    addHudText(o.quads, *a->pictures, a->font, x0 + kPad, y0 + kPad - a->font.capTop * scale, scale, text,
               s_shown < kLowFps ? kLow : kText, 0.95f);

    // The line's box: grid lines at a third, two thirds and the top (10, 20, 30).
    const float gx0 = x0 + kPad, gx1 = x1 - kPad, gy1 = y1 - kPad, gy0 = y0 + kPad + kTextCap + kPad;
    for (int k = 0; k <= 3; ++k)
    {
        const float y = gy1 - (gy1 - gy0) * float(k) / 3.0f;
        const float half = kGridWidth * 0.5f;
        flat(o, gx0, y - half, gx1, y + half, kGrid);
    }
    // The line, newest at the right; the bins not yet filled left empty.
    auto at = [&](int i, float& x, float& y) {
        const float fps = SDL_clamp(s_bins[std::size_t((s_first + i) % kBins)], 0.0f, kTopFps);
        x = gx1 - (gx1 - gx0) * float(s_count - 1 - i) / float(kBins - 1);
        y = gy1 - (gy1 - gy0) * fps / kTopFps;
    };
    for (int i = 1; i < s_count; ++i)
    {
        float ax, ay, bx, by;
        at(i - 1, ax, ay);
        at(i, bx, by);
        segment(o, ax, ay, bx, by, kLineWidth, kLine, 1.0f);
    }
    win32::glide2x::overlayFrame(OverlayFps, std::move(overlay));
}

}  // namespace nfs3hp
