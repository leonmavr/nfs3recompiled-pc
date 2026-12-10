#include <nfs3hp.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <cmath>
#include <cstdint>

/* Port: lightning in night rain (NFS_LIGHTNING, 1; 0 or off for none, up to 3;
 * NFS_THUNDER, 1, the thunder's loudness, 0 or off for none, up to 3).
 *
 * A race at night ([0x6fd4c8]) in the rain (the weather on, [0x6fd4cc], and the
 * track's own weather rain, not snow: nfs3hp_main.cpp's rainsOn) has a strike
 * every kGapLeast to kGapMost seconds, the first kFirstLeast to kFirstMost
 * seconds in.  The time is the port's own, run on by the frames' real time only
 * while the race's clock ([0x7d3684], 64 a second) ticks -- a pause, the
 * countdown, the HUD editor hold it, and the lightning with it.
 *
 * A strike is one to kStrokesMost strokes, a quick rise and a fall each, the
 * way a real one flickers, and a faint afterglow under them.  Three things
 * come of it:
 *  - the flash (thrashrenderer.cpp, the whole-picture pass, u_lightning.x): the
 *    world lit by it, the darks lifted, a cool light; under a roof (no sky
 *    drawn this frame) only kRoofFlash of it;
 *  - the bolt (the same pass, u_lightning.y, u_boltLine): drawn on the sky's
 *    pixels alone, so the hills and the trees stand in front of it.  It is the
 *    world's: a direction picked once, as the strike starts, up to kAzimuthMost
 *    either side of where the camera looks, its foot just under the horizon
 *    (kFootRise) and its top kTopLeast to kTopMost above, leaning a little --
 *    projected again every frame (lightningView, from native_render.cpp's
 *    noteSun) as the sun is for its glare, so it stays where it struck as the
 *    camera turns.  The zigzag and its branches are the shader's, from a seed;
 *  - the thunder (native_mixer.cpp, addThunder), kThunderLeast to
 *    kThunderMost seconds later -- a nearer bolt sooner, louder, longer and with
 *    a crack -- from the side of the picture the bolt was on.
 *
 * NFS_LIGHTNING_TEST makes every race stormy, by day too, a strike every
 * kTestGap seconds; NFS_LIGHTNING_TRACE logs each thunder. */
namespace nfs3hp
{

bool raceIsRunning();                                                                  // nfs3hp_main.cpp
void thunderSound(unsigned strikes, float level, float seconds, float crack, float pan);  // native_mixer.cpp

namespace
{

namespace bolt
{
constexpr x86::reg32 kClock = 0x7d3684;      // the race's clock, 64 a second
constexpr x86::reg32 kPlayerCar = 0x5efa48;  // the first player's car (+0xcc its up)
constexpr float kStandsAfter = 0.25f;        // s of the clock standing that hold the lightning
constexpr float kLongestFrame = 0.1f;        // s: a frame longer than this counts as this

// When.
constexpr float kFirstLeast = 4.0f, kFirstMost = 10.0f;   // s into a night's rain before the first strike
constexpr float kGapLeast = 8.0f, kGapMost = 24.0f;       // s from one strike's end to the next
constexpr float kTestGap = 3.0f;                          // and with NFS_LIGHTNING_TEST

// A strike's strokes.
constexpr int kStrokesMost = 4;
constexpr float kStrokeGapLeast = 0.05f, kStrokeGapMost = 0.16f;   // s between strokes
constexpr float kRise = 0.012f;          // s: a stroke's rise to its peak
constexpr float kFall = 0.07f;           // s: and the time its light falls by e
constexpr float kAfterglow = 0.16f;      // the faint light under the strokes, against a stroke's
constexpr float kAfterglowSeconds = 0.5f;
constexpr float kStrikeSeconds = 1.4f;   // the whole of a strike, its last stroke's fall in it
constexpr float kLaterStroke = 0.55f;    // a later stroke's peak, least, against the first's

// How bright: the flash on the world and the bolt itself, at NFS_LIGHTNING 1.
constexpr float kFlash = 0.85f;
constexpr float kFarFlash = 0.45f;       // the farthest bolt's flash, against the nearest's
constexpr float kRoofFlash = 0.25f;      // what reaches under a roof
constexpr float kBolt = 1.0f;
constexpr float kBoltLinger = 0.35f;     // the bolt's own afterglow, against a stroke's
constexpr float kUnseen = 0.004f;        // a flash or a bolt under this is none

// Where, as angles (radians) from the camera's look when it strikes.
constexpr float kAzimuthMost = 0.75f;
constexpr float kFootRise = -0.02f;      // the foot a touch under the horizon: the ground hides it
constexpr float kTopLeast = 0.42f, kTopMost = 0.7f;
constexpr float kLeanMost = 0.12f;       // the top's sideways lean, against its rise
constexpr float kBehind = 0.05f;         // a point nearer the camera's plane than this (view z) is not drawn

// The thunder: a bolt's distance as the delay of its sound.
constexpr float kThunderLeast = 0.8f, kThunderMost = 3.6f;   // s: some 270 m to 1.2 km
constexpr float kThunderNear = 1.0f, kThunderFar = 0.5f;     // its loudness
constexpr float kRumbleNear = 4.0f, kRumbleFar = 6.5f;       // and its length, s
constexpr float kCrackWithin = 0.45f;    // a crack for a bolt nearer than this share of the range
constexpr float kPanMost = 0.7f;         // the thunder's pan at the picture's very edge
}  // namespace bolt

float settingOf(const char* name, float fallback)
{
    const char* text = SDL_getenv(name);
    if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
        return fallback;
    if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
        return 0.0f;
    const float parsed = float(SDL_atof(text));
    return parsed > 0.0f ? SDL_min(parsed, 3.0f) : fallback;
}

float lightningSetting()
{
    static const float value = settingOf("NFS_LIGHTNING", 1.0f);
    return value;
}

float thunderSetting()
{
    static const float value = settingOf("NFS_THUNDER", 1.0f);
    return value;
}

struct Strike
{
    bool on = false;
    double at = 0.0;                          // the port's time it struck
    int strokes = 0;
    float strokeAt[bolt::kStrokesMost] = {};  // s after `at`
    float strokePeak[bolt::kStrokesMost] = {};
    float seed = 0.0f;                        // the shader's, for the zigzag and the branches
    float near = 0.0f;                        // 0 the nearest bolt, 1 the farthest
    float azimuth = 0.0f, top = 0.0f, lean = 0.0f;
    float foot[3] = {}, side[3] = {}, up[3] = {};   // the world's, fixed as it struck
    bool placed = false;                      // foot, side and up found (a view was noted)
    double thunderAt = 0.0;
    bool thundered = false;
    float pan = 0.0f;                         // -1 the picture's left edge, 1 its right
};

struct State
{
    std::uint32_t seed = 0x6c8e9cf5u;
    double time = 0.0;          // the port's own, run on while the race's clock ticks
    double next = -1.0;         // the next strike's, -1 none planned
    x86::reg32 clock = 0;
    Uint64 tickedNs = 0, lastNs = 0;
    unsigned strikes = 0;       // the thunder's count, its edge in the mixer
    Strike strike;
    // The last main view's: the camera's look and the world's up, both the world's.
    bool viewKnown = false;
    float look[3] = {}, up[3] = {};
    bool skyDrawn = true;
    float line[4] = {};         // the bolt's top and foot on the picture
    bool lineSeen = false;

    float random01()
    {
        seed ^= seed << 13;
        seed ^= seed >> 17;
        seed ^= seed << 5;
        return float(seed >> 8) / 16777216.0f;
    }
    float between(float least, float most) { return least + (most - least) * random01(); }
};

State& state()
{
    static State s;
    return s;
}

void normalise(float v[3])
{
    const float size = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
    if (size > 1e-6f)
        for (int k = 0; k < 3; ++k)
            v[k] /= size;
}

/* The strike's light at `t` seconds into it, 0 to 1 and a little over: each
 * stroke a linear rise and an exponential fall, the strongest at a time, and
 * the afterglow under them. */
float envelope(const Strike& strike, float t)
{
    if (t < 0.0f)
        return 0.0f;
    float light = 0.0f;
    for (int i = 0; i < strike.strokes; ++i)
    {
        const float u = t - strike.strokeAt[i];
        if (u < 0.0f)
            continue;
        const float stroke = u < bolt::kRise ? u / bolt::kRise : std::exp(-(u - bolt::kRise) / bolt::kFall);
        light = SDL_max(light, stroke * strike.strokePeak[i]);
    }
    const float glow = bolt::kAfterglow * std::exp(-t / bolt::kAfterglowSeconds) * SDL_min(1.0f, t / bolt::kRise);
    return light + glow;
}

void startStrike(State& s)
{
    Strike& k = s.strike;
    k = Strike{};
    k.on = true;
    k.at = s.time;
    k.strokes = 1 + int(s.random01() * float(bolt::kStrokesMost));
    if (k.strokes > bolt::kStrokesMost)
        k.strokes = bolt::kStrokesMost;
    float when = 0.0f;
    for (int i = 0; i < k.strokes; ++i)
    {
        k.strokeAt[i] = when;
        k.strokePeak[i] = i == 0 ? 1.0f : s.between(bolt::kLaterStroke, 1.0f);
        when += s.between(bolt::kStrokeGapLeast, bolt::kStrokeGapMost);
    }
    k.seed = s.between(0.0f, 100.0f);
    k.near = s.random01();
    k.azimuth = s.between(-bolt::kAzimuthMost, bolt::kAzimuthMost);
    k.top = s.between(bolt::kTopLeast, bolt::kTopMost);
    k.lean = s.between(-bolt::kLeanMost, bolt::kLeanMost);
    const float delay = bolt::kThunderLeast + (bolt::kThunderMost - bolt::kThunderLeast) * k.near;
    k.thunderAt = s.time + double(delay);
    /* Its place in the world, from the last view's look: the look laid level,
     * turned by the azimuth about the world's up. */
    if (s.viewKnown)
    {
        float level[3], across[3];
        const float d = s.look[0] * s.up[0] + s.look[1] * s.up[1] + s.look[2] * s.up[2];
        for (int i = 0; i < 3; ++i)
            level[i] = s.look[i] - s.up[i] * d;
        normalise(level);
        across[0] = s.up[1] * level[2] - s.up[2] * level[1];
        across[1] = s.up[2] * level[0] - s.up[0] * level[2];
        across[2] = s.up[0] * level[1] - s.up[1] * level[0];
        const float c = std::cos(k.azimuth), n = std::sin(k.azimuth);
        for (int i = 0; i < 3; ++i)
        {
            k.foot[i] = level[i] * c + across[i] * n;
            k.side[i] = across[i] * c - level[i] * n;
            k.up[i] = s.up[i];
        }
        k.placed = true;
    }
}

}  // namespace

/* From native_render.cpp's noteSun, once a frame for the main view: what the
 * camera looks at and which way is up, both the world's -- the rows at
 * view+0x44 turn the world into the view, so the view's z is the world's
 * column 2 of them -- and the bolt's line on the picture by the projection's
 * scale and centre ([0x56009c] .. [0x5600a8]), as the sun's glare is put. */
void lightningView(win32::WinApplication* app, x86::reg32 view, bool skyDrawn, float scaleX, float scaleY,
                   float centreX, float centreY)
{
    State& s = state();
    s.skyDrawn = skyDrawn;
    s.lineSeen = false;
    if (!view)
        return;
    auto f = [&](x86::reg32 address) { return app->getMemory<float>(address); };
    auto row = [&](int j, int k) { return f(view + 0x44 + 0xc * x86::reg32(j) + 4 * x86::reg32(k)); };
    for (int j = 0; j < 3; ++j)
        s.look[j] = row(j, 2);
    normalise(s.look);
    /* The world's up: the axis the player's car stands nearest along (its
     * +0xcc), as the height fog finds it. */
    if (const x86::reg32 car = app->getMemory<x86::reg32>(bolt::kPlayerCar))
    {
        int axis = 0;
        for (int j = 1; j < 3; ++j)
            if (std::fabs(f(car + 0xcc + 4 * x86::reg32(j))) > std::fabs(f(car + 0xcc + 4 * x86::reg32(axis))))
                axis = j;
        s.up[0] = s.up[1] = s.up[2] = 0.0f;
        s.up[axis] = f(car + 0xcc + 4 * x86::reg32(axis)) >= 0.0f ? 1.0f : -1.0f;
        s.viewKnown = true;
    }
    Strike& k = s.strike;
    if (!k.on || !k.placed || scaleX == 0.0f || scaleY == 0.0f)
        return;
    float top[3], foot[3];
    const float footUp = std::tan(bolt::kFootRise), topUp = std::tan(k.top);
    for (int i = 0; i < 3; ++i)
    {
        foot[i] = k.foot[i] + k.up[i] * footUp;
        top[i] = k.foot[i] + k.up[i] * topUp + k.side[i] * topUp * k.lean;
    }
    float v[2][3];
    for (int p = 0; p < 2; ++p)
    {
        const float* w = p == 0 ? top : foot;
        for (int j = 0; j < 3; ++j)
            v[p][j] = w[0] * row(0, j) + w[1] * row(1, j) + w[2] * row(2, j);
    }
    // Both ends ahead of the camera, or none is drawn: the bolt behind it, or beside it.
    if (v[0][2] < bolt::kBehind || v[1][2] < bolt::kBehind)
        return;
    for (int p = 0; p < 2; ++p)
    {
        s.line[p * 2] = v[p][0] * scaleX / v[p][2] + centreX;
        s.line[p * 2 + 1] = v[p][1] * scaleY / v[p][2] + centreY;
    }
    s.lineSeen = true;
    // The thunder's side: where the foot is across the picture, as it struck.
    if (!k.thundered && centreX > 0.0f)
        k.pan = SDL_clamp((s.line[2] - centreX) / centreX, -1.0f, 1.0f) * bolt::kPanMost;
}

/* Once a frame, on the main thread (nfs3hp_main.cpp's wetRoadTick): `stormy`
 * a race at night in the rain.  Plans and runs the strikes, starts the
 * thunder, and gives the renderer this frame's flash and bolt. */
void lightningTick(win32::WinApplication* app, bool stormy)
{
    State& s = state();
    const float setting = lightningSetting();
    const float none[4] = {};
    // NFS_LIGHTNING_TEST: every race stormy, a strike every few seconds -- to look at it by day too.
    static const bool s_test = SDL_getenv("NFS_LIGHTNING_TEST") != nullptr;
    stormy = stormy || s_test;
    /* NFS_LIGHTNING_TRACE: once a second of a race, whether it is stormy and
     * what the last view gave the bolt -- a sky (or a long run without one,
     * taken for open sky: native_render.cpp's skylessFrameDone) and its line
     * on the picture. */
    if (SDL_getenv("NFS_LIGHTNING_TRACE") && raceIsRunning())
    {
        static Uint64 s_saidNs = 0;
        const Uint64 nowNs = SDL_GetTicksNS();
        if (nowNs - s_saidNs >= 1000000000ull)
        {
            s_saidNs = nowNs;
            SDL_Log("[LIGHTNING] track %u, night %u, weather %u: %s; sky %s, bolt %s; next strike in %.1f s",
                    unsigned(app->getMemory<x86::reg32>(0x6fd4ac)), unsigned(app->getMemory<x86::reg32>(0x6fd4c8)),
                    unsigned(app->getMemory<x86::reg32>(0x6fd4cc)), stormy ? "stormy" : "no storm",
                    s.skyDrawn ? "open" : "roofed (flash dimmed, no bolt)", s.lineSeen ? "in view" : "out of view",
                    s.next < 0.0 ? -1.0 : s.next - s.time);
        }
    }
    if (!stormy || !raceIsRunning() || (setting <= 0.0f && thunderSetting() <= 0.0f))
    {
        s.strike.on = false;
        s.next = -1.0;
        s.lastNs = 0;
        win32::glide2x::lightning(0.0f, 0.0f, 0.0f, none);
        return;
    }
    // The port's time, on while the race's clock ticks.
    const Uint64 now = SDL_GetTicksNS();
    const x86::reg32 clock = app->getMemory<x86::reg32>(bolt::kClock);
    if (clock != s.clock)
    {
        s.clock = clock;
        s.tickedNs = now;
    }
    const bool running = s.tickedNs != 0 && float(double(now - s.tickedNs) * 1e-9) < bolt::kStandsAfter;
    if (running && s.lastNs != 0)
        s.time += double(SDL_min(float(double(now - s.lastNs) * 1e-9), bolt::kLongestFrame));
    s.lastNs = now;

    if (s.next < 0.0)
        s.next = s.time + double(s.between(bolt::kFirstLeast, bolt::kFirstMost));
    Strike& k = s.strike;
    if (!k.on && s.time >= s.next)
        startStrike(s);
    float flash = 0.0f, shine = 0.0f;
    if (k.on)
    {
        const float t = float(s.time - k.at);
        const float light = envelope(k, t);
        flash = setting * bolt::kFlash * (1.0f + (bolt::kFarFlash - 1.0f) * k.near) * light;
        if (!s.skyDrawn)
            flash *= bolt::kRoofFlash;
        // The bolt itself: the strokes' light, lingering a little longer in the eye.
        const float linger = bolt::kBoltLinger * std::exp(-t / bolt::kAfterglowSeconds);
        shine = s.skyDrawn && s.lineSeen ? setting * bolt::kBolt * SDL_min(1.2f, SDL_max(light, linger)) : 0.0f;
        // Gone to nothing while the thunder is still on its way: the pass left alone.
        if (flash < bolt::kUnseen)
            flash = 0.0f;
        if (shine < bolt::kUnseen)
            shine = 0.0f;
        if (!k.thundered && s.time >= k.thunderAt)
        {
            k.thundered = true;
            const float level = thunderSetting() * (bolt::kThunderNear + (bolt::kThunderFar - bolt::kThunderNear) * k.near);
            const float seconds = bolt::kRumbleNear + (bolt::kRumbleFar - bolt::kRumbleNear) * k.near;
            const float crack = k.near < bolt::kCrackWithin ? 1.0f - k.near / bolt::kCrackWithin : 0.0f;
            if (level > 0.0f)
                thunderSound(++s.strikes, level, seconds, crack, k.pan);
            if (SDL_getenv("NFS_LIGHTNING_TRACE"))
                SDL_Log("[LIGHTNING] thunder %u: %.0f%% of the range, loudness %.2f, %.1f s, crack %.2f, pan %.2f",
                        s.strikes, double(k.near * 100.0f), double(level), double(seconds), double(crack),
                        double(k.pan));
        }
        if (t > bolt::kStrikeSeconds && k.thundered)
        {
            k.on = false;
            s.next = s.time + (s_test ? double(bolt::kTestGap)
                                      : double(s.between(bolt::kGapLeast, bolt::kGapMost)));
        }
    }
    win32::glide2x::lightning(flash, shine, k.seed, shine > 0.0f ? s.line : none);
}

}  // namespace nfs3hp
