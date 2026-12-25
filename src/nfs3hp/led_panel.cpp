#include "led_panel.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

/* The panel's look is NFS High Stakes' start lights', made one wide panel: a
 * dark grey plate, rows of oval glass lamps that keep a crescent of reflected
 * light when off, and white light that floods the plate as a number comes up.
 *
 * Two kinds of picture share one atlas (OverlayArt::icon).  The plate has every
 * lamp drawn unlit, its glass thinner than the plate so the road shows through.
 * Over it, for each lamp that is on, go a lit lamp and a halo.  The halo's
 * alpha is 0, so the overlay's premultiplied blend adds it: halos of
 * neighbours pile up to a white-out and spill past the plate's edge. */
namespace nfs3hp
{
namespace led
{
namespace
{

// The lamps, HUD units.
constexpr int kRows = 7, kColumns = 17;
constexpr float kPitchX = 21.0f, kPitchY = 17.0f;       // centre to centre
constexpr float kLampRx = 8.7f, kLampRy = 6.6f;         // the glass's half axes
constexpr float kSocket = 1.15f;                        // the socket's half axes over the glass's
// The plate.
constexpr float kMarginX = 13.0f, kMarginY = 12.0f;     // outside the outer lamps' cells
constexpr float kPlateW = kColumns * kPitchX + 2.0f * kMarginX;
constexpr float kPlateH = kRows * kPitchY + 2.0f * kMarginY;
constexpr float kCorner = 11.0f;
constexpr float kBezel = 5.0f;                          // the raised rim's width
constexpr float kScrewInset = 11.5f, kScrewRadius = 2.7f;
constexpr float kShadow = 12.0f;                        // the soft shadow round it
constexpr float kShadowAlpha = 0.42f;
constexpr float kPlateAlpha = 0.93f;
constexpr float kGlassAlpha = 0.80f;                    // an unlit lamp: the road shows through
// The plate's greys, 0 to 1.
constexpr float kPlateTop = 0.185f, kPlateFoot = 0.115f;
constexpr float kRimTop = 0.30f, kRimFoot = 0.15f;
constexpr float kGrain = 0.012f;
// The light.
constexpr float kLight[3] = { 0.985f, 0.965f, 1.0f };   // white, a touch of violet as the original's
constexpr float kHaloX = 78.0f, kHaloY = 68.0f;         // a halo's half size, HUD units
constexpr float kHaloCore = 0.13f, kHaloWide = 0.36f;   // its two gaussians' widths, of that half size
constexpr float kHaloCoreGain = 0.80f, kHaloWideGain = 0.30f;
constexpr float kGlareLamps = 26.0f;                    // more lamps lit than this: each halo weaker, so letters stay apart
constexpr float kRestHalo = 0.05f;                      // what is left of it in the steady light
// The atlas, texels.
constexpr float kTexels = 4.0f;                         // a HUD unit of the plate: sharp to 4K
constexpr int kAtlasW = 1664, kAtlasH = 1024;
constexpr int kGutter = 16;                             // clear of the smaller mipmaps
constexpr int kPlateTexW = int((kPlateW + 2.0f * kShadow) * kTexels);
constexpr int kPlateTexH = int((kPlateH + 2.0f * kShadow) * kTexels);
constexpr int kSpriteY = kPlateTexH + 2 * kGutter;
constexpr int kLitX = kGutter, kLitW = 256, kLitH = 192;
constexpr float kLitPad = 1.12f;                        // the lit lamp's tile over the glass
constexpr int kHaloTexX = kLitX + kLitW + 2 * kGutter, kHaloTex = 256;
static_assert(kPlateTexW + 2 * kGutter <= kAtlasW, "the plate is wider than its atlas");
static_assert(kSpriteY + kHaloTex + kGutter <= kAtlasH, "the sprites do not fit under the plate");

// The letters lean like the original's: each row's shift to the right, lamps.
// The upright strokes are two lamps thick: each glyph's five columns, and again one to the right.
constexpr int kDrawnW = 5, kGlyphW = kDrawnW + 1, kGlyphGap = 2, kSpaceW = 3, kLean = 2;
constexpr int kRowShift[kRows] = { 2, 2, 1, 1, 1, 0, 0 };

struct Glyph
{
    char character;
    std::uint8_t rows[kRows];   // the top first; bit 4 the left lamp
};

constexpr Glyph kGlyphs[] = {
    { '0', { 0x0e, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0e } }, { '1', { 0x04, 0x0c, 0x04, 0x04, 0x04, 0x04, 0x0e } },
    { '2', { 0x1e, 0x01, 0x01, 0x0e, 0x10, 0x10, 0x1f } }, { '3', { 0x1e, 0x01, 0x01, 0x0f, 0x01, 0x01, 0x1e } },
    { '4', { 0x11, 0x11, 0x11, 0x1f, 0x01, 0x01, 0x01 } }, { '5', { 0x1f, 0x10, 0x10, 0x1e, 0x01, 0x01, 0x1e } },
    { '6', { 0x0e, 0x10, 0x10, 0x1e, 0x11, 0x11, 0x0e } }, { '7', { 0x1f, 0x01, 0x01, 0x02, 0x04, 0x04, 0x04 } },
    { '8', { 0x0e, 0x11, 0x11, 0x0e, 0x11, 0x11, 0x0e } }, { '9', { 0x0e, 0x11, 0x11, 0x0f, 0x01, 0x01, 0x0e } },
    { 'A', { 0x0e, 0x11, 0x11, 0x1f, 0x11, 0x11, 0x11 } }, { 'B', { 0x1e, 0x11, 0x11, 0x1e, 0x11, 0x11, 0x1e } },
    { 'C', { 0x0f, 0x10, 0x10, 0x10, 0x10, 0x10, 0x0f } }, { 'D', { 0x1e, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1e } },
    { 'E', { 0x1f, 0x10, 0x10, 0x1e, 0x10, 0x10, 0x1f } }, { 'F', { 0x1f, 0x10, 0x10, 0x1e, 0x10, 0x10, 0x10 } },
    { 'G', { 0x0f, 0x10, 0x10, 0x13, 0x11, 0x11, 0x0f } }, { 'H', { 0x11, 0x11, 0x11, 0x1f, 0x11, 0x11, 0x11 } },
    { 'I', { 0x0e, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0e } }, { 'J', { 0x01, 0x01, 0x01, 0x01, 0x01, 0x11, 0x0e } },
    { 'K', { 0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11 } }, { 'L', { 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1f } },
    { 'M', { 0x11, 0x1b, 0x15, 0x15, 0x11, 0x11, 0x11 } }, { 'N', { 0x11, 0x19, 0x19, 0x15, 0x13, 0x13, 0x11 } },
    { 'O', { 0x0e, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0e } }, { 'P', { 0x1e, 0x11, 0x11, 0x1e, 0x10, 0x10, 0x10 } },
    { 'Q', { 0x0e, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0d } }, { 'R', { 0x1e, 0x11, 0x11, 0x1e, 0x14, 0x12, 0x11 } },
    { 'S', { 0x0f, 0x10, 0x10, 0x0e, 0x01, 0x01, 0x1e } }, { 'T', { 0x1f, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04 } },
    { 'U', { 0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0e } }, { 'V', { 0x11, 0x11, 0x11, 0x11, 0x0a, 0x0a, 0x04 } },
    { 'W', { 0x11, 0x11, 0x11, 0x15, 0x15, 0x1b, 0x11 } }, { 'X', { 0x11, 0x11, 0x0a, 0x04, 0x0a, 0x11, 0x11 } },
    { 'Y', { 0x11, 0x11, 0x0a, 0x04, 0x04, 0x04, 0x04 } }, { 'Z', { 0x1f, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1f } },
    { '!', { 0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04 } }, { '-', { 0x00, 0x00, 0x00, 0x0e, 0x00, 0x00, 0x00 } },
};

float clamp01(float v) { return std::min(std::max(v, 0.0f), 1.0f); }
float mix(float a, float b, float t) { return a + (b - a) * t; }
float smooth(float a, float b, float v)
{
    const float t = clamp01((v - a) / (b - a));
    return t * t * (3.0f - 2.0f * t);
}
float bump(float x, float width) { return std::exp(-(x * x) / (width * width)); }

/* How far a point is outside a rounded rectangle round the origin; below 0 inside. */
float roundedBox(float x, float y, float halfW, float halfH, float radius)
{
    const float qx = std::fabs(x) - (halfW - radius), qy = std::fabs(y) - (halfH - radius);
    return std::hypot(std::max(qx, 0.0f), std::max(qy, 0.0f)) + std::min(std::max(qx, qy), 0.0f) - radius;
}

float noise(int x, int y)
{
    std::uint32_t h = std::uint32_t(x) * 374761393u + std::uint32_t(y) * 668265263u;
    h = (h ^ (h >> 13)) * 1274126177u;
    return float((h ^ (h >> 16)) & 0xffff) / 65535.0f - 0.5f;
}

struct Colour
{
    float r, g, b;
};

Colour grey(float v) { return { v, v * 1.01f, v * 1.05f }; }
Colour blend(const Colour& a, const Colour& b, float t)
{
    return { mix(a.r, b.r, t), mix(a.g, b.g, t), mix(a.b, b.b, t) };
}

/* An unlit lamp at (x, y), the glass's edge at a radius of 1, y down: dark
 * glass over a bowl, the crescent of light at its lower left, a thin one
 * opposite and a small clear glint near the top. */
Colour unlitLamp(float x, float y, float tone)
{
    const float radius = std::hypot(x, y), inv = radius > 1e-4f ? 1.0f / radius : 0.0f;
    const float dx = x * inv, dy = y * inv;
    const float lowerLeft = std::max(-dx * 0.80f + dy * 0.60f, 0.0f), upperRight = std::max(dx * 0.62f - dy * 0.78f, 0.0f);
    float v = 0.040f + 0.050f * smooth(0.25f, 0.95f, radius);          // the bowl, lighter to its rim
    v += 0.030f * bump(radius - 0.52f, 0.07f);                          // the reflector's step
    v += 0.52f * std::pow(lowerLeft, 4.0f) * bump(radius - 0.77f, 0.17f);
    v += 0.13f * std::pow(lowerLeft, 1.2f) * bump(radius - 0.80f, 0.13f);
    v += 0.19f * std::pow(upperRight, 1.6f) * bump(radius - 0.84f, 0.09f);
    v += 0.085f * bump(x + 0.02f, 0.55f) * bump(y + 0.62f, 0.15f);      // the sky across its top
    v += 0.30f * bump(std::hypot((x + 0.36f) / 1.5f, y + 0.46f), 0.085f);
    v -= 0.035f * bump(std::hypot(x - 0.10f, y - 0.16f), 0.26f);        // the dark filament
    v *= 1.0f - 0.55f * smooth(0.90f, 1.0f, radius);
    return grey(std::max(v, 0.0f) * tone);
}

/* A lit one: white, shaded to its rim, the filament's dark foot under its middle. */
Colour litLamp(float x, float y)
{
    const float radius = std::hypot(x, y);
    float v = 0.985f - 0.20f * std::pow(clamp01(radius), 4.0f) - 0.07f * smooth(0.0f, 1.0f, y);
    v += 0.05f * bump(std::hypot(x + 0.30f, y + 0.45f), 0.40f);
    const float veil = bump(std::hypot((x - 0.06f) / 1.35f, y - 0.14f), 0.30f);
    const float foot = bump(std::hypot((x - 0.15f) / 1.65f, y - 0.32f), 0.155f);
    v -= 0.26f * veil + 0.42f * foot;
    v = clamp01(v);
    return { v * mix(kLight[0], 0.93f, 1.0f - v), v * mix(kLight[1], 0.91f, 1.0f - v), v * kLight[2] };
}

struct Canvas
{
    OverlayArt& art;
    void put(int x, int y, const Colour& c, float alpha)   // a colour not yet premultiplied
    {
        const float a = clamp01(alpha);
        set(x, y, { c.r * a, c.g * a, c.b * a }, a);
    }
    void set(int x, int y, const Colour& c, float alpha)
    {
        std::uint8_t* o = &art.icon[(std::size_t(y) * std::size_t(art.iconW) + std::size_t(x)) * 4];
        const float channels[4] = { c.r, c.g, c.b, alpha };
        for (int k = 0; k < 4; ++k)
            o[k] = std::uint8_t(clamp01(channels[k]) * 255.0f + 0.5f);
    }
};

/* The plate and all its lamps, unlit; one texel's place and what is there. */
void bakePlate(Canvas& canvas)
{
    const float halfW = kPlateW * 0.5f, halfH = kPlateH * 0.5f, texel = 1.0f / kTexels;
    for (int ty = 0; ty < kPlateTexH; ++ty)
        for (int tx = 0; tx < kPlateTexW; ++tx)
        {
            const float x = (float(tx) + 0.5f) * texel - kShadow - halfW;
            const float y = (float(ty) + 0.5f) * texel - kShadow - halfH;
            const float d = roundedBox(x, y, halfW, halfH, kCorner);
            const float inside = clamp01(0.5f - d * kTexels);
            // The shadow, a little lower than the plate; nothing at the tile's edge.
            const float away = std::max(roundedBox(x, y - 2.0f, halfW, halfH, kCorner), 0.0f);
            const float shadow = kShadowAlpha * std::pow(clamp01(1.0f - away / (kShadow - 2.5f)), 2.0f);
            if (inside <= 0.0f)
            {
                canvas.put(kGutter + tx, kGutter + ty, { 0.0f, 0.0f, 0.0f }, shadow);
                continue;
            }
            const float down = clamp01(y / kPlateH + 0.5f);
            const float grain = kGrain * (noise(tx, ty) + 0.8f * noise(tx / 7, ty));   // brushed along
            float v = mix(kPlateTop, kPlateFoot, down) + grain;
            // The rim: raised, lit along its top edge, and its shadow on the plate inside.
            const float rim = roundedBox(x, y, halfW - kBezel, halfH - kBezel, kCorner - kBezel * 0.6f);
            const float onRim = clamp01(0.5f + rim * kTexels);
            v *= 1.0f - 0.45f * bump(std::min(rim, 0.0f), 2.2f) * (1.0f - onRim);
            float edge = mix(kRimTop, kRimFoot, down) + grain;
            edge += 0.22f * bump(d + 0.9f, 0.55f) * (1.0f - down) * (1.0f - down);
            edge -= 0.10f * bump(d + 0.2f, 0.35f);
            edge += 0.07f * bump(rim - 0.3f, 0.45f) * down;
            v = mix(v, edge, onRim);
            Colour colour = grey(std::max(v, 0.0f));
            float alpha = kPlateAlpha;
            // The screws in its corners: a domed head with a hexagon sunk in it.
            const float sx = std::fabs(x) - (halfW - kScrewInset), sy = std::fabs(y) - (halfH - kScrewInset);
            const float screw = std::hypot(sx, sy);
            if (screw < kScrewRadius * 1.6f)
            {
                const float localX = x < 0.0f ? x + (halfW - kScrewInset) : x - (halfW - kScrewInset);
                const float localY = y < 0.0f ? y + (halfH - kScrewInset) : y - (halfH - kScrewInset);
                const float hex = std::max(std::fabs(localX) * 0.866f + std::fabs(localY) * 0.5f, std::fabs(localY));
                float head = 0.30f - 0.13f * (localX + 1.4f * localY) / kScrewRadius * 0.5f;
                head = mix(head, 0.055f, clamp01(0.5f + (kScrewRadius * 0.50f - hex) * kTexels));
                colour = blend(colour, grey(0.05f), 0.8f * bump(std::max(screw - kScrewRadius, 0.0f), 0.7f));
                colour = blend(colour, grey(head), clamp01(0.5f + (kScrewRadius - screw) * kTexels));
            }
            // The lamp whose cell this is.
            const float gx = (x + kColumns * kPitchX * 0.5f) / kPitchX, gy = (y + kRows * kPitchY * 0.5f) / kPitchY;
            const int column = int(std::floor(gx)), row = int(std::floor(gy));
            if (column >= 0 && column < kColumns && row >= 0 && row < kRows)
            {
                const float lx = (gx - float(column) - 0.5f) * kPitchX / kLampRx;
                const float ly = (gy - float(row) - 0.5f) * kPitchY / kLampRy;
                const float radius = std::hypot(lx, ly), perTexel = 0.5f * (kLampRx + kLampRy) * kTexels;
                // The socket: a dark ring sunk in the plate, light catching its lower lip.
                const float socket = clamp01(0.5f + (kSocket - radius) * perTexel);
                const float lip = bump(radius - kSocket - 0.03f, 0.055f);
                colour = blend(colour, grey(0.36f), 0.55f * lip * clamp01(0.25f + 0.75f * ly));
                colour = blend(colour, grey(0.03f), 0.45f * lip * clamp01(-ly));
                colour = blend(colour, grey(0.030f), socket);
                // The glass, no two quite alike.
                const float glass = clamp01(0.5f + (1.0f - radius) * perTexel);
                const float tone = 1.0f + 0.16f * noise(column * 31 + 5, row * 17 + 3);
                colour = blend(colour, unlitLamp(lx, ly, tone), glass);
                alpha = mix(alpha, kGlassAlpha, clamp01((1.0f - radius) * 3.5f));
            }
            // Over its shadow, at its smoothed edge.
            const float a = alpha * inside;
            canvas.set(kGutter + tx, kGutter + ty, { colour.r * a, colour.g * a, colour.b * a },
                       a + shadow * (1.0f - inside));
        }
}

void bakeSprites(Canvas& canvas)
{
    for (int ty = 0; ty < kLitH; ++ty)
        for (int tx = 0; tx < kLitW; ++tx)
        {
            const float x = ((float(tx) + 0.5f) / float(kLitW) * 2.0f - 1.0f) * kLitPad;
            const float y = ((float(ty) + 0.5f) / float(kLitH) * 2.0f - 1.0f) * kLitPad;
            canvas.put(kLitX + tx, kSpriteY + ty, litLamp(x, y), smooth(1.045f, 0.965f, std::hypot(x, y)));
        }
    for (int ty = 0; ty < kHaloTex; ++ty)
        for (int tx = 0; tx < kHaloTex; ++tx)
        {
            const float x = (float(tx) + 0.5f) / float(kHaloTex) * 2.0f - 1.0f;
            const float y = (float(ty) + 0.5f) / float(kHaloTex) * 2.0f - 1.0f;
            const float radius = std::hypot(x, y);
            const float v = (kHaloCoreGain * bump(radius, kHaloCore) + kHaloWideGain * bump(radius, kHaloWide))
                * smooth(1.0f, 0.55f, radius);
            canvas.set(kHaloTexX + tx, kSpriteY + ty, { v * kLight[0], v * kLight[1], v * kLight[2] }, 0.0f);
        }
}

const Glyph* glyphOf(char character)
{
    if (character >= 'a' && character <= 'z')
        character = char(character - 'a' + 'A');
    for (const Glyph& glyph : kGlyphs)
        if (glyph.character == character)
            return &glyph;
    return nullptr;
}

/* Which lamps a text lights: the columns' bits, a row at a time. */
void lampsOf(const char* text, std::uint32_t (&lit)[kRows])
{
    std::fill(std::begin(lit), std::end(lit), 0u);
    int width = 0;
    for (const char* c = text; *c; ++c)
        width += (glyphOf(*c) ? kGlyphW : kSpaceW) + (c[1] ? kGlyphGap : 0);
    int pen = (kColumns - width - kLean) / 2;
    for (const char* c = text; *c; ++c)
    {
        const Glyph* glyph = glyphOf(*c);
        for (int row = 0; glyph && row < kRows; ++row)
        {
            const unsigned bold = unsigned(glyph->rows[row]) << 1 | glyph->rows[row];
            for (int k = 0; k < kGlyphW; ++k)
            {
                const int column = pen + k + kRowShift[row];
                if ((bold >> (kGlyphW - 1 - k) & 1) && column >= 0 && column < kColumns)
                    lit[row] |= 1u << column;
            }
        }
        pen += (glyph ? kGlyphW : kSpaceW) + kGlyphGap;
    }
}

}  // namespace

std::shared_ptr<const OverlayArt> makePanelArt()
{
    auto art = std::make_shared<OverlayArt>();
    art->iconW = kAtlasW;
    art->iconH = kAtlasH;
    art->icon.assign(std::size_t(kAtlasW) * std::size_t(kAtlasH) * 4, 0);
    Canvas canvas{ *art };
    bakePlate(canvas);
    bakeSprites(canvas);
    return art;
}

std::shared_ptr<Overlay> drawPanel(std::shared_ptr<const OverlayArt> art, const PanelState& state, float centreX,
                                   float centreY, float scale)
{
    auto overlay = std::make_shared<Overlay>();
    overlay->art = std::move(art);
    // A tile of the atlas round a point, half its size given; premultiplied, so `level` scales every channel.
    auto tile = [&](float x, float y, float halfW, float halfH, int tx, int ty, int tw, int th, float level) {
        overlay->quads.push_back({ centreX + (x - halfW) * scale, centreY + (y - halfH) * scale,
                                   centreX + (x + halfW) * scale, centreY + (y + halfH) * scale,
                                   float(tx) / float(kAtlasW), float(ty) / float(kAtlasH),
                                   float(tx + tw) / float(kAtlasW), float(ty + th) / float(kAtlasH), level, level,
                                   level, level, OverlayQuad::Icon });
    };
    const float opacity = clamp01(state.opacity);
    tile(0.0f, 0.0f, kPlateW * 0.5f + kShadow, kPlateH * 0.5f + kShadow, kGutter, kGutter, kPlateTexW, kPlateTexH,
         opacity);
    std::uint32_t lit[kRows], cooling[kRows];
    lampsOf(state.text, lit);
    lampsOf(state.cooling, cooling);
    auto everyLamp = [&](auto&& draw) {
        for (int row = 0; row < kRows; ++row)
            for (int column = 0; column < kColumns; ++column)
            {
                const bool on = lit[row] >> column & 1;
                const float level = on ? 1.0f : (cooling[row] >> column & 1) ? clamp01(state.coolingLevel) : 0.0f;
                if (level > 0.0f)
                    draw((float(column) + 0.5f - kColumns * 0.5f) * kPitchX, (float(row) + 0.5f - kRows * 0.5f) * kPitchY,
                         on, level);
            }
    };
    everyLamp([&](float x, float y, bool, float level) {
        tile(x, y, kLampRx * kLitPad, kLampRy * kLitPad, kLitX, kSpriteY, kLitW, kLitH, level * opacity);
    });
    int count = 0;
    everyLamp([&](float, float, bool on, float) { count += on; });
    const float share = std::sqrt(std::min(kGlareLamps / float(std::max(count, 1)), 1.0f));
    const float flare = kRestHalo + (1.0f - kRestHalo) * clamp01(state.glow) * share;
    everyLamp([&](float x, float y, bool on, float level) {
        tile(x, y, kHaloX, kHaloY, kHaloTexX, kSpriteY, kHaloTex, kHaloTex, (on ? flare : kRestHalo * level) * opacity);
    });
    return overlay;
}

}  // namespace led
}  // namespace nfs3hp
