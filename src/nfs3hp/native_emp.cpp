#include <nfs3hp.h>
#include "native_emp.h"
#include "native_settings.h"
#include <SDL3/SDL.h>
#include <cmath>

/* Port: the cops' EMP (NFS_EMP, on; off for none).
 *
 * Who fires.  Every cop -- a car of the race with [car+0x200] & 0x20 -- and
 * greedily: it locks as the player does and fires the moment it is charged
 * and locked.  Its target is the racer ([car+0x200] & 8: an opponent, or the
 * player driving one) it chases ([cop+0x624], the game's own pursuit), or
 * failing that the nearest racer ahead of it (in the half in front of its car)
 * within lockRange that may be fired at; the lock on it builds while it is
 * ahead within lockRange -- full in lockSeconds, draining at kLockDrain of
 * that out of it (copHunt).  A target beyond kTargetRange is let go.  A cop's
 * EMP charges for kRecharge seconds (from the start, and again after each
 * shot), and a racer still under one, or out of one by less than kRehit
 * seconds, is not fired at.  No cop fires in a network race (the other
 * machines would not know), nor with NFS_EMP_AI off.
 *
 * The player's own.  A player who drives a cop in Hot Pursuit (the first
 * player, no split screen) has one, on a key of its own (NFS_EMP_KEY, E by
 * default; Controls lists it as EMP).  Its charger fills in kRecharge seconds
 * from empty -- empty at the start and after each shot.  The key picks its
 * target: the first press the racer the player chases (the game's own chase,
 * the siren's -- [car+0x624], set by sub_4018b0 -- when it has one), otherwise
 * and on each press after the nearest racer ahead of the player within
 * kTargetRange other than the present target; none ahead, no target.  The lock on it builds while the target
 * is ahead of the player (in the half in front of it) and within kLockRange
 * (NFS_EMP_LOCK_RANGE, 200 m): full in kLockSeconds (NFS_EMP_LOCK_SECONDS, 2),
 * draining at kLockDrain of that out of range, so a bend that hides it a
 * moment costs little.  Charged and locked, it fires by itself; the lock
 * starts again after.  The EMP's target and the chase's are each boxed on the
 * screen, EMP and CHASE over them (native_emp_gauge.cpp, the boxes projected
 * with the particles, native_particles.cpp's markTargets).
 *
 * What it does.  For kSeconds (NFS_EMP_SECONDS, 15) the car hit:
 *  - is held under kCapShare of its top speed (NFS_EMP_SPEED, half): its top
 *    speed is its own table's, [car+0x528] -- where its pull by speed
 *    (+0x2ec, a float a m/s, what the opponents' driving reads, sub_4064f0)
 *    comes to nothing, or failing that its top gear's reach at the redline
 *    (+0x1c4 over +0x94 + gear*4).  Faster than that as it is hit, it slows to
 *    it at kOverDrag m/s2; there, it cannot go over it again.  Its velocity
 *    each frame; an opponent's own speed too (+0x7c4: its driving keeps that
 *    and would put the velocity back), and its aim (+0x7b0) and pull held to
 *    the cap each step of its driving (empSpeedCap, native_ai.cpp).  Its gears
 *    are its own;
 *  - has its handbrake pulled hard for kHandbrakeSeconds as it is hit
 *    (NFS_EMP_HANDBRAKE_SECONDS, 1.5): the player's by its own handbrake bit,
 *    0x04 of 0x79c33b, set as the controls are read each frame
 *    (empHandbrakeHeld, readRaceControls in native_controls_pipeline.cpp), so
 *    the game's own physics locks the rear; an opponent's, whose driving reads
 *    no such bit, as a locked rear does it -- kHandbrakeDecel m/s2 off its
 *    speed along its way and its turn pushed on (kHandbrakeYawRate a second,
 *    up to kOverMost), the tail stepping out;
 *  - fights its steering: kDampSeconds of the yaw rate ([car+0xe8]) taken
 *    hard (kDampRate a second: the car will hardly turn), then kOverSeconds of
 *    it pushed on (kOverRate a second, up to kOverMost rad/s: it turns far
 *    more than it is steered), over and over until the EMP is spent.  As the
 *    ground's own feel does (native_surface.cpp), on the ground only.
 * The player's car hit, or the player firing, flashes the picture (empFlash,
 * the renderer's post-processing: kHitFlash or kFireFlash, gone in
 * kFlashSeconds).
 *
 * The player's shield, in the career only: a press of its key (NFS_EMP_SHIELD_KEY,
 * E) with one bought uses it up (careerUseShield), ends the EMP the car is under
 * and stops every shot that would take for kShieldSeconds (takeShots); the cops
 * do not know of it, and spend their charge.
 *
 * NFS_EMP_TEST: the first cop fires at the player kTestAfter seconds into the
 * race, wherever it is; NFS_EMP_TRACE says who fires at whom, the speed each
 * is held under, and once a second what the player's charger is doing. */
namespace nfs3hp
{

bool raceIsRunning();   // nfs3hp_main.cpp
int careerShields();                // native_career_race.cpp: the EMP shields to use now, 0 out of the career
bool careerUseShield();
bool backupHeld(x86::reg32 car);   // native_backup.cpp: a backup cop waiting off the road

namespace
{

namespace emp
{
// The game's.
constexpr x86::reg32 kPlayerCar = 0x5efa48;      // the first player's car
constexpr x86::reg32 kRaceClock = 0x7d3684;      // 64 ticks a second
constexpr x86::reg32 kSplitScreen = 0x6fd3b0;    // 1: two players on one screen, 2: a network race
constexpr x86::reg32 kRaceType = 0x6fd3b8;       // 3: Hot Pursuit
constexpr x86::reg32 kHotPursuit = 3;
constexpr x86::reg32 kKeys = 0x564818;           // a byte a scan code: held
constexpr x86::reg32 kKeyboard = 4;              // a binding's low byte: the keyboard's
constexpr x86::sreg32 kCountdownTo = 0x220;      // the start's countdown shows up to here
constexpr x86::reg32 kCars = 0x5e1120;           // the race's cars, 0x9ac apiece
constexpr x86::reg32 kCarSize = 0x9ac;
constexpr int kMaxCars = 16;
constexpr x86::reg32 kCarCentre = 0x98;          // floats x, y (up), z
constexpr x86::reg32 kCarVelocity = 0xa4;        // floats, m/s
constexpr x86::reg32 kCarRight = 0xc0;
constexpr x86::reg32 kCarForward = 0xd8;
constexpr x86::reg32 kCarYawRate = 0xe8;         // rad/s about up
constexpr x86::reg32 kCarAir = 0x164;            // word: nonzero off the ground
constexpr x86::reg32 kCarKind = 0x200;           // byte: 8 a racer, 0x10 traffic, 0x20 a cop
constexpr x86::reg8 kRacerKind = 0x08;
constexpr x86::reg8 kCopKind = 0x20;
constexpr x86::reg8 kTrafficKind = 0x10;
constexpr x86::reg32 kCarRaceRecord = 0x220;     // its race record: one of kRecords' when it is in the race
constexpr x86::reg32 kRecords = 0x6fd52c;        // the race records, kRecordSize apiece
constexpr x86::reg32 kRecordSize = 0x6c;
constexpr x86::reg32 kCarTable = 0x528;          // its own data table
constexpr x86::reg32 kTableGears = 0x08;         // reverse, neutral and the forward gears
constexpr x86::reg32 kTableRpmPerSpeed = 0x94;   // floats a gear: rpm per m/s
constexpr x86::reg32 kTableRedline = 0x1c4;      // int, rpm
constexpr x86::reg32 kLeastGears = 3;            // a table holding fewer (or more than kMostGears) is not read as one
constexpr x86::reg32 kMostGears = 10;
// The port's.
constexpr const char* kKeySetting = "NFS_EMP_KEY";
constexpr x86::reg32 kDefaultKey = 0x65001204;   // 'e': its character, its scan code, the keyboard
constexpr const char* kShieldKeySetting = "NFS_EMP_SHIELD_KEY";
constexpr float kShieldSeconds = 15.0f;          // a shield lasts this long, NFS_EMP_SHIELD_SECONDS
constexpr float kSeconds = 15.0f;                // an EMP lasts this long, NFS_EMP_SECONDS
constexpr float kMostSeconds = 60.0f;
constexpr float kRecharge = 10.0f;               // s: a charger from empty to full, NFS_EMP_RECHARGE
constexpr float kMostRecharge = 120.0f;
constexpr float kRehit = 3.0f;                   // s after an EMP before the car may be fired at again
constexpr float kPlayerShare = 0.5f;             // of kSeconds, an EMP on the player's own car lasts
constexpr float kActivate = 1.5f;                // s a shot takes to take: the target held within reach, NFS_EMP_ACTIVATE_SECONDS
constexpr float kMostActivate = 10.0f;
constexpr float kFailedSeconds = 2.0f;           // s the player's HUD says FAILED
// The player's target and lock.
constexpr x86::reg32 kCarChasing = 0x624;        // a cop's: the car it chases (sub_4018b0), 0 for none
constexpr float kTargetRange = 400.0f;           // m: racers further off are not picked
constexpr float kLockRange = 200.0f;             // m: the target within this, ahead, to lock, NFS_EMP_LOCK_RANGE
constexpr float kMostLockRange = 1000.0f;
constexpr float kLockSeconds = 2.0f;             // s to a full lock, NFS_EMP_LOCK_SECONDS
constexpr float kMostLockSeconds = 30.0f;
constexpr float kLockDrain = 0.5f;               // of the lock's rate, lost a second out of range
// The top speed's checks.
constexpr float kOverDrag = 6.0f;                // m/s2: an opponent above its cap slows so
constexpr float kLeastCap = 15.0f;               // m/s: no cap lower than this (54 km/h)
constexpr float kCapShare = 0.5f;                // of its top speed, NFS_EMP_SPEED
constexpr x86::reg32 kTablePull = 0x2ec;         // floats a m/s: its pull by speed
constexpr int kPullSpeeds = 0x70;                // of them (to 111 m/s)
constexpr int kPullFrom = 20;                    // m/s: no top speed is believed under this
constexpr x86::reg32 kCarSpeed = 0x7c4;          // float, m/s: an opponent's own speed, as its driving keeps it
constexpr x86::reg32 kCarAim = 0x7b0;            // float, m/s: the speed it is driven to
constexpr float kLeastTop = 5.0f;                // m/s: a highest gear's speed outside these is not believed
constexpr float kMostTop = 150.0f;
// The handbrake, as it is hit.
constexpr float kHandbrakeSeconds = 1.5f;        // NFS_EMP_HANDBRAKE_SECONDS
constexpr float kMostHandbrakeSeconds = 5.0f;
constexpr float kHandbrakeDecel = 7.0f;          // m/s2 off an opponent's speed along its way
constexpr float kHandbrakeYawRate = 2.0f;        // of its yaw rate added a second: the tail out
constexpr float kHandbrakeLeastSpeed = 1.0f;     // m/s: slower, nothing is taken
// The steering.
constexpr float kDampSeconds = 2.0f;             // the yaw taken: the car hardly turns
constexpr float kOverSeconds = 1.0f;             // then pushed on: it turns far more than steered
constexpr float kDampRate = 5.0f;                // of the yaw rate a second
constexpr float kDampMostStep = 0.5f;            // of it in one frame, at most
constexpr float kOverRate = 3.0f;                // added a second
constexpr float kOverMostStep = 0.15f;
constexpr float kOverFrom = 0.03f;               // rad/s: turning at least this much to be pushed on
constexpr float kOverMost = 2.0f;                // rad/s: never pushed past this
// The flash.
constexpr float kHitFlash = 1.0f;
constexpr float kFireFlash = 0.45f;
constexpr float kFlashSeconds = 1.0f;            // the blue vignette's two pulses take this long
constexpr int kFlashPulses = 2;
// The player's car under an EMP: the vignette stays on, pulsing gently, until it is spent.
constexpr float kHitGlowLeast = 0.3f;            // its strength at a pulse's low
constexpr float kHitGlowMost = 0.65f;            // and at its high
constexpr float kHitGlowPeriod = 1.6f;           // s: one pulse
constexpr float kHitGlowIn = 0.6f;               // s it takes to come in, under the hit's own flash
constexpr float kHitGlowOut = 1.0f;              // s it fades over at the EMP's end
constexpr float kFlashFade = 0.35f;              // the second pulse this much weaker than the first
constexpr float kFlashSeedRate = 30.0f;          // new glitch bands a second
// Testing.
constexpr float kTestAfter = 5.0f;               // s into the race, NFS_EMP_TEST
constexpr float kTicksPerSecond = 64.0f;
constexpr int kMostTicks = 8;
}  // namespace emp

using namespace emp;

float settingOf(const char* name, float otherwise, float most)
{
    const char* text = SDL_getenv(name);
    if (!text || !*text)
        return otherwise;
    const float parsed = float(SDL_atof(text));
    return parsed > 0.0f && parsed <= most ? parsed : otherwise;
}

bool switchOn(const char* name)
{
    const char* text = SDL_getenv(name);
    return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
}

bool enabled()
{
    static const bool on = switchOn("NFS_EMP");
    return on;
}

bool copsFire()
{
    static const bool on = switchOn("NFS_EMP_AI");
    return on;
}

bool tracing()
{
    static const bool on = SDL_getenv("NFS_EMP_TRACE") != nullptr;
    return on;
}

float empSeconds()
{
    static const float seconds = settingOf("NFS_EMP_SECONDS", kSeconds, kMostSeconds);
    return seconds;
}

float shieldSeconds()
{
    static const float seconds = settingOf("NFS_EMP_SHIELD_SECONDS", kShieldSeconds, kMostSeconds);
    return seconds;
}

float activateSeconds()
{
    static const float seconds = settingOf("NFS_EMP_ACTIVATE_SECONDS", kActivate, kMostActivate);
    return seconds;
}

float handbrakeSeconds()
{
    static const float seconds = settingOf("NFS_EMP_HANDBRAKE_SECONDS", kHandbrakeSeconds, kMostHandbrakeSeconds);
    return seconds;
}

float capShare()
{
    static const float share = settingOf("NFS_EMP_SPEED", kCapShare, 1.0f);
    return share;
}

float lockRange()
{
    static const float range = settingOf("NFS_EMP_LOCK_RANGE", kLockRange, kMostLockRange);
    return range;
}

float lockSeconds()
{
    static const float seconds = settingOf("NFS_EMP_LOCK_SECONDS", kLockSeconds, kMostLockSeconds);
    return seconds;
}

float rechargeSeconds()
{
    static const float seconds = settingOf("NFS_EMP_RECHARGE", kRecharge, kMostRecharge);
    return seconds;
}

/* A car under an EMP, by its slot. */
struct Hit
{
    bool on = false;
    float from = 0.0f;           // the race's seconds it was hit at
    float until = 0.0f;
    float clearUntil = -1.0f;    // not fired at again before this
    float cap = -1.0f;           // m/s: an opponent's speed held under this (speedCap); < 0 for none
};

/* A cop's charge, and whom it is lining up on. */
struct Hunter
{
    float chargedAt = 0.0f;      // the race's seconds its charger is full at
    int target = -1;             // the slot it is locking on
    float lock = 0.0f;           // and the lock on it, 0 to 1 (copHunt)
    int shot = -1;               // a shot taking: at whom (fire, takeShots), -1 none
    float shotAt = 0.0f;         // when it was fired
};

struct State
{
    x86::reg32 player = 0;
    x86::sreg32 lastClock = -1;
    float time = 0.0f;           // the race's seconds
    Hit hits[kMaxCars];
    Hunter hunters[kMaxCars];    // the cops', and the player's own when it drives one
    bool armed = false;          // the player drives a cop
    bool keyWas = false;
    bool shieldKeyWas = true;    // held since before the start: no press
    float shieldUntil = -1.0f;   // the player's EMP shield, on until then
    unsigned shieldStops = 0;    // the shots it stopped
    int target = -1;             // the player's, picked with its key
    float lock = 0.0f;           // and the lock on it, 0 to 1
    float targetDistance = -1.0f;
    float flashAt = -100.0f;
    float flashStrength = 0.0f;
    bool testDone = false;
    unsigned refusals = 0;       // presses that could not fire: the HUD shakes its words
    int copSaid[kMaxCars] = {};
    float failedAt = -100.0f;    // when the player's last shot failed: the HUD says FAILED  // the second NFS_EMP_TRACE last spoke of each cop
    int traceSecond = -1;
};
State s_state;

x86::reg32 s_key = 0;
bool s_keyRead = false;
x86::reg32 s_shieldKey = 0;
bool s_shieldKeyRead = false;


float valueAt(win32::WinApplication* app, x86::reg32 at)
{
    return app->getMemory<float>(at);
}

void vec(win32::WinApplication* app, x86::reg32 at, float out[3])
{
    for (int k = 0; k < 3; ++k)
        out[k] = valueAt(app, at + 4 * x86::reg32(k));
}

float dot(const float a[3], const float b[3])
{
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

x86::reg32 carAt(int slot)
{
    return kCars + kCarSize * x86::reg32(slot);
}

int slotOf(x86::reg32 car)
{
    if (car < kCars || car >= carAt(kMaxCars) || (car - kCars) % kCarSize != 0)
        return -1;
    return int((car - kCars) / kCarSize);
}

/* In the race: its race record one of the table's (as the cops' lights tell
 * them, native_particles.cpp).  Not the count at [0x6fd510]: that is the
 * racers', and the cops -- the player's own cop car among them -- stand in the
 * slots past it. */
bool inRace(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 record = app->getMemory<x86::reg32>(car + kCarRaceRecord);
    return record >= kRecords && record < kRecords + kMaxCars * kRecordSize && (record - kRecords) % kRecordSize == 0;
}

x86::reg8 kindOf(win32::WinApplication* app, x86::reg32 car)
{
    return app->getMemory<x86::reg8>(car + kCarKind);
}

bool isCop(win32::WinApplication* app, x86::reg32 car)
{
    return inRace(app, car) && (kindOf(app, car) & kCopKind);
}

/* A racer: an opponent ([car+0x200] & 8), or the player's own car when it is
 * not a cop -- whose kind is 5, without the 8 (2026-12-10: so no cop ever
 * aimed at the player, only at the opponents). */
bool isRacer(win32::WinApplication* app, x86::reg32 car)
{
    if (!inRace(app, car) || (kindOf(app, car) & (kCopKind | kTrafficKind)))
        return false;
    return (kindOf(app, car) & kRacerKind) || car == s_state.player;
}

void putBack(win32::WinApplication*, int, Hit& hit)
{
    hit.on = false;
    hit.cap = -1.0f;
}

void flash(float strength)
{
    if (strength >= s_state.flashStrength * SDL_max(0.0f, 1.0f - (s_state.time - s_state.flashAt) / kFlashSeconds))
    {
        s_state.flashAt = s_state.time;
        s_state.flashStrength = strength;
    }
}

/* A car's top speed, m/s, from its own table: where its pull by speed
 * ([table+0x2ec], a float a m/s up to kPullSpeeds -- what the opponents'
 * driving reads, sub_4064f0) comes to nothing; failing that, its top gear's
 * reach at the redline ([table+0x1c4] over [table+0x94 + gear*4], the gear's
 * rpm per m/s); < 0 when neither can be read. */
float topSpeedOf(win32::WinApplication* app, x86::reg32 car, const char** from)
{
    const x86::reg32 table = app->getMemory<x86::reg32>(car + kCarTable);
    if (!table)
        return -1.0f;
    for (int k = kPullFrom; k < kPullSpeeds; ++k)
        if (!(valueAt(app, table + kTablePull + 4 * x86::reg32(k)) > 0.0f))
        {
            *from = "its pull";
            return float(k);
        }
    const x86::reg32 gears = app->getMemory<x86::reg32>(table + kTableGears);
    if (gears >= kLeastGears && gears <= kMostGears)
    {
        const float rpmPerSpeed = valueAt(app, table + kTableRpmPerSpeed + 4 * (gears - 1));
        const float redline = float(x86::sreg32(app->getMemory<x86::reg32>(table + kTableRedline)));
        if (rpmPerSpeed > 0.0f && redline > 0.0f && redline / rpmPerSpeed >= kLeastTop && redline / rpmPerSpeed <= kMostTop)
        {
            *from = "its gearing";
            return redline / rpmPerSpeed;
        }
    }
    return -1.0f;
}

/* The speed a car under an EMP is held under: kCapShare of its top speed (or,
 * its table unread, of what it was going or aiming for), never under
 * kLeastCap. */
float speedCap(win32::WinApplication* app, x86::reg32 car, const char** from)
{
    float top = topSpeedOf(app, car, from);
    if (top <= 0.0f)
    {
        *from = "its speed";
        float v[3];
        vec(app, car + kCarVelocity, v);
        top = SDL_max(std::sqrt(dot(v, v)), SDL_max(valueAt(app, car + kCarSpeed), valueAt(app, car + kCarAim)));
    }
    return SDL_max(top * capShare(), kLeastCap);
}

void hit(win32::WinApplication* app, int slot, int by)
{
    const x86::reg32 car = carAt(slot);
    Hit& h = s_state.hits[slot];
    if (h.on)
        putBack(app, slot, h);
    h.on = true;
    h.from = s_state.time;
    // On the player's own car half as long (kPlayerShare); on an opponent the whole.
    h.until = s_state.time + empSeconds() * (car == s_state.player ? kPlayerShare : 1.0f);
    h.clearUntil = h.until + kRehit;
    // Its speed held under half its top speed for the while (no gears are touched).
    const char* from = "";
    h.cap = speedCap(app, car, &from);
    if (tracing())
        SDL_Log("[EMP] car %d hit by %d at %.1f s: held under %.0f km/h (half its top, by %s)", slot, by,
                double(s_state.time), double(h.cap * 3.6f), from);
    if (car == s_state.player)
        flash(kHitFlash);
}

/* A car above its cap slowed to it, each frame, kOverDrag m/s2 at most -- and
 * once at it, held there: it cannot go over it again.  Its velocity, and an
 * opponent's own speed too (its driving keeps that and would put the
 * velocity back from it); an opponent's aim and pull are held to the cap as
 * well, each step of its driving (empSpeedCap, native_ai.cpp's aiDrive and
 * aiPull). */
void holdTopSpeed(win32::WinApplication* app, x86::reg32 car, const Hit& h, float dt)
{
    if (h.cap <= 0.0f)
        return;
    float v[3];
    vec(app, car + kCarVelocity, v);
    const float speed = std::sqrt(dot(v, v));
    if (speed > h.cap && speed >= 0.1f)
    {
        const float scale = SDL_max(h.cap, speed - kOverDrag * dt) / speed;
        for (int k = 0; k < 3; ++k)
            app->getMemory<float>(car + kCarVelocity + 4 * x86::reg32(k)) = v[k] * scale;
    }
    const float own = valueAt(app, car + kCarSpeed);
    if (car != s_state.player && own > h.cap)
        app->getMemory<float>(car + kCarSpeed) = SDL_max(h.cap, own - kOverDrag * dt);
}

/* An opponent's handbrake pulled, as a locked rear does it: its speed along
 * its way taken, and its turn pushed on.  On the ground only. */
void handbrake(win32::WinApplication* app, x86::reg32 car, float dt)
{
    if (app->getMemory<uint16_t>(car + kCarAir) != 0)
        return;
    float v[3], forward[3];
    vec(app, car + kCarVelocity, v);
    vec(app, car + kCarForward, forward);
    const float along = v[0] * forward[0] + v[2] * forward[2];
    if (SDL_fabsf(along) > kHandbrakeLeastSpeed)
    {
        const float take = SDL_min(SDL_fabsf(along) - kHandbrakeLeastSpeed, kHandbrakeDecel * dt) * (along > 0.0f ? 1.0f : -1.0f);
        app->getMemory<float>(car + kCarVelocity) = v[0] - forward[0] * take;
        app->getMemory<float>(car + kCarVelocity + 8) = v[2] - forward[2] * take;
    }
    float yaw = valueAt(app, car + kCarYawRate);
    if (SDL_fabsf(yaw) >= kOverFrom && SDL_fabsf(yaw) < kOverMost)
        yaw = SDL_clamp(yaw * (1.0f + SDL_min(kHandbrakeYawRate * dt, kOverMostStep)), -kOverMost, kOverMost);
    app->getMemory<float>(car + kCarYawRate) = yaw;
}

/* The steering made to fight the driver: damped, then over-eager, by turns. */
void fightSteering(win32::WinApplication* app, x86::reg32 car, const Hit& h, float dt)
{
    if (app->getMemory<uint16_t>(car + kCarAir) != 0)
        return;
    const float into = std::fmod(s_state.time - h.from, kDampSeconds + kOverSeconds);
    float yaw = valueAt(app, car + kCarYawRate);
    if (into < kDampSeconds)
        yaw *= 1.0f - SDL_min(kDampRate * dt, kDampMostStep);
    else if (SDL_fabsf(yaw) >= kOverFrom && SDL_fabsf(yaw) < kOverMost)
        yaw = SDL_clamp(yaw * (1.0f + SDL_min(kOverRate * dt, kOverMostStep)), -kOverMost, kOverMost);
    app->getMemory<float>(car + kCarYawRate) = yaw;
}

bool canFireAt(int target)
{
    return target >= 0 && !s_state.hits[target].on && s_state.time >= s_state.hits[target].clearUntil;
}

/* A shot fired: the charge spent now, the EMP taking only if the target
 * stays within reach (lockRange) for activateSeconds (takeShots). */
void fire(win32::WinApplication*, int slot)
{
    Hunter& hunter = s_state.hunters[slot];
    hunter.shot = hunter.target;
    hunter.shotAt = s_state.time;
    hunter.chargedAt = s_state.time + rechargeSeconds();
    hunter.target = -1;
    hunter.lock = 0.0f;
}

float distanceTo(win32::WinApplication* app, x86::reg32 from, x86::reg32 to, float* along);   // below

/* Each frame, every shot taking: the target gone out of reach (lockRange) or
 * out of the race before activateSeconds, and it fails -- nothing comes of
 * it, the charge spent all the same (the player's HUD says FAILED); held that
 * long, the EMP takes. */
void takeShots(win32::WinApplication* app, int playerSlot)
{
    for (int slot = 0; slot < kMaxCars; ++slot)
    {
        Hunter& hunter = s_state.hunters[slot];
        if (hunter.shot < 0)
            continue;
        const int target = hunter.shot;
        const x86::reg32 car = carAt(slot), aimed = carAt(target);
        const bool held = inRace(app, car) && inRace(app, aimed) && distanceTo(app, car, aimed, nullptr) <= lockRange();
        if (!held)
        {
            hunter.shot = -1;
            if (slot == playerSlot)
                s_state.failedAt = s_state.time;
            if (tracing())
                SDL_Log("[EMP] %s %d's shot at car %d failed: out of reach before it took", slot == playerSlot ? "the player" : "cop",
                        slot, target);
            continue;
        }
        if (s_state.time - hunter.shotAt < activateSeconds())
            continue;
        hunter.shot = -1;
        if (!canFireAt(target))
            continue;   // hit by another meanwhile
        if (aimed == s_state.player && s_state.time < s_state.shieldUntil)
        {
            ++s_state.shieldStops;
            if (tracing())
                SDL_Log("[EMP] cop %d's shot stopped by the player's shield", slot);
            continue;
        }
        hit(app, target, slot);
        if (slot == playerSlot)
            flash(kFireFlash);
    }
}

bool keyHeld(win32::WinApplication* app, x86::reg32 key)
{
    if ((key & 0xff) != kKeyboard)
        return false;
    return app->getMemory<x86::reg8>(kKeys + ((key >> 8) & 0xff)) != 0;
}

float distanceTo(win32::WinApplication* app, x86::reg32 from, x86::reg32 to, float* along)
{
    float p[3], q[3], forward[3];
    vec(app, from + kCarCentre, p);
    vec(app, to + kCarCentre, q);
    vec(app, from + kCarForward, forward);
    const float d[3] = { q[0] - p[0], q[1] - p[1], q[2] - p[2] };
    if (along)
        *along = d[0] * forward[0] + d[2] * forward[2];
    return std::sqrt(dot(d, d));
}

/* The player's next target, on a press of the key: the first press the racer
 * it chases (the siren's) when it has one; otherwise -- and on every press
 * after -- the nearest racer ahead of it (in the half in front of its car)
 * within kTargetRange, the present target left out so a press changes it.
 * None ahead: no target at all. */
void pickTarget(win32::WinApplication* app, x86::reg32 player)
{
    int next = -1, ahead = 0;
    float nearest = kTargetRange;
    for (int slot = 0; slot < kMaxCars; ++slot)
    {
        const x86::reg32 car = carAt(slot);
        if (car == player || slot == s_state.target || !isRacer(app, car))
            continue;
        float along = 0.0f;
        const float distance = distanceTo(app, player, car, &along);
        if (along <= 0.0f || distance > kTargetRange)
            continue;
        ++ahead;
        if (distance <= nearest)
        {
            nearest = distance;
            next = slot;
        }
    }
    const int chased = slotOf(empChaseCar(app));
    if (s_state.target < 0 && chased >= 0)
        next = chased;
    if (next != s_state.target)
        s_state.lock = 0.0f;
    s_state.target = next;
    if (next < 0)
        ++s_state.refusals;
    if (tracing())
        SDL_Log("[EMP] the player targets car %d (%d other racers ahead in reach)", next, ahead);
}

/* The lock on the player's target: up while it is ahead within lockRange,
 * slowly down out of it; dropped with a target that has left the race. */
void keepLock(win32::WinApplication* app, x86::reg32 player, float dt)
{
    if (s_state.target >= 0 && !isRacer(app, carAt(s_state.target)))
    {
        s_state.target = -1;
        s_state.lock = 0.0f;
    }
    if (s_state.target < 0)
    {
        s_state.targetDistance = -1.0f;
        return;
    }
    float along = 0.0f;
    s_state.targetDistance = distanceTo(app, player, carAt(s_state.target), &along);
    const float rate = dt / lockSeconds();
    if (along > 0.0f && s_state.targetDistance <= lockRange())
        s_state.lock = SDL_min(1.0f, s_state.lock + rate);
    else
        s_state.lock = SDL_max(0.0f, s_state.lock - rate * kLockDrain);
}

/* A cop's target and lock, each frame, greedily: the racer it chases (the
 * game's pursuit) when it has one, else the one it has, else the nearest racer
 * ahead within lockRange that may be fired at; the lock up while the target is
 * ahead within lockRange, slowly down out of it; a target that has left the
 * race, or gone beyond kTargetRange, let go. */
void copHunt(win32::WinApplication* app, int slot, float dt)
{
    Hunter& hunter = s_state.hunters[slot];
    const x86::reg32 cop = carAt(slot);
    const int chased = slotOf(app->getMemory<x86::reg32>(cop + kCarChasing));
    auto aim = [&](int target) {
        if (target != hunter.target)
            hunter.lock = 0.0f;
        hunter.target = target;
    };
    if (hunter.target >= 0)
    {
        float along = 0.0f;
        if (!isRacer(app, carAt(hunter.target)) || distanceTo(app, cop, carAt(hunter.target), &along) > kTargetRange)
            aim(-1);
    }
    if (chased >= 0 && chased != slot && isRacer(app, carAt(chased)))
        aim(chased);
    else if (hunter.target < 0)
    {
        int nearest = -1;
        float best = lockRange();
        for (int other = 0; other < kMaxCars; ++other)
        {
            if (other == slot || !isRacer(app, carAt(other)) || !canFireAt(other))
                continue;
            float along = 0.0f;
            const float d = distanceTo(app, cop, carAt(other), &along);
            if (along > 0.0f && d <= best)
            {
                best = d;
                nearest = other;
            }
        }
        aim(nearest);
    }
    if (hunter.target < 0)
        return;
    float along = 0.0f;
    const float d = distanceTo(app, cop, carAt(hunter.target), &along);
    const float rate = dt / lockSeconds();
    if (along > 0.0f && d <= lockRange())
        hunter.lock = SDL_min(1.0f, hunter.lock + rate);
    else
        hunter.lock = SDL_max(0.0f, hunter.lock - rate * kLockDrain);
}

void newRace(win32::WinApplication* app, x86::reg32 player)
{
    for (int slot = 0; slot < kMaxCars; ++slot)
        if (s_state.hits[slot].on)
            putBack(app, slot, s_state.hits[slot]);
    s_state = State();
    s_state.player = player;
    const float recharge = rechargeSeconds();
    for (Hunter& hunter : s_state.hunters)
        hunter.chargedAt = recharge;
}

}  // namespace

x86::reg32 empKey()
{
    if (!s_keyRead)
    {
        const char* text = SDL_getenv(kKeySetting);
        s_key = x86::reg32(text && *text ? SDL_strtoul(text, nullptr, 0) : kDefaultKey);
        s_keyRead = true;
    }
    return s_key;
}

void setEmpKey(x86::reg32 code)
{
    s_key = code;
    s_keyRead = true;
    char text[16];
    SDL_snprintf(text, sizeof text, "0x%08x", unsigned(code));
    settingsSet(kKeySetting, text);
    settingsSave();
}

x86::reg32 empShieldKey()
{
    if (!s_shieldKeyRead)
    {
        const char* text = SDL_getenv(kShieldKeySetting);
        s_shieldKey = x86::reg32(text && *text ? SDL_strtoul(text, nullptr, 0) : kDefaultKey);
        s_shieldKeyRead = true;
    }
    return s_shieldKey;
}

void setEmpShieldKey(x86::reg32 code)
{
    s_shieldKey = code;
    s_shieldKeyRead = true;
    char text[16];
    SDL_snprintf(text, sizeof text, "0x%08x", unsigned(code));
    settingsSet(kShieldKeySetting, text);
    settingsSave();
}

float empShieldLeft()
{
    return SDL_max(0.0f, s_state.shieldUntil - s_state.time);
}

float empShieldLength()
{
    return shieldSeconds();
}

unsigned empShieldStops()
{
    return s_state.shieldStops;
}

bool empPlayerArmed()
{
    return enabled() && s_state.armed;
}

float empCharge()
{
    const int slot = slotOf(s_state.player);
    if (slot < 0)
        return 0.0f;
    const float left = s_state.hunters[slot].chargedAt - s_state.time;
    return SDL_clamp(1.0f - left / rechargeSeconds(), 0.0f, 1.0f);
}

bool empReady()
{
    const int slot = slotOf(s_state.player);
    if (!empPlayerArmed() || slot < 0)
        return false;
    return s_state.time >= s_state.hunters[slot].chargedAt && s_state.target >= 0 && s_state.lock >= 1.0f
           && canFireAt(s_state.target);
}

float empLock()
{
    const int slot = slotOf(s_state.player);
    if (!empPlayerArmed() || slot < 0)
        return -1.0f;
    return s_state.target >= 0 ? s_state.lock : -1.0f;
}

float empTargetDistance()
{
    return empPlayerArmed() ? s_state.targetDistance : -1.0f;
}

bool empTargetInRange()
{
    return empPlayerArmed() && s_state.target >= 0 && s_state.targetDistance <= lockRange();
}

bool empTargetStunned()
{
    return empPlayerArmed() && s_state.target >= 0 && !canFireAt(s_state.target);
}

x86::reg32 empTargetCar()
{
    return empPlayerArmed() && s_state.target >= 0 ? carAt(s_state.target) : 0;
}

x86::reg32 empChaseCar(win32::WinApplication* app)
{
    if (!empPlayerArmed())
        return 0;
    const x86::reg32 chased = app->getMemory<x86::reg32>(s_state.player + kCarChasing);
    return slotOf(chased) >= 0 && isRacer(app, chased) ? chased : 0;
}

float empFlash()
{
    if (!raceIsRunning())
        return 0.0f;
    const float age = s_state.time - s_state.flashAt;
    float flash = 0.0f;
    if (age >= 0.0f && age < kFlashSeconds)
    {
        /* kFlashPulses humps, each in and out smoothly (a squared sine), the
         * later ones a little weaker. */
        const float t = age / kFlashSeconds;
        const float hump = std::sin(SDL_PI_F * float(kFlashPulses) * t);
        flash = s_state.flashStrength * hump * hump * (1.0f - kFlashFade * t);
    }
    /* The player's car under an EMP: a gentle pulse of the same vignette from
     * the hit to the EMP's end, come in under the flash and faded out at the
     * end. */
    const int slot = slotOf(s_state.player);
    if (slot >= 0 && s_state.hits[slot].on)
    {
        const Hit& hit = s_state.hits[slot];
        const float since = s_state.time - hit.from, left = hit.until - s_state.time;
        const float wave = 0.5f - 0.5f * std::cos(2.0f * SDL_PI_F * since / kHitGlowPeriod);
        const float envelope = SDL_clamp(since / kHitGlowIn, 0.0f, 1.0f) * SDL_clamp(left / kHitGlowOut, 0.0f, 1.0f);
        flash = SDL_max(flash, (kHitGlowLeast + (kHitGlowMost - kHitGlowLeast) * wave) * envelope);
    }
    return flash;
}

unsigned empRefusals()
{
    return s_state.refusals;
}

float empFlashSeed()
{
    return std::floor(s_state.time * kFlashSeedRate);
}

float empPlayerHitLeft()
{
    const int slot = slotOf(s_state.player);
    if (slot < 0 || !s_state.hits[slot].on)
        return 0.0f;
    return SDL_max(0.0f, s_state.hits[slot].until - s_state.time);
}

float empSpeedCap(x86::reg32 car)
{
    const int slot = slotOf(car);
    if (!enabled() || slot < 0 || car == s_state.player || !s_state.hits[slot].on)
        return -1.0f;
    return s_state.hits[slot].cap;
}

bool empHandbrakeHeld()
{
    const int slot = slotOf(s_state.player);
    if (!enabled() || slot < 0 || !raceIsRunning())
        return false;
    const Hit& h = s_state.hits[slot];
    return h.on && s_state.time - h.from < handbrakeSeconds();
}

/* The player's shot taking: how far, 0 to 1; -1 none. */
float empFiring()
{
    const int slot = slotOf(s_state.player);
    if (slot < 0 || s_state.hunters[slot].shot < 0)
        return -1.0f;
    return SDL_clamp((s_state.time - s_state.hunters[slot].shotAt) / activateSeconds(), 0.0f, 1.0f);
}

/* Whether the player's last shot failed within kFailedSeconds. */
bool empFailed()
{
    return s_state.time - s_state.failedAt < kFailedSeconds && s_state.time >= s_state.failedAt;
}

float empLength()
{
    return empSeconds() * kPlayerShare;   // the player's own car's (the HUD's red cell)
}

void empFrame(win32::WinApplication* app, int ticks)
{
    if (!enabled())
        return;
    const x86::reg32 player = app->getMemory<x86::reg32>(kPlayerCar);
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    /* A new car, the clock gone back, or short of the start: a new race, and
     * nothing carried over. */
    if (player != s_state.player || s_state.lastClock < 0 || clock < s_state.lastClock || clock <= kCountdownTo)
        newRace(app, player);
    s_state.lastClock = clock;
    if (!player || ticks <= 0)
        return;   // a pause: nothing moves, nothing charges
    const float dt = float(SDL_min(ticks, kMostTicks)) / kTicksPerSecond;
    s_state.time += dt;
    const x86::reg32 link = app->getMemory<x86::reg32>(kSplitScreen);
    const bool network = link == 2;
    const bool pursuit = app->getMemory<x86::reg32>(kRaceType) == kHotPursuit;
    const int playerSlot = slotOf(player);
    const bool armed = pursuit && link != 1 && !network && playerSlot >= 0 && isCop(app, player);
    static int s_said = -1;   // what was last said of it (State is made afresh each race)
    if (int(armed) != s_said)
        SDL_Log("[EMP] the player %s (car %d, kind %02x, race type %u, players %u)",
                armed ? "drives a cop: an EMP on its key" : "has no EMP", playerSlot,
                unsigned(kindOf(app, player)), unsigned(app->getMemory<x86::reg32>(kRaceType)), unsigned(link));
    s_said = int(armed);
    s_state.armed = armed;

    // The career's shield: before the cars under an EMP, so that its own is over at once.
    const bool shieldKey = keyHeld(app, empShieldKey());
    if (shieldKey && !s_state.shieldKeyWas && !armed && playerSlot >= 0 && s_state.time >= s_state.shieldUntil
        && careerShields() > 0 && careerUseShield())
    {
        s_state.shieldUntil = s_state.time + shieldSeconds();
        Hit& mine = s_state.hits[playerSlot];
        if (mine.on)
            putBack(app, playerSlot, mine);
        mine.clearUntil = s_state.time;
        SDL_Log("[EMP] the player's shield is up at %.1f s", double(s_state.time));
    }
    s_state.shieldKeyWas = shieldKey;

    // The cars under one: speed held under the cap, steering fought, and the spent let go.
    for (int slot = 0; slot < kMaxCars; ++slot)
    {
        Hit& h = s_state.hits[slot];
        if (!h.on)
            continue;
        const x86::reg32 car = carAt(slot);
        if (s_state.time >= h.until || !inRace(app, car))
        {
            putBack(app, slot, h);
            if (tracing())
                SDL_Log("[EMP] car %d: its EMP is spent at %.1f s", slot, double(s_state.time));
            continue;
        }
        holdTopSpeed(app, car, h, dt);
        fightSteering(app, car, h, dt);
        if (car != player && s_state.time - h.from < handbrakeSeconds())
            handbrake(app, car, dt);   // the player's is its own handbrake bit (empHandbrakeHeld)
    }

    takeShots(app, playerSlot);

    // The cops.
    if (copsFire() && !network)
    {
        static const bool test = SDL_getenv("NFS_EMP_TEST") != nullptr;
        for (int slot = 0; slot < kMaxCars; ++slot)
        {
            const x86::reg32 car = carAt(slot);
            if (car == player || !isCop(app, car) || backupHeld(car))
            {
                s_state.hunters[slot].target = -1;
                continue;
            }
            if (test && !s_state.testDone && s_state.time >= kTestAfter && playerSlot >= 0 && isRacer(app, player))
            {
                s_state.testDone = true;
                s_state.hunters[slot].target = playerSlot;
                fire(app, slot);
                continue;
            }
            copHunt(app, slot, dt);
            Hunter& hunter = s_state.hunters[slot];
            /* NFS_EMP_TRACE: once a second, each cop's target, lock and charge. */
            if (tracing() && int(s_state.time) != s_state.copSaid[slot])
            {
                s_state.copSaid[slot] = int(s_state.time);
                float along = 0.0f;
                const float away = hunter.target >= 0 ? distanceTo(app, car, carAt(hunter.target), &along) : -1.0f;
                SDL_Log("[EMP] cop %d: target %d (%s, %.0f m, %s), lock %.2f, charged %s", slot, hunter.target,
                        slotOf(app->getMemory<x86::reg32>(car + kCarChasing)) == hunter.target ? "its chase" : "nearest ahead",
                        double(away), along > 0.0f ? "ahead" : "behind", double(hunter.lock),
                        s_state.time >= hunter.chargedAt ? "yes" : "not yet");
            }
            // Greedy: charged and locked, it fires at once.
            if (s_state.time >= hunter.chargedAt && hunter.target >= 0 && hunter.lock >= 1.0f
                && canFireAt(hunter.target))
            {
                if (tracing())
                    SDL_Log("[EMP] cop %d fires at car %d", slot, hunter.target);
                fire(app, slot);
            }
        }
    }

    // The player's own, driving a cop.
    const bool keyDown = keyHeld(app, empKey());
    if (s_state.armed)
    {
        // The key picks the target while it is not ready; ready, it fires by itself.
        if (keyDown && !s_state.keyWas && !empReady())
            pickTarget(app, player);
        keepLock(app, player, dt);
        if (tracing())
        {
            static x86::reg32 s_chaseSaid = 1;
            const x86::reg32 chase = empChaseCar(app);
            if (chase != s_chaseSaid)
                SDL_Log("[EMP] the player chases car %d ([+0x624] %08x)", slotOf(chase),
                        unsigned(app->getMemory<x86::reg32>(player + kCarChasing)));
            s_chaseSaid = chase;
        }
        if (empReady())
        {
            if (tracing())
                SDL_Log("[EMP] the player fires at car %d", s_state.target);
            s_state.hunters[playerSlot].target = s_state.target;
            fire(app, playerSlot);
            s_state.lock = 0.0f;
        }
        if (tracing() && int(s_state.time) != s_state.traceSecond)
        {
            s_state.traceSecond = int(s_state.time);
            SDL_Log("[EMP] %.1f s: the player's charger %.2f, target %d %.0f m off, lock %.2f%s",
                    double(s_state.time), double(empCharge()), s_state.target, double(s_state.targetDistance),
                    double(s_state.lock), empReady() ? ", READY" : "");
        }
    }
    s_state.keyWas = keyDown;
}

}  // namespace nfs3hp
