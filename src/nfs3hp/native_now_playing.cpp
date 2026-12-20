#include <nfs3hp.h>
#include "native_guest.h"
#include "native_radio.h"
#include "native_settings.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

/* Port: the song a race plays, shown as it starts (NFS_NOW_PLAYING).
 *
 * A second into the race, a 1998 Single-DIN car stereo faceplate slides in at
 * the bottom left of the picture (assets/radio/deck-atlas.png, built from
 * Concept 1 by tools/generate_radio_art.py) with a glowing 5x7 VFD dot-matrix
 * font (assets/radio/vfd-font.png): song title in cyan-white on the upper row,
 * artist in amber-gold on the lower row, scrolling horizontally when longer
 * than the display, and a separate diagonal glass reflection tile drawn over
 * the live text.  It stays a few seconds and slides back out.
 *
 * Which song.  A race streams one file of gamedata/audio/pc,
 * <track><rock|tech>.mus (tools/apply_music_stream.py), named by the game
 * itself as it opens it: musicStreamFile hands the name here
 * (nowPlayingStream).  The ten files are the game's ten race songs; their
 * titles are the game's own (fedata/text/text.eng, lines 4066 to 4075), their
 * artists the soundtrack's credits.  No music, no panel: a race the game plays
 * without music never names a file.
 *
 * When.  By the race's clock ([0x7d3684], 64 a second): kDelay after it starts
 * running, so after the countdown; again if the clock goes back (the race
 * restarted), and at every race's start -- the same song again too: a race on
 * the track just raced may not name its file again, the stream already open,
 * so the last song named is kept from race to race.  The clock standing (a pause) hides the panel where it is.
 *
 * Its pictures, read once from the game's files: the HUD's font
 * (gamedata/dashhud/cp16bi.ffn, native_hud_font.cpp, as the slipstream's
 * timer has it) and the emblem (gamedata/dashhud/hud98.fsh, the picture
 * "4444", cut out round).  The renderer draws the panel over the finished
 * frame, HUD and all (ThrashRenderer::drawOverlay; include/lib/overlay.h).
 *
 * The next song (NFS_NEXT_SONG_KEY, ] by default; Controls lists it as Next
 * Song, native_frontend_controls.cpp): pressed in a race, its music stops and
 * the next of the ten starts from the top, as the game starts a race's music
 * -- faded out over the frames that follow, sub_4109d0 then, and
 * sub_4107c0 with the track, the race music's volume and its form, as the
 * audio screen does when it turns the music back up -- and
 * the name it builds is that song's instead of the track's own
 * (nowPlayingOverride, read by musicIndexOpened): its index file and its
 * stream both.  The panel shows it at once.  Calling the game needs the
 * guest's own stack: done right after a frame's swap, from the swap's call
 * (glide2x::setSwapGuestObserver), every register put back after.
 *
 * The radio (native_radio.h): with the player's own MP3s in USER/MUSIC the
 * music played is one of theirs, and it is that track the panel names -- its
 * artist and song as its tags or its file name give them -- and the key moves
 * on to the next of the folder's, not to the next of the game's ten.  Every
 * track it starts is shown, mid-race too: one playing out brings the next,
 * and the panel says which.  With none of the folder's playing -- no MP3s, a
 * README among them, or NFS_RADIO=0 -- the game's ten songs are as they were,
 * names and all. */
namespace nfs3hp
{

bool raceIsRunning();   // nfs3hp_main.cpp

namespace
{

namespace nowplaying
{
// Timing, seconds of the race's clock.
constexpr float kDelay = 1.0f;         // after the race's clock starts
constexpr float kSlideIn = 0.45f;
constexpr float kHoldDefault = 5.0f;   // NFS_NOW_PLAYING: how long it stays
constexpr float kHoldMost = 30.0f;
constexpr float kSlideOut = 0.45f;
constexpr Uint64 kPausedNs = 150 * SDL_NS_PER_MS;   // the clock standing this long: a pause
// Layout, HUD units (kOverlayUnits high).
constexpr float kLeft = 12.0f;         // the stereo's left edge from the picture's
constexpr float kBottom = 14.0f;       // its bottom edge from the picture's
constexpr float kDeckHeight = 46.0f;
constexpr int kTileW = 512, kTileH = 144, kGutter = 8;
constexpr int kAtlasW = kTileW + kGutter * 2;
constexpr int kAtlasH = kTileH * 2 + kGutter * 3;
constexpr float kDeckU0 = float(kGutter) / float(kAtlasW);
constexpr float kDeckU1 = float(kGutter + kTileW) / float(kAtlasW);
constexpr float kFaceV0 = float(kGutter) / float(kAtlasH);
constexpr float kFaceV1 = float(kGutter + kTileH) / float(kAtlasH);
constexpr float kReflV0 = float(kGutter * 2 + kTileH) / float(kAtlasH);
constexpr float kReflV1 = float(kGutter * 2 + kTileH * 2) / float(kAtlasH);
constexpr float kScreenX0 = 0.2095f;   // printed by tools/generate_radio_art.py
constexpr float kScreenX1 = 0.7842f;
constexpr float kScreenY0 = 0.2243f;
constexpr float kScreenY1 = 0.7794f;
// VFD 5x7 dot-matrix font grid (assets/radio/vfd-font.png: 16x6 cells of 48x56).
constexpr int kFontCols = 16, kFontRows = 6;
constexpr int kFontCellW = 48, kFontCellH = 56;
constexpr float kFontAdvanceRatio = 33.0f / 56.0f;   // tight dot-matrix tracking
constexpr float kTitleCellH = 13.0f;   // upper row: song title (cyan-white)
constexpr float kArtistCellH = 10.6f;  // lower row: artist (amber-gold)
constexpr float kScrollPause = 1.0f;   // seconds to hold at start before marquee scrolls
constexpr float kScrollSpeed = 28.0f;  // HUD units per second
constexpr float kScrollGap = 28.0f;    // gap between wrapped copies
// Colours, 0 to 1.
constexpr float kCyan[3] = { 0.76f, 0.96f, 1.00f };    // the song title (upper VFD row)
constexpr float kAmber[3] = { 1.00f, 0.76f, 0.28f };   // the artist (lower VFD row)
constexpr float kOpacity = 0.96f;      // crisp hardware deck over the race
// The pictures.
constexpr const char* kDeckFile = "assets/radio/deck-atlas.png";
constexpr const char* kDeckAsset = "radio/deck-atlas.png";
constexpr const char* kVfdFontFile = "assets/radio/vfd-font.png";
constexpr const char* kVfdFontAsset = "radio/vfd-font.png";
// The race.
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr float kTicksPerSecond = 64.0f;
// The next song.
constexpr x86::reg32 kKeys = 0x564818;          // a byte a scan code: held
constexpr x86::reg32 kTrack = 0x6fd4ac;
constexpr x86::reg32 kRaceMusicVolume = 0x6fbbf0;
constexpr x86::reg32 kSoundOutput = 0x6fbbe4;   // above 2, the race's music in its other form
constexpr x86::reg32 kMusicStreaming = 0x5525a0;   // set by sub_4107c0, cleared by sub_4109d0
constexpr x86::reg32 kStopMusic = 0x4109d0;
constexpr x86::reg32 kStartRaceMusic = 0x4107c0;   // eax the track, edx the volume, ebx the form
constexpr x86::reg32 kStreamVolume = 0x4e7470;     // SNDstreamautovol: eax the stream, edx the volume, faded to
constexpr x86::reg32 kStreamLevel = 0x4e74f0;      // the music's volume as it fades; 0 or less when out
constexpr x86::reg32 kMusicStream = 0x64;          // the race music's stream, as sub_4109d0 names it
constexpr Uint64 kFadeMostNs = 3 * SDL_NS_PER_SECOND;   // a fade not done by then, cut
constexpr x86::reg32 kKeyboard = 4;             // a binding's low byte: the keyboard's
constexpr x86::reg32 kDefaultKey = 0x5d001b04;  // ']': its character, its scan code, the keyboard
constexpr const char* kKeySetting = "NFS_NEXT_SONG_KEY";
}  // namespace nowplaying

struct Song
{
    const char* file;   // the stream's name, without its folder and extension
    const char* artist;
    const char* title;  // the game's spelling
};

constexpr Song kSongs[] = {
    { "homerock", "Saki Kaskas", "Little Sweaty Sow" },
    { "hometech", "Rom Di Prisco", "Hydrus 606" },
    { "lostrock", "Matt Ragan", "Snorkeling Cactus Weasels" },
    { "losttech", "Rom Di Prisco", "Cetus 808" },
    { "atlarock", "Matt Ragan", "Rear Flutterblast #19" },
    { "atlatech", "Rom Di Prisco", "Aquilla 303" },
    { "alpirock", "Matt Ragan", "Snow Bags" },
    { "alpitech", "Saki Kaskas", "Knossos" },
    { "emprrock", "Saki Kaskas", "Flimsy" },
    { "emprtech", "Alistair Hirst", "Warped" },
};

/* NFS_NOW_PLAYING: seconds it stays (on: kHoldDefault), 0 or off for never. */
float holdSeconds()
{
    static const float hold = [] {
        const char* value = SDL_getenv("NFS_NOW_PLAYING");
        if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
            return nowplaying::kHoldDefault;
        if (SDL_strcasecmp(value, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(value));
        if (parsed == 1.0f)
            return nowplaying::kHoldDefault;   // "1" is on
        return parsed >= 0.0f && parsed <= nowplaying::kHoldMost ? parsed : nowplaying::kHoldDefault;
    }();
    return hold;
}

struct Art
{
    std::shared_ptr<OverlayArt> pictures;
};

const Song* s_song = nullptr;     // the race's, from its stream's name
std::string s_artist, s_title;    // what the panel says: the radio's track's, or that song's
unsigned s_generation = 0;        // the radio's, as last shown
const char* s_override = nullptr; // the next song's file, for the one start of the music that asks for it
bool s_keyHeld = false;           // the next song's key, as last seen
int s_skips = 0;                  // songs on from this one, the music fading out meanwhile
Uint64 s_fadeStartNs = 0;
bool s_armed = false;             // to be shown when the clock gets to kDelay
bool s_clockReset = false;        // the clock seen under kDelay since armed: this race's, not the last's
bool s_showing = false;
x86::sreg32 s_start = 0;          // the clock as it was shown
x86::sreg32 s_lastClock = 0;
Uint64 s_clockMovedNs = 0;
bool s_wasRunning = false;
bool s_overlaySet = false;
std::unique_ptr<Art> s_art;
bool s_artFailed = false;

bool readPngPremul(const char* file, const char* asset, int expectedW, int expectedH,
                     std::vector<std::uint8_t>& out, int& outW, int& outH)
{
    const char* base = SDL_GetBasePath();
    const std::string beside = std::string(base ? base : "") + file;
    const char* tries[] = { beside.c_str(), asset };
    SDL_Surface* loaded = nullptr;
    for (const char* path : tries)
        if ((loaded = SDL_LoadPNG(path)) != nullptr)
            break;
    if (!loaded)
    {
        SDL_Log("[MUSIC] now playing: %s not read (%s)", beside.c_str(), SDL_GetError());
        return false;
    }
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
    SDL_DestroySurface(loaded);
    if (!rgba || rgba->w != expectedW || rgba->h != expectedH)
    {
        SDL_Log("[MUSIC] now playing: %s is not %dx%d (%s)", beside.c_str(), expectedW, expectedH, SDL_GetError());
        if (rgba)
            SDL_DestroySurface(rgba);
        return false;
    }
    outW = expectedW;
    outH = expectedH;
    out.assign(std::size_t(expectedW) * expectedH * 4, 0);
    const std::uint8_t* pixels = static_cast<const std::uint8_t*>(rgba->pixels);
    for (int y = 0; y < expectedH; ++y)
        for (int x = 0; x < expectedW; ++x)
        {
            const std::uint8_t* s = pixels + std::size_t(y) * rgba->pitch + std::size_t(x) * 4;
            std::uint8_t* o = &out[(std::size_t(y) * expectedW + std::size_t(x)) * 4];
            const float a = float(s[3]) / 255.0f;
            o[0] = std::uint8_t(float(s[0]) * a + 0.5f);
            o[1] = std::uint8_t(float(s[1]) * a + 0.5f);
            o[2] = std::uint8_t(float(s[2]) * a + 0.5f);
            o[3] = s[3];
        }
    SDL_DestroySurface(rgba);
    return true;
}

const Art* art()
{
    using namespace nowplaying;
    if (s_art || s_artFailed)
        return s_art.get();
    auto made = std::make_unique<Art>();
    made->pictures = std::make_shared<OverlayArt>();
    if (!readPngPremul(kDeckFile, kDeckAsset, kAtlasW, kAtlasH, made->pictures->icon, made->pictures->iconW,
                       made->pictures->iconH)
        || !readPngPremul(kVfdFontFile, kVfdFontAsset, kFontCols * kFontCellW, kFontRows * kFontCellH,
                          made->pictures->font, made->pictures->fontW, made->pictures->fontH))
    {
        SDL_Log("[MUSIC] now playing: radio deck or VFD font could not be read; no panel");
        s_artFailed = true;
        return nullptr;
    }
    s_art = std::move(made);
    return s_art.get();
}

/* Draw one glowing VFD dot-matrix row clipped cleanly to [clipLeft, clipRight],
 * centered if it fits, or scrolling continuously as a marquee if longer. */
void addVfdRow(std::vector<OverlayQuad>& quads, const char* text, const float colour[3], float rowCenterY,
               float cellH, float clipLeft, float clipRight, float elapsed, float opacity)
{
    using namespace nowplaying;
    if (!text || !*text)
        return;
    const float cellW = cellH * (float(kFontCellW) / float(kFontCellH));
    const float advance = cellH * kFontAdvanceRatio;
    const float spaceAdv = advance * 0.85f;
    std::size_t len = 0;
    float textW = 0.0f;
    for (const char* p = text; *p; ++p, ++len)
        textW += (*p == ' ') ? spaceAdv : advance;
    // Remove trailing half-gap so centered strings sit visually centered.
    const float visualW = textW > 0.0f ? textW - (advance - cellW * (28.0f / float(kFontCellW))) : 0.0f;
    const float screenW = clipRight - clipLeft;
    const float gy0 = rowCenterY - cellH * 0.5f;
    const float gy1 = gy0 + cellH;
    const float pad = (cellW - advance) * 0.5f;

    auto emitCopy = [&](float startX) {
        float pen = startX;
        for (const char* p = text; *p; ++p)
        {
            unsigned char ch = static_cast<unsigned char>(*p);
            if (ch == ' ')
            {
                pen += spaceAdv;
                continue;
            }
            if (ch >= 'a' && ch <= 'z')
                ch = static_cast<unsigned char>(ch - 'a' + 'A');
            if (ch < 0x20 || ch > 0x7e)
                ch = '?';
            const int idx = int(ch) - 0x20;
            const int col = idx % kFontCols;
            const int row = idx / kFontCols;
            float gx0 = pen - pad;
            float gx1 = gx0 + cellW;
            pen += advance;
            if (gx1 <= clipLeft || gx0 >= clipRight)
                continue;
            float u0 = float(col) / float(kFontCols);
            float u1 = float(col + 1) / float(kFontCols);
            const float v0 = float(row) / float(kFontRows);
            const float v1 = float(row + 1) / float(kFontRows);
            const float spanX = gx1 - gx0;
            const float spanU = u1 - u0;
            if (gx0 < clipLeft)
            {
                u0 += ((clipLeft - gx0) / spanX) * spanU;
                gx0 = clipLeft;
            }
            if (gx1 > clipRight)
            {
                u1 -= ((gx1 - clipRight) / spanX) * spanU;
                gx1 = clipRight;
            }
            quads.push_back({ gx0, gy0, gx1, gy1, u0, v0, u1, v1, colour[0], colour[1], colour[2], opacity,
                              OverlayQuad::Glyph });
        }
    };

    if (visualW <= screenW)
    {
        emitCopy(clipLeft + (screenW - visualW) * 0.5f);
        return;
    }
    const float cycle = textW + kScrollGap;
    const float scrollTime = std::max(0.0f, elapsed - kSlideIn - kScrollPause);
    const float offset = std::fmod(scrollTime * kScrollSpeed, cycle);
    const float firstX = clipLeft - offset;
    emitCopy(firstX);
    if (firstX + textW < clipRight)
        emitCopy(firstX + cycle);
}

float easeOut(float t) { t = 1.0f - SDL_clamp(t, 0.0f, 1.0f); return 1.0f - t * t * t; }

void hide()
{
    if (s_overlaySet)
        win32::glide2x::overlay(nullptr);
    s_overlaySet = false;
}

/* The Single-DIN stereo faceplate, two scrolling glowing VFD rows, and the
 * diagonal glass reflection overlay drawn on top; shown 0 to 1 slides it in. */
void show(const Art& a, const char* artist, const char* title, float shown, float elapsed)
{
    using namespace nowplaying;
    auto overlay = std::make_shared<Overlay>();
    overlay->art = a.pictures;
    const float width = kDeckHeight * float(kTileW) / float(kTileH);
    const float away = kLeft + width + 4.0f;
    const float left = kLeft - (1.0f - shown) * away;
    const float top = kOverlayUnits - kBottom - kDeckHeight;
    const float clipLeft = left + width * kScreenX0;
    const float clipRight = left + width * kScreenX1;
    const float scrTop = top + kDeckHeight * kScreenY0;
    const float scrBottom = top + kDeckHeight * kScreenY1;
    const float scrMidY = 0.5f * (scrTop + scrBottom);

    // 1. Clean blank-screen stereo faceplate.
    overlay->quads.push_back({ left, top, left + width, top + kDeckHeight, kDeckU0, kFaceV0, kDeckU1, kFaceV1,
                               1.0f, 1.0f, 1.0f, kOpacity, OverlayQuad::Icon });
    // 2-3. Glowing VFD dot-matrix rows: cyan-white song title over amber-gold artist.
    const bool hasArtist = artist && *artist;
    if (hasArtist)
    {
        addVfdRow(overlay->quads, title, kCyan, scrMidY - 5.9f, kTitleCellH, clipLeft, clipRight, elapsed, kOpacity);
        addVfdRow(overlay->quads, artist, kAmber, scrMidY + 6.5f, kArtistCellH, clipLeft, clipRight, elapsed, kOpacity);
    }
    else
    {
        addVfdRow(overlay->quads, title, kCyan, scrMidY, kTitleCellH, clipLeft, clipRight, elapsed, kOpacity);
    }
    // 4. Translucent diagonal glass reflection over the glowing text.
    overlay->quads.push_back({ left, top, left + width, top + kDeckHeight, kDeckU0, kReflV0, kDeckU1, kReflV1,
                               1.0f, 1.0f, 1.0f, kOpacity, OverlayQuad::Icon });
    win32::glide2x::overlay(std::move(overlay));
    s_overlaySet = true;
}

/* The binding, as the game writes one: the character, the scan code, the device. */
x86::reg32 readKey()
{
    const char* value = SDL_getenv(nowplaying::kKeySetting);
    if (!value || !*value)
        return nowplaying::kDefaultKey;
    return x86::reg32(SDL_strtoul(value, nullptr, 0));
}

x86::reg32 s_key = 0;
bool s_keyRead = false;

}  // namespace

x86::reg32 nextSongKey()
{
    if (!s_keyRead)
    {
        s_key = readKey();
        s_keyRead = true;
    }
    return s_key;
}

void setNextSongKey(x86::reg32 code)
{
    s_key = code;
    s_keyRead = true;
    char text[16];
    SDL_snprintf(text, sizeof text, "0x%08x", unsigned(code));
    settingsSet(nowplaying::kKeySetting, text);
    settingsSave();
}

/* The song to open instead of the track's, while the next one starts. */
const char* nowPlayingOverride()
{
    return s_override;
}

/* Right after a frame's swap, from the swap's call into the port: the next
 * song's key pressed in a race whose clock runs, its music on, fades the
 * music out over the next frames -- the game's own stop waits for that fade
 * (sub_4109d0: SNDstreamautovol to nothing, then the timers run until it is
 * done), which held the game a second -- and once it is out stops it, the
 * wait done with, and starts the next song.  Pressed again meanwhile, the
 * song after that.  With the radio playing it is the next of the player's own
 * tracks, and nothing of the game's: the one playing gives way at once, its
 * frames the port's, and no fade is the game's to wait for. */
void nowPlayingSwap(win32::WinApplication* app, x86::CPU& cpu)
{
    using namespace nowplaying;
    const x86::reg32 key = nextSongKey();
    const bool keyboard = (key & 0xff) == kKeyboard;
    const bool held = keyboard && app->getMemory<x86::reg8>(kKeys + ((key >> 8) & 0xff)) != 0;
    const bool pressed = held && !s_keyHeld;
    s_keyHeld = held;
    const bool paused = SDL_GetTicksNS() - s_clockMovedNs > kPausedNs;
    /* The radio's next track, which needs nothing of the game's: not the
     * stream it never reads, nor the flag that says it is streaming. */
    if (raceIsRunning() && radio::wanted())
    {
        if (pressed && !paused)
            radio::skip();   // the folder's next: the panel shows it, its own track
        return;
    }
    if (!raceIsRunning() || !s_song || app->getMemory<x86::reg32>(kMusicStreaming) == 0)
    {
        s_skips = 0;
        return;
    }
    const x86::CPU kept = cpu;
    if (pressed && !paused)
    {
        if (s_skips == 0)
        {
            cpu.eax = kMusicStream;
            cpu.edx = 0;
            if (!guest::call(app, cpu, kStreamVolume))
                return;   // the game stopped in it: as it is
            cpu = kept;
            s_fadeStartNs = SDL_GetTicksNS();
        }
        ++s_skips;
    }
    if (s_skips == 0)
        return;
    // Faded out yet?  The stream's volume, as the game's stop reads it.
    if (!guest::call(app, cpu, kStreamLevel))
        return;
    const bool out = x86::sreg32(cpu.eax) <= 0 || SDL_GetTicksNS() - s_fadeStartNs > kFadeMostNs;
    cpu = kept;
    if (!out)
        return;
    std::size_t at = 0;
    for (std::size_t k = 0; k < std::size(kSongs); ++k)
        if (&kSongs[k] == s_song)
            at = k;
    s_override = kSongs[(at + std::size_t(s_skips)) % std::size(kSongs)].file;
    s_skips = 0;
    const x86::reg32 otherForm = x86::sreg32(app->getMemory<x86::reg32>(kSoundOutput)) > 2 ? 1 : 0;
    bool ok = guest::call(app, cpu, kStopMusic);
    if (ok)
    {
        cpu.eax = app->getMemory<x86::reg32>(kTrack);
        cpu.edx = app->getMemory<x86::reg32>(kRaceMusicVolume);
        cpu.ebx = otherForm;
        ok = guest::call(app, cpu, kStartRaceMusic);
    }
    s_override = nullptr;
    if (!ok)
        return;
    cpu = kept;
    s_clockReset = true;   // shown now, not at the next race's start
}

/* The stream's file as the game names it (musicStreamFile): which song. */
void nowPlayingStream(const char* path)
{
    const char* name = path;
    for (const char* c = path; *c; ++c)
        if (*c == '/' || *c == '\\' || *c == ':')
            name = c + 1;
    char stem[32] = {};
    std::size_t n = 0;
    for (; name[n] && name[n] != '.' && n + 1 < sizeof stem; ++n)
        stem[n] = char(SDL_tolower(static_cast<unsigned char>(name[n])));
    s_song = nullptr;
    for (const Song& song : kSongs)
        if (SDL_strcmp(stem, song.file) == 0)
            s_song = &song;
    s_armed = s_song != nullptr;
    s_clockReset = false;
    s_showing = false;
    if (s_song)
        SDL_Log("[MUSIC] now playing: %s - %s", s_song->artist, s_song->title);
}

/* The song the music is playing now: the radio's track where it has one, else
 * the game's own, named as its stream's file named it.  False when there is
 * neither to name. */
bool names()
{
    if (radio::wanted())
    {
        s_artist = radio::artist();
        s_title = radio::title();
    }
    else if (s_song)
    {
        s_artist = s_song->artist;
        s_title = s_song->title;
    }
    else
        return false;
    return !s_artist.empty() || !s_title.empty();
}

/* Once a frame (onSwap): when to show the panel, and where it is. */
void nowPlayingTick(win32::WinApplication* app)
{
    using namespace nowplaying;
    radio::tick();   // the player's own tracks, if a race is to have them
    const float hold = holdSeconds();
    const bool running = raceIsRunning();
    if (running)
    {
        // Whether the race's clock runs (the next song waits out a pause too).
        const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
        if (clock != s_lastClock)
            s_clockMovedNs = SDL_GetTicksNS();
    }
    if (hold <= 0.0f || !running)
    {
        if (!running)
            s_showing = false;
        else
            s_lastClock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
        s_wasRunning = running;
        hide();
        return;
    }
    if (!s_wasRunning)
    {
        // A race begins: its song shown, whether it named it now or before.
        s_armed = s_song != nullptr || radio::wanted();
        s_clockReset = false;
        s_showing = false;
    }
    s_wasRunning = true;
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    const Uint64 now = SDL_GetTicksNS();
    if (clock < s_lastClock && (s_song || radio::wanted()))
    {
        s_armed = true;   // restarted
        s_showing = false;
    }
    /* Another of the radio's tracks -- the next one asked for, or the one
     * before it played out: named as it starts, mid-race as at a race's. */
    if (const unsigned generation = radio::generation(); generation != s_generation)
    {
        s_generation = generation;
        if (radio::wanted())
        {
            s_armed = true;
            s_clockReset = true;
            s_showing = false;
        }
    }
    s_lastClock = clock;
    /* The last race's clock stands until the new race sets it going again:
     * shown only once it has been seen back under kDelay. */
    if (float(clock) < kDelay * kTicksPerSecond)
        s_clockReset = true;
    if (s_armed && s_clockReset && float(clock) >= kDelay * kTicksPerSecond)
    {
        s_armed = false;
        if (names())
        {
            s_showing = true;
            s_start = clock;
            SDL_Log("[MUSIC] now playing shown: %s - %s", s_artist.c_str(), s_title.c_str());
        }
    }
    else if (s_showing && !names())
        s_showing = false;   // the music stopped: nothing to name
    const Art* a = s_showing ? art() : nullptr;
    if (!a)
    {
        hide();
        return;
    }
    const float t = float(clock - s_start) / kTicksPerSecond;
    if (t > kSlideIn + hold + kSlideOut)
    {
        s_showing = false;
        hide();
        return;
    }
    if (now - s_clockMovedNs > kPausedNs)
    {
        hide();   // paused: back where it was when the clock runs again
        return;
    }
    // In from the left easing to rest, out to the left gathering speed.
    const float in = easeOut(t / kSlideIn);
    const float out = 1.0f - easeOut(1.0f - (t - kSlideIn - hold) / kSlideOut);
    const float shown = t < kSlideIn + hold ? in : 1.0f - out;
    show(*a, s_artist.c_str(), s_title.c_str(), shown, t);
}

}  // namespace nfs3hp
