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

namespace nfs3hp
{
namespace fe
{
namespace
{

constexpr x86::reg32 kMalloc = 0x4f7900;      // _nmalloc: eax bytes
constexpr x86::reg32 kDrawText = 0x452190;    // (text, x, y, font, align, colour)
constexpr x86::reg32 kFillRect = 0x4d8910;    // (x, y, w, h, argb)
constexpr x86::reg32 kShadedBox = 0x4d8860;   // (x, y, w, h, c0, c1, c2, c3)
constexpr x86::reg32 kBoxBorder = 0x4d8930;   // (x, y, w, h, alpha)
constexpr x86::reg32 kPlaySound = 0x4181d0;   // (sound, volume)
constexpr x86::reg32 kMouseX = 0x55e5e4;
constexpr x86::reg32 kMouseY = 0x55e5e8;
constexpr x86::reg32 kRowY = 0x559c94;        // int16 every 4 bytes, by ypos

constexpr std::uint32_t kFont = 0x12;
constexpr std::uint32_t kAlignLeft = 0;
constexpr std::uint32_t kAlignCentre = 2;
constexpr std::uint32_t kAlignRight = 1;

constexpr std::uint32_t kTextBlue = 0x649dfd;
constexpr std::uint32_t kTextYellow = 0xffe440;
constexpr std::uint32_t kTextWhite = 0xffffff;
constexpr std::uint32_t kTextDim = 0x8090a8;
constexpr std::uint32_t kBorderColor = 0xff727eb3u;
constexpr std::uint32_t kBorderFocus = 0xffffe440u;
constexpr std::uint32_t kPillIdle = 0x99122240u;
constexpr std::uint32_t kPillActive = 0xcc204888u;
constexpr std::uint32_t kBtnIdle = 0xb0101e3cu;
constexpr std::uint32_t kBtnFocus = 0xd0264a84u;
constexpr std::uint32_t kCellBg = 0xd0101b32u;
constexpr std::uint32_t kCellBgLight = 0xd04a5872u;   // lighter slate tile so black-tinted decals show clearly
constexpr std::uint32_t kCellBgActive = 0xe01c3460u;
constexpr std::uint32_t kCellBgHover = 0xe026467au;

constexpr std::uint32_t kSoundMove = 0;
constexpr std::uint32_t kSoundBack = 3;
constexpr std::uint32_t kSoundEnter = 4;
constexpr std::uint32_t kVolumeFull = 0x7f;
constexpr std::uint32_t kVolumeTick = 0x2d;

constexpr std::uint16_t kKeyEnter = 0x0d;
constexpr std::uint16_t kKeyEscape = 0x1b;
constexpr std::uint16_t kKeyUp = 0x4800;
constexpr std::uint16_t kKeyDown = 0x5000;

constexpr std::int32_t kVinylRowIndex = 4;

// Panel layout in 640x480 menu space: sits cleanly beside the button column
// without blocking the turning 3D car or bottom stats bars (x=300..600, y=372..417).
constexpr std::int32_t kPanelX = 126;
constexpr std::int32_t kPanelY = 82;
constexpr std::int32_t kPanelW = 198;
constexpr std::int32_t kPanelH = 286;   // bottom = 368 < 372 (clears ACCELERATION)

constexpr std::int32_t kTabY = kPanelY + 23;
constexpr std::int32_t kTabH = 17;
constexpr std::int32_t kTabW = 58;
constexpr std::int32_t kTabGap = 4;
constexpr std::int32_t kTabStartX = kPanelX + 8;

// 2-column x 3-row scrollable preview grid
constexpr int kGridCols = 2;
constexpr int kGridRows = 3;
constexpr std::int32_t kGridX = kPanelX + 7;
constexpr std::int32_t kGridY = kPanelY + 43;
constexpr std::int32_t kCellW = 86;
constexpr std::int32_t kCellH = 38;
constexpr std::int32_t kCellGapX = 4;
constexpr std::int32_t kCellGapY = 4;
constexpr std::int32_t kGridTotalH = kGridRows * kCellH + (kGridRows - 1) * kCellGapY; // 122

constexpr std::int32_t kColorSectionY = kGridY + kGridTotalH + 5; // 252
constexpr std::int32_t kSwatchStartX = kPanelX + 12;
constexpr std::int32_t kSwatchStartY = kColorSectionY;
constexpr std::int32_t kSwatchW = 40;
constexpr std::int32_t kSwatchH = 12;
constexpr std::int32_t kSwatchGapX = 5;
constexpr std::int32_t kSwatchGapY = 3;

constexpr std::int32_t kSymY = kColorSectionY + 32; // 284
constexpr std::int32_t kSymOnX = kPanelX + 104;
constexpr std::int32_t kSymOffX = kPanelX + 148;
constexpr std::int32_t kSymW = 38;
constexpr std::int32_t kSymH = 16;

constexpr std::int32_t kRotY = kSymY + 19; // 303
constexpr std::int32_t kRotMinusX = kPanelX + 82;
constexpr std::int32_t kRotPlusX = kPanelX + 158;
constexpr std::int32_t kRotBtnW = 28;
constexpr std::int32_t kRotBtnH = 16;

constexpr std::int32_t kScaleY = kRotY + 19; // 322
constexpr std::int32_t kMirrorX = kPanelX + 82;
constexpr std::int32_t kMirrorW = 52;
constexpr std::int32_t kFlipX = kPanelX + 138;
constexpr std::int32_t kFlipW = 48;
constexpr std::int32_t kToggleH = 16;

constexpr std::int32_t kFooterY = kPanelY + kPanelH - 26; // 342
constexpr std::int32_t kFooterH = 20;
constexpr std::int32_t kFooterBtnW = 56;
constexpr std::int32_t kFooterGap = 6;
constexpr std::int32_t kUndoX = kPanelX + 9;
constexpr std::int32_t kClearX = kUndoX + kFooterBtnW + kFooterGap;
constexpr std::int32_t kDoneX = kClearX + kFooterBtnW + kFooterGap;

constexpr float kPi = 3.14159265f;
constexpr float kRotStepRad = 15.0f * (kPi / 180.0f);

enum class Category { Strip = 0, Mono = 1, Color = 2 };

enum class HoverKind
{
    None,
    Tab,
    Item,
    Color,
    SymOn,
    SymOff,
    RotMinus,
    RotPlus,
    Mirror,
    Flip,
    Undo,
    Clear,
    Done,
};

struct HoverTarget
{
    HoverKind kind = HoverKind::None;
    int index = 0;

    bool operator==(const HoverTarget& o) const { return kind == o.kind && index == o.index; }
    bool operator!=(const HoverTarget& o) const { return !(*this == o); }
};

bool s_open = false;
bool s_autoOpened = false;
x86::reg32 s_textBuf = 0;

Category s_category = Category::Strip;
int s_scrollRow = 0;
int s_selectedCatIdx = 0;   // index into vinylCatalog()
int s_colorIndex = 0;       // 0..7
bool s_symmetry = true;
bool s_mirrorX = false;
bool s_flipY = false;
float s_scale = 0.55f;      // normal decals: uniform scale; strips: width only
float s_angle = 0.0f;       // radians

HoverTarget s_hover;
std::int32_t s_lastMouseX = -1;
std::int32_t s_lastMouseY = -1;
bool s_lastHitOk = false;
float s_lastHitPos[3] = { 0.0f, 0.25f, 0.0f };
float s_lastHitNormal[3] = { 0.0f, 1.0f, 0.0f };

// Cross-thread input queues from desktopMouseWatch
std::atomic<int> s_pendingWheelTicks{ 0 };
std::atomic<int> s_pendingWheelShiftTicks{ 0 };
std::atomic<bool> s_pendingRightClick{ false };

// Cached premultiplied RGBA atlas for crisp mipmapped 2-column thumbnail overlay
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

x86::reg32 putGuestText(Guest& guest, const char* text)
{
    if (!s_textBuf)
        s_textBuf = guest.call(kMalloc, fe::args({ 256 }));
    if (!s_textBuf)
        return 0;
    std::size_t i = 0;
    for (; i < 255 && text[i]; ++i)
        guest.setByte(s_textBuf + x86::reg32(i), std::uint8_t(text[i]));
    guest.setByte(s_textBuf + x86::reg32(i), 0);
    return s_textBuf;
}

void drawStr(Guest& guest, const char* text, std::int32_t x, std::int32_t y, std::uint32_t align, std::uint32_t color)
{
    const x86::reg32 addr = putGuestText(guest, text);
    if (!addr)
        return;
    guest.call(kDrawText, fe::args({ addr, x86::reg32(x), x86::reg32(y), kFont }, { align, color }));
}

void fillRect(Guest& guest, std::int32_t x, std::int32_t y, std::int32_t w, std::int32_t h, std::uint32_t argb)
{
    guest.call(kFillRect, fe::args({ x86::reg32(x), x86::reg32(y), x86::reg32(w), x86::reg32(h) }, { argb }));
}

void drawBorder(Guest& guest, std::int32_t x, std::int32_t y, std::int32_t w, std::int32_t h, std::uint32_t argb,
                std::int32_t t = 1)
{
    fillRect(guest, x, y, w, t, argb);
    fillRect(guest, x, y + h - t, w, t, argb);
    fillRect(guest, x, y + t, t, h - 2 * t, argb);
    fillRect(guest, x + w - t, y + t, t, h - 2 * t, argb);
}

void playSound(Guest& guest, std::uint32_t sound, std::uint32_t volume)
{
    guest.call(kPlaySound, fe::args({ sound, volume }));
}

std::uint32_t rgbToArgb(int colorIndex)
{
    float rgb[3];
    vinylColorRgb(colorIndex, rgb);
    const std::uint32_t r = std::uint32_t(std::clamp(int(rgb[0] * 255.0f + 0.5f), 0, 255));
    const std::uint32_t g = std::uint32_t(std::clamp(int(rgb[1] * 255.0f + 0.5f), 0, 255));
    const std::uint32_t b = std::uint32_t(std::clamp(int(rgb[2] * 255.0f + 0.5f), 0, 255));
    return 0xff000000u | (r << 16) | (g << 8) | b;
}

std::int32_t vinylRowY(const Guest& guest)
{
    return std::int16_t(guest.word(kRowY + 4 * x86::reg32(kVinylRowIndex)));
}

bool inRect(std::int32_t mx, std::int32_t my, std::int32_t x, std::int32_t y, std::int32_t w, std::int32_t h)
{
    return mx >= x && mx < x + w && my >= y && my < y + h;
}

void swatchRect(int idx, std::int32_t& x, std::int32_t& y)
{
    const int col = idx % 4;
    const int row = idx / 4;
    x = kSwatchStartX + col * (kSwatchW + kSwatchGapX);
    y = kSwatchStartY + row * (kSwatchH + kSwatchGapY);
}

void cellRect(int row, int col, std::int32_t& x, std::int32_t& y)
{
    x = kGridX + col * (kCellW + kCellGapX);
    y = kGridY + row * (kCellH + kCellGapY);
}

const VinylCatalogEntry* selectedEntry()
{
    const auto& cat = vinylCatalog();
    if (cat.empty())
        return nullptr;
    const int idx = std::clamp(s_selectedCatIdx, 0, int(cat.size()) - 1);
    return &cat[std::size_t(idx)];
}

void ensureSelectionInCategory()
{
    const std::vector<int> list = filteredCatalogIndices(s_category);
    if (list.empty())
        return;
    for (int idx : list)
        if (idx == s_selectedCatIdx)
            return;
    s_selectedCatIdx = list[0];
    s_scrollRow = 0;
}

HoverTarget hitTestPanel(std::int32_t mx, std::int32_t my)
{
    for (int t = 0; t < 3; ++t)
    {
        const std::int32_t tx = kTabStartX + t * (kTabW + kTabGap);
        if (inRect(mx, my, tx, kTabY, kTabW, kTabH))
            return { HoverKind::Tab, t };
    }
    const std::vector<int> list = filteredCatalogIndices(s_category);
    for (int r = 0; r < kGridRows; ++r)
    {
        for (int c = 0; c < kGridCols; ++c)
        {
            const int li = (s_scrollRow + r) * kGridCols + c;
            if (li >= int(list.size()))
                break;
            std::int32_t cx = 0, cy = 0;
            cellRect(r, c, cx, cy);
            if (inRect(mx, my, cx, cy, kCellW, kCellH))
                return { HoverKind::Item, list[std::size_t(li)] };
        }
    }
    const VinylCatalogEntry* sel = selectedEntry();
    if (sel && sel->tintable)
    {
        for (int i = 0; i < kVinylColorCount; ++i)
        {
            std::int32_t sx = 0, sy = 0;
            swatchRect(i, sx, sy);
            if (inRect(mx, my, sx, sy, kSwatchW, kSwatchH))
                return { HoverKind::Color, i };
        }
    }
    if (inRect(mx, my, kSymOnX, kSymY, kSymW, kSymH))
        return { HoverKind::SymOn, 0 };
    if (inRect(mx, my, kSymOffX, kSymY, kSymW, kSymH))
        return { HoverKind::SymOff, 0 };
    if (inRect(mx, my, kRotMinusX, kRotY, kRotBtnW, kRotBtnH))
        return { HoverKind::RotMinus, 0 };
    if (inRect(mx, my, kRotPlusX, kRotY, kRotBtnW, kRotBtnH))
        return { HoverKind::RotPlus, 0 };
    if (inRect(mx, my, kMirrorX, kScaleY - 1, kMirrorW, kToggleH))
        return { HoverKind::Mirror, 0 };
    if (inRect(mx, my, kFlipX, kScaleY - 1, kFlipW, kToggleH))
        return { HoverKind::Flip, 0 };
    if (inRect(mx, my, kUndoX, kFooterY, kFooterBtnW, kFooterH))
        return { HoverKind::Undo, 0 };
    if (inRect(mx, my, kClearX, kFooterY, kFooterBtnW, kFooterH))
        return { HoverKind::Clear, 0 };
    if (inRect(mx, my, kDoneX, kFooterY, kFooterBtnW, kFooterH))
        return { HoverKind::Done, 0 };
    return { HoverKind::None, 0 };
}

PlacedVinyl makeBrushLayer(const float pos[3], const float normal[3])
{
    PlacedVinyl pv;
    pv.catalogIndex = std::clamp(s_selectedCatIdx, 0, std::max(0, int(vinylCatalog().size()) - 1));
    pv.pos[0] = pos[0];
    pv.pos[1] = pos[1];
    pv.pos[2] = pos[2];
    pv.normal[0] = normal[0];
    pv.normal[1] = normal[1];
    pv.normal[2] = normal[2];
    pv.scale = s_scale;
    pv.angle = s_angle;
    pv.colorIndex = s_colorIndex;
    pv.symmetry = s_symmetry;
    pv.mirrorX = s_mirrorX;
    pv.flipY = s_flipY;
    return pv;
}

void normalizeAngle()
{
    while (s_angle > kPi) s_angle -= 2.0f * kPi;
    while (s_angle < -kPi) s_angle += 2.0f * kPi;
}

void updateGhostFromCursor(Guest& guest, std::int32_t mx, std::int32_t my)
{
    if (!s_open || currentVinylCarIsCop() || inRect(mx, my, kPanelX, kPanelY, kPanelW, kPanelH)
        || vinylCatalog().empty())
    {
        s_lastHitOk = false;
        setVinylGhostPreview(nullptr);
        return;
    }
    float hitPos[3], hitNormal[3];
    if (pickCarSurfaceAtMenuPoint(guest.app(), float(mx), float(my), hitPos, hitNormal))
    {
        s_lastHitOk = true;
        std::memcpy(s_lastHitPos, hitPos, sizeof hitPos);
        std::memcpy(s_lastHitNormal, hitNormal, sizeof hitNormal);
        const PlacedVinyl ghost = makeBrushLayer(hitPos, hitNormal);
        setVinylGhostPreview(&ghost);
    }
    else
    {
        s_lastHitOk = false;
        setVinylGhostPreview(nullptr);
    }
}

void consumePendingMouseActions(Guest& guest, std::int32_t mx, std::int32_t my)
{
    const bool overPanel = inRect(mx, my, kPanelX, kPanelY, kPanelW, kPanelH);
    const int wheelNormal = s_pendingWheelTicks.exchange(0);
    const int wheelShift = s_pendingWheelShiftTicks.exchange(0);

    if (wheelNormal != 0)
    {
        if (overPanel)
        {
            const std::vector<int> list = filteredCatalogIndices(s_category);
            const int totalRows = (int(list.size()) + kGridCols - 1) / kGridCols;
            const int maxScrollRow = std::max(0, totalRows - kGridRows);
            s_scrollRow = std::clamp(s_scrollRow - wheelNormal, 0, maxScrollRow);
        }
        else
        {
            s_scale = std::clamp(s_scale + float(wheelNormal) * 0.06f, 0.14f, 1.80f);
            updateGhostFromCursor(guest, mx, my);
        }
    }
    if (wheelShift != 0)
    {
        s_angle += float(wheelShift) * kRotStepRad;
        normalizeAngle();
        updateGhostFromCursor(guest, mx, my);
    }
    if (s_pendingRightClick.exchange(false))
    {
        if (!overPanel)
        {
            if (s_lastHitOk)
                removeCarVinylLayerAt(s_lastHitPos, s_lastHitNormal);
            else
                undoCarVinylLayer();
            playSound(guest, kSoundBack, kVolumeFull);
            updateGhostFromCursor(guest, mx, my);
        }
    }
}

}  // namespace

void vinylMenuCarFrame(Guest& guest, x86::reg32 menu, const std::string& carFolder, bool isCop)
{
    if (!vinylsEnabled() || !isCarScreenMenu(guest, menu))
        return;
    setCurrentVinylCar(carFolder, isCop);
    if (isCop && s_open)
    {
        closeVinylMenu(false);
        return;
    }
    syncVinylToRenderer();
    if (!s_autoOpened && !isCop)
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
}

bool vinylMenuIsOpen()
{
    return vinylsEnabled() && s_open && !currentVinylCarIsCop();
}

void openVinylMenu(Guest& guest)
{
    if (!vinylsEnabled() || currentVinylCarIsCop())
        return;
    vinylCatalog();
    ensureVinylOverlayArt();
    ensureSelectionInCategory();
    s_open = true;
    s_pendingWheelTicks.store(0);
    s_pendingWheelShiftTicks.store(0);
    s_pendingRightClick.store(false);
    s_lastMouseX = std::int32_t(guest.dword(kMouseX));
    s_lastMouseY = std::int32_t(guest.dword(kMouseY));
    s_hover = hitTestPanel(s_lastMouseX, s_lastMouseY);
    playSound(guest, kSoundEnter, kVolumeFull);
}

void closeVinylMenu(bool /*apply*/)
{
    if (!s_open)
        return;
    setVinylGhostPreview(nullptr);
    s_open = false;
    s_lastHitOk = false;
    s_pendingWheelTicks.store(0);
    s_pendingWheelShiftTicks.store(0);
    s_pendingRightClick.store(false);
}

void vinylMenuWheel(float dy, bool shift)
{
    if (!vinylMenuIsOpen() || dy == 0.0f)
        return;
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
    if (!vinylsEnabled() || currentVinylCarIsCop() || !isCarScreenMenu(guest, menu))
        return false;
    const std::int32_t mx = std::int32_t(guest.dword(kMouseX));
    const std::int32_t my = std::int32_t(guest.dword(kMouseY));
    const std::int32_t ry = vinylRowY(guest);
    return inRect(mx, my, 140, ry - 2, 165, 26);
}

void drawVinylMenu(Guest& guest, x86::reg32 menu)
{
    if (!vinylsEnabled() || !isCarScreenMenu(guest, menu))
        return;

    const std::int32_t ry = vinylRowY(guest);
    const std::int32_t mx = std::int32_t(guest.dword(kMouseX));
    const std::int32_t my = std::int32_t(guest.dword(kMouseY));

    if (currentVinylCarIsCop())
    {
        drawStr(guest, "Police (N/A)", 146, ry + 1, kAlignLeft, kTextDim);
        return;
    }

    if (!s_open)
    {
        const auto& layers = currentCarVinylLayers();
        const bool overSummary = inRect(mx, my, 140, ry - 2, 165, 26);
        char summary[48];
        if (layers.empty())
            SDL_snprintf(summary, sizeof summary, "None");
        else if (layers.size() == 1)
            SDL_snprintf(summary, sizeof summary, "1 vinyl");
        else
            SDL_snprintf(summary, sizeof summary, "%zu vinyls", layers.size());
        drawStr(guest, summary, 146, ry + 1, kAlignLeft, overSummary ? kTextYellow : kTextBlue);
        return;
    }

    // Panel backdrop + border matching NFS3's dark navy dialog style.
    guest.call(kShadedBox, fe::args({ x86::reg32(kPanelX), x86::reg32(kPanelY),
                                      x86::reg32(kPanelW), x86::reg32(kPanelH) },
                                    { 0xf6081022u, 0xf60c1830u, 0xf6060c1au, 0xf60a1428u }));
    guest.call(kBoxBorder, fe::args({ x86::reg32(kPanelX), x86::reg32(kPanelY),
                                      x86::reg32(kPanelW), x86::reg32(kPanelH) }, { 0xffu }));
    drawBorder(guest, kPanelX, kPanelY, kPanelW, kPanelH, kBorderColor, 1);

    // Header + placed layer count (no low 12 cap anymore!)
    drawStr(guest, "Vinyl Studio", kPanelX + 9, kPanelY + 4, kAlignLeft, kTextWhite);
    char countBuf[24];
    SDL_snprintf(countBuf, sizeof countBuf, "%zu", currentCarVinylLayers().size());
    drawStr(guest, countBuf, kPanelX + kPanelW - 9, kPanelY + 4, kAlignRight, kTextYellow);
    fillRect(guest, kPanelX + 6, kPanelY + 20, kPanelW - 12, 1, 0x88727eb3u);

    // Category tabs: Strips / Mono / Color
    static const char* kTabNames[3] = { "Strips", "Mono", "Color" };
    for (int t = 0; t < 3; ++t)
    {
        const std::int32_t tx = kTabStartX + t * (kTabW + kTabGap);
        const bool active = (int(s_category) == t);
        const bool hovered = (s_hover.kind == HoverKind::Tab && s_hover.index == t);
        fillRect(guest, tx, kTabY, kTabW, kTabH, active ? kPillActive : kPillIdle);
        drawBorder(guest, tx, kTabY, kTabW, kTabH, hovered ? kBorderFocus : (active ? 0xffffffffu : kBorderColor), 1);
        drawStr(guest, kTabNames[t], tx + kTabW / 2, kTabY + 1, kAlignCentre,
                hovered ? kTextYellow : (active ? kTextWhite : kTextBlue));
    }

    // 2-column x 3-row scrollable preview grid + overlay icon quads
    const std::vector<int> list = filteredCatalogIndices(s_category);
    const auto& cat = vinylCatalog();
    const int totalRows = (int(list.size()) + kGridCols - 1) / kGridCols;
    const int maxScrollRow = std::max(0, totalRows - kGridRows);
    if (s_scrollRow > maxScrollRow)
        s_scrollRow = maxScrollRow;

    float tintRgb[3];
    vinylColorRgb(s_colorIndex, tintRgb);
    const float tintLuma = 0.299f * tintRgb[0] + 0.587f * tintRgb[1] + 0.114f * tintRgb[2];
    const bool darkTint = (tintLuma < 0.28f);

    const std::shared_ptr<OverlayArt>& art = ensureVinylOverlayArt();
    std::shared_ptr<Overlay> overlay;
    if (art)
    {
        overlay = std::make_shared<Overlay>();
        overlay->art = art;
    }

    for (int r = 0; r < kGridRows; ++r)
    {
        for (int c = 0; c < kGridCols; ++c)
        {
            const int li = (s_scrollRow + r) * kGridCols + c;
            if (li >= int(list.size()))
                break;
            const int catIdx = list[std::size_t(li)];
            const VinylCatalogEntry& e = cat[std::size_t(catIdx)];
            std::int32_t cx = 0, cy = 0;
            cellRect(r, c, cx, cy);
            const bool hovered = (s_hover.kind == HoverKind::Item && s_hover.index == catIdx);
            const bool active = (s_selectedCatIdx == catIdx);

            std::uint32_t bg = (e.tintable && darkTint) ? kCellBgLight
                               : hovered ? kCellBgHover
                               : active ? kCellBgActive : kCellBg;
            fillRect(guest, cx, cy, kCellW, kCellH, bg);
            const std::uint32_t border = hovered ? kBorderFocus : (active ? 0xffffffffu : 0x88586890u);
            drawBorder(guest, cx, cy, kCellW, kCellH, border, (hovered || active) ? 2 : 1);

            if (overlay)
            {
                const float maxW = float(kCellW - 10);
                const float maxH = float(kCellH - 8);
                const float aspect = std::max(e.aspect, 0.1f);
                float drawW = maxW;
                float drawH = drawW / aspect;
                if (drawH > maxH)
                {
                    drawH = maxH;
                    drawW = drawH * aspect;
                }
                if (drawH < 8.0f)
                    drawH = 8.0f; // keep ultra-thin strips clearly legible
                const float x0 = float(cx) + (float(kCellW) - drawW) * 0.5f;
                const float y0 = float(cy) + (float(kCellH) - drawH) * 0.5f;

                OverlayQuad q;
                q.x0 = x0;
                q.y0 = y0;
                q.x1 = x0 + drawW;
                q.y1 = y0 + drawH;
                q.u0 = e.uvRect[0];
                q.v0 = e.uvRect[1];
                q.u1 = e.uvRect[2];
                q.v1 = e.uvRect[3];
                if (e.tintable)
                {
                    q.r = tintRgb[0];
                    q.g = tintRgb[1];
                    q.b = tintRgb[2];
                }
                else
                {
                    q.r = 1.0f;
                    q.g = 1.0f;
                    q.b = 1.0f;
                }
                q.a = 1.0f;
                q.kind = OverlayQuad::Icon;
                overlay->quads.push_back(q);
            }
        }
    }

    if (overlay && !overlay->quads.empty())
        win32::glide2x::overlayFrame(OverlayVinylMenu, std::move(overlay));

    // Scrollbar indicator
    const std::int32_t sbX = kPanelX + kPanelW - 9;
    fillRect(guest, sbX, kGridY, 4, kGridTotalH, 0x44203050u);
    if (totalRows > kGridRows)
    {
        const std::int32_t thumbH = std::max<std::int32_t>(14, kGridTotalH * kGridRows / totalRows);
        const std::int32_t thumbY = kGridY + (kGridTotalH - thumbH) * s_scrollRow / maxScrollRow;
        fillRect(guest, sbX, thumbY, 4, thumbH, 0xcc8aa8e8u);
    }

    // Color swatches (when tintable) or fixed-color label
    fillRect(guest, kPanelX + 6, kColorSectionY - 3, kPanelW - 12, 1, 0x66727eb3u);
    const VinylCatalogEntry* sel = selectedEntry();

    if (sel && sel->tintable)
    {
        for (int i = 0; i < kVinylColorCount; ++i)
        {
            std::int32_t sx = 0, sy = 0;
            swatchRect(i, sx, sy);
            const bool hovered = (s_hover.kind == HoverKind::Color && s_hover.index == i);
            const bool active = (s_colorIndex == i);
            fillRect(guest, sx, sy, kSwatchW, kSwatchH, rgbToArgb(i));
            if (hovered)
                drawBorder(guest, sx - 1, sy - 1, kSwatchW + 2, kSwatchH + 2, kBorderFocus, 2);
            else if (active)
                drawBorder(guest, sx - 1, sy - 1, kSwatchW + 2, kSwatchH + 2, 0xffffffffu, 2);
            else
                drawBorder(guest, sx, sy, kSwatchW, kSwatchH, 0xaa304060u, 1);
        }
    }
    else
    {
        drawStr(guest, "Color: Fixed (original)", kPanelX + kPanelW / 2, kColorSectionY + 8, kAlignCentre, kTextDim);
    }

    // Symmetry ON / OFF
    fillRect(guest, kPanelX + 6, kSymY - 3, kPanelW - 12, 1, 0x66727eb3u);
    drawStr(guest, "Symmetry", kPanelX + 10, kSymY, kAlignLeft, kTextWhite);
    const bool hoverOn = (s_hover.kind == HoverKind::SymOn);
    const bool hoverOff = (s_hover.kind == HoverKind::SymOff);
    fillRect(guest, kSymOnX, kSymY, kSymW, kSymH, s_symmetry ? kPillActive : kPillIdle);
    drawBorder(guest, kSymOnX, kSymY, kSymW, kSymH, hoverOn ? kBorderFocus : (s_symmetry ? 0xffffffffu : kBorderColor), 1);
    drawStr(guest, "ON", kSymOnX + kSymW / 2, kSymY + 1, kAlignCentre,
            hoverOn ? kTextYellow : (s_symmetry ? kTextWhite : kTextBlue));
    fillRect(guest, kSymOffX, kSymY, kSymW, kSymH, !s_symmetry ? kPillActive : kPillIdle);
    drawBorder(guest, kSymOffX, kSymY, kSymW, kSymH, hoverOff ? kBorderFocus : (!s_symmetry ? 0xffffffffu : kBorderColor), 1);
    drawStr(guest, "OFF", kSymOffX + kSymW / 2, kSymY + 1, kAlignCentre,
            hoverOff ? kTextYellow : (!s_symmetry ? kTextWhite : kTextBlue));

    // Rotate [ - ] 0 deg [ + ]
    drawStr(guest, "Rotate", kPanelX + 10, kRotY, kAlignLeft, kTextWhite);
    const bool hoverMinus = (s_hover.kind == HoverKind::RotMinus);
    const bool hoverPlus = (s_hover.kind == HoverKind::RotPlus);
    fillRect(guest, kRotMinusX, kRotY, kRotBtnW, kRotBtnH, hoverMinus ? kBtnFocus : kBtnIdle);
    drawBorder(guest, kRotMinusX, kRotY, kRotBtnW, kRotBtnH, hoverMinus ? kBorderFocus : kBorderColor, 1);
    drawStr(guest, "-", kRotMinusX + kRotBtnW / 2, kRotY, kAlignCentre, hoverMinus ? kTextYellow : kTextWhite);

    char degBuf[24];
    const int deg = int(std::lround(s_angle * (180.0f / kPi)));
    SDL_snprintf(degBuf, sizeof degBuf, "%d deg", deg);
    drawStr(guest, degBuf, (kRotMinusX + kRotBtnW + kRotPlusX) / 2, kRotY, kAlignCentre, kTextYellow);

    fillRect(guest, kRotPlusX, kRotY, kRotBtnW, kRotBtnH, hoverPlus ? kBtnFocus : kBtnIdle);
    drawBorder(guest, kRotPlusX, kRotY, kRotBtnW, kRotBtnH, hoverPlus ? kBorderFocus : kBorderColor, 1);
    drawStr(guest, "+", kRotPlusX + kRotBtnW / 2, kRotY, kAlignCentre, hoverPlus ? kTextYellow : kTextWhite);

    // Scale readout (Width for strips, Size for decals) + Mirror / Flip toggles
    char scaleBuf[48];
    const bool isStrip = (sel && sel->strip);
    SDL_snprintf(scaleBuf, sizeof scaleBuf, "%s:%d%%", isStrip ? "W" : "Sz",
                 int(std::lround(s_scale * 100.0f)));
    drawStr(guest, scaleBuf, kPanelX + 10, kScaleY, kAlignLeft, kTextBlue);

    const bool hoverMirror = (s_hover.kind == HoverKind::Mirror);
    const bool hoverFlip = (s_hover.kind == HoverKind::Flip);
    fillRect(guest, kMirrorX, kScaleY - 1, kMirrorW, kToggleH, s_mirrorX ? kPillActive : kPillIdle);
    drawBorder(guest, kMirrorX, kScaleY - 1, kMirrorW, kToggleH,
               hoverMirror ? kBorderFocus : (s_mirrorX ? 0xffffffffu : kBorderColor), 1);
    drawStr(guest, "Mirror", kMirrorX + kMirrorW / 2, kScaleY, kAlignCentre,
            hoverMirror ? kTextYellow : (s_mirrorX ? kTextWhite : kTextBlue));

    fillRect(guest, kFlipX, kScaleY - 1, kFlipW, kToggleH, s_flipY ? kPillActive : kPillIdle);
    drawBorder(guest, kFlipX, kScaleY - 1, kFlipW, kToggleH,
               hoverFlip ? kBorderFocus : (s_flipY ? 0xffffffffu : kBorderColor), 1);
    drawStr(guest, "Flip", kFlipX + kFlipW / 2, kScaleY, kAlignCentre,
            hoverFlip ? kTextYellow : (s_flipY ? kTextWhite : kTextBlue));

    // Footer buttons: Undo / Clear / Done
    const bool hUndo = (s_hover.kind == HoverKind::Undo);
    const bool hClear = (s_hover.kind == HoverKind::Clear);
    const bool hDone = (s_hover.kind == HoverKind::Done);
    fillRect(guest, kUndoX, kFooterY, kFooterBtnW, kFooterH, hUndo ? kBtnFocus : kBtnIdle);
    drawBorder(guest, kUndoX, kFooterY, kFooterBtnW, kFooterH, hUndo ? kBorderFocus : kBorderColor, 1);
    drawStr(guest, "Undo", kUndoX + kFooterBtnW / 2, kFooterY + 2, kAlignCentre, hUndo ? kTextYellow : kTextWhite);

    fillRect(guest, kClearX, kFooterY, kFooterBtnW, kFooterH, hClear ? kBtnFocus : kBtnIdle);
    drawBorder(guest, kClearX, kFooterY, kFooterBtnW, kFooterH, hClear ? kBorderFocus : kBorderColor, 1);
    drawStr(guest, "Clear", kClearX + kFooterBtnW / 2, kFooterY + 2, kAlignCentre, hClear ? kTextYellow : kTextWhite);

    fillRect(guest, kDoneX, kFooterY, kFooterBtnW, kFooterH, hDone ? kBtnFocus : kBtnIdle);
    drawBorder(guest, kDoneX, kFooterY, kFooterBtnW, kFooterH, hDone ? kBorderFocus : kBorderColor, 1);
    drawStr(guest, "Done", kDoneX + kFooterBtnW / 2, kFooterY + 2, kAlignCentre, hDone ? kTextYellow : kTextWhite);

    // Bottom hint bar in the clean margin below RACE / Options / Exit Game.
    fillRect(guest, 134, 456, 496, 19, 0xd8081022u);
    drawBorder(guest, 134, 456, 496, 19, 0x88727eb3u, 1);
    drawStr(guest, "LMB:Place | Wheel:Scale | Shift+Wheel/Q,E:Rot | M:Mirror F:Flip | RMB:Del",
            382, 457, kAlignCentre, kTextWhite);
}

void handleVinylMenuInput(Guest& guest, x86::reg32 menu, std::uint16_t key)
{
    if (!vinylsEnabled() || !s_open || currentVinylCarIsCop() || !isCarScreenMenu(guest, menu))
        return;

    const std::int32_t mx = std::int32_t(guest.dword(kMouseX));
    const std::int32_t my = std::int32_t(guest.dword(kMouseY));
    const bool overPanel = inRect(mx, my, kPanelX, kPanelY, kPanelW, kPanelH);
    const bool mouseMoved = (mx != s_lastMouseX || my != s_lastMouseY);
    if (mouseMoved)
    {
        s_lastMouseX = mx;
        s_lastMouseY = my;
        const HoverTarget hit = overPanel ? hitTestPanel(mx, my) : HoverTarget{ HoverKind::None, 0 };
        if (hit != s_hover)
        {
            s_hover = hit;
            if (hit.kind != HoverKind::None)
                playSound(guest, kSoundMove, kVolumeTick);
        }
    }

    updateGhostFromCursor(guest, mx, my);
    consumePendingMouseActions(guest, mx, my);

    switch (key)
    {
    case kKeyEscape:
        playSound(guest, kSoundBack, kVolumeFull);
        closeVinylMenu(true);
        return;
    case 'q':
    case 'Q':
        s_angle -= kRotStepRad;
        normalizeAngle();
        updateGhostFromCursor(guest, mx, my);
        return;
    case 'e':
    case 'E':
        s_angle += kRotStepRad;
        normalizeAngle();
        updateGhostFromCursor(guest, mx, my);
        return;
    case 'm':
    case 'M':
    case 'h':
    case 'H':
        s_mirrorX = !s_mirrorX;
        playSound(guest, kSoundMove, kVolumeTick);
        updateGhostFromCursor(guest, mx, my);
        return;
    case 'f':
    case 'F':
    case 'v':
    case 'V':
        s_flipY = !s_flipY;
        playSound(guest, kSoundMove, kVolumeTick);
        updateGhostFromCursor(guest, mx, my);
        return;
    case '[':
        s_scale = std::clamp(s_scale - 0.06f, 0.14f, 1.80f);
        updateGhostFromCursor(guest, mx, my);
        return;
    case ']':
        s_scale = std::clamp(s_scale + 0.06f, 0.14f, 1.80f);
        updateGhostFromCursor(guest, mx, my);
        return;
    case kKeyUp:
        if (s_scrollRow > 0) --s_scrollRow;
        return;
    case kKeyDown:
    {
        const std::vector<int> list = filteredCatalogIndices(s_category);
        const int totalRows = (int(list.size()) + kGridCols - 1) / kGridCols;
        if (s_scrollRow + kGridRows < totalRows) ++s_scrollRow;
        return;
    }
    case kKeyEnter:
        if (!overPanel)
        {
            if (s_lastHitOk)
            {
                const PlacedVinyl pv = makeBrushLayer(s_lastHitPos, s_lastHitNormal);
                if (addCarVinylLayer(pv))
                    playSound(guest, kSoundEnter, kVolumeFull);
                else
                    playSound(guest, kSoundBack, kVolumeFull);
            }
            return;
        }
        switch (s_hover.kind)
        {
        case HoverKind::Tab:
            s_category = Category(std::clamp(s_hover.index, 0, 2));
            s_scrollRow = 0;
            ensureSelectionInCategory();
            playSound(guest, kSoundEnter, kVolumeFull);
            break;
        case HoverKind::Item:
            s_selectedCatIdx = s_hover.index;
            playSound(guest, kSoundEnter, kVolumeFull);
            break;
        case HoverKind::Color:
            s_colorIndex = s_hover.index;
            playSound(guest, kSoundEnter, kVolumeFull);
            break;
        case HoverKind::SymOn:
            s_symmetry = true;
            playSound(guest, kSoundEnter, kVolumeFull);
            break;
        case HoverKind::SymOff:
            s_symmetry = false;
            playSound(guest, kSoundEnter, kVolumeFull);
            break;
        case HoverKind::RotMinus:
            s_angle -= kRotStepRad;
            normalizeAngle();
            playSound(guest, kSoundMove, kVolumeTick);
            break;
        case HoverKind::RotPlus:
            s_angle += kRotStepRad;
            normalizeAngle();
            playSound(guest, kSoundMove, kVolumeTick);
            break;
        case HoverKind::Mirror:
            s_mirrorX = !s_mirrorX;
            playSound(guest, kSoundEnter, kVolumeFull);
            break;
        case HoverKind::Flip:
            s_flipY = !s_flipY;
            playSound(guest, kSoundEnter, kVolumeFull);
            break;
        case HoverKind::Undo:
            undoCarVinylLayer();
            playSound(guest, kSoundBack, kVolumeFull);
            break;
        case HoverKind::Clear:
            clearCarVinylLayers();
            playSound(guest, kSoundBack, kVolumeFull);
            break;
        case HoverKind::Done:
            playSound(guest, kSoundEnter, kVolumeFull);
            closeVinylMenu(true);
            return;
        default:
            break;
        }
        break;
    default:
        break;
    }
}

}  // namespace fe
}  // namespace nfs3hp
