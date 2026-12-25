#include <nfs3hp.h>
#include "car_slots.h"
#include "native_hud_font.h"
#include "native_settings.h"
#include <lib/file.h>
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <string>
#include <vector>

/* Port: the nearest opponent, in place of the opponents' list
 * (NFS_OPPONENT_LIST, on).
 *
 * The game's standings table -- the panel of sub_481c50 and its rows of
 * sub_48ae70 -- is not drawn (hudTable's dispatcher and standingsRows leave it
 * out, as before).  In its place, two things, in the HUD's NFS Velocity font
 * (native_velocity_font.cpp, tools/make_velocity_font.py):
 *
 * The line, where the HUD's layout puts the table (the HUD menu's positions
 * move it; lineBox): one opponent only -- the one behind the player when the
 * player is first, else the one ahead --
 *
 *     2ND/8  <prism>  WILD ONE - 124 M
 *
 * the player's place and the racers' count, a prism in the opponent's colour
 * (the minimap's sprite, bigger) pointing towards it -- the player's car
 * facing up, as the minimap's rotating view -- in a square slot any turn of it
 * fits, so it never meets the letters -- the opponent's name or car, and how far it is along the road
 * (roadBetween: the track's nodes, whole laps with them), in the
 * HUD's units: metres (kilometres from 1000 m) where the speedometer is Kph
 * (layout +0x6fbc68 3 or 4: sub_4703a0 takes the metric figures for those),
 * else feet (miles from 1000 ft).
 *
 * The markers: over each opponent the main view shows (native_particles.cpp's
 * markOpponents projects a point over each racer, standingsSetMarker), a small
 * prism pointing down at it in its colour, and over that its place ("2ND").  None for a car off the picture, behind the camera, or
 * past kMarkerMostMetres.
 *
 * Both pulse together on the race's clock (kPulseSeconds): bright in the middle
 * of a pulse, dim at its ends, and at each end the name and the car change
 * places.  White by day; by night ([0x6fd4c8]) green, over a green glow.
 *
 * What it reads.  The game's own table (0x7254f8 rows from 0x7254fc, 24 bytes
 * each, by place, first first): a racer's name, the colour the game gives it
 * (its driver's) and the car's id -- its place among the loaded cars (+0x14;
 * the car's own at +0x1f0), so the car itself, its place (+0x98) and its folder
 * (+0x1e4), from whose fedata.eng the car is named: its make's first four
 * letters and its model, as much of the two as kCarNameMost characters hold
 * ("Jag XK8"); a folder with no text is shown as it is.
 *
 * The HUD menu's Opponent List Size slider (NFS_OPPONENT_LIST_SIZE) sizes the
 * line and the markers.  The table's element (13) is given the line's
 * rectangle, so the HUD editor frames it.  Split screen and a cop's speeders
 * keep the game's table.  The table's own frame and fill, which the game's
 * sub_481c50 still lays out when the precision is not single, are hidden each
 * frame (hideTablePanel), as the map's are (native_render.cpp's hideMapPanel). */
namespace nfs3hp
{

float careerHealth(x86::reg32 car);   // native_career_race.cpp

bool raceIsRunning();                                                    // nfs3hp_main.cpp
bool minimapSprites(OverlayArt& out);                                     // native_minimap.cpp

namespace
{

namespace standings
{
// The game's.
constexpr x86::reg32 kRows = 0x7254f8;          // the table's rows in use
constexpr x86::reg32 kTable = 0x7254fc;         // a row each 24 bytes
constexpr x86::reg32 kRowStride = 24;
constexpr x86::reg32 kRowName = 0x00;           // the driver's name, a string
constexpr x86::reg32 kRowNameColour = 0x04;     // and its colour, 0xAARRGGBB
constexpr x86::reg32 kRowCar = 0x14;            // the car's id
constexpr x86::reg32 kRacers = 0x5efc48, kRacerCount = 0x5efda0;
constexpr x86::reg32 kPlayerIndex = 0x6fd4f4;
constexpr x86::reg32 kPlayerCars = 0x5efa48;
constexpr x86::reg32 kCarSlot = 0x1f0;          // a car's place in the list of the loaded
constexpr x86::reg32 kCarFolder = 0x1e4;        // and its folder, its own copy of the name
constexpr x86::reg32 kCarPos = 0x98;            // floats x, y, z: metres
constexpr x86::reg32 kCarNode = 0x1c;           // the track's node it is at
constexpr x86::reg32 kCarProgress = 0x224;      // nodes come since the start, the race's way, laps and all: what the game ranks by
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24;   // the track's, x, y, z first
constexpr x86::reg32 kGuestLow = 0x400000, kGuestHigh = 0x11000000;
constexpr x86::sreg32 kNodesLeast = 8, kNodesMost = 50000;
constexpr float kNodeFixed = 1.0f / 65536.0f;   // a node's place, 16.16
constexpr float kRoadLeast = 100.0f;            // metres: a shorter track is none
constexpr x86::reg32 kBackward = 0x6fd4c0;      // nonzero: raced against the nodes' numbers
constexpr std::size_t kFedataStrings = 0x2f;    // a fedata's table of its strings
constexpr x86::reg32 kCarFlags = 0x200;
constexpr x86::reg8 kCopBit = 0x20;
constexpr x86::reg32 kSplitScreen = 0x6fd3b0;
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr x86::reg32 kNight = 0x6fd4c8;         // nonzero at night
constexpr x86::reg32 kSpeedoKind = 0x6fbc68;    // the layout's speedometer: 3, 4 Kph; 1, 2 Mph
constexpr x86::reg32 kKphLeast = 3;
constexpr x86::reg32 kHudRects = 0x749758;      // the HUD's elements, game pixels, 16 bytes each
constexpr x86::reg32 kHudRectsPerPlayer = 23;
constexpr x86::reg32 kTableElement = 13;
constexpr x86::reg32 kHudWidth = 0x7cdac8;      // the HUD's own, in pixels
constexpr x86::reg32 kHudHeight = 0x7cdacc;
constexpr x86::reg32 kLayout = 0x6fbc74;        // the elements' place as fractions, 16 bytes each
constexpr x86::reg32 kLayoutStride = 0x348;     // a player's layouts
constexpr x86::reg32 kRacerFlags = 0x7256c4;    // the table's flags, 92 bytes a racer: & 0x10 keeps to the bottom
constexpr int kFlagBottom = 0x10;
// The table element's own frame and fill (sub_481c50 lays them out, the game's
// or hudTableNative): hidden while the port's line is drawn.
constexpr x86::reg32 kTableFrames = 0x791b18, kTableFrameStride = 0x400;   // 8 quads, a 9-slice less its middle
constexpr x86::reg32 kTableFills = 0x791ad4, kTableFillStride = 0x80;      // one quad
constexpr x86::reg32 kFrameQuads = 8, kQuadCorners = 4, kQuadCornerBytes = 0x20;   // x, y at +0, +4
constexpr int kMostRows = 16;
constexpr float kTicksPerSecond = 64.0f;
// The minimap's sprites (tools/generate_minimap_art.py): the prism is tile 0's
// triangle, its tip at the top, kPrismTipY to kPrismBaseY of the tile's kTile.
constexpr float kPrismU0 = 0.0f, kPrismU1 = 0.5f;
constexpr float kTile = 128.0f, kPrismTipY = 4.0f, kPrismBaseY = 118.0f;
// The line's prism turns about the middle of the sprite's drawn pixels
// (kPrismMidX, kPrismMidY, tile texels); its farthest drawn texel, the tip, is
// kPrismReach from there, so a turned prism stays in a square of 2 x reach.
constexpr float kPrismMidX = 67.0f, kPrismMidY = 80.0f, kPrismReach = 76.0f;
constexpr x86::reg32 kCarForward = 0xd8;        // floats x, y, z: the way the car faces
// The line.
constexpr float kCap = 12.0f;            // a capital's height, HUD units, at size 1
constexpr float kGapFactor = 0.45f;      // the room between the line's parts, of a capital
constexpr float kLinePrism = 1.7f;       // the prism's height, of a capital
// The markers.
constexpr float kHealthWide = 34.0f, kHealthHigh = 4.0f;   // a rival's health in the career's test, HUD units
constexpr float kMarkerCap = 8.0f;       // a capital's height, HUD units, at size 1, near
constexpr float kMarkerPrism = 1.4f;     // the prism's height, of a capital
constexpr float kMarkerAbove = 4.0f;     // HUD units between the point over the car and the prism's tip
constexpr float kMarkerMostMetres = 400.0f;   // farther than this, no marker
constexpr float kMarkerShrinkFrom = 60.0f;    // metres: nearer than this full size, then smaller...
constexpr float kMarkerLeast = 0.6f;          // ...to this much of it far away
constexpr int kMostMarkers = 16;
// The pulse.
constexpr float kPulseSeconds = 1.8f;    // one pulse; the name and the car change places at its ends
constexpr float kPulseLeast = 0.55f;     // the opacity at a pulse's ends (1 in its middle)
// The colours.
constexpr float kDay[3] = { 1.0f, 1.0f, 1.0f };
constexpr float kNightText[3] = { 0.62f, 1.0f, 0.70f };
constexpr float kNightGlow[3] = { 0.20f, 1.0f, 0.40f };
constexpr float kNightGlowAlpha = 0.85f;
constexpr float kTextAlpha = 0.95f;
constexpr float kPrismAlpha = 0.95f;
// The names.
constexpr int kMakeLetters = 4;          // letters of a car's make
constexpr int kCarNameMost = 13;         // characters of a car's make and model
constexpr float kTintLeast = 0.55f;      // a dark driver's colour lifted to this, its hue kept
// Units.
constexpr float kMetresPerFoot = 0.3048f;
constexpr float kFeetPerMile = 5280.0f;
constexpr float kMetricLong = 1000.0f;   // metres: from here, kilometres
constexpr float kImperialLong = 1000.0f; // feet: from here, miles
/* The player's size for the line and the markers: the HUD menu's Opponent
 * List Size slider (native_frontend_menus.cpp), kept in nfs3hp.ini as
 * NFS_OPPONENT_LIST_SIZE. */
constexpr float kSizeLeast = 0.5f, kSizeMost = 2.0f, kSizeDefault = 1.0f;
const Uint64 kPausedNs = 150 * SDL_NS_PER_MS;   // the clock standing this long: a pause
}  // namespace standings

namespace
{
float s_listSize = -1.0f;   // read from the settings on first use
}

float opponentListSize()
{
    if (s_listSize < 0.0f)
    {
        const std::string text = settingsGet("NFS_OPPONENT_LIST_SIZE");
        const float value = text.empty() ? standings::kSizeDefault : float(SDL_atof(text.c_str()));
        s_listSize = value > 0.0f ? SDL_clamp(value, standings::kSizeLeast, standings::kSizeMost) : standings::kSizeDefault;
    }
    return s_listSize;
}

void setOpponentListSize(float size, bool keep)
{
    s_listSize = SDL_clamp(size, standings::kSizeLeast, standings::kSizeMost);
    if (keep)
    {
        char text[16];
        SDL_snprintf(text, sizeof text, "%.2f", double(s_listSize));
        settingsSet("NFS_OPPONENT_LIST_SIZE", text);
        settingsSave();
    }
}

struct Art
{
    std::shared_ptr<OverlayArt> pictures;   // the minimap's sprites and the NFS Velocity font
    HudFont font;
};

/* A marker's place, game pixels, as the main view's projection put it this
 * frame (standingsSetMarker). */
struct Marker
{
    x86::reg32 car = 0;
    float x = 0.0f, y = 0.0f;
};

std::unique_ptr<Art> s_art;
bool s_artTried = false;
x86::sreg32 s_lastClock = 0;
Uint64 s_clockMovedNs = 0;
std::map<std::string, std::string> s_carNames;   // a folder's make and model, as read
Marker s_markers[standings::kMostMarkers];
int s_markerCount = 0;

bool enabled()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_OPPONENT_LIST");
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
    if (!readVelocityFont(*made->pictures, made->font) || !minimapSprites(*made->pictures))
    {
        SDL_Log("[LIST] the NFS Velocity font or the minimap's sprites could not be read; the game's list is kept");
        return nullptr;
    }
    s_art = std::move(made);
    return s_art.get();
}

std::string guestText(win32::WinApplication* app, x86::reg32 at, int most = 32)
{
    std::string text;
    for (int i = 0; at && i < most; ++i)
    {
        const char c = app->getMemory<char>(at + x86::reg32(i));
        if (!c)
            break;
        text.push_back(c);
    }
    return text;
}

std::string lowerCase(std::string text)
{
    for (char& c : text)
        c = char(SDL_tolower(static_cast<unsigned char>(c)));
    return text;
}

/* A string of a fedata's own table of them: the text at `at`, up to its NUL,
 * when all of it prints. */
bool fedataString(const char* data, std::size_t size, std::size_t at, std::string& out)
{
    if (at >= size)
        return false;
    std::size_t length = 0;
    while (at + length < size && data[at + length] && length < 64)
    {
        const unsigned char c = static_cast<unsigned char>(data[at + length]);
        if (c < 0x20 || c == 0x7f)
            return false;
        ++length;
    }
    if (!length || at + length >= size)
        return false;
    out.assign(data + at, length);
    return true;
}

/* A car's make and model, from its folder's fedata.eng.  The text holds its
 * code, then a header, then its strings -- make, model, its full name, its
 * figures -- each ending at a NUL and a u32 offset to each from kFedataStrings
 * on.  Three letters of the make and the model, as
 * much of the two as kCarNameMost holds ("Jag XK8", "Mer CLK-GTR"); a text
 * whose table does not read is taken as runs of letters between the header's
 * bytes, as tools/import_car.py does, and a folder with no text at all is
 * shown as it is. */
const std::string& carName(const std::string& folder)
{
    using namespace standings;
    const auto known = s_carNames.find(folder);
    if (known != s_carNames.end())
        return known->second;
    std::string made = lowerCase(folder);
    const std::string path = win32::File::dataDirectory() + "gamedata/carmodel/" + made + "/fedata.eng";
    std::size_t size = 0;
    if (void* loaded = SDL_LoadFile(path.c_str(), &size))
    {
        const char* data = static_cast<const char*>(loaded);
        std::string make, model;
        uint32_t makeAt = 0, modelAt = 0;
        if (size > kFedataStrings + 8)
        {
            SDL_memcpy(&makeAt, data + kFedataStrings, 4);
            SDL_memcpy(&modelAt, data + kFedataStrings + 4, 4);
        }
        if (!fedataString(data, size, makeAt, make) || !fedataString(data, size, modelAt, model))
        {
            // no table to read: the runs of letters, its code, make, model and full name
            std::vector<std::string> words;
            std::string run;
            for (std::size_t i = 0; i <= size; ++i)
            {
                const char c = i < size ? data[i] : '\0';
                const bool printed = c >= 0x20 && c <= 0x7e;
                if (printed)
                {
                    run.push_back(c);
                    continue;
                }
                while (!run.empty() && run.front() == ' ')
                    run.erase(run.begin());
                while (!run.empty() && run.back() == ' ')
                    run.pop_back();
                if (run.size() >= 3)
                    words.push_back(run);
                run.clear();
            }
            if (words.size() >= 3)
            {
                make = words[1];
                model = words[2];
            }
        }
        SDL_free(loaded);
        if (!make.empty())
        {
            made = make.substr(0, std::size_t(kMakeLetters));
            while (!made.empty() && made.back() == ' ')
                made.pop_back();
            if (!made.empty() && !model.empty())
                made += ' ';
            made += model;
            if (int(made.size()) > kCarNameMost)
                made.resize(std::size_t(kCarNameMost));
            while (!made.empty() && made.back() == ' ')
                made.pop_back();
        }
    }
    return s_carNames.emplace(folder, made).first->second;
}

/* The folder of the car in this place among the loaded cars -- what the
 * table's row keeps at +0x14, the car's own at +0x1f0 -- from that car's own
 * copy of the name (+0x1e4). */
std::string carFolder(win32::WinApplication* app, x86::reg32 slot)
{
    using namespace standings;
    const x86::reg32 count = SDL_min(app->getMemory<x86::reg32>(kRacerCount), x86::reg32(kMostRows));
    for (x86::reg32 k = 0; k < count; ++k)
    {
        const x86::reg32 car = app->getMemory<x86::reg32>(kRacers + k * 4);
        if (!car || app->getMemory<x86::reg32>(car + kCarSlot) != slot)
            continue;
        const std::string folder = guestText(app, car + kCarFolder);
        if (!folder.empty())
            return folder;
    }
    return std::string();
}

void colour(const x86::reg32 packed, float rgb[3])
{
    using namespace standings;
    if ((packed & 0xffffff) == 0)
    {
        rgb[0] = rgb[1] = rgb[2] = 1.0f;
        return;
    }
    rgb[0] = float((packed >> 16) & 0xff) / 255.0f;
    rgb[1] = float((packed >> 8) & 0xff) / 255.0f;
    rgb[2] = float(packed & 0xff) / 255.0f;
    // a dark driver's colour is unreadable on the HUD's navy: lifted, its hue kept
    const float most = SDL_max(rgb[0], SDL_max(rgb[1], rgb[2]));
    if (most > 0.0f && most < kTintLeast)
    {
        const float lift = kTintLeast / most;
        for (int k = 0; k < 3; ++k)
            rgb[k] = SDL_min(1.0f, rgb[k] * lift);
    }
}


/* The table's row count, or 0 when the port's line is not the one to draw: a
 * race, one player, not a cop's speeders, a table of more than one. */
x86::reg32 rowsWanted(win32::WinApplication* app)
{
    using namespace standings;
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerIndex);
    if (player >= 2 || app->getMemory<x86::reg32>(kSplitScreen) == 1)
        return 0;
    const x86::reg32 car = app->getMemory<x86::reg32>(kPlayerCars + player * 4);
    if (!car || (app->getMemory<x86::reg8>(car + kCarFlags) & kCopBit))
        return 0;   // the speeders' list is the game's
    return SDL_min(app->getMemory<x86::reg32>(kRows), x86::reg32(kMostRows));
}

/* The racer's car in this place among the loaded cars (a row's +0x14), or 0. */
x86::reg32 carOfSlot(win32::WinApplication* app, x86::reg32 slot)
{
    using namespace standings;
    const x86::reg32 count = SDL_min(app->getMemory<x86::reg32>(kRacerCount), x86::reg32(kMostRows));
    for (x86::reg32 k = 0; k < count; ++k)
    {
        const x86::reg32 car = app->getMemory<x86::reg32>(kRacers + k * 4);
        if (car && app->getMemory<x86::reg32>(car + kCarSlot) == slot)
            return car;
    }
    return 0;
}

x86::reg32 playerCar(win32::WinApplication* app)
{
    using namespace standings;
    return app->getMemory<x86::reg32>(kPlayerCars + app->getMemory<x86::reg32>(kPlayerIndex) * 4);
}

/* The player's row in the table (its car's place among the loaded), or rows. */
x86::reg32 playerRow(win32::WinApplication* app, x86::reg32 rows)
{
    using namespace standings;
    const x86::reg32 me = playerCar(app);
    if (!me)
        return rows;
    const x86::reg32 slot = app->getMemory<x86::reg32>(me + kCarSlot);
    for (x86::reg32 r = 0; r < rows; ++r)
        if (app->getMemory<x86::reg32>(kTable + r * kRowStride + kRowCar) == slot)
            return r;
    return rows;
}

/* Straight, for the markers: how big one is drawn, and whether. */
float metresBetween(win32::WinApplication* app, x86::reg32 a, x86::reg32 b)
{
    using namespace standings;
    float d2 = 0.0f;
    for (x86::reg32 i = 0; i < 3; ++i)
    {
        const float d = app->getMemory<float>(a + kCarPos + 4 * i) - app->getMemory<float>(b + kCarPos + 4 * i);
        d2 += d * d;
    }
    return std::sqrt(d2);
}

/* The track's nodes as a line: metres from the first to each, and all the way
 * round.  Read again when the nodes are others. */
struct Road
{
    x86::reg32 base = 0;
    x86::sreg32 count = 0;
    x86::reg32 marks[6] = {};      // the first node's place and the middle one's: whose nodes these are
    std::vector<float> at;
    float length = 0.0f;
};
Road s_road;

void nodePlace(win32::WinApplication* app, x86::reg32 base, x86::sreg32 node, float out[3])
{
    using namespace standings;
    for (x86::reg32 i = 0; i < 3; ++i)
        out[i] = float(x86::sreg32(app->getMemory<x86::reg32>(base + x86::reg32(node) * kNodeSize + 4 * i))) * kNodeFixed;
}

const Road* road(win32::WinApplication* app)
{
    using namespace standings;
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    if (base < kGuestLow || base >= kGuestHigh || count < kNodesLeast || count > kNodesMost)
        return nullptr;
    x86::reg32 marks[6];
    for (x86::reg32 i = 0; i < 3; ++i)
    {
        marks[i] = app->getMemory<x86::reg32>(base + 4 * i);
        marks[3 + i] = app->getMemory<x86::reg32>(base + x86::reg32(count / 2) * kNodeSize + 4 * i);
    }
    if (base != s_road.base || count != s_road.count || !std::equal(marks, marks + 6, s_road.marks))
    {
        s_road.base = base;
        s_road.count = count;
        std::copy(marks, marks + 6, s_road.marks);
        s_road.at.assign(std::size_t(count), 0.0f);
        float run = 0.0f, here[3], next[3];
        nodePlace(app, base, 0, here);
        for (x86::sreg32 k = 0; k < count; ++k)
        {
            s_road.at[std::size_t(k)] = run;
            nodePlace(app, base, (k + 1) % count, next);
            run += std::sqrt((next[0] - here[0]) * (next[0] - here[0]) + (next[1] - here[1]) * (next[1] - here[1])
                             + (next[2] - here[2]) * (next[2] - here[2]));
            std::copy(next, next + 3, here);
        }
        s_road.length = run;
    }
    return s_road.length >= kRoadLeast ? &s_road : nullptr;
}

/* How far along the nodes a car is, metres: its node, and how far past it (or
 * short of it) the car is, no more than to the next node either way.  False
 * for a car with no node. */
bool alongRoad(win32::WinApplication* app, const Road& r, x86::reg32 car, float& metres)
{
    using namespace standings;
    const x86::sreg32 node = x86::sreg32(app->getMemory<x86::reg32>(car + kCarNode));
    if (node < 0 || node >= r.count)
        return false;
    const x86::sreg32 before = (node + r.count - 1) % r.count, after = (node + 1) % r.count;
    float a[3], n[3], b[3];
    nodePlace(app, r.base, before, a);
    nodePlace(app, r.base, node, n);
    nodePlace(app, r.base, after, b);
    const float tx = b[0] - a[0], tz = b[2] - a[2], t = std::hypot(tx, tz);
    float past = 0.0f;
    if (t > 0.0f)
        past = ((app->getMemory<float>(car + kCarPos) - n[0]) * tx + (app->getMemory<float>(car + kCarPos + 8) - n[2]) * tz) / t;
    const float back = std::hypot(n[0] - a[0], n[2] - a[2]), on = std::hypot(b[0] - n[0], b[2] - n[2]);
    metres = r.at[std::size_t(node)] + SDL_clamp(past, -back, on);
    return true;
}

/* How far apart two cars are along the road, metres; under 0 when it cannot be
 * told.  Where they are on the lap gives the metres, but for whole laps; the
 * game's own progress, coarse, gives those: the gap nearest to what it says.
 * So one most of a lap ahead is that far, not the short way back round. */
float roadBetween(win32::WinApplication* app, x86::reg32 a, x86::reg32 b)
{
    using namespace standings;
    const Road* r = road(app);
    float from, to;
    if (!r || !alongRoad(app, *r, a, from) || !alongRoad(app, *r, b, to))
        return -1.0f;
    const float gap = app->getMemory<x86::reg32>(kBackward) ? from - to : to - from;
    const float nodes = float(x86::sreg32(app->getMemory<x86::reg32>(b + kCarProgress))
                              - x86::sreg32(app->getMemory<x86::reg32>(a + kCarProgress)));
    const float coarse = nodes * r->length / float(r->count);
    return std::fabs(gap + std::round((coarse - gap) / r->length) * r->length);
}

/* A distance in the HUD's units: "124 M", "1.2 KM", or "406 FT", "0.42 MI". */
std::string distanceText(win32::WinApplication* app, float metres)
{
    using namespace standings;
    const x86::reg32 kind = app->getMemory<x86::reg32>(kSpeedoKind + app->getMemory<x86::reg32>(kPlayerIndex) * 0x348);
    char text[24];
    if (kind >= kKphLeast)
    {
        if (metres < kMetricLong)
            SDL_snprintf(text, sizeof text, "%d M", int(metres + 0.5f));
        else
            SDL_snprintf(text, sizeof text, "%.1f KM", double(metres / 1000.0f));
    }
    else
    {
        const float feet = metres / kMetresPerFoot;
        if (feet < kImperialLong)
            SDL_snprintf(text, sizeof text, "%d FT", int(feet + 0.5f));
        else
            SDL_snprintf(text, sizeof text, "%.2f MI", double(feet / kFeetPerMile));
    }
    return text;
}

std::string ordinal(int place)
{
    const int tens = place % 100, ones = place % 10;
    const char* suffix = (tens >= 11 && tens <= 13) ? "TH" : ones == 1 ? "ST" : ones == 2 ? "ND" : ones == 3 ? "RD" : "TH";
    return std::to_string(place) + suffix;
}

std::string upperCase(std::string text)
{
    for (char& c : text)
        c = char(SDL_toupper(static_cast<unsigned char>(c)));
    return text;
}

/* Who a row is, by the pulse: its driver's name, or its car. */
std::string whoOf(win32::WinApplication* app, x86::reg32 row, bool car)
{
    using namespace standings;
    const x86::reg32 rec = kTable + row * kRowStride;
    if (car)
    {
        const std::string folder = carFolder(app, app->getMemory<x86::reg32>(rec + kRowCar));
        if (!folder.empty())
            return upperCase(carName(folder));
    }
    return upperCase(guestText(app, app->getMemory<x86::reg32>(rec + kRowName)));
}

/* The pulse: which of name and car, and how bright, by the race's clock. */
void pulse(win32::WinApplication* app, bool& car, float& bright)
{
    using namespace standings;
    const float seconds = float(x86::sreg32(app->getMemory<x86::reg32>(kRaceClock))) / kTicksPerSecond;
    const float phase = SDL_max(seconds, 0.0f) / kPulseSeconds;
    car = (int(phase) % 2) == 1;
    const float into = phase - std::floor(phase);
    bright = kPulseLeast + (1.0f - kPulseLeast) * std::sin(into * SDL_PI_F);
}

/* Text in the line's look: white by day; green over a green glow by night. */
void addText(Overlay& o, const Art& a, float x, float top, float scale, const std::string& text, bool night, float alpha)
{
    using namespace standings;
    if (night)
    {
        velocityGlowText(o.quads, *a.pictures, a.font, x, top, scale, text.c_str(), kNightGlow, kNightGlowAlpha * alpha);
        addHudText(o.quads, *a.pictures, a.font, x, top, scale, text.c_str(), kNightText, kTextAlpha * alpha);
    }
    else
        addHudText(o.quads, *a.pictures, a.font, x, top, scale, text.c_str(), kDay, kTextAlpha * alpha);
}

/* The minimap's prism, `height` HUD units tall, its tip at the top (or at the
 * bottom when `down`), in `rgb`, its box's left and top at x, y. */
void addPrism(Overlay& o, float x, float y, float height, bool down, const float rgb[3], float alpha)
{
    using namespace standings;
    const float full = height * kTile / (kPrismBaseY - kPrismTipY);   // the tile, so the triangle is `height`
    const float top = y - (down ? kTile - kPrismBaseY : kPrismTipY) / kTile * full;
    const float v0 = down ? 1.0f : 0.0f, v1 = down ? 0.0f : 1.0f;
    o.quads.push_back({ x, top, x + full, top + full, kPrismU0, v0, kPrismU1, v1, rgb[0], rgb[1], rgb[2], alpha,
                        OverlayQuad::Map });
}

/* The prism turned to point along (dx, dy) on the picture (y down), centred
 * on (cx, cy), `height` HUD units from base to tip: two free triangles of the
 * Map kind (a quad cannot turn). */
void addTurnedPrism(Overlay& o, float cx, float cy, float height, float dx, float dy, const float rgb[3], float alpha)
{
    using namespace standings;
    const float l = std::hypot(dx, dy);
    if (l > 0.0f) { dx /= l; dy /= l; }
    else { dx = 0.0f; dy = -1.0f; }
    const float rx = -dy, ry = dx;                               // the tile's right, turned
    const float texel = height / (kPrismBaseY - kPrismTipY);     // HUD units a tile texel
    const float tx[4] = { 0.0f, kTile, kTile, 0.0f }, ty[4] = { 0.0f, 0.0f, kTile, kTile };
    static const int order[6] = { 0, 1, 2, 0, 2, 3 };
    for (int k : order)
    {
        const float across = (tx[k] - kPrismMidX) * texel, up = (kPrismMidY - ty[k]) * texel;
        o.vertices.push_back({ cx + rx * across + dx * up, cy + ry * across + dy * up,
                               (k == 1 || k == 2) ? kPrismU1 : kPrismU0, ty[k] / kTile,
                               rgb[0], rgb[1], rgb[2], alpha, OverlayQuad::Map });
    }
}

/* Where the opponent is from the player, on the picture: the player's car
 * facing up (as the minimap's rotating view turns), its right to the right. */
void towards(win32::WinApplication* app, x86::reg32 me, x86::reg32 them, float& dx, float& dy)
{
    using namespace standings;
    auto f = [app](x86::reg32 address) { return app->getMemory<float>(address); };
    float fx = f(me + kCarForward), fz = f(me + kCarForward + 8);
    const float fl = std::hypot(fx, fz);
    if (!(fl > 0.0f)) { dx = 0.0f; dy = -1.0f; return; }
    fx /= fl;
    fz /= fl;
    const float wx = f(them + kCarPos) - f(me + kCarPos), wz = f(them + kCarPos + 8) - f(me + kCarPos + 8);
    dx = wx * fz - wz * fx;          // along the car's right
    dy = -(wx * fx + wz * fz);       // along its forward, up the picture
}

float prismWidth(float height)
{
    using namespace standings;
    return height * kTile / (kPrismBaseY - kPrismTipY);
}

/* The line's box, HUD units: where the HUD's layout puts the table's element
 * (13) -- its left edge, and its top or its bottom, whichever the table keeps
 * to (its flags' bit 0x10) -- as the earlier list was placed, so the HUD
 * menu's positions move it and the editor drags the rectangle it is drawn in
 * (writeRect); kept on the HUD. */
bool lineBox(win32::WinApplication* app, float width, float height, float& x0, float& y0)
{
    using namespace standings;
    const x86::sreg32 hudW = x86::sreg32(app->getMemory<x86::reg32>(kHudWidth));
    const x86::sreg32 hudH = x86::sreg32(app->getMemory<x86::reg32>(kHudHeight));
    if (hudW <= 0 || hudH <= 0)
        return false;
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerIndex);
    const x86::reg32 at = kLayout + player * kLayoutStride + kTableElement * 16;
    const float top = app->getMemory<float>(at), left = app->getMemory<float>(at + 4);
    const float bottom = app->getMemory<float>(at + 8), right = app->getMemory<float>(at + 12);
    if (!(right > left) || !(bottom > top))
        return false;
    const float unit = kOverlayUnits / float(hudH);
    const float hudRight = float(hudW) * unit, hudBottom = float(hudH) * unit;
    x0 = SDL_clamp(left * hudRight, 0.0f, hudRight - width);
    const x86::reg8 flags = app->getMemory<x86::reg8>(kRacerFlags + player * 92);
    if (flags & kFlagBottom)
        y0 = SDL_clamp(bottom * hudBottom, height, hudBottom) - height;
    else
        y0 = SDL_clamp(top * hudBottom, 0.0f, hudBottom - height);
    return true;
}

/* The table element's frame and fill made to cover nothing -- every corner on
 * the fill's first -- while the port's line is drawn: the game's own
 * sub_481c50 (as when the precision is not single) would draw them round the
 * line. */
void hideTablePanel(win32::WinApplication* app)
{
    using namespace standings;
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerIndex);
    const x86::reg32 frames = app->getMemory<x86::reg32>(kTableFrames);
    const x86::reg32 fills = app->getMemory<x86::reg32>(kTableFills);
    if (!frames || !fills)
        return;
    const x86::reg32 frame = frames + player * kTableFrameStride, fill = fills + player * kTableFillStride;
    const float px = app->getMemory<float>(fill), py = app->getMemory<float>(fill + 4);
    for (x86::reg32 k = 0; k < kFrameQuads * kQuadCorners; ++k)
    {
        app->getMemory<float>(frame + k * kQuadCornerBytes) = px;
        app->getMemory<float>(frame + k * kQuadCornerBytes + 4) = py;
    }
    for (x86::reg32 c = 0; c < kQuadCorners; ++c)
    {
        app->getMemory<float>(fill + c * kQuadCornerBytes) = px;
        app->getMemory<float>(fill + c * kQuadCornerBytes + 4) = py;
    }
}

/* The element's rectangle made the line's, for the editor to frame. */
void writeRect(win32::WinApplication* app, float x0, float y0, float x1, float y1)
{
    using namespace standings;
    const x86::sreg32 hudH = x86::sreg32(app->getMemory<x86::reg32>(kHudHeight));
    if (hudH <= 0)
        return;
    const float toPixels = float(hudH) / kOverlayUnits;
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerIndex);
    const x86::reg32 rect = kHudRects + player * kHudRectsPerPlayer * 16 + kTableElement * 16;
    app->getMemory<x86::reg32>(rect) = x86::reg32(SDL_lround(x0 * toPixels));
    app->getMemory<x86::reg32>(rect + 4) = x86::reg32(SDL_lround(y0 * toPixels));
    app->getMemory<x86::reg32>(rect + 8) = x86::reg32(SDL_lround(x1 * toPixels));
    app->getMemory<x86::reg32>(rect + 12) = x86::reg32(SDL_lround(y1 * toPixels));
}

/* The nearest opponent's line. */
void drawLine(win32::WinApplication* app, Overlay& o, const Art& a, x86::reg32 rows, bool night, bool car, float bright)
{
    using namespace standings;
    const x86::reg32 me = playerRow(app, rows);
    if (me >= rows)
        return;
    const x86::reg32 them = me == 0 ? 1 : me - 1;   // first: the one behind; else the one ahead
    const x86::reg32 rec = kTable + them * kRowStride;
    const x86::reg32 theirCar = carOfSlot(app, app->getMemory<x86::reg32>(rec + kRowCar));
    const x86::reg32 myCar = playerCar(app);
    float rgb[3];
    colour(app->getMemory<x86::reg32>(rec + kRowNameColour), rgb);

    const float size = opponentListSize();
    const float cap = kCap * size, scale = cap / a.font.capTexels, gap = cap * kGapFactor;
    const std::string place = ordinal(int(me) + 1) + "/" + std::to_string(int(rows));
    std::string rest = whoOf(app, them, car);
    if (theirCar && myCar)
        if (const float metres = roadBetween(app, myCar, theirCar); metres >= 0.0f)
            rest += " - " + distanceText(app, metres);
    const float prismH = cap * kLinePrism;
    const float slot = 2.0f * kPrismReach / (kPrismBaseY - kPrismTipY) * prismH;   // any turn fits in it
    const float placeW = hudTextAdvance(a.font, place.c_str()) * scale;
    const float restW = hudTextAdvance(a.font, rest.c_str()) * scale;
    const float width = placeW + gap + slot + gap + restW, height = SDL_max(cap, slot);
    float x0, y0;
    if (!lineBox(app, width, height, x0, y0))
        return;
    writeRect(app, x0, y0, x0 + width, y0 + height);

    const float textTop = y0 + (height - cap) * 0.5f - a.font.capTop * scale;   // the capitals centred in the box
    addText(o, a, x0, textTop, scale, place, night, bright);
    float dx = 0.0f, dy = me == 0 ? 1.0f : -1.0f;   // no cars to go by: up to the one ahead, down to the one behind
    if (theirCar && myCar)
        towards(app, myCar, theirCar, dx, dy);
    addTurnedPrism(o, x0 + placeW + gap + slot * 0.5f, y0 + height * 0.5f, prismH, dx, dy, rgb, kPrismAlpha * bright);
    addText(o, a, x0 + placeW + gap + slot + gap, textTop, scale, rest, night, bright);
}

/* A marker over each opponent the main view shows this frame. */
void drawMarkers(win32::WinApplication* app, Overlay& o, const Art& a, x86::reg32 rows, bool night, float bright)
{
    using namespace standings;
    const x86::reg32 myCar = playerCar(app);
    const x86::sreg32 hudH = x86::sreg32(app->getMemory<x86::reg32>(kHudHeight));
    if (!myCar || hudH <= 0)
        return;
    const float unit = kOverlayUnits / float(hudH);
    for (int k = 0; k < s_markerCount; ++k)
    {
        const Marker& m = s_markers[k];
        if (m.car == myCar)
            continue;
        const x86::reg32 slot = app->getMemory<x86::reg32>(m.car + kCarSlot);
        x86::reg32 row = rows;
        for (x86::reg32 r = 0; r < rows; ++r)
            if (app->getMemory<x86::reg32>(kTable + r * kRowStride + kRowCar) == slot)
                row = r;
        if (row >= rows)
            continue;   // not a racer of the table (a cop, the traffic)
        const float metres = metresBetween(app, myCar, m.car);
        if (metres > kMarkerMostMetres)
            continue;
        const float near = SDL_clamp(kMarkerShrinkFrom / SDL_max(metres, 1.0f), kMarkerLeast, 1.0f);
        const float cap = kMarkerCap * opponentListSize() * near, scale = cap / a.font.capTexels;
        float rgb[3];
        colour(app->getMemory<x86::reg32>(kTable + row * kRowStride + kRowNameColour), rgb);
        const std::string text = ordinal(int(row) + 1);   // the place only
        const float x = m.x * unit, tip = m.y * unit - kMarkerAbove;
        const float prismH = cap * kMarkerPrism, prismW = prismWidth(prismH);
        addPrism(o, x - prismW * 0.5f, tip - prismH, prismH, true, rgb, kPrismAlpha * bright);
        const float textW = hudTextAdvance(a.font, text.c_str()) * scale;
        const float textTop = tip - prismH - cap * (1.0f + kGapFactor) - a.font.capTop * scale;
        addText(o, a, x - textW * 0.5f, textTop, scale, text, night, bright);
        // The career's test of force: what a rival has left, over its place.
        if (const float health = careerHealth(m.car); health >= 0.0f)
        {
            const float w = kHealthWide * near, h = kHealthHigh * near, left = x - w * 0.5f;
            const float top = tip - prismH - cap * (1.0f + kGapFactor) - h * 2.2f;
            o.quads.push_back({ left - 1.0f, top - 1.0f, left + w + 1.0f, top + h + 1.0f, 0, 0, 0, 0, 0, 0, 0, 0.6f, OverlayQuad::Flat });
            o.quads.push_back({ left, top, left + w * health, top + h, 0, 0, 0, 0, 1.0f - 0.7f * health, 0.15f + 0.75f * health,
                                0.12f, 0.95f, OverlayQuad::Flat });
        }
    }
}

void draw(win32::WinApplication* app)
{
    using namespace standings;
    const x86::reg32 rows = rowsWanted(app);
    const Art* a = art();
    if (!a || rows < 2)
        return;
    auto overlay = std::make_shared<Overlay>();
    overlay->art = a->pictures;
    const bool night = app->getMemory<x86::reg32>(kNight) != 0;
    bool car;
    float bright;
    pulse(app, car, bright);
    drawMarkers(app, *overlay, *a, rows, night, bright);
    drawLine(app, *overlay, *a, rows, night, car, bright);
    win32::glide2x::overlayFrame(OverlayStandings, std::move(overlay));
}

}  // namespace

/* The main view's projection of a point over a car (native_particles.cpp's
 * markOpponents), game pixels: a marker this frame.  Cleared each frame. */
void standingsClearMarkers()
{
    s_markerCount = 0;
}

void standingsSetMarker(x86::reg32 car, float x, float y)
{
    if (s_markerCount < standings::kMostMarkers)
        s_markers[s_markerCount++] = { car, x, y };
}

/* Once a frame (onSwap): the line and the markers in a race. */
void standingsTick(win32::WinApplication* app)
{
    using namespace standings;
    if (!enabled() || !raceIsRunning() || rowsWanted(app) < 2)
    {
        s_markerCount = 0;
        return;
    }
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    if (clock != s_lastClock)
        s_clockMovedNs = SDL_GetTicksNS();
    s_lastClock = clock;
    hideTablePanel(app);   // every frame, whoever laid the table out
    if (SDL_GetTicksNS() - s_clockMovedNs <= kPausedNs)   // not in a pause: the overlay would sit over its menu
        draw(app);
    s_markerCount = 0;   // this frame's projections used: the next frame makes its own
}

/* Whether the game's own table is the port's to take the place of (hudTable's
 * dispatcher and the rows' hook ask, native_render.cpp). */
bool standingsDraws(win32::WinApplication* app)
{
    return enabled() && raceIsRunning() && art() && rowsWanted(app) >= 2;
}

/* The racers' rows, sub_48ae70: not drawn when the port's line is. */
bool standingsRows(win32::WinApplication* app, x86::CPU& cpu)
{
    if (!standingsDraws(app))
        return false;
    cpu.esp += 4 + 0x10;   // the return address and its four arguments
    return true;
}

/* The HUD menu's Opponent List Size slider (native_frontend_menus.cpp): the
 * line's and the markers' size, 0.5 to 2, and a new one, kept in nfs3hp.ini
 * when `keep`. */
float standingsSize()
{
    return opponentListSize();
}

void setStandingsSize(float size, bool keep)
{
    setOpponentListSize(size, keep);
}

}  // namespace nfs3hp
