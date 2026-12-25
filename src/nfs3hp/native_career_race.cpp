#include "native_career.h"
#include "career_tune.h"
#include "native_ai_brain.h"
#include "native_boost.h"
#include "native_car_classes.h"
#include "native_car_handling.h"
#include "native_emp.h"
#include "native_guest.h"
#include "native_hud_font.h"
#include "native_nitro.h"
#include "native_settings.h"
#include "native_time_of_day.h"
#include "native_track_imports.h"
#include "car_slots.h"
#include <lib/overlay.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <map>
#include <memory>

/* The career's races.
 *
 * Every event runs as a single race, or Hot Pursuit, of the game's, set up as
 * the event says (prepareRace) -- never its tournament or knockout, which
 * choose their own tracks and know nothing of the added ones.  What the event
 * is about is watched here, each step of the race (careerRaceStep):
 *
 *   the road    how far each car has come along it, from its node (+0x1c) and
 *               its place against that node's middle, m; a car's place in the
 *               race is that, or when it got to the end
 *   the start   from a point: every car put on the road there while the
 *               countdown runs, as the game's own reset puts one back
 *   the gates   distances from the start: the clock's (checkpoint), or where
 *               the last car goes out (lastcar)
 *   the end     the player at the end of the road, arrested, out of time or
 *               out: a moment to see it, then the race is left as its own
 *               pause menu leaves it ([0x7d369c]), to the results
 *
 * The car's upgrades are in a copy of its car.viv, read in the place of the
 * game's for the career's races alone (careerFile).  A rival never drives the
 * player's own model, whose file that would be too (careerOpponent). */
namespace nfs3hp
{

bool raceIsRunning();                                                         // nfs3hp_main.cpp
float empGaugeRight();                                                        // native_emp_gauge.cpp
float nitroGaugeBottom();                                                     // native_nitro_gauge.cpp
bool backupChase(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 cop, x86::reg32 racer, x86::sreg32 node);
bool backupPutOnRoad(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, x86::sreg32 node);   // native_backup.cpp
void setTimeOfDayHour(int hour, bool save);                                   // native_time_of_day.cpp
bool isNightHour(int hour);
int timeOfDayHour();

namespace career
{
namespace
{

namespace at_
{
// The game's: a race's settings.
constexpr x86::reg32 kPlayerCar = 0x6fd2bc;
constexpr x86::reg32 kTransmission = 0x6fd2d4;    // 0 manual, 1 automatic
constexpr x86::reg32 kPlayersKind = 0x6fd3b0, kRaceType = 0x6fd3b8;
constexpr x86::reg32 kTrack = 0x6fd4ac, kLaps = 0x6fd4b4, kBackward = 0x6fd4c0, kMirror = 0x6fd4c4;
constexpr x86::reg32 kNight = 0x6fd4c8, kWeather = 0x6fd4cc, kOpponentNumber = 0x6fd4d0, kOpponentClass = 0x6fd4d4;
constexpr x86::reg32 kTraffic = 0x6fd4e8, kSkill = 0x6fd4f0, kThisPlayer = 0x6fd4f4;
constexpr x86::reg32 kSet[] = { kPlayerCar, kTransmission, kPlayersKind, kRaceType, kTrack, kLaps, kBackward, kMirror, kNight,
                                kWeather, kOpponentNumber, kOpponentClass, kTraffic, kSkill };   // what an event sets, put back after it
constexpr x86::reg32 kSingle = 0, kHotPursuit = 3;
// As a race's grid is counted.
constexpr x86::reg32 kPlayersRacing = 0x6fd518, kOpponentCount = 0x6fd520, kCopCount = 0x6fd524, kTrafficCount = 0x6fd528;
constexpr x86::reg32 kPlayersCops = 0x6fd51c;
constexpr int kMostCars = 16;
// The race.
constexpr x86::reg32 kGameReplay = 0x6fd3a0;      // more than 1: the game's own replay
constexpr x86::reg32 kClock = 0x7d3684, kGo = 0x220;
constexpr float kTicks = 64.0f;
constexpr x86::reg32 kLeave = 0x7d369c, kAgain = 0x7d3698, kLeaveTo = 0x7d36b4;   // the race loop's way out (sub_4c4e40)
constexpr x86::reg32 kMarkEnded = 0x4ce750;       // eax 1: every car's end state
constexpr x86::reg32 kGivenInputs = 0x7d36f0;     // each player's four bytes for this step
constexpr x86::reg32 kPlayerCars = 0x5efa48;
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24;
constexpr float kFixed = 65536.0f;
// A car.
constexpr x86::reg32 kCars = 0x5e1120, kCarSize = 0x9ac;
constexpr x86::reg32 kNode = 0x1c, kCentre = 0x98, kVelocity = 0xa4, kRight = 0xc0, kUp = 0xcc, kForward = 0xd8, kSpin = 0xe4;
constexpr x86::reg32 kHit = 0x168, kTouch = 0x170;   // m/s lost into what it hit, and what: a wall 0x4xxxx, an object 0x6xxxx
constexpr x86::reg32 kFolder = 0x1e4, kKind = 0x200, kRecord = 0x220;
constexpr x86::reg32 kGear = 0x50b, kTable = 0x528, kRedline = 0x1c4, kRevs = 0x590, kOwnSpeed = 0x7c4;
constexpr x86::reg32 kProgressAt = 0x704;         // when its progress ([+8], from the line) last grew: 6 s, and sub_409b70 puts it back
constexpr x86::reg32 kChasing = 0x624;            // a cop's: the racer it is after
constexpr x86::reg32 kTicketsAllowed = 0x6fd4bc;  // the ticket that arrests: laps + 1, the game's
constexpr x86::reg32 kResetting = 0x524, kResetFlash = 0x174;
constexpr x86::reg8 kRacerBit = 0x08, kTrafficBit = 0x10, kCopBit = 0x20;
constexpr x86::reg32 kTickets = 0x2c8;            // a racer's: one each time a cop stops it; arrested at laps + 1 ([0x6fd4bc])
constexpr x86::reg32 kPulledOver = 0x9a4;         // a cop has stopped it: "ARRESTED" is up, the ticket still to be written
constexpr x86::reg32 kRecords = 0x6fd52c, kRecordSize = 0x6c;
constexpr x86::reg32 kGuestLow = 0x400000, kGuestHigh = 0x11000000;
constexpr x86::reg8 kFirstGear = 2;
}  // namespace at_

/* The races' own numbers. */
namespace tune
{
// The grid at a point.
constexpr float kRowGap = 9.0f, kLaneGap = 2.4f;  // m between rows, and to either side of the middle
constexpr float kDragLane = 2.6f;                 // m between the drag's lanes
constexpr int kDragLanes = 3;                     // the middle one and one to each side
constexpr float kRideLeast = 0.15f, kRideMost = 1.3f;   // m a car's middle can be over the road
constexpr float kBehindLine = 6.0f;               // m the first row stands before the line
// The end.
constexpr float kSeeTheEnd = 3.0f;                // s from the player's end to the results
constexpr float kArrestSeen = 2.0f;
constexpr float kOutSeen = 3.0f, kOutLift = 400.0f;   // s a car that is out stands there; m it is then taken up
// The police of a run: behind the grid from the first moment, and after the player at the go.
constexpr float kCopsBack = 24.0f, kCopsApart = 13.0f;   // m behind the last row, and between two
constexpr float kCopsAgain = 1.5f;                // s between two looks at whether they are still on him
constexpr float kCopsLost = 260.0f, kCopsReturn = 90.0f; // m behind him a cop is lost, and is put back at
constexpr int kCopsForRivals = 3;                 // every so many-th goes after a rival, where there are some
constexpr float kMoving = 4.0f;                   // m on is getting somewhere
constexpr float kJump = 60.0f;                    // m in a step: a car put elsewhere, not driven
// The tests.
constexpr int kLineZones = 9;
constexpr float kZoneHalf = 26.0f;                // m along the road to each side of the bend's middle
constexpr float kZoneWide = 2.2f;                 // m to each side of the old line
constexpr float kZoneApart = 130.0f;
constexpr float kZoneSeconds = 1.4f;              // in them that give the player away
constexpr float kBandHalf = 1.5f;                 // s to each side of the old lap time
constexpr float kBandShare = 1.0f;                // of being given away, for a lap in it
constexpr float kHealth = 34.0f;                  // m/s of hits a rival takes
constexpr float kHitLeast = 2.0f;                 // m/s: a touch, not a hit
constexpr float kHitReach = 7.5f;                 // m from the player for a hit to be his
constexpr float kHitAgain = 0.35f;                // s before the same rival is hurt again
// The drag.
constexpr float kShiftFrom = 0.90f, kShiftTo = 0.985f;   // of the redline: a perfect shift
constexpr float kShiftPush = 2.4f, kShiftSeconds = 0.55f; // m/s2, wearing down
constexpr float kMusclePush = 1.1f, kMuscleSeconds = 2.2f; // the big engines' start
constexpr float kLaneEase = 1.6f, kLaneFast = 4.5f, kLaneGrip = 14.0f;   // 1/s to the lane; m/s across at most; m/s2 to get there
constexpr float kLaneAim = 5.0f, kLaneTurn = 1.6f;  // 1/s: the heading brought along the road; rad/s at most
constexpr float kLaneSteer = 0.055f, kLaneDamp = 0.10f;    // lock a metre off the lane; a m/s across it
constexpr float kLaneHead = 1.6f;                 // and the heading's
constexpr float kLaneKey = 0.45f;                 // of full lock: the player asks for the next lane
// The rival's pace: what the player's car needs with its shifts well done, a bit more in the first chapters.
constexpr float kRivalMargin = 1.16f, kRivalSkill = 0.10f; // times it at skill 0; less this at skill 1
constexpr float kRivalCurve = 1.5f;               // metres go with the time to this power
constexpr float kFlashSeconds = 1.1f;
// Marks on the road.
constexpr float kMarksReach = 260.0f, kMarkStep = 5.0f;
constexpr float kGateHalf = 9.0f;                 // m to each side of the middle
}  // namespace tune

constexpr float kRed[3] = { 1.0f, 0.06f, 0.03f }, kAmber[3] = { 1.0f, 0.62f, 0.05f }, kGreen[3] = { 0.1f, 1.0f, 0.25f };

/* The big engines of the drag's harder start: American V8s with little grip to use them. */
const char* const kMuscle[] = { "69gx", "70ss", "cama", "coug", "dcdy", "gt5e", "hell", "mac2", "mcob", "mer2", "plem", "yenk" };

struct Racer
{
    bool in = false;                    // a racer of this race
    x86::reg32 car = 0;
    float lastAlong = 0.0f;             // m along the track, last step
    float done = 0.0f;                  // m from the line
    float ended = -1.0f;                // s: when it got to the end; -1 not yet
    bool out = false;                   // held: the last at a gate, or wrecked
    float hold[3] = {};
    float health = 1.0f;
    float hurtAt = -10.0f;
    bool arrested = false;
    int tickets = 0;
    float toldAt = 0.0f;                // m: its progress when the game was last told of it
    float outAt = 0.0f;
    bool lifted = false;                // taken off the road, once seen to stop
};

struct Zone
{
    float middle;                       // m from the line
};

struct Race
{
    const Event* event = nullptr;
    std::string car;                    // the player's folder
    Tuning tuning;
    std::string tunedFile;              // the archive with its upgrades, "" for the game's own
    std::vector<x86::reg32> kept;       // the settings as they were (at_::kSet)
    int keptHour = 12;
    float keptDifficulty = 0.0f;
    bool keptOwnDifficulty = false;     // set on its own, not worked out from the game's Skill
    std::string keptTrack;              // the imported track chosen, "" for one of the game's
    std::vector<int> rivals;            // places drawn already
    int cops = 0;
    bool copsPlaced = false;
    float copsAt = 0.0f;                // s: when they are next looked at
    // Running.
    bool started = false, placed = false, ended = false, left = false;
    int starts = 0;
    x86::sreg32 clock = -1;
    float line = 0.0f, total = 0.0f, road = 0.0f;
    std::vector<float> at;              // m along at each node
    std::array<Racer, at_::kMostCars> racers;
    int player = -1;
    Outcome outcome;
    float endAt = -1.0f;
    int gate = 0;
    float budget = 0.0f;                // s left at the last gate, checkpoint
    std::vector<Zone> zones;
    float lapFrom = 0.0f, lastLap = 0.0f;
    int lap = 0;
    unsigned missesFrom = 0, startsFrom = 0;
    bool crashed = false;
    int lane = 0;
    bool laneHeld = false;
    x86::reg8 gear = 0;
    float dragPace = 15.0f;             // s the drag's rival takes, at the least
    float lastRevs = 0.0f, shiftUntil = -1.0f;
    std::string flash;
    float flashUntil = -1.0f;
    const float* flashColour = kAmber;
};

Race s_race;
bool s_armed = false;                   // from prepareRace to raceDone

x86::reg32 word(win32::WinApplication* app, x86::reg32 at) { return app->getMemory<x86::reg32>(at); }
float value(win32::WinApplication* app, x86::reg32 at) { return app->getMemory<float>(at); }

float nodePart(win32::WinApplication* app, x86::reg32 nodes, int node, int part)
{
    return float(x86::sreg32(word(app, nodes + x86::reg32(node) * at_::kNodeSize + 4 * x86::reg32(part)))) / at_::kFixed;
}

bool isMuscle(const std::string& folder)
{
    return std::any_of(std::begin(kMuscle), std::end(kMuscle), [&](const char* one) { return folder == one; });
}

std::string lowered(std::string text)
{
    for (char& c : text)
        c = c == '\\' ? '/' : char(SDL_tolower(static_cast<unsigned char>(c)));
    return text;
}

bool endsWith(const std::string& text, const std::string& end)
{
    return text.size() >= end.size() && text.compare(text.size() - end.size(), end.size(), end) == 0;
}

std::vector<unsigned char> readBytes(const std::string& path)
{
    std::size_t size = 0;
    void* data = SDL_LoadFile(path.c_str(), &size);
    std::vector<unsigned char> out;
    if (data)
        out.assign(static_cast<unsigned char*>(data), static_cast<unsigned char*>(data) + size);
    SDL_free(data);
    return out;
}

/* A file of the game's folder, where nfs3hp.ini is. */
std::string gameFile(const std::string& path)
{
    const std::string& ini = settingsFile();
    const std::size_t slash = ini.find_last_of("/\\");
    return (slash == std::string::npos ? std::string() : ini.substr(0, slash + 1)) + path;
}

/* Where the career writes: beside nfs3hp.ini. */
std::string careerFolder()
{
    const std::string folder = gameFile("career");
    SDL_CreateDirectory(folder.c_str());
    return folder + "/";
}


bool twoEnds()
{
    return s_race.event->laps == 0;
}

float seconds(win32::WinApplication* app)
{
    const x86::sreg32 clock = x86::sreg32(word(app, at_::kClock)) - x86::sreg32(at_::kGo);
    return float(clock) / at_::kTicks;
}

void flash(const std::string& text, const float* colour, float now, float lasts = tune::kFlashSeconds)
{
    s_race.flash = text;
    s_race.flashColour = colour;
    s_race.flashUntil = now + lasts;
}

/* ---------------------------------------------------------------------------
 * The road
 * ------------------------------------------------------------------------- */

bool readRoad(win32::WinApplication* app)
{
    const x86::reg32 nodes = word(app, at_::kNodes), count = word(app, at_::kNodeCount);
    if (!nodes || count < 8 || count > 50000)
        return false;
    s_race.at.assign(count, 0.0f);
    float run = 0.0f;
    for (x86::reg32 k = 0; k < count; ++k)
    {
        s_race.at[k] = run;
        const int next = int((k + 1) % count);
        float d = 0.0f;
        for (int i = 0; i < 3; ++i)
        {
            const float step = nodePart(app, nodes, next, i) - nodePart(app, nodes, int(k), i);
            d += step * step;
        }
        run += std::sqrt(d);
    }
    s_race.road = run;
    return run > 100.0f;
}

int nodeAt(float metres)
{
    metres = std::fmod(metres, s_race.road);
    if (metres < 0.0f)
        metres += s_race.road;
    const auto it = std::upper_bound(s_race.at.begin(), s_race.at.end(), metres);
    return int(it - s_race.at.begin()) - 1;
}

float way()
{
    return s_race.event->backward ? -1.0f : 1.0f;
}

/* The way along the road at a node, level: x, z. */
void tangentAt(win32::WinApplication* app, int node, float& tx, float& tz)
{
    const x86::reg32 nodes = word(app, at_::kNodes);
    const int count = int(s_race.at.size());
    const int a = (node + count - 1) % count, b = (node + 1) % count;
    tx = nodePart(app, nodes, b, 0) - nodePart(app, nodes, a, 0);
    tz = nodePart(app, nodes, b, 2) - nodePart(app, nodes, a, 2);
    const float length = std::sqrt(tx * tx + tz * tz);
    tx = length > 0.0f ? tx / length * way() : 0.0f;
    tz = length > 0.0f ? tz / length * way() : 1.0f;
}

/* How far along the track a car is, m the way the nodes are numbered. */
float alongOf(win32::WinApplication* app, x86::reg32 car)
{
    const int count = int(s_race.at.size());
    int node = int(x86::sreg32(word(app, car + at_::kNode)));
    if (node < 0 || node >= count)
        return -1.0f;
    float tx, tz;
    tangentAt(app, node, tx, tz);
    const x86::reg32 nodes = word(app, at_::kNodes);
    const float dx = value(app, car + at_::kCentre) - nodePart(app, nodes, node, 0);
    const float dz = value(app, car + at_::kCentre + 8) - nodePart(app, nodes, node, 2);
    // No more than about a node of it: a car far off its node's line says nothing more.
    const float past = SDL_clamp((dx * tx + dz * tz) * way(), -8.0f, 8.0f);
    return s_race.at[std::size_t(node)] + past;
}

float wrapped(float metres)
{
    const float half = s_race.road * 0.5f;
    while (metres > half) metres -= s_race.road;
    while (metres < -half) metres += s_race.road;
    return metres;
}

/* How far to the right of the road's middle a car is, the way it is raced. */
float acrossOf(win32::WinApplication* app, x86::reg32 car, float* tangentX = nullptr, float* tangentZ = nullptr)
{
    const int node = int(x86::sreg32(word(app, car + at_::kNode)));
    if (node < 0 || node >= int(s_race.at.size()))
        return 0.0f;
    float tx, tz;
    tangentAt(app, node, tx, tz);
    if (tangentX) { *tangentX = tx; *tangentZ = tz; }
    const x86::reg32 nodes = word(app, at_::kNodes);
    const float dx = value(app, car + at_::kCentre) - nodePart(app, nodes, node, 0);
    const float dz = value(app, car + at_::kCentre + 8) - nodePart(app, nodes, node, 2);
    // Its right is up x forward; the sign is the car's own right's, whatever the hand of the axes.
    const float rx = tz, rz = -tx;
    const float sign = rx * value(app, car + at_::kRight) + rz * value(app, car + at_::kRight + 8);
    const float facing = tx * value(app, car + at_::kForward) + tz * value(app, car + at_::kForward + 8);
    return (dx * rx + dz * rz) * (sign * facing < 0.0f ? -1.0f : 1.0f);
}

/* ---------------------------------------------------------------------------
 * The cars
 * ------------------------------------------------------------------------- */

bool inRace(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 record = word(app, car + at_::kRecord);
    return record >= at_::kRecords && record < at_::kRecords + at_::kMostCars * at_::kRecordSize
           && (record - at_::kRecords) % at_::kRecordSize == 0;
}

void findRacers(win32::WinApplication* app)
{
    const x86::reg32 mine = word(app, at_::kPlayerCars);
    s_race.player = -1;
    for (int k = 0; k < at_::kMostCars; ++k)
    {
        Racer& r = s_race.racers[std::size_t(k)];
        r = Racer();
        r.car = at_::kCars + x86::reg32(k) * at_::kCarSize;
        const x86::reg8 kind = app->getMemory<x86::reg8>(r.car + at_::kKind);
        const bool racer = (kind & at_::kRacerBit) != 0 && (kind & (at_::kTrafficBit | at_::kCopBit)) == 0;
        r.in = inRace(app, r.car) && (racer || r.car == mine);
        if (r.in && r.car == mine)
            s_race.player = k;
    }
}

// Stopped by a cop, or with its ticket already.
bool isCaught(win32::WinApplication* app, const Racer& r)
{
    return word(app, r.car + at_::kPulledOver) != 0 || int(word(app, r.car + at_::kTickets)) > 0;
}

/* The police of a run (not the player's own): on the road behind the grid
 * before the go and in pursuit from it.  One that has lost him, or been left
 * far behind, is put back a little way behind.  False if the game stopped. */
bool runPolice(win32::WinApplication* app, x86::CPU& cpu, float now)
{
    const Event& e = *s_race.event;
    if ((e.kind != Kind::Pursuit && e.kind != Kind::Escape) || s_race.player < 0 || s_race.ended)
        return true;
    const Racer& me = s_race.racers[std::size_t(s_race.player)];
    if (isCaught(app, me))
        return true;                      // he is theirs: nobody can be sent after him any more
    const bool first = !s_race.copsPlaced;
    if (!first && (now <= 0.0f || now < s_race.copsAt))
        return true;
    std::vector<int> rivals;
    for (int k = 0; k < at_::kMostCars; ++k)
        if (s_race.racers[std::size_t(k)].in && k != s_race.player && !isCaught(app, s_race.racers[std::size_t(k)]))
            rivals.push_back(k);
    const int rows = (int(rivals.size()) + 2) / 2;
    int number = 0;
    for (int k = 0; k < at_::kMostCars; ++k)
    {
        const x86::reg32 cop = at_::kCars + x86::reg32(k) * at_::kCarSize;
        if (!inRace(app, cop) || !(app->getMemory<x86::reg8>(cop + at_::kKind) & at_::kCopBit))
            continue;
        ++number;
        const bool forRival = number % tune::kCopsForRivals == 0 && !rivals.empty();
        const x86::reg32 target = forRival ? s_race.racers[std::size_t(rivals[std::size_t(number) % rivals.size()])].car : me.car;
        if (first)
        {
            const float back = tune::kBehindLine + float(rows) * tune::kRowGap + tune::kCopsBack + float(number - 1) * tune::kCopsApart;
            if (!backupPutOnRoad(app, cpu, cop, x86::sreg32(nodeAt(e.start - way() * back))))
                return false;
            continue;
        }
        const float dx = value(app, cop + at_::kCentre) - value(app, me.car + at_::kCentre);
        const float dz = value(app, cop + at_::kCentre + 8) - value(app, me.car + at_::kCentre + 8);
        const bool lost = dx * dx + dz * dz > tune::kCopsLost * tune::kCopsLost;
        if (!lost && word(app, cop + at_::kChasing) != 0)
            continue;
        // -1: where it is, only joined again.
        const x86::sreg32 node = lost ? x86::sreg32(nodeAt(alongOf(app, me.car) - way() * (tune::kCopsReturn + 8.0f * float(number)))) : -1;
        if (!backupChase(app, cpu, cop, target, node))
            return false;
    }
    s_race.copsPlaced = true;
    s_race.copsAt = SDL_max(now, 0.0f) + (first ? 0.0f : tune::kCopsAgain);
    return true;
}

/* Every racer put on the road at the start, the player in the last row -- or,
 * one against one, beside the rival. */
bool placeGrid(win32::WinApplication* app, x86::CPU& cpu)
{
    const Event& e = *s_race.event;
    std::vector<int> order;
    for (int k = 0; k < at_::kMostCars; ++k)
        if (s_race.racers[std::size_t(k)].in && k != s_race.player)
            order.push_back(k);
    const bool pair = order.size() == 1;
    if (s_race.player >= 0)
        order.push_back(s_race.player);
    // How high each stands over the road where the game has just put it: nothing settles before the go,
    // and the reset leaves a car a metre up.
    std::vector<float> rides;
    for (const int k : order)
    {
        const x86::reg32 car = s_race.racers[std::size_t(k)].car, nodes = word(app, at_::kNodes);
        const int node = SDL_clamp(int(x86::sreg32(word(app, car + at_::kNode))), 0, int(s_race.at.size()) - 1);
        float ride = 0.0f;
        for (int i = 0; i < 3; ++i)
            ride += (value(app, car + at_::kCentre + 4 * x86::reg32(i)) - nodePart(app, nodes, node, i))
                    * value(app, car + at_::kUp + 4 * x86::reg32(i));
        rides.push_back(SDL_clamp(ride, tune::kRideLeast, tune::kRideMost));
    }
    for (std::size_t place = 0; place < order.size(); ++place)
    {
        const int row = pair ? 0 : int(place / 2);
        const float side = place % 2 == 0 ? -1.0f : 1.0f;
        const float lateral = order.size() == 1 ? 0.0f : side * (e.kind == Kind::Drag ? tune::kDragLane * 0.5f : tune::kLaneGap);
        const float back = tune::kBehindLine + float(row) * tune::kRowGap;
        const x86::reg32 car = s_race.racers[std::size_t(order[place])].car;
        const int node = nodeAt(e.start - way() * back);
        if (!backupPutOnRoad(app, cpu, car, x86::sreg32(node)))
            return false;
        float tx, tz;
        tangentAt(app, node, tx, tz);
        const float rx = tz, rz = -tx;            // its axes are only worked out as it next moves
        // From the road's middle (the reset takes a lane of its own), and the last metres its node leaves over.
        const float over = wrapped(e.start - way() * back - s_race.at[std::size_t(node)]) * way();
        const x86::reg32 nodes = word(app, at_::kNodes);
        // Its axes are the road's now: across along its right, up by its ride along its up.
        float right[3], up[3], forward[3];
        for (x86::reg32 i = 0; i < 3; ++i)
        {
            right[i] = value(app, car + at_::kRight + 4 * i);
            up[i] = value(app, car + at_::kUp + 4 * i);
            forward[i] = value(app, car + at_::kForward + 4 * i);
        }
        const float side_ = right[0] * rx + right[2] * rz < 0.0f ? -1.0f : 1.0f;
        const float ahead = forward[0] * tx + forward[2] * tz < 0.0f ? -1.0f : 1.0f;
        for (x86::reg32 i = 0; i < 3; ++i)
            app->getMemory<float>(car + at_::kCentre + 4 * i) = nodePart(app, nodes, node, int(i)) + right[i] * side_ * lateral
                                                                + forward[i] * ahead * over + up[i] * rides[place];
        app->getMemory<x86::reg32>(car + at_::kResetting) = 0;
        app->getMemory<x86::reg32>(car + at_::kResetFlash) = 0;
    }
    return true;
}

/* On its place of the grid until the start: the game's own hold is on its own
 * grid.  Its height is left to the springs. */
void holdAtStart(win32::WinApplication* app, const Racer& r)
{
    for (x86::reg32 k = 0; k < 3; k += 2)
    {
        app->getMemory<float>(r.car + at_::kCentre + 4 * k) = r.hold[k];
        app->getMemory<float>(r.car + at_::kVelocity + 4 * k) = 0.0f;
    }
    for (x86::reg32 k = 0; k < 3; ++k)
        app->getMemory<float>(r.car + at_::kSpin + 4 * k) = value(app, r.car + at_::kSpin + 4 * k) * 0.5f;
}

void holdStill(win32::WinApplication* app, Racer& r)
{
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        app->getMemory<float>(r.car + at_::kCentre + 4 * k) = r.hold[k];
        app->getMemory<float>(r.car + at_::kVelocity + 4 * k) = 0.0f;
        app->getMemory<float>(r.car + at_::kSpin + 4 * k) = 0.0f;
    }
    app->getMemory<float>(r.car + at_::kOwnSpeed) = 0.0f;
}

/* Out of the race: slowed where it is, then standing. */
void putOut(win32::WinApplication* app, Racer& r, float now)
{
    r.out = true;
    r.outAt = now;
    for (x86::reg32 k = 0; k < 3; ++k)
        r.hold[k] = value(app, r.car + at_::kCentre + 4 * k);
}

int activeRacers()
{
    return int(std::count_if(s_race.racers.begin(), s_race.racers.end(), [](const Racer& r) { return r.in && !r.out; }));
}

/* The player's place now: those at the end before him, those further on. */
int placeNow()
{
    if (s_race.player < 0)
        return 1;
    const Racer& me = s_race.racers[std::size_t(s_race.player)];
    int place = 1;
    for (const Racer& r : s_race.racers)
    {
        if (!r.in || r.out || &r == &me || r.arrested)
            continue;
        const bool ahead = me.ended >= 0.0f ? r.ended >= 0.0f && r.ended < me.ended
                                            : r.ended >= 0.0f || r.done > me.done;
        place += ahead ? 1 : 0;
    }
    return place;
}

/* NFS_CAREER_DRIVE=1, for tests: the player's car drives itself -- along the
 * road, its speed held to the bends ahead (driveAlone). */
bool drivesItself()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_CAREER_DRIVE");
        return text && *text && SDL_strcmp(text, "0") != 0;
    }();
    return on;
}

/* ---------------------------------------------------------------------------
 * The end
 * ------------------------------------------------------------------------- */

void endRace(float now, float after = tune::kSeeTheEnd)
{
    if (s_race.ended)
        return;
    s_race.ended = true;
    s_race.endAt = now + after;
    Outcome& o = s_race.outcome;
    if (s_race.event->kind != Kind::LastCar || !o.finished)
        o.place = placeNow();
    o.field = int(std::count_if(s_race.racers.begin(), s_race.racers.end(), [](const Racer& r) { return r.in; }));
    o.seconds = now;
    o.nearMisses = int(nitroNearMisses() - s_race.missesFrom);
    o.perfectStart = boostPerfectStarts() != s_race.startsFrom;
    o.clean = o.finished && !s_race.crashed && s_race.event->kind != Kind::Wreck && s_race.event->kind != Kind::Drag
              && s_race.event->kind != Kind::Cop;
    SDL_Log("[CAREER] %s: %s, place %d of %d, %.1f s, near misses %d, clean %d, exposure %.2f, wrecked %d, arrests %d%s%s",
            s_race.event->id.c_str(), o.finished ? "finished" : "not finished", o.place, o.field, double(o.seconds),
            o.nearMisses, int(o.clean), double(o.exposure), o.wrecked, o.arrests, o.arrested ? ", arrested" : "",
            o.timedOut ? ", out of time" : "");
    if (drivesItself())
        for (const Racer& r : s_race.racers)
            if (r.in)
                SDL_Log("[CAREER]   car %d: %.0f m%s, end at %.1f s", int(&r - &s_race.racers[0]), double(r.done), r.out ? " (out)" : "",
                        double(r.ended));
}

/* ---------------------------------------------------------------------------
 * What each event watches
 * ------------------------------------------------------------------------- */

/* The bends of the player's old line: the road's tightest, apart from each other. */
void makeZones(win32::WinApplication* app)
{
    const Event& e = *s_race.event;
    std::vector<std::pair<float, float>> bends;   // how tight, where
    const float look = 14.0f;
    for (float m = 80.0f; m < s_race.total - 80.0f; m += 10.0f)
    {
        float ax, az, bx, bz;
        tangentAt(app, nodeAt(e.start + way() * (m - look)), ax, az);
        tangentAt(app, nodeAt(e.start + way() * (m + look)), bx, bz);
        bends.emplace_back(std::acos(SDL_clamp(ax * bx + az * bz, -1.0f, 1.0f)), m);
    }
    std::sort(bends.rbegin(), bends.rend());
    for (const auto& bend : bends)
    {
        if (int(s_race.zones.size()) >= tune::kLineZones)
            break;
        if (std::none_of(s_race.zones.begin(), s_race.zones.end(),
                         [&](const Zone& z) { return std::fabs(z.middle - bend.second) < tune::kZoneApart; }))
            s_race.zones.push_back({ bend.second });
    }
}

/* Where the old line runs at `m` metres from the start: world x, y, z. */
bool linePoint(float m, float out[3])
{
    const int node = nodeAt(s_race.event->start + way() * m);
    float centre[3], right[2], lateral;
    if (!aiLineAt(node, centre, right, lateral))
        return false;
    out[0] = centre[0] + right[0] * lateral;
    out[1] = centre[1];
    out[2] = centre[2] + right[1] * lateral;
    return true;
}

void watchLine(win32::WinApplication* app, const Racer& me, float now, float dt)
{
    for (const Zone& z : s_race.zones)
    {
        if (std::fabs(me.done - z.middle) > tune::kZoneHalf)
            continue;
        float at[3];
        if (!linePoint(me.done, at))
            return;
        const float dx = value(app, me.car + at_::kCentre) - at[0], dz = value(app, me.car + at_::kCentre + 8) - at[2];
        if (dx * dx + dz * dz < tune::kZoneWide * tune::kZoneWide)
        {
            s_race.outcome.exposure = SDL_min(1.0f, s_race.outcome.exposure + dt / tune::kZoneSeconds * theCareer()->suspicionRate());
            flash("OFF THE RED", kRed, now, 0.3f);
        }
        return;
    }
}

void watchLaps(const Racer& me, float now)
{
    const Event& e = *s_race.event;
    if (e.laps <= 0)
        return;
    const float lapLength = s_race.total / float(e.laps);
    if (me.done < lapLength * float(s_race.lap + 1))
        return;
    ++s_race.lap;
    s_race.lastLap = now - s_race.lapFrom;
    s_race.lapFrom = now;
    Outcome& o = s_race.outcome;
    o.bestLap = o.bestLap <= 0.0f ? s_race.lastLap : SDL_min(o.bestLap, s_race.lastLap);
    if (e.kind != Kind::Band)
        return;
    const bool in = std::fabs(s_race.lastLap - e.band) <= tune::kBandHalf;
    if (in)
        o.exposure = SDL_min(1.0f, o.exposure + tune::kBandShare * theCareer()->suspicionRate());
    char text[48];
    SDL_snprintf(text, sizeof text, "LAP %.1f  %s", double(s_race.lastLap), in ? "RITA KNOWS IT" : "GOOD");
    flash(text, in ? kRed : kGreen, now, 2.5f);
}

void watchClock(const Racer& me, float now)
{
    const Event& e = *s_race.event;
    if (e.kind == Kind::Checkpoint)
    {
        const float part = s_race.total / float(e.gates);
        if (s_race.gate < e.gates && me.done >= part * float(s_race.gate + 1))
        {
            ++s_race.gate;
            if (s_race.gate < e.gates)
            {
                s_race.budget += e.splits[std::size_t(s_race.gate)];
                flash("CHECKPOINT  +" + std::to_string(int(std::lround(e.splits[std::size_t(s_race.gate)]))), kGreen, now, 1.6f);
            }
        }
    }
    if (e.limit > 0.0f && now > s_race.budget && !s_race.ended)
    {
        s_race.outcome.timedOut = true;
        flash("OUT OF TIME", kRed, now, tune::kSeeTheEnd);
        endRace(now);
    }
}

/* At each gate, once every car but one is past it, that one is out. */
void watchLast(win32::WinApplication* app, float now)
{
    const Event& e = *s_race.event;
    if (e.gates <= 0 || s_race.gate >= e.gates)
        return;
    const float line = s_race.total * float(s_race.gate + 1) / float(e.gates);
    Racer* last = nullptr;
    int behind = 0;
    for (Racer& r : s_race.racers)
        if (r.in && !r.out && r.done < line)
        {
            ++behind;
            last = &r;
        }
    if (behind > 1)
        return;
    ++s_race.gate;
    if (behind == 0)              // the last two over it in one step: the one further back
        for (Racer& r : s_race.racers)
            if (r.in && !r.out && (!last || r.done < last->done))
                last = &r;
    if (!last)
        return;
    const int left = activeRacers();
    putOut(app, *last, now);
    if (last == &s_race.racers[std::size_t(s_race.player)])
    {
        s_race.outcome.place = left;
        s_race.outcome.finished = left <= rule::kPodium;   // out third or second still counts as that place
        last->out = false;
        flash("YOU ARE OUT", kRed, now, tune::kSeeTheEnd);
        const int place = left;
        endRace(now);
        s_race.outcome.place = place;
        return;
    }
    flash(left - 1 > 1 ? std::to_string(left - 1) + " LEFT" : "LAST ONE LEFT", kAmber, now, 1.6f);
    if (left - 1 == 1)
    {
        s_race.outcome.finished = true;
        s_race.outcome.place = 1;
        endRace(now);
        s_race.outcome.place = 1;
    }
}

void watchHits(win32::WinApplication* app, const Racer& me, float now)
{
    const float mine[3] = { value(app, me.car + at_::kCentre), value(app, me.car + at_::kCentre + 4),
                            value(app, me.car + at_::kCentre + 8) };
    const float myHit = value(app, me.car + at_::kHit);
    for (Racer& r : s_race.racers)
    {
        if (!r.in || r.out || &r == &me)
            continue;
        const float hit = SDL_max(value(app, r.car + at_::kHit), myHit);
        const x86::reg32 kind = word(app, r.car + at_::kTouch) & 0xefff0000u;
        const float dx = value(app, r.car + at_::kCentre) - mine[0], dy = value(app, r.car + at_::kCentre + 4) - mine[1],
                    dz = value(app, r.car + at_::kCentre + 8) - mine[2];
        if (hit < tune::kHitLeast || now - r.hurtAt < tune::kHitAgain || word(app, r.car + at_::kTouch) == 0
            || dx * dx + dy * dy + dz * dz > tune::kHitReach * tune::kHitReach)
            continue;
        (void)kind;   // pushed into a wall by the player counts as well
        r.hurtAt = now;
        r.health -= hit / tune::kHealth;
        if (r.health > 0.0f)
            continue;
        r.health = 0.0f;
        putOut(app, r, now);
        ++s_race.outcome.wrecked;
        flash("WRECKED  " + std::to_string(s_race.outcome.wrecked) + "/" + std::to_string(s_race.event->wrecks), kGreen, now, 1.8f);
    }
}

/* ---------------------------------------------------------------------------
 * The player's inputs
 * ------------------------------------------------------------------------- */

struct Given
{
    x86::reg32 raw;
    float steer() const { return float(x86::sreg8(raw & 0xff)) / 127.0f; }
    void setSteer(float s) { raw = (raw & ~0xffu) | x86::reg32(x86::reg8(x86::sreg8(std::lround(SDL_clamp(s, -1.0f, 1.0f) * 127.0f)))); }
    void setThrottle(float t) { raw = (raw & ~0xff00u) | x86::reg32(std::lround(SDL_clamp(t, 0.0f, 1.0f) * 255.0f)) << 8; }
    void setBrake(float b) { raw = (raw & ~0xff0000u) | x86::reg32(std::lround(SDL_clamp(b, 0.0f, 1.0f) * 255.0f)) << 16; }
};

/* The lock that takes a car to `lateral` metres right of the middle and along the road. */
float laneLock(win32::WinApplication* app, x86::reg32 car, float lateral)
{
    float tx = 0.0f, tz = 1.0f;
    const float across = acrossOf(app, car, &tx, &tz);
    const float rx = value(app, car + at_::kRight), rz = value(app, car + at_::kRight + 8);
    const float heading = tx * rx + tz * rz;      // the road's way seen from the car: over 0, it goes to the right
    const float vx = value(app, car + at_::kVelocity), vz = value(app, car + at_::kVelocity + 8);
    const float sliding = vx * rx + vz * rz - 0.0f;
    return (lateral - across) * tune::kLaneSteer + heading * tune::kLaneHead - sliding * tune::kLaneDamp;
}

/* Kept in its lane whatever its wheels do: in a drag the player drives the
 * throttle and the gears.  The velocity across the road and the turning rate
 * ([+0xe8], about up: over 0 from z to x) are set, within kLaneGrip and kLaneTurn. */
void keepLane(win32::WinApplication* app, x86::reg32 car, float lateral, float dt)
{
    float tx = 0.0f, tz = 1.0f;
    const float across = acrossOf(app, car, &tx, &tz);
    const float vx = value(app, car + at_::kVelocity), vz = value(app, car + at_::kVelocity + 8);
    // The road's right as acrossOf has it: (tz, -tx).
    const float has = vx * tz - vz * tx, along = SDL_max(0.0f, vx * tx + vz * tz);
    const float most = SDL_min(tune::kLaneFast, along * 0.25f);
    const float want = SDL_clamp((lateral - across) * tune::kLaneEase, -most, most);
    const float by = SDL_clamp(want - has, -tune::kLaneGrip * dt, tune::kLaneGrip * dt);
    app->getMemory<float>(car + at_::kVelocity) = vx + tz * by;
    app->getMemory<float>(car + at_::kVelocity + 8) = vz - tx * by;
    const float fx = value(app, car + at_::kForward), fz = value(app, car + at_::kForward + 8);
    const float lean = along > 1.0f ? SDL_clamp(want / SDL_max(along, 8.0f), -0.15f, 0.15f) : 0.0f;   // it points where it goes
    const float off = std::atan2(tx + tz * lean, tz - tx * lean) - std::atan2(fx, fz);
    const float turn = std::remainder(off, 2.0f * SDL_PI_F);
    app->getMemory<float>(car + at_::kSpin + 4) = SDL_clamp(turn * tune::kLaneAim, -tune::kLaneTurn, tune::kLaneTurn);
}

void pushAlong(win32::WinApplication* app, x86::reg32 car, float metresASecond)
{
    for (x86::reg32 k = 0; k < 3; k += 2)
        app->getMemory<float>(car + at_::kVelocity + 4 * k) += value(app, car + at_::kForward + 4 * k) * metresASecond;
}

void driveDrag(win32::WinApplication* app, Racer& me, Given& given, float now, float dt)
{
    // The lanes: the player asks for the next one with a flick of the steering.
    const float asked = given.steer();
    if (std::fabs(asked) < tune::kLaneKey)
        s_race.laneHeld = false;
    else if (!s_race.laneHeld)
    {
        s_race.laneHeld = true;
        s_race.lane = SDL_clamp(s_race.lane + (asked > 0.0f ? 1 : -1), -(tune::kDragLanes / 2), tune::kDragLanes / 2);
    }
    const float lateral = tune::kDragLane * (float(s_race.lane) + 0.5f);
    if (now > 0.0f)
    {
        given.setSteer(0.0f);
        keepLane(app, me.car, lateral, dt);
    }
    // The shifts.
    const x86::reg32 table = word(app, me.car + at_::kTable);
    const float redline = table > at_::kGuestLow && table < at_::kGuestHigh
                              ? float(x86::sreg32(word(app, table + at_::kRedline))) : 0.0f;
    const float revs = float(x86::sreg32(word(app, me.car + at_::kRevs)));
    const x86::reg8 gear = app->getMemory<x86::reg8>(me.car + at_::kGear);
    if (gear == s_race.gear + 1 && s_race.gear >= at_::kFirstGear && redline > 0.0f && now > 0.0f)
    {
        const float share = s_race.lastRevs / redline;
        SDL_Log("[CAREER] shift to %d at %.2f of the redline, %.1f s", int(gear) - 1, double(share), double(now));
        if (share >= tune::kShiftFrom && share <= tune::kShiftTo)
        {
            ++s_race.outcome.perfectShifts;
            s_race.shiftUntil = now + tune::kShiftSeconds;
            flash("PERFECT SHIFT", kGreen, now);
        }
        else
            flash(share > tune::kShiftTo ? "TOO LATE" : "TOO EARLY", share > tune::kShiftTo ? kRed : kAmber, now, 0.8f);
    }
    if (gear != 0x64)
        s_race.gear = gear;
    s_race.lastRevs = revs;
    if (now < s_race.shiftUntil)
        pushAlong(app, me.car, tune::kShiftPush * dt * (s_race.shiftUntil - now) / tune::kShiftSeconds);
    if (now > 0.0f && now < tune::kMuscleSeconds && isMuscle(s_race.car))
        pushAlong(app, me.car, tune::kMusclePush * dt);
    // The rival in his own lane.
    for (Racer& r : s_race.racers)
        if (r.in && &r != &me && now > 0.0f)
        {
            float tx, tz;
            acrossOf(app, r.car, &tx, &tz);
            keepLane(app, r.car, -tune::kDragLane * 0.5f, dt);
            // Held to his pace, never pushed to it.
            const float share = now / s_race.dragPace, most = s_race.total * std::pow(share, tune::kRivalCurve);
            const float speed = s_race.total * tune::kRivalCurve / s_race.dragPace * std::pow(share, tune::kRivalCurve - 1.0f)
                                + (most - r.done);
            const float vx = value(app, r.car + at_::kVelocity), vz = value(app, r.car + at_::kVelocity + 8);
            const float going = vx * tx + vz * tz;
            if (going > SDL_max(speed, 1.0f))
                for (x86::reg32 k = 0; k < 3; k += 2)
                    app->getMemory<float>(r.car + at_::kVelocity + 4 * k) =
                        value(app, r.car + at_::kVelocity + 4 * k) - (k == 0 ? tx : tz) * (going - SDL_max(speed, 1.0f));
        }
}

void driveAlone(win32::WinApplication* app, const Racer& me, Given& given)
{
    const int node = int(x86::sreg32(word(app, me.car + at_::kNode))), count = int(s_race.at.size());
    if (node < 0 || node >= count)
        return;
    const float vx = value(app, me.car + at_::kVelocity), vz = value(app, me.car + at_::kVelocity + 8);
    const float speed = std::sqrt(vx * vx + vz * vz);
    // Aim at the line a little ahead; the bends within braking set the speed.
    const float here = s_race.at[std::size_t(node)] * way();
    float target[3] = {};
    const int ahead = nodeAt((here + 8.0f + speed * 0.45f) * way());
    float centre[3], right[2], lateral = 0.0f;
    const x86::reg32 nodes = word(app, at_::kNodes);
    if (aiLineAt(ahead, centre, right, lateral))
    {
        target[0] = centre[0] + right[0] * lateral;
        target[2] = centre[2] + right[1] * lateral;
    }
    else
    {
        target[0] = nodePart(app, nodes, ahead, 0);
        target[2] = nodePart(app, nodes, ahead, 2);
    }
    float tx = target[0] - value(app, me.car + at_::kCentre), tz = target[2] - value(app, me.car + at_::kCentre + 8);
    const float length = SDL_max(0.01f, std::sqrt(tx * tx + tz * tz));
    const float side = (tx * value(app, me.car + at_::kRight) + tz * value(app, me.car + at_::kRight + 8)) / length;
    given.setSteer(side * 2.2f);
    float limit = 200.0f;
    // Bends by three points of the line, far enough apart that the nodes' own unevenness counts for little.
    constexpr float kChord = 22.0f, kSide = 9.5f, kBrakes = 7.0f;
    auto point = [&](float m, float (&p)[2]) {
        const int k = nodeAt((here + m) * way());
        float c[3], r[2], l = 0.0f;
        if (aiLineAt(k, c, r, l))
        {
            p[0] = c[0] + r[0] * l;
            p[1] = c[2] + r[1] * l;
            return;
        }
        p[0] = nodePart(app, nodes, k, 0);
        p[1] = nodePart(app, nodes, k, 2);
    };
    for (float m = 0.0f; m < 220.0f; m += 10.0f)
    {
        float a[2], b[2], c[2];
        point(m - kChord, a);
        point(m, b);
        point(m + kChord, c);
        const float ax = b[0] - a[0], az = b[1] - a[1], bx = c[0] - b[0], bz = c[1] - b[1];
        const float turn = std::fabs(std::atan2(ax * bz - az * bx, ax * bx + az * bz));
        if (turn < 0.02f)
            continue;
        const float corner = std::sqrt(kSide * kChord / turn);
        limit = SDL_min(limit, std::sqrt(corner * corner + 2.0f * kBrakes * m));
    }
    given.setThrottle(speed < limit ? 1.0f : 0.0f);
    given.setBrake(speed > limit + 2.0f ? 0.7f : 0.0f);
}

/* ---------------------------------------------------------------------------
 * A race begun
 * ------------------------------------------------------------------------- */

void beginRace(win32::WinApplication* app)
{
    Race& s = s_race;
    ++s.starts;
    s.placed = s.ended = s.left = false;
    s.outcome = Outcome();
    s.endAt = -1.0f;
    s.gate = s.lap = s.lane = 0;
    s.lapFrom = s.lastLap = 0.0f;
    s.zones.clear();
    s.crashed = s.laneHeld = s.copsPlaced = false;
    s.copsAt = 0.0f;
    s.gear = 0;
    s.shiftUntil = s.flashUntil = -1.0f;
    s.missesFrom = nitroNearMisses();
    s.startsFrom = boostPerfectStarts();
    s.started = readRoad(app);
    findRacers(app);
    const Event& e = *s.event;
    s.total = e.laps > 0 ? s.road * float(e.laps) : e.length;
    s.budget = e.kind == Kind::Checkpoint ? e.splits[0] : e.limit;
    if (e.kind == Kind::Line)
        makeZones(app);
    SDL_Log("[CAREER] %s begun (%d): %s, %.0f m from %.0f m%s, %d racers, %d zones", e.id.c_str(), s.starts, e.track.c_str(),
            double(s.total), double(e.start), e.backward ? " backward" : "", activeRacers(), int(s.zones.size()));
}

}  // namespace

bool racing()
{
    return s_armed;
}

int placeOfFolder(win32::WinApplication* app, const std::string& folder)
{
    for (int place = 0; place < int(kCarSlots); ++place)
        if (carFolderOfPlace(app, place) == folder)
            return place;
    return -1;
}

std::string stockCarp(const std::string& folder)
{
    static std::map<std::string, std::string> s_known;
    const auto known = s_known.find(folder);
    if (known != s_known.end())
        return known->second;
    return s_known[folder] = carpOfArchive(readBytes(gameFile("gamedata/carmodel/" + folder + "/car.viv")));
}

const RoadMap& roadMap(const Track& track)
{
    static std::map<std::string, RoadMap> s_maps;
    const auto known = s_maps.find(track.folder);
    if (known != s_maps.end())
        return known->second;
    RoadMap& map = s_maps[track.folder];
    const std::string folder = gameFile("gamedata/tracks/" + track.folder);
    std::string col;
    int count = 0;
    char** files = SDL_GlobDirectory(folder.c_str(), "*.col", SDL_GLOB_CASEINSENSITIVE, &count);
    if (files && count > 0)
        col = folder + "/" + files[0];
    SDL_free(files);
    /* A .col: at 12 the number of blocks, from 16 their places (from 16); a
     * block is its size, its kind and its count of records; kind 15 is the
     * road, 36 bytes a slice, its middle first: x, y, z in 16.16. */
    constexpr std::size_t kHead = 16, kRecord = 36;
    constexpr unsigned char kRoadKind = 15;
    const std::vector<unsigned char> data = readBytes(col);
    auto int32 = [&](std::size_t at) {
        std::int32_t v = 0;
        if (at + 4 <= data.size())
            std::memcpy(&v, &data[at], 4);
        return v;
    };
    const int blocks = SDL_clamp(int32(12), 0, 16);
    for (int k = 0; k < blocks; ++k)
    {
        const std::size_t at = kHead + std::size_t(SDL_max(0, int32(kHead + 4 * std::size_t(k))));
        if (at + 8 > data.size() || data[at + 4] != kRoadKind)
            continue;
        const std::size_t records = std::size_t(data[at + 6]) | std::size_t(data[at + 7]) << 8;
        for (std::size_t i = 0; i < records && at + 8 + (i + 1) * kRecord <= data.size(); ++i)
            map.points.emplace_back(float(int32(at + 8 + i * kRecord)) / at_::kFixed,
                                    float(int32(at + 8 + i * kRecord + 8)) / at_::kFixed);
    }
    float run = 0.0f;
    for (std::size_t i = 0; i < map.points.size(); ++i)
    {
        map.at.push_back(run);
        const auto& a = map.points[i];
        const auto& b = map.points[(i + 1) % map.points.size()];
        run += std::hypot(a.first - b.first, a.second - b.second);
    }
    map.length = run;
    if (map.points.empty())
        SDL_Log("[CAREER] no road read for %s (%s)", track.name.c_str(), col.c_str());
    return map;
}

bool prepareRace(fe::Guest& guest, const Event& event)
{
    Career* career = theCareer();
    if (!career || s_armed)
        return false;
    win32::WinApplication* app = guest.app();
    const std::string folder = event.kind == Kind::Cop ? "vcop" : career->save.current;
    const int place = placeOfFolder(app, folder);
    if (place < 0)
    {
        SDL_Log("[CAREER] %s: the car %s is not installed", event.id.c_str(), folder.c_str());
        return false;
    }
    Race fresh;
    fresh.event = &event;
    fresh.car = folder;
    if (const auto it = career->save.cars.find(folder); it != career->save.cars.end())
        fresh.tuning = it->second.tuning;
    for (x86::reg32 at : at_::kSet)
        fresh.kept.push_back(guest.dword(at));
    fresh.keptHour = timeOfDayHour();
    fresh.keptDifficulty = aiDifficulty(app);
    fresh.keptOwnDifficulty = aiDifficultySet();
    fresh.keptTrack = tracks::importedChosen() ? tracks::chosenName() : "";

    // The track, one of the game's or an added one.
    const Track* track = career->data().track(event.track);
    static const char* const kGame[] = { "Hometown", "Redrock Ridge", "Atlantica", "Rocky Pass", "Country Woods",
                                         "Lost Canyons", "Aquatica", "The Summit", "Empire City" };
    int number = -1;
    for (int k = 0; k < int(std::size(kGame)); ++k)
        if (event.track == kGame[k])
            number = k;
    if (number >= 0)
        tracks::chooseGameTrack(app, x86::reg32(number));
    else if (!track || tracks::chooseImportedByName(app, track->folder.c_str()) < 0)
    {
        SDL_Log("[CAREER] %s: the track %s is not installed", event.id.c_str(), event.track.c_str());
        return false;
    }

    // The tuned car's file.
    if (!fresh.tuning.stock())
    {
        const std::vector<unsigned char> viv = readBytes(gameFile("gamedata/carmodel/" + folder + "/car.viv"));
        const std::vector<unsigned char> tuned = tunedArchive(viv, fresh.tuning);
        const std::string file = careerFolder() + "car.viv";
        if (!tuned.empty() && SDL_SaveFile(file.c_str(), tuned.data(), tuned.size()))
            fresh.tunedFile = file;
        else
            SDL_Log("[CAREER] the tuned %s could not be written: %s", folder.c_str(), SDL_GetError());
    }

    const bool pursuit = event.kind == Kind::Pursuit || event.kind == Kind::Cop || event.kind == Kind::Escape;
    guest.setDword(at_::kPlayersKind, 0);
    guest.setDword(at_::kRaceType, pursuit ? at_::kHotPursuit : at_::kSingle);
    guest.setDword(at_::kPlayerCar, x86::reg32(place));
    // The racers to be arrested go on until the time is up; the game's own end of a race would cut it short.
    constexpr int kCopLaps = 50, kPointLaps = 2;
    guest.setDword(at_::kLaps, x86::reg32(event.kind == Kind::Cop ? kCopLaps : event.laps > 0 ? event.laps : kPointLaps));
    guest.setDword(at_::kBackward, event.backward);
    guest.setDword(at_::kMirror, event.mirror);
    guest.setDword(at_::kWeather, event.wet);
    setTimeOfDayHour(event.hour, false);
    guest.setDword(at_::kNight, isNightHour(event.hour) ? 1 : 0);
    guest.setDword(at_::kOpponentNumber, event.opponents == 0 ? 0 : event.opponents == 1 ? 1 : 2);
    int row = 0;
    for (int k = 0; k < kSubclasses; ++k)
        if (event.rivals == subclassName(k))
            row = k;
    guest.setDword(at_::kOpponentClass, event.opponents == 0 ? 0 : subclassesKnown() ? x86::reg32(4 + row) : x86::reg32(subclassGroup(row)));
    guest.setDword(at_::kTraffic, event.traffic ? 0 : 1);
    guest.setDword(at_::kSkill, event.skill < 0.5f ? 1 : 0);
    setAiDifficulty(event.skill, false);
    if (event.kind == Kind::Drag)
    {
        guest.setDword(at_::kTransmission, drivesItself() ? 1 : 0);
        // The time falls with about the cube root of the power, over a distance from standing.
        const Car* mine = career->data().car(folder);
        fresh.dragPace = SDL_max(mine->drag, 5.0f) / std::cbrt(1.0f + kTorqueGain[std::size_t(fresh.tuning.level[0])])
                         * (tune::kRivalMargin - tune::kRivalSkill * event.skill);
        SDL_Log("[CAREER] the rival's pace: %.1f s", double(fresh.dragPace));
    }
    s_race = std::move(fresh);
    s_armed = true;
    SDL_Log("[CAREER] into %s with %s%s", event.id.c_str(), folder.c_str(), s_race.tunedFile.empty() ? "" : ", tuned");
    return true;
}

bool raceDone(fe::Guest& guest, const Event*& event, Outcome& outcome)
{
    if (!s_armed)
        return false;
    s_armed = false;
    event = s_race.event;
    outcome = s_race.outcome;
    if (!s_race.ended)
        outcome = Outcome();   // left before its end
    if (!s_race.keptTrack.empty())
        tracks::chooseImportedByName(guest.app(), s_race.keptTrack.c_str());
    else
        for (std::size_t k = 0; k < std::size(at_::kSet); ++k)
            if (at_::kSet[k] == at_::kTrack)
                tracks::chooseGameTrack(guest.app(), s_race.kept[k]);
    for (std::size_t k = 0; k < std::size(at_::kSet); ++k)
        guest.setDword(at_::kSet[k], s_race.kept[k]);
    setTimeOfDayHour(s_race.keptHour, false);
    if (s_race.keptOwnDifficulty)
        setAiDifficulty(s_race.keptDifficulty, false);
    else
        forgetAiDifficulty();
    if (!s_race.tunedFile.empty())
        SDL_RemovePath(s_race.tunedFile.c_str());
    s_race.started = false;
    return true;
}

}  // namespace career

using namespace career;

void careerRaceStep(win32::WinApplication* app, x86::CPU& cpu)
{
    if (!s_armed || !s_race.event || word(app, at_::kGameReplay) > 1)
        return;
    Race& s = s_race;
    const x86::sreg32 clock = x86::sreg32(word(app, at_::kClock));
    const bool fresh = s.clock < 0 || clock < s.clock;
    const int ticks = fresh ? 0 : SDL_min(int(clock - s.clock), 8);
    s.clock = clock;
    if (fresh)
        beginRace(app);
    if (!s.started || s.player < 0)
        return;
    const Event& e = *s.event;
    Racer& me = s.racers[std::size_t(s.player)];
    if (!s.placed)
    {
        s.placed = true;
        if (twoEnds() && !placeGrid(app, cpu))
            return;
        for (Racer& r : s.racers)
            if (r.in)
            {
                r.lastAlong = alongOf(app, r.car);
                r.done = wrapped(r.lastAlong - e.start) * way();
                for (x86::reg32 k = 0; k < 3; ++k)
                    r.hold[k] = value(app, r.car + at_::kCentre + 4 * k);
            }
    }
    const float now = seconds(app), dt = float(ticks) / at_::kTicks;

    if (!runPolice(app, cpu, now))
        return;
    if (now < 0.0f && twoEnds())
        for (const Racer& r : s.racers)
            if (r.in)
                holdAtStart(app, r);

    if (drivesItself() || e.kind == Kind::Line)
        aiLineReady(app, me.car);         // before an opponent has driven, or with none
    // Each racer's way along the road.
    for (Racer& r : s.racers)
    {
        if (!r.in)
            continue;
        const float along = alongOf(app, r.car);
        if (along >= 0.0f)
        {
            const float step = wrapped(along - r.lastAlong) * way();
            if (std::fabs(step) < tune::kJump)
                r.done += step;
            else if (ticks > 0)
                r.done = r.done + step;   // put back on the road elsewhere: still where it is
            r.lastAlong = along;
        }
        // The game's own count of how far it has come stands still over parts of a race from a point, and it
        // then puts the car back on the road every six seconds, at full speed: this one's is told instead.
        if (r.done > r.toldAt + tune::kMoving || r.done < r.toldAt - tune::kJump)
        {
            r.toldAt = r.done;
            app->getMemory<x86::reg32>(r.car + at_::kProgressAt) = word(app, at_::kClock);
        }
        // The first stop is the arrest. Not left to the ticket, written seconds later: a car put back on the
        // road in between never got it, and its state ([+0x2c4], 4) is taken back at once.
        if (!r.arrested && now > 0.0f && word(app, at_::kRaceType) == at_::kHotPursuit && e.kind != Kind::Cop
            && isCaught(app, r))
            r.arrested = true;
        // On police duty each racer stopped counts: the game's own arrest takes a ticket more than the laps.
        if (const int tickets = int(word(app, r.car + at_::kTickets)); e.kind == Kind::Cop && &r != &me && now > 0.0f && tickets > r.tickets)
        {
            s.outcome.arrests += tickets - r.tickets;
            r.tickets = tickets;
            flash("ARRESTED  " + std::to_string(s.outcome.arrests) + "/" + std::to_string(e.arrests), kGreen, now, 1.8f);
        }
        if (r.ended < 0.0f && !r.out && now > 0.0f && r.done >= s.total)
            r.ended = now;
        if (r.out)
        {
            if (!r.lifted && now - r.outAt > tune::kOutSeen)
            {
                r.lifted = true;          // no wreck left on the road for the next lap
                r.hold[1] += tune::kOutLift;
            }
            holdStill(app, r);
        }
    }

    Given given{ word(app, at_::kGivenInputs + 4 * word(app, at_::kThisPlayer)) };
    if (drivesItself() && now <= 0.0f)
        given.setThrottle(0.0f);          // no wheelspin at the go
    if (now > 0.0f && !s.ended)
    {
        if (drivesItself() && e.kind != Kind::Drag)
        {
            driveAlone(app, me, given);
            // Stuck somewhere: put back on the road, as the player's own reset.
            static float s_slow = 0.0f;
            const float vx = value(app, me.car + at_::kVelocity), vz = value(app, me.car + at_::kVelocity + 8);
            s_slow = vx * vx + vz * vz < 4.0f ? s_slow + dt : 0.0f;
            if (s_slow > 4.0f && !me.arrested)
            {
                s_slow = 0.0f;
                backupPutOnRoad(app, cpu, me.car, x86::sreg32(word(app, me.car + at_::kNode)));
            }
        }
        const x86::reg32 touch = word(app, me.car + at_::kTouch);
        if (touch != 0 && value(app, me.car + at_::kHit) > tune::kHitLeast)
            s.crashed = true;
        watchLaps(me, now);
        if (e.kind == Kind::Line)
            watchLine(app, me, now, dt);
        if (e.kind == Kind::LastCar)
            watchLast(app, now);
        if (e.kind == Kind::Wreck)
            watchHits(app, me, now);
        if (!s.ended)
            watchClock(me, now);
        if ((e.kind == Kind::Line || e.kind == Kind::Band) && s.outcome.exposure >= 1.0f && !s.ended)
        {
            flash("THEY KNOW YOU", kRed, now, tune::kSeeTheEnd);
            endRace(now);
        }
        if (me.arrested && !s.ended)
        {
            s.outcome.arrested = true;
            flash("BUSTED", kRed, now, tune::kSeeTheEnd);
            endRace(now, tune::kArrestSeen);
        }
        if (e.kind == Kind::Cop && s.outcome.arrests >= e.arrests && !s.ended)
        {
            s.outcome.finished = true;
            flash("NIGHT SHIFT OVER", kGreen, now, tune::kSeeTheEnd);
            endRace(now);
        }
        if (me.ended >= 0.0f && !s.ended && e.kind != Kind::LastCar && e.kind != Kind::Cop)
        {
            s.outcome.finished = true;
            const int place = placeNow();
            static const char* const kPlaces[] = { "1ST", "2ND", "3RD", "4TH", "5TH", "6TH", "7TH", "8TH" };
            flash(activeRacers() > 1 ? std::string("FINISH  ") + kPlaces[SDL_clamp(place, 1, 8) - 1] : "FINISH",
                  place == 1 ? kGreen : kAmber, now, tune::kSeeTheEnd);
            endRace(now);
        }
    }
    if (e.kind == Kind::Drag && !s.ended)
    {
        if (drivesItself() && now > 0.0f)
            given.setThrottle(1.0f);
        driveDrag(app, me, given, now, dt);
    }
    if (s.ended && (e.kind == Kind::Drag || twoEnds() || drivesItself()) && !s.outcome.arrested)
    {
        // Over the line: the car slows by itself, kept along the road.
        given.setSteer(laneLock(app, me.car, SDL_clamp(acrossOf(app, me.car), -3.0f, 3.0f)));
        given.setThrottle(0.0f);
        given.setBrake(0.55f);
    }
    app->getMemory<x86::reg32>(at_::kGivenInputs + 4 * word(app, at_::kThisPlayer)) = given.raw;

    if (s.ended && !s.left && now >= s.endAt)
    {
        // Left as the race's own end leaves it, to the results.
        s.left = true;
        cpu.eax = 1;
        if (!guest::call(app, cpu, at_::kMarkEnded))
            return;
        app->getMemory<x86::reg32>(at_::kAgain) = 0;
        app->getMemory<x86::reg32>(at_::kLeaveTo) = 0;
        app->getMemory<x86::reg32>(at_::kLeave) = 1;
    }
}

bool careerGrid(win32::WinApplication* app)
{
    if (!s_armed)
        return false;
    const Event& e = *s_race.event;
    const bool pursuit = word(app, at_::kRaceType) == at_::kHotPursuit;
    if (e.kind != Kind::Cop)
    {
        app->getMemory<x86::reg32>(at_::kOpponentCount) = x86::reg32(e.opponents);
        app->getMemory<x86::reg32>(at_::kCopCount) = x86::reg32(pursuit ? e.police : 0);
        // The recording heard: some of Boyd's officers stay at home.
        if (e.kind == Kind::Escape && theCareer() && theCareer()->flag("sent"))
            app->getMemory<x86::reg32>(at_::kCopCount) = x86::reg32((e.police + 1) / 2);
    }
    const int cars = int(word(app, at_::kPlayersRacing) + word(app, at_::kOpponentCount) + word(app, at_::kCopCount));
    constexpr int kSome = 3;
    app->getMemory<x86::reg32>(at_::kTrafficCount) =
        x86::reg32(e.traffic || pursuit ? SDL_clamp(at_::kMostCars - cars, 0, kSome) : 0);
    if (pursuit)
        app->getMemory<x86::reg32>(at_::kTicketsAllowed) = 1;   // the first stop is the arrest
    s_race.rivals.clear();
    s_race.cops = 0;
    SDL_Log("[CAREER] the grid: %u opponents, %u cops, %u of traffic", unsigned(word(app, at_::kOpponentCount)),
            unsigned(word(app, at_::kCopCount)), unsigned(word(app, at_::kTrafficCount)));
    return true;
}

x86::reg32 careerCopModel(int number)
{
    constexpr x86::reg32 kPursuitDiablo = 0x1f9, kPursuitCorvette = 0x1f8;   // native_ai.cpp, copModel
    if (!s_armed || s_race.event->kind != Kind::Escape)
        return 0;
    return number == 0 || number % 2 == 0 ? kPursuitDiablo : kPursuitCorvette;
}

int careerOpponent(win32::WinApplication* app)
{
    if (!s_armed)
        return -1;
    const Event& e = *s_race.event;
    const Career* career = theCareer();
    if (!e.rival.empty())
        return placeOfFolder(app, e.rival);
    // A car of the class not drawn yet, never the player's own model: its file may be the tuned one.
    std::vector<int> all, unused;
    for (const Car& car : career->data().cars)
    {
        if (car.use != "shop" || car.sub != e.rivals || car.folder == s_race.car)
            continue;
        const int place = placeOfFolder(app, car.folder);
        if (place < 0)
            continue;
        all.push_back(place);
        if (std::find(s_race.rivals.begin(), s_race.rivals.end(), place) == s_race.rivals.end())
            unused.push_back(place);
    }
    // In a drag, one that starts about as hard as the player's: over 400 m there is no driving round it.
    if (const Car* mine = career->data().car(s_race.car); mine && e.kind == Kind::Drag && all.size() > 3)
    {
        auto far = [&](int place) {
            const Car* car = career->data().car(carFolderOfPlace(app, place));
            return car ? std::fabs(car->stat[0] - tunedStat(*mine, s_race.tuning, 0)) : 9.0f;
        };
        std::sort(all.begin(), all.end(), [&](int a, int b) { return far(a) < far(b); });
        all.resize(3);
        unused.clear();
    }
    const std::vector<int>& from = unused.empty() ? all : unused;
    if (from.empty())
        return -1;
    const int place = from[std::size_t(SDL_rand(int(from.size())))];
    s_race.rivals.push_back(place);
    return place;
}

const char* careerArchetype()
{
    return s_armed && !s_race.event->archetype.empty() ? s_race.event->archetype.c_str() : nullptr;
}

std::string careerFile(const std::string& path, bool writing)
{
    if (!s_armed)
        return std::string();
    const std::string name = lowered(path);
    if (!writing && !s_race.tunedFile.empty() && endsWith(name, "/carmodel/" + s_race.car + "/car.viv"))
        return s_race.tunedFile;
    // The race's settings are the event's until the menus are back: they never reach the player's own file.
    if (writing && endsWith(name, "fedata/config/config.dat"))
        return careerFolder() + "config.dat";
    // Laps in a tuned car, or over half a track, are not the game's records.
    if (endsWith(name, "fedata/stats/records.dat"))
    {
        const std::string own = careerFolder() + "records.dat";
        if (!SDL_GetPathInfo(own.c_str(), nullptr))
            SDL_CopyFile(path.c_str(), own.c_str());
        return SDL_GetPathInfo(own.c_str(), nullptr) ? own : std::string();
    }
    return std::string();
}

float careerHealth(x86::reg32 car)
{
    if (!s_armed || !s_race.started || s_race.event->kind != Kind::Wreck)
        return -1.0f;
    for (const Racer& r : s_race.racers)
        if (r.in && r.car == car && &r != &s_race.racers[std::size_t(SDL_max(0, s_race.player))])
            return r.health;
    return -1.0f;
}

bool careerHeld(x86::reg32 car)
{
    if (!s_armed || !s_race.started)
        return false;
    return std::any_of(s_race.racers.begin(), s_race.racers.end(),
                       [&](const Racer& r) { return r.in && r.out && r.car == car; });
}

const std::vector<CareerMark>& careerMarks(win32::WinApplication* app)
{
    static std::vector<CareerMark> s_marks;
    s_marks.clear();
    if (!s_armed || !s_race.started || s_race.player < 0 || !raceIsRunning())
        return s_marks;
    const Event& e = *s_race.event;
    const Racer& me = s_race.racers[std::size_t(s_race.player)];
    const x86::reg32 nodes = word(app, at_::kNodes);
    // A line of light across the road at a gate, and at the end.
    auto gate = [&](float metres, const float* colour) {
        if (metres < me.done - 10.0f || metres > me.done + tune::kMarksReach)
            return;
        const int node = nodeAt(e.start + way() * metres);
        float tx, tz;
        tangentAt(app, node, tx, tz);
        for (float side = -tune::kGateHalf; side <= tune::kGateHalf; side += 1.5f)
            s_marks.push_back({ { nodePart(app, nodes, node, 0) + tz * side, nodePart(app, nodes, node, 1) + 0.1f,
                                  nodePart(app, nodes, node, 2) - tx * side },
                                1.5f, { colour[0], colour[1], colour[2] }, 0.9f });
    };
    if (e.gates > 0)
        for (int k = s_race.gate; k < e.gates - 1; ++k)
            gate(s_race.total * float(k + 1) / float(e.gates), kAmber);
    if (twoEnds())
        gate(s_race.total, kGreen);
    for (const Zone& z : s_race.zones)
        for (float m = -tune::kZoneHalf; m <= tune::kZoneHalf; m += tune::kMarkStep * 0.5f)
        {
            const float metres = z.middle + m;
            CareerMark mark{ {}, tune::kZoneWide, { kRed[0], kRed[1], kRed[2] }, 0.85f };
            if (metres > me.done - 12.0f && metres < me.done + tune::kMarksReach && linePoint(metres, mark.at))
            {
                mark.at[1] += 0.1f;
                s_marks.push_back(mark);
            }
        }
    return s_marks;
}

/* ---------------------------------------------------------------------------
 * The HUD
 * ------------------------------------------------------------------------- */

namespace
{

namespace hud
{
constexpr float kTop = 88.0f;                     // from the picture's top, HUD units: under the mirror and the cops' lamps
constexpr float kTitleCap = 10.0f, kLineCap = 7.5f, kFlashCap = 22.0f;
constexpr float kFlashY = 150.0f;
constexpr float kBarW = 150.0f, kBarH = 6.0f;
constexpr float kWhite[3] = { 1.0f, 1.0f, 1.0f }, kBlue[3] = { 0.55f, 0.72f, 1.0f };
// The drag's rev counter: an arc down the left, as big as the picture is high.
constexpr float kArcX = 300.0f, kArcY = 240.0f, kArcR = 205.0f, kArcWide = 15.0f;
constexpr float kArcFrom = 2.30f, kArcTo = 4.05f; // radians, clockwise from the right: down low to up high
constexpr float kNeedle = 62.0f;
constexpr int kArcSteps = 60;
constexpr float kRevStep = 1000.0f;
// The EMP shield, right of where the EMP that hit the player counts down.
constexpr float kShieldGap = 10.0f, kShieldSize = 46.0f, kShieldBottom = 14.0f;
constexpr float kShieldBarH = 4.0f, kShieldPeriod = 0.6f;   // s: PRESS E's pulse
constexpr float kShieldBlue[3] = { 0.24f, 0.91f, 1.0f };
}  // namespace hud

struct HudArt
{
    std::shared_ptr<OverlayArt> pictures;
    HudFont font;
};

const HudArt* hudArt()
{
    static std::unique_ptr<HudArt> s_art;
    static bool s_tried = false;
    if (!s_tried)
    {
        s_tried = true;
        auto made = std::make_unique<HudArt>();
        made->pictures = std::make_shared<OverlayArt>();
        if (readVelocityFont(*made->pictures, made->font) || readHudFont(*made->pictures, made->font))
        {
            readShieldIcon(*made->pictures);
            s_art = std::move(made);
        }
    }
    return s_art.get();
}

float pictureWidth()
{
    int x = 0, y = 0, w = 0, h = 0, pw = 0, ph = 0;
    if (win32::glide2x::screenRect(x, y, w, h, pw, ph) && h > 0 && w > 0)
        return kOverlayUnits * float(w) / float(h);
    return kOverlayUnits * 4.0f / 3.0f;
}

void centred(Overlay& o, const HudArt& a, float x, float top, float cap, const std::string& text, const float* colour,
             float alpha)
{
    const float scale = cap / a.font.capTexels;
    const float left = x - hudTextAdvance(a.font, text.c_str()) * scale * 0.5f, y = top - a.font.capTop * scale;
    const float dark[3] = { 0.0f, 0.0f, 0.0f };
    addHudText(o.quads, *a.pictures, a.font, left + 1.0f, y + 1.0f, scale, text.c_str(), dark, alpha * 0.7f);
    addHudText(o.quads, *a.pictures, a.font, left, y, scale, text.c_str(), colour, alpha);
}

void flat(Overlay& o, float x0, float y0, float x1, float y1, const float* c, float alpha)
{
    o.quads.push_back({ x0, y0, x1, y1, 0, 0, 0, 0, c[0], c[1], c[2], alpha, OverlayQuad::Flat });
}

void triangle(Overlay& o, const float (&p)[3][2], const float* c, float alpha)
{
    for (const auto& corner : p)
        o.vertices.push_back({ corner[0], corner[1], 0.0f, 0.0f, c[0], c[1], c[2], alpha, OverlayQuad::Flat });
}

void strip(Overlay& o, float a0, float a1, float r0, float r1, const float* c, float alpha)
{
    auto at = [](float angle, float r, float (&p)[2]) {
        p[0] = hud::kArcX + std::cos(angle) * r;
        p[1] = hud::kArcY + std::sin(angle) * r;
    };
    float p[4][2];
    at(a0, r0, p[0]);
    at(a0, r1, p[1]);
    at(a1, r1, p[2]);
    at(a1, r0, p[3]);
    triangle(o, { { p[0][0], p[0][1] }, { p[1][0], p[1][1] }, { p[2][0], p[2][1] } }, c, alpha);
    triangle(o, { { p[0][0], p[0][1] }, { p[2][0], p[2][1] }, { p[3][0], p[3][1] } }, c, alpha);
}

void drawRevs(win32::WinApplication* app, Overlay& o, const HudArt& a, const Racer& me)
{
    const x86::reg32 table = word(app, me.car + at_::kTable);
    if (table <= at_::kGuestLow || table >= at_::kGuestHigh)
        return;
    const float redline = float(x86::sreg32(word(app, table + at_::kRedline)));
    if (redline < 1000.0f)
        return;
    const float revs = float(x86::sreg32(word(app, me.car + at_::kRevs)));
    const float most = std::ceil(redline * 1.08f / hud::kRevStep) * hud::kRevStep;
    auto angle = [&](float rpm) { return hud::kArcFrom + (hud::kArcTo - hud::kArcFrom) * SDL_clamp(rpm / most, 0.0f, 1.0f); };
    const float grey[3] = { 0.75f, 0.78f, 0.82f }, black[3] = { 0.02f, 0.02f, 0.04f };
    for (int k = 0; k < hud::kArcSteps; ++k)
    {
        const float r0 = most * float(k) / hud::kArcSteps, r1 = most * float(k + 1) / hud::kArcSteps;
        const float mid = (r0 + r1) * 0.5f / redline;
        const float* c = mid > tune::kShiftTo ? kRed : mid >= tune::kShiftFrom ? kGreen : grey;
        strip(o, angle(r0), angle(r1), hud::kArcR - hud::kArcWide - 26.0f, hud::kArcR - hud::kArcWide, black, 0.45f);
        strip(o, angle(r0), angle(r1), hud::kArcR - hud::kArcWide, hud::kArcR, c, 0.55f);
    }
    for (float rpm = 0.0f; rpm <= most + 1.0f; rpm += hud::kRevStep)
    {
        const float at = angle(rpm), r = hud::kArcR - hud::kArcWide - 13.0f;
        centred(o, a, hud::kArcX + std::cos(at) * r, hud::kArcY + std::sin(at) * r - 4.0f, 9.0f,
                std::to_string(int(rpm / hud::kRevStep)), hud::kWhite, 0.95f);
    }
    // The needle: blue in neutral where the start is perfect, green to shift, red past it.
    const float share = revs / redline;
    const x86::reg8 gear = app->getMemory<x86::reg8>(me.car + at_::kGear);
    const float* c = share > tune::kShiftTo ? kRed : share >= tune::kShiftFrom ? (seconds(app) < 0.0f ? hud::kBlue : kGreen) : hud::kWhite;
    const float at = angle(revs);
    strip(o, at - 0.008f, at + 0.008f, hud::kArcR - hud::kNeedle, hud::kArcR + 4.0f, c, 1.0f);
    const std::string name = gear == 0x64 || gear == 1 ? "N" : gear == 0 ? "R" : std::to_string(int(gear) - 1);
    centred(o, a, hud::kArcX - 60.0f, 60.0f, 30.0f, name, c, 1.0f);
}

/* The EMP shield: its icon, how many are left and the key; its time as a bar
 * while one is up, PRESS E under an EMP. */
void drawShield(Overlay& o, const HudArt& a, float now)
{
    const float left = empShieldLeft();
    const int count = careerShields();
    if ((count <= 0 && left <= 0.0f) || a.pictures->iconW <= 0)
        return;
    const float bottom = nitroGaugeBottom() > 0.0f ? nitroGaugeBottom() : kOverlayUnits - hud::kShieldBottom;
    const float x0 = empGaugeRight() + hud::kShieldGap, x1 = x0 + hud::kShieldSize, middle = 0.5f * (x0 + x1);
    const float foot = bottom - hud::kShieldBarH - 3.0f, top = foot - hud::kShieldSize;
    const bool hit = left <= 0.0f && empPlayerHitLeft() > 0.0f;
    const float wave = 0.5f - 0.5f * std::cos(now * 2.0f * SDL_PI_F / hud::kShieldPeriod);
    o.quads.push_back({ x0, top, x1, foot, 0, 0, 1, 1, 1, 1, 1, left > 0.0f ? 1.0f : 0.9f, OverlayQuad::Icon });
    const x86::reg32 code = empShieldKey();
    const char letter = char(code >> 24);
    const std::string key = letter > ' ' && letter < 127 ? std::string(1, char(SDL_toupper(letter))) : "";
    char text[32];
    if (left > 0.0f)
    {
        const float black[3] = { 0.0f, 0.0f, 0.0f };
        flat(o, x0, bottom - hud::kShieldBarH, x1, bottom, black, 0.55f);
        flat(o, x0, bottom - hud::kShieldBarH, x0 + hud::kShieldSize * SDL_clamp(left / empShieldLength(), 0.0f, 1.0f), bottom,
             hud::kShieldBlue, 0.95f);
        SDL_snprintf(text, sizeof text, "SHIELD %d", int(std::ceil(left)));
        centred(o, a, middle, top - 12.0f, 8.0f, text, hud::kShieldBlue, 1.0f);
    }
    else if (hit)
        centred(o, a, middle, top - 12.0f, 8.0f, key.empty() ? "USE SHIELD" : "PRESS " + key, kRed, 0.5f + 0.5f * wave);
    else if (!key.empty())
        centred(o, a, middle, top - 12.0f, 8.0f, key, hud::kWhite, 0.8f);
    if (count > 0)
    {
        SDL_snprintf(text, sizeof text, "x%d", count);
        centred(o, a, x1 + 8.0f, foot - 11.0f, 8.0f, text, hud::kWhite, 0.95f);
    }
}

std::string clockText(float s)
{
    s = SDL_max(0.0f, s);
    char text[16];
    SDL_snprintf(text, sizeof text, "%d:%04.1f", int(s) / 60, double(s - float(int(s) / 60 * 60)));
    return text;
}

}  // namespace

bool careerNitro()
{
    if (!s_armed || s_race.event->kind == Kind::Cop || !theCareer())
        return true;   // not the career's, or the police's car
    const auto it = theCareer()->save.cars.find(theCareer()->save.current);
    return it != theCareer()->save.cars.end() && it->second.nitro;
}

int careerShields()
{
    if (!s_armed || !s_race.started || s_race.ended || s_race.player < 0 || s_race.event->kind == Kind::Cop
        || s_race.event->police <= 0 || !theCareer())
        return 0;
    const auto it = theCareer()->save.cars.find(theCareer()->save.current);
    return it == theCareer()->save.cars.end() ? 0 : it->second.shields;
}

bool careerUseShield()
{
    if (careerShields() <= 0 || !theCareer()->useShield())
        return false;
    keepSave();   // used is used, whatever becomes of the race
    return true;
}

void careerHudTick(win32::WinApplication* app)
{
    if (!s_armed || !s_race.started || s_race.player < 0 || !raceIsRunning())
        return;
    // Not over a pause: the race's clock stands.
    static x86::sreg32 s_clock = -1;
    static Uint64 s_moved = 0;
    const x86::sreg32 clock = x86::sreg32(word(app, at_::kClock));
    if (clock != s_clock)
        s_moved = SDL_GetTicksNS();
    s_clock = clock;
    if (SDL_GetTicksNS() - s_moved > 150 * SDL_NS_PER_MS)
        return;
    const HudArt* a = hudArt();
    if (!a)
        return;
    const Event& e = *s_race.event;
    const Racer& me = s_race.racers[std::size_t(s_race.player)];
    const float now = seconds(app), middle = pictureWidth() * 0.5f;
    auto overlay = std::make_shared<Overlay>();
    overlay->art = a->pictures;
    Overlay& o = *overlay;
    std::string line;
    const float* colour = hud::kWhite;
    float bar = -1.0f;
    const float left = SDL_max(0.0f, s_race.total - me.done);
    char text[96];
    switch (e.kind)
    {
    case Kind::Checkpoint:
    case Kind::Escape:
    case Kind::Cop:
    {
        const float time = now > 0.0f ? s_race.budget - now : s_race.budget;
        colour = time < 10.0f ? kRed : hud::kWhite;
        if (e.kind == Kind::Cop)
            SDL_snprintf(text, sizeof text, "%s   ARRESTS %d/%d", clockText(time).c_str(), s_race.outcome.arrests, e.arrests);
        else
            SDL_snprintf(text, sizeof text, "%s   %d M", clockText(time).c_str(), int(left));
        line = text;
        break;
    }
    case Kind::LastCar:
        SDL_snprintf(text, sizeof text, "%d LEFT   GATE %d M", activeRacers(),
                     int(SDL_max(0.0f, s_race.total * float(s_race.gate + 1) / float(SDL_max(1, e.gates)) - me.done)));
        line = text;
        break;
    case Kind::Line:
        SDL_snprintf(text, sizeof text, "%d M   KEEP OFF THE RED LINE", int(left));
        line = text;
        bar = s_race.outcome.exposure;
        break;
    case Kind::Band:
    {
        const float lap = now > 0.0f ? now - s_race.lapFrom : 0.0f;
        colour = std::fabs(lap - e.band) <= tune::kBandHalf ? kRed : hud::kWhite;
        SDL_snprintf(text, sizeof text, "LAP %s   NOT %s TO %s", clockText(lap).c_str(),
                     clockText(e.band - tune::kBandHalf).c_str(), clockText(e.band + tune::kBandHalf).c_str());
        line = text;
        bar = s_race.outcome.exposure;
        break;
    }
    case Kind::Wreck:
        SDL_snprintf(text, sizeof text, "WRECKED %d/%d", s_race.outcome.wrecked, e.wrecks);
        line = text;
        colour = s_race.outcome.wrecked >= e.wrecks ? kGreen : hud::kWhite;
        break;
    default:
        if (twoEnds())
        {
            SDL_snprintf(text, sizeof text, "%d M", int(left));
            line = text;
        }
        break;
    }
    if (!line.empty())
        centred(o, *a, middle, hud::kTop, hud::kTitleCap, line, colour, 0.95f);
    if (bar >= 0.0f)
    {
        const float y = hud::kTop + hud::kTitleCap + 7.0f, x = middle - hud::kBarW * 0.5f;
        const float black[3] = { 0.0f, 0.0f, 0.0f };
        flat(o, x - 1.0f, y - 1.0f, x + hud::kBarW + 1.0f, y + hud::kBarH + 1.0f, black, 0.55f);
        flat(o, x, y, x + hud::kBarW * bar, y + hud::kBarH, kRed, 0.95f);
        centred(o, *a, middle, y + hud::kBarH + 4.0f, hud::kLineCap, "SUSPICION", hud::kWhite, 0.8f);
    }
    if (e.kind == Kind::Drag)
        drawRevs(app, o, *a, me);
    drawShield(o, *a, now);
    static unsigned s_stops = 0;
    if (empShieldStops() > s_stops)
        flash("EMP BLOCKED", hud::kShieldBlue, now, 1.5f);
    s_stops = empShieldStops();
    if (now < s_race.flashUntil)
        centred(o, *a, middle, hud::kFlashY, hud::kFlashCap, s_race.flash, s_race.flashColour,
                SDL_min(1.0f, (s_race.flashUntil - now) * 4.0f));
    win32::glide2x::overlayFrame(OverlayCareer, std::move(overlay));
}

}  // namespace nfs3hp
