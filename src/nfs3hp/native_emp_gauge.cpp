#include <nfs3hp.h>
#include "native_emp.h"
#include "native_hud_font.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <cmath>
#include <memory>

/* Port: the EMP's charger on the HUD (NFS_EMP_UI, on), and its flash on the
 * picture.
 *
 * The charger.  Shown to a player who drives a cop (empPlayerArmed): a cell
 * standing right of the nitro bottle (nitroGaugeRight), its bottom on the
 * bottle's line and as tall as it, with kCells bars that light from the bottom
 * as it charges (empCharge) -- electric blue going to cyan -- and a bolt over
 * them, dim until it is charged.  A thin bar right of it fills amber to cyan
 * as the lock on the player's target comes (empLock).  Over it, in the HUD's
 * own font: CHARGING while the charger fills (first, whatever the target is
 * doing); EMP FIRING while a shot takes, FAILED (red, shaken) for a moment
 * when its target got out of reach before it did (empFiring, empFailed);
 * charged, NO TARGET until one is picked (its key, E), TOO FAR 340M
 * while it is beyond the lock's reach, TARGET HIT while it is under an EMP
 * already, and LOCKING, and EMP READY -- the cell and its bolt
 * pulsing white-cyan -- once it may be fired (and it fires by itself).  A
 * press of the key that finds no racer to pick turns the words red and shakes
 * them.
 *
 * The targets.  The EMP's target and the racer the player chases (the game's
 * own chase, the siren's) each get a square round them on the screen, from
 * the car's box projected into the main view (native_particles.cpp's
 * markTargets, empSetTargetBox), with EMP or CHASE over it; the EMP's in the
 * lock's colour, its bar under it filling as the lock comes.  The player's own car hit by a
 * cop's EMP shows the same cell in red, draining with the seconds it has left
 * (empPlayerHitLeft), and the seconds over it.  Drawn with no art of its own:
 * flat quads and triangles of the port's overlay (lib/overlay.h, OverlayEmp),
 * and the font's picture for the words.  Nothing in a pause or a split screen.
 *
 * The flash.  empFlash, each frame, to the renderer (glide2x::empFlash): a
 * blue vignette pulsing twice as the player is hit or fires -- none in a
 * pause. */
namespace nfs3hp
{

bool raceIsRunning();       // nfs3hp_main.cpp
bool hudEditorUp();
float nitroGaugeRight();    // native_nitro_gauge.cpp
float nitroGaugeBottom();

namespace
{

namespace cell
{
constexpr x86::reg32 kSplitScreen = 0x6fd3b0;   // 1: two players
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr x86::reg32 kNight = 0x6fd4c8;         // nonzero at night
constexpr Uint64 kPausedNs = 150 * SDL_NS_PER_MS;
// Where, HUD units.
constexpr float kGap = 6.0f;                    // from the bottle's right edge
constexpr float kLeft = 120.0f;                 // with no bottle to stand by
constexpr float kBottom = 14.0f;                // from the picture's bottom, likewise
constexpr float kWidth = 24.0f;
constexpr float kHeight = 84.0f;                // the bottle's
constexpr float kCapWidth = 10.0f;              // the terminal on its top
constexpr float kCapHeight = 4.0f;
constexpr float kLine = 2.0f;                   // the outline
constexpr float kInset = 3.5f;                  // the bars inside it
constexpr int kCells = 10;
constexpr float kCellGap = 1.5f;
// The words over it.
constexpr float kLabelCap = 8.0f;               // a capital's height
constexpr float kLabelAbove = 4.0f;             // between the capitals' feet and the terminal
// Colours.
constexpr float kDay[3] = { 1.0f, 1.0f, 1.0f };
constexpr float kNightLine[3] = { 71.0f / 255.0f, 224.0f / 255.0f, 0.0f };   // the bottle's night green
constexpr float kInside[4] = { 0.0f, 0.02f, 0.06f, 0.45f };
constexpr float kLow[3] = { 0.13f, 0.40f, 1.0f };     // electric blue, the first bar
constexpr float kHigh[3] = { 0.24f, 0.91f, 1.0f };    // cyan, the last
constexpr float kReady[3] = { 0.85f, 0.98f, 1.0f };   // white-cyan, ready
constexpr float kHitColour[3] = { 1.0f, 0.22f, 0.16f };
constexpr float kBarAlpha = 0.9f;
constexpr float kBoltDim = 0.35f;
constexpr float kPulsePeriod = 0.6f;            // s, the ready pulse
constexpr float kPulseLeast = 0.55f;
// The lock: a thin bar right of the cell, filling as the player keeps lined up.
constexpr float kLockGap = 3.0f;
constexpr float kLockWidth = 5.0f;
constexpr float kLockFrom[3] = { 1.0f, 0.69f, 0.13f };    // amber, just lined up
constexpr float kLockTo[3] = { 0.24f, 0.91f, 1.0f };      // cyan, locked
// A press that cannot fire: the words red and shaken for a moment.
constexpr float kRefusedSeconds = 0.5f;
constexpr float kShake = 2.0f;                  // HUD units either way
constexpr float kShakeRate = 60.0f;             // rad/s
constexpr float kRefused[3] = { 1.0f, 0.3f, 0.25f };
constexpr float kDimWords = 0.6f;               // NO TARGET's opacity
constexpr float kChargedBolt = 0.85f;           // the bolt charged, not yet locked
// The boxes round the targets, HUD units.
constexpr x86::reg32 kHudHeight = 0x7cdacc;     // the HUD's own, in pixels: the game's projection's
constexpr float kBoxLine = 1.5f;
constexpr float kBoxPad = 1.15f;                // the square this much bigger than the car
constexpr float kBoxLeast = 14.0f;              // and never smaller
constexpr float kBoxMost = 240.0f;
constexpr float kBoxInset = 4.0f;               // the EMP's inside the chase's, on one car
constexpr float kBoxWordsCap = 7.0f;
constexpr float kBoxWordsAbove = 3.0f;
constexpr float kBoxLockBar = 2.0f;             // the lock's bar under the EMP's box: its height
constexpr float kBoxLockGap = 2.0f;
constexpr float kChaseColour[3] = { 1.0f, 1.0f, 1.0f };
constexpr float kBoxAlpha = 0.9f;
// The bolt, a share of the cell's inside across and down: two triangles.
constexpr float kBolt[6][2] = { { 0.66f, 0.06f }, { 0.18f, 0.56f }, { 0.58f, 0.50f },
                                { 0.42f, 0.48f }, { 0.84f, 0.42f }, { 0.36f, 0.94f } };
}  // namespace cell

using namespace cell;

/* The targets' boxes, as the main view was drawn (markTargets), the game's
 * pixels; and the HUD units a pixel. */
struct Box
{
    bool on = false;
    float x0 = 0.0f, y0 = 0.0f, x1 = 0.0f, y1 = 0.0f;
};
Box s_boxes[2];
float s_unit = 0.0f;

struct Art
{
    std::shared_ptr<OverlayArt> pictures;
    HudFont font;
};

std::unique_ptr<Art> s_art;
bool s_artTried = false;
x86::sreg32 s_lastClock = -1;
Uint64 s_clockMovedNs = 0;
float s_pulse = 0.0f;
Uint64 s_lastNs = 0;

bool enabled()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_EMP_UI");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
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

void flat(Overlay& o, float x0, float y0, float x1, float y1, const float rgb[3], float a)
{
    o.quads.push_back({ x0, y0, x1, y1, 0.0f, 0.0f, 0.0f, 0.0f, rgb[0], rgb[1], rgb[2], a, OverlayQuad::Flat });
}

void corner(Overlay& o, float x, float y, const float rgb[3], float a)
{
    o.vertices.push_back({ x, y, 0.0f, 0.0f, rgb[0], rgb[1], rgb[2], a, OverlayQuad::Flat });
}

void label(Overlay& o, const Art& a, float middle, float feet, const char* text, const float rgb[3], float alpha)
{
    const float scale = kLabelCap / a.font.capTexels;
    const float width = hudTextAdvance(a.font, text) * scale;
    addHudText(o.quads, *a.pictures, a.font, middle - width * 0.5f, feet - kLabelCap - a.font.capTop * scale, scale,
               text, rgb, alpha);
}

void outline(Overlay& o, float x0, float y0, float x1, float y1, const float rgb[3], float a)
{
    flat(o, x0, y0, x1, y0 + kBoxLine, rgb, a);
    flat(o, x0, y1 - kBoxLine, x1, y1, rgb, a);
    flat(o, x0, y0, x0 + kBoxLine, y1, rgb, a);
    flat(o, x1 - kBoxLine, y0, x1, y1, rgb, a);
}

/* A box's square in HUD units, round its car's bounds. */
bool square(const Box& b, float& x0, float& y0, float& x1, float& y1)
{
    if (!b.on || s_unit <= 0.0f)
        return false;
    const float cx = 0.5f * (b.x0 + b.x1) * s_unit, cy = 0.5f * (b.y0 + b.y1) * s_unit;
    const float side = SDL_clamp(SDL_max(b.x1 - b.x0, b.y1 - b.y0) * s_unit * kBoxPad, kBoxLeast, kBoxMost);
    x0 = cx - side * 0.5f;
    x1 = cx + side * 0.5f;
    y0 = cy - side * 0.5f;
    y1 = cy + side * 0.5f;
    return true;
}

void words(Overlay& o, const Art& a, float x, float feet, const char* text, const float rgb[3], bool right)
{
    const float scale = kBoxWordsCap / a.font.capTexels;
    const float width = hudTextAdvance(a.font, text) * scale;
    addHudText(o.quads, *a.pictures, a.font, right ? x - width : x, feet - kBoxWordsCap - a.font.capTop * scale,
               scale, text, rgb, kBoxAlpha);
}

/* The EMP's target and the chase's, each a square round it and its name over
 * it: CHASE white, EMP in the lock's colour (amber to cyan, red under an EMP
 * already) with the lock's bar under it.  One car both: the EMP's square inside
 * the chase's, CHASE over its left and EMP over its right. */
void drawBoxes(Overlay& o, const Art& a)
{
    float e0, e1, e2, e3, c0, c1, c2, c3;
    const bool chase = square(s_boxes[1], c0, c1, c2, c3);
    bool emp = square(s_boxes[0], e0, e1, e2, e3);
    // One car both: its two boxes are the same projection, to the bit.
    const bool same = chase && emp && s_boxes[0].x0 == s_boxes[1].x0 && s_boxes[0].y0 == s_boxes[1].y0
                      && s_boxes[0].x1 == s_boxes[1].x1 && s_boxes[0].y1 == s_boxes[1].y1;
    float rgb[3];
    const float lock = SDL_max(0.0f, empLock());
    for (int c = 0; c < 3; ++c)
        rgb[c] = empTargetStunned() ? kHitColour[c] : kLockFrom[c] + (kLockTo[c] - kLockFrom[c]) * lock;
    if (chase)
    {
        outline(o, c0, c1, c2, c3, kChaseColour, kBoxAlpha);
        words(o, a, c0, c1 - kBoxWordsAbove, "CHASE", kChaseColour, false);
    }
    if (emp)
    {
        if (same)
        {
            e0 = c0 + kBoxInset;
            e1 = c1 + kBoxInset;
            e2 = c2 - kBoxInset;
            e3 = c3 - kBoxInset;
            words(o, a, c2, c1 - kBoxWordsAbove, "EMP", rgb, true);
        }
        else
            words(o, a, e0, e1 - kBoxWordsAbove, "EMP", rgb, false);
        outline(o, e0, e1, e2, e3, rgb, kBoxAlpha);
        const float bottom = (same ? c3 : e3) + kBoxLockGap;
        flat(o, e0, bottom, e2, bottom + kBoxLockBar, kInside, kInside[3]);
        if (lock > 0.0f)
            flat(o, e0, bottom, e0 + (e2 - e0) * lock, bottom + kBoxLockBar, rgb, kBoxAlpha);
    }
}

/* The cell: `level` 0 to 1 of its bars lit, in `low` to `high` (or all in
 * `solid`), its bolt at `bolt` of its full light, the words over it. */
void draw(const Art& a, bool night, float level, const float* solid, float bolt, float pulse, const char* words,
          const float* wordsColour, float wordsAlpha = -1.0f, float lock = -1.0f, float shake = 0.0f)
{
    auto overlay = std::make_shared<Overlay>();
    Overlay& o = *overlay;
    o.art = a.pictures;
    const float right = nitroGaugeRight(), bottleBottom = nitroGaugeBottom();
    const float x0 = right > 0.0f ? right + kGap : kLeft;
    const float bottom = bottleBottom > 0.0f ? bottleBottom : kOverlayUnits - kBottom;
    const float x1 = x0 + kWidth, y1 = bottom, y0 = bottom - kHeight + kCapHeight;
    const float* line = night ? kNightLine : kDay;
    // Inside, outline and terminal.
    flat(o, x0, y0, x1, y1, kInside, kInside[3]);
    flat(o, x0, y0, x1, y0 + kLine, line, 1.0f);
    flat(o, x0, y1 - kLine, x1, y1, line, 1.0f);
    flat(o, x0, y0, x0 + kLine, y1, line, 1.0f);
    flat(o, x1 - kLine, y0, x1, y1, line, 1.0f);
    const float middle = 0.5f * (x0 + x1);
    flat(o, middle - kCapWidth * 0.5f, y0 - kCapHeight, middle + kCapWidth * 0.5f, y0, line, 1.0f);
    // The bars, from the bottom.
    const float ix0 = x0 + kInset, ix1 = x1 - kInset, iy0 = y0 + kInset, iy1 = y1 - kInset;
    const float barH = (iy1 - iy0 - kCellGap * float(kCells - 1)) / float(kCells);
    for (int i = 0; i < kCells; ++i)
    {
        const float lit = SDL_clamp(level * float(kCells) - float(i), 0.0f, 1.0f);
        if (lit <= 0.0f)
            break;
        const float b = iy1 - float(i) * (barH + kCellGap);
        const float t = b - barH * lit;   // the last one rises with the charge
        float rgb[3];
        const float along = float(i) / float(kCells - 1);
        for (int c = 0; c < 3; ++c)
            rgb[c] = solid ? solid[c] : kLow[c] + (kHigh[c] - kLow[c]) * along;
        flat(o, ix0, t, ix1, b, rgb, kBarAlpha * pulse);
    }
    // The bolt over them.
    const float boltRgb[3] = { solid ? solid[0] : kReady[0], solid ? solid[1] : kReady[1],
                               solid ? solid[2] : kReady[2] };
    for (const auto& p : kBolt)
        corner(o, ix0 + (ix1 - ix0) * p[0], iy0 + (iy1 - iy0) * p[1], boltRgb, bolt);
    // The lock beside it, while there is one to show, filled as far as it has come.
    if (lock >= 0.0f)
    {
        const float lx0 = x1 + kLockGap, lx1 = lx0 + kLockWidth;
        flat(o, lx0, y0, lx1, y1, kInside, kInside[3]);
        flat(o, lx0, y0, lx1, y0 + 1.0f, line, 0.8f);
        flat(o, lx0, y1 - 1.0f, lx1, y1, line, 0.8f);
        flat(o, lx0, y0, lx0 + 1.0f, y1, line, 0.8f);
        flat(o, lx1 - 1.0f, y0, lx1, y1, line, 0.8f);
        float rgb[3];
        for (int c = 0; c < 3; ++c)
            rgb[c] = kLockFrom[c] + (kLockTo[c] - kLockFrom[c]) * lock;
        const float top = y1 - 1.5f - (y1 - y0 - 3.0f) * lock;
        if (lock > 0.0f)
            flat(o, lx0 + 1.5f, top, lx1 - 1.5f, y1 - 1.5f, rgb, kBarAlpha);
    }
    if (words)
        label(o, a, middle + shake, y0 - kCapHeight - kLabelAbove, words, wordsColour ? wordsColour : line,
              wordsAlpha >= 0.0f ? wordsAlpha : wordsColour ? pulse : 0.9f);
    drawBoxes(o, a);
    win32::glide2x::overlayFrame(OverlayEmp, std::move(overlay));
}

}  // namespace

/* Where the charger and its lock bar end on the right, HUD units, for what
 * stands beside it (native_backup_gauge.cpp). */
float empGaugeRight()
{
    const float right = nitroGaugeRight();
    const float x0 = right > 0.0f ? right + kGap : kLeft;
    return x0 + kWidth + kLockGap + kLockWidth;
}

void empClearTargetBoxes()
{
    for (Box& b : s_boxes)
        b.on = false;
}

void empSetTargetBox(int which, float x0, float y0, float x1, float y1)
{
    if (which < 0 || which > 1)
        return;
    s_boxes[which] = { true, x0, y0, x1, y1 };
}

/* Once a frame (onSwap, after the nitro bottle, whose place it stands by). */
void empGaugeTick(win32::WinApplication* app)
{
    const Uint64 now = SDL_GetTicksNS();
    const float since = s_lastNs ? float(double(now - s_lastNs) * 1e-9) : 0.0f;
    s_lastNs = now;
    const bool running = raceIsRunning() && app->getMemory<x86::reg32>(kSplitScreen) != 1;
    if (!running)
    {
        s_lastClock = -1;
        s_clockMovedNs = 0;
        win32::glide2x::empFlash(0.0f, 0.0f);
        return;
    }
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    if (clock != s_lastClock)
        s_clockMovedNs = now;
    s_lastClock = clock;
    const bool paused = now - s_clockMovedNs > kPausedNs;
    const float flash = paused ? 0.0f : empFlash();
    win32::glide2x::empFlash(flash, empFlashSeed());
    /* NFS_EMP_TRACE: the vignette sent, once a second while it shows. */
    {
        static const bool traced = SDL_getenv("NFS_EMP_TRACE") != nullptr;
        static Uint64 s_saidNs = 0;
        if (traced && flash > 0.0f && now - s_saidNs >= SDL_NS_PER_SECOND)
        {
            s_saidNs = now;
            SDL_Log("[EMP] the vignette at %.2f (the player's EMP %.1f s left)", double(flash), double(empPlayerHitLeft()));
        }
    }
    if (!enabled() || (paused && !hudEditorUp()))
        return;
    const Art* a = art();
    if (!a)
        return;
    const bool night = app->getMemory<x86::reg32>(kNight) != 0;
    const x86::sreg32 hudH = x86::sreg32(app->getMemory<x86::reg32>(kHudHeight));
    s_unit = hudH > 0 ? kOverlayUnits / float(hudH) : 0.0f;
    s_pulse = std::fmod(s_pulse + SDL_min(since, 0.1f), kPulsePeriod);
    const float wave = 0.5f - 0.5f * std::cos(s_pulse * 2.0f * SDL_PI_F / kPulsePeriod);
    const float hitLeft = empPlayerHitLeft();
    if (hitLeft > 0.0f)
    {
        char seconds[16];
        SDL_snprintf(seconds, sizeof seconds, "EMP %.0f", double(SDL_ceilf(hitLeft)));
        const float pulse = kPulseLeast + (1.0f - kPulseLeast) * wave;
        draw(*a, night, SDL_clamp(hitLeft / empLength(), 0.0f, 1.0f), kHitColour, kBoltDim, pulse, seconds,
             kHitColour);
        return;
    }
    if (!empPlayerArmed())
        return;
    /* A press that could not fire: why, in red, shaken. */
    static unsigned s_refusals = 0;
    static float s_refusedFor = 0.0f;
    if (empRefusals() != s_refusals)
    {
        s_refusals = empRefusals();
        s_refusedFor = kRefusedSeconds;
    }
    s_refusedFor = SDL_max(0.0f, s_refusedFor - SDL_min(since, 0.1f));
    const float shake = s_refusedFor > 0.0f ? kShake * std::sin(s_refusedFor * kShakeRate) : 0.0f;
    const float charge = empCharge();
    const float lock = empLock();
    /* A shot taking: EMP FIRING, the lock bar full and the bolt pulsing; one
     * that failed (its target out of reach before it took): FAILED, red and
     * shaken, over the charger filling again. */
    const float firing = empFiring();
    if (firing >= 0.0f)
    {
        const float pulse = kPulseLeast + (1.0f - kPulseLeast) * wave;
        draw(*a, night, empCharge(), nullptr, pulse, 1.0f, "EMP FIRING", kReady, pulse, 1.0f);
        return;
    }
    if (empFailed())
    {
        const float failShake = kShake * std::sin(s_pulse * kShakeRate);
        draw(*a, night, empCharge(), nullptr, kBoltDim, 1.0f, "FAILED", kRefused, 1.0f, SDL_max(0.0f, empLock()),
             failShake);
        return;
    }
    if (empReady())
    {
        const float pulse = kPulseLeast + (1.0f - kPulseLeast) * wave;
        draw(*a, night, 1.0f, kReady, pulse, pulse, "EMP READY", kReady, -1.0f, 1.0f);
        return;
    }
    char words[24];
    const float* colour = nullptr;
    float alpha = -1.0f;
    /* Charging comes first: just fired, the charger empty is what matters,
     * not that the target is still under the EMP it was given. */
    if (charge < 1.0f)
        SDL_snprintf(words, sizeof words, "CHARGING");
    else if (lock < 0.0f)
    {
        SDL_snprintf(words, sizeof words, "NO TARGET");
        alpha = kDimWords;
    }
    else if (empTargetStunned())
        SDL_snprintf(words, sizeof words, "TARGET HIT");
    else if (!empTargetInRange())
        SDL_snprintf(words, sizeof words, "TOO FAR %dM", int(empTargetDistance()));
    else
        SDL_snprintf(words, sizeof words, "LOCKING");
    if (s_refusedFor > 0.0f)
    {
        colour = kRefused;
        alpha = 1.0f;
    }
    draw(*a, night, charge, nullptr, charge >= 1.0f ? kChargedBolt : kBoltDim, 1.0f, words, colour, alpha, lock,
         shake);
}

}  // namespace nfs3hp
