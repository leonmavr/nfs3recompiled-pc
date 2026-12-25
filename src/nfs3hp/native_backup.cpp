#include <nfs3hp.h>
#include "native_guest.h"
#include <SDL3/SDL.h>
#include <algorithm>
#include <cmath>

/* Port: backup for the player's cop (NFS_COP_BACKUP, 2; 0 or off for none, up
 * to kMostCalled).
 *
 * In Hot Pursuit with the player driving a cop the game makes no cops of its
 * own (sub_474640: [0x6fd524] 0 -- six racers and one car of traffic), so
 * there is no one to call.  backupGrid, where the race's counts come together
 * (pursuitGrid's place, 0x474b15), adds NFS_COP_BACKUP cops to it -- within the
 * sixteen slots; the game makes and places them as it does any race's cops.
 *
 * They wait off the road until called (benched): put on the road at a node
 * half the track away from the player and held kParkLift metres over it,
 * standing, out of every pursuit (sub_401a80 ends a chase the game starts for
 * one), their driving left out -- so nothing hits them, the map shows none
 * (it shows the cops that chase) and none is seen.  The player within
 * kParkClear of where they wait moves them on.
 *
 * Pressing H (the siren) on a racer starts the game's chase of it: sub_4018b0
 * puts the cop in the racer's pursuit ([racer+0x628]) and sets [cop+0x624] to
 * the racer, and the siren's bit ([cop+0x710] & 0x10).  When the player's
 * chase turns to a racer, or its siren comes on again, and the backup is
 * ready, it is called (summoned) for kActiveSeconds: each cop put on the road
 * ahead of the racer -- the first kAheadFirst metres on along the track, the
 * next kAheadStep further, kAheadMost at most -- as the game puts a car back
 * on the road (sub_429100: sub_428d60 at the node, lifted by [0x5efdd0], less
 * where sub_420bf0 says it is covered, and sub_428970), going the racer's way
 * (setWay, faceWay) at kStartShare of its speed, and joined to its pursuit
 * through sub_4018b0 itself.  While called a cop keeps the racer's way and
 * goes for it: ahead of it, aimed at kLetBy of its speed so it is caught;
 * behind, kRamFaster m/s faster, and within kRamRange pushed sideways onto its
 * line at up to kRamPush m/s2.  After kActiveSeconds they are benched again
 * and the backup is not ready for kCooldownSeconds more.
 *
 * The calls into the game are made at the top of a car's driving step
 * (aiDrive, native_ai.cpp), the registers saved and put back round them.  Not
 * in a network race or split screen.  NFS_COP_BACKUP_TRACE logs each call,
 * each cop, and their benching. */
namespace nfs3hp
{

namespace
{

namespace backup
{
// The game's.
constexpr x86::reg32 kPlayerCar = 0x5efa48;
constexpr x86::reg32 kRaceClock = 0x7d3684;      // 64 ticks a second
constexpr x86::reg32 kSplitScreen = 0x6fd3b0;    // 1: split screen, 2: a network race
constexpr x86::reg32 kRaceType = 0x6fd3b8;       // 3: Hot Pursuit
constexpr x86::reg32 kHotPursuit = 3;
constexpr x86::reg32 kPlayersRacing = 0x6fd518, kPlayersCops = 0x6fd51c;   // the race's counts (sub_474640)
constexpr x86::reg32 kOpponentCount = 0x6fd520, kCopCount = 0x6fd524, kTrafficCount = 0x6fd528;
constexpr x86::sreg32 kSlots = 16;
constexpr x86::sreg32 kMostCops = 8;             // a ninth stops the game (sub_403df0)
constexpr x86::reg32 kCars = 0x5e1120, kCarSize = 0x9ac;
constexpr int kMaxCars = 16;
constexpr x86::reg32 kCarCentre = 0x98;          // floats x, y (up), z
constexpr x86::reg32 kCarVelocity = 0xa4;
constexpr x86::reg32 kCarRight = 0xc0;
constexpr x86::reg32 kCarForward = 0xd8;
constexpr x86::reg32 kCarSpin = 0xe4;            // floats: its turning
constexpr x86::reg32 kCarNode = 0x1c;
constexpr x86::reg32 kCarKind = 0x200;           // byte: 8 a racer, 0x20 a cop
constexpr x86::reg8 kCopKind = 0x20, kRacerKind = 0x08;
constexpr x86::reg32 kCarRaceRecord = 0x220;
constexpr x86::reg32 kRecords = 0x6fd52c, kRecordSize = 0x6c;
constexpr x86::reg32 kCarChasing = 0x624;        // a cop's: the racer it chases
constexpr x86::reg32 kCarAgainst = 0x621;        // byte: 0x10 it drives against the nodes' order (sub_4076b0)
constexpr x86::reg8 kAgainstBit = 0x10;
constexpr x86::reg32 kTrackBackwards = 0x6fd4c0; // nonzero: the race runs against the nodes' order
constexpr x86::reg32 kCarSiren = 0x710;          // byte: 0x10 the siren on (sub_4018b0 sets it)
constexpr x86::reg8 kSirenOn = 0x10;
constexpr x86::reg32 kCarPursuit = 0x628;        // a cop's: the pursuit it is in; a racer's: its own pursuit
constexpr x86::reg32 kPursuitCops = 0x2c;        // a pursuit's count of cops (their cars from +0x30)
constexpr x86::reg32 kCarSpeed = 0x7c4;          // float: an AI car's own speed, m/s
constexpr x86::reg32 kCarAim = 0x7b0;            // float: the speed it is driven to, m/s
constexpr x86::reg32 kCarResetFlash = 0x174, kCarResetting = 0x524;   // as sub_429100 leaves them
constexpr x86::reg32 kResetFlash = 0x40, kResetting = 0x20;
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24;   // ints, 16.16: x, y, z
constexpr x86::reg32 kLift = 0x5efdd0;           // float: how high a car put back is dropped from
constexpr x86::reg32 kLiftCovered = 0x5371d4;    // float: its share where sub_420bf0 says it is covered
constexpr x86::reg32 kPlaceAtNode = 0x428d60;    // eax the car, edx the node
constexpr x86::reg32 kCovered = 0x420bf0;        // x, y, z, node on the stack
constexpr x86::reg32 kSettle = 0x428970;         // eax the car
constexpr x86::reg32 kJoinPursuit = 0x4018b0;    // eax how (3: no more), edx the cop, ebx the racer, a float
constexpr x86::reg32 kJoinQuietly = 3;
constexpr x86::reg32 kLeavePursuit = 0x401a80;   // eax the cop: out of its pursuit, its chase ended
constexpr x86::sreg32 kMostInPursuit = 8;        // the cops of one pursuit: no more joined past this
// The port's.
constexpr int kDefaultCalled = 2;                // NFS_COP_BACKUP
constexpr int kMostCalled = 4;
constexpr float kActiveSeconds = 20.0f;          // s the backup chases, once called
constexpr float kCooldownSeconds = 15.0f;        // s after that before it can be called again
constexpr float kAheadFirst = 50.0f;             // m ahead of the racer along the track, the first cop put there
constexpr float kAheadStep = 25.0f;              // and each after it this much further on
constexpr float kAheadMost = 100.0f;             // but never further than this
constexpr float kStartShare = 0.75f;             // of the racer's speed, a cop put on the road starts at
constexpr float kMovingSpeed = 3.0f;             // m/s: a car slower is going the way it faces
constexpr float kLetBy = 0.85f;                  // of the racer's speed, a cop ahead of it aims at: it is caught
constexpr float kRamFaster = 10.0f;              // m/s over the racer's speed, a called cop's aim
constexpr float kRamRange = 40.0f;               // m: within this a called cop is pushed onto the racer's line
constexpr float kRamPush = 6.0f;                 // m/s2 sideways at most
constexpr float kParkLift = 60.0f;               // m over the road the benched cops wait
constexpr float kParkClear = 400.0f;             // m: the player nearer than this to them moves them on
constexpr float kParkSpacing = 8.0f;             // m between two benched cops, across
constexpr int kMostNodesBack = 400;              // nodes walked back at most, looking for the place
// A cop's car (sub_473890, [rec+0x14]): every fourth cop made is the Pursuit
// Corvette (0x1f8, or the Diablo, 0x1f9, at [0x55eb2e] & 0x20); the rest the
// track's own -- by [0x6fd4ac] through the jump table at 0x473868, whose
// targets set 0x1f5, 0x1f6 or 0x1f7, and 0x1f4 for the rest.
constexpr x86::reg32 kRecordCar = 0x14;
constexpr x86::reg32 kTrack = 0x6fd4ac;
constexpr x86::reg32 kTrackCars = 8;             // the table's last track
constexpr x86::reg32 kCarByTrack = 0x473868;
constexpr x86::reg32 kCorvette = 0x1f8;
constexpr x86::reg32 kFlags = 0x55eb2e;
constexpr x86::reg8 kDiabloFlag = 0x20;
struct TrackCar { x86::reg32 target, car; };
constexpr TrackCar kTrackCarTargets[] = { { 0x4738d2, 0x1f5 }, { 0x4738de, 0x1f6 }, { 0x4738ea, 0x1f7 } };
constexpr x86::reg32 kOtherTracksCar = 0x1f4;
}  // namespace backup

using namespace backup;

int calledSetting()
{
    static const int value = [] {
        const char* text = SDL_getenv("NFS_COP_BACKUP");
        if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
            return kDefaultCalled;
        if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
            return 0;
        const int parsed = SDL_atoi(text);
        return parsed > 0 ? SDL_min(parsed, kMostCalled) : kDefaultCalled;
    }();
    return value;
}

bool tracing()
{
    static const bool on = SDL_getenv("NFS_COP_BACKUP_TRACE") != nullptr;
    return on;
}

int s_gridCops = 0;   // this race's backup cops still to be made (backupCopModel)

enum class Duty { Unseen, Benched, Called };

struct State
{
    x86::reg32 clock = 0;          // the race's clock when last looked
    x86::reg32 chased = 0;         // the racer the player chased then
    bool siren = false;            // and whether its siren was on
    Duty duty = Duty::Unseen;
    float until = 0.0f;            // s of the race: a call's end
    float readyAt = 0.0f;          // s of the race: called again from here
    x86::reg32 racer = 0;          // the racer a call is after
    float park[kMaxCars][3] = {};  // where each benched cop waits
    bool parked[kMaxCars] = {};
    x86::sreg32 parkNode = -1;
} s_state;

float f(win32::WinApplication* app, x86::reg32 address)
{
    return app->getMemory<float>(address);
}

x86::reg32 word(win32::WinApplication* app, x86::reg32 address)
{
    return app->getMemory<x86::reg32>(address);
}

int slotOf(x86::reg32 car)
{
    if (car < kCars || car >= kCars + kCarSize * kMaxCars || (car - kCars) % kCarSize != 0)
        return -1;
    return int((car - kCars) / kCarSize);
}

bool inRace(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 record = word(app, car + kCarRaceRecord);
    return record >= kRecords && record < kRecords + kMaxCars * kRecordSize && (record - kRecords) % kRecordSize == 0;
}

float distance(win32::WinApplication* app, x86::reg32 a, x86::reg32 b)
{
    float sum = 0.0f;
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        const float d = f(app, a + kCarCentre + 4 * k) - f(app, b + kCarCentre + 4 * k);
        sum += d * d;
    }
    return std::sqrt(sum);
}

void nodeAt(win32::WinApplication* app, x86::sreg32 node, float out[3])
{
    const x86::reg32 base = word(app, kNodes) + x86::reg32(node) * kNodeSize;
    for (x86::reg32 k = 0; k < 3; ++k)
        out[k] = float(x86::sreg32(word(app, base + 4 * k))) / 65536.0f;
}

/* The way along the track's nodes a car goes: +1 their order, -1 against
 * it, by its velocity (its forward axis when it is all but standing: a car
 * spun round a moment does not turn the backup) against the road from its
 * node to the next. */
x86::sreg32 carWay(win32::WinApplication* app, x86::reg32 car)
{
    const x86::sreg32 count = x86::sreg32(word(app, kNodeCount));
    const x86::sreg32 node = x86::sreg32(word(app, car + kCarNode));
    if (count < 4 || !word(app, kNodes) || node < 0 || node >= count)
        return 1;
    float here[3], next[3];
    nodeAt(app, node, here);
    nodeAt(app, (node + 1) % count, next);
    float x = f(app, car + kCarVelocity), z = f(app, car + kCarVelocity + 8);
    if (x * x + z * z < kMovingSpeed * kMovingSpeed)
    {
        x = f(app, car + kCarForward);
        z = f(app, car + kCarForward + 8);
    }
    return (next[0] - here[0]) * x + (next[2] - here[2]) * z >= 0.0f ? 1 : -1;
}

/* The node `metres` ahead of a car along the track, the way it faces. */
x86::sreg32 nodeAhead(win32::WinApplication* app, x86::reg32 car, float metres)
{
    const x86::sreg32 count = x86::sreg32(word(app, kNodeCount));
    if (count < 4 || !word(app, kNodes))
        return -1;
    x86::sreg32 node = x86::sreg32(word(app, car + kCarNode));
    if (node < 0 || node >= count)
        return -1;
    const x86::sreg32 back = carWay(app, car);
    float gone = 0.0f;
    for (int k = 0; k < kMostNodesBack && gone < metres; ++k)
    {
        const x86::sreg32 was = node;
        node = (node + back + count) % count;
        float a[3], b[3];
        nodeAt(app, was, a);
        nodeAt(app, node, b);
        gone += std::sqrt((a[0] - b[0]) * (a[0] - b[0]) + (a[1] - b[1]) * (a[1] - b[1]) + (a[2] - b[2]) * (a[2] - b[2]));
    }
    return node;
}

/* As sub_429100 puts a car back on the road, at `node`; false if the game
 * stopped in it. */
bool putOnRoad(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, x86::sreg32 node)
{
    cpu.eax = car;
    cpu.edx = x86::reg32(node);
    if (!guest::call(app, cpu, kPlaceAtNode))
        return false;
    float lift = f(app, kLift);
    const x86::reg32 x = word(app, car + kCarCentre), y = word(app, car + kCarCentre + 4), z = word(app, car + kCarCentre + 8);
    cpu.eax = z;
    cpu.edx = y;
    cpu.ebx = x;
    cpu.ecx = car;
    if (!guest::call(app, cpu, kCovered, { x, y, z, word(app, car + kCarNode) }))
        return false;
    if (cpu.eax != 0)
        lift *= f(app, kLiftCovered);
    for (x86::reg32 k = 0; k < 3; ++k)
        app->getMemory<float>(car + kCarVelocity + 4 * k) = 0.0f;
    app->getMemory<float>(car + kCarCentre + 4) += lift;
    cpu.eax = car;
    if (!guest::call(app, cpu, kSettle))
        return false;
    app->getMemory<x86::reg32>(car + kCarResetFlash) = kResetFlash;
    app->getMemory<x86::reg32>(car + kCarResetting) = kResetting;
    return true;
}


bool isBackup(win32::WinApplication* app, x86::reg32 car, x86::reg32 player)
{
    return car != player && slotOf(car) >= 0 && inRace(app, car) && (app->getMemory<x86::reg8>(car + kCarKind) & kCopKind);
}

/* Out of whatever pursuit it is in, as the game ends a cop's chase. */
bool leavePursuit(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 cop)
{
    if (word(app, cop + kCarPursuit) == 0)
        return true;
    cpu.eax = cop;
    return guest::call(app, cpu, kLeavePursuit);
}

void hold(win32::WinApplication* app, x86::reg32 car, const float at[3])
{
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        app->getMemory<float>(car + kCarCentre + 4 * k) = at[k];
        app->getMemory<float>(car + kCarVelocity + 4 * k) = 0.0f;
        app->getMemory<float>(car + kCarSpin + 4 * k) = 0.0f;
    }
    app->getMemory<float>(car + kCarSpeed) = 0.0f;
}

/* Every backup cop out of its pursuit and put to wait half the track away
 * from the player, lifted off the road.  False if the game stopped. */
bool bench(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 player)
{
    const x86::sreg32 count = x86::sreg32(word(app, kNodeCount));
    if (count < 4)
        return true;
    const x86::sreg32 node = (x86::sreg32(word(app, player + kCarNode)) + count / 2 + count) % count;
    int k = 0;
    for (int slot = 0; slot < kMaxCars; ++slot)
    {
        const x86::reg32 car = kCars + kCarSize * x86::reg32(slot);
        if (!isBackup(app, car, player))
            continue;
        if (!leavePursuit(app, cpu, car) || !putOnRoad(app, cpu, car, node))
            return false;
        float* at = s_state.park[slot];
        for (x86::reg32 i = 0; i < 3; ++i)
            at[i] = f(app, car + kCarCentre + 4 * i) + f(app, car + kCarRight + 4 * i) * kParkSpacing * float(k);
        at[1] += kParkLift;
        s_state.parked[slot] = true;
        hold(app, car, at);
        ++k;
    }
    s_state.parkNode = node;
    if (tracing())
        SDL_Log("[BACKUP] %d cop%s benched at node %d (the player at node %d)", k, k == 1 ? "" : "s", int(node),
                int(word(app, player + kCarNode)));
    return true;
}

/* Which way a cop drives.  The game's driving (sub_4076b0) follows the nodes
 * one way or the other: against their order when the car's bit 0x10 of
 * +0x621, exclusive-or'd with the race's own [0x6fd4c0], is set.  A cop of
 * the game's keeps the way it was made with, so one put behind the player
 * could set off away from the racer, and one turned round by hand fought its
 * driving and spun.  So a called cop's way is set to the racer's. */
/* The way along the nodes a cop drives: +1 their order, -1 against it. */
x86::sreg32 wayOf(win32::WinApplication* app, x86::reg32 cop)
{
    const bool against = (app->getMemory<x86::reg8>(cop + kCarAgainst) & kAgainstBit) != 0;
    return against != (word(app, kTrackBackwards) != 0) ? -1 : 1;
}

void setWay(win32::WinApplication* app, x86::reg32 cop, x86::sreg32 way)
{
    const bool against = (way < 0) != (word(app, kTrackBackwards) != 0);
    const x86::reg8 bits = app->getMemory<x86::reg8>(cop + kCarAgainst);
    app->getMemory<x86::reg8>(cop + kCarAgainst) = x86::reg8(against ? bits | kAgainstBit : bits & ~kAgainstBit);
}

/* A cop just put on the road at `node` faced along the way it is to drive:
 * if sub_428d60 left it facing the other way down the road, it is turned
 * round about its up -- its right and forward axes (+0xc0, +0xd8) negated,
 * its up kept, so it is still a turn and not a mirror; its spin stopped. */
void faceWay(win32::WinApplication* app, x86::reg32 cop, x86::sreg32 node, x86::sreg32 way)
{
    const x86::sreg32 count = x86::sreg32(word(app, kNodeCount));
    if (count < 2)
        return;
    float here[3], next[3];
    nodeAt(app, node, here);
    nodeAt(app, ((node + way) % count + count) % count, next);
    const float along = (next[0] - here[0]) * f(app, cop + kCarForward) + (next[2] - here[2]) * f(app, cop + kCarForward + 8);
    if (along >= 0.0f)
        return;
    for (x86::reg32 k = 0; k < 3; ++k)
    {
        app->getMemory<float>(cop + kCarRight + 4 * k) = -f(app, cop + kCarRight + 4 * k);
        app->getMemory<float>(cop + kCarForward + 4 * k) = -f(app, cop + kCarForward + 4 * k);
        app->getMemory<float>(cop + kCarSpin + 4 * k) = 0.0f;
    }
    if (tracing())
        SDL_Log("[BACKUP] cop %d faced against its way: turned round", slotOf(cop));
}

/* The backup called after `racer`: each cop put on the road ahead of the
 * racer, going its way, and joined to its pursuit.  False if the game stopped. */
bool summon(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 player, x86::reg32 racer)
{
    const x86::reg32 pursuit = word(app, racer + kCarPursuit);
    if (!pursuit)
        return true;
    const float speed = std::sqrt(f(app, racer + kCarVelocity) * f(app, racer + kCarVelocity)
                                  + f(app, racer + kCarVelocity + 8) * f(app, racer + kCarVelocity + 8));
    const x86::sreg32 way = carWay(app, racer);
    int placed = 0;
    for (int slot = 0; slot < kMaxCars && placed < calledSetting(); ++slot)
    {
        const x86::reg32 cop = kCars + kCarSize * x86::reg32(slot);
        if (!isBackup(app, cop, player))
            continue;
        if (!leavePursuit(app, cpu, cop))
            return false;
        const x86::sreg32 node = nodeAhead(app, racer, SDL_min(kAheadFirst + kAheadStep * float(placed), kAheadMost));
        if (node < 0)
            break;
        s_state.parked[slot] = false;
        setWay(app, cop, way);
        if (!putOnRoad(app, cpu, cop, node))
            return false;
        faceWay(app, cop, node, way);
        const float start = speed * kStartShare;
        for (x86::reg32 i = 0; i < 3; ++i)
            app->getMemory<float>(cop + kCarVelocity + 4 * i) = f(app, cop + kCarForward + 4 * i) * start;
        app->getMemory<float>(cop + kCarSpeed) = start;
        ++placed;
        if (x86::sreg32(word(app, pursuit + kPursuitCops)) >= kMostInPursuit)
            continue;
        cpu.eax = kJoinQuietly;
        cpu.edx = cop;
        cpu.ebx = racer;
        if (!guest::call(app, cpu, kJoinPursuit, { 0 }))
            return false;
        if (tracing())
            SDL_Log("[BACKUP] cop %d put on the road at node %d, %.0f m from car %d: chasing it (%s)",
                    slot, int(node), double(distance(app, cop, racer)), slotOf(racer),
                    word(app, cop + kCarChasing) == racer ? "joined" : "did not join");
    }
    return true;
}

/* While called: the racer the player chases now (its H) is the backup's
 * target -- or, chasing none, the one it was called after -- and each cop is
 * kept in that racer's pursuit: the game's own cops' logic moves a cop to
 * whatever racer it comes across once its chase ends (sub_401a80), and a cop
 * in another pursuit is taken out of it and joined to this one again.  False
 * if the game stopped. */
bool keepOnTarget(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 player)
{
    State& s = s_state;
    const x86::reg32 chased = word(app, player + kCarChasing);
    if (chased && chased != s.racer && slotOf(chased) >= 0 && (app->getMemory<x86::reg8>(chased + kCarKind) & kRacerKind)
        && inRace(app, chased))
    {
        if (tracing())
            SDL_Log("[BACKUP] the player now chases car %d: the backup goes after it", slotOf(chased));
        s.racer = chased;
    }
    const x86::reg32 pursuit = s.racer ? word(app, s.racer + kCarPursuit) : 0;
    if (!pursuit)
        return true;
    for (int slot = 0; slot < kMaxCars; ++slot)
    {
        const x86::reg32 cop = kCars + kCarSize * x86::reg32(slot);
        if (!isBackup(app, cop, player) || s.parked[slot])
            continue;
        // Its way along the track: the racer's -- ahead of it, it is caught; behind, it chases.
        const x86::sreg32 racerWay = carWay(app, s.racer);
        if (racerWay != wayOf(app, cop))
        {
            setWay(app, cop, racerWay);
            if (tracing())
                SDL_Log("[BACKUP] cop %d turns the racer's way", slot);
        }
        if (word(app, cop + kCarPursuit) == pursuit && word(app, cop + kCarChasing) == s.racer)
            continue;
        if (!leavePursuit(app, cpu, cop))
            return false;
        if (word(app, cop + kCarPursuit) != 0 || x86::sreg32(word(app, pursuit + kPursuitCops)) >= kMostInPursuit)
            continue;
        cpu.eax = kJoinQuietly;
        cpu.edx = cop;
        cpu.ebx = s.racer;
        if (!guest::call(app, cpu, kJoinPursuit, { 0 }))
            return false;
        if (tracing())
            SDL_Log("[BACKUP] cop %d was off the target: back on car %d (%s)", slot, slotOf(s.racer),
                    word(app, cop + kCarChasing) == s.racer ? "joined" : "did not join");
    }
    return true;
}

/* Once a tick: bench the backup at the start, call it, send it back. */
void tick(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 player, float seconds)
{
    State& s = s_state;
    const x86::reg32 chased = word(app, player + kCarChasing);
    const bool siren = (app->getMemory<x86::reg8>(player + kCarSiren) & kSirenOn) != 0;
    // H pressed: a chase of a new racer, or the siren switched on again.
    const bool fresh = chased != 0 && (chased != s.chased || (siren && !s.siren));
    s.chased = chased;
    s.siren = siren;
    if (s.duty == Duty::Unseen)
    {
        if (bench(app, cpu, player))
            s.duty = Duty::Benched;
        return;
    }
    if (s.duty == Duty::Called)
    {
        if (seconds < s.until)
        {
            keepOnTarget(app, cpu, player);
            return;
        }
        s.duty = Duty::Benched;
        s.readyAt = seconds + kCooldownSeconds;
        if (tracing())
            SDL_Log("[BACKUP] the call is over: back in %.0f s", double(kCooldownSeconds));
        bench(app, cpu, player);
        return;
    }
    // Benched: called by a new chase once ready; the player too near where they wait moves them on.
    if (fresh && slotOf(chased) >= 0 && (app->getMemory<x86::reg8>(chased + kCarKind) & kRacerKind))
    {
        if (seconds < s.readyAt)
        {
            if (tracing())
                SDL_Log("[BACKUP] the player chases car %d: the backup is not ready for %.0f s", slotOf(chased),
                        double(s.readyAt - seconds));
        }
        else
        {
            if (tracing())
                SDL_Log("[BACKUP] the player chases car %d: the backup is called for %.0f s", slotOf(chased),
                        double(kActiveSeconds));
            s.duty = Duty::Called;
            s.until = seconds + kActiveSeconds;
            s.racer = chased;
            summon(app, cpu, player, chased);
            return;
        }
    }
    for (int slot = 0; slot < kMaxCars; ++slot)
    {
        if (!s.parked[slot])
            continue;
        // A chase the game started for one where it waits: ended.
        const x86::reg32 car = kCars + kCarSize * x86::reg32(slot);
        if (word(app, car + kCarPursuit) != 0 && !leavePursuit(app, cpu, car))
            return;
        const float* at = s.park[slot];
        float d2 = 0.0f;
        for (x86::reg32 i = 0; i < 3; i += 2)
        {
            const float d = at[i] - f(app, player + kCarCentre + 4 * i);
            d2 += d * d;
        }
        if (d2 < kParkClear * kParkClear)
        {
            bench(app, cpu, player);
            return;
        }
    }
}

/* A called cop driven at its racer: aimed faster than it goes, and pushed
 * onto its line when near. */
void ram(win32::WinApplication* app, x86::reg32 cop, x86::reg32 racer, float dt)
{
    const float speed = std::sqrt(f(app, racer + kCarVelocity) * f(app, racer + kCarVelocity)
                                  + f(app, racer + kCarVelocity + 8) * f(app, racer + kCarVelocity + 8));
    float to[3];
    for (x86::reg32 i = 0; i < 3; ++i)
        to[i] = f(app, racer + kCarCentre + 4 * i) - f(app, cop + kCarCentre + 4 * i);
    // Behind the racer: faster than it, to catch it; ahead of it: slower, to be caught.
    const bool racerAhead = to[0] * f(app, cop + kCarForward) + to[2] * f(app, cop + kCarForward + 8) > 0.0f;
    app->getMemory<float>(cop + kCarAim) = racerAhead ? SDL_max(f(app, cop + kCarAim), speed + kRamFaster) : speed * kLetBy;
    const float away = std::sqrt(to[0] * to[0] + to[2] * to[2]);
    if (away > kRamRange || away < 0.5f)
        return;
    // Only with the racer ahead of it: a push towards one behind spins it.
    if (to[0] * f(app, cop + kCarForward) + to[2] * f(app, cop + kCarForward + 8) <= 0.0f)
        return;
    // Across the cop: how far the racer is to its side; pushed that way.
    const float across = to[0] * f(app, cop + kCarRight) + to[2] * f(app, cop + kCarRight + 8);
    const float push = SDL_clamp(across, -1.0f, 1.0f) * kRamPush * dt;
    for (x86::reg32 i = 0; i < 3; i += 2)
        app->getMemory<float>(cop + kCarVelocity + 4 * i) += f(app, cop + kCarRight + 4 * i) * push;
}

}  // namespace

/* A cop after a racer at once (the career's runs, native_career_race.cpp):
 * out of what it was in, put on the road at `node` at the racer's speed -- or,
 * for -1, where it is -- and joined to the racer's pursuit. */
bool backupChase(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 cop, x86::reg32 racer, x86::sreg32 node)
{
    const x86::reg32 pursuit = word(app, racer + kCarPursuit);
    if (!pursuit || !leavePursuit(app, cpu, cop))
        return !cpu.terminate;
    const x86::sreg32 way = carWay(app, racer);
    setWay(app, cop, way);
    if (node >= 0)
    {
        if (!putOnRoad(app, cpu, cop, node))
            return false;
        faceWay(app, cop, node, way);
        const float speed = std::sqrt(f(app, racer + kCarVelocity) * f(app, racer + kCarVelocity)
                                      + f(app, racer + kCarVelocity + 8) * f(app, racer + kCarVelocity + 8));
        for (x86::reg32 i = 0; i < 3; ++i)
            app->getMemory<float>(cop + kCarVelocity + 4 * i) = f(app, cop + kCarForward + 4 * i) * speed;
        app->getMemory<float>(cop + kCarSpeed) = speed;
    }
    if (x86::sreg32(word(app, pursuit + kPursuitCops)) >= kMostInPursuit)
        return true;
    cpu.eax = kJoinQuietly;
    cpu.edx = cop;
    cpu.ebx = racer;
    if (!guest::call(app, cpu, kJoinPursuit, { 0 }))
        return false;
    SDL_Log("[CAREER] cop %d %s car %d%s", slotOf(cop), word(app, cop + kCarChasing) == racer ? "after" : "did not join",
            slotOf(racer), node >= 0 ? ", put behind it" : "");
    return true;
}

/* The same for the career's starts from a point (native_career_race.cpp). */
bool backupPutOnRoad(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, x86::sreg32 node)
{
    return putOnRoad(app, cpu, car, node);
}

/* sub_474640's counts come together (pursuitGrid, native_ai.cpp): with the
 * player a cop, NFS_COP_BACKUP cops added for it, within the sixteen slots. */
void backupGrid(win32::WinApplication* app)
{
    s_gridCops = 0;
    const int called = calledSetting();
    if (called <= 0 || word(app, kRaceType) != kHotPursuit || word(app, kSplitScreen) != 0
        || word(app, kPlayersCops) == 0)
        return;
    const x86::sreg32 cars = x86::sreg32(word(app, kPlayersRacing) + word(app, kPlayersCops) + word(app, kOpponentCount)
                                         + word(app, kCopCount) + word(app, kTrafficCount));
    const x86::sreg32 room = SDL_min(kSlots - cars, kMostCops - x86::sreg32(word(app, kCopCount) + word(app, kPlayersCops)));
    const x86::sreg32 added = SDL_max(0, SDL_min(x86::sreg32(called), room));
    SDL_Log("[GRID] Hot Pursuit, the player a cop: %d backup cop%s added (%d cars before)", int(added),
            added == 1 ? "" : "s", int(cars));
    app->getMemory<x86::reg32>(kCopCount) += x86::reg32(added);
    s_gridCops = int(added);
}

/* sub_473890, a cop's record made (copModel, native_ai.cpp): the backup's
 * cops in the track's own livery, never the Pursuit Corvette every fourth cop
 * would be.  True when it was one of them. */
bool backupCopModel(win32::WinApplication* app, x86::reg32 record)
{
    if (s_gridCops <= 0)
        return false;
    --s_gridCops;
    if (word(app, record + kRecordCar) != kCorvette || (app->getMemory<x86::reg8>(kFlags) & kDiabloFlag))
        return true;   // the track's car already, or every cop a Diablo by the game's own flag
    x86::reg32 car = kOtherTracksCar;
    const x86::reg32 track = word(app, kTrack);
    if (track <= kTrackCars)
    {
        const x86::reg32 target = word(app, kCarByTrack + 4 * track);
        for (const TrackCar& t : kTrackCarTargets)
            if (t.target == target)
                car = t.car;
    }
    app->getMemory<x86::reg32>(record + kRecordCar) = car;
    if (tracing())
        SDL_Log("[BACKUP] a backup cop's car: %x, the track's own (not the Corvette)", unsigned(car));
    return true;
}

/* The top of each car's driving step (aiDrive): once a tick, the backup's
 * duty; then this car's, if it is one of them.  True when its driving is to
 * be left out (a benched cop, held where it waits). */
bool copBackupStep(win32::WinApplication* app, x86::CPU& cpu)
{
    if (calledSetting() <= 0)
        return false;
    const x86::reg32 player = word(app, kPlayerCar);
    if (!player || word(app, kRaceType) != kHotPursuit || word(app, kSplitScreen) != 0
        || !(app->getMemory<x86::reg8>(player + kCarKind) & kCopKind))
    {
        /* Not the player-cop's race: nothing of the last one's kept -- a
         * benched cop's slot taken for one still was a cop of this race's
         * held back from its EMP (backupHeld, 2026-12-10). */
        if (s_state.duty != Duty::Unseen)
            s_state = State{};
        return false;
    }
    const x86::reg32 car = cpu.eax;
    const x86::reg32 clock = word(app, kRaceClock);
    if (clock < s_state.clock)
        s_state = State{};   // a new race
    if (clock != s_state.clock && clock > 0)
    {
        s_state.clock = clock;
        const x86::CPU saved = cpu;
        tick(app, cpu, player, float(clock) / 64.0f);
        if (cpu.terminate)
            return true;
        cpu = saved;
    }
    if (!isBackup(app, car, player))
        return false;
    const int slot = slotOf(car);
    if (s_state.duty == Duty::Called)
    {
        if (s_state.racer)
            ram(app, car, s_state.racer, 1.0f / 64.0f);
        return false;
    }
    if (s_state.parked[slot])
    {
        hold(app, car, s_state.park[slot]);
        return true;
    }
    return false;
}

/* For the HUD's gauge (native_backup_gauge.cpp): whether the player has
 * backup at all this race (a cop in Hot Pursuit, with backup cops in it). */
bool backupArmed(win32::WinApplication* app)
{
    if (calledSetting() <= 0 || s_state.duty == Duty::Unseen)
        return false;
    const x86::reg32 player = word(app, kPlayerCar);
    if (!player || word(app, kRaceType) != kHotPursuit || word(app, kSplitScreen) != 0
        || !(app->getMemory<x86::reg8>(player + kCarKind) & kCopKind))
        return false;
    for (int slot = 0; slot < kMaxCars; ++slot)
        if (isBackup(app, kCars + kCarSize * x86::reg32(slot), player))
            return true;
    return false;
}

/* How ready it is, 0 to 1 (1: it may be called); -1 while it is called. */
float backupReady(win32::WinApplication* app)
{
    if (s_state.duty == Duty::Called)
        return -1.0f;
    const float now = float(word(app, kRaceClock)) / 64.0f;
    return SDL_clamp(1.0f - (s_state.readyAt - now) / kCooldownSeconds, 0.0f, 1.0f);
}

/* While it is called, the share of its time left, 1 to 0; -1 otherwise. */
float backupCalledLeft(win32::WinApplication* app)
{
    if (s_state.duty != Duty::Called)
        return -1.0f;
    const float now = float(word(app, kRaceClock)) / 64.0f;
    return SDL_clamp((s_state.until - now) / kActiveSeconds, 0.0f, 1.0f);
}

/* Whether `car` is a backup cop waiting off the road (benched): no EMP from
 * one (native_emp.cpp). */
bool backupHeld(x86::reg32 car)
{
    const int slot = slotOf(car);
    return slot >= 0 && s_state.duty == Duty::Benched && s_state.parked[slot];
}

/* For native_ground.cpp: a car put on the road at `node`, facing `way` along the
 * nodes, standing; false if the game stopped in it. */
bool placeOnRoad(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, x86::sreg32 node, x86::sreg32 way)
{
    if (!putOnRoad(app, cpu, car, node))
        return false;
    faceWay(app, car, node, way);
    for (x86::reg32 k = 0; k < 3; ++k)
        app->getMemory<float>(car + kCarSpin + 4 * k) = 0.0f;
    return true;
}

}  // namespace nfs3hp
