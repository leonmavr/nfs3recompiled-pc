#include <nfs3hp.h>
#include "native_hud_font.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <cmath>
#include <cstdint>
#include <memory>
#include <string>

/* Port: the player-cop's backup units on the HUD (with NFS_COP_BACKUP, and
 * NFS_EMP_UI's switch: NFS_BACKUP_UI, on).
 *
 * Shown to a player who drives a cop in a Hot Pursuit that has backup cops
 * (native_backup.cpp's backupArmed), right of the EMP's charger and its lock
 * bar (empGaugeRight), its bottom on the nitro bottle's line and as tall as
 * the charger: BACKUP UNITS over it in the HUD's own font, two police light
 * bars one over the other, and a thin bar right of them.
 *  - Charging (after a call, kCooldownSeconds in native_backup.cpp): the bar
 *    fills from the bottom, slate to white, as it comes back (backupReady);
 *    the lights are dark.
 *  - Ready: the bar full, both lights lit, pulsing gently (kReadyPeriod).
 *  - Called (backupCalledLeft): the lights flash, each blue then red, the two
 *    out of step (kFlashPeriod); the bar drains with the call's time left,
 *    its colour swinging from blue to red and back.
 * The light bars are tools/generate_backup_lights.py's atlas
 * (assets/backup/backup-atlas.png, beside the executable): one row of four
 * tiles -- dark, blue lit, red lit, both lit.  Nothing in a pause (but the HUD
 * editor's) or a split screen. */
namespace nfs3hp
{

bool raceIsRunning();                            // nfs3hp_main.cpp
bool hudEditorUp();
float nitroGaugeBottom();                        // native_nitro_gauge.cpp
float empGaugeRight();                           // native_emp_gauge.cpp
bool backupArmed(win32::WinApplication* app);    // native_backup.cpp
float backupReady(win32::WinApplication* app);
float backupCalledLeft(win32::WinApplication* app);

namespace
{

namespace units
{
constexpr x86::reg32 kSplitScreen = 0x6fd3b0;   // 1: two players
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr x86::reg32 kNight = 0x6fd4c8;         // nonzero at night
constexpr Uint64 kPausedNs = 150 * SDL_NS_PER_MS;
// The atlas (tools/generate_backup_lights.py: TILE_W, TILE_H, GUTTER, STATES).
constexpr const char* kAtlasFile = "assets/backup/backup-atlas.png";   // beside the executable
constexpr const char* kAssetPath = "backup/backup-atlas.png";          // in an Android build's assets
constexpr int kTileW = 256, kTileH = 80, kGutter = 8, kTiles = 4;
constexpr int kAtlasW = kGutter + kTiles * (kTileW + kGutter), kAtlasH = kTileH + 2 * kGutter;
enum Tile { kTileDark = 0, kTileBlue = 1, kTileRed = 2, kTileBoth = 3 };
// Where, HUD units.
constexpr float kGap = 18.0f;                   // from the charger's lock bar
constexpr float kBottom = 14.0f;                // from the picture's bottom, with no bottle to stand by
constexpr float kHeight = 80.0f;                // the charger's body
constexpr float kLightW = 72.0f;                // a light bar, its tile's shape
constexpr float kLightH = kLightW * float(kTileH) / float(kTileW);
constexpr float kLightGap = 8.0f;               // between the two
constexpr float kBarGap = 4.0f;                 // the bar right of them
constexpr float kBarWidth = 6.0f;
constexpr float kBarLine = 1.0f;
constexpr float kBarInset = 1.5f;
// The words over it, as the charger's.
constexpr const char* kWords = "BACKUP UNITS";
constexpr float kLabelCap = 8.0f;
constexpr float kLabelAbove = 8.0f;             // the charger's terminal and its gap
// Colours.
constexpr float kDay[3] = { 1.0f, 1.0f, 1.0f };
constexpr float kNightLine[3] = { 71.0f / 255.0f, 224.0f / 255.0f, 0.0f };   // the bottle's night green
constexpr float kInside[4] = { 0.0f, 0.02f, 0.06f, 0.45f };
constexpr float kChargeLow[3] = { 0.36f, 0.42f, 0.55f };    // slate, just called back
constexpr float kChargeHigh[3] = { 0.92f, 0.95f, 1.0f };    // white, ready
constexpr float kBlue[3] = { 0.12f, 0.45f, 1.0f };
constexpr float kRed[3] = { 1.0f, 0.1f, 0.06f };
constexpr float kBarAlpha = 0.9f;
// Timing.
constexpr float kFlashPeriod = 0.5f;            // s: a light blue then red
constexpr float kSwingPeriod = 0.8f;            // s: the bar blue to red and back
constexpr float kReadyPeriod = 1.2f;            // s: the ready glow's pulse
constexpr float kReadyLeast = 0.65f;
constexpr float kDarkLights = 0.85f;            // the dark lights' opacity
}  // namespace units

using namespace units;

struct Art
{
    std::shared_ptr<OverlayArt> pictures;   // the font, and the lights in its icon
    HudFont font;
};

std::unique_ptr<Art> s_art;
bool s_artTried = false;
x86::sreg32 s_lastClock = -1;
Uint64 s_clockMovedNs = 0;
Uint64 s_lastNs = 0;
float s_time = 0.0f;   // s of the gauge's own, for its flashing

bool enabled()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_BACKUP_UI");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

/* The light bars into the picture's icon, premultiplied by their alpha. */
bool readLights(OverlayArt& out)
{
    const char* base = SDL_GetBasePath();
    const std::string beside = std::string(base ? base : "") + kAtlasFile;
    const char* tries[] = { beside.c_str(), kAssetPath };
    SDL_Surface* loaded = nullptr;
    for (const char* path : tries)
        if ((loaded = SDL_LoadPNG(path)) != nullptr)
            break;
    if (!loaded)
    {
        SDL_Log("[BACKUP] the light bars %s not read (%s)", beside.c_str(), SDL_GetError());
        return false;
    }
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
    SDL_DestroySurface(loaded);
    if (!rgba || rgba->w != kAtlasW || rgba->h != kAtlasH)
    {
        SDL_Log("[BACKUP] the light bars %s are not %dx%d", beside.c_str(), kAtlasW, kAtlasH);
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
            const std::uint8_t* p = pixels + std::size_t(y) * rgba->pitch + std::size_t(x) * 4;
            std::uint8_t* o = &out.icon[(std::size_t(y) * kAtlasW + std::size_t(x)) * 4];
            const float a = float(p[3]) / 255.0f;
            for (int c = 0; c < 3; ++c)
                o[c] = std::uint8_t(float(p[c]) * a + 0.5f);
            o[3] = p[3];
        }
    SDL_DestroySurface(rgba);
    return true;
}

const Art* art()
{
    if (s_art || s_artTried)
        return s_art.get();
    s_artTried = true;
    auto made = std::make_unique<Art>();
    made->pictures = std::make_shared<OverlayArt>();
    if (!readHudFont(*made->pictures, made->font) || !readLights(*made->pictures))
        return nullptr;
    s_art = std::move(made);
    return s_art.get();
}

void flat(Overlay& o, float x0, float y0, float x1, float y1, const float rgb[3], float a)
{
    o.quads.push_back({ x0, y0, x1, y1, 0.0f, 0.0f, 0.0f, 0.0f, rgb[0], rgb[1], rgb[2], a, OverlayQuad::Flat });
}

void light(Overlay& o, float x0, float y0, Tile tile, float bright, float alpha)
{
    const float u0 = float(kGutter + int(tile) * (kTileW + kGutter)) / float(kAtlasW);
    const float u1 = u0 + float(kTileW) / float(kAtlasW);
    const float v0 = float(kGutter) / float(kAtlasH), v1 = float(kGutter + kTileH) / float(kAtlasH);
    o.quads.push_back({ x0, y0, x0 + kLightW, y0 + kLightH, u0, v0, u1, v1, bright, bright, bright, alpha,
                        OverlayQuad::Icon });
}

void mix(const float a[3], const float b[3], float t, float out[3])
{
    for (int c = 0; c < 3; ++c)
        out[c] = a[c] + (b[c] - a[c]) * t;
}

}  // namespace

/* Once a frame (onSwap, after the EMP's charger, which it stands by). */
void backupGaugeTick(win32::WinApplication* app)
{
    const Uint64 now = SDL_GetTicksNS();
    const float since = s_lastNs ? SDL_min(float(double(now - s_lastNs) * 1e-9), 0.1f) : 0.0f;
    s_lastNs = now;
    if (!raceIsRunning() || app->getMemory<x86::reg32>(kSplitScreen) == 1)
    {
        s_lastClock = -1;
        return;
    }
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    if (clock != s_lastClock)
        s_clockMovedNs = now;
    s_lastClock = clock;
    const bool paused = now - s_clockMovedNs > kPausedNs;
    if (!enabled() || (paused && !hudEditorUp()) || !backupArmed(app))
        return;
    const Art* a = art();
    if (!a)
        return;
    if (!paused)
        s_time += since;
    auto overlay = std::make_shared<Overlay>();
    Overlay& o = *overlay;
    o.art = a->pictures;
    const bool night = app->getMemory<x86::reg32>(kNight) != 0;
    const float* line = night ? kNightLine : kDay;
    const float bottleBottom = nitroGaugeBottom();
    const float y1 = bottleBottom > 0.0f ? bottleBottom : kOverlayUnits - kBottom;
    const float y0 = y1 - kHeight;
    const float x0 = empGaugeRight() + kGap;
    const float lightsTop = 0.5f * (y0 + y1) - kLightH - 0.5f * kLightGap;
    const float bx0 = x0 + kLightW + kBarGap, bx1 = bx0 + kBarWidth;
    // The bar's frame and inside.
    flat(o, bx0, y0, bx1, y1, kInside, kInside[3]);
    flat(o, bx0, y0, bx1, y0 + kBarLine, line, 0.8f);
    flat(o, bx0, y1 - kBarLine, bx1, y1, line, 0.8f);
    flat(o, bx0, y0, bx0 + kBarLine, y1, line, 0.8f);
    flat(o, bx1 - kBarLine, y0, bx1, y1, line, 0.8f);
    const float fx0 = bx0 + kBarInset, fx1 = bx1 - kBarInset, fy0 = y0 + kBarInset, fy1 = y1 - kBarInset;
    const float called = backupCalledLeft(app);
    float rgb[3];
    if (called >= 0.0f)
    {
        // Called: the lights flash, out of step; the bar drains, blue to red and back.
        const float phase = std::fmod(s_time, kFlashPeriod) / kFlashPeriod;
        const Tile first = phase < 0.5f ? kTileBlue : kTileRed, second = phase < 0.5f ? kTileRed : kTileBlue;
        light(o, x0, lightsTop, first, 1.0f, 1.0f);
        light(o, x0, lightsTop + kLightH + kLightGap, second, 1.0f, 1.0f);
        const float swing = 0.5f - 0.5f * std::cos(s_time * 2.0f * SDL_PI_F / kSwingPeriod);
        mix(kBlue, kRed, swing, rgb);
        if (called > 0.0f)
            flat(o, fx0, fy1 - (fy1 - fy0) * called, fx1, fy1, rgb, kBarAlpha);
    }
    else
    {
        const float ready = SDL_max(0.0f, backupReady(app));
        if (ready >= 1.0f)
        {
            // Ready: both lit, glowing gently; the bar full.
            const float wave = 0.5f - 0.5f * std::cos(s_time * 2.0f * SDL_PI_F / kReadyPeriod);
            const float glow = kReadyLeast + (1.0f - kReadyLeast) * wave;
            light(o, x0, lightsTop, kTileBoth, glow, 1.0f);
            light(o, x0, lightsTop + kLightH + kLightGap, kTileBoth, glow, 1.0f);
            flat(o, fx0, fy0, fx1, fy1, kChargeHigh, kBarAlpha * glow);
        }
        else
        {
            // Charging: dark lights, the bar filling slate to white.
            light(o, x0, lightsTop, kTileDark, 1.0f, kDarkLights);
            light(o, x0, lightsTop + kLightH + kLightGap, kTileDark, 1.0f, kDarkLights);
            mix(kChargeLow, kChargeHigh, ready, rgb);
            if (ready > 0.0f)
                flat(o, fx0, fy1 - (fy1 - fy0) * ready, fx1, fy1, rgb, kBarAlpha);
        }
    }
    // The words over it, centred on the whole, in the HUD's font as the charger's.
    const float scale = kLabelCap / a->font.capTexels;
    const float width = hudTextAdvance(a->font, kWords) * scale;
    const float middle = 0.5f * (x0 + bx1);
    addHudText(o.quads, *a->pictures, a->font, middle - width * 0.5f,
               y0 - kLabelAbove - kLabelCap - a->font.capTop * scale, scale, kWords, line, 0.9f);
    win32::glide2x::overlayFrame(OverlayBackup, std::move(overlay));
}

}  // namespace nfs3hp
