#include <nfs3hp.h>
#include "led_panel.h"
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <chrono>
#include <future>
#include <iterator>
#include <memory>

/* Port: the start's countdown on a panel of lamps (NFS_LED_COUNTDOWN, on),
 * after NFS High Stakes' -- in place of the game's solid letters turning in
 * the middle of the picture (sub_482620, native_render.cpp's countdownNative).
 *
 * When.  The game's own times: its race clock ([0x7d3684], 64 a second) puts
 * 3, 2, 1 and 0 (GO) in [0x552858] at 0x140, 0x180, 0x1c0 and 0x200, saying
 * each aloud as it does (0x4c48f5; none of that is touched), and sub_482620
 * drew them until 0x220.  The panel comes up dark just before the 3, each text
 * flares on its own tick, and after 0x220 the panel fades.  All of it follows
 * from the clock and that number alone, so a pause holds it and a restart
 * starts it again.
 *
 * How.  Asked for where the game calls sub_482620, once a frame while a race is
 * drawn and not paused: a layer of the port's overlay (OverlayCountdown) for
 * that frame.  The pictures are made on a thread of their own as the first race
 * starts, seconds before they are needed. */
namespace nfs3hp
{
namespace
{

namespace countdown_
{
// The race's clock, ticks: 64 a second.
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr x86::reg32 kNumber = 0x552858;    // a byte: 4 before the 3, then 3, 2, 1, 0 for GO
constexpr int kNumbers = 4;
constexpr int kFirst = 0x140;               // the 3 comes up
constexpr int kEach = 0x40;                 // and each of the others so long after the one before
constexpr int kEnd = 0x220;                 // the game stops drawing GO
// The panel's own times, ticks.
constexpr int kComesUp = kFirst - 28;       // dark, before the 3
constexpr float kFadeIn = 14.0f;
constexpr float kFadeOut = 16.0f;           // after kEnd
constexpr float kFlare = 40.0f;             // a text's flare dying down to its steady light (0.6 s, High Stakes')
constexpr float kCooling = 7.0f;            // the text before it going out
// Where, HUD units (kOverlayUnits high): its centre, down from the picture's top, and its size.
constexpr float kCentreY = 178.0f;
constexpr float kScale = 1.0f;
constexpr const char* kTexts[kNumbers] = { "GO", "1", "2", "3" };   // by the game's number
}  // namespace countdown_

std::shared_future<std::shared_ptr<const OverlayArt>> s_art;

bool enabled()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_LED_COUNTDOWN");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

}  // namespace

/* The countdown's part of this frame.  False when the game's own is to be drawn. */
bool ledCountdown(win32::WinApplication* app)
{
    using namespace countdown_;
    if (!enabled())
        return false;
    if (!s_art.valid())
        s_art = std::async(std::launch::async, led::makePanelArt).share();
    const int clock = int(app->getMemory<x86::reg32>(kRaceClock));
    if (clock < kComesUp || float(clock) >= float(kEnd) + kFadeOut)
        return true;   // nothing to show: nor had the game
    const int number = app->getMemory<x86::reg8>(kNumber);
    if (number >= kNumbers && clock > kFirst + 1)
        return true;   // the race's clock runs without a countdown
    if (s_art.wait_for(std::chrono::seconds(0)) != std::future_status::ready)
        return false;

    led::PanelState state;
    state.opacity = SDL_min(float(clock - kComesUp + 1) / kFadeIn, (float(kEnd) + kFadeOut - float(clock)) / kFadeOut);
    if (number < kNumbers)
    {
        const float since = float(SDL_max(clock - (kFirst + (kNumbers - 1 - number) * kEach), 0));
        state.text = kTexts[number];
        state.glow = SDL_max(1.0f - since / kFlare, 0.0f);
        if (number + 1 < kNumbers)
        {
            state.cooling = kTexts[number + 1];
            state.coolingLevel = SDL_max(1.0f - since / kCooling, 0.0f);
        }
    }
    int x = 0, y = 0, width = 0, height = 0, pixelW = 0, pixelH = 0;
    const bool sized = win32::glide2x::screenRect(x, y, width, height, pixelW, pixelH) && width > 0 && height > 0;
    const float middle = kOverlayUnits * (sized ? float(width) / float(height) : 4.0f / 3.0f) * 0.5f;
    return win32::glide2x::overlayFrame(OverlayCountdown, led::drawPanel(s_art.get(), state, middle, kCentreY, kScale));
}

}  // namespace nfs3hp
