#include <nfs3hp.h>
#include "native_ai_brain.h"
#include "native_time_of_day.h"
#include "native_track_imports.h"
#include <lib/profiler.h>
#include <SDL3/SDL.h>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

/* Port: a race the game sets up and runs on its own, for timing the opponents
 * (NFS_AUTORACE; tools/tune_difficulty.py drives it), and the player's
 * collisions with the other cars switched off.
 *
 * Collisions (NFS_PLAYER_COLLISIONS, on; 0 or off for none).  sub_4310c0 puts
 * each car on the frame's list and, for every car already on it within the two
 * cars' reach (+0x120), calls sub_430c80(car, other): up to 32 steps of pushing
 * the two apart (sub_42fee0) and then the knock between them (sub_42f280, both
 * cars' velocities and spins).  carsCollide, hooked at the top of sub_430c80
 * (tools/apply_autorace.py), leaves out any pair with a player's car in it
 * ([0x5efa48], one a player): the player drives through opponents, traffic and
 * cops, and they through him.  Always off in an automatic race.
 *
 * An automatic race (NFS_AUTORACE=1).  The films end as they start, and the
 * first screen's loop goes straight into a race (autoRaceNow, from
 * native_frontend_loop.cpp's menuLoop): the settings as the player left them
 * (config.dat), a single race ([0x6fd3b8] 0) of one player ([0x6fd3b0] 0), a
 * full grid ([0x6fd4d0] 2), no traffic ([0x6fd4e8] 1), and what the run asks
 * for over them:
 *   NFS_AUTORACE_TRACK    a number from 0, or a track's name ([0x6fd4ac]); an
 *                         imported track's name or folder ("Raceway #2",
 *                         trk013, or 13), raced as its base
 *                         (native_track_imports.cpp)
 *   NFS_AUTORACE_LAPS     ([0x6fd4b4])
 *   NFS_AUTORACE_WEATHER  wet or dry ([0x6fd4cc]; the track says rain or snow)
 *   NFS_AUTORACE_TIME     day or night ([0x6fd4c8])
 *   NFS_AUTORACE_BACKWARD, NFS_AUTORACE_MIRROR  1 or 0 ([0x6fd4c0], [0x6fd4c4])
 *   NFS_AUTORACE_CLASS    AAA, AA, A, BB, B, CC, C, A-all, B-all, C-all, or the
 *                         setting's own number ([0x6fd4d4])
 *   NFS_AUTORACE_SKILL    beginner or expert ([0x6fd4f0])
 * The player's car is given nothing at every step (autoRaceStep, where
 * sub_4c67a0 has handed the cars their inputs: the race loop at 0x4c52f6,
 * tools/apply_autorace.py) -- it stands on the grid, and the opponents, with
 * no collisions with it, race on their own.  With NFS_AUTORACE_THROTTLE on it
 * is given full throttle from the start instead, straight ahead: a race's
 * opening as a player drives it, for timing the frames (tools/race_bench.py,
 * with NFS_AUTORACE_LIMIT the seconds to drive).  NFS_AUTORACE_STEER=1 steers
 * it along the road as well (autoSteer: towards the track's node kAhead nodes
 * on, no faster than kCruise), and NFS_AUTORACE_STOP=<node> brakes it to a
 * stop once it reaches that node, to look at what stands there (the 3D
 * trees: tools/race_bench.py's pictures).  "[AUTORACE] go" is logged
 * as the race's clock starts.  Once every opponent has done its
 * laps, or NFS_AUTORACE_LIMIT seconds of the race have gone by (600), the
 * result goes to NFS_AUTORACE_RESULT (JSON): the race as it was set up, and for
 * each opponent its driver, its car (its folder, +0x1e4), its laps done
 * (+0x234) and their times (+0x240, 1/64 s each) -- and the game ends at once,
 * its settings unsaved (lib/sdl-backend/file.cpp).  NFS_HEADLESS hides the
 * window and NFS_TIME_SCALE runs the race's clock faster (lib/timer.cpp,
 * renderer.cpp). */
namespace nfs3hp
{

namespace
{

namespace auto_
{
// The race.
constexpr x86::reg32 kPlayerCars = 0x5efa48;      // a player's car each
constexpr x86::reg32 kPlayersRacing = 0x6fd518;
constexpr x86::reg32 kThisPlayer = 0x6fd4f4;      // this machine's player
constexpr x86::reg32 kGivenInputs = 0x7d36f0;     // each player's four bytes for this step
// The four bytes: steering, throttle, brake (0 to 0xff), a bit each of 8 more
// (native_controls_pipeline.cpp).  Full throttle and nothing else:
constexpr x86::reg32 kFullThrottle = 0xffu << 8;
constexpr x86::reg32 kGameReplay = 0x6fd3a0;      // more than 1: the game's own replay
constexpr x86::reg32 kClock = 0x7d3684;           // the race's clock, 64 a second
constexpr x86::reg32 kGo = 0x220;                 // where it lets the cars go (sub_482620)
constexpr x86::reg32 kRacers = 0x5efc48, kRacerCount = 0x5efda0;
constexpr x86::reg32 kCarFirst = 0x5e1120, kCarSize = 0x9ac;
constexpr x86::reg32 kMostCars = 16;
// A car.
constexpr x86::reg32 kCarFolder = 0x1e4;          // its body name, a string
constexpr x86::reg32 kCarFlags = 0x200;           // 0x10 traffic, 0x20 a cop
constexpr x86::reg8 kTrafficBit = 0x10, kCopBit = 0x20;
constexpr x86::reg32 kCarPlace = 0x1f0;           // its place among the loaded cars
constexpr x86::reg32 kLapsDone = 0x234;
constexpr x86::reg32 kLapTimes = 0x240;           // 1/64 s each
constexpr x86::reg32 kLapsMost = 16;
constexpr double kTicksPerSecond = 64.0;
// Steering along the road (NFS_AUTORACE_STEER): the track's nodes ([0x5dd948], 0x24
// bytes each, the middle in 16.16 at +0), a car's place, velocity and axes.
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24;
constexpr x86::reg32 kCarPosition = 0x98, kCarVelocity = 0xa4, kCarRight = 0xc0, kCarForward = 0xd8;
constexpr x86::reg32 kAhead = 4;                  // nodes (about 6 m each) to steer at
constexpr float kSteerGain = 2.5f;                // full lock at this much of the way sideways
constexpr float kCruise = 25.0f;                  // m/s, throttle off above
constexpr float kNearStop = 12.0f;                // m/s, within kSlowNodes of the stop
constexpr long kSlowNodes = 15;
constexpr x86::reg32 kFullBrake = 0xffu << 16;
// The standings table, for the drivers' names.
constexpr x86::reg32 kRows = 0x7254f8, kTable = 0x7254fc, kRowStride = 24;
constexpr x86::reg32 kRowName = 0x00, kRowCar = 0x14;
// The race's setup.
constexpr x86::reg32 kPlayersKind = 0x6fd3b0;     // 0 one player
constexpr x86::reg32 kRaceType = 0x6fd3b8;        // 0 a single race
constexpr x86::reg32 kTrack = 0x6fd4ac;
constexpr x86::reg32 kLaps = 0x6fd4b4;
constexpr x86::reg32 kNight = 0x6fd4c8, kWeather = 0x6fd4cc;
constexpr x86::reg32 kOpponentNumber = 0x6fd4d0;  // 2 a full grid
constexpr x86::reg32 kOpponentClass = 0x6fd4d4;
constexpr x86::reg32 kTraffic = 0x6fd4e8;         // 0 on, 1 off
constexpr x86::reg32 kSkill = 0x6fd4f0;           // 1 Beginner, 0 Expert
constexpr x86::reg32 kSetupFrom = 0x6fd4a8, kSetupTo = 0x6fd4f0;   // inclusive: reported raw
constexpr x86::reg32 kFullGrid = 2, kNoTraffic = 1;
constexpr x86::reg32 kLapsLeast = 1, kLapsMostSet = 99;
constexpr double kLimit = 600.0;                  // s of the race before giving up, NFS_AUTORACE_LIMIT
}  // namespace auto_

const char* const kTrackNames[] = { "Hometown",     "Redrock Ridge", "Atlantica",  "Rocky Pass", "Country Woods",
                                    "Lost Canyons", "Aquatica",      "The Summit", "Empire City" };
const char* const kClassNames[] = { "none", "A-all", "B-all", "C-all", "AAA", "AA", "A", "BB", "B", "CC", "C" };
constexpr int kTrackCount = int(sizeof kTrackNames / sizeof *kTrackNames);
constexpr int kClassCount = int(sizeof kClassNames / sizeof *kClassNames);

bool switchOn(const char* name, bool fallback)
{
    const char* text = SDL_getenv(name);
    if (!text || !*text)
        return fallback;
    return !(SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0);
}

const char* setting(const char* name)
{
    const char* text = SDL_getenv(name);
    return text && *text ? text : nullptr;
}

x86::reg32 word(win32::WinApplication* app, x86::reg32 at)
{
    return app->getMemory<x86::reg32>(at);
}

bool validCar(x86::reg32 car)
{
    return car >= auto_::kCarFirst && car < auto_::kCarFirst + auto_::kMostCars * auto_::kCarSize
           && (car - auto_::kCarFirst) % auto_::kCarSize == 0;
}

std::string trackName(x86::reg32 track)
{
    const std::string imported = tracks::chosenLabel();
    if (!imported.empty())
        return imported;
    if (track < x86::reg32(kTrackCount))
        return kTrackNames[track];
    char name[16];
    SDL_snprintf(name, sizeof name, "trk%03u", unsigned(track));
    return name;
}

std::string className(x86::reg32 value)
{
    return value < x86::reg32(kClassCount) ? kClassNames[value] : std::to_string(value);
}

/* A name from a list, letters compared without case or spaces, or a number:
 * its place in the list (-1 for none). */
int byName(const char* text, const char* const* names, int count)
{
    if (!text)
        return -1;
    auto squeeze = [](const char* s) {
        std::string out;
        for (; *s; ++s)
            if (*s != ' ' && *s != '_')
                out += char(SDL_tolower(*s));
        return out;
    };
    const std::string wanted = squeeze(text);
    for (int i = 0; i < count; ++i)
        if (squeeze(names[i]) == wanted)
            return i;
    char* end = nullptr;
    const long number = SDL_strtol(text, &end, 0);
    return end && *end == 0 && number >= 0 && number < 1000 ? int(number) : -1;
}

std::string carFolder(win32::WinApplication* app, x86::reg32 car)
{
    const char* name = &app->getMemory<char>(car + auto_::kCarFolder);
    std::string folder;
    for (int i = 0; i < 32 && name[i]; ++i)
        folder += name[i];
    return folder;
}

/* A car's driver, as the standings table names it. */
std::string driverName(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 rows = SDL_min(word(app, auto_::kRows), x86::reg32(32));
    const x86::reg32 place = word(app, car + auto_::kCarPlace);
    for (x86::reg32 r = 0; r < rows; ++r)
    {
        const x86::reg32 row = auto_::kTable + r * auto_::kRowStride;
        if (word(app, row + auto_::kRowCar) != place)
            continue;
        std::string name;
        if (const x86::reg32 text = word(app, row + auto_::kRowName))
        {
            const char* s = &app->getMemory<char>(text);
            for (int i = 0; i < 40 && s[i]; ++i)
                name += s[i];
        }
        return name;
    }
    return std::string();
}

bool playersCar(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 players = SDL_min(word(app, auto_::kPlayersRacing), x86::reg32(2));
    for (x86::reg32 p = 0; p < players; ++p)
        if (word(app, auto_::kPlayerCars + 4 * p) == car)
            return true;
    return false;
}

/* The race's racers but the players, the cops and the traffic. */
std::vector<x86::reg32> opponents(win32::WinApplication* app)
{
    std::vector<x86::reg32> cars;
    const x86::reg32 count = SDL_min(word(app, auto_::kRacerCount), auto_::kMostCars);
    for (x86::reg32 k = 0; k < count; ++k)
    {
        const x86::reg32 car = word(app, auto_::kRacers + 4 * k);
        if (!validCar(car) || playersCar(app, car))
            continue;
        if (app->getMemory<x86::reg8>(car + auto_::kCarFlags) & (auto_::kTrafficBit | auto_::kCopBit))
            continue;
        cars.push_back(car);
    }
    return cars;
}

std::string jsonText(const std::string& text)
{
    std::string out = "\"";
    for (char c : text)
    {
        if (c == '"' || c == '\\')
            out += '\\';
        if (static_cast<unsigned char>(c) >= 0x20)
            out += c;
    }
    return out + "\"";
}

std::string number(double value)
{
    char text[32];
    SDL_snprintf(text, sizeof text, "%.4f", value);
    return text;
}

struct AutoRace
{
    bool on = false;
    bool entered = false;     // the race has been gone into
    bool started = false;     // its first step seen
    bool going = false;       // its clock started ("[AUTORACE] go" logged)
    bool throttle = false;    // NFS_AUTORACE_THROTTLE: the player's car driven
    bool steer = false;       // NFS_AUTORACE_STEER: and steered along the road
    long stopAt = -1;         // NFS_AUTORACE_STOP: the node it stops at
    bool stopped = false;
};

AutoRace& autoRace()
{
    static AutoRace* a = [] {
        AutoRace* made = new AutoRace;
        made->on = switchOn("NFS_AUTORACE", false);
        made->throttle = switchOn("NFS_AUTORACE_THROTTLE", false);
        made->steer = switchOn("NFS_AUTORACE_STEER", false);
        if (const char* stop = setting("NFS_AUTORACE_STOP"))
            made->stopAt = SDL_atoi(stop);
        return made;
    }();
    return *a;
}

/* The player's car's inputs steered along the road: at the node kAhead past
 * the nearest, the throttle off above kCruise, braked once past `stopAt`. */
x86::reg32 autoSteer(win32::WinApplication* app, AutoRace& a)
{
    const x86::reg32 car = word(app, auto_::kPlayerCars + 4 * word(app, auto_::kThisPlayer));
    const x86::reg32 nodes = word(app, auto_::kNodes), count = word(app, auto_::kNodeCount);
    if (!car || !nodes || count < 2 || count > 50000)
        return auto_::kFullThrottle;
    auto f = [app](x86::reg32 at) { return app->getMemory<float>(at); };
    auto fixed = [app](x86::reg32 at) { return float(x86::sreg32(app->getMemory<x86::reg32>(at))) / 65536.0f; };
    const float x = f(car + auto_::kCarPosition), z = f(car + auto_::kCarPosition + 8);
    x86::reg32 nearest = 0;
    float best = 1e30f;
    for (x86::reg32 k = 0; k < count; ++k)
    {
        const float dx = fixed(nodes + k * auto_::kNodeSize) - x, dz = fixed(nodes + k * auto_::kNodeSize + 8) - z;
        if (dx * dx + dz * dz < best)
        {
            best = dx * dx + dz * dz;
            nearest = k;
        }
    }
    if (a.stopAt >= 0 && long(nearest) >= a.stopAt && !a.stopped)
    {
        a.stopped = true;
        SDL_Log("[AUTORACE] stopped at node %u", unsigned(nearest));
    }
    const x86::reg32 at = nodes + ((nearest + auto_::kAhead) % count) * auto_::kNodeSize;
    float tx = fixed(at) - x, tz = fixed(at + 8) - z;
    const float length = std::sqrt(tx * tx + tz * tz);
    if (length > 0.0f)
    {
        tx /= length;
        tz /= length;
    }
    const float side = tx * f(car + auto_::kCarRight) + tz * f(car + auto_::kCarRight + 8);
    const float ahead = tx * f(car + auto_::kCarForward) + tz * f(car + auto_::kCarForward + 8);
    float turn = ahead < 0.0f ? (side < 0.0f ? -1.0f : 1.0f) : side * auto_::kSteerGain;
    turn = SDL_clamp(turn, -1.0f, 1.0f);
    const float vx = f(car + auto_::kCarVelocity), vz = f(car + auto_::kCarVelocity + 8);
    const float cruise = a.stopAt >= 0 && long(nearest) + auto_::kSlowNodes >= a.stopAt ? auto_::kNearStop : auto_::kCruise;
    const bool fast = vx * vx + vz * vz > cruise * cruise;
    const x86::reg32 steering = x86::reg32(x86::reg8(x86::sreg8(std::lround(turn * 127.0f))));
    // Stopped: braked, still steered along the road, so it does not spin off it.
    if (a.stopped)
        return steering | auto_::kFullBrake;
    return steering | (fast ? 0u : auto_::kFullThrottle);
}

[[noreturn]] void finish(win32::WinApplication* app, const char* why)
{
    std::string path = "autorace.result.json";
    if (const char* wanted = setting("NFS_AUTORACE_RESULT"))
        path = wanted;
    const x86::reg32 track = word(app, auto_::kTrack), laps = word(app, auto_::kLaps);
    const x86::reg32 clock = word(app, auto_::kClock);
    std::string json = "{\n";
    json += "  \"ended\": " + jsonText(why) + ",\n";
    json += "  \"race_seconds\": " + number(clock > auto_::kGo ? double(clock - auto_::kGo) / auto_::kTicksPerSecond : 0.0) + ",\n";
    json += "  \"track\": " + std::to_string(track) + ",\n";
    json += "  \"track_name\": " + jsonText(trackName(track)) + ",\n";
    json += "  \"laps\": " + std::to_string(laps) + ",\n";
    json += std::string("  \"weather\": ") + (word(app, auto_::kWeather) ? "\"wet\"" : "\"dry\"") + ",\n";
    {
        char todBuf[16];
        SDL_snprintf(todBuf, sizeof todBuf, "\"%02d:00\"", activeRaceHour(app));
        json += std::string("  \"time\": ") + todBuf + ",\n";
    }
    json += "  \"class\": " + jsonText(className(word(app, auto_::kOpponentClass))) + ",\n";
    json += std::string("  \"skill\": ") + (word(app, auto_::kSkill) ? "\"beginner\"" : "\"expert\"") + ",\n";
    json += "  \"difficulty\": " + number(double(aiDifficulty(app))) + ",\n";
    json += "  \"settings\": {";
    for (x86::reg32 at = auto_::kSetupFrom; at <= auto_::kSetupTo; at += 4)
    {
        char entry[40];
        SDL_snprintf(entry, sizeof entry, "%s\"%08x\": %u", at == auto_::kSetupFrom ? "" : ", ", unsigned(at),
                     unsigned(word(app, at)));
        json += entry;
    }
    json += "},\n  \"opponents\": [";
    const std::vector<x86::reg32> cars = opponents(app);
    for (std::size_t i = 0; i < cars.size(); ++i)
    {
        const x86::reg32 car = cars[i];
        const x86::reg32 done = SDL_min(word(app, car + auto_::kLapsDone), auto_::kLapsMost);
        double total = 0.0;
        std::string lapList;
        for (x86::reg32 l = 0; l < done; ++l)
        {
            const double lap = double(x86::sreg32(word(app, car + auto_::kLapTimes + 4 * l))) / auto_::kTicksPerSecond;
            total += lap;
            lapList += (l ? ", " : "") + number(lap);
        }
        json += std::string(i ? ",\n" : "\n") + "    {\"driver\": " + jsonText(driverName(app, car)) + ", \"car\": "
                + jsonText(carFolder(app, car)) + ", \"laps_done\": " + std::to_string(done) + ", \"finished\": "
                + (done >= laps ? "true" : "false") + ", \"seconds\": " + number(total) + ", \"lap_seconds\": ["
                + lapList + "]}";
    }
    json += "\n  ]\n}\n";
    if (!SDL_SaveFile(path.c_str(), json.data(), json.size()))
        SDL_Log("[AUTORACE] could not write %s: %s", path.c_str(), SDL_GetError());
    SDL_Log("[AUTORACE] over (%s): %s", why, path.c_str());
    profiler::flush();   // NFS_PROFILE's last samples, before the game ends at once
    std::fflush(nullptr);
    std::_Exit(0);   // the game's settings, changed for this race, are not saved
}

}  // namespace

/* The track being raced, by name; an imported one's with its folder. */
std::string raceTrackName(win32::WinApplication* app)
{
    return trackName(word(app, auto_::kTrack));
}

bool playerCollisionsOn()
{
    static const bool on = switchOn("NFS_PLAYER_COLLISIONS", true);
    return on && !autoRace().on;
}

/* At the top of sub_430c80 (tools/apply_autorace.py): true to leave a pair of
 * cars alone -- the call returns as it would. */
bool carsCollide(win32::WinApplication* app, x86::CPU& cpu)
{
    if (playerCollisionsOn())
        return false;
    if (!playersCar(app, cpu.eax) && !playersCar(app, cpu.edx))
        return false;
    cpu.esp += 4;   // its return address: the call is over
    return true;
}

bool autoRaceRunning()
{
    return autoRace().on;
}

bool autoRaceHeadless()
{
    static const bool on = switchOn("NFS_HEADLESS", false);
    return on;
}

/* From native_frontend_loop.cpp's menuLoop, each pass of a screen: in an
 * automatic race, the race is set up and true says to go into it now; back in
 * the menus after it, the game ends. */
bool autoRaceNow(win32::WinApplication* app, bool afterRace)
{
    AutoRace& a = autoRace();
    if (!a.on)
        return false;
    if (afterRace || a.started)
        finish(app, "back in the menus");
    if (!a.entered)
        a.entered = true;
    auto& m = *app;
    auto put = [&](x86::reg32 at, x86::reg32 value) { m.getMemory<x86::reg32>(at) = value; };
    put(auto_::kRaceType, 0);
    put(auto_::kPlayersKind, 0);
    put(auto_::kOpponentNumber, auto_::kFullGrid);
    put(auto_::kTraffic, auto_::kNoTraffic);
    if (const char* wanted = setting("NFS_AUTORACE_TRACK"))
    {
        // An imported track by its name or folder, or by its folder's number.
        int track = tracks::chooseImportedByName(app, wanted);
        if (track < 0)
        {
            track = byName(wanted, kTrackNames, kTrackCount);
            if (track >= kTrackCount)
            {
                char folder[16];
                SDL_snprintf(folder, sizeof folder, "trk%03d", track);
                track = tracks::chooseImportedByName(app, folder);
                if (track < 0)
                    SDL_Log("[AUTORACE] no track %s", wanted);
            }
            else if (track >= 0)
                tracks::chooseGameTrack(app, x86::reg32(track));
        }
    }
    if (const char* laps = setting("NFS_AUTORACE_LAPS"))
        put(auto_::kLaps, x86::reg32(SDL_clamp(SDL_atoi(laps), int(auto_::kLapsLeast), int(auto_::kLapsMostSet))));
    if (const char* weather = setting("NFS_AUTORACE_WEATHER"))
        put(auto_::kWeather, SDL_strcasecmp(weather, "wet") == 0 || SDL_strcmp(weather, "1") == 0 ? 1 : 0);
    if (const char* backward = setting("NFS_AUTORACE_BACKWARD"))
        put(0x6fd4c0, SDL_atoi(backward) != 0);
    if (const char* mirror = setting("NFS_AUTORACE_MIRROR"))
        put(0x6fd4c4, SDL_atoi(mirror) != 0);
    if (const char* time = setting("NFS_AUTORACE_TIME"))
    {
        int hour = -1;
        if (SDL_strcasecmp(time, "night") == 0 || SDL_strcmp(time, "1") == 0)
            hour = 23;
        else if (SDL_strcasecmp(time, "day") == 0 || SDL_strcmp(time, "0") == 0)
            hour = 12;
        else
        {
            const char* colon = SDL_strchr(time, ':');
            const int parsed = SDL_atoi(time);
            if ((colon || (parsed >= 2 && parsed < 24)) && parsed >= 0 && parsed < 24)
                hour = parsed;
        }
        if (hour >= 0)
        {
            setTimeOfDayHour(hour, false);
            put(auto_::kNight, isNightHour(hour) ? 1 : 0);
        }
    }
    const int opponentClass = byName(setting("NFS_AUTORACE_CLASS"), kClassNames, kClassCount);
    if (opponentClass > 0 && opponentClass < kClassCount)
        put(auto_::kOpponentClass, x86::reg32(opponentClass));
    if (const char* skill = setting("NFS_AUTORACE_SKILL"))
        put(auto_::kSkill, SDL_strcasecmp(skill, "beginner") == 0 ? 1 : 0);
    if (const char* diff = setting("NFS_AUTORACE_DIFFICULTY"))
    {
        const float val = SDL_clamp(float(SDL_atof(diff)), 0.0f, 1.0f);
        setAiDifficulty(val, false);
        put(auto_::kSkill, val < 0.5f ? 1 : 0);
    }
    SDL_Log("[AUTORACE] into the race: %s, %u laps, %s, %02d:00 (%s), opponents %s, %s (diff %.2f)",
            trackName(word(app, auto_::kTrack)).c_str(), unsigned(word(app, auto_::kLaps)),
            word(app, auto_::kWeather) ? "wet" : "dry", activeRaceHour(app),
            word(app, auto_::kNight) ? "night" : "day",
            className(word(app, auto_::kOpponentClass)).c_str(), word(app, auto_::kSkill) ? "beginner" : "expert",
            double(aiDifficulty(app)));
    return true;
}

/* Where sub_4c67a0 has handed this step's inputs to the cars (the race loop
 * at 0x4c52f6, tools/apply_autorace.py): in an automatic race, the player's
 * car is given nothing -- or full throttle once the race is on, with
 * NFS_AUTORACE_THROTTLE -- and the race ends once the opponents are done or
 * the time limit runs out. */
void careerRaceStep(win32::WinApplication* app, x86::CPU& cpu);   // native_career_race.cpp
void aiRescueStep(win32::WinApplication* app, x86::CPU& cpu);     // native_ai.cpp
void carLampNames(win32::WinApplication* app);                    // native_vertices.cpp

void autoRaceStep(win32::WinApplication* app, x86::CPU& cpu)
{
    carLampNames(app);
    careerRaceStep(app, cpu);
    if (cpu.terminate)
        return;
    aiRescueStep(app, cpu);
    if (cpu.terminate)
        return;
    AutoRace& a = autoRace();
    if (!a.on || word(app, auto_::kGameReplay) > 1)
        return;
    a.started = true;
    const x86::reg32 clock = word(app, auto_::kClock);
    const bool going = clock > auto_::kGo;
    app->getMemory<x86::reg32>(auto_::kGivenInputs + 4 * word(app, auto_::kThisPlayer)) =
        going && a.throttle ? (a.steer || a.stopAt >= 0 ? autoSteer(app, a) : auto_::kFullThrottle) : 0;
    if (!going)
        return;
    if (!a.going)
    {
        a.going = true;
        SDL_Log("[AUTORACE] go%s", a.throttle ? ": the player's car at full throttle" : "");
        profiler::mark("go");
    }
    const std::vector<x86::reg32> cars = opponents(app);
    const x86::reg32 laps = word(app, auto_::kLaps);
    bool allDone = !cars.empty();
    for (x86::reg32 car : cars)
        allDone = allDone && word(app, car + auto_::kLapsDone) >= laps;
    if (allDone)
        finish(app, "every opponent done");
    static const double limit = [] {
        const char* text = setting("NFS_AUTORACE_LIMIT");
        const double parsed = text ? SDL_atof(text) : 0.0;
        return parsed > 0.0 ? parsed : auto_::kLimit;
    }();
    if (double(clock - auto_::kGo) / auto_::kTicksPerSecond > limit)
        finish(app, "the time limit ran out");
}

}  // namespace nfs3hp
