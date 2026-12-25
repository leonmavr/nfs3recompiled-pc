#include "native_career.h"
#include "career_tune.h"
#include "native_hud_font.h"
#include "native_settings.h"
#include "native_emp.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdlib>
#include <functional>
#include <map>
#include <memory>

/* The career's screens, over the game's first screen (One Player..., Career:
 * native_frontend_dialogs.cpp) and, back from a race, over whichever screen the
 * game opens then.  While they are up the screen's own items are neither drawn
 * nor given keys (native_frontend_loop.cpp), as with the vinyl editor.
 *
 * Everything is drawn anew each frame on an overlay layer over the window
 * (ThrashRenderer::swap), in the menus' 640 x 480 but at the window's own
 * pixels -- a menu's picture is 640 x 480 and lettering in it was a blur; what can be chosen is noted as it is drawn
 * (hot), so the pointer, the arrows and Enter all work from one list.
 *
 *   Hub      the chapter's events as tiles: a title, the road, what it pays
 *   Detail   one event: its road, its rule, Race
 *   Shop     the cars open so far, one a screen, turning
 *   Garage   the player's cars, the same, and on one panel all their tuning
 *   Page     the story: a picture (or its placeholder), words, a choice
 *   Look     the test at Grizzly's yard
 *   Results  what a race came to */
namespace nfs3hp
{
bool nitroBottleIcon(std::vector<std::uint8_t>& rgba, int& w, int& h);   // native_nitro_gauge.cpp

namespace career
{
namespace
{

// The game's.
constexpr x86::reg32 kMouseX = 0x55e5e4, kMouseY = 0x55e5e8;
constexpr x86::reg32 kMouseButton = 0x49c080;     // 0x0d with the left button held
constexpr x86::reg32 kPlaySound = 0x4181d0;       // (sound, volume)
constexpr std::uint32_t kSoundMove = 0, kSoundBack = 3, kSoundEnter = 4, kVolumeFull = 0x7f, kVolumeTick = 0x2d;
constexpr std::uint16_t kKeyEnter = 0x0d, kKeyEscape = 0x1b, kKeyUp = 0x4800, kKeyDown = 0x5000, kKeyLeft = 0x4b00,
                        kKeyRight = 0x4d00;
constexpr x86::reg32 kActionRace = 6;

// The look: the menus' own navy, blue and yellow.
struct Colour
{
    float r, g, b;
};
constexpr Colour kInk{ 0.020f, 0.027f, 0.090f }, kNavy{ 0.055f, 0.075f, 0.20f }, kNavyLit{ 0.10f, 0.15f, 0.36f };
constexpr Colour kBlue{ 0.392f, 0.616f, 0.992f }, kYellow{ 1.0f, 0.894f, 0.251f }, kWhite{ 0.95f, 0.96f, 1.0f };
constexpr Colour kDim{ 0.45f, 0.48f, 0.62f }, kRed{ 0.95f, 0.22f, 0.16f }, kGreen{ 0.35f, 0.88f, 0.42f }, kLine{ 0.45f, 0.49f, 0.70f };
constexpr float kW = 640.0f, kH = 480.0f, kMargin = 14.0f;
constexpr float kSmall = 7.0f, kBody = 8.2f, kHead = 10.0f, kTitle = 14.0f;   // a capital's height
constexpr float kLeading = 1.75f;                 // of it, from a line to the next
constexpr float kFootY = 440.0f, kFootH = 26.0f;

struct Box
{
    float x, y, w, h;
    bool holds(float px, float py) const { return px >= x && px < x + w && py >= y && py < y + h; }
};
enum class Align { Left, Centre, Right };

enum class Screen { Start, Hub, Detail, Shop, Garage, Page, Look, Results, Again };

struct Hot
{
    Box box;
    std::function<void()> act;
    std::string help;
};

struct Look
{
    bool on = false;
    float gaze = 0.0f, speed = 0.0f, exposure = 0.0f, time = 0.0f;
    Uint64 last = 0;
};

bool s_open = false;
Screen s_screen = Screen::Hub;
x86::reg32 s_action = 0;
int s_chapter = 1;
std::string s_event, s_car;
int s_focus = -1;
std::vector<Hot> s_hots;
float s_mouseX = -1.0f, s_mouseY = -1.0f;
std::atomic<int> s_wheel{ 0 };
std::string s_message;
Uint64 s_messageUntil = 0;
Look s_look;
int s_preview = -1;                               // the upgrade under the pointer in the garage
bool s_fresh = false;                             // a screen just opened: its first thing that is on is chosen
std::string s_selling;                            // the car a first press on Sell was for
int s_drag = -1;                                  // the gear slider held: 0 the final drive, 1 on a gear

struct Shown                                      // the results
{
    const Event* event = nullptr;
    Outcome outcome;
    Reward reward;
    bool left = false;
};
Shown s_shown;

/* The car screens (Shop, Garage) are the game's own car screen (car1) with the
 * career's words on it: its turning car shows the one looked at. */
constexpr x86::reg32 kPlayersCar = 0x6fd2bc;      // the place of the car it turns; the player's own, put back after
constexpr x86::reg32 kModelX = 0x5c, kModelY = 0x60, kModelZ = 0x64;   // of its 3D item: floats, across, up and away
constexpr float kShopX = 0.0f, kShopY = 1.05f, kShopZ = 7.0f, kGarageX = -5.9f, kGarageY = 0.6f, kGarageZ = 10.5f;
constexpr float kSwipeSeconds = 0.28f, kSwipeFrom = 5.0f;   // a car comes in from this far to the side
constexpr float kSwipeLeast = 45.0f;              // units the mouse is drawn across for the next car
int s_shopAt = 0;                                 // the car looked at in the shop
Uint64 s_swipeAt = 0;
float s_swipeWay = 0.0f;                          // 1: the next came, from the right
float s_pressX = -1.0f;                           // where a press on the car began; -1 none
int s_keptPlace = -1;                             // the player's own car, while another is shown

bool onCarScreen()
{
    return s_open && (s_screen == Screen::Shop || s_screen == Screen::Garage);
}

std::uint32_t s_sound = ~0u;                      // to play once the guest is at hand

/* ---------------------------------------------------------------------------
 * Drawing
 * ------------------------------------------------------------------------- */

struct Pen
{
    std::shared_ptr<Overlay> o;
    bool picture = false;                         // the art's icon is the page's picture, not the garage's
    std::shared_ptr<OverlayArt> art;
    float pixels = 1.0f;                          // of the window a unit
};
Pen s_pen;

struct Fonts
{
    std::shared_ptr<OverlayArt> plain;
    std::vector<HudFont> sizes;                   // the same letters, small to large
    bool read = false;
};

/* assets/career/font.png and font.txt (tools/make_career_font.py). */
bool readFonts(Fonts& out)
{
    const char* base = SDL_GetBasePath();
    const std::string folder = std::string(base ? base : "") + "assets/career/";
    std::size_t size = 0;
    char* text = static_cast<char*>(SDL_LoadFile((folder + "font.txt").c_str(), &size));
    SDL_Surface* loaded = SDL_LoadPNG((folder + "font.png").c_str());
    SDL_Surface* rgba = loaded ? SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32) : nullptr;
    SDL_DestroySurface(loaded);
    if (text && rgba)
    {
        std::string all(text, size), line;
        for (std::size_t at = 0; at < all.size(); at += line.size() + 1)
        {
            line = all.substr(at, all.find('\n', at) - at);
            int code;
            HudFont font;
            HudGlyph g;
            if (SDL_sscanf(line.c_str(), "font %f %f", &font.capTexels, &font.capTop) == 2)
                out.sizes.push_back(font);
            else if (SDL_sscanf(line.c_str(), "glyph %d %d %d %d %d %d %d %d", &code, &g.x, &g.y, &g.w, &g.h, &g.advance,
                                &g.left, &g.top) == 8
                     && code >= 0 && code < 256 && !out.sizes.empty())
            {
                g.known = true;
                out.sizes.back().glyphs[code] = g;
            }
        }
        OverlayArt& art = *out.plain;
        art.fontW = rgba->w;
        art.fontH = rgba->h;
        art.font.resize(std::size_t(rgba->w) * std::size_t(rgba->h) * 4);
        for (int y = 0; y < rgba->h; ++y)
        {
            const auto* from = static_cast<const std::uint8_t*>(rgba->pixels) + std::size_t(y) * std::size_t(rgba->pitch);
            auto* to = &art.font[std::size_t(y) * std::size_t(rgba->w) * 4];
            for (int x = 0; x < rgba->w; ++x, from += 4, to += 4)
                to[0] = to[1] = to[2] = to[3] = from[3];   // white, premultiplied
        }
    }
    SDL_DestroySurface(rgba);
    SDL_free(text);
    return !out.sizes.empty() && out.plain->fontW > 0;
}

Fonts& fonts()
{
    static Fonts s_fonts;
    static bool s_tried = false;
    if (!s_tried)
    {
        s_tried = true;
        s_fonts.plain = std::make_shared<OverlayArt>();
        s_fonts.read = readFonts(s_fonts);
        if (!s_fonts.read)
            SDL_Log("[CAREER] assets/career/font.png and font.txt could not be read: no career screens");
    }
    return s_fonts;
}

/* The size made nearest over what `cap` is on the window. */
const HudFont& fontFor(float cap)
{
    const std::vector<HudFont>& sizes = fonts().sizes;
    for (const HudFont& font : sizes)
        if (font.capTexels >= cap * s_pen.pixels * 0.93f)
            return font;
    return sizes.back();
}

}  // namespace

/* The first of `paths` that is there into `out`'s icon, premultiplied. */
bool readIcon(const std::vector<std::string>& paths, OverlayArt& out)
{
    SDL_Surface* loaded = nullptr;
    for (const std::string& path : paths)
        if (!loaded)
            loaded = SDL_LoadPNG(path.c_str());
    SDL_Surface* rgba = loaded ? SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32) : nullptr;
    SDL_DestroySurface(loaded);
    if (!rgba)
        return false;
    out.iconW = rgba->w;
    out.iconH = rgba->h;
    out.icon.resize(std::size_t(rgba->w) * std::size_t(rgba->h) * 4);
    for (int y = 0; y < rgba->h; ++y)
    {
        const auto* from = static_cast<const std::uint8_t*>(rgba->pixels) + std::size_t(y) * std::size_t(rgba->pitch);
        auto* to = &out.icon[std::size_t(y) * std::size_t(rgba->w) * 4];
        for (int x = 0; x < rgba->w; ++x, from += 4, to += 4)
        {
            for (int c = 0; c < 3; ++c)
                to[c] = std::uint8_t((unsigned(from[c]) * from[3] + 127u) / 255u);
            to[3] = from[3];
        }
    }
    SDL_DestroySurface(rgba);
    return true;
}

bool readShieldIcon(OverlayArt& out)
{
    const char* base = SDL_GetBasePath();
    return readIcon({ std::string(base ? base : "") + "assets/career/emp_shield.png", "assets/career/emp_shield.png" }, out);
}

namespace
{

/* A page's picture with the font beside it, as one layer's textures; null while the file is not there. */
std::shared_ptr<OverlayArt> pageArt(const std::string& file)
{
    static std::map<std::string, std::shared_ptr<OverlayArt>> s_known;
    const auto known = s_known.find(file);
    if (known != s_known.end())
        return known->second;
    if (s_known.size() > 3)
        s_known.clear();                          // a few at a time: each is some megabytes
    std::shared_ptr<OverlayArt>& slot = s_known[file];
    const char* base = SDL_GetBasePath();
    auto made = std::make_shared<OverlayArt>(*fonts().plain);
    if (!readIcon({ std::string(base ? base : "") + "assets/career/art/" + file, "assets/career/art/" + file }, *made))
        return slot;
    slot = std::move(made);
    return slot;
}

/* The font with the garage's two icons beside it, the EMP shield's and the
 * HUD's own nitro bottle: every screen's but a page's. */
Box s_shieldAt{}, s_bottleAt{};                   // where in it each is, shares of it; no width: not read
std::shared_ptr<OverlayArt> garageArt()
{
    static std::shared_ptr<OverlayArt> s_art;
    if (s_art)
        return s_art;
    s_art = std::make_shared<OverlayArt>(*fonts().plain);
    OverlayArt shield;
    std::vector<std::uint8_t> bottle;
    int bottleW = 0, bottleH = 0;
    if (!readShieldIcon(shield))
        SDL_Log("[CAREER] assets/career/emp_shield.png could not be read");
    nitroBottleIcon(bottle, bottleW, bottleH);
    constexpr int kApart = 8;
    const int w = shield.iconW + kApart + bottleW + kApart, h = std::max({ shield.iconH, bottleH, 1 });
    s_art->iconW = w;
    s_art->iconH = h;
    s_art->icon.assign(std::size_t(w) * std::size_t(h) * 4, 0);
    auto put = [&](const std::vector<std::uint8_t>& from, int fw, int fh, int x) {
        for (int y = 0; y < fh; ++y)
            std::copy_n(from.begin() + std::ptrdiff_t(y) * fw * 4, fw * 4, s_art->icon.begin() + (std::ptrdiff_t(y) * w + x) * 4);
        return Box{ float(x) / float(w), 0.0f, float(fw) / float(w), float(fh) / float(h) };
    };
    s_shieldAt = put(shield.icon, shield.iconW, shield.iconH, 0);
    s_bottleAt = put(bottle, bottleW, bottleH, shield.iconW + kApart);
    return s_art;
}

void picture(const Box& b, const Box& at)
{
    if (at.w > 0.0f)
        s_pen.o->quads.push_back({ b.x, b.y, b.x + b.w, b.y + b.h, at.x, at.y, at.x + at.w, at.y + at.h, 1, 1, 1, 1, OverlayQuad::Icon });
}

void fill(const Box& b, const Colour& c, float alpha = 1.0f)
{
    s_pen.o->quads.push_back({ b.x, b.y, b.x + b.w, b.y + b.h, 0, 0, 0, 0, c.r, c.g, c.b, alpha, OverlayQuad::Flat });
}

void frame(const Box& b, const Colour& c, float alpha = 1.0f, float wide = 1.0f)
{
    fill({ b.x, b.y, b.w, wide }, c, alpha);
    fill({ b.x, b.y + b.h - wide, b.w, wide }, c, alpha);
    fill({ b.x, b.y + wide, wide, b.h - 2 * wide }, c, alpha);
    fill({ b.x + b.w - wide, b.y + wide, wide, b.h - 2 * wide }, c, alpha);
}

float widthOf(const std::string& text, float cap)
{
    const HudFont& font = fontFor(cap);
    return hudTextAdvance(font, text.c_str()) * cap / font.capTexels;
}

/* `y` is the top of its capitals; both put on a pixel of the window's. */
void write(const std::string& text, float x, float y, float cap, const Colour& c, Align align = Align::Left, float alpha = 1.0f)
{
    const HudFont& font = fontFor(cap);
    const float scale = cap / font.capTexels, w = align == Align::Left ? 0.0f : widthOf(text, cap);
    const float rgb[3] = { c.r, c.g, c.b };
    const float left = x - (align == Align::Centre ? w * 0.5f : w);
    addHudText(s_pen.o->quads, *s_pen.art, font, std::round(left * s_pen.pixels) / s_pen.pixels,
               std::round((y - font.capTop * scale) * s_pen.pixels) / s_pen.pixels, scale, text.c_str(), rgb, alpha);
}

/* As much of it as fits. */
std::string fitted(std::string text, float cap, float width)
{
    if (widthOf(text, cap) <= width)
        return text;
    while (text.size() > 1 && widthOf(text + "...", cap) > width)
        text.pop_back();
    return text + "...";
}

/* Broken into lines at the spaces; the y after the last. */
float writeLines(const std::string& text, float x, float y, float width, float cap, const Colour& c)
{
    std::string line, word;
    auto put = [&] {
        write(line, x, y, cap, c);
        y += cap * kLeading;
        line.clear();
    };
    for (std::size_t k = 0; k <= text.size(); ++k)
    {
        if (k < text.size() && text[k] != ' ')
        {
            word += text[k];
            continue;
        }
        if (!line.empty() && widthOf(line + " " + word, cap) > width)
            put();
        line += (line.empty() ? "" : " ") + word;
        word.clear();
    }
    if (!line.empty())
        put();
    return y;
}

void segment(float x0, float y0, float x1, float y1, float wide, const Colour& c, float alpha)
{
    const float dx = x1 - x0, dy = y1 - y0, length = std::sqrt(dx * dx + dy * dy);
    if (length < 1e-3f)
        return;
    const float nx = -dy / length * wide * 0.5f, ny = dx / length * wide * 0.5f;
    const float ex = dx / length * wide * 0.25f, ey = dy / length * wide * 0.25f;   // over the next one's joint
    const float p[4][2] = { { x0 + nx - ex, y0 + ny - ey }, { x1 + nx + ex, y1 + ny + ey }, { x1 - nx + ex, y1 - ny + ey }, { x0 - nx - ex, y0 - ny - ey } };
    const float u[4] = { 1.0f, 1.0f, -1.0f, -1.0f };
    for (int k : { 0, 1, 2, 0, 2, 3 })
        s_pen.o->vertices.push_back({ p[k][0], p[k][1], u[k], 0.0f, c.r, c.g, c.b, alpha, OverlayQuad::Flat });
}

void dot(float x, float y, float r, const Colour& c)
{
    constexpr int kSides = 12;
    for (int k = 0; k < kSides; ++k)
    {
        const float a = 2.0f * SDL_PI_F * float(k) / kSides, b = 2.0f * SDL_PI_F * float(k + 1) / kSides;
        s_pen.o->vertices.push_back({ x, y, 0, 0, c.r, c.g, c.b, 1.0f, OverlayQuad::Flat });
        s_pen.o->vertices.push_back({ x + std::cos(a) * r, y + std::sin(a) * r, 0, 0, c.r, c.g, c.b, 1.0f, OverlayQuad::Flat });
        s_pen.o->vertices.push_back({ x + std::cos(b) * r, y + std::sin(b) * r, 0, 0, c.r, c.g, c.b, 1.0f, OverlayQuad::Flat });
    }
}

/* The event's road in a box: the whole track, the part raced over it, where it starts and ends. */
void drawMap(const Event& e, const Box& box, bool bright)
{
    const Track* track = theCareer()->data().track(e.track);
    const RoadMap& map = roadMap(*track);
    if (map.points.size() < 8)
        return;
    float lo[2] = { 1e9f, 1e9f }, hi[2] = { -1e9f, -1e9f };
    for (const auto& p : map.points)
    {
        lo[0] = std::min(lo[0], p.first); hi[0] = std::max(hi[0], p.first);
        lo[1] = std::min(lo[1], p.second); hi[1] = std::max(hi[1], p.second);
    }
    // The longer side of the road along the box's longer one.
    const bool turned = (hi[0] - lo[0] < hi[1] - lo[1]) == (box.w > box.h);
    const float spanX = turned ? hi[1] - lo[1] : hi[0] - lo[0], spanY = turned ? hi[0] - lo[0] : hi[1] - lo[1];
    const float scale = std::min(box.w / std::max(spanX, 1.0f), box.h / std::max(spanY, 1.0f));
    auto place = [&](float x, float z, float& px, float& py) {
        const float u = x - (lo[0] + hi[0]) * 0.5f, v = z - (lo[1] + hi[1]) * 0.5f;
        px = box.x + box.w * 0.5f + (turned ? v : u) * scale * (e.mirror ? -1.0f : 1.0f);
        py = box.y + box.h * 0.5f + (turned ? u : -v) * scale;
    };
    const std::size_t n = map.points.size(), step = std::max<std::size_t>(1, n / 150);
    auto lineAt = [&](std::size_t k, float wide, const Colour& c, float alpha) {
        float x0, y0, x1, y1;
        place(map.points[k % n].first, map.points[k % n].second, x0, y0);
        const std::size_t next = std::min(k + step, n) % n;
        place(map.points[next].first, map.points[next].second, x1, y1);
        segment(x0, y0, x1, y1, wide, c, alpha);
    };
    for (std::size_t k = 0; k < n; k += step)
        lineAt(k, 2.6f, kLine, bright ? 0.8f : 0.5f);
    const float way = e.backward ? -1.0f : 1.0f;
    auto at = [&](float metres, float& px, float& py) {
        metres = std::fmod(std::fmod(metres, map.length) + map.length, map.length);
        const std::size_t k = std::size_t(std::upper_bound(map.at.begin(), map.at.end(), metres) - map.at.begin()) - 1;
        place(map.points[k].first, map.points[k].second, px, py);
    };
    const float length = e.laps > 0 ? map.length : e.length;
    const int parts = std::clamp(int(length / 45.0f), 6, 220);
    for (int k = 0; k < parts; ++k)
    {
        float x0, y0, x1, y1;
        at(e.start + way * length * float(k) / float(parts), x0, y0);
        at(e.start + way * length * float(k + 1) / float(parts), x1, y1);
        segment(x0, y0, x1, y1, bright ? 3.4f : 2.8f, kYellow, bright ? 1.0f : 0.85f);
    }
    float x, y;
    at(e.start, x, y);
    dot(x, y, 3.4f, kGreen);
    if (e.laps == 0)
    {
        at(e.start + way * e.length, x, y);
        dot(x, y, 3.4f, kRed);
    }
}

/* ---------------------------------------------------------------------------
 * What can be chosen
 * ------------------------------------------------------------------------- */

bool hot(const Box& box, std::function<void()> act, const std::string& help = "")
{
    s_hots.push_back({ box, std::move(act), help });
    return s_focus == int(s_hots.size()) - 1;
}

void button(const Box& b, const std::string& text, std::function<void()> act, bool on = true, const std::string& help = "")
{
    // One that is off keeps its number with nothing to do: what is chosen stays where it is when a button goes off.
    const bool here = hot(b, on ? std::move(act) : std::function<void()>(), on ? help : std::string()), lit = on && here;
    fill(b, lit ? kNavyLit : kNavy, on ? 1.0f : 0.6f);
    frame(b, here ? kYellow : kLine, lit ? 0.9f : here ? 0.45f : on ? 0.9f : 0.35f);
    write(fitted(text, kBody, b.w - 8.0f), b.x + b.w * 0.5f, b.y + (b.h - kBody) * 0.5f, kBody, !on ? kDim : lit ? kYellow : kBlue, Align::Centre);
}

void say(const std::string& text)
{
    s_message = text;
    s_messageUntil = SDL_GetTicks() + 3500;
}

void go(Screen screen)
{
    s_screen = screen;
    s_focus = 0;
    s_drag = s_preview = -1;
    s_fresh = true;
    s_selling.clear();
}

/* The next page of the story when one is due, else `otherwise`. */
void onward(Screen otherwise)
{
    Career& c = *theCareer();
    if (c.nextSlide())
        go(Screen::Page);
    else if (otherwise == Screen::Hub && c.save.cars.empty())
        go(Screen::Shop);
    else
        go(otherwise);
}

void startRace(const Event& e);

/* ---------------------------------------------------------------------------
 * Parts of the screens
 * ------------------------------------------------------------------------- */

void header(const std::string& title, const std::string& under)
{
    const Career& c = *theCareer();
    fill({ 0, 0, kW, 54 }, kNavy);
    fill({ 0, 54, kW, 1 }, kLine, 0.7f);
    write(fitted(title, kTitle, 350.0f), kMargin, 12, kTitle, kYellow);
    write(under, kMargin, 34, kBody, kBlue);
    write(money(c.save.cash), kW - kMargin, 11, kTitle, kWhite, Align::Right);
    const Car* car = c.data().car(c.save.current);
    write(car ? car->name + "  " + car->sub : "No car", kW - kMargin, 34, kBody, kBlue, Align::Right);
    // The suspicion bar, once there is any.
    if (c.save.suspicion > 0.5f)
    {
        const float w = 90.0f, x = kW - kMargin - w - 150.0f;
        write("Suspicion", x + w * 0.5f, 13, kSmall, kDim, Align::Centre);
        fill({ x, 26, w, 5 }, kInk);
        fill({ x, 26, w * c.save.suspicion / rule::kExposedAt, 5 }, kRed);
        frame({ x - 1, 25, w + 2, 7 }, kLine, 0.5f);
    }
}

void footer(const std::string& hint)
{
    std::string text = hint;
    if (SDL_GetTicks() < s_messageUntil)
        text = s_message;
    else if (s_focus >= 0 && s_focus < int(s_hots.size()) && !s_hots[std::size_t(s_focus)].help.empty())
        text = s_hots[std::size_t(s_focus)].help;
    if (onCarScreen())
        fill({ 0, kFootY - 18, kW, kH - kFootY + 18 }, kInk, 0.72f);
    write(fitted(text, kSmall, kW - 2 * kMargin), kMargin, kFootY - 13, kSmall, SDL_GetTicks() < s_messageUntil ? kYellow : kDim);
}

void bar(float x, float y, float w, float value, float next, const Colour& c)
{
    fill({ x, y, w, 5 }, kInk);
    if (next > value)
        fill({ x, y, w * std::clamp(next, 0.0f, 1.0f), 5 }, kGreen);
    fill({ x, y, w * std::clamp(value, 0.0f, 1.0f), 5 }, c);
}

const char* typeName(Kind kind)
{
    switch (kind)
    {
    case Kind::Circuit: return "Circuit";
    case Kind::Sprint: return "Sprint";
    case Kind::Checkpoint: return "Checkpoint";
    case Kind::LastCar: return "Last car out";
    case Kind::Drag: return "Drag";
    case Kind::Pursuit: return "Hot Pursuit";
    case Kind::Cop: return "Police duty";
    case Kind::Line: case Kind::Band: case Kind::Look: case Kind::Wreck: return "Test";
    case Kind::Duel: return "Boss, 1 v 1";
    default: return "Escape";
    }
}

std::string distance(const Event& e)
{
    if (e.kind == Kind::Look)
        return "The yard";
    char text[32];
    if (e.laps > 0)
        SDL_snprintf(text, sizeof text, "%d lap%s, %.1f km", e.laps, e.laps == 1 ? "" : "s", double(e.length / 1000.0f));
    else if (e.length < 1000.0f)
        SDL_snprintf(text, sizeof text, "%d m", int(e.length));
    else
        SDL_snprintf(text, sizeof text, "%.1f km", double(e.length / 1000.0f));
    return text;
}

std::string timeText(float s)
{
    char text[16];
    SDL_snprintf(text, sizeof text, "%d:%02d", int(s) / 60, int(s) % 60);
    return text;
}

std::string ruleOf(const Event& e)
{
    switch (e.kind)
    {
    case Kind::Circuit: return "Finish in the first three.";
    case Kind::Sprint: return e.id == "recovery" ? "Win to get your car back from the yard, with all its upgrades."
                                                 : "From the green point to the red one. Finish in the first three.";
    case Kind::Checkpoint: return "Reach each gate before the clock stops. Each gate adds time. " + timeText(e.limit) + " in total.";
    case Kind::LastCar: return "At each gate, the last car leaves the race. Stay in until three are left; win for the full prize.";
    case Kind::Drag: return "One against one, with manual gears. Shift when the needle is green. Steer to change lanes.";
    case Kind::Pursuit: return e.opponents > 1 ? "Finish in the first three, and do not get arrested."
                                               : "Finish before your rival, and do not get arrested.";
    case Kind::Cop: return "Drive for Inspector Nolan. Arrest " + std::to_string(e.arrests) + " racers in " + timeText(e.limit) + ".";
    case Kind::Line: return "Danny knows your line. Stay off the red parts of the road, and finish in the first three.";
    case Kind::Band: return "Win, but do not finish a lap close to your old time. The clock turns red there.";
    case Kind::Look: return "Keep your eyes on Grizzly, and off the Diablo. Hold Left against the pull.";
    case Kind::Wreck: return "Wreck " + std::to_string(e.wrecks) + " rivals and win. Your own car takes no damage.";
    case Kind::Duel: return "One against one. Win.";
    default: return "Get across the city in " + timeText(e.limit) + " and do not get arrested.";
    }
}

/* A tile: the title on top, the road under it, what it is and pays below. */
void tile(const Event& e, const Box& b)
{
    Career& c = *theCareer();
    const std::string closed = c.closedBecause(e);
    const bool done = c.done(e.id), story = isStory(e.kind);
    const bool lit = hot(b, [&e] { s_event = e.id; go(Screen::Detail); }, closed);
    fill(b, lit ? kNavyLit : kNavy, closed.empty() ? 1.0f : 0.55f);
    fill({ b.x, b.y, b.w, 20 }, story ? Colour{ 0.30f, 0.07f, 0.10f } : kNavyLit, closed.empty() ? 1.0f : 0.5f);
    write(fitted(e.title, kBody, b.w - (done ? 34.0f : 12.0f)), b.x + 6, b.y + 6.5f, kBody, !closed.empty() ? kDim : lit ? kYellow : kWhite);
    if (done)
        write(c.save.best[e.id] == 1 ? "1st" : c.save.best[e.id] == 2 ? "2nd" : c.save.best[e.id] == 3 ? "3rd" : "Done",
              b.x + b.w - 6, b.y + 6.5f, kSmall, kGreen, Align::Right);
    const Box map{ b.x + 12, b.y + 30, b.w - 24, b.h - 88 };
    if (e.kind == Kind::Look)
        write("?", b.x + b.w * 0.5f, map.y + map.h * 0.5f - 16, 32, kLine, Align::Centre, 0.7f);
    else
        drawMap(e, map, closed.empty());
    float y = b.y + b.h - 50;
    write(typeName(e.kind), b.x + 6, y, kSmall, closed.empty() ? kYellow : kDim);
    write(distance(e), b.x + b.w - 6, y, kSmall, closed.empty() ? kBlue : kDim, Align::Right);
    y += 14;
    write(fitted(e.track + (e.hour >= 19 || e.hour <= 5 ? ", night" : "") + (e.wet ? ", wet" : ""), kSmall, b.w - 12), b.x + 6, y, kSmall, kDim);
    y += 14;
    if (!closed.empty())
        write(fitted(closed, kSmall, b.w - 12), b.x + 6, y, kSmall, kRed);
    else if (e.prizeCar.empty())
        write(e.prize > 0 ? money(e.prize) : "The story", b.x + 6, y, kBody, kWhite);
    else
        write(fitted(c.data().car(e.prizeCar)->name, kSmall, b.w - 12), b.x + 6, y, kSmall, kWhite);
    frame(b, lit ? kYellow : done ? kGreen : kLine, lit ? 1.0f : 0.5f, lit ? 1.5f : 1.0f);
}

/* ---------------------------------------------------------------------------
 * The screens
 * ------------------------------------------------------------------------- */

void drawStart()
{
    fill({ 0, 0, kW, 54 }, kNavy);
    write("Career", kMargin, 12, kTitle, kYellow);
    write("Sunglasses at Night", kMargin, 34, kBody, kBlue);
    float y = 120;
    y = writeLines("They took your car, your name and your place in Night Works. You have " + money(rule::kStartCash)
                       + ", a hat and a pair of sunglasses.", 120, y, 400, kHead, kWhite);
    writeLines("Win races, buy and tune cars, and beat four bosses. The career saves itself after every step.", 120, y + 10, 400, kBody, kBlue);
    button({ 220, 260, 200, 32 }, "Start the career", [] {
        theCareer()->begin();
        keepSave();
        onward(Screen::Hub);
    });
    button({ 220, 300, 200, 26 }, "Back", [] { s_open = false; });
}

void drawAgain()
{
    header("Start again?", "This removes your cars, money and progress.");
    button({ 170, 220, 140, 32 }, "No, go back", [] { go(Screen::Hub); });
    button({ 330, 220, 140, 32 }, "Yes, start again", [] {
        theCareer()->begin();
        keepSave();
        onward(Screen::Hub);
    });
    footer("");
}

void drawHub()
{
    Career& c = *theCareer();
    s_chapter = std::clamp(s_chapter, 1, rule::kChapters);
    const Chapter& chapter = c.data().chapters[std::size_t(s_chapter - 1)];
    const int done = c.completed(s_chapter);
    std::string under = "Complete " + std::to_string(rule::kEventsForTest) + " of 5 events.  Done: " + std::to_string(done);
    if (c.finishedAll())
        under = "The story is complete. Every event stays open.";
    if (s_chapter > c.save.chapter)
        under = "Closed. Beat the boss of chapter " + std::to_string(s_chapter - 1) + " to open it.";
    header("Chapter " + std::to_string(s_chapter) + " of 4: " + chapter.title, under);
    std::vector<const Event*> events = c.chapterEvents(s_chapter);
    if (const Event* test = c.chapterTest(s_chapter))
        events.push_back(test);
    // One tile for the bosses: the round to be raced now.
    const std::vector<const Event*> bosses = c.chapterBosses(s_chapter);
    for (const Event* boss : bosses)
        if (!c.done(boss->id) || boss == bosses.back())
        {
            events.push_back(boss);
            break;
        }
    if (c.open(*c.recoveryEvent()))
        events.push_back(c.recoveryEvent());
    constexpr int kAcross = 4;
    constexpr float kGap = 8.0f, kTop = 64.0f;
    const float w = (kW - 2 * kMargin - (kAcross - 1) * kGap) / kAcross, h = 174.0f;
    const int rows = (int(events.size()) + kAcross - 1) / kAcross;
    for (std::size_t k = 0; k < events.size() && k < std::size_t(kAcross) * 2; ++k)
        tile(*events[k], { kMargin + float(int(k) % kAcross) * (w + kGap), kTop + float(int(k) / kAcross) * (h + 6), w, rows > 1 ? h : h });
    footer("Arrows or mouse: choose.  Enter: open.  Esc: back.");
    const float bw = 96.0f;
    button({ kMargin, kFootY, bw, kFootH }, "Garage", [] { s_car = theCareer()->save.current; go(Screen::Garage); }, !c.save.cars.empty());
    button({ kMargin + (bw + 6), kFootY, bw, kFootH }, "Car shop", [] { go(Screen::Shop); });
    button({ kMargin + 2 * (bw + 6), kFootY, 78, kFootH }, "< Chapter", [] { --s_chapter; s_focus = 0; }, s_chapter > 1);
    button({ kMargin + 2 * (bw + 6) + 84, kFootY, 78, kFootH }, "Chapter >", [] { ++s_chapter; s_focus = 0; }, s_chapter < rule::kChapters);
    button({ kW - kMargin - 2 * bw - 6, kFootY, bw, kFootH }, "Start again", [] { go(Screen::Again); });
    button({ kW - kMargin - bw, kFootY, bw, kFootH }, "Main menu", [] { s_open = false; });
}

void drawDetail()
{
    Career& c = *theCareer();
    const Event* e = c.data().event(s_event);
    if (!e)
    {
        go(Screen::Hub);
        return;
    }
    header(e->title, std::string(typeName(e->kind)) + "  -  " + e->track);
    const Box map{ kMargin, 66, 340, 340 };
    fill(map, kNavy);
    frame(map, kLine, 0.5f);
    if (e->kind == Kind::Look)
        write("?", map.x + map.w * 0.5f, map.y + 130, 80, kLine, Align::Centre, 0.7f);
    else
        drawMap(*e, { map.x + 24, map.y + 24, map.w - 48, map.h - 48 }, true);
    const float x = 372, w = kW - kMargin - x;
    float y = writeLines(ruleOf(*e), x, 70, w, kHead, kWhite) + 8;
    auto row = [&](const std::string& name, const std::string& value, const Colour& colour = kWhite) {
        write(name, x, y, kBody, kBlue);
        write(fitted(value, kBody, w - 80), kW - kMargin, y, kBody, colour, Align::Right);
        y += 17;
    };
    row("Distance", distance(*e));
    char hour[16];
    SDL_snprintf(hour, sizeof hour, "%02d:00%s", e->hour, e->wet ? ", wet" : "");
    if (e->kind != Kind::Look)
        row("Conditions", hour);
    if (e->backward || e->mirror)
        row("Road", std::string(e->backward ? "reverse" : "") + (e->backward && e->mirror ? ", " : "") + (e->mirror ? "mirrored" : ""));
    if (!e->rival.empty())
        row("Rival", c.data().car(e->rival)->name);
    else if (e->opponents > 0 && e->kind != Kind::Look && e->kind != Kind::Cop)
        row("Rivals", std::to_string(e->opponents) + ", class " + e->rivals);
    if (e->police > 0)
        row("Police cars", std::to_string(e->police));
    if (e->kind != Kind::Cop)
        row("Your car", "up to class " + e->sub);
    if (e->prize > 0)
        row("First prize", money(int(float(e->prize) * (c.done(e->id) ? rule::kReplayShare : 1.0f))));
    if (!e->prizeCar.empty() && !c.done(e->id))
        row("You win", c.data().car(e->prizeCar)->name, kYellow);
    if (e->fee > 0)
        row("Entry fee", c.fee(*e) ? money(e->fee) : "free this time");
    const std::string closed = c.closedBecause(*e);
    const Car* car = c.data().car(c.save.current);
    std::string why = closed;
    if (why.empty() && !car && e->kind != Kind::Cop && e->kind != Kind::Look)
        why = "Buy a car first";
    if (why.empty() && car && e->kind != Kind::Look && !c.letsIn(*e, *car))
        why = car->folder == e->rival ? "Your rival drives this car. Take another." : "Your car is above class " + e->sub;
    if (!why.empty())
        write(why, x, 372, kBody, kRed);
    button({ x, kFootY - 4, w, 34 }, e->kind == Kind::Look ? "Go in" : "Race", [e] { startRace(*e); }, why.empty());
    if (why.empty() || closed.empty())
        button({ x, 384, w, 24 }, "Change car", [] { s_car = theCareer()->save.current; go(Screen::Garage); }, !c.save.cars.empty());
    button({ kMargin, kFootY, 96, kFootH }, "Back", [] { go(Screen::Hub); });
    footer(isStory(e->kind) && e->kind != Kind::Look ? "If you leave this race, you lose it." : "");
}

/* Which car a car screen turns: known before the screen is there, so that it opens with it. */
std::string carToShow()
{
    if (s_screen == Screen::Garage)
        return theCareer()->owns(s_car) ? s_car : theCareer()->save.current;
    const std::vector<const Car*> cars = theCareer()->shop();
    return cars.empty() ? std::string() : cars[std::size_t(std::clamp(s_shopAt, 0, int(cars.size()) - 1))]->folder;
}

void swipe(int way)
{
    s_swipeWay = float(way);
    s_swipeAt = SDL_GetTicks();
    s_selling.clear();
    s_sound = kSoundMove;
}

/* The next car or the one before, round the end. */
void turnShop(int way)
{
    const int count = int(theCareer()->shop().size());
    if (count < 2)
        return;
    s_shopAt = ((s_shopAt + way) % count + count) % count;
    swipe(way);
}

std::vector<const Car*> ownCars()
{
    std::vector<const Car*> mine;
    for (const auto& one : theCareer()->save.cars)
        if (const Car* m = theCareer()->data().car(one.first))
            mine.push_back(m);
    std::stable_sort(mine.begin(), mine.end(), [](const Car* a, const Car* b) { return a->price > b->price; });
    return mine;
}

/* The EMP shield's key as the player knows it: its letter, or where to look. */
std::string empShieldKeyName()
{
    const char letter = char(empShieldKey() >> 24);
    return letter > ' ' && letter < 127 ? std::string(1, char(SDL_toupper(letter))) : "the EMP shield key";
}

void turnGarage(int way)
{
    const std::vector<const Car*> mine = ownCars();
    const int count = int(mine.size());
    if (count < 2)
        return;
    int at = 0;
    for (int k = 0; k < count; ++k)
        if (mine[std::size_t(k)]->folder == s_car)
            at = k;
    s_car = mine[std::size_t(((at + way) % count + count) % count)]->folder;
    swipe(way);
}

/* An arrow to a side of the car: the same as Left and Right. */
void sideArrow(const Box& b, int way, void (*turn)(int))
{
    const bool lit = hot(b, [way, turn] { turn(way); });
    fill(b, kInk, lit ? 0.75f : 0.45f);
    const float x = b.x + b.w * 0.5f, y = b.y + b.h * 0.5f, r = std::min(b.w, b.h) * 0.24f * float(way);
    segment(x - r * 0.5f, y - std::fabs(r) * 1.2f, x + r * 0.6f, y, 2.6f, lit ? kYellow : kBlue, 1.0f);
    segment(x + r * 0.6f, y, x - r * 0.5f, y + std::fabs(r) * 1.2f, 2.6f, lit ? kYellow : kBlue, 1.0f);
}

constexpr int kTopSpeedField = 14;                // carp.txt: m/s

/* Its top speed, km/h, from its own file; 0 when that cannot be read. */
int topSpeed(const std::string& folder)
{
    const std::vector<double> field = carpField(stockCarp(folder), kTopSpeedField);
    return field.empty() ? 0 : int(std::lround(field[0] * 3.6));
}

/* A car a screen, turning, as in the game's own car screen; Left and Right,
 * the arrows, the wheel or a pull of the mouse for the next. */
void drawShop()
{
    Career& c = *theCareer();
    const std::vector<const Car*> cars = c.shop();
    if (cars.empty())
        return;
    s_shopAt = std::clamp(s_shopAt, 0, int(cars.size()) - 1);
    const Car& car = *cars[std::size_t(s_shopAt)];
    header("Car shop", c.save.cars.empty() ? "Choose your first car." : "New classes open as you complete events and beat bosses.");
    const bool owned = c.owns(car.folder), can = c.save.cash >= car.price;
    // The first thing to choose is the car itself: Enter buys it.
    const Box panel{ 70, 302, 500, 114 };
    fill(panel, kNavy, 0.88f);
    fill({ panel.x, panel.y, panel.w, 1 }, kLine, 0.7f);
    write(fitted(car.name, kTitle, 320), panel.x + 14, panel.y + 12, kTitle, kWhite);
    write("Class " + car.sub, panel.x + 14, panel.y + 34, kHead, kYellow);
    write(std::to_string(s_shopAt + 1) + " of " + std::to_string(cars.size()), kW * 0.5f, 62, kBody, kBlue, Align::Centre);
    static const char* const kNames[3] = { "Acceleration", "Top speed", "Handling" };
    char values[3][24] = {};
    SDL_snprintf(values[0], sizeof values[0], "400 m: %.1f s", double(car.drag));
    if (const int top = topSpeed(car.folder))
        SDL_snprintf(values[1], sizeof values[1], "%d km/h", top);
    const auto it = c.save.cars.find(car.folder);
    for (int k = 0; k < 3; ++k)
    {
        const float y = panel.y + 56 + float(k) * 18;
        write(kNames[k], panel.x + 14, y, kBody, kBlue);
        bar(panel.x + 100, y + 1, 150, owned ? tunedStat(car, it->second.tuning, k) : car.stat[k], 0, kBlue);
        write(values[k], panel.x + 260, y, kBody, kWhite);
    }
    write(owned ? "In your garage" : money(car.price), panel.x + panel.w - 14, panel.y + 12, kTitle, owned ? kGreen : can ? kYellow : kRed, Align::Right);
    button({ panel.x + panel.w - 134, panel.y + 74, 120, 28 }, owned ? "To the garage" : can ? "Buy" : "Not enough money", [&car] {
        Career& mine = *theCareer();
        if (mine.owns(car.folder))
        {
            s_car = car.folder;
            go(Screen::Garage);
        }
        else if (mine.buy(car.folder))
        {
            keepSave();
            say("You bought the " + car.name + ".");
        }
        else
            say("You need " + money(car.price - mine.save.cash) + " more.");
    });
    sideArrow({ 14, 170, 40, 70 }, -1, turnShop);
    sideArrow({ kW - 54, 170, 40, 70 }, 1, turnShop);
    footer("Left and Right: other cars.  Enter: buy.  Esc: back.");
    button({ kMargin, kFootY, 96, kFootH }, "Back", [] { go(Screen::Hub); }, !c.save.cars.empty() || c.save.started);
}

/* The gears as lines: how fast each one goes at the redline. */
void drawGears(const Box& b, const std::string& folder, const Tuning& tuning)
{
    const std::string stock = stockCarp(folder);
    const std::vector<double> now = gearSpeeds(tunedCarp(stock, tuning)), before = gearSpeeds(stock);
    const std::vector<double> top = carpField(tunedCarp(stock, tuning), kTopSpeedField);
    const double limit = top.empty() ? 1e3 : top[0];
    fill(b, kInk);
    const float most = 110.0f;                    // m/s across the chart
    auto lines = [&](const std::vector<double>& speeds, const Colour& c, float alpha, float wide) {
        float from = 0.0f;
        for (double speed : speeds)
        {
            const float to = std::min(float(speed), most);
            const float low = from / std::max(to, 0.1f);          // the revs it drops to at the shift
            segment(b.x + b.w * from / most, b.y + b.h * (1.0f - low), b.x + b.w * to / most, b.y + 2, wide, c, alpha);
            from = to;
        }
    };
    lines(before, kDim, 0.6f, 1.2f);
    lines(now, kYellow, 1.0f, 1.8f);
    frame(b, kLine, 0.4f);
    char text[32];
    SDL_snprintf(text, sizeof text, "%d km/h", int(std::lround(std::min(now.empty() ? 0.0 : now.back(), limit) * 3.6)));
    write(text, b.x + b.w - 4, b.y + b.h - 11, kSmall, kYellow, Align::Right);
}

void drawGarage()
{
    Career& c = *theCareer();
    if (!c.owns(s_car))
        s_car = c.owns(c.save.current) ? c.save.current : c.save.cars.empty() ? "" : c.save.cars.begin()->first;
    const Car* car = c.data().car(s_car);
    if (!car)
    {
        go(Screen::Shop);
        return;
    }
    Owned& owned = c.save.cars[s_car];
    header("Garage", "Upgrades stay with the car.");
    // The car itself, down the left; its arrows for the others.
    constexpr float kListW = 190.0f, kTop = 64.0f;
    const std::vector<const Car*> mine = ownCars();
    const int place = int(std::find(mine.begin(), mine.end(), car) - mine.begin());
    write(std::to_string(place + 1) + " of " + std::to_string(mine.size()), kMargin + kListW * 0.5f, kTop + 6, kBody, kBlue, Align::Centre);
    fill({ kMargin, 372, kListW, 44 }, kNavy, 0.88f);
    write(fitted(car->name, kBody, kListW - 12), kMargin + kListW * 0.5f, 380, kBody, kWhite, Align::Centre);
    write(owned.impounded ? "In Grizzly's yard" : s_car == c.save.current ? "Your car now" : "", kMargin + kListW * 0.5f, 398, kSmall,
          owned.impounded ? kRed : kGreen, Align::Centre);
    // The panel: everything about the one chosen.
    const float x = kMargin + kListW + 12, w = kW - kMargin - x;
    fill({ x, kTop, w, 352 }, kNavy, 0.94f);
    write(fitted(car->name, kHead, w - 60), x + 10, kTop + 9, kHead, kYellow);
    write("Class " + car->sub, x + w - 10, kTop + 9, kBody, kYellow, Align::Right);
    static const char* const kParts[3] = { "Acceleration", "Top speed", "Handling" };
    static const char* const kDoes[3] = { "More torque and power at all engine speeds.",
                                          "More power at high engine speed, a higher speed limit and a longer last gear.",
                                          "More grip, stronger brakes and quicker steering." };
    s_preview = -1;
    for (int k = 0; k < 3; ++k)
    {
        const float y = kTop + 32 + float(k) * 30;
        const int level = owned.tuning.level[std::size_t(k)], price = c.upgradePrice(s_car, k);
        const Box buy{ x + w - 128, y - 4, 118, 24 };
        const bool can = price > 0 && price <= c.save.cash && !owned.impounded;
        button(buy, price > 0 ? "Level " + std::to_string(level + 1) + "  " + money(price) : "Complete",
               [k] { if (theCareer()->upgrade(s_car, k)) { keepSave(); s_sound = kSoundEnter; } }, can, kDoes[k]);
        if (can && s_focus == int(s_hots.size()) - 1)
            s_preview = k;
        write(kParts[k], x + 10, y, kBody, kWhite);
        for (int p = 0; p < rule::kLevels; ++p)
        {
            const Box pip{ x + 100 + float(p) * 11, y, 8, 7 };
            fill(pip, p < level ? kYellow : kInk);
            frame(pip, kLine, 0.5f);
        }
        Tuning next = owned.tuning;
        if (s_preview == k)
            ++next.level[std::size_t(k)];
        bar(x + 10, y + 13, w - 150, tunedStat(*car, owned.tuning, k), s_preview == k ? tunedStat(*car, next, k) : 0.0f, kBlue);
    }
    // The gearbox.
    const float gy = kTop + 123;
    fill({ x + 10, gy - 8, w - 20, 1 }, kLine, 0.4f);
    write("Gearbox", x + 10, gy, kBody, kWhite);
    if (!owned.tuning.gearbox)
    {
        const int price = c.gearboxPrice(s_car);
        button({ x + w - 128, gy - 5, 118, 24 }, "Adjustable  " + money(price),
               [] { if (theCareer()->buyGearbox(s_car)) { keepSave(); s_sound = kSoundEnter; } },
               price <= c.save.cash && !owned.impounded, "Buy it once, then change the gears whenever you want.");
        writeLines("Buy an adjustable gearbox to choose between quick acceleration and top speed, or to set each gear.",
                   x + 10, gy + 26, w - 150, kSmall, kDim);
    }
    else
    {
        button({ x + w - 78, gy - 5, 68, 20 }, "Reset", [] {
            Tuning& t = theCareer()->save.cars[s_car].tuning;
            t.final = 0;
            t.gear = {};
            keepSave();
        }, true, "Back to the car's own gears.");
    }
    drawGears({ x + 10, gy + 62, 150, 84 }, s_car, owned.tuning);
    if (owned.tuning.gearbox)
    {
        /* A slider: chosen, Left and Right move it; the mouse sets it where it is pressed. */
        auto slider = [&](int which, const Box& b, int value, const std::string& name) {
            const bool lit = hot({ b.x - 4, b.y - 6, b.w + 8, b.h + 12 }, [which, b] {
                Tuning& t = theCareer()->save.cars[s_car].tuning;
                const int to = std::clamp(int(std::lround((s_mouseX - b.x) / b.w * float(2 * kGearSteps))) - kGearSteps, -kGearSteps, kGearSteps);
                (which == 0 ? t.final : t.gear[std::size_t(which - 1)]) = to;
                keepSave();
            }, which == 0 ? "Left: acceleration.  Right: top speed." : "Left: shorter.  Right: longer.");
            if (lit)
                s_drag = which;
            fill(b, kInk);
            const float mid = b.x + b.w * 0.5f, at = mid + b.w * 0.5f * float(value) / float(kGearSteps);
            fill({ std::min(mid, at), b.y, std::fabs(at - mid), b.h }, kBlue);
            fill({ at - 2, b.y - 3, 4, b.h + 6 }, lit ? kYellow : kWhite);
            if (!name.empty())
                write(name, b.x - 8, b.y - 1, kSmall, lit ? kYellow : kWhite, Align::Right);
        };
        s_drag = -1;
        const float sx = x + 70, sw = w - 160;
        write("Acceleration", x + 10, gy + 20, kSmall, kDim);
        write("Top speed", x + w - 10, gy + 20, kSmall, kDim, Align::Right);
        slider(0, { sx + 20, gy + 22, sw - 20, 5 }, owned.tuning.final, "");
        const std::size_t gears = gearSpeeds(stockCarp(s_car)).size();
        for (std::size_t k = 0; k < std::min<std::size_t>(gears, kGears); ++k)
            slider(int(k) + 1, { x + 196, gy + 64 + float(k) * 14.5f, w - 210, 5 }, owned.tuning.gear[k], std::to_string(k + 1));
        write("Each gear: shorter or longer", x + 176, gy + 46, kSmall, kDim);
    }
    write("Speed in each gear", x + 10, gy + 50, kSmall, kDim);
    // Its nitro bottle, and the EMP shields it carries.
    const float ey = kTop + 281, half = (w - 20) * 0.5f, sx = x + 14 + half;
    fill({ x + 10, ey - 6, w - 20, 1 }, kLine, 0.4f);
    const int nitroPrice = c.nitroPrice(s_car);
    picture({ x + 14, ey - 2, 15.6f, 30 }, s_bottleAt);
    write("Nitro", x + 38, ey + 3, kBody, kWhite);
    write(owned.nitro ? "In the car" : "None", x + 38, ey + 17, kSmall, owned.nitro ? kGreen : kDim);
    button({ x + 10 + half - 92, ey + 1, 86, 24 }, owned.nitro ? "Complete" : "Buy  " + money(nitroPrice),
           [] { if (theCareer()->buyNitro(s_car)) { keepSave(); s_sound = kSoundEnter; } },
           nitroPrice > 0 && nitroPrice <= c.save.cash && !owned.impounded,
           "One bottle for this car only. It fills again in every race.");
    const int shieldPrice = c.shieldPrice(s_car);
    const bool full = owned.shields >= rule::kMostShields;
    picture({ sx, ey, 28, 28 }, s_shieldAt);
    write("EMP shield", sx + 34, ey + 3, kBody, kWhite);
    write(std::to_string(owned.shields) + " of " + std::to_string(rule::kMostShields), sx + 34, ey + 17, kSmall, owned.shields > 0 ? kGreen : kDim);
    button({ x + w - 96, ey + 1, 86, 24 }, full ? "Complete" : "Buy  " + money(shieldPrice),
           [] { if (theCareer()->buyShield(s_car)) { keepSave(); s_sound = kSoundEnter; } },
           !full && shieldPrice <= c.save.cash && !owned.impounded,
           "Press " + empShieldKeyName() + " in a pursuit: it stops EMP for 15 s. You use one each time.");
    // What to do with it.
    const float by = kTop + 320;
    if (owned.impounded)
        button({ x + 10, by, 170, 24 }, "Get it back  " + money(c.releasePrice(s_car)), [] {
            if (theCareer()->release(s_car, true)) { keepSave(); say("The car is back in your garage."); }
        }, c.releasePrice(s_car) <= c.save.cash, "Or win the race \"Get It Back\".");
    else if (s_car == "diab" && !c.finishedAll())
        write("Everybody knows this car. It waits for the end.", x + 10, by + 8, kSmall, kDim);
    else
        button({ x + 10, by, 170, 24 }, s_car == c.save.current ? "Your car now" : "Drive this car", [] {
            theCareer()->save.current = s_car;
            keepSave();
        }, s_car != c.save.current);
    const bool sells = !owned.impounded && s_car != kLoaner && car->use != "prize" && s_car != "diab";
    button({ x + w - 128, by, 118, 24 }, !sells ? "Not for sale" : s_selling == s_car ? "Sure?  " + money(c.resale(s_car)) : "Sell  " + money(c.resale(s_car)), [] {
        if (s_selling != s_car)
        {
            s_selling = s_car;                    // asked once more
            say("Press again to sell this car.");
            return;
        }
        s_selling.clear();
        const std::string name = theCareer()->data().car(s_car)->name;
        if (theCareer()->sell(s_car)) { keepSave(); say("You sold the " + name + "."); s_car.clear(); }
    }, sells, "You get 60% of its price, its upgrades, its nitro and its EMP shields.");
    if (mine.size() > 1)
    {
        sideArrow({ kMargin, 340, 34, 28 }, -1, turnGarage);
        sideArrow({ kMargin + kListW - 34, 340, 34, 28 }, 1, turnGarage);
    }
    footer("Mouse wheel or the arrows by the car: your other cars.");
    button({ kMargin, kFootY, 96, kFootH }, "Back", [] { go(s_event.empty() ? Screen::Hub : Screen::Detail); });
    button({ kMargin + 102, kFootY, 96, kFootH }, "Car shop", [] { go(Screen::Shop); });
}

/* A page's picture in the box, or its placeholder: dots, the frame, the file it waits for. */
void drawArt(const std::string& file, const std::string& speaker, const Box& b)
{
    if (s_pen.picture)
    {
        const float scale = std::min(b.w / float(s_pen.art->iconW), b.h / float(s_pen.art->iconH));
        const float w = float(s_pen.art->iconW) * scale, h = float(s_pen.art->iconH) * scale;
        s_pen.o->quads.push_back({ b.x + (b.w - w) * 0.5f, b.y + (b.h - h) * 0.5f, b.x + (b.w + w) * 0.5f, b.y + (b.h + h) * 0.5f,
                                   0, 0, 1, 1, 1, 1, 1, 1, OverlayQuad::Icon });
    }
    else
    {
        fill(b, kNavy);
        for (float y = b.y + 9; y < b.y + b.h - 6; y += 14)
            for (float x = b.x + 9; x < b.x + b.w - 6; x += 14)
            {
                const float r = 1.0f + 3.6f * (y - b.y) / b.h;
                fill({ x - r * 0.5f, y - r * 0.5f, r, r }, kNavyLit);
            }
        write(speaker.empty() ? "Picture" : speaker, b.x + b.w * 0.5f, b.y + b.h * 0.5f - 18, 18, kLine, Align::Centre);
        write("assets/career/art/" + file, b.x + b.w * 0.5f, b.y + b.h * 0.5f + 12, kSmall, kDim, Align::Centre);
    }
    frame(b, kWhite, 0.9f, 2.0f);
}

void drawPage()
{
    Career& c = *theCareer();
    const Slide* slide = c.nextSlide();
    if (!slide)
    {
        go(Screen::Hub);
        return;
    }
    drawArt(slide->art, slide->speaker, { 95, 16, 450, 270 });
    float y = 300;
    if (!slide->speaker.empty() || !slide->caption.empty())
    {
        write(slide->speaker.empty() ? slide->caption : slide->speaker, 95, y, kHead, kYellow);
        if (!slide->speaker.empty())
            write(slide->caption, 545, y + 2, kSmall, kBlue, Align::Right);
        y += 21;
    }
    for (const std::string& line : slide->lines)
        y = writeLines(line, 95, y, 450, kBody + 0.6f, kWhite) + 2;
    if (slide->choices.empty())
    {
        button({ 445, kFootY, 100, kFootH }, "Next", [slide] {
            theCareer()->sawSlide(*slide, -1);
            keepSave();
            onward(Screen::Hub);
        });
        return;
    }
    y = std::max(y + 4, 392.0f);
    for (std::size_t k = 0; k < slide->choices.size(); ++k)
    {
        const Box b{ 95, y, 450, 24 };
        button(b, slide->choices[k].text, [slide, k] {
            theCareer()->sawSlide(*slide, int(k));
            keepSave();
            onward(Screen::Hub);
        });
        y += 29;
    }
}

void settleNow(const Event& e, const Outcome& outcome, bool left);

/* The yard: the view drifts to the Diablo, and is held on Grizzly by hand. */
void drawLook()
{
    constexpr float kSeconds = 14.0f, kSeen = 0.30f, kGivesAway = 0.44f, kPull = 1.5f, kHand = 3.4f, kDrag = 2.0f;
    Look& k = s_look;
    const Uint64 ticks = SDL_GetTicksNS();
    const float dt = k.last ? std::min(0.05f, float(ticks - k.last) / float(SDL_NS_PER_SECOND)) : 0.0f;
    k.last = ticks;
    const bool* keys = SDL_GetKeyboardState(nullptr);
    float mx = 0.0f, my = 0.0f;
    const bool pressed = (SDL_GetMouseState(&mx, &my) & SDL_BUTTON_LMASK) != 0;
    float hand = 0.0f;
    if (keys[SDL_SCANCODE_LEFT] || keys[SDL_SCANCODE_A] || (pressed && s_mouseX < kW * 0.5f))
        hand -= 1.0f;
    if (keys[SDL_SCANCODE_RIGHT] || keys[SDL_SCANCODE_D] || (pressed && s_mouseX >= kW * 0.5f))
        hand += 1.0f;
    static const bool s_alone = [] { const char* t = SDL_getenv("NFS_CAREER_DRIVE"); return t && *t == '1'; }();
    if (s_alone)
        hand = k.gaze > -0.2f ? -1.0f : 0.0f;
    k.time += dt;
    // The pull comes in waves, stronger towards the end.
    const float wave = 0.55f + 0.75f * std::max(0.0f, std::sin(k.time * 1.9f) + 0.5f * std::sin(k.time * 3.1f + 1.0f));
    k.speed += (kPull * wave * (0.7f + 0.6f * k.time / kSeconds) + hand * kHand - k.speed * kDrag) * dt;
    k.gaze += k.speed * dt;
    if (std::fabs(k.gaze) > 1.0f)
    {
        k.gaze = std::clamp(k.gaze, -1.0f, 1.0f);
        k.speed = 0.0f;
    }
    if (k.gaze > kSeen)
        k.exposure = std::min(1.0f, k.exposure + dt / kGivesAway * theCareer()->suspicionRate());
    // The yard, wider than the view, moved by where the player looks.
    const Box view{ 40, 60, 560, 300 };
    fill(view, kInk);
    if (s_pen.picture)
    {
        const float artW = float(s_pen.art->iconW), artH = float(s_pen.art->iconH), wide = std::min(artW, artH * view.w / view.h);
        const float from = (artW - wide) * (k.gaze + 1.0f) * 0.5f;
        s_pen.o->quads.push_back({ view.x, view.y, view.x + view.w, view.y + view.h, from / artW, 0, (from + wide) / artW, 1, 1, 1, 1, 1, OverlayQuad::Icon });
    }
    else
    {
        const float shift = -k.gaze * 210.0f;
        auto part = [&](float centre, float w, float h, const Colour& colour, const std::string& name) {
            const float x0 = std::max(view.x, view.x + view.w * 0.5f + centre + shift - w * 0.5f);
            const float x1 = std::min(view.x + view.w, view.x + view.w * 0.5f + centre + shift + w * 0.5f);
            if (x1 <= x0)
                return;
            fill({ x0, view.y + view.h - h - 30, x1 - x0, h }, colour);
            if (x1 - x0 > w * 0.8f)
                write(name, (x0 + x1) * 0.5f, view.y + view.h - h * 0.5f - 36, kHead, kWhite, Align::Centre);
        };
        fill({ view.x, view.y + view.h - 30, view.w, 30 }, kNavy);
        part(-210, 120, 210, Colour{ 0.30f, 0.20f, 0.12f }, "Grizzly");
        part(210, 260, 100, Colour{ 0.78f, 0.62f, 0.05f }, "Your Diablo");
        write("assets/career/art/look_yard.png", view.x + view.w * 0.5f, view.y + 10, kSmall, kDim, Align::Centre);
    }
    frame(view, k.gaze > kSeen ? kRed : kWhite, 1.0f, 2.0f);
    write("Eyes on Grizzly", kW * 0.5f, 20, kTitle, k.gaze > kSeen ? kRed : kYellow, Align::Centre);
    write("Hold Left (or press the left half of the picture) against the pull", kW * 0.5f, 42, kSmall, kBlue, Align::Centre);
    write("Suspicion", 40, 380, kBody, kWhite);
    fill({ 130, 380, 470, 8 }, kNavy);
    fill({ 130, 380, 470 * k.exposure, 8 }, kRed);
    write("Time", 40, 400, kBody, kWhite);
    fill({ 130, 400, 470, 8 }, kNavy);
    fill({ 130, 400, 470 * std::min(1.0f, k.time / kSeconds), 8 }, kBlue);
    if (k.time >= kSeconds || k.exposure >= 1.0f)
    {
        Outcome o;
        o.finished = true;
        o.place = 1;
        o.exposure = k.exposure;
        o.seconds = k.time;
        k.on = false;
        settleNow(*theCareer()->data().event(s_event), o, false);
    }
}

void drawResults()
{
    Career& c = *theCareer();
    const Event& e = *s_shown.event;
    const Outcome& o = s_shown.outcome;
    const Reward& r = s_shown.reward;
    header(e.title, typeName(e.kind));
    std::string head = r.completed ? "Completed" : "Not completed";
    if (r.exposed)
        head = "They recognised you";
    else if (s_shown.left)
        head = "You left the race";
    else if (o.arrested)
        head = "Arrested";
    else if (o.timedOut)
        head = "Out of time";
    write(head, kW * 0.5f, 84, 24, r.completed ? kGreen : kRed, Align::Centre);
    float y = 128;
    auto row = [&](const std::string& name, const std::string& value, const Colour& colour = kWhite) {
        write(name, 170, y, kHead, kBlue);
        write(value, 470, y, kHead, colour, Align::Right);
        y += 22;
    };
    if (!s_shown.left && e.kind != Kind::Look && e.kind != Kind::Cop && o.field > 1)
        row("Place", std::to_string(o.place) + " of " + std::to_string(o.field));
    if (o.bestLap > 0.0f)
    {
        char text[24];
        SDL_snprintf(text, sizeof text, "%d:%04.1f", int(o.bestLap) / 60, double(o.bestLap - float(int(o.bestLap) / 60 * 60)));
        row("Best lap", text);
    }
    if (e.kind == Kind::Wreck)
        row("Rivals wrecked", std::to_string(o.wrecked) + " of " + std::to_string(e.wrecks));
    if (e.kind == Kind::Cop)
        row("Arrests", std::to_string(o.arrests) + " of " + std::to_string(e.arrests));
    if (r.prize > 0)
        row("Prize", money(r.prize), kWhite);
    for (const std::string& note : r.notes)
    {
        write(note, kW * 0.5f, y + 2, kBody, kYellow, Align::Centre);
        y += 17;
    }
    if (!r.car.empty())
    {
        write("The " + c.data().car(r.car)->name + " is in your garage", kW * 0.5f, y + 8, kHead, kGreen, Align::Centre);
        y += 26;
    }
    if (!r.impounded.empty())
        y = writeLines("Your " + c.data().car(r.impounded)->name + " is in Grizzly's yard, with all its upgrades. Pay for it in the garage, or win \"Get It Back\".",
                       140, y + 10, 360, kBody, kRed);
    if (!r.completed && !r.exposed)
    {
        const std::string why = ruleOf(e);
        writeLines(why, 140, y + 10, 360, kBody, kDim);
    }
    const bool again = c.open(e) && c.data().car(c.save.current) && c.letsIn(e, *c.data().car(c.save.current));
    button({ 200, 390, 110, 30 }, r.completed ? "Race again" : "Try again", [&e] { s_event = e.id; go(Screen::Detail); }, again);
    button({ 330, 390, 110, 30 }, "Continue", [] {
        s_event.clear();
        s_chapter = theCareer()->save.chapter;
        onward(Screen::Hub);
    });
    footer("");
}

/* ---------------------------------------------------------------------------
 * Races, from here and back
 * ------------------------------------------------------------------------- */

const Event* s_wanted = nullptr;                  // to be set up once the guest is at hand
int s_paid = 0;                                   // its fee

void startRace(const Event& e)
{
    Career& c = *theCareer();
    s_paid = c.enter(e);
    keepSave();                                   // before the race: closing the game does not take it back
    s_event = e.id;
    if (e.kind == Kind::Look)
    {
        s_look = Look();
        s_look.on = true;
        go(Screen::Look);
        return;
    }
    s_wanted = &e;
}

void settleNow(const Event& e, const Outcome& outcome, bool left)
{
    Career& c = *theCareer();
    s_shown.event = &e;
    s_shown.outcome = outcome;
    s_shown.left = left;
    s_shown.reward = left ? c.abandon(e) : c.settle(e, outcome);
    keepSave();
    s_event.clear();
    go(Screen::Results);
    SDL_Log("[CAREER] %s: %s, %s and %s, now %s, suspicion %.0f%s%s", e.id.c_str(), s_shown.reward.completed ? "completed" : "not completed",
            money(s_shown.reward.prize).c_str(), money(s_shown.reward.bonus).c_str(), money(c.save.cash).c_str(), double(c.save.suspicion),
            s_shown.reward.car.empty() ? "" : ", won ", s_shown.reward.car.c_str());
}

/* The game's pointer is in the menu's picture, under all this: one of our own. */
void drawPointer()
{
    if (s_mouseX < 0.0f)
        return;
    const float x = s_mouseX, y = s_mouseY;
    auto shape = [&](float grow, const Colour& c) {
        const float p[7][2] = { { 0, 0 }, { 0, 15 }, { 3.6f, 11.8f }, { 6.2f, 17.4f }, { 8.8f, 16.2f }, { 6.2f, 10.8f }, { 11, 10.6f } };
        const int order[5][3] = { { 0, 1, 2 }, { 0, 2, 5 }, { 0, 5, 6 }, { 2, 3, 4 }, { 2, 4, 5 } };
        for (const auto& t : order)
            for (int k : t)
                s_pen.o->vertices.push_back({ x + (p[k][0] - 4.2f) * grow + 4.2f, y + (p[k][1] - 8.5f) * grow + 8.5f, 0, 0,
                                              c.r, c.g, c.b, 1.0f, OverlayQuad::Flat });
    };
    shape(1.16f, kInk);
    shape(0.92f, kWhite);
}

/* The mouse pressed on the car and pulled to a side: the next one, as on a phone. */
void pullCar()
{
    if (!onCarScreen())
    {
        s_pressX = -1.0f;
        return;
    }
    const bool pressed = (SDL_GetMouseState(nullptr, nullptr) & SDL_BUTTON_LMASK) != 0;
    const float right = s_screen == Screen::Shop ? kW - 60.0f : 200.0f, left = s_screen == Screen::Shop ? 60.0f : 14.0f;
    if (pressed && s_pressX < 0.0f)
        s_pressX = s_mouseX > left && s_mouseX < right && s_mouseY > 60.0f && s_mouseY < 310.0f ? s_mouseX : 1e6f;   // elsewhere: not one
    else if (!pressed && s_pressX >= 0.0f)
    {
        const float pulled = s_pressX < 1e5f ? s_mouseX - s_pressX : 0.0f;
        s_pressX = -1.0f;
        if (std::fabs(pulled) > kSwipeLeast)
            (s_screen == Screen::Shop ? turnShop : turnGarage)(pulled < 0.0f ? 1 : -1);
    }
}

void openScreens()
{
    Career* c = theCareer();
    if (!c || !fonts().read)
        return;
    s_open = true;
    s_action = 0;
    s_mouseX = s_mouseY = -1.0f;
    s_wheel.store(0);
    s_event.clear();
    if (!c->save.started)
    {
        go(Screen::Start);
        return;
    }
    s_chapter = c->save.chapter;
    if (const Event* pending = c->data().event(c->save.pending))
    {
        settleNow(*pending, Outcome(), true);     // the game was closed in it
        return;
    }
    c->ensureCar();
    onward(Screen::Hub);
}

/* NFS_CAREER_OPEN, for tests: straight to the career ("1"), to a screen
 * ("shop", "garage:FOLDER", "detail:EVENT", "look", "results"), or through
 * races ("race:EVENT,EVENT,...") one after another, whatever is open, and then
 * out of the game. */
std::string s_testRaces;

void openForTest(const std::string& what)
{
    openScreens();
    Career& c = *theCareer();
    const std::string name = what.substr(0, what.find(':')), rest = what.find(':') == std::string::npos ? "" : what.substr(what.find(':') + 1);
    if (name == "race")
        s_testRaces = rest + ",";
    else if (name == "shop")
        go(Screen::Shop);
    else if (name == "garage")
    {
        s_car = rest;
        go(Screen::Garage);
    }
    else if (name == "detail")
    {
        s_event = rest;
        go(Screen::Detail);
    }
    else if (name == "look")
    {
        s_event = "test3";
        for (const Event& e : c.data().events)
            if (e.kind == Kind::Look)
                s_event = e.id;
        s_look = Look();
        go(Screen::Look);
    }
    else if (name == "hub")
        go(Screen::Hub);
}

/* The next of the list. */
void nextTestRace()
{
    if (s_testRaces.empty())
        return;
    const std::string id = s_testRaces.substr(0, s_testRaces.find(','));
    s_testRaces.erase(0, id.size() + 1);
    if (const Event* e = theCareer()->data().event(id))
        startRace(*e);
    else
        SDL_Log("[CAREER] no event %s", id.c_str());
}

void draw()
{
    s_hots.clear();
    {
        int x = 0, y = 0, w = 0, h = 0, pw = 0, ph = 0;
        s_pen.pixels = win32::glide2x::screenRect(x, y, w, h, pw, ph) ? float(h) / kH : 1.0f;
    }
    s_pen.o = std::make_shared<Overlay>();
    s_pen.art = garageArt();
    s_pen.picture = false;
    if (s_screen == Screen::Page)
        if (const Slide* slide = theCareer()->nextSlide())
            if (auto art = pageArt(slide->art))
                s_pen.art = art, s_pen.picture = true;
    if (s_screen == Screen::Look)
        if (auto art = pageArt("look_yard.png"))
            s_pen.art = art, s_pen.picture = true;
    s_pen.o->art = s_pen.art;
    if (!onCarScreen())
        fill({ 0, 0, kW, kH }, kInk);
    switch (s_screen)
    {
    case Screen::Start: drawStart(); break;
    case Screen::Hub: drawHub(); break;
    case Screen::Detail: drawDetail(); break;
    case Screen::Shop: drawShop(); break;
    case Screen::Garage: drawGarage(); break;
    case Screen::Page: drawPage(); break;
    case Screen::Look: drawLook(); break;
    case Screen::Results: drawResults(); break;
    case Screen::Again: drawAgain(); break;
    }
    if (s_focus >= int(s_hots.size()))
        s_focus = int(s_hots.size()) - 1;
    if (s_fresh)
    {
        s_fresh = false;
        for (int k = 0; k < int(s_hots.size()); ++k)
            if (s_hots[std::size_t(k)].act)
            {
                s_focus = k;
                break;
            }
    }
}

/* The nearest thing to choose that way. */
void moveFocus(int dx, int dy)
{
    if (s_hots.empty())
        return;
    if (s_focus < 0)
    {
        s_focus = 0;
        return;
    }
    const Box& from = s_hots[std::size_t(s_focus)].box;
    const float cx = from.x + from.w * 0.5f, cy = from.y + from.h * 0.5f;
    int best = -1;
    float least = 1e9f;
    for (int k = 0; k < int(s_hots.size()); ++k)
    {
        if (k == s_focus || !s_hots[std::size_t(k)].act)
            continue;
        const Box& b = s_hots[std::size_t(k)].box;
        const float x = b.x + b.w * 0.5f - cx, y = b.y + b.h * 0.5f - cy;
        const float along = x * float(dx) + y * float(dy), across = std::fabs(x * float(dy)) + std::fabs(y * float(dx));
        if (along < 4.0f || across > along * 4.0f + 60.0f)
            continue;
        const float cost = along + across * 2.0f;
        if (cost < least)
        {
            least = cost;
            best = k;
        }
    }
    if (best >= 0)
    {
        s_focus = best;
        s_sound = kSoundMove;
        return;
    }
}

void back()
{
    s_sound = kSoundBack;
    switch (s_screen)
    {
    case Screen::Detail: s_event.clear(); go(Screen::Hub); break;
    case Screen::Shop: go(Screen::Hub); break;
    case Screen::Garage: go(s_event.empty() ? Screen::Hub : Screen::Detail); break;
    case Screen::Again: go(Screen::Hub); break;
    case Screen::Results: s_event.clear(); s_chapter = theCareer()->save.chapter; onward(Screen::Hub); break;
    case Screen::Look: case Screen::Page: break;  // seen to their end
    case Screen::Start: case Screen::Hub: s_open = false; break;
    }
}

/* Left and Right on a gear's slider. */
bool nudgeSlider(int by)
{
    if (s_screen != Screen::Garage || s_drag < 0)
        return false;
    Tuning& t = theCareer()->save.cars[s_car].tuning;
    int& value = s_drag == 0 ? t.final : t.gear[std::size_t(s_drag - 1)];
    value = std::clamp(value + by, -kGearSteps, kGearSteps);
    keepSave();
    s_sound = kSoundMove;
    return true;
}

}  // namespace

bool careerOn()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_CAREER");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

namespace
{
std::string readText(const std::string& path)
{
    std::size_t size = 0;
    char* data = static_cast<char*>(SDL_LoadFile(path.c_str(), &size));
    std::string text = data ? std::string(data, size) : std::string();
    SDL_free(data);
    return text;
}

/* NFS_CAREER_UNLOCK=1: every chapter, event and car open, with money, in a save of its own: to look round and to test. */
bool allOpen()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_CAREER_UNLOCK");
        return text && *text && SDL_strcmp(text, "0") != 0 && SDL_strcasecmp(text, "off") != 0;
    }();
    return on;
}

/* Where nfs3hp.ini is. */
std::string settingsFolder()
{
    const std::string& ini = settingsFile();
    const std::size_t slash = ini.find_last_of("/\\");
    return slash == std::string::npos ? std::string() : ini.substr(0, slash + 1);
}

std::string savePath()
{
    if (const char* other = SDL_getenv("NFS_CAREER_SAVE"); other && *other)
        return other;                             // for tests
    if (allOpen())
        return settingsFolder() + "career-open.sav";   // its own: the real career is not touched
    return settingsFolder() + "career.sav";
}
}  // namespace

Career* theCareer()
{
    static std::unique_ptr<Data> s_data;
    static std::unique_ptr<Career> s_career;
    static bool s_tried = false;
    if (s_tried)
        return s_career.get();
    s_tried = true;
    if (!careerOn())
        return nullptr;
    const char* base = SDL_GetBasePath();
    std::string folder = std::string(base ? base : "") + "assets/career/";
    if (!SDL_GetPathInfo((folder + "events.txt").c_str(), nullptr))
        folder = "assets/career/";
    s_data = std::make_unique<Data>();
    const std::string wrong = readData(readText(folder + "cars.txt"), readText(folder + "events.txt"), readText(folder + "story.txt"), *s_data);
    if (!wrong.empty())
    {
        SDL_Log("[CAREER] not available: %s", wrong.c_str());
        return nullptr;
    }
    s_career = std::make_unique<Career>(*s_data);
    s_career->allOpen = allOpen();
    const std::string path = savePath(), text = readText(path);
    if (!readSave(text, s_career->save))
    {
        // Damaged, empty or gone: a damaged one kept aside, and the one before it tried.
        s_career->save = Save();
        if (!text.empty())
        {
            SDL_Log("[CAREER] %s is damaged; kept as career.sav.bad", path.c_str());
            SDL_CopyFile(path.c_str(), (path + ".bad").c_str());
        }
        if (readSave(readText(path + ".old"), s_career->save))
            SDL_Log("[CAREER] the save before it is used");
        else
            s_career->save = Save();
    }
    SDL_Log("[CAREER] %d cars, %d events; %s", int(s_data->cars.size()), int(s_data->events.size()),
            s_career->save.started ? "a career under way" : "no career yet");
    return s_career.get();
}

void keepSave()
{
    const Career* career = theCareer();
    if (!career)
        return;
    // Written beside and put in place whole; the last one stays as .old.
    const std::string path = savePath(), made = path + ".new", text = writeSave(career->save);
    if (!SDL_SaveFile(made.c_str(), text.data(), text.size()))
    {
        SDL_Log("[CAREER] the save could not be written: %s", SDL_GetError());
        say("The career could not be saved!");
        return;
    }
    if (Save there; readSave(readText(path), there))
        SDL_CopyFile(path.c_str(), (path + ".old").c_str());
    if (!SDL_RenamePath(made.c_str(), path.c_str()))
        SDL_Log("[CAREER] the save could not be put in place: %s", SDL_GetError());
}

}  // namespace career

namespace fe
{

using namespace career;

bool careerMenuIsOpen()
{
    return s_open;
}

void openCareerMenu(Guest& guest)
{
    openScreens();
    guest.call(kPlaySound, fe::args({ s_open ? kSoundEnter : kSoundBack, kVolumeFull }));
}

/* The item of the car screen that is its turning car. */
bool isTurningCar(Guest& guest, x86::reg32 item)
{
    const x86::reg32 name = guest.dword(item + fe::item::kCodelink);
    return name != 0 && guest.holds(name, "CAR_SELECT_OBJ3DP1");
}

/* On the car screens: its turning car and its background, nothing else of it. */
bool careerMenuShows(Guest& guest, x86::reg32 item)
{
    if (!onCarScreen())
        return false;
    const x86::reg32 name = guest.dword(item + fe::item::kCodelink);
    return isTurningCar(guest, item) || (name != 0 && guest.holds(name, "maineffects"));
}

/* The car looked at put on the turntable, sliding in; the player's own back
 * once no car screen is up. */
void showCar(Guest& guest, x86::reg32 menu)
{
    static float s_home[3] = {};
    static x86::reg32 s_item = 0;
    if (onCarScreen())
    {
        if (s_keptPlace < 0)
            s_keptPlace = int(guest.dword(kPlayersCar));
        if (const int place = placeOfFolder(guest.app(), carToShow()); place >= 0)
            guest.setDword(kPlayersCar, x86::reg32(place));
    }
    const bool here = onCarScreen() && guest.holds(guest.dword(menu + fe::menu::kName), "car1");
    if (!here)
    {
        if (s_item)
        {
            guest.setFloat(s_item + kModelX, s_home[0]);
            guest.setFloat(s_item + kModelZ, s_home[1]);
            guest.setFloat(s_item + kModelY, s_home[2]);
            s_item = 0;
        }
        if (s_keptPlace >= 0 && !onCarScreen())
        {
            guest.setDword(kPlayersCar, x86::reg32(s_keptPlace));
            s_keptPlace = -1;
        }
        return;
    }
    if (!s_item)
        for (x86::reg32 index = guest.word(menu + fe::menu::kFirstItem);; ++index)
        {
            const x86::reg32 item = fe::item::kTable + index * fe::item::kSize;
            if (guest.dword(item + fe::item::kType) == 0)
                break;
            if (isTurningCar(guest, item))
            {
                s_item = item;
                s_home[0] = guest.floatAt(item + kModelX);
                s_home[1] = guest.floatAt(item + kModelZ);
                s_home[2] = guest.floatAt(item + kModelY);
                break;
            }
        }
    if (!s_item)
        return;
    const float t = s_swipeAt ? std::min(1.0f, float(SDL_GetTicks() - s_swipeAt) / (kSwipeSeconds * 1000.0f)) : 1.0f;
    const float left = (1.0f - t) * (1.0f - t) * kSwipeFrom * s_swipeWay;
    const bool shop = s_screen == Screen::Shop;
    guest.setFloat(s_item + kModelX, (shop ? kShopX : kGarageX) + left);
    guest.setFloat(s_item + kModelY, shop ? kShopY : kGarageY);
    guest.setFloat(s_item + kModelZ, shop ? kShopZ : kGarageZ);
}

x86::reg32 careerMenuFrame(Guest& guest, x86::reg32 menu)
{
    if (racing())
    {
        const Event* event = nullptr;
        Outcome outcome;
        if (raceDone(guest, event, outcome))
        {
            s_open = true;
            s_action = 0;
            settleNow(*event, outcome, !outcome.finished && !outcome.arrested && !outcome.timedOut && outcome.seconds <= 0.0f);
        }
    }
    if (const char* at = SDL_getenv("NFS_CAREER_OPEN"); at && *at && !s_open)
    {
        static bool s_done = false;               // for tests: straight to the career
        if (!s_done)
        {
            s_done = true;
            if (theCareer())
                openForTest(at);
        }
    }
    if (s_open && !s_wanted && SDL_getenv("NFS_CAREER_OPEN"))
    {
        static bool s_raced = false;
        if (!s_testRaces.empty())
            s_raced = true;
        else if (s_raced && !SDL_getenv("NFS_CAREER_STAY"))
        {
            SDL_Log("[CAREER] the test races are done");
            std::exit(0);
        }
        nextTestRace();
    }
    if (s_open && guest.holds(guest.dword(menu + fe::menu::kName), "postgame"))
        return kLeaveTheMenus;                    // its menus have no car screen: out to the game's own, the career still up
    showCar(guest, menu);
    if (onCarScreen() && !guest.holds(guest.dword(menu + fe::menu::kName), "car1"))
        return kMenuCareerCar;
    static bool s_was = false;
    const bool closed = s_was && !s_open;
    s_was = s_open;
    if (s_sound != ~0u)
    {
        guest.call(kPlaySound, fe::args({ s_sound, s_sound == kSoundMove ? kVolumeTick : kVolumeFull }));
        s_sound = ~0u;
    }
    if (closed && menu && !guest.holds(guest.dword(menu + fe::menu::kName), "main"))
        return kMenuBackToFirst;                  // the race's results are behind: back to the menus
    if (s_wanted)
    {
        const Event* e = s_wanted;
        s_wanted = nullptr;
        if (s_keptPlace >= 0)
        {
            guest.setDword(kPlayersCar, x86::reg32(s_keptPlace));
            s_keptPlace = -1;
        }
        if (prepareRace(guest, *e))
        {
            s_open = s_was = false;
            return kActionRace;
        }
        theCareer()->save.cash += s_paid;
        --theCareer()->save.races;
        theCareer()->save.pending.clear();
        keepSave();
        say("This race cannot start: a car or a track is missing (see the log).");
    }
    return 0;
}

void drawCareerMenu(Guest& guest)
{
    if (!s_open)
        return;
    const float mx = float(std::int32_t(guest.dword(kMouseX))), my = float(std::int32_t(guest.dword(kMouseY)));
    const bool moved = s_mouseX >= 0.0f && (mx != s_mouseX || my != s_mouseY);
    s_mouseX = mx;
    s_mouseY = my;
    if (const int turned = s_wheel.exchange(0))
    {
        if (s_screen == Screen::Shop)
            turnShop(turned > 0 ? -1 : 1);
        else if (s_screen == Screen::Garage)
            turnGarage(turned > 0 ? -1 : 1);
    }
    pullCar();
    draw();
    if (!s_open)
        return;
    if (moved)
        for (int k = 0; k < int(s_hots.size()); ++k)
            if (s_hots[std::size_t(k)].box.holds(mx, my) && k != s_focus)
            {
                s_focus = k;
                s_sound = kSoundMove;
            }
    drawPointer();
    win32::glide2x::overlayFrame(OverlayCareer, std::move(s_pen.o));
}

void handleCareerMenuKey(Guest& guest, std::uint16_t key)
{
    if (!s_open || s_wanted)
        return;
    switch (key)
    {
    case 0:
        break;
    case kKeyEscape:
        back();
        break;
    case kKeyUp: moveFocus(0, -1); break;
    case kKeyDown: moveFocus(0, 1); break;
    case kKeyLeft: case kKeyRight:
    {
        const int by = key == kKeyRight ? 1 : -1;
        if (s_screen == Screen::Shop)
            turnShop(by);
        else if (!nudgeSlider(by))
            moveFocus(by, 0);
        break;
    }
    case kKeyEnter:
    {
        // A click comes as Enter too: only what is under the pointer takes it.
        const bool click = guest.call(kMouseButton) == kKeyEnter;
        int at = s_focus;
        if (click)
        {
            at = -1;
            for (int k = 0; k < int(s_hots.size()); ++k)
                if (s_hots[std::size_t(k)].box.holds(s_mouseX, s_mouseY))
                    at = k;
        }
        else if (s_screen == Screen::Garage && s_drag >= 0)
            break;                                // Enter on a slider: the arrows move it
        if (at >= 0 && at < int(s_hots.size()))
        {
            const std::function<void()> act = s_hots[std::size_t(at)].act;
            if (!act)
                break;
            s_sound = kSoundEnter;
            act();
        }
        break;
    }
    default:
        break;
    }
}

void careerMenuWheel(float dy)
{
    if (s_open && dy != 0.0f)
        s_wheel.fetch_add(dy > 0.0f ? 1 : -1);
}

}  // namespace fe
}  // namespace nfs3hp
