#include "native_hud_font.h"
#include <SDL3/SDL.h>
#include <cstdint>
#include <cstring>
#include <string>

/* Port: the HUD's NFS Velocity font -- the letters of AIR TIME, SLIPSTREAMING
 * and the other action labels -- read from the atlas tools/make_velocity_font.py
 * bakes from assets/fonts/NFSVelocity.ttf (copied beside the executable by
 * CMakeLists.txt).  It fills the same HudFont as the game's own font
 * (native_hud_font.cpp), so hudTextAdvance and addHudText draw it as they
 * draw that one; the picture goes in the overlay's font slot.
 *
 * Each letter is white over a soft dark edge; the same code plus
 * kVelocityGlow is a blurred white copy of it, drawn under the letter in green
 * at night for a glow (velocityGlowText).  The font has only capitals (its
 * lower case are capitals too), the digits, the space and ! % ' + , - . / :;
 * anything else is drawn as a space. */
namespace nfs3hp
{

namespace
{
constexpr const char* kAtlasFile = "assets/fonts/velocity-atlas.png";
constexpr const char* kMetricsFile = "assets/fonts/velocity-atlas.txt";
}  // namespace

bool readVelocityFont(OverlayArt& out, HudFont& font)
{
    const char* base = SDL_GetBasePath();
    const std::string root = base ? base : "";
    std::size_t size = 0;
    char* text = static_cast<char*>(SDL_LoadFile((root + kMetricsFile).c_str(), &size));
    if (!text)
    {
        SDL_Log("[FONT] cannot read %s%s (%s)", root.c_str(), kMetricsFile, SDL_GetError());
        return false;
    }
    int atlasW = 0, atlasH = 0;
    font = HudFont{};
    std::string all(text, size);
    SDL_free(text);
    std::size_t at = 0;
    while (at < all.size())
    {
        std::size_t end = all.find('\n', at);
        if (end == std::string::npos)
            end = all.size();
        const std::string line = all.substr(at, end - at);
        at = end + 1;
        int code, x, y, w, h, advance, left, top;
        float capH, capTop;
        if (SDL_sscanf(line.c_str(), "size %d %d", &atlasW, &atlasH) == 2)
            continue;
        if (SDL_sscanf(line.c_str(), "cap %f %f", &capH, &capTop) == 2)
        {
            font.capTexels = capH;
            font.capTop = capTop;
            continue;
        }
        if (SDL_sscanf(line.c_str(), "glyph %d %d %d %d %d %d %d %d", &code, &x, &y, &w, &h, &advance, &left, &top)
                == 8
            && code >= 0 && code < 256)
        {
            HudGlyph& g = font.glyphs[code];
            g.x = x;
            g.y = y;
            g.w = w;
            g.h = h;
            g.advance = advance;
            g.left = left;
            g.top = top;
            g.known = true;
        }
    }
    if (atlasW <= 0 || atlasH <= 0 || !font.glyphs[' '].known)
    {
        SDL_Log("[FONT] %s has no size or no space", kMetricsFile);
        return false;
    }

    SDL_Surface* loaded = SDL_LoadPNG((root + kAtlasFile).c_str());
    if (!loaded)
    {
        SDL_Log("[FONT] cannot load %s%s (%s)", root.c_str(), kAtlasFile, SDL_GetError());
        return false;
    }
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
    SDL_DestroySurface(loaded);
    if (!rgba || rgba->w != atlasW || rgba->h != atlasH)
    {
        SDL_Log("[FONT] %s is not %dx%d RGBA", kAtlasFile, atlasW, atlasH);
        if (rgba)
            SDL_DestroySurface(rgba);
        return false;
    }
    out.fontW = atlasW;
    out.fontH = atlasH;
    out.font.resize(std::size_t(atlasW) * std::size_t(atlasH) * 4);
    for (int y = 0; y < atlasH; ++y)
        std::memcpy(out.font.data() + std::size_t(y) * std::size_t(atlasW) * 4,
                    static_cast<const std::uint8_t*>(rgba->pixels) + std::size_t(y) * std::size_t(rgba->pitch),
                    std::size_t(atlasW) * 4);
    SDL_DestroySurface(rgba);
    for (std::size_t i = 0; i < out.font.size(); i += 4)   // premultiplied, as the overlay's pictures are
        for (std::size_t c = 0; c < 3; ++c)
            out.font[i + c] = std::uint8_t((unsigned(out.font[i + c]) * out.font[i + 3] + 127) / 255);
    SDL_Log("[FONT] NFS Velocity loaded from %s", kAtlasFile);
    return true;
}

void velocityGlowText(std::vector<OverlayQuad>& quads, const OverlayArt& art, const HudFont& font, float x, float y,
                      float scale, const char* text, const float colour[3], float alpha)
{
    std::string glow;
    for (const char* c = text; *c; ++c)
    {
        const unsigned char letter = static_cast<unsigned char>(SDL_toupper(static_cast<unsigned char>(*c)));
        const unsigned code = letter + kVelocityGlow;
        // a letter with no glow (the space, one the font has not) keeps its advance
        glow.push_back(code < 256 && font.glyphs[code].known ? char(code) : char(letter));
    }
    // the glows' advances are the letters' own, so the glow lies under the text
    addHudText(quads, art, font, x, y, scale, glow.c_str(), colour, alpha);
}

}  // namespace nfs3hp
