#include "native_feedback.h"

#if NFS_FEEDBACK

#include "native_hud_font.h"
#include "native_time_of_day.h"
#include "native_track_imports.h"
#include <lib/overlay.h>
#include <lib/timer.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <memory>
#include <mutex>
#include <string>
#include <system_error>
#include <vector>

/* Port, for working on it: a note typed over a race, kept with where it was
 * typed (a Debug build, or cmake -DNFS_DEBUG_TOOLS=ON; native_feedback.h).
 *
 * The backtick -- the key left of 1, or wherever else the keyboard's layout
 * types it -- while driving stops the race and opens a bar at the picture's
 * bottom; the same key, or Escape, closes it and the race goes on.  Return
 * starts a new line.  Where the car stands goes into the log as the bar opens,
 * what was typed as it closes: NFS_FEEDBACK_LOG, or nfs3_feedback.log in the
 * project's folder (the system's temporary one, if that is gone).
 *
 * The race loop (sub_4c4e40) draws a frame only when its clock has ticked, so
 * a bar over a race whose clock stands would never be drawn.  The game's
 * thread therefore stays in feedbackSwap, right after a frame's swap: its time
 * stands still as it does with the window in the background (suspendTime: its
 * timers wait, and with them the sound), and the frame just drawn is shown
 * again and again with the bar over it (glide2x::presentHeld).  The guest's
 * context is let go meanwhile, so the thread that pumps the messages runs.
 *
 * The keys are taken in SDL's event filter, before the game's message pump:
 * none typed reaches the game.  A key held since before still tells the game
 * when it is let go, or the throttle would stay down. */
namespace nfs3hp
{

std::string raceTrackName(win32::WinApplication* app);   // native_autorace.cpp

namespace
{

namespace feedback
{
constexpr SDL_Scancode kKey = SDL_SCANCODE_GRAVE;
constexpr const char* kLogSetting = "NFS_FEEDBACK_LOG";
constexpr const char* kLogFile = "nfs3_feedback.log";
constexpr Uint32 kFrameMs = 16;          // between two showings of the held frame
constexpr Uint64 kCaretMs = 500;         // the caret on, then off, so long each
constexpr std::size_t kMostBytes = 4000; // of one note

// The race's (native_autorace.cpp, native_world_objects.cpp).
constexpr x86::reg32 kPlayerCar = 0x5efa48;
constexpr x86::reg32 kTrack = 0x6fd4ac;
constexpr x86::reg32 kBackward = 0x6fd4c0, kMirror = 0x6fd4c4, kWeather = 0x6fd4cc;
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940;
constexpr x86::reg32 kNodeSize = 0x24, kNodeRight = 0x18;
constexpr x86::reg32 kNodesMost = 50000;
constexpr x86::reg32 kCarPosition = 0x98, kCarSpeed = 0xb8, kCarRight = 0xc0, kCarForward = 0xd8;
constexpr x86::reg32 kCarFolder = 0x1e4, kCarFolderMost = 16, kLapsDone = 0x234;
constexpr float kFixedOne = 65536.0f;
constexpr float kKmh = 3.6f;
constexpr float kDegrees = 57.2957795f;
constexpr float kAlong = 90.0f;          // the yaw of a car facing along the road

// The bar, HUD units (kOverlayUnits high).
constexpr float kPadX = 14.0f, kPadY = 9.0f;
constexpr float kTextCap = 10.0f, kHeadCap = 7.0f;   // the capitals' heights
constexpr float kLineStep = 18.0f, kHeadStep = 16.0f;
constexpr std::size_t kLinesShown = 5;               // the last ones; the note itself may be longer
constexpr float kCaretWidth = 1.5f;
constexpr float kEdge = 1.0f;
constexpr float kBar[4] = { 0.02f, 0.03f, 0.05f, 0.86f };
constexpr float kEdgeColour[4] = { 1.0f, 0.75f, 0.2f, 0.9f };
constexpr float kHead[3] = { 1.0f, 0.78f, 0.3f };
constexpr float kText[3] = { 1.0f, 1.0f, 1.0f };
constexpr float kCaret[4] = { 1.0f, 1.0f, 1.0f, 0.95f };
constexpr const char* kHint = "backtick: save     Enter: new line";
}  // namespace feedback

using namespace feedback;

enum class State { Closed, Asked, Open, Closing };

std::atomic<State> s_state{ State::Closed };
bool (*s_mayOpen)(win32::WinApplication*) = nullptr;

/* The filter's own, and the note, which the game's thread reads: SDL calls the
 * filter on whichever thread sends an event (the pads' keys come from the
 * game's). */
std::mutex s_lock;
bool s_eaten[SDL_SCANCODE_COUNT] = {};   // pressed without the game being told
bool s_textIgnored = false;              // what the last key pressed types is not the note's
std::string s_note;                      // UTF-8

struct Art
{
    std::shared_ptr<OverlayArt> pictures;
    HudFont font;
};

const Art* art()
{
    static const std::unique_ptr<Art> made = [] {
        auto a = std::make_unique<Art>();
        a->pictures = std::make_shared<OverlayArt>();
        if (readHudFont(*a->pictures, a->font))
            return a;
        if (!readVelocityFont(*a->pictures, a->font))
            a.reset();
        else
            for (unsigned code = kVelocityGlow; code < 256; ++code)   // its letters' glows, not letters
                a->font.glyphs[code].known = false;
        return a;
    }();
    return made.get();
}

void eraseLast(std::string& text)
{
    while (!text.empty() && (static_cast<unsigned char>(text.back()) & 0xc0) == 0x80)
        text.pop_back();
    if (!text.empty())
        text.pop_back();
}

/* The backtick: by its usual place, whatever that types (a Greek layout), or by
 * what it types, plain or as pressed now (layouts that have it elsewhere). */
bool isBacktick(const SDL_KeyboardEvent& key)
{
    return key.scancode == kKey || key.key == SDLK_GRAVE
        || SDL_GetKeyFromScancode(key.scancode, key.mod, false) == SDLK_GRAVE;
}

/* A key pressed or let go; false to keep it from the game. */
bool keyPasses(win32::WinApplication* app, const SDL_KeyboardEvent& key)
{
    if (key.scancode <= SDL_SCANCODE_UNKNOWN || key.scancode >= SDL_SCANCODE_COUNT)
        return s_state != State::Open;
    bool& eaten = s_eaten[key.scancode];
    if (!key.down)
    {
        const bool passes = !eaten;
        eaten = false;
        return passes;
    }
    if (isBacktick(key))
    {
        const State state = s_state;
        const bool ours = eaten || state != State::Closed || s_mayOpen(app);
        if (!ours)
            return true;
        s_textIgnored = true;
        if (!key.repeat)
        {
            if (state == State::Closed)
                s_state = State::Asked;
            else if (state == State::Asked)
                s_state = State::Closed;
            else
                s_state = State::Closing;
        }
        eaten = true;
        return false;
    }
    if (s_state != State::Open)
        return !(eaten && key.repeat);   // still held from the note
    if (key.key == SDLK_RETURN && (key.mod & SDL_KMOD_ALT))
        return true;                     // fullscreen (window.cpp)
    s_textIgnored = key.repeat && !eaten;   // held since before the note: the throttle
    if (s_textIgnored)
        return false;
    eaten = true;
    switch (key.key)
    {
    case SDLK_BACKSPACE:
        eraseLast(s_note);
        break;
    case SDLK_RETURN:
    case SDLK_KP_ENTER:
        if (s_note.size() < kMostBytes)
            s_note += '\n';
        break;
    case SDLK_ESCAPE:
        s_state = State::Closing;
        break;
    default:
        break;
    }
    return false;
}

bool SDLCALL eventFilter(void* userdata, SDL_Event* event)
{
    switch (event->type)
    {
    case SDL_EVENT_KEY_DOWN:
    case SDL_EVENT_KEY_UP:
    {
        std::lock_guard<std::mutex> guard(s_lock);
        return keyPasses(static_cast<win32::WinApplication*>(userdata), event->key);
    }
    case SDL_EVENT_TEXT_INPUT:
    {
        std::lock_guard<std::mutex> guard(s_lock);
        if (s_state != State::Open)
            return s_state == State::Closed;
        if (!s_textIgnored && s_note.size() + SDL_strlen(event->text.text) <= kMostBytes)
            s_note += event->text.text;
        return false;
    }
    case SDL_EVENT_QUIT:
    {
        std::lock_guard<std::mutex> guard(s_lock);
        if (s_state == State::Open)
            s_state = State::Closing;
        return true;
    }
    default:
        return true;
    }
}

/* SDL sends typed text only while it is started on the window, from its main thread. */
void typeText(bool on)
{
    SDL_RunOnMainThread([](void* start) {
        SDL_Window* window = SDL_GetKeyboardFocus();
        if (!window)
        {
            int count = 0;
            SDL_Window** windows = SDL_GetWindows(&count);
            if (windows && count > 0)
                window = windows[0];
            SDL_free(windows);
        }
        if (!window)
            return;
        if (start)
            SDL_StartTextInput(window);
        else
            SDL_StopTextInput(window);
    }, on ? reinterpret_cast<void*>(1) : nullptr, false);
}

std::string logPath()
{
    const char* wanted = SDL_getenv(kLogSetting);
    if (wanted && *wanted)
        return wanted;
    std::error_code error;
    std::filesystem::path folder = NFS_FEEDBACK_FOLDER;
    if (!std::filesystem::is_directory(folder, error))
        folder = std::filesystem::temp_directory_path(error);
    return error ? std::string(kLogFile) : (folder / kLogFile).string();
}

void appendLog(const std::string& path, const std::string& text)
{
    std::FILE* file = std::fopen(path.c_str(), "ab");
    const bool written = file && std::fwrite(text.data(), 1, text.size(), file) == text.size();
    if ((file && std::fclose(file) != 0) || !written)
        SDL_Log("[FEEDBACK] could not write %s", path.c_str());
}

template<typename... Values>
std::string format(const char* pattern, Values... values)
{
    char text[256];
    SDL_snprintf(text, sizeof text, pattern, values...);
    return text;
}

struct Place
{
    std::string title;   // the bar's: the track and the node
    std::string log;     // the log's lines
};

/* An angle between two sides: "12 degrees left", or "0 degrees" for none. */
std::string leaning(float degrees, const char* positive, const char* negative)
{
    const long whole = std::lround(degrees);
    return format("%ld degrees%s", std::labs(whole), whole > 0 ? positive : whole < 0 ? negative : "");
}

/* Where the first player's car is: the nearest of the track's nodes, and from
 * it as assets/objects/placements.txt places an object -- metres to the road's
 * right, along it and up, and the nose's angle from the road's right.  Then
 * how it stands, in words: its nose off the road's way on (the way the nodes
 * count, whichever way the race goes), the slope it is on, and its lean. */
Place placeNow(win32::WinApplication* app)
{
    auto word = [app](x86::reg32 at) -> x86::reg32 { return app->getMemory<x86::reg32>(at); };
    auto real = [app](x86::reg32 at) -> float { return app->getMemory<float>(at); };
    auto fixed = [&](x86::reg32 at) { return float(x86::sreg32(word(at))) / kFixedOne; };

    const x86::reg32 track = word(kTrack), car = word(kPlayerCar);
    Place place;
    place.title = raceTrackName(app);
    SDL_Time now = 0;
    SDL_DateTime date{};
    if (SDL_GetCurrentTime(&now))
        SDL_TimeToDateTime(now, &date, true);
    place.log = format("\n[%04d-%02d-%02d %02d:%02d:%02d] ", date.year, date.month, date.day, date.hour, date.minute,
                       date.second)
              + place.title + format(" (track %u, ", unsigned(track)) + tracks::raceFolder(track) + ")\n";
    if (!car)
        return place;

    const float at[3] = { real(car + kCarPosition), real(car + kCarPosition + 4), real(car + kCarPosition + 8) };
    const float nose[2] = { real(car + kCarForward), real(car + kCarForward + 8) };
    const x86::reg32 nodes = word(kNodes), count = word(kNodeCount);
    if (nodes && count >= 2 && count <= kNodesMost)
    {
        x86::reg32 nearest = 0;
        float best = INFINITY;
        for (x86::reg32 k = 0; k < count; ++k)
        {
            float far = 0.0f;
            for (x86::reg32 axis = 0; axis < 3; ++axis)
            {
                const float d = fixed(nodes + k * kNodeSize + 4 * axis) - at[axis];
                far += d * d;
            }
            if (far < best)
            {
                best = far;
                nearest = k;
            }
        }
        const x86::reg32 node = nodes + nearest * kNodeSize;
        float right[2] = { float(x86::sreg8(app->getMemory<x86::reg8>(node + kNodeRight))),
                           float(x86::sreg8(app->getMemory<x86::reg8>(node + kNodeRight + 2))) };
        const float length = std::hypot(right[0], right[1]);
        if (length > 0.0f)
        {
            right[0] /= length;
            right[1] /= length;
        }
        const float dx = at[0] - fixed(node), dz = at[2] - fixed(node + 8);
        const float across = dx * right[0] + dz * right[1], along = dz * right[0] - dx * right[1];
        const float yaw = std::atan2(nose[1] * right[0] - nose[0] * right[1], nose[0] * right[0] + nose[1] * right[1]);
        place.title += format("   node %u", unsigned(nearest));
        place.log += format("  node %u of %u: across %.2f m, along %.2f m, up %.2f m, yaw %.0f\n", unsigned(nearest),
                            unsigned(count), double(across), double(along), double(at[1] - fixed(node + 4)),
                            double(yaw * kDegrees));
        const float off = std::remainder(yaw * kDegrees - kAlong, 360.0f);   // to the left
        auto rise = [&](x86::reg32 axis) {   // an axis' angle over the level
            return std::atan2(real(axis + 4), std::hypot(real(axis), real(axis + 8))) * kDegrees;
        };
        place.log += "  facing " + leaning(off, " left", " right") + " of the track's direction"
                   + (std::fabs(off) > 90.0f ? " (against it)" : "") + "; nose " + leaning(rise(car + kCarForward), " up", " down")
                   + "; leaning " + leaning(rise(car + kCarRight), " left", " right") + "\n";
    }
    std::string folder;
    for (x86::reg32 k = 0; k < kCarFolderMost; ++k)
    {
        const char letter = char(app->getMemory<x86::reg8>(car + kCarFolder + k));
        if (!letter)
            break;
        folder += letter;
    }
    place.log += format("  world %.2f %.2f %.2f; %.0f km/h; lap %u; car ", double(at[0]), double(at[1]), double(at[2]),
                        double(std::fabs(real(car + kCarSpeed)) * kKmh), unsigned(word(car + kLapsDone)) + 1)
               + folder + format("; %02d:00, %s%s%s\n", activeRaceHour(app), word(kWeather) ? "wet" : "dry",
                                 word(kBackward) ? ", backward" : "", word(kMirror) ? ", mirrored" : "");
    return place;
}

/* The font's own codes (Latin-1): a letter it has not is shown as '?', and is whole in the log. */
std::string shown(const std::string& note, const HudFont& font)
{
    std::string out;
    const char* at = note.c_str();
    while (const Uint32 code = SDL_StepUTF8(&at, nullptr))
        out += code == '\n' ? '\n' : code < 256 && font.glyphs[code].known ? char(code) : '?';
    return out;
}

/* The note in lines no wider than `most` (texels), broken at spaces where there are any. */
std::vector<std::string> wrapped(const std::string& text, const HudFont& font, float most)
{
    std::vector<std::string> lines(1);
    for (const char letter : text)
    {
        if (letter == '\n')
        {
            lines.emplace_back();
            continue;
        }
        lines.back() += letter;
        if (letter == ' ' || hudTextAdvance(font, lines.back().c_str()) <= most)
            continue;
        std::string& line = lines.back();
        const std::size_t space = line.rfind(' ');
        const std::size_t cut = space == std::string::npos ? line.size() - 1 : space + 1;
        if (cut == 0)
            continue;
        std::string rest = line.substr(cut);
        line.resize(cut);
        lines.push_back(std::move(rest));
    }
    return lines;
}

std::shared_ptr<const Overlay> bar(const Art& a, const std::string& title, const std::string& note, bool caret)
{
    int x = 0, y = 0, w = 0, h = 0, pixelW = 0, pixelH = 0;
    const float wide = win32::glide2x::screenRect(x, y, w, h, pixelW, pixelH) ? kOverlayUnits * float(w) / float(h)
                                                                             : kOverlayUnits * 4.0f / 3.0f;
    const float textScale = kTextCap / a.font.capTexels, headScale = kHeadCap / a.font.capTexels;
    std::vector<std::string> lines = wrapped(shown(note, a.font), a.font, (wide - 2.0f * kPadX) / textScale);
    if (lines.size() > kLinesShown)
        lines.erase(lines.begin(), lines.end() - std::ptrdiff_t(kLinesShown));

    auto overlay = std::make_shared<Overlay>();
    Overlay& o = *overlay;
    o.art = a.pictures;
    auto flat = [&o](float x0, float y0, float x1, float y1, const float c[4]) {
        o.quads.push_back({ x0, y0, x1, y1, 0.0f, 0.0f, 0.0f, 0.0f, c[0], c[1], c[2], c[3], OverlayQuad::Flat });
    };
    // `top`: the capitals' top.
    auto write = [&](float left, float top, float scale, const std::string& text, const float colour[3]) {
        addHudText(o.quads, *a.pictures, a.font, left, top - a.font.capTop * scale, scale, text.c_str(), colour, 1.0f);
    };
    const float top = kOverlayUnits - 2.0f * kPadY - kHeadStep - kLineStep * float(lines.size());
    flat(0.0f, top, wide, kOverlayUnits, kBar);
    flat(0.0f, top, wide, top + kEdge, kEdgeColour);
    write(kPadX, top + kPadY, headScale, title, kHead);
    write(wide - kPadX - hudTextAdvance(a.font, kHint) * headScale, top + kPadY, headScale, kHint, kHead);
    float lineTop = top + kPadY + kHeadStep;
    for (const std::string& line : lines)
    {
        write(kPadX, lineTop, textScale, line, kText);
        lineTop += kLineStep;
    }
    if (caret)
    {
        const float left = kPadX + hudTextAdvance(a.font, lines.back().c_str()) * textScale + kCaretWidth;
        flat(left, lineTop - kLineStep - 1.0f, left + kCaretWidth, lineTop - kLineStep + kTextCap + 1.0f, kCaret);
    }
    return overlay;
}

/* The note as the log has it: its lines set in, blank ones at the end left out. */
std::string logged(std::string note)
{
    while (!note.empty() && (note.back() == '\n' || note.back() == ' '))
        note.pop_back();
    if (note.empty())
        return "  note: (none)\n";
    std::string out = "  note: ";
    for (const char letter : note)
    {
        out += letter;
        if (letter == '\n')
            out += "        ";
    }
    return out + "\n";
}

}  // namespace

void feedbackInstall(win32::WinApplication* app, bool (*mayOpen)(win32::WinApplication* app))
{
    s_mayOpen = mayOpen;
    SDL_SetEventFilter(eventFilter, app);
    SDL_Log("[FEEDBACK] the backtick takes a note in a race; notes go to %s", logPath().c_str());
}

bool feedbackOpen()
{
    const State state = s_state;
    return state == State::Open || state == State::Closing;
}

void feedbackSwap(win32::WinApplication* app, x86::CPU& cpu)
{
    if (s_state != State::Asked)
        return;
    const Art* a = art();
    {
        std::lock_guard<std::mutex> guard(s_lock);
        if (s_state != State::Asked)
            return;
        if (!a || !s_mayOpen(app))
        {
            if (!a)
                SDL_Log("[FEEDBACK] no font to write with");
            s_state = State::Closed;
            return;
        }
        s_note.clear();
        s_state = State::Open;
    }
    win32::suspendTime(true);
    const Place place = placeNow(app);
    const std::string path = logPath();
    appendLog(path, place.log);
    typeText(true);

    app->unlockContext(cpu);
    std::string note;
    while (s_state == State::Open && !cpu.terminate)
    {
        {
            std::lock_guard<std::mutex> guard(s_lock);
            note = s_note;
        }
        if (!win32::glide2x::presentHeld(OverlayFeedback, bar(*a, place.title, note, SDL_GetTicks() / kCaretMs % 2 == 0)))
        {
            SDL_Log("[FEEDBACK] this renderer cannot hold a frame (NFS_THRASH_GL=0)");
            break;
        }
        SDL_Delay(kFrameMs);
    }
    app->lockContext(cpu);

    {
        std::lock_guard<std::mutex> guard(s_lock);
        note = s_note;
    }
    appendLog(path, logged(note));
    typeText(false);
    win32::suspendTime(false);
    s_state = State::Closed;
    SDL_Log("[FEEDBACK] note kept in %s", path.c_str());
}

}  // namespace nfs3hp

#endif   // NFS_FEEDBACK
