#include "native_vinyl_menu.h"
#include "native_vinyls.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

/* The vinyl editor, drawn with the game's own widgets where it has them:
 *
 *   the panel      the box of its drop-down lists (sub_4d8ac0)
 *   text           its menu font and colours, yellow for what is chosen
 *   the buttons    three `[button]` items of the editor's own (kButtonDraw),
 *                  in the places of RACE, Options and Exit Game
 *   the colour     the triangle and hue bar of its custom colour window
 *                  (`[colorwheel]`), on an item of the editor's own
 *
 * The decals' pictures are an overlay drawn within the frame, so the pointer
 * stays over them.  All places are the menus' 640x480. */
namespace nfs3hp
{
namespace fe
{
namespace
{

constexpr x86::reg32 kMalloc = 0x4f7900;      // _nmalloc: eax bytes
constexpr x86::reg32 kDrawText = 0x452190;    // (text, x, y, font, align, colour)
constexpr x86::reg32 kFillRect = 0x4d8910;    // (x, y, w, h, argb)
constexpr x86::reg32 kShadedBox = 0x4d8860;   // (x, y, w, h, c0, c1, c2, c3), a corner each
constexpr x86::reg32 kListBox = 0x4d8ac0;     // (x, y, w, h, c0, c1, c2, c3): a list's box, its edge drawn too
constexpr x86::reg32 kPlaySound = 0x4181d0;   // (sound, volume)
constexpr x86::reg32 kSetState = 0x431900;    // (state, value)
constexpr x86::reg32 kMouseButton = 0x49c080; // 0x0d with the left button held
constexpr x86::reg32 kMouseX = 0x55e5e4;
constexpr x86::reg32 kMouseY = 0x55e5e8;
constexpr x86::reg32 kRowY = 0x559c94;        // int16 every 4 bytes, by ypos
constexpr x86::reg32 kDisplayFlags = 0x7a3a58;   // byte

constexpr std::uint32_t kFont = 0x12;
constexpr std::uint32_t kAlignLeft = 0;
constexpr std::uint32_t kAlignCentre = 2;
constexpr std::uint32_t kAlignRight = 1;

// The menus' colours.
constexpr std::uint32_t kTextBlue = 0xff649dfd;
constexpr std::uint32_t kTextYellow = 0xffffe440;
constexpr std::uint32_t kTextDim = 0xff908080;      // a greyed button's
constexpr std::uint32_t kLineBlue = 0xff727eb3u;    // a list's edge
constexpr std::uint32_t kLineGold = 0xffffd84bu;    // the lines round a chosen row
constexpr std::uint32_t kFade = 0x00ffffffu;        // a colour's rgb alone
// A list box's navy, less clear than a list's: the panel stays up, over the screen's lines and the maker's logo.
constexpr std::uint32_t kListTop0 = 0xd0000060u, kListTop1 = 0xd0000050u;
constexpr std::uint32_t kListLow0 = 0xe4000020u, kListLow1 = 0xe4000010u;
constexpr std::uint32_t kHoverLight = 0x38649dfdu;
constexpr std::uint32_t kDarkTintLight = 0x70a8b8e0u;   // behind a dark decal, to be seen on the navy

constexpr std::uint32_t kSoundMove = 0;
constexpr std::uint32_t kSoundBack = 3;
constexpr std::uint32_t kSoundEnter = 4;
constexpr std::uint32_t kVolumeFull = 0x7f;
constexpr std::uint32_t kVolumeTick = 0x2d;

constexpr std::uint16_t kKeyBackspace = 0x08;
constexpr std::uint16_t kKeyEnter = 0x0d;
constexpr std::uint16_t kKeyEscape = 0x1b;
constexpr std::uint16_t kKeyUp = 0x4800;
constexpr std::uint16_t kKeyDown = 0x5000;

constexpr std::int32_t kVinylRowIndex = 4;

struct Rect
{
    std::int32_t x, y, w, h;
    bool holds(std::int32_t px, std::int32_t py) const { return px >= x && px < x + w && py >= y && py < y + h; }
};

/* The panel, down the right edge over the bottom buttons. */
constexpr Rect kPanel{ 446, 62, 186, 364 };
constexpr std::int32_t kInnerX = kPanel.x + 8;
constexpr std::int32_t kInnerW = kPanel.w - 16;
constexpr std::int32_t kInnerRight = kInnerX + kInnerW;
constexpr std::int32_t kTextH = 16;

constexpr int kTabs = 3;
constexpr std::int32_t kTabY = kPanel.y + 5;
constexpr std::int32_t kTabW = kInnerW / kTabs;

/* The decals: a grid of three across, the long strips one to a row. */
constexpr std::int32_t kListY = kTabY + 23;
constexpr std::int32_t kListH = 140;
constexpr std::int32_t kScrollW = 3;
constexpr std::int32_t kListW = kInnerW - kScrollW - 3;
constexpr std::int32_t kCellGap = 4;
constexpr float kPictureInset = 3.0f;
constexpr float kPictureLeast = 7.0f;         // a thin strip's height at the least
struct Grid
{
    int cols, rows;
    std::int32_t cellW, cellH;
};
constexpr Grid gridOf(int cols, int rows)
{
    return { cols, rows, (kListW - (cols - 1) * kCellGap) / cols, (kListH - (rows - 1) * kCellGap) / rows };
}
constexpr Grid kDecalGrid = gridOf(3, 4);
constexpr Grid kStripGrid = gridOf(1, 6);

constexpr std::int32_t kNameY = kListY + kListH + 3;
constexpr std::size_t kNameLength = 20;       // a longer one is a picture's file name

/* The colour: the game's hue bar and triangle, and the eight quick colours. */
constexpr std::int32_t kColourY = kNameY + kTextH + 7;
constexpr std::int32_t kColourH = 74;
constexpr Rect kHue{ kInnerX + 1, kColourY, 12, kColourH };
constexpr Rect kCone{ kHue.x + kHue.w + 10, kColourY, 82, kColourH };
constexpr int kSwatchCols = 2, kSwatchRows = 4;
constexpr std::int32_t kSwatchGap = 4;
constexpr std::int32_t kSwatchW = 24;
constexpr std::int32_t kSwatchH = (kColourH - (kSwatchRows - 1) * kSwatchGap) / kSwatchRows;
constexpr std::int32_t kSwatchX = kInnerRight - kSwatchCols * kSwatchW - (kSwatchCols - 1) * kSwatchGap;

/* The rows under it. */
constexpr std::int32_t kRowsY = kColourY + kColourH + 9;
constexpr std::int32_t kRowStep = 17;
constexpr std::int32_t kStepW = 16;           // a < or >
constexpr std::int32_t kValueW = 44;          // between them
constexpr std::int32_t kHalfW = kInnerW / 2;
constexpr std::int32_t kHalfGap = 14;        // a half row's value from the next one's name

/* The saved sets, in the panel's place while Load is open, and the name Save
 * asks for. */
constexpr std::int32_t kSetsY = kPanel.y + 30;
constexpr int kSetRows = 18;
constexpr std::int32_t kSaveY = kPanel.y + 40;

/* The keys, under the car. */
constexpr std::int32_t kHintX = 16;
constexpr std::int32_t kHintY = 413;
constexpr std::int32_t kHintStep = 15;

/* The car: moved left and nearer while the editor is open, so that it turns
 * clear of the panel (the obj3d item's place in the view, x right, z away). */
constexpr x86::reg32 kModelX = 0x5c;          // float each
constexpr x86::reg32 kModelZ = 0x64;
constexpr x86::reg32 kModelHeld = 0x88;       // byte: the mouse is turning it (sub_4667d0)
constexpr float kEditCarX = -1.09f;
constexpr float kEditCarZ = 4.8f;
constexpr float kCarSlideSeconds = 0.45f;

constexpr float kPi = 3.14159265f;
constexpr float kRotStepRad = 15.0f * (kPi / 180.0f);
constexpr float kScaleStep = 0.06f;
constexpr float kScaleLeast = 0.14f, kScaleMost = 1.80f;
constexpr float kDarkLuma = 0.28f;

/* The widgets' types the editor hides (the registry at 0x557a84). */
constexpr std::uint32_t kTypeButton = 5, kTypeCascade = 17, kTypeColourSelect = 18, kTypeColourWheel = 19,
                        kTypeDroplist = 29;

/* A `[button]` item of the editor's own: made by the game's handler, which
 * finds its pictures by its buttontype, and drawn by it. */
namespace button
{
constexpr x86::reg32 kMake = 0x461900;        // (item)
constexpr x86::reg32 kPlace = 0x4613e0;       // (item): its box
constexpr x86::reg32 kDraw = 0x4607c0;        // (item, selected)
constexpr x86::reg32 kKind = 0x44;            // char*, "buttontype"
constexpr x86::reg32 kTop = 0x1a, kLeft = 0x1c, kWidth = 0x1e, kHeight = 0x20;   // int16 each: the box
constexpr x86::reg32 kKinds[] = { 0x53a5b4, 0x53a5cc, 0x53a5dc };   // "LR1of3", "LR2of3", "LR3of3"
}  // namespace button

/* The `[colorwheel]` item's: its colour as hue, saturation, brightness and
 * alpha (0 to 255 each), where its parts are and the part the mouse holds. */
namespace wheel
{
constexpr x86::reg32 kDrawCone = 0x43e310;    // (item)
constexpr x86::reg32 kDrawHue = 0x43e490;
constexpr x86::reg32 kDrawMarks = 0x43e1f0;
constexpr x86::reg32 kFollowMouse = 0x43e7a0; // the part held, moved to the mouse
constexpr x86::reg32 kToRgb = 0x49ca50;       // (from, to): four dwords each
constexpr x86::reg32 kFromRgb = 0x49c880;
constexpr x86::reg32 kColour = 0x40;
constexpr x86::reg32 kConeY = 0x64, kConeX = 0x66, kConeW = 0x68, kConeH = 0x6a;   // int16 each, from the item's x, y
constexpr x86::reg32 kHueY = 0x6c, kHueX = 0x6e, kHueW = 0x70, kHueH = 0x72;
constexpr x86::reg32 kHeld = 0x8e;            // int16
constexpr std::uint16_t kHeldCone = 3, kHeldHue = 4;
constexpr std::uint32_t kStateShade = 6;      // set round the triangle on some cards, as the item's own frame does
}  // namespace wheel

enum class Category { Strip = 0, Mono = 1, Color = 2 };
enum class Mode { Edit, Load, Save };
enum Command { kSave = 0, kLoad = 1, kDone = 2, kCommands = 3 };

enum class HoverKind
{
    None,
    Tab,
    Item,
    Hue,
    Cone,
    Swatch,
    Symmetry,
    Mirror,
    Flip,
    ScaleLess,
    ScaleMore,
    RotMinus,
    RotPlus,
    Undo,
    Clear,
    Set,
    Command,
};

struct HoverTarget
{
    HoverKind kind = HoverKind::None;
    int index = 0;

    bool operator==(const HoverTarget& o) const { return kind == o.kind && index == o.index; }
    bool operator!=(const HoverTarget& o) const { return !(*this == o); }
};

// The rows of the edit panel, from kRowsY down.
enum Row { kRowSymmetry = 0, kRowMirror, kRowScale, kRowRotate, kRowUndo };

constexpr Rect rowRect(int row, std::int32_t x, std::int32_t w)
{
    return { x, kRowsY + row * kRowStep, w, kRowStep };
}
constexpr Rect kSymmetryRect = rowRect(kRowSymmetry, kInnerX, kInnerW);
constexpr Rect kMirrorRect = rowRect(kRowMirror, kInnerX, kHalfW);
constexpr Rect kFlipRect = rowRect(kRowMirror, kInnerX + kHalfW, kHalfW);
constexpr Rect kUndoRect = rowRect(kRowUndo, kInnerX, kHalfW);
constexpr Rect kClearRect = rowRect(kRowUndo, kInnerX + kHalfW, kHalfW);
constexpr Rect lessRect(int row) { return rowRect(row, kInnerRight - 2 * kStepW - kValueW, kStepW); }
constexpr Rect moreRect(int row) { return rowRect(row, kInnerRight - kStepW, kStepW); }
static_assert(kRowsY + (kRowUndo + 1) * kRowStep <= kPanel.y + kPanel.h, "the rows end within the panel");

bool s_open = false;
bool s_autoOpened = false;
Mode s_mode = Mode::Edit;

// Guest memory of the editor's own, made once: items, texts, a colour each way.
struct GuestSide
{
    x86::reg32 text = 0;                  // 256 bytes, the text drawn now
    x86::reg32 title = 0;
    x86::reg32 wheel = 0;                 // a [colorwheel] item
    x86::reg32 rgb = 0, hsv = 0;          // four dwords each
    x86::reg32 buttons[kCommands] = {};   // [button] items
};
GuestSide s_guest;

Category s_category = Category::Strip;
int s_scrollRow = 0;
int s_selectedCatIdx = 0;   // index into vinylCatalog()
float s_color[3] = { 0.94f, 0.94f, 0.92f };
bool s_symmetry = true;
bool s_mirrorX = false;
bool s_flipY = false;
float s_scale = 0.55f;      // normal decals: uniform scale; strips: width only
float s_angle = 0.0f;       // radians

std::vector<std::string> s_sets;   // the saved sets, as Load opened
int s_setScroll = 0;
std::string s_name;                // the name typed for Save
std::string s_message;             // under the panel's header

HoverTarget s_hover;
std::int32_t s_lastMouseX = -1;
std::int32_t s_lastMouseY = -1;
bool s_lastHitOk = false;
float s_lastHitPos[3] = { 0.0f, 0.25f, 0.0f };
float s_lastHitNormal[3] = { 0.0f, 1.0f, 0.0f };

/* What of the screen the editor has changed, to put back: the title's text and
 * the car's place. */
struct Screen
{
    x86::reg32 title = 0, titleText = 0;
    x86::reg32 model = 0;
    float modelX = 0.0f, modelZ = 0.0f;
    float slid = 0.0f;                    // 0 where the game has the car, 1 where the editor does
    Uint64 lastNs = 0;
};
Screen s_screen;

// Cross-thread input queues from desktopMouseWatch
std::atomic<int> s_pendingWheelTicks{ 0 };
std::atomic<int> s_pendingWheelShiftTicks{ 0 };
std::atomic<bool> s_pendingRightClick{ false };
/* The game makes an Up or Down key of each notch of the wheel as well: those
 * that come this soon after one are not the keyboard's. */
constexpr Uint64 kWheelKeyMs = 250;
std::atomic<Uint64> s_wheelAt{ 0 };

// Cached premultiplied RGBA atlas for the decals' pictures
bool s_atlasArtTried = false;
std::shared_ptr<OverlayArt> s_atlasArt;

const std::shared_ptr<OverlayArt>& ensureVinylOverlayArt()
{
    if (!s_atlasArtTried)
    {
        s_atlasArtTried = true;
        std::string path;
        if (const char* base = SDL_GetBasePath())
            path = std::string(base) + "assets/vinyls/vinyl-atlas.png";
        SDL_Surface* loaded = path.empty() ? nullptr : SDL_LoadPNG(path.c_str());
        if (!loaded)
            loaded = SDL_LoadPNG("assets/vinyls/vinyl-atlas.png");
        if (loaded)
        {
            SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
            SDL_DestroySurface(loaded);
            if (rgba)
            {
                auto art = std::make_shared<OverlayArt>();
                art->iconW = rgba->w;
                art->iconH = rgba->h;
                art->icon.resize(std::size_t(rgba->w) * std::size_t(rgba->h) * 4);
                for (int y = 0; y < rgba->h; ++y)
                {
                    const auto* src = static_cast<const std::uint8_t*>(rgba->pixels) + std::size_t(y) * std::size_t(rgba->pitch);
                    auto* dst = art->icon.data() + std::size_t(y) * std::size_t(rgba->w) * 4;
                    for (int x = 0; x < rgba->w; ++x)
                    {
                        const unsigned a = src[x * 4 + 3];
                        dst[x * 4 + 0] = std::uint8_t((unsigned(src[x * 4 + 0]) * a + 127u) / 255u);
                        dst[x * 4 + 1] = std::uint8_t((unsigned(src[x * 4 + 1]) * a + 127u) / 255u);
                        dst[x * 4 + 2] = std::uint8_t((unsigned(src[x * 4 + 2]) * a + 127u) / 255u);
                        dst[x * 4 + 3] = std::uint8_t(a);
                    }
                }
                SDL_DestroySurface(rgba);
                s_atlasArt = std::move(art);
                SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                            "[VINYL] Loaded preview grid atlas (%dx%d)", s_atlasArt->iconW, s_atlasArt->iconH);
            }
        }
        else
        {
            SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[VINYL] Could not load preview grid atlas: %s", SDL_GetError());
        }
    }
    return s_atlasArt;
}

std::vector<int> filteredCatalogIndices(Category cat)
{
    const auto& all = vinylCatalog();
    const char* wanted = (cat == Category::Strip) ? "strip" : (cat == Category::Mono ? "mono" : "color");
    std::vector<int> out;
    out.reserve(all.size());
    for (std::size_t i = 0; i < all.size(); ++i)
        if (all[i].category == wanted)
            out.push_back(int(i));
    return out;
}

bool isCarScreenMenu(const Guest& guest, x86::reg32 menu)
{
    if (!menu)
        return false;
    const x86::reg32 name = guest.dword(menu + fe::menu::kName);
    if (!name)
        return false;
    return guest.holds(name, "car1") || guest.holds(name, "car2");
}

constexpr x86::reg32 kMostItems = 2000;

/* Whether a list of the screen is open, or its custom colour window: they come
 * down over the Vinyl row, and a click there is theirs. */
bool listIsOpen(const Guest& guest, x86::reg32 menu)
{
    constexpr std::uint8_t kOpen = 0x04;
    for (x86::reg32 index = guest.word(menu + fe::menu::kFirstItem); index < kMostItems; ++index)
    {
        const x86::reg32 item = fe::item::kTable + index * fe::item::kSize;
        const std::uint32_t type = guest.dword(item + fe::item::kType);
        if (type == 0)
            break;
        const std::uint8_t flags = guest.byte(item + fe::item::kFlags);
        if ((type == kTypeCascade || type == kTypeDroplist || type == kTypeColourSelect || type == kTypeColourWheel)
            && (flags & kOpen) != 0 && (flags & fe::item::kHidden) == 0)
            return true;
    }
    return false;
}

/* The screen's item with this codelink, 0 for none. */
x86::reg32 itemNamed(const Guest& guest, x86::reg32 menu, const char* codelink)
{
    for (x86::reg32 index = guest.word(menu + fe::menu::kFirstItem); index < kMostItems; ++index)
    {
        const x86::reg32 item = fe::item::kTable + index * fe::item::kSize;
        if (guest.dword(item + fe::item::kType) == 0)
            break;
        const x86::reg32 name = guest.dword(item + fe::item::kCodelink);
        if (name != 0 && guest.holds(name, codelink))
            return item;
    }
    return 0;
}

void putString(Guest& guest, x86::reg32 to, const char* text, std::size_t size)
{
    std::size_t i = 0;
    for (; i + 1 < size && text[i]; ++i)
        guest.setByte(to + x86::reg32(i), std::uint8_t(text[i]));
    guest.setByte(to + x86::reg32(i), 0);
}

void drawStr(Guest& guest, const char* text, std::int32_t x, std::int32_t y, std::uint32_t align, std::uint32_t color)
{
    putString(guest, s_guest.text, text, 256);
    guest.call(kDrawText, fe::args({ s_guest.text, x86::reg32(x), x86::reg32(y), kFont }, { align, color }));
}

void fillRect(Guest& guest, const Rect& r, std::uint32_t argb)
{
    guest.call(kFillRect, fe::args({ x86::reg32(r.x), x86::reg32(r.y), x86::reg32(r.w), x86::reg32(r.h) }, { argb }));
}

/* A line one pixel high that fades out to the right, as the game's round a
 * chosen row. */
void fadeLine(Guest& guest, std::int32_t x, std::int32_t y, std::int32_t w, std::uint32_t argb)
{
    const std::uint32_t gone = argb & kFade;
    guest.call(kShadedBox, fe::args({ x86::reg32(x), x86::reg32(y), x86::reg32(w), 1 }, { argb, gone, gone, argb }));
}

void frame(Guest& guest, const Rect& r, std::uint32_t argb)
{
    fillRect(guest, { r.x, r.y, r.w, 1 }, argb);
    fillRect(guest, { r.x, r.y + r.h - 1, r.w, 1 }, argb);
    fillRect(guest, { r.x, r.y + 1, 1, r.h - 2 }, argb);
    fillRect(guest, { r.x + r.w - 1, r.y + 1, 1, r.h - 2 }, argb);
}

void playSound(Guest& guest, std::uint32_t sound, std::uint32_t volume)
{
    guest.call(kPlaySound, fe::args({ sound, volume }));
}

std::uint32_t argbOf(const float (&rgb)[3])
{
    std::uint32_t argb = 0xff;
    for (float channel : rgb)
        argb = argb << 8 | std::uint32_t(std::lround(std::clamp(channel, 0.0f, 1.0f) * 255.0f));
    return argb;
}

float lumaOf(const float (&rgb)[3])
{
    return 0.299f * rgb[0] + 0.587f * rgb[1] + 0.114f * rgb[2];
}

/* ---------------------------------------------------------------------------
 * The game's own widgets
 * ------------------------------------------------------------------------- */

bool makeGuestSide(Guest& guest)
{
    if (s_guest.text)
        return true;
    constexpr x86::reg32 kText = 256, kTitle = 32, kColour = 16, kLabel = 16;
    constexpr x86::reg32 kBytes = kText + kTitle + 2 * kColour + kCommands * (fe::item::kSize + kLabel) + fe::item::kSize;
    x86::reg32 at = guest.call(kMalloc, fe::args({ kBytes }));
    if (!at)
        return false;
    for (x86::reg32 i = 0; i < kBytes; ++i)
        guest.setByte(at + i, 0);
    auto take = [&](x86::reg32 bytes) {
        const x86::reg32 here = at;
        at += bytes;
        return here;
    };
    s_guest.text = take(kText);
    s_guest.title = take(kTitle);
    putString(guest, s_guest.title, "Vinyls", kTitle);
    s_guest.rgb = take(kColour);
    s_guest.hsv = take(kColour);
    s_guest.wheel = take(fe::item::kSize);
    guest.setDword(s_guest.wheel + fe::item::kType, kTypeColourWheel);
    auto place = [&](x86::reg32 y, x86::reg32 x, x86::reg32 w, x86::reg32 h, const Rect& r) {
        guest.setWord(s_guest.wheel + y, std::uint16_t(r.y));
        guest.setWord(s_guest.wheel + x, std::uint16_t(r.x));
        guest.setWord(s_guest.wheel + w, std::uint16_t(r.w));
        guest.setWord(s_guest.wheel + h, std::uint16_t(r.h));
    };
    place(wheel::kConeY, wheel::kConeX, wheel::kConeW, wheel::kConeH, kCone);
    place(wheel::kHueY, wheel::kHueX, wheel::kHueW, wheel::kHueH, kHue);
    static const char* const kLabels[kCommands] = { "Save...", "Load...", "Done" };
    for (int i = 0; i < kCommands; ++i)
    {
        const x86::reg32 label = take(kLabel), item = take(fe::item::kSize);
        putString(guest, label, kLabels[i], kLabel);
        guest.setDword(item + fe::item::kType, kTypeButton);
        guest.setDword(item + fe::item::kText, label);
        guest.setDword(item + button::kKind, button::kKinds[i]);
        s_guest.buttons[i] = item;
    }
    return true;
}

Rect commandRect(const Guest& guest, int command)
{
    const x86::reg32 item = s_guest.buttons[command];
    auto field = [&](x86::reg32 at) { return std::int32_t(std::int16_t(guest.word(item + at))); };
    return { field(button::kLeft), field(button::kTop), field(button::kWidth), field(button::kHeight) };
}

/* The colour into the wheel's item, and out of it. */
void colourToWheel(Guest& guest)
{
    for (int i = 0; i < 3; ++i)
        guest.setDword(s_guest.rgb + 4 * x86::reg32(i), std::uint32_t(std::lround(s_color[i] * 255.0f)));
    guest.setDword(s_guest.rgb + 12, 0xff);
    guest.call(wheel::kFromRgb, fe::args({ s_guest.rgb, s_guest.hsv }));
    for (x86::reg32 i = 0; i < 3; ++i)
        guest.setDword(s_guest.wheel + wheel::kColour + 4 * i, guest.dword(s_guest.hsv + 4 * i));
    guest.setDword(s_guest.wheel + wheel::kColour + 12, 0xff);
}

void colourFromWheel(Guest& guest)
{
    guest.call(wheel::kToRgb, fe::args({ s_guest.wheel + wheel::kColour, s_guest.rgb }));
    for (int i = 0; i < 3; ++i)
        s_color[i] = float(guest.dword(s_guest.rgb + 4 * x86::reg32(i)) & 0xff) / 255.0f;
}

void drawWheel(Guest& guest)
{
    const bool shade = (guest.byte(kDisplayFlags) & 2) != 0;
    if (shade)
        guest.call(kSetState, fe::args({ wheel::kStateShade, 1 }));
    guest.call(wheel::kDrawCone, fe::args({ s_guest.wheel }));
    if (shade)
        guest.call(kSetState, fe::args({ wheel::kStateShade, 0 }));
    guest.call(wheel::kDrawHue, fe::args({ s_guest.wheel }));
    guest.call(wheel::kDrawMarks, fe::args({ s_guest.wheel }));
}

/* ---------------------------------------------------------------------------
 * The screen behind: its title and its car
 * ------------------------------------------------------------------------- */

void takeScreen(Guest& guest, x86::reg32 menu)
{
    if (!s_screen.title)
    {
        s_screen.title = itemNamed(guest, menu, "playerCarTitle");
        if (s_screen.title)
        {
            s_screen.titleText = guest.dword(s_screen.title + fe::item::kText);
            guest.setDword(s_screen.title + fe::item::kText, s_guest.title);
        }
    }
    if (!s_screen.model)
    {
        s_screen.model = itemNamed(guest, menu, "CAR_SELECT_OBJ3DP1");
        if (!s_screen.model)
            s_screen.model = itemNamed(guest, menu, "CAR_SELECT_OBJ3DP2");
        if (s_screen.model)
        {
            s_screen.modelX = guest.floatAt(s_screen.model + kModelX);
            s_screen.modelZ = guest.floatAt(s_screen.model + kModelZ);
            s_screen.slid = 0.0f;
            s_screen.lastNs = 0;
        }
    }
}

void giveTitleBack(Guest& guest)
{
    if (s_screen.title)
        guest.setDword(s_screen.title + fe::item::kText, s_screen.titleText);
    s_screen.title = 0;
}

void placeCar(Guest& guest)
{
    const float t = s_screen.slid * s_screen.slid * (3.0f - 2.0f * s_screen.slid);
    guest.setFloat(s_screen.model + kModelX, s_screen.modelX + (kEditCarX - s_screen.modelX) * t);
    guest.setFloat(s_screen.model + kModelZ, s_screen.modelZ + (kEditCarZ - s_screen.modelZ) * t);
}

/* Each frame: the car on its way to the editor's place, or back. */
void slideCar(Guest& guest)
{
    if (!s_screen.model)
        return;
    const Uint64 now = SDL_GetTicksNS();
    const float step = s_screen.lastNs ? float(now - s_screen.lastNs) / float(SDL_NS_PER_SECOND) / kCarSlideSeconds : 0.0f;
    s_screen.lastNs = now;
    s_screen.slid = std::clamp(s_screen.slid + (s_open ? step : -step), 0.0f, 1.0f);
    placeCar(guest);
    if (!s_open && s_screen.slid <= 0.0f)
        s_screen.model = 0;
}

/* ---------------------------------------------------------------------------
 * The panel's places
 * ------------------------------------------------------------------------- */

const Grid& currentGrid()
{
    return s_category == Category::Strip ? kStripGrid : kDecalGrid;
}

Rect cellRect(const Grid& grid, int row, int col)
{
    return { kInnerX + col * (grid.cellW + kCellGap), kListY + row * (grid.cellH + kCellGap), grid.cellW, grid.cellH };
}

Rect swatchRect(int index)
{
    return { kSwatchX + index % kSwatchCols * (kSwatchW + kSwatchGap),
             kColourY + index / kSwatchCols * (kSwatchH + kSwatchGap), kSwatchW, kSwatchH };
}

Rect tabRect(int tab)
{
    return { kInnerX + tab * kTabW, kTabY, kTabW, kTextH + 2 };
}

Rect setRect(int row)
{
    return { kInnerX, kSetsY + row * kRowStep, kInnerW, kRowStep };
}

/* A list `total` long shown `shown` at a time, moved by `by` rows. */
int scrolled(int at, int by, int total, int shown)
{
    return std::clamp(at + by, 0, std::max(0, total - shown));
}

int gridRows(std::size_t count, const Grid& grid)
{
    return (int(count) + grid.cols - 1) / grid.cols;
}

void scrollPanel(int by)
{
    if (s_mode == Mode::Load)
        s_setScroll = scrolled(s_setScroll, by, int(s_sets.size()), kSetRows);
    else if (s_mode == Mode::Edit)
        s_scrollRow = scrolled(s_scrollRow, by, gridRows(filteredCatalogIndices(s_category).size(), currentGrid()),
                               currentGrid().rows);
}

const VinylCatalogEntry* selectedEntry()
{
    const auto& cat = vinylCatalog();
    if (cat.empty())
        return nullptr;
    return &cat[std::size_t(std::clamp(s_selectedCatIdx, 0, int(cat.size()) - 1))];
}

bool selectionTintable()
{
    const VinylCatalogEntry* selected = selectedEntry();
    return selected && selected->tintable;
}

void ensureSelectionInCategory()
{
    const std::vector<int> list = filteredCatalogIndices(s_category);
    if (list.empty() || std::find(list.begin(), list.end(), s_selectedCatIdx) != list.end())
        return;
    s_selectedCatIdx = list[0];
    s_scrollRow = 0;
}

/* Over the editor's own part of the screen, where a click is not the car's. */
bool overEditor(const Guest& guest, std::int32_t mx, std::int32_t my)
{
    if (kPanel.holds(mx, my))
        return true;
    for (int i = 0; i < kCommands; ++i)
        if (commandRect(guest, i).holds(mx, my))
            return true;
    return false;
}

HoverTarget hitTest(const Guest& guest, std::int32_t mx, std::int32_t my)
{
    for (int i = 0; i < kCommands; ++i)
        if (commandRect(guest, i).holds(mx, my))
            return { HoverKind::Command, i };
    if (s_mode == Mode::Load)
    {
        for (int r = 0; r < kSetRows && s_setScroll + r < int(s_sets.size()); ++r)
            if (setRect(r).holds(mx, my))
                return { HoverKind::Set, s_setScroll + r };
        return {};
    }
    if (s_mode == Mode::Save)
        return {};
    for (int t = 0; t < kTabs; ++t)
        if (tabRect(t).holds(mx, my))
            return { HoverKind::Tab, t };
    const Grid& grid = currentGrid();
    const std::vector<int> list = filteredCatalogIndices(s_category);
    for (int r = 0; r < grid.rows; ++r)
        for (int c = 0; c < grid.cols; ++c)
        {
            const std::size_t at = std::size_t((s_scrollRow + r) * grid.cols + c);
            if (at < list.size() && cellRect(grid, r, c).holds(mx, my))
                return { HoverKind::Item, list[at] };
        }
    if (selectionTintable())
    {
        if (kHue.holds(mx, my))
            return { HoverKind::Hue, 0 };
        if (kCone.holds(mx, my))
            return { HoverKind::Cone, 0 };
        for (int i = 0; i < kVinylColorCount; ++i)
            if (swatchRect(i).holds(mx, my))
                return { HoverKind::Swatch, i };
    }
    const std::pair<Rect, HoverKind> rows[] = {
        { kSymmetryRect, HoverKind::Symmetry },         { kMirrorRect, HoverKind::Mirror },
        { kFlipRect, HoverKind::Flip },                 { lessRect(kRowScale), HoverKind::ScaleLess },
        { moreRect(kRowScale), HoverKind::ScaleMore },  { lessRect(kRowRotate), HoverKind::RotMinus },
        { moreRect(kRowRotate), HoverKind::RotPlus },   { kUndoRect, HoverKind::Undo },
        { kClearRect, HoverKind::Clear },
    };
    for (const auto& row : rows)
        if (row.first.holds(mx, my))
            return { row.second, 0 };
    return {};
}

/* ---------------------------------------------------------------------------
 * The decal in hand
 * ------------------------------------------------------------------------- */

PlacedVinyl makeBrushLayer(const float pos[3], const float normal[3])
{
    PlacedVinyl pv;
    pv.catalogIndex = std::clamp(s_selectedCatIdx, 0, std::max(0, int(vinylCatalog().size()) - 1));
    std::copy(pos, pos + 3, pv.pos);
    std::copy(normal, normal + 3, pv.normal);
    pv.scale = s_scale;
    pv.angle = s_angle;
    std::copy(s_color, s_color + 3, pv.color);
    pv.symmetry = s_symmetry;
    pv.mirrorX = s_mirrorX;
    pv.flipY = s_flipY;
    return pv;
}

void turnBy(float steps)
{
    s_angle += steps * kRotStepRad;
    while (s_angle > kPi) s_angle -= 2.0f * kPi;
    while (s_angle < -kPi) s_angle += 2.0f * kPi;
}

void scaleBy(float steps)
{
    s_scale = std::clamp(s_scale + steps * kScaleStep, kScaleLeast, kScaleMost);
}

bool wheelHeld(const Guest& guest)
{
    return guest.word(s_guest.wheel + wheel::kHeld) != 0;
}

/* Ctrl held, or a drag it began still going: the mouse is the car's. */
bool turningCar(const Guest& guest)
{
    return (SDL_GetModState() & SDL_KMOD_CTRL) != 0
           || (s_screen.model != 0 && guest.byte(s_screen.model + kModelHeld) != 0);
}

void updateGhostFromCursor(Guest& guest, std::int32_t mx, std::int32_t my)
{
    s_lastHitOk = false;
    float hitPos[3], hitNormal[3];
    if (!s_open || s_mode != Mode::Edit || currentVinylCarIsCop() || vinylCatalog().empty() || wheelHeld(guest)
        || turningCar(guest) || overEditor(guest, mx, my) || !pickCarSurfaceAtMenuPoint(guest.app(), float(mx), float(my), hitPos, hitNormal))
    {
        setVinylGhostPreview(nullptr);
        return;
    }
    s_lastHitOk = true;
    std::memcpy(s_lastHitPos, hitPos, sizeof hitPos);
    std::memcpy(s_lastHitNormal, hitNormal, sizeof hitNormal);
    const PlacedVinyl ghost = makeBrushLayer(hitPos, hitNormal);
    setVinylGhostPreview(&ghost);
}

void dropPendingMouse()
{
    s_pendingWheelTicks.store(0);
    s_pendingWheelShiftTicks.store(0);
    s_pendingRightClick.store(false);
}

/* The wheel and the right button since the last frame: over the panel the
 * wheel is the list's, anywhere else the decal's. */
void consumePendingMouseActions(Guest& guest, std::int32_t mx, std::int32_t my)
{
    const bool overPanel = overEditor(guest, mx, my);
    const int turned = s_pendingWheelTicks.exchange(0);
    const int turnedShift = s_pendingWheelShiftTicks.exchange(0);
    const bool rightClick = s_pendingRightClick.exchange(false);

    if (overPanel)
    {
        if (turned != 0)
            scrollPanel(-turned);
        return;
    }
    if (s_mode != Mode::Edit)
        return;
    if (turned != 0)
        scaleBy(float(turned));
    if (turnedShift != 0)
        turnBy(float(turnedShift));
    if (rightClick)
    {
        if (s_lastHitOk)
            removeCarVinylLayerAt(s_lastHitPos, s_lastHitNormal);
        else
            undoCarVinyls();
        playSound(guest, kSoundBack, kVolumeFull);
    }
}

/* ---------------------------------------------------------------------------
 * Save and Load
 * ------------------------------------------------------------------------- */

void setMode(Mode mode)
{
    s_mode = mode;
    s_message.clear();
    s_hover = {};
}

/* The car's name and the first number free. */
std::string freeSetName()
{
    std::string car;
    for (char c : currentVinylCarFolder())
        if (vinylSetNameChar(c) && car.size() < kVinylSetNameLength - 4)
            car.push_back(c);
    if (car.empty())
        car = "car";
    for (int number = 1; number < 1000; ++number)
    {
        const std::string name = car + " " + std::to_string(number);
        if (!vinylSetExists(name))
            return name;
    }
    return car;
}

void openSave(Guest& guest)
{
    if (currentCarVinylLayers().empty())
    {
        playSound(guest, kSoundBack, kVolumeFull);
        return;
    }
    setMode(Mode::Save);
    s_name = freeSetName();
    playSound(guest, kSoundEnter, kVolumeFull);
}

void openLoad(Guest& guest)
{
    setMode(Mode::Load);
    s_sets = vinylSetNames();
    s_setScroll = 0;
    playSound(guest, kSoundEnter, kVolumeFull);
}

/* Enter, or Save again: the set written, a name already there asked for twice. */
void saveNamed(Guest& guest)
{
    static const char* const kReplace = "Name in use. Enter replaces it.";
    while (!s_name.empty() && s_name.back() == ' ')
        s_name.pop_back();
    if (vinylSetExists(s_name) && s_message != kReplace)
    {
        s_message = kReplace;
        playSound(guest, kSoundMove, kVolumeFull);
        return;
    }
    if (saveVinylSet(s_name))
    {
        playSound(guest, kSoundEnter, kVolumeFull);
        setMode(Mode::Edit);
        return;
    }
    s_message = s_name.empty() ? "Type a name first." : "It could not be saved.";
    playSound(guest, kSoundBack, kVolumeFull);
}

void typeName(Guest& guest, std::uint16_t key)
{
    if (key == kKeyBackspace && !s_name.empty())
        s_name.pop_back();
    else if (key < 0x80 && vinylSetNameChar(char(key)) && s_name.size() < kVinylSetNameLength
             && !(key == ' ' && s_name.empty()))
        s_name.push_back(char(key));
    else
        return;
    s_message.clear();
    playSound(guest, kSoundMove, kVolumeTick);
}

void loadSet(Guest& guest, int index)
{
    if (index < 0 || index >= int(s_sets.size()))
        return;
    int skipped = 0;
    const bool loaded = loadVinylSet(s_sets[std::size_t(index)], skipped);
    s_message = !loaded ? "It could not be read." : skipped > 0 ? std::to_string(skipped) + " decals not found" : "";
    playSound(guest, loaded ? kSoundEnter : kSoundBack, kVolumeFull);
}

/* ---------------------------------------------------------------------------
 * Drawing
 * ------------------------------------------------------------------------- */

void drawScroll(Guest& guest, std::int32_t y, std::int32_t h, int at, int total, int shown)
{
    if (total <= shown)
        return;
    const std::int32_t thumb = std::max<std::int32_t>(12, h * shown / total);
    fillRect(guest, { kInnerRight - kScrollW, y, kScrollW, h }, (kLineBlue & kFade) | 0x40000000u);
    fillRect(guest, { kInnerRight - kScrollW, y + (h - thumb) * at / (total - shown), kScrollW, thumb }, kLineBlue);
}

void drawTabs(Guest& guest)
{
    static const char* const kNames[kTabs] = { "Strips", "Mono", "Color" };
    for (int t = 0; t < kTabs; ++t)
    {
        const Rect r = tabRect(t);
        const bool lit = int(s_category) == t || s_hover == HoverTarget{ HoverKind::Tab, t };
        drawStr(guest, kNames[t], r.x + r.w / 2, r.y, kAlignCentre, lit ? kTextYellow : kTextBlue);
    }
    fadeLine(guest, kInnerX, kListY - 5, kInnerW, kLineBlue);
}

/* The decals: their pictures on the panel itself, the chosen one between the
 * game's two gold lines and the one under the pointer lit. */
void drawDecals(Guest& guest)
{
    const std::vector<int> list = filteredCatalogIndices(s_category);
    const Grid& grid = currentGrid();
    const auto& cat = vinylCatalog();
    const bool dark = lumaOf(s_color) < kDarkLuma;
    s_scrollRow = scrolled(s_scrollRow, 0, gridRows(list.size(), grid), grid.rows);

    const std::shared_ptr<OverlayArt>& art = ensureVinylOverlayArt();
    auto pictures = std::make_shared<Overlay>();
    pictures->art = art;
    for (int r = 0; r < grid.rows; ++r)
        for (int c = 0; c < grid.cols; ++c)
        {
            const std::size_t at = std::size_t((s_scrollRow + r) * grid.cols + c);
            if (at >= list.size())
                break;
            const int index = list[at];
            const VinylCatalogEntry& e = cat[std::size_t(index)];
            const Rect cell = cellRect(grid, r, c);
            if (e.tintable && dark)
                fillRect(guest, cell, kDarkTintLight);
            if (s_hover == HoverTarget{ HoverKind::Item, index })
                fillRect(guest, cell, kHoverLight);
            if (index == s_selectedCatIdx)
            {
                fadeLine(guest, cell.x, cell.y, cell.w, kLineGold);
                fadeLine(guest, cell.x, cell.y + cell.h - 1, cell.w, kLineGold);
            }
            const float aspect = std::max(e.aspect, 0.1f);
            const float mostW = float(cell.w) - 2.0f * kPictureInset, mostH = float(cell.h) - 2.0f * kPictureInset;
            const float w = std::min(mostW, mostH * aspect);
            const float h = std::clamp(w / aspect, std::min(kPictureLeast, mostH), mostH);
            OverlayQuad q;
            q.x0 = float(cell.x) + (float(cell.w) - w) * 0.5f;
            q.y0 = float(cell.y) + (float(cell.h) - h) * 0.5f;
            q.x1 = q.x0 + w;
            q.y1 = q.y0 + h;
            q.u0 = e.uvRect[0];
            q.v0 = e.uvRect[1];
            q.u1 = e.uvRect[2];
            q.v1 = e.uvRect[3];
            q.r = e.tintable ? s_color[0] : 1.0f;
            q.g = e.tintable ? s_color[1] : 1.0f;
            q.b = e.tintable ? s_color[2] : 1.0f;
            q.a = 1.0f;
            q.kind = OverlayQuad::Icon;
            pictures->quads.push_back(q);
        }
    if (art && !pictures->quads.empty())
        win32::glide2x::overlayInFrame(OverlayVinylMenu, std::move(pictures));
    drawScroll(guest, kListY, kListH, s_scrollRow, gridRows(list.size(), grid), grid.rows);

    // The one under the pointer by name, else the one chosen.
    const int named = s_hover.kind == HoverKind::Item ? s_hover.index : s_selectedCatIdx;
    const auto place = std::find(list.begin(), list.end(), named);
    if (place == list.end())
        return;
    char count[24];
    SDL_snprintf(count, sizeof count, "%d/%d", int(place - list.begin()) + 1, int(list.size()));
    const std::string& name = cat[std::size_t(named)].name;
    drawStr(guest, name.size() <= kNameLength ? name.c_str() : "Imported", kInnerX, kNameY, kAlignLeft, kTextYellow);
    drawStr(guest, count, kInnerRight, kNameY, kAlignRight, kTextBlue);
}

void drawColour(Guest& guest)
{
    fadeLine(guest, kInnerX, kColourY - 5, kInnerW, kLineBlue);
    if (!selectionTintable())
    {
        drawStr(guest, "Own colors", kInnerX, kColourY + (kColourH - kTextH) / 2, kAlignLeft, kTextDim);
        return;
    }
    drawWheel(guest);
    const std::uint32_t chosen = argbOf(s_color);
    for (int i = 0; i < kVinylColorCount; ++i)
    {
        float rgb[3];
        vinylColorRgb(i, rgb);
        const Rect r = swatchRect(i);
        const std::uint32_t argb = argbOf(rgb);
        fillRect(guest, r, argb);
        if (argb == chosen || s_hover == HoverTarget{ HoverKind::Swatch, i })
            frame(guest, { r.x - 1, r.y - 1, r.w + 2, r.h + 2 }, kTextYellow);
    }
}

/* A row's name on the left and its value on the right, as the screens' own. */
void drawChoice(Guest& guest, const Rect& r, const char* label, const char* value, HoverKind kind)
{
    drawStr(guest, label, r.x, r.y, kAlignLeft, s_hover.kind == kind ? kTextYellow : kTextBlue);
    drawStr(guest, value, r.x + r.w == kInnerRight ? kInnerRight : r.x + r.w - kHalfGap, r.y, kAlignRight, kTextYellow);
}

void drawStepper(Guest& guest, int row, const char* label, const char* value, HoverKind less, HoverKind more)
{
    const Rect l = lessRect(row), m = moreRect(row);
    drawStr(guest, label, kInnerX, l.y, kAlignLeft, kTextBlue);
    drawStr(guest, "<", l.x + l.w / 2, l.y, kAlignCentre, s_hover.kind == less ? kTextYellow : kTextBlue);
    drawStr(guest, value, (l.x + l.w + m.x) / 2, l.y, kAlignCentre, kTextYellow);
    drawStr(guest, ">", m.x + m.w / 2, m.y, kAlignCentre, s_hover.kind == more ? kTextYellow : kTextBlue);
}

void drawSettings(Guest& guest)
{
    fadeLine(guest, kInnerX, kRowsY - 5, kInnerW, kLineBlue);
    drawChoice(guest, kSymmetryRect, "Symmetry", s_symmetry ? "On" : "Off", HoverKind::Symmetry);
    drawChoice(guest, kMirrorRect, "Mirror", s_mirrorX ? "On" : "Off", HoverKind::Mirror);
    drawChoice(guest, kFlipRect, "Flip", s_flipY ? "On" : "Off", HoverKind::Flip);

    char value[16];
    const VinylCatalogEntry* selected = selectedEntry();
    SDL_snprintf(value, sizeof value, "%d%%", int(std::lround(s_scale * 100.0f)));
    drawStepper(guest, kRowScale, selected && selected->strip ? "Width" : "Size", value, HoverKind::ScaleLess,
                HoverKind::ScaleMore);
    SDL_snprintf(value, sizeof value, "%d", int(std::lround(s_angle * (180.0f / kPi))));
    drawStepper(guest, kRowRotate, "Rotation", value, HoverKind::RotMinus, HoverKind::RotPlus);

    const std::size_t placed = currentCarVinylLayers().size();
    char clear[24];
    SDL_snprintf(clear, sizeof clear, "Clear (%d)", int(placed));
    drawStr(guest, "Undo", kUndoRect.x, kUndoRect.y, kAlignLeft,
            !canUndoCarVinyls() ? kTextDim : s_hover.kind == HoverKind::Undo ? kTextYellow : kTextBlue);
    drawStr(guest, clear, kInnerRight, kClearRect.y, kAlignRight,
            placed == 0 ? kTextDim : s_hover.kind == HoverKind::Clear ? kTextYellow : kTextBlue);
}

void drawHeader(Guest& guest, const char* text)
{
    drawStr(guest, text, kInnerX, kTabY, kAlignLeft, kTextYellow);
    fadeLine(guest, kInnerX, kListY - 5, kInnerW, kLineBlue);
}

void drawSets(Guest& guest)
{
    drawHeader(guest, "Load vinyls");
    if (s_sets.empty())
        drawStr(guest, "None saved yet", kInnerX, kSetsY, kAlignLeft, kTextDim);
    for (int r = 0; r < kSetRows && s_setScroll + r < int(s_sets.size()); ++r)
    {
        const Rect row = setRect(r);
        const int index = s_setScroll + r;
        const bool lit = s_hover == HoverTarget{ HoverKind::Set, index };
        drawStr(guest, s_sets[std::size_t(index)].c_str(), row.x, row.y, kAlignLeft, lit ? kTextYellow : kTextBlue);
    }
    drawScroll(guest, kSetsY, kSetRows * kRowStep, s_setScroll, int(s_sets.size()), kSetRows);
    if (!s_message.empty())
        drawStr(guest, s_message.c_str(), kInnerX, kPanel.y + kPanel.h - kTextH - 4, kAlignLeft, kTextYellow);
}

void drawSave(Guest& guest)
{
    drawHeader(guest, "Save vinyls as");
    constexpr Uint64 kBlinkMs = 500;
    const bool caret = SDL_GetTicks() / kBlinkMs % 2 == 0;
    drawStr(guest, (s_name + (caret ? "_" : "")).c_str(), kInnerX, kSaveY, kAlignLeft, kTextYellow);
    fadeLine(guest, kInnerX, kSaveY + kTextH + 1, kInnerW, kLineGold);
    // A message, or what the keys do; the panel is narrow, so in short lines.
    const std::int32_t y = kSaveY + kTextH + 10;
    if (s_message.empty())
    {
        drawStr(guest, "Enter: save", kInnerX, y, kAlignLeft, kTextBlue);
        drawStr(guest, "Esc: back", kInnerX, y + kRowStep, kAlignLeft, kTextBlue);
        return;
    }
    const std::size_t stop = s_message.find(". ");
    drawStr(guest, s_message.substr(0, stop == std::string::npos ? stop : stop + 1).c_str(), kInnerX, y, kAlignLeft,
            kTextYellow);
    if (stop != std::string::npos)
        drawStr(guest, s_message.c_str() + stop + 2, kInnerX, y + kRowStep, kAlignLeft, kTextYellow);
}

void drawHints(Guest& guest)
{
    static const char* const kLines[] = {
        "Click: place   Right click: remove",
        "Wheel: size   Shift+wheel: rotate",
        "Q/E: rotate   M: mirror   F: flip",
        "Ctrl+drag: turn the car",
    };
    std::int32_t y = kHintY;
    for (const char* line : kLines)
    {
        drawStr(guest, line, kHintX, y, kAlignLeft, kTextBlue);
        y += kHintStep;
    }
}

/* ---------------------------------------------------------------------------
 * Input
 * ------------------------------------------------------------------------- */

/* A colour's part held since a click on it, until the button is let go. */
void followWheel(Guest& guest)
{
    if (!wheelHeld(guest))
        return;
    if (guest.call(kMouseButton) == kKeyEnter)
    {
        guest.call(wheel::kFollowMouse, fe::args({ s_guest.wheel }));
        colourFromWheel(guest);
    }
    else
        guest.setWord(s_guest.wheel + wheel::kHeld, 0);
}

void holdWheel(Guest& guest, std::uint16_t part)
{
    guest.setWord(s_guest.wheel + wheel::kHeld, part);
    guest.call(wheel::kFollowMouse, fe::args({ s_guest.wheel }));
    colourFromWheel(guest);
}

void placeDecal(Guest& guest)
{
    if (s_mode != Mode::Edit || !s_lastHitOk)
        return;
    const bool placed = addCarVinylLayer(makeBrushLayer(s_lastHitPos, s_lastHitNormal));
    playSound(guest, placed ? kSoundEnter : kSoundBack, kVolumeFull);
}

void runCommand(Guest& guest, int command)
{
    switch (command)
    {
    case kSave:
        if (s_mode == Mode::Save)
            saveNamed(guest);
        else
            openSave(guest);
        break;
    case kLoad:
        if (s_mode == Mode::Load)
            setMode(Mode::Edit);
        else
            openLoad(guest);
        break;
    case kDone:
        playSound(guest, kSoundEnter, kVolumeFull);
        // From a list or a name, back to the decals first.
        if (s_mode != Mode::Edit)
            setMode(Mode::Edit);
        else
            closeVinylMenu(guest);
        break;
    default:
        break;
    }
}

void clickPanel(Guest& guest)
{
    std::uint32_t sound = kSoundEnter, volume = kVolumeFull;
    switch (s_hover.kind)
    {
    case HoverKind::Command:
        runCommand(guest, s_hover.index);
        return;
    case HoverKind::Set:
        loadSet(guest, s_hover.index);
        return;
    case HoverKind::Hue:
        holdWheel(guest, wheel::kHeldHue);
        return;
    case HoverKind::Cone:
        holdWheel(guest, wheel::kHeldCone);
        return;
    case HoverKind::Tab:
        s_category = Category(s_hover.index);
        s_scrollRow = 0;
        ensureSelectionInCategory();
        break;
    case HoverKind::Item:
        s_selectedCatIdx = s_hover.index;
        break;
    case HoverKind::Swatch:
        vinylColorRgb(s_hover.index, s_color);
        colourToWheel(guest);
        break;
    case HoverKind::Symmetry:
        s_symmetry = !s_symmetry;
        break;
    case HoverKind::Mirror:
        s_mirrorX = !s_mirrorX;
        break;
    case HoverKind::Flip:
        s_flipY = !s_flipY;
        break;
    case HoverKind::ScaleLess:
    case HoverKind::ScaleMore:
        scaleBy(s_hover.kind == HoverKind::ScaleMore ? 1.0f : -1.0f);
        sound = kSoundMove;
        volume = kVolumeTick;
        break;
    case HoverKind::RotMinus:
    case HoverKind::RotPlus:
        turnBy(s_hover.kind == HoverKind::RotPlus ? 1.0f : -1.0f);
        sound = kSoundMove;
        volume = kVolumeTick;
        break;
    case HoverKind::Undo:
        undoCarVinyls();
        sound = kSoundBack;
        break;
    case HoverKind::Clear:
        clearCarVinylLayers();
        sound = kSoundBack;
        break;
    default:
        return;
    }
    playSound(guest, sound, volume);
}

/* The keys of the decal in hand; false for any other. */
bool brushKey(std::uint16_t key)
{
    switch (key)
    {
    case 'q': case 'Q':
        turnBy(-1.0f);
        return true;
    case 'e': case 'E':
        turnBy(1.0f);
        return true;
    case 'm': case 'M': case 'h': case 'H':
        s_mirrorX = !s_mirrorX;
        return true;
    case 'f': case 'F': case 'v': case 'V':
        s_flipY = !s_flipY;
        return true;
    case '[':
        scaleBy(-1.0f);
        return true;
    case ']':
        scaleBy(1.0f);
        return true;
    default:
        return false;
    }
}

}  // namespace

void vinylMenuCarFrame(Guest& guest, x86::reg32 menu, const std::string& carFolder, bool isCop)
{
    if (!vinylsEnabled() || !isCarScreenMenu(guest, menu))
        return;
    setCurrentVinylCar(carFolder, isCop);
    if (isCop && s_open)
        closeVinylMenu(guest);
    slideCar(guest);
    if (isCop)
        return;
    syncVinylToRenderer();
    if (!s_autoOpened)
    {
        const char* env = SDL_getenv("NFS_VINYLS_OPEN_MENU");
        if (env && *env && SDL_strcmp(env, "0") != 0)
        {
            s_autoOpened = true;
            if (SDL_strcasecmp(env, "mono") == 0)
                s_category = Category::Mono;
            else if (SDL_strcasecmp(env, "color") == 0)
                s_category = Category::Color;
            else
                s_category = Category::Strip;
            openVinylMenu(guest);
        }
    }
    if (s_open)
        takeScreen(guest, menu);
}

bool vinylMenuIsOpen()
{
    return vinylsEnabled() && s_open && !currentVinylCarIsCop();
}

bool vinylMenuHasCar()
{
    return s_screen.model != 0;
}

bool vinylMenuHidesItem(Guest& guest, x86::reg32 item)
{
    if (!vinylMenuIsOpen())
        return false;
    const std::uint32_t type = guest.dword(item + fe::item::kType);
    return type == kTypeButton || type == kTypeCascade || type == kTypeColourSelect || type == kTypeColourWheel
           || type == kTypeDroplist;
}

bool vinylMenuTurnsCar(Guest& guest, x86::reg32 item)
{
    return vinylMenuIsOpen() && item == s_screen.model && (SDL_GetModState() & SDL_KMOD_CTRL) != 0 && !wheelHeld(guest)
           && !overEditor(guest, std::int32_t(guest.dword(kMouseX)), std::int32_t(guest.dword(kMouseY)));
}

void openVinylMenu(Guest& guest)
{
    if (!vinylsEnabled() || currentVinylCarIsCop() || !makeGuestSide(guest))
        return;
    vinylCatalog();
    ensureVinylOverlayArt();
    ensureSelectionInCategory();
    // Their pictures are found again each time: the menus' art is let go for a race.
    for (const x86::reg32 item : s_guest.buttons)
    {
        guest.call(button::kMake, fe::args({ item }));
        guest.call(button::kPlace, fe::args({ item }));
    }
    colourToWheel(guest);
    guest.setWord(s_guest.wheel + wheel::kHeld, 0);
    s_open = true;
    setMode(Mode::Edit);
    dropPendingMouse();
    s_lastMouseX = std::int32_t(guest.dword(kMouseX));
    s_lastMouseY = std::int32_t(guest.dword(kMouseY));
    s_hover = hitTest(guest, s_lastMouseX, s_lastMouseY);
    playSound(guest, kSoundEnter, kVolumeFull);
}

void closeVinylMenu(Guest& guest)
{
    if (!s_open)
        return;
    setVinylGhostPreview(nullptr);
    giveTitleBack(guest);
    s_open = false;
    s_lastHitOk = false;
    dropPendingMouse();
}

void leaveVinylMenu(Guest& guest)
{
    closeVinylMenu(guest);
    if (!s_screen.model)
        return;
    s_screen.slid = 0.0f;
    placeCar(guest);
    s_screen.model = 0;
}

void vinylMenuWheel(float dy, bool shift)
{
    if (!vinylMenuIsOpen() || dy == 0.0f)
        return;
    s_wheelAt.store(SDL_GetTicks());
    const int step = (dy > 0.0f) ? 1 : -1;
    if (shift)
        s_pendingWheelShiftTicks.fetch_add(step);
    else
        s_pendingWheelTicks.fetch_add(step);
}

void vinylMenuRightClick()
{
    if (!vinylMenuIsOpen())
        return;
    s_pendingRightClick.store(true);
}

bool vinylMenuHitSummary(Guest& guest, x86::reg32 menu)
{
    if (!vinylsEnabled() || currentVinylCarIsCop() || !isCarScreenMenu(guest, menu) || listIsOpen(guest, menu))
        return false;
    const std::int32_t mx = std::int32_t(guest.dword(kMouseX));
    const std::int32_t my = std::int32_t(guest.dword(kMouseY));
    const std::int32_t ry = std::int16_t(guest.word(kRowY + 4 * x86::reg32(kVinylRowIndex)));
    return Rect{ 140, ry - 2, 165, 26 }.holds(mx, my);
}

void drawVinylMenu(Guest& guest, x86::reg32 menu)
{
    if (!vinylsEnabled() || !isCarScreenMenu(guest, menu) || !makeGuestSide(guest))
        return;

    if (!vinylMenuIsOpen())
    {
        if (listIsOpen(guest, menu))   // drawn after the items, it would show through the list
            return;
        constexpr std::int32_t kSummaryX = 146;
        const std::int32_t y = std::int16_t(guest.word(kRowY + 4 * x86::reg32(kVinylRowIndex))) + 1;
        if (currentVinylCarIsCop())
        {
            drawStr(guest, "Police (N/A)", kSummaryX, y, kAlignLeft, kTextDim);
            return;
        }
        const std::size_t count = currentCarVinylLayers().size();
        char summary[48];
        if (count == 0)
            SDL_snprintf(summary, sizeof summary, "None");
        else
            SDL_snprintf(summary, sizeof summary, "%d vinyl%s", int(count), count == 1 ? "" : "s");
        drawStr(guest, summary, kSummaryX, y, kAlignLeft, kTextYellow);
        return;
    }

    guest.call(kListBox, fe::args({ x86::reg32(kPanel.x), x86::reg32(kPanel.y), x86::reg32(kPanel.w), x86::reg32(kPanel.h) },
                                  { kListTop0, kListTop1, kListLow0, kListLow1 }));
    switch (s_mode)
    {
    case Mode::Edit:
        drawTabs(guest);
        drawDecals(guest);
        drawColour(guest);
        drawSettings(guest);
        drawHints(guest);
        break;
    case Mode::Load:
        drawSets(guest);
        break;
    case Mode::Save:
        drawSave(guest);
        break;
    }
    // Save is greyed on a car with nothing to save.
    guest.setByte(s_guest.buttons[kSave] + fe::item::kState,
                  currentCarVinylLayers().empty() ? fe::item::kDisabled : 0);
    for (int i = 0; i < kCommands; ++i)
        guest.call(button::kDraw, fe::args({ s_guest.buttons[i], s_hover == HoverTarget{ HoverKind::Command, i } ? 1u : 0u }));
}

void handleVinylMenuInput(Guest& guest, x86::reg32 menu, std::uint16_t key)
{
    if (!vinylMenuIsOpen() || !isCarScreenMenu(guest, menu))
        return;

    const std::int32_t mx = std::int32_t(guest.dword(kMouseX));
    const std::int32_t my = std::int32_t(guest.dword(kMouseY));
    const bool moved = mx != s_lastMouseX || my != s_lastMouseY;
    s_lastMouseX = mx;
    s_lastMouseY = my;

    followWheel(guest);
    updateGhostFromCursor(guest, mx, my);
    consumePendingMouseActions(guest, mx, my);
    const bool carHeld = s_screen.model != 0 && guest.byte(s_screen.model + kModelHeld) != 0;
    if (carHeld)
        s_hover = {};
    else if (!wheelHeld(guest))
    {
        const HoverTarget hit = hitTest(guest, mx, my);
        if (moved && hit != s_hover && hit.kind != HoverKind::None)
            playSound(guest, kSoundMove, kVolumeTick);
        s_hover = hit;
    }

    const bool overPanel = overEditor(guest, mx, my);
    switch (key)
    {
    case 0:
        break;
    case kKeyEscape:
        playSound(guest, kSoundBack, kVolumeFull);
        if (s_mode != Mode::Edit)
            setMode(Mode::Edit);
        else
            closeVinylMenu(guest);
        return;
    case kKeyUp:
    case kKeyDown:
        if (overPanel && SDL_GetTicks() - s_wheelAt.load() > kWheelKeyMs)
            scrollPanel(key == kKeyUp ? -1 : 1);
        break;
    case kKeyEnter:
        // A click comes as Enter too; while a name is typed the key itself saves, wherever the pointer is.
        if (s_mode == Mode::Save && guest.call(kMouseButton) != kKeyEnter)
            saveNamed(guest);
        else if (overPanel)
            clickPanel(guest);
        else if (!turningCar(guest))
            placeDecal(guest);
        break;
    default:
        if (s_mode == Mode::Save)
            typeName(guest, key);
        else if (s_mode == Mode::Edit && brushKey(key))
            playSound(guest, kSoundMove, kVolumeTick);
        break;
    }
    if (s_open)
        updateGhostFromCursor(guest, mx, my);
}

}  // namespace fe
}  // namespace nfs3hp
