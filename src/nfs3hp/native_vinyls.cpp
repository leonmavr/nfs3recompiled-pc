#include "native_vinyls.h"
#include "native_car_skins.h"
#include "native_vinyl_menu.h"
#include "native_settings.h"
#include <lib/winapp.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <locale>
#include <sstream>
#include <string>
#include <unordered_map>

namespace nfs3hp
{
namespace
{

constexpr x86::reg32 kClippedFanBase = 0x7cdbb0;
constexpr x86::reg32 kVertexStride = 0x20;
constexpr x86::reg32 kFceHeaderSize = 0x1f04;
constexpr x86::reg32 kViewport = 0x7cda70;   // left, top, width, height
constexpr x86::reg32 kPolyStride = 0x84;
constexpr unsigned kVinylPageShift = 12;     // 4 KB pages

struct VinylColorPreset
{
    const char* name;
    float rgb[3];
};

constexpr VinylColorPreset kVinylColors[kVinylColorCount] = {
    { "White",  { 0.94f, 0.94f, 0.92f } },
    { "Black",  { 0.09f, 0.09f, 0.11f } },
    { "Red",    { 0.86f, 0.12f, 0.12f } },
    { "Yellow", { 0.95f, 0.78f, 0.10f } },
    { "Blue",   { 0.12f, 0.34f, 0.88f } },
    { "Silver", { 0.76f, 0.78f, 0.82f } },
    { "Orange", { 0.94f, 0.40f, 0.08f } },
    { "Green",  { 0.12f, 0.68f, 0.24f } },
};

constexpr const char* kVinylDesignNames[kVinylMenuDesignCount] = {
    "None",
    "Twin Stripes",
    "Offset Stripe",
    "Side Stripes",
};

struct VinylConfig
{
    bool enabled = true;
    bool applyToAll = false;
    bool hasCustomColor = false;
    bool autoColor = false;
    bool testDemo = false;
    bool testDemoFlip = false;
    bool testDemoStress = false;
    float customRgb[3] = { 0.94f, 0.94f, 0.92f };
    VinylStyle initial;
};

int parseHexColor(const char* name, float (&rgb)[3])
{
    if (!name || name[0] != '#' || SDL_strlen(name) != 7)
        return 0;
    auto hexVal = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    int vals[6];
    for (int i = 0; i < 6; ++i)
    {
        vals[i] = hexVal(name[1 + i]);
        if (vals[i] < 0)
            return 0;
    }
    rgb[0] = float((vals[0] << 4) | vals[1]) / 255.0f;
    rgb[1] = float((vals[2] << 4) | vals[3]) / 255.0f;
    rgb[2] = float((vals[4] << 4) | vals[5]) / 255.0f;
    return 1;
}

int parsePresetColor(const char* name)
{
    if (!name || !*name)
        return -1;
    if (SDL_strcasecmp(name, "white") == 0) return 0;
    if (SDL_strcasecmp(name, "black") == 0) return 1;
    if (SDL_strcasecmp(name, "red") == 0) return 2;
    if (SDL_strcasecmp(name, "yellow") == 0 || SDL_strcasecmp(name, "gold") == 0) return 3;
    if (SDL_strcasecmp(name, "blue") == 0) return 4;
    if (SDL_strcasecmp(name, "silver") == 0 || SDL_strcasecmp(name, "grey") == 0
        || SDL_strcasecmp(name, "gray") == 0) return 5;
    if (SDL_strcasecmp(name, "orange") == 0) return 6;
    if (SDL_strcasecmp(name, "green") == 0) return 7;
    return -1;
}

VinylConfig parseConfig()
{
    VinylConfig cfg;
    const char* demoEnv = SDL_getenv("NFS_VINYLS_TEST_DEMO");
    if (demoEnv && *demoEnv && SDL_strcmp(demoEnv, "0") != 0)
    {
        cfg.testDemo = true;
        cfg.testDemoFlip = (SDL_strcasecmp(demoEnv, "flip") == 0);
        cfg.testDemoStress = (SDL_strcasecmp(demoEnv, "stress") == 0);
    }
    const char* env = SDL_getenv("NFS_VINYLS");
    if (!env || !*env)
        return cfg;
    std::string raw(env);
    std::string patPart = raw;
    std::string colPart;
    std::string symPart;
    const std::size_t colon1 = raw.find(':');
    if (colon1 != std::string::npos)
    {
        patPart = raw.substr(0, colon1);
        const std::size_t colon2 = raw.find(':', colon1 + 1);
        if (colon2 != std::string::npos)
        {
            colPart = raw.substr(colon1 + 1, colon2 - colon1 - 1);
            symPart = raw.substr(colon2 + 1);
        }
        else
        {
            colPart = raw.substr(colon1 + 1);
        }
    }
    if (SDL_strcasecmp(patPart.c_str(), "0") == 0 || SDL_strcasecmp(patPart.c_str(), "off") == 0
        || SDL_strcasecmp(patPart.c_str(), "false") == 0)
    {
        cfg.enabled = false;
        return cfg;
    }
    if (patPart.empty() || SDL_strcasecmp(patPart.c_str(), "1") == 0 || SDL_strcasecmp(patPart.c_str(), "on") == 0)
    {
        cfg.enabled = true;
        cfg.applyToAll = false;
        cfg.initial.pattern = 0;
        return cfg;
    }

    cfg.enabled = true;
    cfg.applyToAll = true;
    cfg.autoColor = true;
    if (SDL_strcasecmp(patPart.c_str(), "none") == 0)
        cfg.initial.pattern = 0;
    else if (SDL_strcasecmp(patPart.c_str(), "dual") == 0 || SDL_strcasecmp(patPart.c_str(), "twin") == 0)
        cfg.initial.pattern = 1;
    else if (SDL_strcasecmp(patPart.c_str(), "offset") == 0 || SDL_strcasecmp(patPart.c_str(), "asym") == 0
             || SDL_strcasecmp(patPart.c_str(), "asymmetric") == 0)
    {
        cfg.initial.pattern = 2;
        cfg.initial.symmetry = false;
    }
    else if (SDL_strcasecmp(patPart.c_str(), "side") == 0 || SDL_strcasecmp(patPart.c_str(), "rocker") == 0
             || SDL_strcasecmp(patPart.c_str(), "sill") == 0)
        cfg.initial.pattern = 3;
    else if (SDL_strcasecmp(patPart.c_str(), "single") == 0 || SDL_strcasecmp(patPart.c_str(), "center") == 0
             || SDL_strcasecmp(patPart.c_str(), "broad") == 0)
        cfg.initial.pattern = 4;
    else if (SDL_strcasecmp(patPart.c_str(), "combo") == 0 || SDL_strcasecmp(patPart.c_str(), "racing") == 0
             || SDL_strcasecmp(patPart.c_str(), "rally") == 0 || SDL_strcasecmp(patPart.c_str(), "full") == 0)
        cfg.initial.pattern = 5;
    else if (SDL_strcasecmp(patPart.c_str(), "diagonal") == 0 || SDL_strcasecmp(patPart.c_str(), "slash") == 0
             || SDL_strcasecmp(patPart.c_str(), "drift") == 0)
        cfg.initial.pattern = 6;
    else if (SDL_strcasecmp(patPart.c_str(), "chevron") == 0 || SDL_strcasecmp(patPart.c_str(), "hood") == 0
             || SDL_strcasecmp(patPart.c_str(), "v") == 0)
        cfg.initial.pattern = 7;
    else if (SDL_strcasecmp(patPart.c_str(), "random") == 0 || SDL_strcasecmp(patPart.c_str(), "mix") == 0
             || SDL_strcasecmp(patPart.c_str(), "all") == 0)
        cfg.initial.pattern = 8;
    else
        cfg.initial.pattern = 1;

    if (!colPart.empty())
    {
        if (SDL_strcasecmp(colPart.c_str(), "sym") == 0 || SDL_strcasecmp(colPart.c_str(), "symon") == 0)
            cfg.initial.symmetry = true;
        else if (SDL_strcasecmp(colPart.c_str(), "asym") == 0 || SDL_strcasecmp(colPart.c_str(), "symoff") == 0)
            cfg.initial.symmetry = false;
        else if (SDL_strcasecmp(colPart.c_str(), "auto") == 0)
            cfg.autoColor = true;
        else
        {
            const int idx = parsePresetColor(colPart.c_str());
            if (idx >= 0)
            {
                cfg.initial.colorIndex = idx;
                cfg.autoColor = false;
            }
            else if (SDL_strcasecmp(colPart.c_str(), "cyan") == 0)
            {
                cfg.customRgb[0] = 0.10f; cfg.customRgb[1] = 0.82f; cfg.customRgb[2] = 0.90f;
                cfg.hasCustomColor = true;
                cfg.autoColor = false;
            }
            else if (parseHexColor(colPart.c_str(), cfg.customRgb))
            {
                cfg.hasCustomColor = true;
                cfg.autoColor = false;
            }
        }
    }
    if (!symPart.empty())
    {
        if (SDL_strcasecmp(symPart.c_str(), "sym") == 0 || SDL_strcasecmp(symPart.c_str(), "on") == 0
            || SDL_strcasecmp(symPart.c_str(), "1") == 0)
            cfg.initial.symmetry = true;
        else if (SDL_strcasecmp(symPart.c_str(), "asym") == 0 || SDL_strcasecmp(symPart.c_str(), "off") == 0
                 || SDL_strcasecmp(symPart.c_str(), "0") == 0)
            cfg.initial.symmetry = false;
    }
    return cfg;
}

const VinylConfig& config()
{
    static const VinylConfig cfg = parseConfig();
    return cfg;
}

bool s_stateInitialized = false;
VinylStyle s_committed;
VinylStyle s_preview;
bool s_previewing = false;
bool s_userTouchedColor = false;

bool s_catalogLoaded = false;
std::vector<VinylCatalogEntry> s_catalog;

std::unordered_map<std::string, std::vector<PlacedVinyl>> s_carLayers;
constexpr std::size_t kUndoSteps = 64;
std::unordered_map<std::string, std::vector<std::vector<PlacedVinyl>>> s_carHistory;   // each car's, oldest first
std::vector<PlacedVinyl> s_emptyLayers;
std::string s_currentCarFolder;
bool s_currentCarIsCop = false;
bool s_hasGhost = false;
PlacedVinyl s_ghost;

std::string currentCarKey()
{
    return s_currentCarFolder.empty() ? std::string("__default__") : s_currentCarFolder;
}

/* The current car's decals about to change: kept for undoCarVinyls. */
void rememberLayers()
{
    const std::string key = currentCarKey();
    auto& history = s_carHistory[key];
    if (history.size() >= kUndoSteps)
        history.erase(history.begin());
    history.push_back(s_carLayers[key]);
}

/* ---------------------------------------------------------------------------
 * Vinyl sets on disk
 * ------------------------------------------------------------------------- */
namespace vinylset
{
constexpr const char* kFolder = "vinyls/";
constexpr const char* kExtension = ".vinyl";
constexpr const char* kHeader = "nfs3-vinyl-set";
constexpr int kVersion = 1;
constexpr const char* kDecal = "decal";
// What a decal read from a file is kept within.
constexpr float kPlaceMost = 2.0f;      // shares of the car's half size
constexpr float kScaleLeast = 0.05f, kScaleMost = 4.0f;
constexpr float kAngleMost = 6.2831853f;

std::string folder()
{
    const std::string& ini = settingsFile();
    const std::size_t slash = ini.find_last_of('/');
    if (slash != std::string::npos)
        return ini.substr(0, slash + 1) + kFolder;
    const char* base = SDL_GetBasePath();
    return std::string(base ? base : "") + kFolder;
}

bool validName(const std::string& name)
{
    return !name.empty() && name.size() <= kVinylSetNameLength && name.front() != ' ' && name.back() != ' '
           && std::all_of(name.begin(), name.end(), vinylSetNameChar);
}

std::string path(const std::string& name)
{
    return folder() + name + kExtension;
}

/* The numbers after a decal's id, in the order they are written. */
bool readDecal(std::istringstream& in, PlacedVinyl& p)
{
    unsigned rgb = 0;
    int symmetry = 0, mirror = 0, flip = 0;
    std::string colour;
    if (!(in >> p.pos[0] >> p.pos[1] >> p.pos[2] >> p.normal[0] >> p.normal[1] >> p.normal[2] >> p.scale >> p.angle
          >> colour >> symmetry >> mirror >> flip))
        return false;
    if (colour.size() != 7 || std::sscanf(colour.c_str(), "#%6x", &rgb) != 1)
        return false;
    for (float value : { p.pos[0], p.pos[1], p.pos[2], p.normal[0], p.normal[1], p.normal[2], p.scale, p.angle })
        if (!std::isfinite(value))
            return false;
    for (int i = 0; i < 3; ++i)
    {
        p.pos[i] = std::clamp(p.pos[i], -kPlaceMost, kPlaceMost);
        p.normal[i] = std::clamp(p.normal[i], -1.0f, 1.0f);
        p.color[i] = float(rgb >> (16 - 8 * i) & 0xff) / 255.0f;
    }
    p.scale = std::clamp(p.scale, kScaleLeast, kScaleMost);
    p.angle = std::clamp(p.angle, -kAngleMost, kAngleMost);
    p.symmetry = symmetry != 0;
    p.mirrorX = mirror != 0;
    p.flipY = flip != 0;
    return true;
}
}  // namespace vinylset

void ensureState()
{
    if (!s_stateInitialized)
    {
        s_stateInitialized = true;
        s_committed = config().initial;
        s_preview = s_committed;
    }
}

bool isCopFolderName(const std::string& folder)
{
    if (folder.empty())
        return false;
    return folder == "lcop" || folder == "vcop" || folder.find("cop") == 1;
}

void seedDemoLayers(std::vector<PlacedVinyl>& layers)
{
    const int twinIdx = findVinylCatalogIndex("stripe_twin");
    const int flameIdx = findVinylCatalogIndex("flame_red");
    const int skullIdx = findVinylCatalogIndex("ace_skull");
    if (twinIdx >= 0)
    {
        PlacedVinyl l;
        l.catalogIndex = twinIdx;
        l.pos[0] = 0.0f; l.pos[1] = 0.60f; l.pos[2] = 0.0f;
        l.normal[0] = 0.0f; l.normal[1] = 1.0f; l.normal[2] = 0.0f;
        l.scale = 0.58f;
        l.angle = 0.0f;
        vinylColorRgb(0, l.color); // White
        l.symmetry = false;
        layers.push_back(l);
    }
    if (flameIdx >= 0)
    {
        PlacedVinyl l;
        l.catalogIndex = flameIdx;
        l.pos[0] = 0.92f; l.pos[1] = -0.10f; l.pos[2] = 0.08f;
        l.normal[0] = 1.0f; l.normal[1] = 0.0f; l.normal[2] = 0.0f;
        l.scale = 0.85f;
        l.angle = 0.0f;
        vinylColorRgb(0, l.color);
        l.symmetry = true;
        l.mirrorX = config().testDemoFlip;
        layers.push_back(l);
    }
    if (skullIdx >= 0)
    {
        PlacedVinyl l;
        l.catalogIndex = skullIdx;
        l.pos[0] = 0.0f; l.pos[1] = 0.16f; l.pos[2] = 0.52f;
        l.normal[0] = 0.0f; l.normal[1] = 1.0f; l.normal[2] = 0.0f;
        l.scale = 0.58f;
        l.angle = 0.0f;
        vinylColorRgb(0, l.color);
        l.symmetry = false;
        l.flipY = config().testDemoFlip;
        layers.push_back(l);
    }
    if (config().testDemoStress)
    {
        // Place 17 additional decals (20 total) well past the old 11-12 limit
        const auto& cat = vinylCatalog();
        if (!cat.empty())
        {
            for (int i = 0; i < 17; ++i)
            {
                PlacedVinyl l;
                l.catalogIndex = (i * 3) % int(cat.size());
                l.pos[0] = (i % 2 == 0) ? 0.90f : -0.90f;
                l.pos[1] = -0.22f + float(i % 4) * 0.11f;
                l.pos[2] = -0.60f + float(i / 4) * 0.30f;
                l.normal[0] = (i % 2 == 0) ? 1.0f : -1.0f;
                l.normal[1] = 0.0f;
                l.normal[2] = 0.0f;
                l.scale = 0.24f;
                l.angle = float(i) * 0.2f;
                vinylColorRgb(i % kVinylColorCount, l.color);
                l.symmetry = (i % 3 == 0);
                layers.push_back(l);
            }
        }
    }
}

void ensureDemoForFolder(const std::string& folder, bool isCop)
{
    if (!config().testDemo || isCop)
        return;
    const std::string key = folder.empty() ? std::string("__default__") : folder;
    auto& layers = s_carLayers[key];
    if (layers.empty())
        seedDemoLayers(layers);
}

void loadCatalog()
{
    if (s_catalogLoaded)
        return;
    s_catalogLoaded = true;
    std::string path;
    if (const char* base = SDL_GetBasePath())
        path = std::string(base) + "assets/vinyls/manifest.txt";
    std::ifstream in(path);
    if (!in.is_open())
        in.open("assets/vinyls/manifest.txt");
    if (!in.is_open())
    {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[VINYL] manifest.txt not found (tried %s)", path.c_str());
        return;
    }
    std::string line;
    while (std::getline(in, line))
    {
        if (line.empty() || line[0] == '#')
            continue;
        std::vector<std::string> fields;
        std::stringstream ss(line);
        std::string tok;
        while (std::getline(ss, tok, '|'))
            fields.push_back(tok);
        if (fields.size() < 10)
            continue;
        VinylCatalogEntry e;
        e.id = fields[0];
        e.name = fields[1];
        e.category = fields[2];
        e.tintable = (fields[3] == "1");
        e.strip = (fields[4] == "1");
        e.uvRect[0] = std::strtof(fields[5].c_str(), nullptr);
        e.uvRect[1] = std::strtof(fields[6].c_str(), nullptr);
        e.uvRect[2] = std::strtof(fields[7].c_str(), nullptr);
        e.uvRect[3] = std::strtof(fields[8].c_str(), nullptr);
        e.aspect = std::strtof(fields[9].c_str(), nullptr);
        s_catalog.push_back(std::move(e));
    }
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[VINYL] Loaded %zu decal entries from manifest", s_catalog.size());
}

bool vinylTraceOn()
{
    static const bool on = []() {
        const char* env = SDL_getenv("NFS_VINYLS_TRACE");
        return env && *env && SDL_strcmp(env, "0") != 0;
    }();
    return on;
}

struct PendingMask
{
    x86::reg32 side = 0;
    std::vector<x86::reg8> rg;
};

std::unordered_map<x86::reg32, PendingMask> s_pendingMasks;

struct VinylVertexRange
{
    x86::reg32 first = 0;
    x86::reg32 end = 0;
    std::vector<std::int16_t> coords;   // 4 int16s per vertex
};

struct PickPart
{
    x86::reg32 screenFirst = 0;
    x86::reg32 vertexCount = 0;
    x86::reg32 polygonsBase = 0;
    x86::reg32 triFirst = 0;
    x86::reg32 triCount = 0;
    std::vector<float> localPos;        // 3 normalized floats per vertex
};

std::vector<VinylVertexRange> s_vinylRanges;
std::vector<PickPart> s_pickParts;
std::vector<PickPart> s_lastPickParts;
std::vector<std::uint64_t> s_vinylPages(std::size_t(1) << (32 - kVinylPageShift - 6));

std::int16_t s_clippedCoords[16][4] = {};
std::size_t s_clippedCount = 0;

void markVinylPages(x86::reg32 first, x86::reg32 end, bool on)
{
    if (end <= first)
        return;
    for (x86::reg32 page = first >> kVinylPageShift, last = (end - 1) >> kVinylPageShift; page <= last; ++page)
    {
        const std::uint64_t bit = std::uint64_t(1) << (page & 63);
        if (on)
            s_vinylPages[page >> 6] |= bit;
        else
            s_vinylPages[page >> 6] &= ~bit;
    }
}

inline bool onVinylPage(x86::reg32 vertex)
{
    const x86::reg32 page = vertex >> kVinylPageShift;
    return ((s_vinylPages[page >> 6] >> (page & 63)) & 1u) != 0;
}

std::string lowerNameAt(win32::WinApplication* app, x86::reg32 address)
{
    std::string out;
    out.reserve(64);
    for (x86::reg32 i = 0; i < 64; ++i)
    {
        const char c = char(app->getMemory<x86::reg8>(address + i));
        if (c == '\0')
            break;
        out.push_back(char(SDL_tolower(static_cast<unsigned char>(c))));
    }
    return out;
}

bool endsWith(const std::string& s, const char* suffix)
{
    const std::size_t len = std::strlen(suffix);
    return s.size() >= len && s.compare(s.size() - len, len, suffix) == 0;
}

bool isBodyPartForVinyl(const std::string& name)
{
    if (name.find("wheel") != std::string::npos)
        return false;
    if (name.find("headlight") != std::string::npos)
        return false;
    if (name == ":hh" || name == ":ol" || name == ":oc")
        return false;
    if (name.size() == 5 && (name[0] == ':' || name[0] == ';') && name[4] == 'w')
        return false;
    if (endsWith(name, " fl") || endsWith(name, " fr") || endsWith(name, " rl") || endsWith(name, " rr"))
        return false;
    return true;
}

inline std::int16_t encodeCoord(float normalized)
{
    const float clamped = std::clamp(normalized / 1.25f, -1.0f, 1.0f);
    return std::int16_t(std::lround(clamped * 32767.0f));
}

void buildActiveLayers(std::vector<win32::glide2x::VinylLayer>& out)
{
    out.clear();
    if (s_currentCarIsCop)
        return;
    const auto& cat = vinylCatalog();
    if (cat.empty())
        return;
    const std::string key = currentCarKey();
    auto it = s_carLayers.find(key);
    auto pushLayer = [&](const PlacedVinyl& p) {
        if (out.size() >= std::size_t(win32::glide2x::kMaxVinylLayers + 1))
            return;
        if (p.catalogIndex < 0 || std::size_t(p.catalogIndex) >= cat.size())
            return;
        const VinylCatalogEntry& e = cat[std::size_t(p.catalogIndex)];
        win32::glide2x::VinylLayer l;
        l.pos[0] = p.pos[0]; l.pos[1] = p.pos[1]; l.pos[2] = p.pos[2];
        l.normal[0] = p.normal[0]; l.normal[1] = p.normal[1]; l.normal[2] = p.normal[2];
        l.scale = p.scale;
        l.angle = p.angle;
        l.uvRect[0] = e.uvRect[0]; l.uvRect[1] = e.uvRect[1];
        l.uvRect[2] = e.uvRect[2]; l.uvRect[3] = e.uvRect[3];
        std::copy(p.color, p.color + 3, l.color);
        l.aspect = e.aspect;
        l.tintable = e.tintable;
        l.strip = e.strip;
        l.symmetry = p.symmetry;
        l.mirrorX = p.mirrorX;
        l.flipY = p.flipY;
        out.push_back(l);
    };
    if (it != s_carLayers.end())
    {
        for (const PlacedVinyl& p : it->second)
        {
            if (out.size() >= std::size_t(win32::glide2x::kMaxVinylLayers))
                break;
            pushLayer(p);
        }
    }
    if (s_hasGhost)
        pushLayer(s_ghost);
}

}  // namespace

bool vinylsEnabled()
{
    return config().enabled;
}

int vinylPatternSetting()
{
    ensureState();
    return s_previewing ? s_preview.pattern : s_committed.pattern;
}

bool vinylApplyToAll()
{
    return config().applyToAll;
}

const char* vinylDesignName(int pattern)
{
    if (pattern >= 0 && pattern < kVinylMenuDesignCount)
        return kVinylDesignNames[pattern];
    if (pattern == 4) return "Single Center";
    if (pattern == 5) return "Combo";
    if (pattern == 6) return "Diagonal";
    if (pattern == 7) return "Chevron";
    if (pattern == 8) return "Random";
    return "None";
}

const char* vinylColorName(int colorIndex)
{
    const int idx = std::clamp(colorIndex, 0, kVinylColorCount - 1);
    return kVinylColors[idx].name;
}

void vinylColorRgb(int colorIndex, float (&rgb)[3])
{
    const int idx = std::clamp(colorIndex, 0, kVinylColorCount - 1);
    rgb[0] = kVinylColors[idx].rgb[0];
    rgb[1] = kVinylColors[idx].rgb[1];
    rgb[2] = kVinylColors[idx].rgb[2];
}

const std::vector<VinylCatalogEntry>& vinylCatalog()
{
    loadCatalog();
    return s_catalog;
}

int findVinylCatalogIndex(const char* id)
{
    if (!id || !*id)
        return -1;
    const auto& cat = vinylCatalog();
    for (std::size_t i = 0; i < cat.size(); ++i)
        if (cat[i].id == id)
            return int(i);
    return -1;
}

void setCurrentVinylCar(const std::string& folder, bool isCop)
{
    if (!vinylsEnabled())
        return;
    const bool cop = isCop || isCopFolderName(folder);
    const bool changed = (folder != s_currentCarFolder || cop != s_currentCarIsCop);
    s_currentCarFolder = folder;
    s_currentCarIsCop = cop;
    if (cop)
        s_hasGhost = false;
    else
        ensureDemoForFolder(folder, false);
    if (changed)
        syncVinylToRenderer();
}

bool currentVinylCarIsCop()
{
    return s_currentCarIsCop;
}

const std::string& currentVinylCarFolder()
{
    return s_currentCarFolder;
}

const std::vector<PlacedVinyl>& currentCarVinylLayers()
{
    if (s_currentCarIsCop)
        return s_emptyLayers;
    const std::string key = currentCarKey();
    auto it = s_carLayers.find(key);
    return it == s_carLayers.end() ? s_emptyLayers : it->second;
}

void setVinylGhostPreview(const PlacedVinyl* ghost)
{
    if (!vinylsEnabled() || s_currentCarIsCop)
    {
        s_hasGhost = false;
        return;
    }
    if (ghost)
    {
        s_hasGhost = true;
        s_ghost = *ghost;
    }
    else
    {
        s_hasGhost = false;
    }
    syncVinylToRenderer();
}

bool addCarVinylLayer(const PlacedVinyl& layer)
{
    if (!vinylsEnabled() || s_currentCarIsCop)
        return false;
    const std::string key = currentCarKey();
    auto& layers = s_carLayers[key];
    if (layers.size() >= std::size_t(win32::glide2x::kMaxVinylLayers))
        return false;
    rememberLayers();
    layers.push_back(layer);
    syncVinylToRenderer();
    return true;
}

bool removeCarVinylLayerAt(const float pos[3], const float /*normal*/[3])
{
    if (!vinylsEnabled() || s_currentCarIsCop)
        return false;
    const std::string key = currentCarKey();
    auto it = s_carLayers.find(key);
    if (it == s_carLayers.end() || it->second.empty())
        return false;
    auto& layers = it->second;
    int best = -1;
    float bestDist2 = 0.55f * 0.55f;
    for (int i = int(layers.size()) - 1; i >= 0; --i)
    {
        const PlacedVinyl& l = layers[std::size_t(i)];
        auto d2 = [&](float lx, float ly, float lz) {
            const float dx = pos[0] - lx;
            const float dy = (pos[1] - ly) * 0.62f;
            const float dz = (pos[2] - lz) * 1.4f;
            return dx * dx + dy * dy + dz * dz;
        };
        float dist = d2(l.pos[0], l.pos[1], l.pos[2]);
        if (l.symmetry)
            dist = std::min(dist, d2(-l.pos[0], l.pos[1], l.pos[2]));
        if (dist < bestDist2)
        {
            bestDist2 = dist;
            best = i;
        }
    }
    rememberLayers();
    if (best >= 0)
        layers.erase(layers.begin() + best);
    else
        layers.pop_back();
    syncVinylToRenderer();
    return true;
}

bool canUndoCarVinyls()
{
    if (!vinylsEnabled() || s_currentCarIsCop)
        return false;
    const auto it = s_carHistory.find(currentCarKey());
    return it != s_carHistory.end() && !it->second.empty();
}

bool undoCarVinyls()
{
    if (!canUndoCarVinyls())
        return false;
    const std::string key = currentCarKey();
    auto& history = s_carHistory[key];
    s_carLayers[key] = std::move(history.back());
    history.pop_back();
    syncVinylToRenderer();
    return true;
}

void clearCarVinylLayers()
{
    if (!vinylsEnabled() || currentCarVinylLayers().empty())
        return;
    rememberLayers();
    s_carLayers[currentCarKey()].clear();
    syncVinylToRenderer();
}

bool vinylSetNameChar(char c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == ' ' || c == '-' || c == '_';
}

std::vector<std::string> vinylSetNames()
{
    std::vector<std::string> names;
    int count = 0;
    const std::string pattern = std::string("*") + vinylset::kExtension;
    char** files = SDL_GlobDirectory(vinylset::folder().c_str(), pattern.c_str(), 0, &count);
    for (int i = 0; files && i < count; ++i)
    {
        std::string name = files[i];
        name.resize(name.size() - std::strlen(vinylset::kExtension));
        if (vinylset::validName(name))
            names.push_back(std::move(name));
    }
    SDL_free(files);
    std::sort(names.begin(), names.end(), [](const std::string& a, const std::string& b) {
        const int order = SDL_strcasecmp(a.c_str(), b.c_str());
        return order != 0 ? order < 0 : a < b;
    });
    return names;
}

bool vinylSetExists(const std::string& name)
{
    return vinylset::validName(name) && SDL_GetPathInfo(vinylset::path(name).c_str(), nullptr);
}

bool saveVinylSet(const std::string& name)
{
    const std::vector<PlacedVinyl>& layers = currentCarVinylLayers();
    if (!vinylsEnabled() || layers.empty() || !vinylset::validName(name))
        return false;
    const auto& cat = vinylCatalog();
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << vinylset::kHeader << ' ' << vinylset::kVersion << '\n'
        << "# made on " << currentCarKey() << "; a decal a line, the first at the bottom:\n"
        << "# decal id  x y z  normal  scale  angle  colour  symmetry mirror flip\n";
    for (const PlacedVinyl& p : layers)
    {
        if (p.catalogIndex < 0 || std::size_t(p.catalogIndex) >= cat.size())
            continue;
        char colour[8];
        SDL_snprintf(colour, sizeof colour, "#%02x%02x%02x", int(std::lround(std::clamp(p.color[0], 0.0f, 1.0f) * 255.0f)),
                     int(std::lround(std::clamp(p.color[1], 0.0f, 1.0f) * 255.0f)),
                     int(std::lround(std::clamp(p.color[2], 0.0f, 1.0f) * 255.0f)));
        out << vinylset::kDecal << ' ' << cat[std::size_t(p.catalogIndex)].id << ' ' << p.pos[0] << ' ' << p.pos[1] << ' '
            << p.pos[2] << ' ' << p.normal[0] << ' ' << p.normal[1] << ' ' << p.normal[2] << ' ' << p.scale << ' '
            << p.angle << ' ' << colour << ' ' << int(p.symmetry) << ' ' << int(p.mirrorX) << ' ' << int(p.flipY) << '\n';
    }
    // Written whole beside the old file, then put in its place.
    const std::string path = vinylset::path(name), made = path + ".new", text = out.str();
    if (!SDL_CreateDirectory(vinylset::folder().c_str()) || !SDL_SaveFile(made.c_str(), text.data(), text.size())
        || !SDL_RenamePath(made.c_str(), path.c_str()))
    {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[VINYL] %s not written: %s", path.c_str(), SDL_GetError());
        return false;
    }
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[VINYL] saved %zu decals to %s", layers.size(), path.c_str());
    return true;
}

bool loadVinylSet(const std::string& name, int& skipped)
{
    skipped = 0;
    if (!vinylsEnabled() || s_currentCarIsCop || !vinylset::validName(name))
        return false;
    const std::string path = vinylset::path(name);
    std::ifstream in(path);
    std::string word, line;
    int version = 0;
    if (!(in >> word >> version) || word != vinylset::kHeader || version != vinylset::kVersion)
    {
        SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION, "[VINYL] %s is not a vinyl set of version %d", path.c_str(),
                    vinylset::kVersion);
        return false;
    }
    std::vector<PlacedVinyl> layers;
    while (std::getline(in, line))
    {
        std::istringstream fields(line);
        fields.imbue(std::locale::classic());
        std::string id;
        if (!(fields >> word) || word != vinylset::kDecal)
            continue;
        PlacedVinyl p;
        if (!(fields >> id) || (p.catalogIndex = findVinylCatalogIndex(id.c_str())) < 0 || !vinylset::readDecal(fields, p)
            || layers.size() >= std::size_t(win32::glide2x::kMaxVinylLayers))
        {
            ++skipped;
            continue;
        }
        layers.push_back(p);
    }
    rememberLayers();
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[VINYL] loaded %zu decals from %s, %d skipped", layers.size(), path.c_str(),
                skipped);
    s_carLayers[currentCarKey()] = std::move(layers);
    syncVinylToRenderer();
    return true;
}

bool pickCarSurfaceAtMenuPoint(win32::WinApplication* app, float menuX, float menuY,
                               float hitPos[3], float hitNormal[3])
{
    if (!app || s_lastPickParts.empty())
        return false;
    const std::int32_t vpL = std::int32_t(app->getMemory<x86::reg32>(kViewport + 0));
    const std::int32_t vpT = std::int32_t(app->getMemory<x86::reg32>(kViewport + 4));
    const std::int32_t vpW = std::int32_t(app->getMemory<x86::reg32>(kViewport + 8));
    const std::int32_t vpH = std::int32_t(app->getMemory<x86::reg32>(kViewport + 12));
    if (vpW <= 0 || vpH <= 0)
        return false;

    const float px = float(vpL) + (menuX / 640.0f) * float(vpW);
    const float py = float(vpT) + (menuY / 480.0f) * float(vpH);

    bool found = false;
    float bestOow = -1.0f;
    for (const PickPart& part : s_lastPickParts)
    {
        if (!part.polygonsBase || part.triCount == 0 || part.vertexCount == 0)
            continue;
        const x86::reg32 screenEnd = part.screenFirst + part.vertexCount * kVertexStride;
        for (x86::reg32 t = 0; t < part.triCount; ++t)
        {
            const x86::reg32 poly = part.polygonsBase + (part.triFirst + t) * kPolyStride;
            const x86::reg32 va = app->getMemory<x86::reg32>(poly + 0x08);
            const x86::reg32 vb = app->getMemory<x86::reg32>(poly + 0x0c);
            const x86::reg32 vc = app->getMemory<x86::reg32>(poly + 0x10);
            if (va < part.screenFirst || va >= screenEnd || (va - part.screenFirst) % kVertexStride != 0) continue;
            if (vb < part.screenFirst || vb >= screenEnd || (vb - part.screenFirst) % kVertexStride != 0) continue;
            if (vc < part.screenFirst || vc >= screenEnd || (vc - part.screenFirst) % kVertexStride != 0) continue;

            const float oa = app->getMemory<float>(va + 0x0c);
            const float ob = app->getMemory<float>(vb + 0x0c);
            const float oc = app->getMemory<float>(vc + 0x0c);
            if (!(oa > 0.0f && ob > 0.0f && oc > 0.0f))
                continue;

            const float ax = app->getMemory<float>(va + 0x00), ay = app->getMemory<float>(va + 0x04);
            const float bx = app->getMemory<float>(vb + 0x00), by = app->getMemory<float>(vb + 0x04);
            const float cx = app->getMemory<float>(vc + 0x00), cy = app->getMemory<float>(vc + 0x04);

            const float v0x = cx - ax, v0y = cy - ay;
            const float v1x = bx - ax, v1y = by - ay;
            const float v2x = px - ax, v2y = py - ay;
            const float denom = v1x * v0y - v0x * v1y;
            if (std::fabs(denom) < 1e-4f)
                continue;
            const float inv = 1.0f / denom;
            const float wB = (v2x * v0y - v0x * v2y) * inv;
            const float wC = (v1x * v2y - v2x * v1y) * inv;
            const float wA = 1.0f - wB - wC;
            if (wA < -0.001f || wB < -0.001f || wC < -0.001f)
                continue;

            const float oow = wA * oa + wB * ob + wC * oc;
            if (oow <= bestOow)
                continue;
            bestOow = oow;
            found = true;

            const std::size_t ia = std::size_t((va - part.screenFirst) / kVertexStride) * 3;
            const std::size_t ib = std::size_t((vb - part.screenFirst) / kVertexStride) * 3;
            const std::size_t ic = std::size_t((vc - part.screenFirst) / kVertexStride) * 3;

            const float pa[3] = { part.localPos[ia], part.localPos[ia + 1], part.localPos[ia + 2] };
            const float pb[3] = { part.localPos[ib], part.localPos[ib + 1], part.localPos[ib + 2] };
            const float pc[3] = { part.localPos[ic], part.localPos[ic + 1], part.localPos[ic + 2] };

            hitPos[0] = wA * pa[0] + wB * pb[0] + wC * pc[0];
            hitPos[1] = wA * pa[1] + wB * pb[1] + wC * pc[1];
            hitPos[2] = wA * pa[2] + wB * pb[2] + wC * pc[2];

            // Compute outward normal in physical car space (1.0, 0.62, 2.2)
            const float e1x = (pb[0] - pa[0]) * 1.0f, e1y = (pb[1] - pa[1]) * 0.62f, e1z = (pb[2] - pa[2]) * 2.2f;
            const float e2x = (pc[0] - pa[0]) * 1.0f, e2y = (pc[1] - pa[1]) * 0.62f, e2z = (pc[2] - pa[2]) * 2.2f;
            float nx = e1y * e2z - e1z * e2y;
            float ny = e1z * e2x - e1x * e2z;
            float nz = e1x * e2y - e1y * e2x;
            const float len = std::sqrt(nx * nx + ny * ny + nz * nz);
            if (len > 1e-6f)
            {
                nx /= len; ny /= len; nz /= len;
                if (nx * hitPos[0] + ny * hitPos[1] * 0.62f + nz * hitPos[2] * 2.2f < 0.0f)
                {
                    nx = -nx; ny = -ny; nz = -nz;
                }
                hitNormal[0] = nx; hitNormal[1] = ny; hitNormal[2] = nz;
            }
            else
            {
                hitNormal[0] = 0.0f; hitNormal[1] = 1.0f; hitNormal[2] = 0.0f;
            }
        }
    }
    return found;
}

VinylStyle vinylCommitted()
{
    ensureState();
    return s_committed;
}

VinylStyle vinylActive()
{
    ensureState();
    return s_previewing ? s_preview : s_committed;
}

void syncVinylToRenderer()
{
    if (!vinylsEnabled())
        return;
    ensureState();
    if (s_currentCarIsCop)
    {
        win32::glide2x::vinylLayers(nullptr, 0);
        win32::glide2x::carVinyl(0);
        return;
    }

    std::vector<win32::glide2x::VinylLayer> layers;
    buildActiveLayers(layers);
    const int layerCount = int(layers.size());
    win32::glide2x::vinylLayers(layerCount > 0 ? layers.data() : nullptr, layerCount);

    const VinylStyle active = vinylActive();
    float rgb[3];
    bool customColor = true;
    if (!s_userTouchedColor && config().autoColor)
    {
        customColor = false;
        vinylColorRgb(active.colorIndex, rgb);
    }
    else if (!s_userTouchedColor && config().hasCustomColor)
    {
        rgb[0] = config().customRgb[0];
        rgb[1] = config().customRgb[1];
        rgb[2] = config().customRgb[2];
    }
    else
    {
        vinylColorRgb(active.colorIndex, rgb);
    }
    win32::glide2x::vinylStyle(layerCount == 0 ? active.pattern : 0, rgb[0], rgb[1], rgb[2],
                               customColor, active.symmetry);
}

void setVinylPreview(const VinylStyle& style)
{
    ensureState();
    if (style.colorIndex != s_committed.colorIndex)
        s_userTouchedColor = true;
    s_preview = style;
    s_preview.colorIndex = std::clamp(s_preview.colorIndex, 0, kVinylColorCount - 1);
    s_previewing = true;
    syncVinylToRenderer();
}

void clearVinylPreview()
{
    ensureState();
    s_previewing = false;
    s_preview = s_committed;
    syncVinylToRenderer();
}

void commitVinyl(const VinylStyle& style)
{
    ensureState();
    s_committed = style;
    s_committed.colorIndex = std::clamp(s_committed.colorIndex, 0, kVinylColorCount - 1);
    s_preview = s_committed;
    s_previewing = false;
    s_userTouchedColor = true;
    syncVinylToRenderer();
}

void noteCarPaintMask(win32::WinApplication* app, x86::CPU& cpu)
{
    noteCarSkin(app, cpu);   // the car's HD texture, asked at the same place (native_car_skins.cpp)
    if (!vinylsEnabled())
        return;
    const x86::reg32 dst = cpu.eax;
    const x86::reg32 src = cpu.edx;
    const x86::reg32 srcW = cpu.ebx;
    const x86::reg32 srcH = cpu.ecx;
    const x86::reg32 dstW = app->getMemory<x86::reg32>(cpu.esp + 4);
    const x86::reg32 dstH = app->getMemory<x86::reg32>(cpu.esp + 8);
    if (!dst || !src || srcW < 8 || srcW > 1024 || srcH < 8 || srcH > 1024
        || dstW < 8 || dstW > 1024 || dstW != dstH)
        return;

    const float scaleX = float(srcW) / float(dstW);
    const float scaleY = float(srcH) / float(dstH);
    double sumLuma = 0.0;
    std::size_t paintCount = 0;

    for (x86::reg32 y = 0; y < dstH; ++y)
    {
        const x86::reg32 sy = std::min(x86::reg32(float(y) * scaleY), srcH - 1);
        const x86::reg32 row = src + sy * srcW * 4;
        for (x86::reg32 x = 0; x < dstW; ++x)
        {
            const x86::reg32 sx = std::min(x86::reg32(float(x) * scaleX), srcW - 1);
            const x86::reg32 p = row + sx * 4;
            const x86::reg8 a = app->getMemory<x86::reg8>(p + 3);
            if (a >= 1 && a < 0x80)
            {
                const float b = float(app->getMemory<x86::reg8>(p + 0));
                const float g = float(app->getMemory<x86::reg8>(p + 1));
                const float r = float(app->getMemory<x86::reg8>(p + 2));
                sumLuma += double(0.299f * r + 0.587f * g + 0.114f * b);
                ++paintCount;
            }
        }
    }

    const float refLuma = paintCount > 0 ? std::clamp(float(sumLuma / double(paintCount)), 24.0f, 220.0f) : 110.0f;
    std::vector<x86::reg8> rg(std::size_t(dstW) * dstH * 2);
    for (x86::reg32 y = 0; y < dstH; ++y)
    {
        const x86::reg32 sy = std::min(x86::reg32(float(y) * scaleY), srcH - 1);
        const x86::reg32 row = src + sy * srcW * 4;
        for (x86::reg32 x = 0; x < dstW; ++x)
        {
            const x86::reg32 sx = std::min(x86::reg32(float(x) * scaleX), srcW - 1);
            const x86::reg32 p = row + sx * 4;
            const x86::reg8 a = app->getMemory<x86::reg8>(p + 3);
            const std::size_t outIdx = (std::size_t(y) * dstW + x) * 2;
            if (a >= 1 && a < 0x80)
            {
                const float b = float(app->getMemory<x86::reg8>(p + 0));
                const float g = float(app->getMemory<x86::reg8>(p + 1));
                const float r = float(app->getMemory<x86::reg8>(p + 2));
                const float luma = 0.299f * r + 0.587f * g + 0.114f * b;
                const float shade = std::clamp((luma / refLuma) / 1.25f, 0.2f, 1.0f);
                rg[outIdx + 0] = 255;
                rg[outIdx + 1] = x86::reg8(shade * 255.0f + 0.5f);
            }
            else
            {
                rg[outIdx + 0] = 0;
                rg[outIdx + 1] = 204;
            }
        }
    }

    if (vinylTraceOn())
    {
        static int s_calls = 0;
        if (s_calls < 8)
            SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                        "[VINYL] noteCarPaintMask #%d dst=0x%x src=0x%x %ux%u -> %ux%u paint=%zu",
                        s_calls, dst, src, srcW, srcH, dstW, dstH, paintCount);
        ++s_calls;
    }
    if (s_pendingMasks.size() > 64)
        s_pendingMasks.clear();
    s_pendingMasks[dst] = PendingMask{ dstW, std::move(rg) };
}

bool takePendingCarPaintMask(x86::reg32 texels, x86::reg32& side, std::vector<x86::reg8>& rg)
{
    if (!vinylsEnabled() || s_pendingMasks.empty())
        return false;
    auto it = s_pendingMasks.find(texels);
    if (it == s_pendingMasks.end())
        return false;
    side = it->second.side;
    rg = std::move(it->second.rg);
    s_pendingMasks.erase(it);
    return true;
}

void noteCarPartVinyl(win32::WinApplication* app, x86::reg32 fce, x86::reg32 part, int carSlot, bool isCop)
{
    if (!vinylsEnabled())
        return;
    ensureState();

    // Cop car exclusion: never put vinyls on police cars.
    if (carSlot >= 0)
    {
        if (isCop)
        {
            if (carSlot == 0)
            {
                win32::glide2x::vinylLayers(nullptr, 0);
                win32::glide2x::carVinyl(0);
            }
            return;
        }
        // Without an explicit CLI pattern, apply only to the player's car (slot 0 in race, -1 in showroom).
        // Never zero m_carVinyl / m_vinylLayers for opponents, or it wipes the player's vinyl.
        if (!config().applyToAll && carSlot > 0)
            return;
        ensureDemoForFolder(s_currentCarFolder, false);
    }
    else
    {
        if (s_currentCarIsCop)
        {
            win32::glide2x::vinylLayers(nullptr, 0);
            win32::glide2x::carVinyl(0);
            return;
        }
        ensureDemoForFolder(s_currentCarFolder, false);
    }

    const VinylStyle active = vinylActive();
    const bool hasLayers = !currentCarVinylLayers().empty() || s_hasGhost;
    const bool pickingNeeded = (carSlot < 0 && fe::vinylMenuIsOpen());
    if (!hasLayers && active.pattern <= 0 && !pickingNeeded)
    {
        win32::glide2x::vinylLayers(nullptr, 0);
        win32::glide2x::carVinyl(0);
        return;
    }

    if (hasLayers || active.pattern > 0)
    {
        syncVinylToRenderer();
        if (!hasLayers && active.pattern > 0)
        {
            const int pattern = (active.pattern == 8) ? (carSlot < 0 ? 1 : (1 + (carSlot % 7))) : active.pattern;
            win32::glide2x::carVinyl(pattern);
        }
        else
        {
            win32::glide2x::carVinyl(0);
        }
    }

    if (!fce)
        return;
    const x86::reg32 numParts = app->getMemory<x86::reg32>(fce + 0xf8);
    if (part >= numParts)
        return;
    const std::string name = lowerNameAt(app, fce + 0xe04 + part * 64);
    if (!isBodyPartForVinyl(name))
        return;

    const float hx = app->getMemory<float>(fce + 0x28);
    const float hy = app->getMemory<float>(fce + 0x2c);
    const float hz = app->getMemory<float>(fce + 0x30);
    if (!(hx > 0.05f && hy > 0.05f && hz > 0.05f))
        return;

    const float ox = app->getMemory<float>(fce + 0xfc + part * 12);
    const float oy = app->getMemory<float>(fce + 0x100 + part * 12);
    const float oz = app->getMemory<float>(fce + 0x104 + part * 12);
    const x86::reg32 firstVertex = app->getMemory<x86::reg32>(fce + 0x3fc + part * 4);
    const x86::reg32 count = app->getMemory<x86::reg32>(fce + 0x4fc + part * 4);
    if (count == 0 || count > 0x10000)
        return;

    const x86::reg32 screenBase = fce + kFceHeaderSize + app->getMemory<x86::reg32>(fce + 0x1c);
    const x86::reg32 screenFirst = screenBase + firstVertex * kVertexStride;
    const x86::reg32 screenEnd = screenFirst + count * kVertexStride;

    for (auto it = s_vinylRanges.rbegin(); it != s_vinylRanges.rend(); ++it)
        if (it->first == screenFirst && it->end == screenEnd)
            return;
    if (s_vinylRanges.size() >= 256)
        return;

    const x86::reg32 modelBase = fce + kFceHeaderSize + app->getMemory<x86::reg32>(fce + 0x10);
    const x86::reg32 modelFirst = modelBase + firstVertex * 12;

    VinylVertexRange range;
    range.first = screenFirst;
    range.end = screenEnd;
    range.coords.resize(std::size_t(count) * 4);

    PickPart pick;
    const bool recordPick = (carSlot < 0 && s_pickParts.size() < 128);
    if (recordPick)
    {
        pick.screenFirst = screenFirst;
        pick.vertexCount = count;
        pick.polygonsBase = app->getMemory<x86::reg32>(fce + 0x00);
        pick.triFirst = app->getMemory<x86::reg32>(fce + 0x5fc + part * 4);
        pick.triCount = app->getMemory<x86::reg32>(fce + 0x6fc + part * 4);
        pick.localPos.resize(std::size_t(count) * 3);
    }

    for (x86::reg32 i = 0; i < count; ++i)
    {
        const x86::reg32 mv = modelFirst + i * 12;
        const float nx = (app->getMemory<float>(mv + 0) + ox) / hx;
        const float ny = (app->getMemory<float>(mv + 4) + oy) / hy;
        const float nz = (app->getMemory<float>(mv + 8) + oz) / hz;
        const std::size_t k = std::size_t(i) * 4;
        range.coords[k + 0] = encodeCoord(nx);
        range.coords[k + 1] = encodeCoord(ny);
        range.coords[k + 2] = encodeCoord(nz);
        range.coords[k + 3] = 32767;
        if (recordPick)
        {
            const std::size_t p = std::size_t(i) * 3;
            pick.localPos[p + 0] = nx;
            pick.localPos[p + 1] = ny;
            pick.localPos[p + 2] = nz;
        }
    }
    if (recordPick && pick.polygonsBase && pick.triCount > 0)
        s_pickParts.push_back(std::move(pick));

    markVinylPages(range.first, range.end, true);
    s_vinylRanges.push_back(std::move(range));
}

bool carLocalPos(x86::reg32 vertex, std::int16_t out[4])
{
    if (!vinylsEnabled())
    {
        out[0] = out[1] = out[2] = out[3] = 0;
        return false;
    }
    if (s_clippedCount > 0 && vertex >= kClippedFanBase
        && vertex < kClippedFanBase + x86::reg32(s_clippedCount) * kVertexStride)
    {
        const x86::reg32 offset = vertex - kClippedFanBase;
        if (offset % kVertexStride == 0)
        {
            const std::size_t idx = offset / kVertexStride;
            out[0] = s_clippedCoords[idx][0];
            out[1] = s_clippedCoords[idx][1];
            out[2] = s_clippedCoords[idx][2];
            out[3] = s_clippedCoords[idx][3];
            return out[3] != 0;
        }
    }
    if (!onVinylPage(vertex))
    {
        out[0] = out[1] = out[2] = out[3] = 0;
        return false;
    }
    for (auto it = s_vinylRanges.rbegin(); it != s_vinylRanges.rend(); ++it)
    {
        if (vertex >= it->first && vertex < it->end && (vertex - it->first) % kVertexStride == 0)
        {
            const std::size_t k = std::size_t((vertex - it->first) / kVertexStride) * 4;
            out[0] = it->coords[k + 0];
            out[1] = it->coords[k + 1];
            out[2] = it->coords[k + 2];
            out[3] = it->coords[k + 3];
            return true;
        }
    }
    out[0] = out[1] = out[2] = out[3] = 0;
    return false;
}

void setClippedCarVinyl(const std::int16_t (*coords)[4], std::size_t count)
{
    s_clippedCount = std::min<std::size_t>(count, 16);
    for (std::size_t i = 0; i < s_clippedCount; ++i)
    {
        s_clippedCoords[i][0] = coords[i][0];
        s_clippedCoords[i][1] = coords[i][1];
        s_clippedCoords[i][2] = coords[i][2];
        s_clippedCoords[i][3] = coords[i][3];
    }
}

void clearClippedCarVinyl()
{
    s_clippedCount = 0;
}

bool hasClippedCarVinyl(x86::reg32 vertex)
{
    return s_clippedCount > 0 && vertex >= kClippedFanBase
           && vertex < kClippedFanBase + x86::reg32(s_clippedCount) * kVertexStride;
}

void carVinylsDone()
{
    for (const VinylVertexRange& range : s_vinylRanges)
        markVinylPages(range.first, range.end, false);
    s_vinylRanges.clear();
    if (!s_pickParts.empty())
    {
        s_lastPickParts.swap(s_pickParts);
        s_pickParts.clear();
    }
    s_clippedCount = 0;
}

}  // namespace nfs3hp
