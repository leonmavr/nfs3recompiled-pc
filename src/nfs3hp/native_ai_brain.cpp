#include "native_ai_brain.h"
#include "native_car_handling.h"
#include "native_emp.h"
#include "native_guest.h"
#include "native_settings.h"
#include <SDL3/SDL.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace nfs3hp
{

float groundJumpSpeed(win32::WinApplication* app, x86::sreg32 node);   // native_ground.cpp
float groundRoadWall(win32::WinApplication* app, x86::reg32 record, bool right);   // native_ground.cpp


const char* careerArchetype();   // native_career_race.cpp

/* Defined in native_objects.cpp */
struct HardObject
{
    float x, z, radius;
    const float* outline;
    int points;
};
int hardObjects(win32::WinApplication* app, x86::reg32 block, HardObject* out, int max);
bool groundCased(win32::WinApplication* app);   // native_ground.cpp: whether cases stand in the road (Raceway #5)

/* Defined in native_ai.cpp */
float aiNitroBurn(x86::reg32 car);

namespace
{

/* ---------------------------------------------------------------------------
 * Guest memory layout constants
 * ------------------------------------------------------------------------- */
constexpr x86::reg32 kCars = 0x5e1120;
constexpr x86::reg32 kCarSize = 0x9ac;
constexpr int kMaxCars = 16;
constexpr x86::reg32 kCarsInRace = 0x6fd510;
constexpr x86::reg32 kPlayerCars = 0x5efa48;
constexpr x86::reg32 kPlayersRacing = 0x6fd518;
constexpr x86::reg32 kRaceClock = 0x7d3684;
constexpr int kTicksPerSecond = 64;
constexpr x86::sreg32 kGo = 0x220;

constexpr x86::reg32 kTrackId = 0x6fd4ac;
constexpr x86::reg32 kBackward = 0x6fd4c0;
constexpr x86::reg32 kWeather = 0x6fd4cc;
constexpr x86::reg32 kSkill = 0x6fd4f0;     // 1 Beginner, 0 Expert
constexpr x86::reg32 kNodes = 0x5dd948;
constexpr x86::reg32 kNodeCount = 0x5dd940;
constexpr x86::reg32 kNodeSize = 0x24;
constexpr x86::reg32 kBlocks = 0x571370;
constexpr x86::reg32 kBlockSize = 0x5c0;
constexpr x86::reg32 kLastBlock = 0x5dd83c;

// Car fields
constexpr x86::reg32 kCarNode = 0x1c;
constexpr x86::reg32 kCarPos = 0x98;
constexpr x86::reg32 kCarVel = 0xa4;
constexpr x86::reg32 kCarSpeed = 0xb8;
constexpr x86::reg32 kCarRight = 0xc0;
constexpr x86::reg32 kCarUp = 0xcc;
constexpr x86::reg32 kCarForward = 0xd8;
constexpr x86::reg32 kCarAngVel = 0xe4;
constexpr x86::reg32 kCarHalfWidth = 0x114;
constexpr x86::reg32 kCarHalfLength = 0x11c;
constexpr x86::reg32 kCarAirborne = 0x164;
constexpr x86::reg32 kCarTouch = 0x170;
constexpr x86::reg32 kCarFolder = 0x1e4;
constexpr x86::reg32 kCarFlags = 0x200;
constexpr x86::reg32 kCarDirFlags = 0x621;
constexpr x86::reg32 kCarAngAccel = 0x2f4;   // body-frame: +0x2f4 pitch, +0x2f8 yaw, +0x2fc roll
constexpr x86::reg32 kCarLinAccel = 0x4e0;   // body-frame: +0x4e0 right, +0x4e4 up, +0x4e8 forward
constexpr x86::reg32 kCarLatVel = 0x4ec;     // body-frame right velocity
constexpr x86::reg32 kCarFwdVel = 0x4f4;     // body-frame forward velocity
constexpr x86::reg32 kCarYawRate = 0x4fc;    // body-frame yaw rate
constexpr x86::reg32 kCarBrakeLight = 0x509;
constexpr x86::reg32 kCarDataTable = 0x528;
constexpr x86::reg32 kCarSkidA = 0x5c0;
constexpr x86::reg32 kCarSkidB = 0x5c4;
constexpr x86::reg32 kCarStartClock = 0x65c;
constexpr x86::reg32 kCarAimSpeed = 0x7b0;
constexpr x86::reg32 kCarTargetLane = 0x7b4;
constexpr x86::reg32 kCarCurLat = 0x7b8;
constexpr x86::reg32 kCarAiSpeed = 0x7c4;
constexpr x86::reg32 kCarSmoothLane = 0x7c8;
constexpr x86::reg32 kCarReversing = 0x7d4;

// Physics globals & guest functions called by sub_408600
constexpr x86::reg32 kGlobalDt = 0x56ec58;
constexpr x86::reg32 kGlobalHeadingErr = 0x56ec60;
constexpr x86::reg32 kGlobalScaleFlag = 0x56ec68;
constexpr x86::reg32 kGlobalRoadAccel = 0x56ec6c;   // 3 floats: x, y, z

constexpr x86::reg32 kFnAiTimers = 0x4060d0;
constexpr x86::reg32 kFnAiSensors = 0x4061b0;
constexpr x86::reg32 kFnAiHeading = 0x4070c0;
constexpr x86::reg32 kFnAiIntegrate = 0x4071a0;

constexpr x86::reg8 kFlagCop = 0x20;
constexpr x86::reg8 kFlagTraffic = 0x10;
constexpr x86::reg8 kFlagRacer = 0x08;
constexpr float kTwoPi = 6.28318530718f;

/* Physical arcade grip & braking multipliers: real road tires peak around
 * ~1.0-1.4 g (carp.txt lateralLimit gives ~9-18 m/s^2).  NFS III's arcade
 * driving model lets skilled players corner at roughly ~3.2x-3.5x road-tire g
 * and brake harder than stock carp.txt decel.  Used consistently in BOTH
 * planning (computeTargetSpeed) and execution (tire force circle / brakeCap). */
constexpr float kArcadeGripScale = 3.35f;
constexpr float kArcadeBrakeScale = 1.55f;

/* Runtime-overridable tuning knobs (env vars or nfs3hp.ini) so grid searches
 * and manual calibration can sweep values without recompiling. */
float envFloat(const char* name, float fallback, float lo, float hi)
{
    const char* v = SDL_getenv(name);
    if (!v || !*v)
        return fallback;
    const float parsed = float(SDL_atof(v));
    if (!(parsed >= lo && parsed <= hi))
        return SDL_clamp(parsed, lo, hi);
    return parsed;
}

struct BrainTune
{
    float gripScale;
    float brakeScale;
    float pullScale;
    float reactScale;
    float cornerFloor;
    float tireStiffScale;
    float nitroFillOverride;  // 0 = use linear difficulty curve
};

const BrainTune& brainTune()
{
    static const BrainTune t = []() {
        BrainTune out;
        out.gripScale = envFloat("NFS_AI_GRIP_SCALE", kArcadeGripScale, 0.5f, 12.0f);
        out.brakeScale = envFloat("NFS_AI_BRAKE_SCALE", kArcadeBrakeScale, 0.5f, 6.0f);
        out.pullScale = envFloat("NFS_AI_PULL_SCALE", 1.0f, 0.3f, 3.0f);
        out.reactScale = envFloat("NFS_AI_REACT_SCALE", 1.0f, 0.0f, 3.0f);
        out.cornerFloor = envFloat("NFS_AI_CORNER_FLOOR", 13.0f, 5.0f, 60.0f);
        out.tireStiffScale = envFloat("NFS_AI_TIRE_STIFF", 1.0f, 0.4f, 3.0f);
        const char* nf = SDL_getenv("NFS_AI_NITRO_FILL");
        if (nf && *nf)
        {
            const float parsed = float(SDL_atof(nf));
            out.nitroFillOverride = parsed > 0.0f ? SDL_clamp(parsed, 2.0f, 300.0f) : 0.0f;
        }
        else
        {
            out.nitroFillOverride = 0.0f;
        }
        return out;
    }();
    return t;
}

/* ---------------------------------------------------------------------------
 * Difficulty & tracing
 * ------------------------------------------------------------------------- */
bool brainTracing()
{
    static const bool on = []() {
        const char* v = SDL_getenv("NFS_AI_TRACE");
        return v && *v && SDL_strcmp(v, "0") != 0;
    }();
    return on;
}

bool s_difficultyExplicit = false;
float s_difficultyValue = 0.65f;

void initDifficultyFromEnv()
{
    static bool initialized = false;
    if (initialized)
        return;
    initialized = true;
    const char* autoDiff = SDL_getenv("NFS_AUTORACE_DIFFICULTY");
    if (autoDiff && *autoDiff)
    {
        s_difficultyValue = SDL_clamp(float(SDL_atof(autoDiff)), 0.0f, 1.0f);
        s_difficultyExplicit = true;
        return;
    }
    const char* envDiff = SDL_getenv("NFS_DIFFICULTY");
    if (envDiff && *envDiff)
    {
        s_difficultyValue = SDL_clamp(float(SDL_atof(envDiff)), 0.0f, 1.0f);
        s_difficultyExplicit = true;
    }
}

struct SkillParams
{
    float gripUse;       // 0.58 .. 1.02 of arcade tire grip
    float brakeUse;      // 0.58 .. 1.00 of arcade brake decel
    float reactTime;     // 0.34 s .. 0.02 s braking anticipation margin
    float throttleUse;   // 0.75 .. 1.00 of real AI ACC table (never > 1.0!)
    float lineSkill;     // 0.25 .. 1.00 blend toward optimal racing line
    float avoidSkill;    // 0.55 .. 1.00 obstacle/traffic threading confidence
    float recoverSkill;  // 0.55 .. 1.00 bounded counter-steer responsiveness
    float combatSkill;   // 0.15 .. 1.00 ram/block/slingshot aggression
    float wetGripFactor; // 0.78 .. 0.90 wet traction multiplier
    float nitroFillSec;  // 45 s .. 14 s refill
};

SkillParams skillFor(float d)
{
    d = SDL_clamp(d, 0.0f, 1.0f);
    SkillParams s;
    s.gripUse = 0.58f + 0.44f * d;
    s.brakeUse = 0.58f + 0.42f * d;
    s.reactTime = 0.34f - 0.32f * d;
    s.throttleUse = 0.75f + 0.25f * d;
    s.lineSkill = 0.25f + 0.75f * d;
    s.avoidSkill = 0.55f + 0.45f * d;
    s.recoverSkill = 0.55f + 0.45f * d;
    s.combatSkill = 0.15f + 0.85f * d;
    s.wetGripFactor = 0.78f + 0.12f * d;
    s.nitroFillSec = 45.0f - 31.0f * d;
    return s;
}

/* ---------------------------------------------------------------------------
 * Six distinct opponent driver personalities
 * ------------------------------------------------------------------------- */
enum class ArchetypeId
{
    Technician = 0,
    Maniac,
    Bully,
    Hunter,
    Drifter,
    Strategist,
    Count
};

struct Archetype
{
    ArchetypeId id;
    const char* name;
    float lineWeight;      // how closely it follows the optimal racing line
    int apexPhase;         // node offset for turn-in (-2 early, 0 textbook, +3 late)
    float brakeAggro;      // multiplier on planned braking decel
    float cornerMult;      // multiplier on corner speed target
    float brakeGain;       // proportional braking hardness
    float driftFactor;     // lateral tire stiffness multiplier in corners (lower = tail-out)
    float nitroAggro;      // 0.6 .. 1.3
    float flashWait;       // seconds held up before flashing headlights
    float passMargin;      // extra lateral meters when overtaking
    float ramBias;         // 0..1 willingness to side-swipe / block
    float draftBias;       // 0..1 willingness to draft & slingshot
    float defendBias;      // 0..1 willingness to hold inside defensively
    float wetBonus;        // extra wet grip feel
};

constexpr Archetype kArchetypes[] = {
    //                    name          lineW apex brkAg crnM brkG drft  nit  flsh pass  ram  drftB def  wetB
    { ArchetypeId::Technician, "Technician", 1.00f,  0, 0.90f, 1.00f, 2.2f, 1.00f, 0.95f, 2.2f, 0.9f, 0.00f, 0.35f, 0.25f, 0.02f },
    { ArchetypeId::Maniac,     "Maniac",     0.92f,  3, 1.08f, 1.04f, 3.6f, 0.88f, 1.25f, 1.2f, 0.5f, 0.35f, 0.30f, 0.15f, 0.00f },
    { ArchetypeId::Bully,      "Bully",      0.86f,  1, 0.98f, 1.00f, 2.8f, 0.95f, 1.05f, 1.0f, 0.4f, 1.00f, 0.25f, 0.85f, 0.00f },
    { ArchetypeId::Hunter,     "Hunter",     0.96f,  0, 0.93f, 1.01f, 2.4f, 0.98f, 1.15f, 1.8f, 0.7f, 0.10f, 1.00f, 0.30f, 0.02f },
    { ArchetypeId::Drifter,    "Drifter",    0.90f, -2, 0.96f, 1.02f, 2.6f, 0.72f, 1.00f, 1.9f, 0.8f, 0.10f, 0.20f, 0.15f, 0.01f },
    { ArchetypeId::Strategist, "Strategist", 0.98f,  0, 0.88f, 0.99f, 2.1f, 1.02f, 0.85f, 2.8f, 1.0f, 0.00f, 0.45f, 0.95f, 0.05f },
};

/* ---------------------------------------------------------------------------
 * Full-track corridor map & racing line optimizer
 * ------------------------------------------------------------------------- */
struct Interval
{
    float lo, hi;
};

struct TrackNode
{
    float cx, cy, cz;       // center in world metres
    float tx, tz;           // unit forward tangent in race direction
    float rx, rz;           // unit right vector (+lateral matches car+0x7b8)
    float segLen;           // distance from this node to next node in race direction
    float safeLeft;         // safe left bound (positive metres from center)
    float safeRight;        // safe right bound (positive metres from center)
    float wallLeft;         // collision wall left distance
    float wallRight;        // collision wall right distance
    float optLat;           // optimized minimum-curvature / shortest-path lateral offset
    float altLat;           // alternate branch / wide offset for variety & splits
    float optCurv;          // multi-scale curvature (1/m) along the optimized line
    float rawCurv;          // raw centerline curvature (1/m)
    float crest;            // vertical crest severity (0..1)
    float swerve = 1e9f;    // m/s: the most from which the line can still change sides between two things in the road
    bool hasSplit;
    bool hasObject = false; // something stands in the road here
    std::vector<Interval> staticBlocks;  // blocked lateral intervals (obstacles + road gaps)
    std::vector<Interval> freeGaps;      // drivable free gaps inside [-safeLeft, +safeRight]
};

struct TrackMap
{
    bool valid = false;
    x86::reg32 nodeBase = 0;
    x86::sreg32 nodeCount = 0;
    x86::reg32 trackId = 0;
    bool backward = false;
    bool cased = false;             // cases stand in the road (ground.txt): the opponents weave through them
    int dir = 1;                    // +1 forward, -1 backward
    float rightSign = 1.0f;         // sign relating (-tz, tx) to +lateral (car+0x7b8)
    bool rightSignVerified = false;
    std::vector<TrackNode> nodes;

    int wrap(int i) const
    {
        const int n = int(nodeCount);
        i %= n;
        return i < 0 ? i + n : i;
    }

    int step(int node, int delta) const
    {
        return wrap(node + delta * dir);
    }
};

TrackMap s_track;

float readNodeFixed(win32::WinApplication* app, x86::reg32 base, int idx, x86::reg32 offset)
{
    return float(x86::sreg32(app->getMemory<x86::reg32>(base + x86::reg32(idx) * kNodeSize + offset))) / 65536.0f;
}

std::vector<Interval> mergeIntervals(std::vector<Interval> list)
{
    if (list.size() <= 1)
        return list;
    std::sort(list.begin(), list.end(), [](const Interval& a, const Interval& b) { return a.lo < b.lo; });
    std::vector<Interval> out;
    out.push_back(list[0]);
    for (size_t i = 1; i < list.size(); ++i)
    {
        if (list[i].lo <= out.back().hi + 0.05f)
            out.back().hi = SDL_max(out.back().hi, list[i].hi);
        else
            out.push_back(list[i]);
    }
    return out;
}

std::vector<Interval> subtractIntervals(float lo, float hi, const std::vector<Interval>& blocks)
{
    std::vector<Interval> gaps;
    if (!(hi > lo))
        return gaps;
    float cur = lo;
    for (const Interval& b : blocks)
    {
        if (b.hi <= cur)
            continue;
        if (b.lo >= hi)
            break;
        if (b.lo > cur + 0.1f)
            gaps.push_back({ cur, b.lo });
        cur = SDL_max(cur, b.hi);
    }
    if (hi > cur + 0.1f)
        gaps.push_back({ cur, hi });
    return gaps;
}

/* Pick the drivable gap containing `refLat` (with padding `pad`), or the
 * closest gap wide enough for the car; falls back to the widest gap. */
float clampToFreeGap(const TrackNode& node, float desired, float refLat, float pad, bool* jumpedSplit = nullptr)
{
    if (jumpedSplit)
        *jumpedSplit = false;
    float bestLat = desired;
    float bestDist = 1e18f;
    float bestWideLat = 0.0f;
    float widest = -1.0f;
    for (const Interval& g : node.freeGaps)
    {
        const float w = g.hi - g.lo;
        if (w > widest)
        {
            widest = w;
            bestWideLat = 0.5f * (g.lo + g.hi);
        }
        const float lo = g.lo + pad;
        const float hi = g.hi - pad;
        if (hi < lo)
            continue;
        const float clamped = SDL_clamp(desired, lo, hi);
        // Prefer the gap that is continuous with refLat
        const float refPenalty = (refLat >= g.lo - 0.5f && refLat <= g.hi + 0.5f) ? 0.0f : 4.0f;
        const float d = SDL_fabsf(clamped - desired) + refPenalty * 0.5f + SDL_fabsf(clamped - refLat) * 0.15f;
        if (d < bestDist)
        {
            bestDist = d;
            bestLat = clamped;
        }
    }
    if (bestDist < 1e17f)
        return bestLat;
    if (widest > 0.0f)
        return bestWideLat;
    return SDL_clamp(desired, -node.safeLeft, node.safeRight);
}

/* Clamp a target point to the single best gap without penalty bias, used for
 * alternate branch construction. */
float clampToSpecificGap(const Interval& g, float desired, float pad)
{
    const float lo = g.lo + pad;
    const float hi = g.hi - pad;
    if (hi >= lo)
        return SDL_clamp(desired, lo, hi);
    return 0.5f * (g.lo + g.hi);
}

float pointCurvature(float ax, float az, float bx, float bz, float cx, float cz)
{
    const float d1x = bx - ax, d1z = bz - az;
    const float d2x = cx - bx, d2z = cz - bz;
    const float d3x = cx - ax, d3z = cz - az;
    const float l1 = std::sqrt(d1x * d1x + d1z * d1z);
    const float l2 = std::sqrt(d2x * d2x + d2z * d2z);
    const float l3 = std::sqrt(d3x * d3x + d3z * d3z);
    if (l1 < 0.2f || l2 < 0.2f || l3 < 0.2f)
        return 0.0f;
    // Signed area * 2 / (l1 * l2 * l3) = Menger curvature (1 / radius)
    const float cross = std::fabs(d1x * d2z - d1z * d2x);
    return (2.0f * cross) / (l1 * l2 * l3);
}

void buildTrackMap(win32::WinApplication* app, x86::reg32 sampleCar)
{
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    const x86::sreg32 count = x86::sreg32(app->getMemory<x86::reg32>(kNodeCount));
    const x86::reg32 trackId = app->getMemory<x86::reg32>(kTrackId);
    const bool backward = app->getMemory<x86::reg32>(kBackward) != 0;

    if (base < 0x400000 || base >= 0x11000000 || count < 8 || count > 50000)
    {
        s_track.valid = false;
        return;
    }
    if (s_track.valid && s_track.nodeBase == base && s_track.nodeCount == count && s_track.trackId == trackId
        && s_track.backward == backward)
    {
        // One-time runtime verification of +lateral sign against car+0x7b8
        if (!s_track.rightSignVerified && sampleCar)
        {
            const x86::sreg32 cn = x86::sreg32(app->getMemory<x86::reg32>(sampleCar + kCarNode));
            const float carLat = app->getMemory<float>(sampleCar + kCarCurLat);
            if (cn >= 0 && cn < count && SDL_fabsf(carLat) > 1.5f)
            {
                const TrackNode& tn = s_track.nodes[size_t(cn)];
                const float dx = app->getMemory<float>(sampleCar + kCarPos) - tn.cx;
                const float dz = app->getMemory<float>(sampleCar + kCarPos + 8) - tn.cz;
                const float proj = dx * tn.rx + dz * tn.rz;
                if (SDL_fabsf(proj) > 1.0f)
                {
                    if ((proj > 0.0f) != (carLat > 0.0f))
                    {
                        s_track.rightSign = -s_track.rightSign;
                        for (TrackNode& n : s_track.nodes)
                        {
                            n.rx = -n.rx;
                            n.rz = -n.rz;
                        }
                        if (brainTracing())
                            SDL_Log("[BRAIN] flipped road rightSign to %.0f to match car+0x7b8", double(s_track.rightSign));
                    }
                    s_track.rightSignVerified = true;
                }
            }
        }
        return;
    }

    s_track = TrackMap();
    s_track.nodeBase = base;
    s_track.nodeCount = count;
    s_track.trackId = trackId;
    s_track.backward = backward;
    s_track.dir = backward ? -1 : 1;
    s_track.cased = groundCased(app);
    // Determine initial handedness from sampleCar if available:
    // In XZ, car forward = (fx, fz), car right = (rx, rz).
    // If right == (-fz, fx), cross = fx*rz - fz*rx = +1; if right == (fz, -fx), cross = -1.
    s_track.rightSign = 1.0f;
    if (sampleCar)
    {
        const float fx = app->getMemory<float>(sampleCar + kCarForward);
        const float fz = app->getMemory<float>(sampleCar + kCarForward + 8);
        const float rx = app->getMemory<float>(sampleCar + kCarRight);
        const float rz = app->getMemory<float>(sampleCar + kCarRight + 8);
        const float cross = fx * rz - fz * rx;
        if (SDL_fabsf(cross) > 0.25f)
            s_track.rightSign = cross >= 0.0f ? 1.0f : -1.0f;
    }

    const int n = int(count);
    s_track.nodes.resize(size_t(n));

    // Pass 1: Read node positions, paved bounds, wall bounds, tangents, right vectors, split masks
    for (int i = 0; i < n; ++i)
    {
        TrackNode& tn = s_track.nodes[size_t(i)];
        const x86::reg32 rec = base + x86::reg32(i) * kNodeSize;
        tn.cx = readNodeFixed(app, base, i, 0);
        tn.cy = readNodeFixed(app, base, i, 4);
        tn.cz = readNodeFixed(app, base, i, 8);
        tn.wallLeft = SDL_max(0.0f, groundRoadWall(app, base + x86::reg32(i) * 0x24, false));
        tn.wallRight = SDL_max(0.0f, groundRoadWall(app, base + x86::reg32(i) * 0x24, true));

        const unsigned b13 = app->getMemory<x86::reg8>(rec + 0x13);
        const unsigned b17 = app->getMemory<x86::reg8>(rec + 0x17);
        const unsigned b1b = app->getMemory<x86::reg8>(rec + 0x1b);
        const float pavedLeft = float((b13 >> 4) & 0xf) * float(b17) * 0.5f;
        const float pavedRight = float(b13 & 0xf) * float(b1b) * 0.5f;

        if (pavedLeft + pavedRight > 2.0f)
        {
            // Keep strictly inside paved asphalt (+ tiny 0.4 m curb allowance),
            // and never wander into ±30 m intersection walls or shoulders.
            tn.safeLeft = SDL_min(pavedLeft + 0.4f, SDL_max(0.0f, tn.wallLeft - 1.0f));
            tn.safeRight = SDL_min(pavedRight + 0.4f, SDL_max(0.0f, tn.wallRight - 1.0f));
        }
        else
        {
            tn.safeLeft = SDL_max(0.0f, tn.wallLeft - 1.5f);
            tn.safeRight = SDL_max(0.0f, tn.wallRight - 1.5f);
        }
    }

    // Pass 2: Forward tangents, segment lengths, right vectors, split masks
    for (int i = 0; i < n; ++i)
    {
        TrackNode& tn = s_track.nodes[size_t(i)];
        const int next = s_track.step(i, 1);
        const TrackNode& nx = s_track.nodes[size_t(next)];
        const float dx = nx.cx - tn.cx;
        const float dz = nx.cz - tn.cz;
        const float dy = nx.cy - tn.cy;
        const float len2d = std::sqrt(dx * dx + dz * dz);
        tn.segLen = std::sqrt(dx * dx + dy * dy + dz * dz);
        if (len2d > 0.05f)
        {
            tn.tx = dx / len2d;
            tn.tz = dz / len2d;
        }
        else
        {
            const int prev = s_track.step(i, -1);
            const TrackNode& pv = s_track.nodes[size_t(prev)];
            const float pdx = tn.cx - pv.cx, pdz = tn.cz - pv.cz;
            const float plen = std::sqrt(pdx * pdx + pdz * pdz);
            tn.tx = plen > 0.05f ? pdx / plen : 0.0f;
            tn.tz = plen > 0.05f ? pdz / plen : 1.0f;
        }
        tn.rx = s_track.rightSign * (-tn.tz);
        tn.rz = s_track.rightSign * tn.tx;

        // Carve split-road mask gaps (u16 at record+0xc)
        const x86::reg32 rec = base + x86::reg32(i) * kNodeSize;
        const unsigned mask = app->getMemory<x86::reg16>(rec + 0xc);
        int lo = 16, hi = -1;
        for (int b = 0; b < 16; ++b)
        {
            if ((mask >> b) & 1u)
            {
                lo = SDL_min(lo, b);
                hi = SDL_max(hi, b);
            }
        }
        if (hi >= lo)
        {
            const unsigned run = ((2u << hi) - 1u) & ~((1u << lo) - 1u);
            if ((mask & run) != run)
            {
                tn.hasSplit = true;
                const float sliceW = (tn.wallLeft + tn.wallRight) / float(hi - lo + 1);
                if (sliceW > 0.4f)
                {
                    int b = lo;
                    while (b <= hi)
                    {
                        if ((mask >> b) & 1u)
                        {
                            ++b;
                            continue;
                        }
                        int end = b;
                        while (end + 1 <= hi && !((mask >> (end + 1)) & 1u))
                            ++end;
                        // Higher bit index is left edge (-wallLeft), lower bit index is right edge (+wallRight)
                        const float gLo = -tn.wallLeft + float(hi - end) * sliceW;
                        const float gHi = -tn.wallLeft + float(hi - b + 1) * sliceW;
                        tn.staticBlocks.push_back({ gLo, gHi });
                        b = end + 1;
                    }
                }
            }
        }
    }

    // Wait: if backward, swap left/right semantics in safeLeft/safeRight? No,
    // wallLeft/wallRight in the .col file are defined relative to the forward
    // node frame.  If we flipped tx/tz (dir=-1), rx/rz flipped too.  Make sure
    // lateral intervals stay consistent: when dir==-1, swap safeLeft/safeRight
    // and negate any staticBlocks extracted from the forward mask!
    if (backward)
    {
        for (TrackNode& tn : s_track.nodes)
        {
            std::swap(tn.safeLeft, tn.safeRight);
            std::swap(tn.wallLeft, tn.wallRight);
            for (Interval& iv : tn.staticBlocks)
            {
                const float nLo = -iv.hi, nHi = -iv.lo;
                iv.lo = nLo;
                iv.hi = nHi;
            }
        }
    }

    // Pass 3: Scan ALL track blocks for static HardObjects and project each
    // object across ALL overlapping nodes (not just one nearest node!).
    const x86::reg32 lastBlock = app->getMemory<x86::reg32>(kLastBlock);
    const x86::reg32 totalBlocks = (lastBlock < 4095) ? lastBlock + 1 : 0;
    int totalObstaclesProjected = 0;
    if (totalBlocks > 0)
    {
        // Build a lightweight spatial hash of track nodes? With n <= 2000,
        // checking nearest node with a simple stride-4 prepass is fast (< 1 ms once per track).
        HardObject objs[64];
        for (x86::reg32 b = 0; b < totalBlocks; ++b)
        {
            const int cnt = hardObjects(app, kBlocks + b * kBlockSize, objs, 64);
            for (int q = 0; q < cnt; ++q)
            {
                const HardObject& h = objs[q];
                // Quick coarse nearest node search
                int bestNode = -1;
                float bestD2 = 1e18f;
                for (int i = 0; i < n; i += 4)
                {
                    const TrackNode& tn = s_track.nodes[size_t(i)];
                    const float dx = h.x - tn.cx, dz = h.z - tn.cz;
                    const float d2 = dx * dx + dz * dz;
                    if (d2 < bestD2)
                    {
                        bestD2 = d2;
                        bestNode = i;
                    }
                }
                if (bestNode < 0)
                    continue;
                // Refine locally
                for (int k = -4; k <= 4; ++k)
                {
                    const int i = s_track.wrap(bestNode + k);
                    const TrackNode& tn = s_track.nodes[size_t(i)];
                    const float dx = h.x - tn.cx, dz = h.z - tn.cz;
                    const float d2 = dx * dx + dz * dz;
                    if (d2 < bestD2)
                    {
                        bestD2 = d2;
                        bestNode = i;
                    }
                }
                const TrackNode& center = s_track.nodes[size_t(bestNode)];
                const float maxRoad = SDL_max(center.wallLeft, center.wallRight) + 4.0f;
                if (std::sqrt(bestD2) > h.radius + maxRoad)
                    continue;

                // Determine longitudinal span along the road (in nodes)
                const float reach = h.radius + 2.5f;
                const int spanNodes = SDL_clamp(int(std::ceil(reach / 4.5f)) + 1, 2, 16);
                for (int d = -spanNodes; d <= spanNodes; ++d)
                {
                    const int ni = s_track.wrap(bestNode + d);
                    TrackNode& tn = s_track.nodes[size_t(ni)];
                    const float rx = tn.rx, rz = tn.rz;
                    const float tx = tn.tx, tz = tn.tz;
                    const float baseAlong = (h.x - tn.cx) * tx + (h.z - tn.cz) * tz;
                    const float baseLat = (h.x - tn.cx) * rx + (h.z - tn.cz) * rz;

                    float aMin = -h.radius, aMax = h.radius;
                    float lMin = -h.radius, lMax = h.radius;
                    if (h.points > 1 && h.outline)
                    {
                        aMin = 1e9f; aMax = -1e9f;
                        lMin = 1e9f; lMax = -1e9f;
                        for (int v = 0; v < h.points; ++v)
                        {
                            const float vx = h.outline[2 * v], vz = h.outline[2 * v + 1];
                            const float a = vx * tx + vz * tz;
                            const float l = vx * rx + vz * rz;
                            aMin = SDL_min(aMin, a); aMax = SDL_max(aMax, a);
                            lMin = SDL_min(lMin, l); lMax = SDL_max(lMax, l);
                        }
                    }
                    // Does this object actually overlap this node's longitudinal slice?
                    if (baseAlong + aMax < -3.5f || baseAlong + aMin > 3.5f)
                        continue;
                    const float ivLo = baseLat + lMin;
                    const float ivHi = baseLat + lMax;
                    if (ivHi < -tn.safeLeft - 0.5f || ivLo > tn.safeRight + 0.5f)
                        continue;
                    tn.staticBlocks.push_back({ ivLo, ivHi });
                    tn.hasObject = true;
                    ++totalObstaclesProjected;
                }
            }
        }
    }

    // Pass 4: Merge static blocks and compute free drivable gaps at every node
    for (int i = 0; i < n; ++i)
    {
        TrackNode& tn = s_track.nodes[size_t(i)];
        tn.staticBlocks = mergeIntervals(std::move(tn.staticBlocks));
        tn.freeGaps = subtractIntervals(-tn.safeLeft, tn.safeRight, tn.staticBlocks);
        tn.optLat = clampToFreeGap(tn, 0.0f, 0.0f, 1.4f);
        tn.altLat = tn.optLat;
    }

    // Pass 5: Minimum-curvature + shortest-path elastic-band optimizer (closed loop)
    // Combines string-pulling (dead-straight S-bend lines) and cubic-spline
    // macro smoothing (wide entry -> apex -> wide exit C-curves).
    constexpr float kCarPad = 1.9f;  // ~half car width (1.0m) + 0.9m wall safety margin
    constexpr int kPasses = 110;
    auto worldPt = [&](int idx, float lat, float& ox, float& oz) {
        const TrackNode& tn = s_track.nodes[size_t(idx)];
        ox = tn.cx + lat * tn.rx;
        oz = tn.cz + lat * tn.rz;
    };

    for (int pass = 0; pass < kPasses; ++pass)
    {
        const float omega = (pass < 40) ? 0.55f : 0.40f;
        for (int i = 0; i < n; ++i)
        {
            TrackNode& tn = s_track.nodes[size_t(i)];
            const int pm1 = s_track.step(i, -1);
            const int pp1 = s_track.step(i, +1);
            const int pm3 = s_track.step(i, -3);
            const int pp3 = s_track.step(i, +3);
            const int pm6 = s_track.step(i, -6);
            const int pp6 = s_track.step(i, +6);

            float xM1, zM1, xP1, zP1, xM3, zM3, xP3, zP3, xM6, zM6, xP6, zP6;
            worldPt(pm1, s_track.nodes[size_t(pm1)].optLat, xM1, zM1);
            worldPt(pp1, s_track.nodes[size_t(pp1)].optLat, xP1, zP1);
            worldPt(pm3, s_track.nodes[size_t(pm3)].optLat, xM3, zM3);
            worldPt(pp3, s_track.nodes[size_t(pp3)].optLat, xP3, zP3);
            worldPt(pm6, s_track.nodes[size_t(pm6)].optLat, xM6, zM6);
            worldPt(pp6, s_track.nodes[size_t(pp6)].optLat, xP6, zP6);

            // Shortest-path string pull (straightens S-curves & chicanes)
            const float sx = 0.5f * (xM1 + xP1);
            const float sz = 0.5f * (zM1 + zP1);
            // Macro cubic-spline curvature minimizer (creates outside-inside-outside C-curves)
            const float mx = (2.0f / 3.0f) * (xM3 + xP3) - (1.0f / 6.0f) * (xM6 + xP6);
            const float mz = (2.0f / 3.0f) * (zM3 + zP3) - (1.0f / 6.0f) * (zM6 + zP6);

            const float tx = 0.52f * sx + 0.48f * mx;
            const float tz = 0.52f * sz + 0.48f * mz;
            const float rawLat = (tx - tn.cx) * tn.rx + (tz - tn.cz) * tn.rz;

            const float ref = 0.5f * (s_track.nodes[size_t(pm1)].optLat + s_track.nodes[size_t(pp1)].optLat);
            const float blended = tn.optLat + omega * (rawLat - tn.optLat);
            tn.optLat = clampToFreeGap(tn, blended, ref, kCarPad);
        }
    }

    // Pass 6: Build alternate branch line (takes the other side of wide splits)
    for (int i = 0; i < n; ++i)
    {
        const TrackNode& tn = s_track.nodes[size_t(i)];
        float alt = tn.optLat;
        if (tn.freeGaps.size() >= 2)
        {
            for (const Interval& g : tn.freeGaps)
            {
                if (g.hi - g.lo < 3.6f)
                    continue;
                if (tn.optLat < g.lo - 0.3f || tn.optLat > g.hi + 0.3f)
                {
                    alt = clampToSpecificGap(g, 0.5f * (g.lo + g.hi), 1.6f);
                    break;
                }
            }
        }
        s_track.nodes[size_t(i)].altLat = alt;
    }

    // Pass 7: Multi-scale curvature & crest severity along the actual racing line
    for (int i = 0; i < n; ++i)
    {
        TrackNode& tn = s_track.nodes[size_t(i)];
        auto getOpt = [&](int k, float& ox, float& oz) {
            const int idx = s_track.step(i, k);
            worldPt(idx, s_track.nodes[size_t(idx)].optLat, ox, oz);
        };
        float x0, z0, xA, zA, xB, zB;
        getOpt(0, x0, z0);

        // Medium 3-node (~18m), 5-node (~30m), and macro 8-node (~48m) curvature
        getOpt(-3, xA, zA); getOpt(+3, xB, zB);
        const float k3 = pointCurvature(xA, zA, x0, z0, xB, zB);
        getOpt(-5, xA, zA); getOpt(+5, xB, zB);
        const float k5 = pointCurvature(xA, zA, x0, z0, xB, zB);
        getOpt(-8, xA, zA); getOpt(+8, xB, zB);
        const float k8 = pointCurvature(xA, zA, x0, z0, xB, zB);
        tn.optCurv = SDL_max(k3 * 0.80f, SDL_max(k5, k8 * 0.90f));

        // Raw centerline curvature (used to detect straight stretches vs bends)
        const int rm = s_track.step(i, -3), rp = s_track.step(i, +3);
        const TrackNode& nm = s_track.nodes[size_t(rm)];
        const TrackNode& np = s_track.nodes[size_t(rp)];
        tn.rawCurv = pointCurvature(nm.cx, nm.cz, tn.cx, tn.cz, np.cx, np.cz);

        // Vertical crest drop detection (second derivative of y < 0 = crest)
        const float yCurv = (nm.cy - 2.0f * tn.cy + np.cy) / SDL_max(1.0f, 36.0f * 9.0f);
        tn.crest = yCurv < -0.0020f ? SDL_clamp((-yCurv - 0.0020f) * 220.0f, 0.0f, 1.0f) : 0.0f;
    }

    // Single 3-node moving average pass over optCurv to suppress single-vertex polygon kinks
    std::vector<float> smoothCurv(size_t(n), 0.0f);
    for (int i = 0; i < n; ++i)
    {
        const float cPrev = s_track.nodes[size_t(s_track.step(i, -1))].optCurv;
        const float cCurr = s_track.nodes[size_t(i)].optCurv;
        const float cNext = s_track.nodes[size_t(s_track.step(i, +1))].optCurv;
        smoothCurv[size_t(i)] = 0.25f * cPrev + 0.50f * cCurr + 0.25f * cNext;
    }
    for (int i = 0; i < n; ++i)
        s_track.nodes[size_t(i)].optCurv = smoothCurv[size_t(i)];

    // Pass 8: one thing in the road passed on one side and the next on the other (the cases in Raceway #5's warehouse): how
    // fast that can be done.  The line's curvature is taken over too long a stretch to say so.
    constexpr float kSwerveGrip = 8.0f, kSwerveLeast = 0.5f, kSwerveCar = 5.0f;   // m/s2 across; m the lane moves at least; a car's length
    auto laneAt = [&](const TrackNode& tn) {
        Interval lane{ tn.optLat, tn.optLat };
        float nearest = 1e18f;
        for (const Interval& g : tn.freeGaps)
        {
            const float off = SDL_max(0.0f, SDL_max(g.lo - tn.optLat, tn.optLat - g.hi));
            if (off >= nearest || g.hi - g.lo < 1.8f)
                continue;
            nearest = off;
            const float middle = 0.5f * (g.lo + g.hi), play = SDL_max(0.0f, 0.5f * (g.hi - g.lo) - kCarPad);
            lane = { middle - play, middle + play };
        }
        return lane;
    };
    for (int i = 0; i < n; ++i)
    {
        if (!s_track.cased || !s_track.nodes[size_t(i)].hasObject)
            continue;
        const Interval from = laneAt(s_track.nodes[size_t(i)]);
        float along = s_track.nodes[size_t(i)].segLen;
        for (int k = 1; k <= 10; ++k)
        {
            const int j = s_track.step(i, k);
            const TrackNode& next = s_track.nodes[size_t(j)];
            if (next.hasObject)
            {
                const Interval to = laneAt(next);
                const float across = SDL_max(to.lo - from.hi, from.lo - to.hi);
                if (across > kSwerveLeast)
                {
                    const float most = SDL_max(along - kSwerveCar, 4.0f) / (2.0f * std::sqrt(across / kSwerveGrip));
                    for (int q = -1; q < k; ++q)
                    {
                        float& swerve = s_track.nodes[size_t(s_track.step(i, q))].swerve;
                        swerve = SDL_min(swerve, most);
                    }
                }
            }
            along += next.segLen;
        }
    }

    s_track.valid = true;
    int swerves = 0;
    for (const TrackNode& tn : s_track.nodes)
        swerves += tn.swerve < 1e8f;
    SDL_Log("[BRAIN] built track map for track %u%s: %d nodes, %d obstacle projections, %d nodes of swerves",
            unsigned(trackId), backward ? " (backward)" : "", n, totalObstaclesProjected, swerves);
}

/* ---------------------------------------------------------------------------
 * Per-opponent runtime state
 * ------------------------------------------------------------------------- */
struct BrainState
{
    bool assigned = false;
    ArchetypeId archetype = ArchetypeId::Technician;
    float straightLaneBias = 0.0f;  // -0.35 .. +0.35 fraction of road half-width
    bool preferAltFork = false;     // takes alternate side of wide splits
    float targetLat = 0.0f;         // smoothed lateral target (m)
    float vTarget = 0.0f;           // planned target speed (m/s)
    float avoidChosen = 1e9f;       // hysteresis lane for active dodge
    x86::sreg32 avoidHoldUntil = -1;
    x86::sreg32 ramCooldownUntil = -1;
    x86::sreg32 lastTick = -1;
    x86::sreg32 lastLogTick = -1;
    float prevHeadingErr = 0.0f;
    bool prevKnown = false;
};

BrainState s_brain[kMaxCars];
x86::sreg32 s_lastGlobalClock = -1;
bool s_shuffledThisRace = false;

void shufflePersonalities(win32::WinApplication* app)
{
    // Balanced shuffled bag so every race gets genuine variety across slots
    constexpr int kArchCount = int(ArchetypeId::Count);
    std::array<ArchetypeId, kMaxCars> bag{};
    for (int i = 0; i < kMaxCars; ++i)
        bag[size_t(i)] = ArchetypeId(i % kArchCount);
    for (int i = kMaxCars - 1; i > 0; --i)
    {
        const int j = SDL_rand(i + 1);
        std::swap(bag[size_t(i)], bag[size_t(j)]);
    }
    for (int i = 0; i < kMaxCars; ++i)
    {
        BrainState& b = s_brain[i];
        b = BrainState();
        b.assigned = true;
        b.archetype = bag[size_t(i)];
        b.straightLaneBias = (SDL_randf() * 2.0f - 1.0f) * 0.35f;
        b.preferAltFork = (SDL_rand(100) < 40);
    }
    // A boss of the career drives his own way (native_career_race.cpp).
    if (const char* name = careerArchetype())
        for (int a = 0; a < kArchCount; ++a)
            if (SDL_strcmp(kArchetypes[a].name, name) == 0)
                for (BrainState& b : s_brain)
                    b.archetype = ArchetypeId(a);
    s_shuffledThisRace = true;
    const BrainTune& tune = brainTune();
    SDL_Log("[BRAIN] race start: difficulty=%.2f grip=%.2f brake=%.2f pull=%.2f react=%.2f floor=%.1f nitro=%.1f stiff=%.2f",
            double(aiDifficulty(app)), double(tune.gripScale), double(tune.brakeScale), double(tune.pullScale),
            double(tune.reactScale), double(tune.cornerFloor), double(tune.nitroFillOverride),
            double(tune.tireStiffScale));
    const x86::reg32 count = SDL_min(app->getMemory<x86::reg32>(kCarsInRace), x86::reg32(kMaxCars));
    for (x86::reg32 i = 0; i < count; ++i)
    {
        const x86::reg32 c = kCars + i * kCarSize;
        if (app->getMemory<x86::reg8>(c + kCarFlags) & kFlagRacer)
            SDL_Log("[BRAIN] car %u personality: %s (bias %+.2f, altFork %d)",
                    unsigned(i), kArchetypes[int(s_brain[i].archetype)].name,
                    double(s_brain[i].straightLaneBias), int(s_brain[i].preferAltFork));
    }
}

bool isPlayerCar(win32::WinApplication* app, x86::reg32 car)
{
    const x86::sreg32 players = x86::sreg32(app->getMemory<x86::reg32>(kPlayersRacing));
    for (x86::sreg32 p = 0; p < players && p < 2; ++p)
        if (app->getMemory<x86::reg32>(kPlayerCars + x86::reg32(p) * 4) == car)
            return true;
    return false;
}

std::string carBodyFolder(win32::WinApplication* app, x86::reg32 car)
{
    std::string out;
    for (x86::reg32 k = 0; k < 24; ++k)
    {
        const char c = char(app->getMemory<x86::reg8>(car + kCarFolder + k));
        if (c == '\0')
            break;
        if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'z') && !(c >= 'A' && c <= 'Z') && c != '_' && c != '-')
            return std::string();
        out += c;
    }
    return out;
}

struct ClampedHandling
{
    CarHandling h;
    float turningCircle;
};

ClampedHandling safeHandling(win32::WinApplication* app, x86::reg32 car)
{
    ClampedHandling out;
    const std::string body = carBodyFolder(app, car);
    const CarHandling& raw = carHandling(body);
    if (raw.known)
    {
        out.h.known = true;
        out.h.grip = SDL_clamp(raw.grip, 2.0f, 5.5f);
        out.h.downforce = SDL_clamp(raw.downforce, 0.0f, 0.02f);
        // Protect against mod cars with impossible values (e.g., 63im brake=56.1)
        out.h.brake = SDL_clamp(raw.brake, 6.0f, 22.0f);
        out.turningCircle = (raw.turningCircle > 3.0f && raw.turningCircle < 25.0f)
                                ? SDL_clamp(raw.turningCircle, 6.0f, 18.0f)
                                : 10.5f;
    }
    else
    {
        out.h.known = true;
        out.h.grip = 3.2f;
        out.h.downforce = 0.002f;
        out.h.brake = 10.5f;
        out.turningCircle = 10.5f;
    }
    return out;
}

/* Read the car's REAL AI ACC table entry (car+0x528 + 0x2ec, 112 floats by m/s).
 * Returns 0 at/above the car's real top speed so real top speed is strictly respected. */
float realEngineAccel(win32::WinApplication* app, x86::reg32 car, float speed)
{
    const x86::reg32 table = app->getMemory<x86::reg32>(car + kCarDataTable);
    if (table < 0x400000 || table >= 0x11000000)
        return 6.0f;
    int idx = int(std::floor(SDL_max(0.0f, speed)));
    if (idx > 0x6f)
        idx = 0x6f;
    return SDL_max(0.0f, app->getMemory<float>(table + 0x2ec + x86::reg32(idx) * 4));
}

/* ---------------------------------------------------------------------------
 * Tactical desired lane + dynamic corridor obstacle/vehicle avoidance
 * ------------------------------------------------------------------------- */
struct AvoidResult
{
    float targetLat;
    float trafficSpeedCap;  // 1e9 if unobstructed
    bool combatActive;
};

AvoidResult planCorridorLane(win32::WinApplication* app, x86::reg32 car, int self, int node,
                             float speed, BrainState& bs, const Archetype& arch,
                             const SkillParams& skill, x86::sreg32 tick)
{
    AvoidResult res{ 0.0f, 1e9f, false };
    const TrackNode& cur = s_track.nodes[size_t(node)];
    const float halfW = SDL_clamp(app->getMemory<float>(car + kCarHalfWidth), 0.75f, 1.4f);

    // Phase-shifted racing line lookup (late brakers turn in late, drifters early)
    const int phaseNode = s_track.step(node, arch.apexPhase);
    const TrackNode& ptn = s_track.nodes[size_t(phaseNode)];

    // Base optimal vs alternate line (for wide splits)
    const bool useAlt = bs.preferAltFork && std::fabs(ptn.altLat - ptn.optLat) > 2.5f;
    const float optRef = useAlt ? ptn.altLat : ptn.optLat;

    // Fade straight-line personal bias to 0 as curvature climbs into a turn
    const float bendFade = 1.0f - SDL_clamp(cur.optCurv / 0.008f, 0.0f, 1.0f);
    const float roadCenter = 0.5f * (cur.safeRight - cur.safeLeft);
    const float halfSpan = SDL_max(0.5f, 0.5f * (cur.safeLeft + cur.safeRight) - halfW - 1.2f);
    const float biasLat = roadCenter + bs.straightLaneBias * halfSpan * bendFade;

    const float lineMix = SDL_clamp(skill.lineSkill * arch.lineWeight, 0.2f, 1.0f);
    float desired = biasLat + (optRef - biasLat) * lineMix;

    // World frame of this car
    const float px = app->getMemory<float>(car + kCarPos);
    const float pz = app->getMemory<float>(car + kCarPos + 8);
    const float fx = app->getMemory<float>(car + kCarForward);
    const float fz = app->getMemory<float>(car + kCarForward + 8);
    const float flen = SDL_max(1e-3f, std::sqrt(fx * fx + fz * fz));
    const float ufx = fx / flen, ufz = fz / flen;
    const float curLat = (px - cur.cx) * cur.rx + (pz - cur.cz) * cur.rz;
    const float vFwd = app->getMemory<float>(car + kCarFwdVel);

    // Build list of hard static obstacles (from TrackMap + learned hazards) ahead
    const float lookDist = SDL_clamp(speed * 2.5f, 35.0f, 165.0f);
    const int n = int(s_track.nodeCount);
    const int maxSteps = SDL_min(n / 2, 42);

    struct BlockItem
    {
        float lo, hi, along, theirSpeed;
        bool isCar;
    };
    BlockItem blocks[64];
    int blockCount = 0;

    float walked = 0.0f;
    for (int s = 0; s < maxSteps && walked <= lookDist && blockCount < 48; ++s)
    {
        const int idx = s_track.step(node, s);
        const TrackNode& tn = s_track.nodes[size_t(idx)];
        for (const Interval& iv : tn.staticBlocks)
        {
            if (blockCount >= 48)
                break;
            // Weight closer obstacles more strictly; don't let distant split masks jump prematurely
            if (walked < lookDist)
                blocks[blockCount++] = { iv.lo - halfW - 0.8f, iv.hi + halfW + 0.8f, walked, 0.0f, false };
        }
        walked += tn.segLen;
    }

    // Runtime-learned collision-mesh hazards
    BrainHazard hazards[16];
    const int hzCount = aiLearnedHazards(app, hazards, 16);
    for (int q = 0; q < hzCount && blockCount < 52; ++q)
    {
        const float dx = hazards[q].x - px, dz = hazards[q].z - pz;
        const float along = dx * ufx + dz * ufz;
        if (along < -2.0f || along > lookDist)
            continue;
        const float lat = (hazards[q].x - cur.cx) * cur.rx + (hazards[q].z - cur.cz) * cur.rz;
        const float pad = hazards[q].radius + halfW + 0.7f;
        blocks[blockCount++] = { lat - pad, lat + pad, SDL_max(0.0f, along), 0.0f, false };
    }

    // Vehicle interaction: drafting, ramming, blocking, defensive inside hold, avoidance
    const int carsCount = SDL_clamp(int(app->getMemory<x86::reg32>(kCarsInRace)), 8, kMaxCars);
    const float combat = skill.combatSkill;
    bool skipAvoidForCar[kMaxCars] = {};

    const bool safeForCombat = cur.optCurv < 0.011f && (cur.safeLeft + cur.safeRight) > 7.5f;
    float tacticalShift = 0.0f;
    bool hasTactical = false;
    float imminentCap = 1e9f;
    float blockedCap = 1e9f;

    for (int k = 0; k < carsCount; ++k)
    {
        if (k == self)
            continue;
        const x86::reg32 other = kCars + x86::reg32(k) * kCarSize;
        if (app->getMemory<x86::reg16>(other + kCarAirborne) != 0)
            continue;
        const bool otherIsPlayer = isPlayerCar(app, other);
        const float ox = app->getMemory<float>(other + kCarPos);
        const float oz = app->getMemory<float>(other + kCarPos + 8);
        const float dx = ox - px, dz = oz - pz;
        const float along = dx * ufx + dz * ufz;
        if (along < -25.0f || along > lookDist)
            continue;
        const float otherLat = (ox - cur.cx) * cur.rx + (oz - cur.cz) * cur.rz;
        const float dLat = otherLat - curLat;
        const float theirSpeed = app->getMemory<float>(other + kCarFwdVel);

        // 1) Bully: side-swipe / ram alongside rival or player
        if (arch.ramBias > 0.5f && safeForCombat && combat > 0.30f && tick >= bs.ramCooldownUntil
            && !(app->getMemory<x86::reg8>(other + kCarFlags) & kFlagTraffic))
        {
            if (along > -4.5f && along < 6.5f && SDL_fabsf(dLat) < 5.5f && speed > 18.0f)
            {
                const float pushSide = dLat >= 0.0f ? 1.0f : -1.0f;
                tacticalShift = otherLat - pushSide * 0.2f;
                hasTactical = true;
                res.combatActive = true;
                skipAvoidForCar[k] = true;
                // Release ram briefly once very close so cars don't permanently weld
                if (app->getMemory<x86::reg32>(car + kCarTouch) != 0)
                    bs.ramCooldownUntil = tick + int(2.5f * kTicksPerSecond);
            }
            // Defensive block when ahead of closing player
            else if (otherIsPlayer && along < -4.0f && along > -20.0f && theirSpeed > speed - 3.0f
                     && SDL_fabsf(dLat) < 6.0f && combat > 0.45f)
            {
                tacticalShift = otherLat;
                hasTactical = true;
                res.combatActive = true;
            }
        }

        // 2) Hunter: slipstream draft then slingshot
        if (arch.draftBias > 0.6f && !hasTactical && cur.optCurv < 0.005f
            && !(app->getMemory<x86::reg8>(other + kCarFlags) & kFlagTraffic)
            && along > 18.0f && along < 65.0f && theirSpeed > 22.0f && SDL_fabsf(dLat) < 6.5f)
        {
            tacticalShift = otherLat;
            hasTactical = true;
            skipAvoidForCar[k] = true;
        }

        // 3) Strategist: defend inside line entering a turn when rival is right behind
        if (arch.defendBias > 0.6f && !hasTactical && along < -3.0f && along > -24.0f
            && theirSpeed > speed - 2.0f && cur.optCurv > 0.004f)
        {
            tacticalShift = ptn.optLat;
            hasTactical = true;
        }

        // 4) Dynamic vehicle avoidance (traffic, slower cars, cops, stopped cars)
        if (skipAvoidForCar[k] || along < -2.5f || along > SDL_min(lookDist, 75.0f))
            continue;
        const float closing = speed - theirSpeed;
        if (along > 12.0f && closing < 1.5f)
            continue;  // pulling away or matching pace comfortably

        const float theirHalfW = SDL_clamp(app->getMemory<float>(other + kCarHalfWidth), 0.75f, 1.4f);
        const float pad = halfW + theirHalfW + arch.passMargin * (0.65f + 0.35f * skill.avoidSkill);
        // Project their lateral position slightly forward using intercept time
        const float tHit = SDL_clamp(along / SDL_max(closing, 5.0f), 0.0f, 1.8f);
        const float ovx = app->getMemory<float>(other + kCarVel);
        const float ovz = app->getMemory<float>(other + kCarVel + 8);
        const float predOtherLat = otherLat + (ovx * cur.rx + ovz * cur.rz) * tHit * 0.5f;

        if (blockCount < 64)
            blocks[blockCount++] = { predOtherLat - pad, predOtherLat + pad, SDL_max(0.0f, along - 3.5f), theirSpeed, true };

        // Track speed caps separately: keep full throttle while pulling out to pass;
        // only lift for an imminent bumper hit or when completely boxed in.
        if (along > 0.0f && along < 8.5f && SDL_fabsf(dLat) < halfW + theirHalfW + 0.15f && (vFwd - theirSpeed) > 3.0f)
            imminentCap = SDL_min(imminentCap, SDL_max(0.0f, theirSpeed));
        if (along > 0.0f && along < SDL_max(16.0f, speed * 0.35f) && theirSpeed < vFwd - 1.0f)
            blockedCap = SDL_min(blockedCap, SDL_max(0.0f, theirSpeed));
    }

    if (hasTactical)
        desired = SDL_clamp(tacticalShift, -cur.safeLeft + halfW + 0.8f, cur.safeRight - halfW - 0.8f);

    // Solve free lane intervals across [-safeLeft + margin, +safeRight - margin]
    const float edgePad = halfW + 0.9f;
    const float roadLo = -cur.safeLeft + edgePad;
    const float roadHi = cur.safeRight - edgePad;
    if (!(roadHi > roadLo))
    {
        res.targetLat = 0.5f * (cur.safeRight - cur.safeLeft);
        return res;
    }

    auto findBestLane = [&](bool includeCars, float& outLane, float within = 1e9f) -> bool {
        std::vector<Interval> bList;
        bList.reserve(size_t(blockCount));
        for (int b = 0; b < blockCount; ++b)
        {
            if ((!includeCars && blocks[b].isCar) || blocks[b].along > within)
                continue;
            bList.push_back({ blocks[b].lo, blocks[b].hi });
        }
        const std::vector<Interval> merged = mergeIntervals(std::move(bList));
        const std::vector<Interval> freeGaps = subtractIntervals(roadLo, roadHi, merged);
        if (freeGaps.empty())
            return false;

        // Hysteresis target: prefer sticking close to our already-chosen dodge lane
        const float pref = (bs.avoidChosen < 1e8f && tick < bs.avoidHoldUntil) ? bs.avoidChosen : desired;
        float best = pref;
        float bestCost = 1e18f;
        for (const Interval& g : freeGaps)
        {
            const float c = SDL_clamp(pref, g.lo, g.hi);
            const float cost = SDL_fabsf(c - desired) + SDL_fabsf(c - curLat) * 0.25f
                               + ((bs.avoidChosen < 1e8f && tick < bs.avoidHoldUntil) ? SDL_fabsf(c - bs.avoidChosen) * 0.6f : 0.0f);
            if (cost < bestCost)
            {
                bestCost = cost;
                best = c;
            }
        }
        outLane = best;
        return true;
    };

    float chosen = desired;
    bool dodgeActive = false;
    if (blockCount > 0)
    {
        bool ok = findBestLane(true, chosen);
        if (ok)
        {
            res.trafficSpeedCap = SDL_min(res.trafficSpeedCap, imminentCap);
        }
        else
        {
            res.trafficSpeedCap = SDL_min(res.trafficSpeedCap, SDL_min(imminentCap, blockedCap));
            ok = findBestLane(false, chosen);
            // No lane is free of everything ahead: the way round one thing lies where the next one stands (Raceway #5's
            // warehouse).  Then of what is nearest, as far on as there still is one; the line through the gaps is `desired`.
            for (float share : { 0.65f, 0.45f, 0.3f, 0.2f, 0.12f })
                if (!ok && s_track.cased)
                    ok = findBestLane(false, chosen, SDL_max(lookDist * share, 9.0f));
            if (!ok)
            {
                // Last resort: squeeze into the single widest gap of static blocks
                std::vector<Interval> staticOnly;
                for (int b = 0; b < blockCount; ++b)
                    if (!blocks[b].isCar)
                        staticOnly.push_back({ blocks[b].lo, blocks[b].hi });
                const std::vector<Interval> merged = mergeIntervals(std::move(staticOnly));
                const std::vector<Interval> gaps = subtractIntervals(-cur.safeLeft + halfW + 0.35f, cur.safeRight - halfW - 0.35f, merged);
                float widest = -1.0f;
                for (const Interval& g : gaps)
                {
                    if (g.hi - g.lo > widest)
                    {
                        widest = g.hi - g.lo;
                        chosen = 0.5f * (g.lo + g.hi);
                    }
                }
                if (widest < 2.0f * halfW + 0.5f)
                    res.trafficSpeedCap = SDL_min(res.trafficSpeedCap, speed * 0.65f);
            }
        }
        if (SDL_fabsf(chosen - desired) > 0.35f)
        {
            dodgeActive = true;
            bs.avoidChosen = chosen;
            bs.avoidHoldUntil = tick + int(0.8f * kTicksPerSecond);
        }
    }
    if (!dodgeActive && tick >= bs.avoidHoldUntil)
        bs.avoidChosen = 1e9f;

    res.targetLat = chosen;
    return res;
}

/* ---------------------------------------------------------------------------
 * Physics-based forward-looking braking & cornering speed profile
 * ------------------------------------------------------------------------- */
float computeTargetSpeed(win32::WinApplication* app, x86::reg32 car, int node, float curSpeed,
                         float targetLat, const ClampedHandling& ch, const Archetype& arch,
                         const SkillParams& skill, float trafficSpeedCap)
{
    const bool wet = app->getMemory<x86::reg32>(kWeather) != 0;
    const float weatherGrip = wet ? SDL_min(1.0f, skill.wetGripFactor + arch.wetBonus) : 1.0f;
    const float weatherBrake = wet ? 0.85f : 1.0f;

    const BrainTune& tune = brainTune();
    const float brakeMax = ch.h.brake * tune.brakeScale * weatherBrake;
    const float brakePlan = SDL_max(4.5f, brakeMax * skill.brakeUse * arch.brakeAggro);
    const float reactDist = (curSpeed * skill.reactTime + 3.0f * (1.0f - aiDifficulty(app))) * tune.reactScale;

    const float lookHorizon = SDL_clamp((curSpeed * curSpeed) / (2.0f * brakePlan * 0.65f) + 60.0f, 70.0f, 360.0f);
    const float linePenalty = 1.0f + (1.0f - skill.lineSkill) * 0.10f;

    // High ceiling so real AI ACC (which drops to 0 at top speed) sets true top speed
    float vBest = 125.0f;
    const int n = int(s_track.nodeCount);
    float dist = 0.0f;

    // Only shave speed when well off the optimal line inside a genuine corner
    const float offLine = SDL_fabsf(targetLat - s_track.nodes[size_t(node)].optLat);
    const float offLineFactor = (offLine > 3.5f && s_track.nodes[size_t(node)].optCurv > 0.008f) ? 0.95f : 1.0f;

    for (int s = 0; s < n && dist <= lookHorizon; ++s)
    {
        const int idx = s_track.step(node, s);
        const TrackNode& tn = s_track.nodes[size_t(idx)];
        const float curv = tn.optCurv * linePenalty;
        if (curv > 0.0012f)
        {
            // Solve vCorner = sqrt(aLat / curv) with 1 downforce refinement step
            float aLat = lateralLimit(ch.h, SDL_min(curSpeed, 60.0f)) * tune.gripScale * weatherGrip
                         * skill.gripUse * arch.cornerMult * offLineFactor;
            float vCorner = std::sqrt(aLat / curv);
            aLat = lateralLimit(ch.h, SDL_min(vCorner, 85.0f)) * tune.gripScale * weatherGrip
                   * skill.gripUse * arch.cornerMult * offLineFactor;
            vCorner = std::sqrt(aLat / curv);

            // Crest caution: don't launch off steep hilltops into unseen bends
            if (tn.crest > 0.05f)
                vCorner *= (1.0f - 0.10f * tn.crest);
            // Very narrow road caution
            const float width = tn.safeLeft + tn.safeRight;
            if (width < 6.5f)
                vCorner *= SDL_clamp(0.90f + 0.01f * width, 0.92f, 1.0f);

            const float room = SDL_max(0.0f, dist - reactDist);
            const float vEntry = std::sqrt(vCorner * vCorner + 2.0f * brakePlan * room);
            if (vEntry < vBest)
                vBest = vEntry;
        }
        if (tn.swerve < vBest)
            vBest = SDL_min(vBest, std::sqrt(tn.swerve * tn.swerve + 2.0f * brakePlan * SDL_max(0.0f, dist - reactDist)));
        dist += tn.segLen;
    }

    // Clamp to floor so cars never crawl to a halt on ultra-tight hairpins
    vBest = SDL_max(vBest, tune.cornerFloor);
    // Nitro straightaway lift (only when straight ahead is clear)
    if (aiNitroBurn(car) > 0.1f && s_track.nodes[size_t(node)].optCurv < 0.003f)
        vBest *= 1.12f;
    // A jump ahead (ground.txt's "pit"): never slower than clears it
    const float jump = groundJumpSpeed(app, node);
    vBest = SDL_max(vBest, jump);
    // Traffic / slower car ahead cap
    vBest = SDL_min(vBest, SDL_max(trafficSpeedCap, jump));
    // EMP cap
    const float empCap = empSpeedCap(car);
    if (empCap > 0.0f)
        vBest = SDL_min(vBest, empCap);
    return vBest;
}

/* Sample a smooth target world point on the planned racing line `lookDist` m ahead. */
void sampleLookaheadPoint(int node, float lookDist, float targetLat, const Archetype& arch,
                          const SkillParams& skill, float& outX, float& outZ)
{
    const int n = int(s_track.nodeCount);
    float walked = 0.0f;
    int prevIdx = node;
    for (int s = 1; s < n; ++s)
    {
        const int idx = s_track.step(node, s);
        const TrackNode& pv = s_track.nodes[size_t(prevIdx)];
        const TrackNode& tn = s_track.nodes[size_t(idx)];
        const float nextWalk = walked + pv.segLen;
        if (nextWalk >= lookDist || s == n - 1)
        {
            const float frac = pv.segLen > 0.05f ? SDL_clamp((lookDist - walked) / pv.segLen, 0.0f, 1.0f) : 0.0f;
            // Blend from current dodge/tactical targetLat smoothly into the optimal line ahead
            const float aheadBlend = SDL_clamp(lookDist / 45.0f, 0.0f, 0.65f) * skill.lineSkill * arch.lineWeight;
            const float lat = targetLat + (tn.optLat - targetLat) * aheadBlend * 0.45f;
            const float latClamped = SDL_clamp(lat, -tn.safeLeft + 1.0f, tn.safeRight - 1.0f);
            const float px0 = pv.cx + SDL_clamp(targetLat, -pv.safeLeft + 1.0f, pv.safeRight - 1.0f) * pv.rx;
            const float pz0 = pv.cz + SDL_clamp(targetLat, -pv.safeLeft + 1.0f, pv.safeRight - 1.0f) * pv.rz;
            const float px1 = tn.cx + latClamped * tn.rx;
            const float pz1 = tn.cz + latClamped * tn.rz;
            outX = px0 + (px1 - px0) * frac;
            outZ = pz0 + (pz1 - pz0) * frac;
            return;
        }
        walked = nextWalk;
        prevIdx = idx;
    }
    const TrackNode& tn = s_track.nodes[size_t(node)];
    outX = tn.cx + targetLat * tn.rx;
    outZ = tn.cz + targetLat * tn.rz;
}

}  // namespace

/* ---------------------------------------------------------------------------
 * Public API
 * ------------------------------------------------------------------------- */
bool aiBrainOn()
{
    static const bool on = []() {
        const char* v = SDL_getenv("NFS_AI_BRAIN");
        return !(v && (SDL_strcmp(v, "0") == 0 || SDL_strcasecmp(v, "off") == 0));
    }();
    return on;
}

float aiDifficulty(win32::WinApplication* app)
{
    initDifficultyFromEnv();
    if (s_difficultyExplicit)
        return s_difficultyValue;
    if (app)
        return app->getMemory<x86::reg32>(kSkill) != 0 ? 0.15f : 0.75f;
    return s_difficultyValue;
}

bool aiDifficultySet()
{
    initDifficultyFromEnv();
    return s_difficultyExplicit;
}

void forgetAiDifficulty()
{
    s_difficultyExplicit = false;
}

void setAiDifficulty(float value, bool persist)
{
    initDifficultyFromEnv();
    s_difficultyValue = SDL_clamp(value, 0.0f, 1.0f);
    s_difficultyExplicit = true;
    if (persist)
    {
        char buf[16];
        SDL_snprintf(buf, sizeof buf, "%.2f", double(s_difficultyValue));
        settingsSet("NFS_DIFFICULTY", buf);
        settingsSave();
    }
}

void aiBrainResetRace()
{
    s_shuffledThisRace = false;
    s_lastGlobalClock = -1;
    for (int i = 0; i < kMaxCars; ++i)
        s_brain[i] = BrainState();
}

const char* aiArchetypeName(int slotIndex)
{
    if (slotIndex < 0 || slotIndex >= kMaxCars || !s_brain[slotIndex].assigned)
        return "Technician";
    return kArchetypes[int(s_brain[slotIndex].archetype)].name;
}

float aiNitroFillSeconds(win32::WinApplication* app, int slotIndex)
{
    const SkillParams sp = skillFor(aiDifficulty(app));
    const BrainTune& tune = brainTune();
    const float archAgg = (slotIndex >= 0 && slotIndex < kMaxCars && s_brain[slotIndex].assigned)
                              ? kArchetypes[int(s_brain[slotIndex].archetype)].nitroAggro
                              : 1.0f;
    const float baseFill = tune.nitroFillOverride > 0.0f ? tune.nitroFillOverride : sp.nitroFillSec;
    return SDL_clamp(baseFill / SDL_max(0.6f, archAgg), 4.0f, 120.0f);
}

float aiNitroAggression(int slotIndex)
{
    if (slotIndex < 0 || slotIndex >= kMaxCars || !s_brain[slotIndex].assigned)
        return 1.0f;
    return kArchetypes[int(s_brain[slotIndex].archetype)].nitroAggro;
}

bool aiWantsFlash(int slotIndex, float& waitSeconds)
{
    if (slotIndex < 0 || slotIndex >= kMaxCars || !s_brain[slotIndex].assigned)
    {
        waitSeconds = 2.0f;
        return true;
    }
    waitSeconds = kArchetypes[int(s_brain[slotIndex].archetype)].flashWait;
    return true;
}

bool aiBrainDrive(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, int slotIndex)
{
    if (slotIndex < 0 || slotIndex >= kMaxCars)
        return false;

    const x86::sreg32 tick = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    if (tick < s_lastGlobalClock || (tick < kGo && !s_shuffledThisRace))
        shufflePersonalities(app);
    s_lastGlobalClock = tick;

    // Delegate edge states cleanly to original sub_408600
    if (app->getMemory<x86::reg16>(car + kCarAirborne) != 0)
        return false;
    if (app->getMemory<float>(car + kCarUp + 4) < 0.3f)
        return false;
    if (app->getMemory<x86::reg32>(car + kCarReversing) == 1)
        return false;
    if (tick < x86::sreg32(app->getMemory<x86::reg32>(car + kCarStartClock)))
        return false;

    buildTrackMap(app, car);
    if (!s_track.valid)
        return false;

    if (!s_brain[slotIndex].assigned)
        shufflePersonalities(app);

    const x86::sreg32 nodeRaw = x86::sreg32(app->getMemory<x86::reg32>(car + kCarNode));
    if (nodeRaw < 0 || nodeRaw >= s_track.nodeCount)
        return false;
    const int node = int(nodeRaw);

    BrainState& bs = s_brain[slotIndex];
    const Archetype& arch = kArchetypes[int(bs.archetype)];
    const SkillParams skill = skillFor(aiDifficulty(app));
    const float dt = SDL_clamp(float(tick - bs.lastTick) / float(kTicksPerSecond), 1.0f / 64.0f, 0.1f);
    bs.lastTick = tick;

    // Save registers across guest calls and preserve sub_408600's ABI contract
    const x86::reg32 savedEbx = cpu.ebx;
    const x86::reg32 savedEcx = cpu.ecx;
    const x86::reg32 savedEdx = cpu.edx;
    const x86::reg32 savedEsi = cpu.esi;
    const x86::reg32 savedEdi = cpu.edi;
    const x86::reg32 savedEbp = cpu.ebp;

    cpu.eax = car;
    if (!guest::call(app, cpu, kFnAiSensors))
        return false;
    cpu.eax = car;
    if (!guest::call(app, cpu, kFnAiTimers))
        return false;
    cpu.eax = car;
    if (!guest::call(app, cpu, kFnAiHeading))
        return false;

    const float vFwd = app->getMemory<float>(car + kCarFwdVel);
    const float vLat = app->getMemory<float>(car + kCarLatVel);
    const float speed = std::sqrt(vFwd * vFwd + vLat * vLat);
    const float yawRate = app->getMemory<float>(car + kCarYawRate);
    const bool wet = app->getMemory<x86::reg32>(kWeather) != 0;
    const float weatherGrip = wet ? SDL_min(1.0f, skill.wetGripFactor + arch.wetBonus) : 1.0f;

    // If traveling strongly backward relative to race direction, let original reverse/recovery handle it
    if (vFwd < -1.5f)
    {
        cpu.ebx = savedEbx; cpu.ecx = savedEcx; cpu.edx = savedEdx;
        cpu.esi = savedEsi; cpu.edi = savedEdi; cpu.ebp = savedEbp;
        cpu.eax = car;
        return false;
    }

    const ClampedHandling ch = safeHandling(app, car);
    const AvoidResult avoid = planCorridorLane(app, car, slotIndex, node, speed, bs, arch, skill, tick);

    // Smooth target lateral movement so lane changes feel natural and decisive (not jerky or glacial)
    const float maxLatSlew = (avoid.combatActive ? 14.0f : 9.5f) * dt;
    if (bs.prevKnown)
        bs.targetLat += SDL_clamp(avoid.targetLat - bs.targetLat, -maxLatSlew, maxLatSlew);
    else
        bs.targetLat = avoid.targetLat;

    const float vTarget = computeTargetSpeed(app, car, node, speed, bs.targetLat, ch, arch, skill, avoid.trafficSpeedCap);
    bs.vTarget = vTarget;

    // Write back for HUD, nitro, tracing, and legacy observers
    app->getMemory<float>(car + kCarAimSpeed) = vTarget;
    app->getMemory<float>(car + kCarTargetLane) = bs.targetLat;
    app->getMemory<float>(car + kCarSmoothLane) = bs.targetLat;

    // Compute maximum real arcade tire grip at current speed
    const BrainTune& tune = brainTune();
    const float aGripMax = lateralLimit(ch.h, speed) * tune.gripScale * weatherGrip;

    // Dynamic pure-pursuit lookahead: tighten in sharp turns / hairpins for crisp apex clipping
    const float localCurv = s_track.nodes[size_t(node)].optCurv;
    const float lookSec = localCurv > 0.014f ? 0.34f : 0.52f;
    const float minLd = localCurv > 0.014f ? 9.5f : 13.0f;
    const float Ld = SDL_clamp(speed * lookSec, minLd, 44.0f);

    float tx = 0.0f, tz = 0.0f;
    sampleLookaheadPoint(node, Ld, bs.targetLat, arch, skill, tx, tz);

    const float px = app->getMemory<float>(car + kCarPos);
    const float pz = app->getMemory<float>(car + kCarPos + 8);
    const float fx = app->getMemory<float>(car + kCarForward);
    const float fz = app->getMemory<float>(car + kCarForward + 8);
    const float rx = app->getMemory<float>(car + kCarRight);
    const float rz = app->getMemory<float>(car + kCarRight + 8);

    const float dx = tx - px, dz = tz - pz;
    const float dotFwd = dx * fx + dz * fz;
    const float dotRight = dx * rx + dz * rz;
    const float alpha = std::atan2(dotRight, SDL_max(0.1f, dotFwd));
    const float distTarget = SDL_max(4.0f, std::sqrt(dx * dx + dz * dz));

    // Pure-pursuit curvature clamped to car's real turning circle & tire grip
    const float kappaRaw = (2.0f * std::sin(alpha)) / SDL_max(distTarget, minLd * 0.75f);
    const float kappaGeo = 2.0f / ch.turningCircle;
    const float kappaGrip = (aGripMax * 1.15f) / SDL_max(speed * speed, 16.0f);
    const float kappaMax = SDL_min(kappaGeo, kappaGrip);
    const float kappa = SDL_clamp(kappaRaw, -kappaMax, kappaMax);

    // Physically bounded yaw rate target + counter-steer stability (NO gyro!)
    // When turning right too hard (oversteer), velocity lags left of nose (vLat < 0),
    // so slipAngle < 0 and +counterGain * slipAngle counter-steers left to catch the slide.
    const float slipAngle = speed > 5.0f ? std::atan2(vLat, SDL_max(1.0f, vFwd)) : 0.0f;
    const float driftSoften = localCurv > 0.006f ? arch.driftFactor : 1.0f;
    const float counterGain = (2.4f * skill.recoverSkill) * driftSoften;
    const float omegaDes = SDL_max(speed, 4.0f) * kappa + counterGain * slipAngle;

    // Physically bounded angular acceleration (a hard PIT maneuver WILL spin them!)
    const float yawKp = 8.5f + 3.0f * skill.recoverSkill;
    const float maxYawAccel = 12.0f + 4.5f * skill.recoverSkill;
    const float yawAccel = SDL_clamp((omegaDes - yawRate) * yawKp, -maxYawAccel, maxYawAccel);

    // Longitudinal engine pull (REAL AI ACC table, scaled by skill and optional NFS_AI_PULL_SCALE) or braking
    float aFwd = 0.0f;
    x86::reg8 brakeLight = 0;
    const float speedErr = vTarget - vFwd;
    const float maxPull = realEngineAccel(app, car, speed) * skill.throttleUse * tune.pullScale;
    if (speedErr > 0.25f)
    {
        aFwd = maxPull;
    }
    else if (speedErr >= -0.25f)
    {
        const float t = (speedErr + 0.25f) / 0.50f;
        aFwd = maxPull * (0.35f + 0.65f * t);
    }
    else if (speedErr < -0.6f)
    {
        const float brakeCap = ch.h.brake * tune.brakeScale * (wet ? 0.85f : 1.0f)
                               * SDL_min(1.08f, skill.brakeUse * arch.brakeAggro + 0.05f);
        const float aBrake = SDL_clamp((-speedErr - 0.4f) * arch.brakeGain, 0.0f, brakeCap);
        aFwd = -aBrake;
        if (aBrake > 3.0f)
            brakeLight = 0xff;
    }
    app->getMemory<x86::reg8>(car + kCarBrakeLight) = brakeLight;

    // Friction-circle lateral tire force: tires resist lateral slip `vLat`
    // up to remaining lateral grip after longitudinal force consumes its share.
    const float longUse = SDL_min(aGripMax * 0.90f, SDL_fabsf(aFwd) * 0.45f);
    const float aLatMax = std::sqrt(SDL_max(0.0f, aGripMax * aGripMax - longUse * longUse));
    const float tireStiff = (13.5f + 4.5f * skill.recoverSkill) * driftSoften * tune.tireStiffScale;
    const float aLat = SDL_clamp(-vLat * tireStiff, -aLatMax, aLatMax);

    // Drive tire squeal & skid marks naturally when near the traction limit
    const float latRatio = aGripMax > 1.0f ? SDL_fabsf(aLat) / aGripMax : 0.0f;
    if (latRatio > 0.65f || (brakeLight && SDL_fabsf(alpha) > 0.10f))
    {
        const float intensity = SDL_clamp((latRatio - 0.55f) * 1.8f, 0.15f, 1.0f);
        app->getMemory<float>(car + kCarSkidA) = intensity;
        app->getMemory<float>(car + kCarSkidB) = intensity * 0.6f;
    }
    else
    {
        app->getMemory<float>(car + kCarSkidA) = 0.0f;
        app->getMemory<float>(car + kCarSkidB) = 0.0f;
    }

    // Write body-frame forces & torques, zero road-frame accel, let sub_4071a0 integrate
    app->getMemory<float>(car + kCarLinAccel + 0) = aLat;
    app->getMemory<float>(car + kCarLinAccel + 4) = 0.0f;
    app->getMemory<float>(car + kCarLinAccel + 8) = aFwd;
    app->getMemory<float>(car + kCarAngAccel + 0) = 0.0f;
    app->getMemory<float>(car + kCarAngAccel + 4) = yawAccel;
    app->getMemory<float>(car + kCarAngAccel + 8) = 0.0f;
    app->getMemory<x86::reg32>(kGlobalScaleFlag) = 0;
    app->getMemory<float>(kGlobalRoadAccel + 0) = 0.0f;
    app->getMemory<float>(kGlobalRoadAccel + 4) = 0.0f;
    app->getMemory<float>(kGlobalRoadAccel + 8) = 0.0f;

    cpu.eax = car;
    if (!guest::call(app, cpu, kFnAiIntegrate))
        return false;

    bs.prevHeadingErr = app->getMemory<float>(kGlobalHeadingErr);
    bs.prevKnown = true;

    if (brainTracing() && (bs.lastLogTick < 0 || tick < bs.lastLogTick || tick - bs.lastLogTick >= 64))
    {
        bs.lastLogTick = tick;
        SDL_Log("[BRAIN] car %d (%s) n=%d v=%.1f/%.1f lat=%.1f->%.1f curv=%.4f a=(%.1f,%.1f) y=%.2f d=%.2f%s",
                slotIndex, arch.name, node, double(vFwd), double(vTarget),
                double((px - s_track.nodes[size_t(node)].cx) * s_track.nodes[size_t(node)].rx
                       + (pz - s_track.nodes[size_t(node)].cz) * s_track.nodes[size_t(node)].rz),
                double(bs.targetLat), double(localCurv), double(aFwd), double(aLat),
                double(yawAccel), double(aiDifficulty(app)),
                avoid.combatActive ? " [COMBAT]" : "");
    }

    // Restore sub_408600 callee-saved registers & pop its return address
    cpu.ebx = savedEbx;
    cpu.ecx = savedEcx;
    cpu.edx = savedEdx;
    cpu.esi = savedEsi;
    cpu.edi = savedEdi;
    cpu.ebp = savedEbp;
    cpu.esp += 4;
    return true;
}

/* The line the opponents drive at a node, for the career's red zones
 * (native_career_race.cpp); false before one of them has driven. */
void aiLineReady(win32::WinApplication* app, x86::reg32 car)
{
    buildTrackMap(app, car);
}

bool aiLineAt(int node, float centre[3], float right[2], float& lateral)
{
    if (!s_track.valid || node < 0 || node >= int(s_track.nodes.size()))
        return false;
    const TrackNode& n = s_track.nodes[size_t(node)];
    centre[0] = n.cx;
    centre[1] = n.cy;
    centre[2] = n.cz;
    right[0] = n.rx;
    right[1] = n.rz;
    lateral = n.optLat;
    return true;
}

}  // namespace nfs3hp
