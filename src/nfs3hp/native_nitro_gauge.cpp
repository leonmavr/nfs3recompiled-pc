#include <nfs3hp.h>
#include "native_nitro.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

/* Port: the nitro bottle on the HUD (NFS_NITRO_UI, on).
 *
 * The picture is baked from assets/nitro/nos-bottle-day.png and -night.png by
 * tools/generate_hud_icon_art.py: one atlas with three tiles of the same size --
 * the inside of the bottle filled solid (its body and the label's window, not
 * the cap), the bottle by day (white outline) and by night (green, its glow
 * drawn in).  The first is the liquid's mask: what is painted is inside the
 * outline and nothing else.  The day or night picture goes over it ([0x6fd4c8]),
 * its outline and lettering hiding the liquid's edges.
 *
 * How full.  nitroCharge(), 0 to 1: the liquid rises from the bottom of the
 * bottle's body to its shoulder (kInsideBottom to kInsideTop of the tile), a
 * straight surface across it, by cutting both the quad's rectangle and its
 * texels -- the mask's bottom `level` of itself, so the shape is never
 * squashed.  Its colour runs up the bottle: #b8523b at its bottom to #47e000 at
 * its top, fixed to the bottle rather than to the liquid (kLow, kHigh), so the
 * level reads twice over -- how high the surface is, and what colour it shows:
 * a nearly empty bottle is the red of its own bottom.  Dark lines cross the
 * liquid at each tenth of the body (kSegments), as between the EMP charger's
 * bars, so it reads as cells filling.  `kBands` bands make the
 * gradient without a new shader: each is one tinted quad of the mask.
 *
 * Where.  An element of the HUD's own layout, so HUD -> Positions frames,
 * drags and measures the bottle itself: element 8 of the 23 a player's layout
 * has -- the replay bar's, which draws nothing in a race.  The bottle stands on
 * the box's bottom-left corner, as tall as the slipstream's icon (kHeight), and
 * the box's rectangle is written from the bottle's bounds every race frame as
 * the opponents' list writes its own (native_standings.cpp's writeRect), so what
 * the editor frames is the bottle and not the box around it.  With no box to
 * read it falls back to kLeft and kBottom, in HUD units, right of the
 * slipstream's icon.  Drawn as a layer of the port's own overlay
 * (lib/overlay.h, OverlayNitro) set again for each frame it is in.  Split
 * screen shows none: the bottle there is the game's to give, as its map is.
 * NFS_NITRO_CHARGE pins the level, to look at the bottle full, half and empty
 * without a race to fill it.  It keeps out of a pause, as the slipstream's icon
 * and the song's panel do: the clock stands then.
 *
 * The picture is kept white in its mask and as it was drawn in its art, read
 * from beside the executable (the desktop build copies assets/nitro there) or,
 * on Android, from the app's assets. */
namespace nfs3hp
{

bool raceIsRunning();   // nfs3hp_main.cpp
bool careerNitro();     // native_career_race.cpp: whether the car has a bottle
bool hudEditorUp();     // and whether the HUD editor is on the screen

namespace
{
constexpr x86::reg32 kSplitScreen = 0x6fd3b0;   // 1: two players, and no nitro of the port's
constexpr x86::reg32 kPlayerIndex = 0x6fd4f4;   // the player whose HUD is on the screen
constexpr x86::reg32 kLayout = 0x6fbc74;        // the elements' place as fractions, 16 bytes each
constexpr x86::reg32 kLayoutStride = 0x348;     // a player's layouts, 0x1a4 each: the racer's and the cop's
constexpr x86::reg32 kHudRects = 0x749758;      // the elements' pixel rectangles, 23 of four ints a player
constexpr x86::reg32 kHudRectsPerPlayer = 23;
constexpr x86::reg32 kHudWidth = 0x7cdac8;      // the HUD's own, in pixels
constexpr x86::reg32 kHudHeight = 0x7cdacc;
constexpr x86::reg32 kElement = 8;              // the replay bar's, which a race never draws
constexpr x86::reg32 kRaceClock = 0x7d3684;     // 64 ticks a second
constexpr Uint64 kPausedNs = 150 * SDL_NS_PER_MS;   // the clock standing this long: a pause
x86::sreg32 s_lastClock = -1;
Uint64 s_clockMovedNs = 0;
}

namespace
{

namespace gauge
{
constexpr const char* kAtlasFile = "assets/nitro/nitro-atlas.png";   // beside the executable
constexpr const char* kAssetPath = "nitro/nitro-atlas.png";          // in an Android build's assets
constexpr int kTileW = 132, kTileH = 254;   // the atlas's three tiles, texels (generate_hud_icon_art.py)
constexpr int kGutter = 8;                  // clear texels round them
constexpr int kAtlasW = kTileW * 3 + kGutter * 4, kAtlasH = kTileH + kGutter * 2;
constexpr float kMaskU0 = float(kGutter) / float(kAtlasW);
constexpr float kMaskU1 = float(kGutter + kTileW) / float(kAtlasW);
constexpr float kDayU0 = float(kGutter * 2 + kTileW) / float(kAtlasW);
constexpr float kDayU1 = float(kGutter * 2 + kTileW * 2) / float(kAtlasW);
constexpr float kNightU0 = float(kGutter * 3 + kTileW * 2) / float(kAtlasW);
constexpr float kNightU1 = float(kGutter * 3 + kTileW * 3) / float(kAtlasW);
constexpr float kV0 = float(kGutter) / float(kAtlasH), kV1 = float(kGutter + kTileH) / float(kAtlasH);
constexpr float kInsideTop = 0.4803f;       // the body's top, a share of the tile down (the script prints it)
constexpr float kInsideBottom = 0.8780f;    // and its bottom
constexpr x86::reg32 kNight = 0x6fd4c8;     // nonzero at night
// How big it is, HUD units: as tall as the slipstream's icon (84 there, 40
// wide).  Where it stands comes from the HUD's layout; with none to read, right
// of that icon, its bottom on the same line.
constexpr float kHeight = 84.0f;
constexpr float kLeft = 62.0f;
constexpr float kBottom = 14.0f;
constexpr int kBands = 24;                               // the gradient's bands, bottom to top
constexpr float kLow[3] = { 184.0f / 255.0f, 82.0f / 255.0f, 59.0f / 255.0f };    // #b8523b, nearly empty
constexpr float kHigh[3] = { 71.0f / 255.0f, 224.0f / 255.0f, 0.0f / 255.0f };    // #47e000, full
constexpr float kFillAlpha = 0.85f;                      // mostly opaque: vivid inside the sight glass
constexpr float kLeastLevel = 0.004f;                    // below this nothing is drawn
// Dark lines across the liquid, as the EMP's charger has between its bars
// (native_emp_gauge.cpp): kSegments cells, a line of kSegmentGap HUD units
// between each two, drawn only where the liquid is.
constexpr int kSegments = 10;
constexpr float kSegmentGap = 1.2f;
constexpr float kSegmentLine[4] = { 0.0f, 0.0f, 0.0f, 0.7f };   // black, mostly opaque
// Live pressure-gauge needle drawn over the tick-only dial face (Overlay::vertices).
constexpr float kDialX = 0.7078f;          // dial centre in the tile (x share of kTileW)
constexpr float kDialY = 0.1652f;          // and y share of kTileH
constexpr float kDialR = 0.0381f;          // inner dial face radius (share of kTileH)
constexpr float kDialStartDeg = 140.0f;    // 0% empty (bottom-left tick)
constexpr float kDialSweepDeg = 260.0f;    // clockwise sweep to 100% full (400 deg, bottom-right tick)
}  // namespace gauge

struct Art
{
    std::shared_ptr<OverlayArt> pictures;   // the atlas
};

std::unique_ptr<Art> s_art;
bool s_artTried = false;
float s_left = gauge::kLeft;              // where it is drawn, HUD units
float s_bottom = kOverlayUnits - gauge::kBottom;

bool enabled()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_NITRO_UI");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

/* The atlas read into the layer's picture: the mask tile kept white with its
 * own alpha, the art tile as drawn, both premultiplied by that alpha. */
bool readAtlas(OverlayArt& out)
{
    using namespace gauge;
    const char* base = SDL_GetBasePath();
    const std::string beside = std::string(base ? base : "") + kAtlasFile;
    const char* tries[] = { beside.c_str(), kAssetPath };
    SDL_Surface* loaded = nullptr;
    for (const char* path : tries)
        if ((loaded = SDL_LoadPNG(path)) != nullptr)
            break;
    if (!loaded)
    {
        SDL_Log("[NITRO] the bottle %s not read (%s)", beside.c_str(), SDL_GetError());
        return false;
    }
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
    SDL_DestroySurface(loaded);
    if (!rgba || rgba->w != kAtlasW || rgba->h != kAtlasH)
    {
        SDL_Log("[NITRO] the bottle %s is not %dx%d (%s)", beside.c_str(), kAtlasW, kAtlasH, SDL_GetError());
        if (rgba)
            SDL_DestroySurface(rgba);
        return false;
    }
    out.iconW = kAtlasW;
    out.iconH = kAtlasH;
    out.icon.assign(std::size_t(kAtlasW) * kAtlasH * 4, 0);
    const std::uint8_t* pixels = static_cast<const std::uint8_t*>(rgba->pixels);
    for (int y = 0; y < kAtlasH; ++y)
    {
        for (int x = 0; x < kAtlasW; ++x)
        {
            const std::uint8_t* s = pixels + std::size_t(y) * rgba->pitch + std::size_t(x) * 4;
            std::uint8_t* o = &out.icon[(std::size_t(y) * kAtlasW + std::size_t(x)) * 4];
            const float a = float(s[3]) / 255.0f;
            const bool mask = x < kGutter * 2 + kTileW;   // the first tile and its gutter
            if (mask)
            {
                // The mask: white, weighted by its own alpha, for the tint to colour.
                o[0] = o[1] = o[2] = std::uint8_t(a * 255.0f + 0.5f);
                o[3] = s[3];
            }
            else
            {
                o[0] = std::uint8_t(float(s[0]) * a + 0.5f);
                o[1] = std::uint8_t(float(s[1]) * a + 0.5f);
                o[2] = std::uint8_t(float(s[2]) * a + 0.5f);
                o[3] = s[3];
            }
        }
    }
    SDL_DestroySurface(rgba);
    SDL_Log("[NITRO] the bottle read, %dx%d texels from %s", kTileW, kTileH, beside.c_str());
    return true;
}

const Art* art()
{
    if (s_art || s_artTried)
        return s_art.get();
    s_artTried = true;
    auto made = std::make_unique<Art>();
    made->pictures = std::make_shared<OverlayArt>();
    if (!readAtlas(*made->pictures))
        return nullptr;
    s_art = std::move(made);
    return s_art.get();
}

float level()
{
    static const float pinned = [] {
        const char* text = SDL_getenv("NFS_NITRO_CHARGE");
        if (!text || !*text)
            return -1.0f;
        const float parsed = float(SDL_atof(text));
        return parsed >= 0.0f && parsed <= 1.0f ? parsed : -1.0f;
    }();
    return pinned >= 0.0f ? pinned : SDL_clamp(nitroCharge(), 0.0f, 1.0f);
}

/* Where the bottle stands, HUD units, from the HUD's own layout: the bottom-left
 * corner of element 8's box in the racer's layout -- always the racer's, even
 * with the player in a cop's car, since the cop's layout numbers its elements
 * differently (the standings' table is its 20th, the map its 22nd) and what its
 * 8th is is not known.  False when there is no box to read, which leaves it at
 * kLeft, kBottom. */
bool place(win32::WinApplication* app, float& left, float& bottom)
{
    using namespace gauge;
    const x86::sreg32 hudW = x86::sreg32(app->getMemory<x86::reg32>(kHudWidth));
    const x86::sreg32 hudH = x86::sreg32(app->getMemory<x86::reg32>(kHudHeight));
    if (hudW <= 0 || hudH <= 0)
        return false;
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerIndex);
    if (player > 1)
        return false;
    const x86::reg32 at = kLayout + player * kLayoutStride + kElement * 16;
    const float top = app->getMemory<float>(at), boxLeft = app->getMemory<float>(at + 4);
    const float boxBottom = app->getMemory<float>(at + 8), right = app->getMemory<float>(at + 12);
    if (!(right > boxLeft) || !(boxBottom > top))
        return false;
    const float unit = kOverlayUnits / float(hudH);
    left = boxLeft * float(hudW) * unit;
    bottom = boxBottom * float(hudH) * unit;
    return true;
}

/* The element's rectangle made the bottle's, for the editor to frame and drag
 * (as native_standings.cpp's writeRect does for the list's panel). */
void writeRect(win32::WinApplication* app, float x0, float y0, float x1, float y1)
{
    using namespace gauge;
    const x86::sreg32 hudH = x86::sreg32(app->getMemory<x86::reg32>(kHudHeight));
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerIndex);
    if (hudH <= 0 || player > 1)
        return;
    const float toPixels = float(hudH) / kOverlayUnits;
    const x86::reg32 rect = kHudRects + player * kHudRectsPerPlayer * 16 + kElement * 16;
    app->getMemory<x86::reg32>(rect) = x86::reg32(SDL_lround(x0 * toPixels));
    app->getMemory<x86::reg32>(rect + 4) = x86::reg32(SDL_lround(y0 * toPixels));
    app->getMemory<x86::reg32>(rect + 8) = x86::reg32(SDL_lround(x1 * toPixels));
    app->getMemory<x86::reg32>(rect + 12) = x86::reg32(SDL_lround(y1 * toPixels));
}

void draw(const Art& a, float charge, bool night)
{
    using namespace gauge;
    auto overlay = std::make_shared<Overlay>();
    overlay->art = a.pictures;
    const float width = kHeight * float(kTileW) / float(kTileH);
    const float left = s_left;
    const float bottom = s_bottom;
    const float top = bottom - kHeight;
    if (charge > kLeastLevel)
    {
        /* The liquid: the mask's bottom `charge` of itself, in bands whose tint
         * runs from kLow at the bottle's bottom to kHigh at its top, so the
         * colour the surface shows is the level itself.  The top band is cut by
         * the surface. */
        const int bands = kBands;
        for (int i = 0; i < bands; ++i)
        {
            const float low = float(i) / float(bands);          // 0 at the bottom
            if (low >= charge)
                break;
            const float high = SDL_min(float(i + 1) / float(bands), charge);
            // Shares of the tile down: the body's bottom at a level of 0, its top at 1.
            const float down0 = kInsideBottom - (kInsideBottom - kInsideTop) * high;
            const float down1 = kInsideBottom - (kInsideBottom - kInsideTop) * low;
            const float y0 = top + kHeight * down0;
            const float y1 = top + kHeight * down1;
            const float v0 = kV0 + (kV1 - kV0) * down0;
            const float v1 = kV0 + (kV1 - kV0) * down1;
            const float across = 0.5f * (low + high);
            float tint[3];
            for (int c = 0; c < 3; ++c)
                tint[c] = kLow[c] + (kHigh[c] - kLow[c]) * across;
            overlay->quads.push_back({ left, y0, left + width, y1, kMaskU0, v0, kMaskU1, v1, tint[0], tint[1],
                                       tint[2], kFillAlpha, OverlayQuad::Icon });
        }
        // The bottom of the body is the mask's own: everything under its bottom row is the outline.
        const float y0 = top + kHeight * kInsideBottom, v0 = kV0 + (kV1 - kV0) * kInsideBottom;
        overlay->quads.push_back({ left, y0, left + width, bottom, kMaskU0, v0, kMaskU1, kV1, kLow[0], kLow[1],
                                   kLow[2], kFillAlpha, OverlayQuad::Icon });
        /* The lines between the cells, over the liquid and cut by the mask as
         * it is: one at each kSegments-th of the body's height that the liquid
         * has risen past. */
        const float body = kHeight * (kInsideBottom - kInsideTop);
        for (int k = 1; k < kSegments; ++k)
        {
            const float at = float(k) / float(kSegments);
            if (at >= charge)
                break;
            const float mid = top + kHeight * kInsideBottom - body * at;
            const float g0 = mid - kSegmentGap * 0.5f, g1 = mid + kSegmentGap * 0.5f;
            const float gv0 = kV0 + (kV1 - kV0) * ((g0 - top) / kHeight);
            const float gv1 = kV0 + (kV1 - kV0) * ((g1 - top) / kHeight);
            overlay->quads.push_back({ left, g0, left + width, g1, kMaskU0, gv0, kMaskU1, gv1, kSegmentLine[0],
                                       kSegmentLine[1], kSegmentLine[2], kSegmentLine[3], OverlayQuad::Icon });
        }
    }
    const float u0 = night ? kNightU0 : kDayU0, u1 = night ? kNightU1 : kDayU1;
    overlay->quads.push_back({ left, top, left + width, bottom, u0, kV0, u1, kV1, 1.0f, 1.0f, 1.0f, 1.0f,
                               OverlayQuad::Icon });
    // Live smooth pressure-gauge needle + center pivot hub over the dial face.
    const float dcx = left + width * kDialX;
    const float dcy = top + kHeight * kDialY;
    const float dr = kHeight * kDialR;
    const float rad = (kDialStartDeg + kDialSweepDeg * SDL_clamp(charge, 0.0f, 1.0f)) * (3.14159265f / 180.0f);
    const float dx = std::cos(rad), dy = std::sin(rad);
    const float px = -dy, py = dx;
    const float nr = night ? 0.04f : 0.88f, ng = night ? 0.13f : 0.15f, nb = night ? 0.06f : 0.13f;
    const float tailL = -0.20f * dr, tipL = 0.78f * dr;
    const float tailW = 0.15f * dr, tipW = 0.06f * dr;
    const OverlayVertex bl = { dcx + dx * tailL - px * tailW, dcy + dy * tailL - py * tailW, -1.0f, 0.0f, nr, ng, nb, 1.0f, OverlayQuad::Flat };
    const OverlayVertex br = { dcx + dx * tailL + px * tailW, dcy + dy * tailL + py * tailW,  1.0f, 0.0f, nr, ng, nb, 1.0f, OverlayQuad::Flat };
    const OverlayVertex tr = { dcx + dx * tipL + px * tipW,   dcy + dy * tipL + py * tipW,    1.0f, 0.0f, nr, ng, nb, 1.0f, OverlayQuad::Flat };
    const OverlayVertex tl = { dcx + dx * tipL - px * tipW,   dcy + dy * tipL - py * tipW,   -1.0f, 0.0f, nr, ng, nb, 1.0f, OverlayQuad::Flat };
    overlay->vertices.push_back(bl);
    overlay->vertices.push_back(br);
    overlay->vertices.push_back(tr);
    overlay->vertices.push_back(bl);
    overlay->vertices.push_back(tr);
    overlay->vertices.push_back(tl);
    const float hr = night ? 0.05f : 0.10f, hg = night ? 0.16f : 0.13f, hb = night ? 0.07f : 0.18f;
    const float capR = 0.22f * dr;
    constexpr int kCapSides = 10;
    const OverlayVertex hub = { dcx, dcy, 0.0f, 0.0f, hr, hg, hb, 1.0f, OverlayQuad::Flat };
    for (int i = 0; i < kCapSides; ++i)
    {
        const float a0 = 2.0f * 3.14159265f * float(i) / float(kCapSides);
        const float a1 = 2.0f * 3.14159265f * float(i + 1) / float(kCapSides);
        overlay->vertices.push_back(hub);
        overlay->vertices.push_back({ dcx + std::cos(a0) * capR, dcy + std::sin(a0) * capR, 1.0f, 0.0f, hr, hg, hb, 1.0f, OverlayQuad::Flat });
        overlay->vertices.push_back({ dcx + std::cos(a1) * capR, dcy + std::sin(a1) * capR, 1.0f, 0.0f, hr, hg, hb, 1.0f, OverlayQuad::Flat });
    }
    win32::glide2x::overlayFrame(OverlayNitro, std::move(overlay));
}

}  // namespace

/* Once a frame (onSwap): the bottle, as full as the nitro is.  Nothing while
 * the race's clock stands -- a pause, its menu over the picture, or the HUD
 * editor -- as the slipstream's icon and the song's panel keep out of it too. */
void nitroGaugeTick(win32::WinApplication* app)
{
    if (!enabled() || !careerNitro() || !raceIsRunning() || app->getMemory<x86::reg32>(kSplitScreen) == 1)
    {
        s_lastClock = -1;
        s_clockMovedNs = 0;
        return;
    }
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    if (clock != s_lastClock)
        s_clockMovedNs = SDL_GetTicksNS();
    s_lastClock = clock;
    if (SDL_GetTicksNS() - s_clockMovedNs > kPausedNs && !hudEditorUp())
        return;   // a pause: the menu is over the picture, and the bottle is not drawn on it
                  // -- but the HUD editor is shown it, that it may be placed
    const Art* a = art();
    if (!a)
        return;
    /* Its place from the HUD's layout, and the element's rectangle made the
     * bottle's, so the editor frames what is on the screen. */
    if (!place(app, s_left, s_bottom))
    {
        s_left = gauge::kLeft;
        s_bottom = kOverlayUnits - gauge::kBottom;
    }
    else
    {
        const float width = gauge::kHeight * float(gauge::kTileW) / float(gauge::kTileH);
        writeRect(app, s_left, s_bottom - gauge::kHeight, s_left + width, s_bottom);
    }
    draw(*a, level(), app->getMemory<x86::reg32>(gauge::kNight) != 0);
}

/* The bottle full, by day, at half the atlas's size, premultiplied: the
 * career's garage sells it (native_career_menu.cpp). */
bool nitroBottleIcon(std::vector<std::uint8_t>& rgba, int& w, int& h)
{
    using namespace gauge;
    const Art* a = art();
    if (!a)
        return false;
    w = kTileW / 2;
    h = kTileH / 2;
    rgba.assign(std::size_t(w) * std::size_t(h) * 4, 0);
    const std::vector<std::uint8_t>& from = a->pictures->icon;
    for (int y = 0; y < h; ++y)
    {
        const float up = SDL_clamp((kInsideBottom - (float(y) + 0.5f) / float(h)) / (kInsideBottom - kInsideTop), 0.0f, 1.0f);
        const bool liquid = (float(y) + 0.5f) / float(h) > kInsideTop;
        for (int x = 0; x < w; ++x)
            for (int c = 0; c < 4; ++c)
            {
                float sum = 0.0f;
                for (int k = 0; k < 4; ++k)
                {
                    const int row = kGutter + y * 2 + k / 2, column = kGutter + x * 2 + k % 2;
                    const auto texel = [&](int tile, int channel) {
                        return float(from[std::size_t((row * kAtlasW + column + tile * (kTileW + kGutter)) * 4 + channel)]);
                    };
                    const float tint = c == 3 ? 1.0f : kLow[c] + (kHigh[c] - kLow[c]) * up;
                    const float under = liquid ? texel(0, 3) * tint * kFillAlpha : 0.0f;
                    sum += texel(1, c) + under * (1.0f - texel(1, 3) / 255.0f);
                }
                rgba[std::size_t((y * w + x) * 4 + c)] = std::uint8_t(SDL_clamp(sum * 0.25f + 0.5f, 0.0f, 255.0f));
            }
    }
    return true;
}

/* Where the bottle stands, HUD units from the picture's left edge: for the
 * action slot to keep clear of it (native_slipstream.cpp); < 0 with it off. */
float nitroGaugeLeft()
{
    return enabled() && careerNitro() ? s_left : -1.0f;
}

/* Where its right edge and its bottom are, HUD units: for the EMP's charger to
 * stand beside it (native_emp_gauge.cpp); < 0 with it off. */
float nitroGaugeRight()
{
    return enabled() && careerNitro() ? s_left + gauge::kHeight * float(gauge::kTileW) / float(gauge::kTileH) : -1.0f;
}

float nitroGaugeBottom()
{
    return enabled() && careerNitro() ? s_bottom : -1.0f;
}

}  // namespace nfs3hp
