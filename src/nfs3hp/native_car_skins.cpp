#include "native_car_skins.h"
#include <lib/file.h>
#include <lib/winapp.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <memory>
#include <string>
#include <unordered_map>

namespace nfs3hp
{
namespace
{

constexpr const char* kCarsFolder = "gamedata/carmodel/";
constexpr const char* kSkinPattern = "*/car00-hd.png";
constexpr const char* kPictureName = "car00.tga";
constexpr int kMostSide = 4096;
constexpr std::size_t kKeptPictures = 3;       // decoded ones kept in memory, 16 MB each at 2048
constexpr std::size_t kMostPending = 16;       // painted, not yet uploaded
constexpr std::size_t kTgaHeader = 18;
constexpr unsigned kTgaTopDown = 0x20;         // the descriptor's bit: first row at the top

/* The alpha of car00.tga's texels: under 0x80 takes the car's colour, 0xff its
 * own.  An HD picture's texels between kPaintAlpha, what the game's art has for
 * paint, and 0xff are a mix of the two, so a lamp's edge on the paint is smooth. */
constexpr int kPaintAlpha = 117;
constexpr int kDetailAlpha = 255;
constexpr float kFiveBitLoss = 3.5f;           // the game's shade is five bits, cut short: this much darker on average
constexpr x86::reg8 kNearBlack = 8;            // the darkest the game leaves, black being its chroma key

struct SkinFile
{
    std::string path;
    bool topDown = false;                      // the car00.tga's rows; the PNG's always are
};

struct Picture
{
    int side = 0;
    std::vector<x86::reg8> rgba;               // in the game's row order
};

struct Painted
{
    x86::reg32 side = 0;
    std::vector<x86::reg8> rgba;
};

std::unordered_map<std::uint64_t, SkinFile> s_skins;    // by the car00.tga's texels (hashOf)
std::vector<std::pair<std::string, std::shared_ptr<Picture>>> s_pictures;   // the latest last
std::unordered_map<x86::reg32, Painted> s_painted;      // by the game's texels, till they are uploaded

bool skinsEnabled()
{
    static const bool on = []() {
        const char* value = SDL_getenv("NFS_CAR_SKINS");
        return !value || (SDL_strcmp(value, "0") != 0 && SDL_strcasecmp(value, "off") != 0);
    }();
    return on;
}

std::uint64_t hashOf(const x86::reg8* data, std::size_t bytes)
{
    std::uint64_t hash = 0xcbf29ce484222325ull;   // FNV-1a
    for (std::size_t i = 0; i < bytes; ++i)
        hash = (hash ^ data[i]) * 0x100000001b3ull;
    return hash;
}

/* Every car's HD picture there is, known by the texels of the car00.tga beside
 * it -- which is all sub_49cd00 has of the car.  Read once. */
void findSkins()
{
    static bool done = false;
    if (done)
        return;
    done = true;
    const std::string root = win32::File::dataDirectory() + kCarsFolder;
    int count = 0;
    char** files = SDL_GlobDirectory(root.c_str(), kSkinPattern, SDL_GLOB_CASEINSENSITIVE, &count);
    for (int i = 0; files && i < count; ++i)
    {
        const std::string path = root + files[i];
        const std::string tga = path.substr(0, path.find_last_of("/\\") + 1) + kPictureName;
        std::size_t length = 0;
        x86::reg8* data = static_cast<x86::reg8*>(SDL_LoadFile(tga.c_str(), &length));
        bool known = false;
        if (data && length > kTgaHeader)
        {
            const std::size_t w = data[12] | data[13] << 8, h = data[14] | data[15] << 8;
            const std::size_t at = kTgaHeader + data[0], bytes = w * h * 4;
            if (data[16] == 32 && bytes && at + bytes <= length)
            {
                s_skins[hashOf(data + at, bytes)] = SkinFile{ path, (data[17] & kTgaTopDown) != 0 };
                known = true;
            }
        }
        SDL_free(data);
        if (!known)
            SDL_Log("[SKIN] %s: no 32-bit %s beside it, left out", path.c_str(), kPictureName);
    }
    SDL_free(files);
    if (!s_skins.empty())
        SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[SKIN] %d HD car textures", int(s_skins.size()));
}

std::shared_ptr<Picture> pictureOf(const SkinFile& file)
{
    for (std::size_t i = 0; i < s_pictures.size(); ++i)
        if (s_pictures[i].first == file.path)
        {
            std::rotate(s_pictures.begin() + std::ptrdiff_t(i), s_pictures.begin() + std::ptrdiff_t(i) + 1, s_pictures.end());
            return s_pictures.back().second;
        }
    std::shared_ptr<Picture> picture;          // null, and kept so, for one that cannot be read
    SDL_Surface* loaded = SDL_LoadPNG(file.path.c_str());
    SDL_Surface* rgba = loaded ? SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_ABGR8888) : nullptr;
    SDL_DestroySurface(loaded);
    const int side = rgba ? rgba->w : 0;
    if (rgba && rgba->h == side && side >= 1 && side <= kMostSide && (side & (side - 1)) == 0)
    {
        picture = std::make_shared<Picture>();
        picture->side = side;
        const std::size_t row = std::size_t(side) * 4;
        picture->rgba.resize(row * std::size_t(side));
        for (int y = 0; y < side; ++y)
            std::memcpy(&picture->rgba[std::size_t(file.topDown ? y : side - 1 - y) * row],
                        static_cast<const x86::reg8*>(rgba->pixels) + std::size_t(y) * std::size_t(rgba->pitch), row);
    }
    else
        SDL_Log("[SKIN] %s: not a square PNG, a power of two up to %d: %s", file.path.c_str(), kMostSide,
                rgba ? "left out" : SDL_GetError());
    SDL_DestroySurface(rgba);
    if (s_pictures.size() >= kKeptPictures)
        s_pictures.erase(s_pictures.begin());
    s_pictures.emplace_back(file.path, picture);
    return picture;
}

/* The car's colour at full brightness, 0 to 1 a channel, as sub_49ca50 makes
 * RGB of hue and saturation (0 to 255, six sixths of 256 / 6): at any
 * brightness it is this times it, so the texels need only that. */
void colourOf(x86::reg32 hue, x86::reg32 saturation, float (&rgb)[3])
{
    const float h = float(hue) * 6.0f / 256.0f, s = float(saturation) / 256.0f;
    const int sector = int(h) % 6;
    const float f = h - std::floor(h);
    const float p = 1.0f - s, q = 1.0f - s * f, t = 1.0f - s * (1.0f - f);
    const float table[6][3] = { { 1, t, p }, { q, 1, p }, { p, 1, t }, { p, q, 1 }, { t, p, 1 }, { 1, p, q } };
    std::copy(table[sector], table[sector] + 3, rgb);
}

}  // namespace

/* sub_49cd00: eax the texels to make, edx the archive's picture (B G R A), ebx
 * and ecx its size; on the stack the size to make, then the primary colour --
 * hue, saturation, brightness and 0xff less the shade that is full brightness
 * (four doublewords, null for none) -- and the secondary, which only texels
 * between 0x80 and 0xff take and an HD picture has none of. */
void noteCarSkin(win32::WinApplication* app, x86::CPU& cpu)
{
    if (!skinsEnabled())
        return;
    const x86::reg32 dst = cpu.eax, src = cpu.edx, width = cpu.ebx, height = cpu.ecx;
    if (!dst || !src || !width || !height || width > x86::reg32(kMostSide) || height > x86::reg32(kMostSide))
        return;
    s_painted.erase(dst);                      // these texels are another picture's from here on
    findSkins();
    if (s_skins.empty())
        return;
    const auto found = s_skins.find(hashOf(&app->getMemory<x86::reg8>(src), std::size_t(width) * height * 4));
    if (found == s_skins.end())
        return;
    const std::shared_ptr<Picture> picture = pictureOf(found->second);
    if (!picture)
        return;

    const x86::reg32 paint = app->getMemory<x86::reg32>(cpu.esp + 0xc);
    float colour[3] = { 1.0f, 1.0f, 1.0f };
    float bright[256] = {};                    // the painted brightness, 0 to 255, by the texel's shade
    if (paint)
    {
        colourOf(app->getMemory<x86::reg32>(paint), app->getMemory<x86::reg32>(paint + 4), colour);
        const float value = float(app->getMemory<x86::reg32>(paint + 8));
        const x86::reg32 less = app->getMemory<x86::reg32>(paint + 0xc);
        const float full = less < 0xff ? float(0xff - less) : 1.0f;
        for (int i = 0; i < 256; ++i)
            bright[i] = std::min(value * std::max(float(i) - kFiveBitLoss, 0.0f) / full, 255.0f);
    }

    Painted made;
    made.side = x86::reg32(picture->side);
    made.rgba.resize(picture->rgba.size());
    const x86::reg8* in = picture->rgba.data();
    x86::reg8* out = made.rgba.data();
    for (std::size_t left = made.rgba.size() / 4; left != 0; --left, in += 4, out += 4)
    {
        const int alpha = in[3];
        if (paint && alpha == 0)
        {
            std::fill(out, out + 4, x86::reg8(0));   // the key round a cut-out: nothing, as sub_49cc50 leaves it
            continue;
        }
        if (paint && alpha < kDetailAlpha)
        {
            const float share = std::min(float(kDetailAlpha - alpha) / float(kDetailAlpha - kPaintAlpha), 1.0f);
            const float v = bright[in[2]];     // the game's shade is the blue
            for (int c = 0; c < 3; ++c)
                out[c] = x86::reg8(v * colour[c] * share + float(in[c]) * (1.0f - share) + 0.5f);
        }
        else
            std::copy(in, in + 3, out);
        if (out[0] < kNearBlack && out[1] < kNearBlack && out[2] < kNearBlack)
            out[2] = kNearBlack;
        out[3] = alpha ? 255 : 0;
    }
    if (s_painted.size() >= kMostPending)
        s_painted.clear();
    s_painted[dst] = std::move(made);
}

bool takeCarSkin(x86::reg32 texels, x86::reg32& side, std::vector<x86::reg8>& rgba)
{
    const auto at = s_painted.find(texels);
    if (at == s_painted.end())
        return false;
    side = at->second.side;
    rgba = std::move(at->second.rgba);
    s_painted.erase(at);
    return true;
}

}  // namespace nfs3hp
