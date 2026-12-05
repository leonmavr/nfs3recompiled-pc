#include <nfs3hp.h>
#include "native_hud_font.h"
#include "native_actions.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

/* Port: the HUD's action slot (NFS_SLIP_ICON, on).
 *
 * What is shown is native_actions.cpp's to say (actionTick): one action at a
 * time, the last to start -- a slipstream, a drift, air, a near miss, a
 * perfect start or a slingshot.  Each is a picture of its own (the slingshot
 * the slipstream's, with SLINGSHOT over it), assets/actions/<name>-day.png
 * and -night.png baked into action-atlas.png (tools/generate_hud_icon_art.py):
 * the day one white, the night one ([0x6fd4c8]) green with its glow drawn in,
 * so they are drawn as they are, untinted.
 *
 * Where.  A square standing kLeft and kBottom from the picture's bottom-left
 * corner, as big as the room left of the nitro bottle allows (nitroGaugeLeft;
 * kMost down to kLeast).  A layer of the port's own overlay (lib/overlay.h,
 * OverlaySlip) set again for each frame it is in: a menu, a pause or a race's
 * end shows none.
 *
 * How.  Faded in over kFadeIn as the slot comes and out over kFadeOut as it
 * goes; going from one action to another swaps the picture at once.  It pulses
 * gently, kPulseLeast to all of its opacity every kPulsePeriod.  A slipstream,
 * a drift and air have their time over the square: "12.3" and SEC on one line
 * in the HUD's own font (native_hud_font.cpp), white, steady at kTextAlpha.
 * The time is the race's clock's ([0x7d3684], 64 a second), so a pause does
 * not count it, and each new spell starts it again; it stops at kMostSeconds.
 *
 * The atlas is read from beside the executable (the desktop build copies
 * assets/actions there) or, on Android, from the app's assets. */
namespace nfs3hp
{

bool raceIsRunning();      // nfs3hp_main.cpp
float nitroGaugeLeft();    // native_nitro_gauge.cpp

namespace
{

namespace slot
{
// The pictures: tools/generate_hud_icon_art.py's atlas, a column an action, day over night.
constexpr const char* kAtlasFile = "assets/actions/action-atlas.png";   // beside the executable
constexpr const char* kAssetPath = "actions/action-atlas.png";          // in an Android build's assets
constexpr int kTile = 256, kGutter = 8;     // the script's TILE and GUTTER
constexpr int kColumns = 5;                 // in its ACTIONS order:
constexpr int kDriftColumn = 0, kAirColumn = 1, kNearMissColumn = 2, kPerfectColumn = 3, kSlipColumn = 4;
constexpr int kAtlasW = kColumns * (kTile + kGutter) + kGutter;
constexpr int kAtlasH = 2 * (kTile + kGutter) + kGutter;
// Where, HUD units.
constexpr float kLeft = 12.0f;              // from the picture's left edge
constexpr float kBottom = 14.0f;            // from its bottom edge
constexpr float kMost = 84.0f;              // the square at its biggest
constexpr float kLeast = 48.0f;             // and smallest, however close the bottle is
// The time over it.
constexpr float kNumberCap = 11.5f;         // HUD units, a capital's height
constexpr float kUnitCap = 6.5f;            // SEC's
constexpr float kTextGap = 1.5f;            // between the number and SEC
constexpr float kTextAbove = 3.0f;          // between the capitals' feet and the square
constexpr float kTextAlpha = 0.95f;
constexpr float kWhite[3] = { 1.0f, 1.0f, 1.0f };
constexpr float kMostSeconds = 99.9f;
// When.
constexpr float kFadeIn = 0.20f;            // seconds either fade takes
constexpr float kFadeOut = 0.30f;
constexpr float kPulsePeriod = 1.3f;        // seconds of the pulse
constexpr float kPulseLeast = 0.75f;        // its opacity at the pulse's low
constexpr float kTicksPerSecond = 64.0f;
constexpr x86::sreg32 kMostTicks = 64;      // more clock than this between two frames: not counted
constexpr Uint64 kPausedNs = 150 * SDL_NS_PER_MS;   // the clock standing this long: a pause
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr x86::reg32 kNight = 0x6fd4c8;     // nonzero at night
}  // namespace slot

struct Art
{
    std::shared_ptr<OverlayArt> pictures;   // the atlas and the HUD's font
    HudFont font;
};

std::unique_ptr<Art> s_art;
bool s_artTried = false;
ActionKind s_kind = ActionNone;   // what the slot shows, or last showed while it fades out
unsigned s_start = 0;
float s_seconds = 0.0f;           // the shown action's time, held as it fades out
float s_pulse = 0.0f;             // s since its picture came up, for the pulse
float s_shown = 0.0f;             // 0 to 1, the slot's fade
x86::sreg32 s_lastClock = -1;
Uint64 s_clockMovedNs = 0;

bool enabled()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_SLIP_ICON");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

/* The atlas into the layer's picture, premultiplied by its alpha. */
bool readAtlas(OverlayArt& out)
{
    using namespace slot;
    const char* base = SDL_GetBasePath();
    const std::string beside = std::string(base ? base : "") + kAtlasFile;
    const char* tries[] = { beside.c_str(), kAssetPath };
    SDL_Surface* loaded = nullptr;
    for (const char* path : tries)
        if ((loaded = SDL_LoadPNG(path)) != nullptr)
            break;
    if (!loaded)
    {
        SDL_Log("[ACTION] the icons %s not read (%s)", beside.c_str(), SDL_GetError());
        return false;
    }
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
    SDL_DestroySurface(loaded);
    if (!rgba || rgba->w != kAtlasW || rgba->h != kAtlasH)
    {
        SDL_Log("[ACTION] the icons %s are not %dx%d (%s)", beside.c_str(), kAtlasW, kAtlasH, SDL_GetError());
        if (rgba)
            SDL_DestroySurface(rgba);
        return false;
    }
    out.iconW = kAtlasW;
    out.iconH = kAtlasH;
    out.icon.assign(std::size_t(kAtlasW) * kAtlasH * 4, 0);
    const std::uint8_t* pixels = static_cast<const std::uint8_t*>(rgba->pixels);
    for (int y = 0; y < kAtlasH; ++y)
        for (int x = 0; x < kAtlasW; ++x)
        {
            const std::uint8_t* s = pixels + std::size_t(y) * rgba->pitch + std::size_t(x) * 4;
            std::uint8_t* o = &out.icon[(std::size_t(y) * kAtlasW + x) * 4];
            const float a = float(s[3]) / 255.0f;
            o[0] = std::uint8_t(float(s[0]) * a + 0.5f);
            o[1] = std::uint8_t(float(s[1]) * a + 0.5f);
            o[2] = std::uint8_t(float(s[2]) * a + 0.5f);
            o[3] = s[3];
        }
    SDL_DestroySurface(rgba);
    SDL_Log("[ACTION] the icons read from %s", beside.c_str());
    return true;
}

const Art* art()
{
    if (s_art || s_artTried)
        return s_art.get();
    s_artTried = true;
    auto made = std::make_unique<Art>();
    made->pictures = std::make_shared<OverlayArt>();
    if (!readHudFont(*made->pictures, made->font) || !readAtlas(*made->pictures))
    {
        SDL_Log("[ACTION] the icons or the HUD's font could not be read; no action slot");
        return nullptr;
    }
    s_art = std::move(made);
    return s_art.get();
}

int columnOf(ActionKind kind)
{
    using namespace slot;
    switch (kind)
    {
    case ActionDrift: return kDriftColumn;
    case ActionAir: return kAirColumn;
    case ActionNearMiss: return kNearMissColumn;
    case ActionPerfectStart: return kPerfectColumn;
    default: return kSlipColumn;
    }
}

/* The action's square, `shown` 0 to 1 of the way in, and its time over it
 * (`counter` seconds; < 0 for none) or a word (`label`, made to fit the square). */
void show(const Art& a, ActionKind kind, float shown, bool night, float counter, const char* label)
{
    using namespace slot;
    const float x0 = float(kGutter + columnOf(kind) * (kTile + kGutter));
    const float y0 = float(kGutter + (night ? 1 : 0) * (kTile + kGutter));
    const float bottle = nitroGaugeLeft();
    const float size = bottle > kLeft ? SDL_clamp(bottle - kLeft, kLeast, kMost) : kMost;
    const float bottom = kOverlayUnits - kBottom;
    const float wave = 0.5f - 0.5f * std::cos(s_pulse * 2.0f * SDL_PI_F / kPulsePeriod);
    const float alpha = (kPulseLeast + (1.0f - kPulseLeast) * wave) * shown;
    auto overlay = std::make_shared<Overlay>();
    overlay->art = a.pictures;
    overlay->quads.push_back({ kLeft, bottom - size, kLeft + size, bottom, x0 / kAtlasW, y0 / kAtlasH,
                               (x0 + kTile) / kAtlasW, (y0 + kTile) / kAtlasH, 1.0f, 1.0f, 1.0f, alpha,
                               OverlayQuad::Icon });
    if (counter >= 0.0f)
    {
        char number[8];
        SDL_snprintf(number, sizeof number, "%.1f", SDL_min(counter, kMostSeconds));
        const float numberScale = kNumberCap / a.font.capTexels, unitScale = kUnitCap / a.font.capTexels;
        const float numberW = hudTextAdvance(a.font, number) * numberScale;
        const float unitW = hudTextAdvance(a.font, "SEC") * unitScale;
        const float x = kLeft + (size - numberW - kTextGap - unitW) * 0.5f;
        const float feet = bottom - size - kTextAbove;   // the capitals' feet
        addHudText(overlay->quads, *a.pictures, a.font, x, feet - kNumberCap - a.font.capTop * numberScale,
                   numberScale, number, kWhite, kTextAlpha * shown);
        addHudText(overlay->quads, *a.pictures, a.font, x + numberW + kTextGap,
                   feet - kUnitCap - a.font.capTop * unitScale, unitScale, "SEC", kWhite, kTextAlpha * shown);
    }
    else if (label)
    {
        const float advance = hudTextAdvance(a.font, label);
        const float cap = SDL_min(kNumberCap, advance > 0.0f ? size * a.font.capTexels / advance : kNumberCap);
        const float scale = cap / a.font.capTexels;
        const float x = kLeft + (size - advance * scale) * 0.5f;
        const float feet = bottom - size - kTextAbove;
        addHudText(overlay->quads, *a.pictures, a.font, x, feet - cap - a.font.capTop * scale, scale, label, kWhite,
                   kTextAlpha * shown);
    }
    win32::glide2x::overlayFrame(OverlaySlip, std::move(overlay));
}

}  // namespace

/* Once a frame (onSwap): the action going on, and its icon. */
void slipstreamTick(win32::WinApplication* app)
{
    using namespace slot;
    if (!enabled() || !raceIsRunning())
    {
        s_kind = ActionNone;
        s_seconds = s_shown = 0.0f;
        s_lastClock = -1;
        return;
    }
    // The race's clock: how much of it has gone since the last frame.
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    if (clock != s_lastClock)
        s_clockMovedNs = SDL_GetTicksNS();
    float dt = 0.0f;
    const bool restart = s_lastClock < 0 || clock < s_lastClock;
    if (!restart && clock - s_lastClock <= kMostTicks)
        dt = float(clock - s_lastClock) / kTicksPerSecond;
    s_lastClock = clock;
    if (restart)
    {
        s_kind = ActionNone;
        s_seconds = s_shown = 0.0f;
    }
    const ActionNow now = actionTick(app, dt, restart);
    if (now.kind != ActionNone && (now.kind != s_kind || now.start != s_start))
    {
        s_kind = now.kind;   // a new action, or one come again: its picture at once
        s_start = now.start;
        s_pulse = 0.0f;
    }
    const bool showing = now.kind != ActionNone;
    if (showing)
        s_seconds = now.seconds;
    s_pulse += dt;
    s_shown = SDL_clamp(s_shown + (showing ? dt / kFadeIn : -dt / kFadeOut), 0.0f, 1.0f);
    if (s_shown <= 0.0f)
    {
        s_kind = ActionNone;
        return;   // nothing this frame: the layer set last frame is spent
    }
    if (SDL_GetTicksNS() - s_clockMovedNs > kPausedNs)
        return;   // the clock standing: a pause, its menu over the picture
    const Art* a = art();
    if (!a || s_kind == ActionNone)
        return;
    const bool timed = s_kind == ActionSlipstream || s_kind == ActionDrift || s_kind == ActionAir;
    show(*a, s_kind, s_shown, app->getMemory<x86::reg32>(kNight) != 0, timed ? s_seconds : -1.0f,
         s_kind == ActionSlingshot ? "SLINGSHOT" : nullptr);
}

}  // namespace nfs3hp
