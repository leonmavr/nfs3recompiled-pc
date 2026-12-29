#include <nfs3hp.h>
#include "native_career.h"
#include "native_guest.h"
#include "native_ai.h"
#include "native_exhausts.h"
#include "native_nitro.h"
#include "native_emp.h"
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <vector>

/* Port: the race's dust, grit and sparks, the port's own (NFS_PARTICLES).
 *
 * The game makes a particle with sub_4ca850 (its kind in eax, thirteen
 * arguments, ret 0x34: where, three floats; a scale; two directions of three;
 * how fast, three) into its pool of 600 (0x7ddfd0) and draws each as a
 * picture from gamedata/render/pc/sfx.fsh: kind 2 the dust and dirt thrown up
 * off the road (grey, the picture's colour), kind 5 what comes off grass,
 * kind 3 a spark of a collision (thirty to a burst).  particleSpawn
 * (native_effects.cpp, hooked at its top) hands those kinds -- and kind 10,
 * the spray off a wet road -- here instead,
 * and the game's are not made:
 *
 * - The dirt becomes grains -- small clumps with ragged edges, thrown up and
 *   out, falling back under gravity, settling where they land -- and now and
 *   then a puff of fine dust that hangs, spreads and fades.  How many to each
 *   of the game's grows with the speed it was thrown at (1.5 and one more for
 *   every 4 m/s, times NFS_PARTICLES), and how high and far they go with it.
 *   Their colour is the ground's they came from: the renderer takes it from
 *   the picture where they were thrown (sand on a desert, snow on snow, mud).
 * - Off grass the grains are blades: long, thin and a little bent, tumbling
 *   as they flutter down (EffectParticle::turn), a greener shade of the
 *   ground -- and grains after all where that ground is not green.
 * - On snow the game's dust becomes frost, and every wheel on snow throws it:
 *   sharp chips of ice in white, cyan and light grey, and a lot of fine snow
 *   spray, lighter and spreading wider than dirt (throwFrost,
 *   frostFromWheels, NFS_SNOW_SPRAY).
 * - Spray off a wet road (kind 10) becomes a pale mist billowing out behind
 *   the wheels and fine drops thrown up, both more the faster (throwSpray).
 * - The smoke off a wheel spinning or locked (kind 6) becomes the port's own
 *   (throwSmoke, NFS_TYRE_SMOKE): a heavy dark cloud of its own colour that
 *   comes off the tread low, drags, falls and lies on the road, and is gone in
 *   its six and a half to eight seconds -- thicker the harder the tyre is
 *   scrubbed, from the speed and
 *   the seconds of braking (tyreSmoke).  It comes off whenever a tyre mark is
 *   laid, when a wheel spins up at low speed, and whenever the game's squeak
 *   would sound: a slide, a spin, a locked wheel.  Off a wheel on grass that
 *   kind is still grass thrown up instead.
 * - A spark is a short white-hot streak that cools through yellow and orange
 *   to red as it falls, thrown at the game's speed with a little scatter.
 *
 * Each frame (as the main view's sky is drawn, its view known: particlesFrame)
 * they are moved by the race's clock -- standing with it -- turned into the
 * view and handed to the renderer (glide2x::effectParticles), which draws them
 * over the world before its whole-picture pass (ThrashRenderer::drawParticles),
 * each one's shape made from its seed rather than a picture.  Not in split
 * screen, where there is more than one view, nor without that renderer: the
 * game's own then.
 *
 * And the exhaust flames (NFS_EXHAUST_FLAMES, native_exhausts.cpp): a car that
 * shifts up throws one out of each exhaust it has marked, a second long -- grown
 * to its size in a fifth of it, trembling there, then out -- in the colour the
 * car's exhausts.json names, #f2380a where it names none.  A car revving at a
 * standstill -- at the start, throttle down, the engine at the top of its revs
 * -- pops them out one exhaust at a time instead, every quarter of a second or
 * so.  A hard downshift, and lifting off at the top of the revs, pop half a
 * one instead (popFlame) -- a racing car's overrun crackle.  Every car of the
 * race, the opponents' too, the player's; a car with no exhausts marked has
 * none.  Each throws a pool of its light on the road under the car
 * (EffectParticle::Glow, NFS_FLAME_LIGHT), coming up and going out with it. */
namespace nfs3hp
{

void standingsClearMarkers();                                  // native_standings.cpp
void standingsSetMarker(x86::reg32 car, float x, float y);

/* Whether the track it names rains or snows (nfs3hp_main.cpp, the weather's
 * "type" in its 3trNNw.hrz: 1 rain, 2 snow). */
bool trackRains(x86::reg32 track);
void wheelContact(win32::WinApplication* app, x86::reg32 car, int wheel, float at[3]);   // below

namespace
{

struct Particle
{
    float p[3], v[3];
    float origin[3];       // where it was thrown from, for the ground's colour
    float floor;           // the height it settles at
    float age, life;
    float size, grow;      // metres; per second (a saturating cloud: a share of the way a second)
    float sizeMax;         // where a saturating cloud's size stops (0: it just grows)
    float aspect;          // its height over its width (1: square)
    float seed;
    float alpha;
    float colour[3];
    /* Where a spark, a drop or a flake was last drawn, in the picture's pixels
     * (the main view's own projection of it a frame ago): the streak runs from
     * there to where it is now, so the view's own motion between the frames
     * -- the car at speed -- is part of it.  Cleared across a cut, and never
     * taken from another view's (projectParticles). */
    float last[2];
    bool hasLast;
    bool settled;
    bool noGround;         // its own colour, not the ground's (spray)
    bool light;            // snow: it drifts down, lighter and spreading more than dirt
    bool frost;            // off a tyre on snow (s_frostCount)
    int type;              // EffectParticle::Type
    // A leaf's (windLeaves): how it lies in the picture and how it spins, how
    // far it has tumbled about its length and how fast, and how dry it is.
    float turn, spin, tumble, tumbleRate, dry;
    bool blown;            // dust on the wind (windDust): moved by its gust (moveDust)
    float lastMirror[2];   // where the mirror drew it a frame ago (projectParticles)
    bool hasLastMirror;
    bool behind;           // weather made for the mirror alone (fallWeather): the main view leaves it out
    bool kicked;           // a leaf thrown up off the road by a wheel (leavesFromWheels), not the wind's
};

/* Snow throws a great many more grains than the first frost did; the pool grew
 * with it, so a full road does not turn into the churn of a full pool. */
constexpr std::size_t kMost = 9600;
std::vector<Particle> s_particles;
/* How many flakes and drops are in the air: a storm makes a great many, and
 * they are not to crowd the dust, the smoke and the sparks out of the pool. */
std::size_t s_weatherCount = 0;
constexpr std::size_t kMostWeather = 2200;   // enough for the heaviest shower (NFS_WEATHER_MAX)
/* The frost is kept under as many (between them, the chips, the spray and the
 * clouds), so that it too leaves the smoke and the weather their room. */
std::size_t s_frostCount = 0;
constexpr std::size_t kMostFrost = 6000;
std::size_t s_leafCount = 0;   // leaves in the air (windLeaves)
std::size_t s_kickedCount = 0;   // leaves thrown up off the road (leavesFromWheels)

/* An exhaust flame: which of the car's exhausts it burns at, in the car's own
 * space, and how far through its second of life it is.  It does not move --
 * not on the car, and not with the road either: it stays at the pipe's mouth it
 * was lit at as the car goes, growing, trembling and going out there. */
struct Flame
{
    x86::reg32 car;    // the car it burns on, its exhausts moving with it
    const CarExhausts* exhausts;   // that car's exhausts and body (native_exhausts.cpp's, kept for the race)
    float at[3];       // the mouth of the exhaust in that car's space, a little out of it
    float aim[3];      // the way that exhaust blows, in that car's space
    float age, life;   // seconds; a second
    float size;        // the radius it grows to, metres
    float light;       // how much light it throws on the road, 0 to 1
    bool jet;          // one of the nitro's, not a shift's or an overrun's
    float down;        // a jet's: how far down it this one is, 0 at the pipe to 1 at the tail
    float seed;
    float colour[3];
};
constexpr std::size_t kMostFlames = 160;   // a car of seven tips burning nitro keeps some 120 in the air
/* The bottle of nitro burning throws a jet out of every exhaust for as long as
 * it burns: one every kNitroEvery seconds, drawn out along the pipe rather than
 * balled up at its mouth -- kNitroLength times an ordinary flame's length at
 * full burn, and only kNitroRadius times as thick.  A flame is a round glow, so
 * a long one is kNitroBeads of them strung back along the exhaust's own way.
 * A flame lives a second, so the ones in the air overlap into a stream -- each
 * growing, trembling and fading as it goes, so the stream moves. */
constexpr float kNitroEvery = 0.12f;    // s between two jets out of a tip
constexpr float kNitroLength = 2.25f;   // times an ordinary flame's length, at full burn
constexpr float kNitroRadius = 1.3f;    // times an ordinary flame's radius
constexpr int kNitroBeads = 2;          // flames strung out along the one jet
/* How hard the bottle must burn for a jet to be lit: its burn eases out over
 * about a fifth of a second when it goes out, and below this the flames it
 * would throw are a pixel at the pipe's mouth and nothing more -- lit forever
 * after, as the burn never quite reaches nought. */
constexpr float kJetLeast = 0.2f;
constexpr float kNitroPool = 0.5f;      // the light the jet throws, times an ordinary flame's
constexpr float kNitroDim = 0.7f;       // a bead's colour, times the car's flame
/* The licks of a jet: one noise for all of its flames, run back along it.  The
 * clock wraps where the noise does (256 by 256), so nothing jumps. */
constexpr float kJetFlow = 7.0f;        // of the noise's cells a second
constexpr float kJetWrap = 256.0f;
constexpr float kJetTremble = 0.04f;    // of its radius: the whole jet's, not each flame's own
float s_jetFlow = 0.0f;                 // how far it has run
std::vector<Flame> s_flames;
x86::reg32 s_gear[16];   // each car's gear, as last seen: a shift up is a flame
float s_pop[16];         // seconds until a car revving at rest pops its next flame
float s_crackle[16];     // seconds until an engine on the overrun pops its next
float s_jet[16];         // seconds until a car burning nitro throws its next jet
bool s_jetLit[16];       // and whether it was when the frame before last looked
float s_revs[16];        // each car's revs a frame ago: rising fast is being revved
bool s_revsKnown[16];
float s_saidRevs[16];    // the revs NFS_EXHAUSTS_TRACE last said of a car at rest
unsigned s_traced[16];   // what NFS_EXHAUSTS_TRACE has said of each: 1 a shift up, 2 a rev
std::uint32_t s_random = 0x9e3779b9u;
x86::sreg32 s_clock = -1;

float random01()
{
    s_random ^= s_random << 13;
    s_random ^= s_random >> 17;
    s_random ^= s_random << 5;
    return float(s_random >> 8) / 16777216.0f;
}

float smoothStep(float edge0, float edge1, float x)
{
    const float t = SDL_max(0.0f, SDL_min(1.0f, (x - edge0) / (edge1 - edge0)));
    return t * t * (3.0f - 2.0f * t);
}

float randomRange(float lo, float hi)
{
    return lo + (hi - lo) * random01();
}

float setting()
{
    static const float value = [] {
        const char* text = SDL_getenv("NFS_PARTICLES");
        if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(text));
        return parsed > 0.0f ? SDL_min(parsed, 3.0f) : 1.0f;
    }();
    return value;
}

/* The smoke off a wheel spinning or locked (the game's kind 6, throwSmoke):
 * NFS_TYRE_SMOKE, on; a number up to 3 for more and thicker, 0 or off for the
 * game's. */
float smokeSetting()
{
    static const float value = [] {
        const char* text = SDL_getenv("NFS_TYRE_SMOKE");
        if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(text));
        return parsed > 0.0f ? SDL_min(parsed, 3.0f) : 1.0f;
    }();
    return value;
}

/* The weather's own flakes and drops (kinds 7 and 8, throwWeather): what falls
 * is the port's, NFS_WEATHER_PARTICLES on; the game's pictures there are squares
 * cut out of nothing (TODOs.md), a translucent box round every flake. */
bool weatherSetting()
{
    static const bool value = [] {
        const char* text = SDL_getenv("NFS_WEATHER_PARTICLES");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return value;
}

/* The wheels' spray off a wet road (kind 10, throwSpray): NFS_WHEEL_SPRAY, on;
 * 0 or off for none.  It was off while the game's own spray still showed as
 * turned squares; the game's sprites are no longer drawn at all
 * (gameSprites()), so the port's is what a wet road throws. */
bool spraySetting()
{
    static const bool value = [] {
        const char* text = SDL_getenv("NFS_WHEEL_SPRAY");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return value;
}

/* Frost off a tyre on snow (throwFrost, frostFromWheels): NFS_SNOW_SPRAY, on;
 * 0 or off for none. */
bool snowSetting()
{
    static const bool value = [] {
        const char* text = SDL_getenv("NFS_SNOW_SPRAY");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return value;
}

float argument(win32::WinApplication* app, x86::CPU& cpu, int k)
{
    return app->getMemory<float>(cpu.esp + 4 + 4 * x86::reg32(k));
}

/* NFS_PERF_TRACE: what the particles cost, counted over a second. */
struct ParticleCost
{
    unsigned frames = 0, added = 0, replaced = 0;
    std::size_t most = 0;
    double frameMs = 0.0, mirrorMs = 0.0;
} s_cost;

bool perfTracing()
{
    static const bool on = SDL_getenv("NFS_PERF_TRACE") != nullptr;
    return on;
}

/* A particle into the pool; a full one gives up a particle in turn, in place
 * (2026-11-17: the oldest was erased from the front, every particle after it
 * moved down a place -- 300 KB moved for each one added once the rain's spray
 * filled the pool, hundreds a frame: the rain's lag). */
std::size_t s_replace = 0;   // the next to give up its place in a full pool

/* Tyre smoke, per car of the race: how thick it is now (tyreSmoke), how long
 * the brake has been held, the speed a frame ago (the opponents have no pedals
 * to read), how long its hard accelerating has eased off while it smoked (a
 * drift), and when it last made a cloud and how many ticks until the next (race
 * ticks). */
float s_smokeThick[16];
float s_brakeSeconds[16];
float s_wasSpeed[16];
bool s_wasMoving[16];
float s_easySeconds[16];   // its acceleration has been low this long, and it smokes
bool s_drifting[16];
x86::sreg32 s_smokeAt[16];
x86::sreg32 s_smokeGap[16];

void add(const Particle& particle)
{
    ++s_cost.added;
    if (s_particles.size() >= kMost)
    {
        ++s_cost.replaced;
        s_replace %= s_particles.size();
        s_particles[s_replace++] = particle;
        return;
    }
    s_particles.reserve(kMost);
    s_particles.push_back(particle);
}

void throwDirt(const float at[3], const float velocity[3], bool grass, int most = 24, bool dust = true)
{
    const float speed = std::sqrt(velocity[0] * velocity[0] + velocity[1] * velocity[1] + velocity[2] * velocity[2]);
    const float pace = SDL_min(speed / 30.0f, 1.5f);
    const int grains = int((2.0f + speed / 3.0f) * (grass ? 1.5f : 1.0f) * setting() + random01());
    for (int k = 0; k < SDL_min(grains, most); ++k)
    {
        Particle g{};
        for (int i = 0; i < 3; ++i)
        {
            g.p[i] = at[i] + randomRange(-0.25f, 0.25f);
            g.origin[i] = at[i];
        }
        g.p[1] = at[1] + randomRange(0.0f, 0.15f);
        const float out = randomRange(0.6f, 2.2f) * (0.5f + pace);
        const float turn = randomRange(0.0f, 6.2832f);
        g.v[0] = velocity[0] * randomRange(0.35f, 0.7f) + std::cos(turn) * out;
        g.v[2] = velocity[2] * randomRange(0.35f, 0.7f) + std::sin(turn) * out;
        g.v[1] = randomRange(1.2f, 3.5f) * (0.6f + pace);
        g.floor = at[1] - 0.05f;
        g.life = randomRange(0.7f, 1.5f);
        g.size = grass ? randomRange(0.022f, 0.045f) : randomRange(0.015f, 0.045f) * (random01() < 0.12f ? 1.8f : 1.0f);
        g.seed = random01();
        g.alpha = 1.0f;
        g.colour[0] = 0.62f; g.colour[1] = 0.52f; g.colour[2] = 0.40f;
        g.type = grass ? EffectParticle::Blade : EffectParticle::Grain;
        add(g);
    }
    // Fine dust: more of it the faster.
    if (dust && random01() < (grass ? 0.1f + speed / 120.0f : 0.45f + speed / 30.0f) * setting())
    {
        Particle d{};
        for (int i = 0; i < 3; ++i)
        {
            d.p[i] = at[i] + randomRange(-0.3f, 0.3f);
            d.origin[i] = at[i];
        }
        d.p[1] = at[1] + 0.12f;
        d.v[0] = velocity[0] * randomRange(0.2f, 0.45f) + randomRange(-0.6f, 0.6f);
        d.v[2] = velocity[2] * randomRange(0.2f, 0.45f) + randomRange(-0.6f, 0.6f);
        d.v[1] = randomRange(0.1f, 0.55f) * (0.5f + pace);
        d.floor = at[1] - 0.05f;
        d.life = randomRange(1.2f, 2.4f);
        d.size = randomRange(0.35f, 0.65f);
        d.grow = randomRange(0.9f, 1.6f) * (0.6f + pace);
        d.seed = random01();
        d.alpha = randomRange(0.35f, 0.6f);
        d.colour[0] = 0.7f; d.colour[1] = 0.63f; d.colour[2] = 0.52f;
        d.type = EffectParticle::Puff;
        add(d);
    }
}

/* Golden straw blades and warm dust thrown up when a car smashes a haystack
 * (native_world_objects.cpp). */
void throwHayBurstImpl(const float at[3], const float velocity[3])
{
    const float scale = setting();
    if (scale <= 0.0f)
        return;
    const float speed = std::sqrt(velocity[0] * velocity[0] + velocity[1] * velocity[1] + velocity[2] * velocity[2]);
    const float pace = SDL_min(speed / 28.0f, 1.5f);
    const int blades = SDL_min(int(36.0f * scale + 0.5f), 64);
    for (int k = 0; k < blades; ++k)
    {
        Particle g{};
        const float turn = randomRange(0.0f, 6.2832f);
        const float spread = randomRange(0.15f, 1.1f);
        g.p[0] = at[0] + std::cos(turn) * spread;
        g.p[1] = at[1] + randomRange(0.15f, 1.45f);
        g.p[2] = at[2] + std::sin(turn) * spread;
        for (int i = 0; i < 3; ++i)
            g.origin[i] = g.p[i];
        const float out = randomRange(1.2f, 3.8f) * (0.5f + pace);
        g.v[0] = velocity[0] * randomRange(0.35f, 0.85f) + std::cos(turn) * out;
        g.v[2] = velocity[2] * randomRange(0.35f, 0.85f) + std::sin(turn) * out;
        g.v[1] = randomRange(2.0f, 5.5f) * (0.55f + 0.65f * pace);
        g.floor = at[1] - 0.05f;
        g.life = randomRange(1.0f, 2.2f);
        g.size = randomRange(0.04f, 0.085f);
        g.seed = random01();
        g.alpha = 1.0f;
        const float tint = randomRange(0.84f, 1.12f);
        g.colour[0] = SDL_min(1.0f, 0.84f * tint);
        g.colour[1] = SDL_min(1.0f, 0.69f * tint);
        g.colour[2] = SDL_min(1.0f, 0.34f * tint);
        g.type = EffectParticle::Blade;
        add(g);
    }
    const int puffs = SDL_min(int(4.0f * scale + 0.5f), 8);
    for (int k = 0; k < puffs; ++k)
    {
        Particle d{};
        for (int i = 0; i < 3; ++i)
        {
            d.p[i] = at[i] + randomRange(-0.7f, 0.7f);
            d.origin[i] = at[i];
        }
        d.p[1] = at[1] + randomRange(0.35f, 1.05f);
        d.v[0] = velocity[0] * randomRange(0.18f, 0.42f) + randomRange(-0.9f, 0.9f);
        d.v[2] = velocity[2] * randomRange(0.18f, 0.42f) + randomRange(-0.9f, 0.9f);
        d.v[1] = randomRange(0.35f, 1.2f) * (0.5f + pace);
        d.floor = at[1] - 0.05f;
        d.life = randomRange(1.4f, 2.4f);
        d.size = randomRange(0.65f, 1.15f);
        d.grow = randomRange(1.2f, 2.0f) * (0.6f + pace);
        d.seed = random01();
        d.alpha = randomRange(0.35f, 0.55f);
        d.colour[0] = 0.82f; d.colour[1] = 0.72f; d.colour[2] = 0.48f;
        d.type = EffectParticle::Puff;
        add(d);
    }
}

/* Frost off a tyre on snow (throwFrost): a handful of small, sharp chips of
 * ice -- a few sizes, a few more and reaching further the faster the wheel --
 * and a lot of fine snow spray after them: light grains that drift and spread
 * wider than dirt, and now and then a soft cloud of it.  White, cyan and light
 * grey, all their own colour rather than the ground's. */
void throwFrost(const float at[3], const float velocity[3])
{
    const float snow = snowSetting() ? setting() : 0.0f;
    if (snow <= 0.0f || s_frostCount >= kMostFrost)
        return;
    const float speed = std::sqrt(velocity[0] * velocity[0] + velocity[1] * velocity[1] + velocity[2] * velocity[2]);
    const float pace = SDL_min(speed / 30.0f, 1.5f);
    auto tint = [](float r) {
        if (r < 0.5f)
            return std::array<float, 3>{ 0.92f, 0.96f, 1.0f };   // white
        if (r < 0.78f)
            return std::array<float, 3>{ 0.62f, 0.88f, 0.98f };  // cyan
        return std::array<float, 3>{ 0.80f, 0.84f, 0.88f };      // light grey
    };
    // Chips of ice: sharp, of a few sizes, thrown up and out.
    const int chips = int((2.0f + pace * 3.6f) * SDL_min(snow, 2.0f) + random01() * 2.8f);
    for (int k = 0; k < SDL_min(chips, 12) && s_frostCount < kMostFrost; ++k)
    {
        Particle s{};
        for (int i = 0; i < 3; ++i)
            s.p[i] = at[i] + randomRange(-0.22f, 0.22f);
        s.p[1] = at[1] + randomRange(0.02f, 0.16f);
        for (int i = 0; i < 3; i += 2)
            s.v[i] = velocity[i] * randomRange(0.25f, 0.55f) + randomRange(-1.8f, 1.8f) * (0.5f + pace);
        s.v[1] = randomRange(1.0f, 3.0f) * (0.5f + 0.5f * pace);
        s.floor = at[1] - 0.05f;
        s.life = randomRange(0.55f, 1.3f);
        s.size = randomRange(0.015f, 0.04f) * (random01() < 0.2f ? 1.8f : 1.0f);
        s.seed = random01();
        s.alpha = randomRange(0.65f, 0.95f);
        const auto colour = tint(random01());
        for (int i = 0; i < 3; ++i)
            s.colour[i] = colour[std::size_t(i)];
        s.noGround = true;
        s.frost = true;
        s.type = EffectParticle::Frost;
        add(s);
        ++s_frostCount;
    }
    // Snow spray: many small light grains, spreading wider and drifting down.
    const int spray = int((20.0f + pace * 32.0f) * SDL_min(snow, 2.0f) + random01() * 8.0f);
    for (int k = 0; k < SDL_min(spray, 64) && s_frostCount < kMostFrost; ++k)
    {
        Particle d{};
        for (int i = 0; i < 3; ++i)
            d.p[i] = at[i] + randomRange(-0.3f, 0.3f);
        d.p[1] = at[1] + randomRange(0.05f, 0.3f);
        for (int i = 0; i < 3; i += 2)
            d.v[i] = velocity[i] * randomRange(0.2f, 0.5f) + randomRange(-2.2f, 2.2f) * (0.4f + 0.5f * pace);
        d.v[1] = randomRange(0.5f, 1.8f) * (0.5f + 0.4f * pace);
        d.floor = at[1] - 0.05f;
        d.life = randomRange(1.0f, 2.4f);
        d.size = randomRange(0.008f, 0.022f);
        d.grow = 0.05f;
        d.seed = random01();
        d.alpha = randomRange(0.3f, 0.6f);
        const auto colour = tint(random01() < 0.7f ? 0.0f : 0.6f);
        for (int i = 0; i < 3; ++i)
            d.colour[i] = colour[std::size_t(i)];
        d.noGround = true;
        d.light = true;
        d.frost = true;
        d.type = EffectParticle::Grain;
        add(d);
        ++s_frostCount;
    }
    // Now and then the spray's own soft cloud, hanging over the wheel.
    if (random01() < 0.9f * SDL_min(snow, 2.0f) && s_frostCount < kMostFrost)
    {
        Particle c{};
        for (int i = 0; i < 3; ++i)
            c.p[i] = at[i] + randomRange(-0.25f, 0.25f);
        c.p[1] = at[1] + randomRange(0.1f, 0.3f);
        for (int i = 0; i < 3; i += 2)
            c.v[i] = velocity[i] * randomRange(0.25f, 0.5f) + randomRange(-1.0f, 1.0f);
        c.v[1] = randomRange(0.3f, 1.0f) * (0.5f + pace);
        c.floor = at[1] - 0.05f;
        c.life = randomRange(1.0f, 2.0f);
        c.size = randomRange(0.18f, 0.34f) * (0.8f + 0.3f * pace);
        c.grow = randomRange(0.7f, 1.3f) * (0.7f + 0.3f * pace);
        c.seed = random01();
        c.alpha = randomRange(0.16f, 0.28f);
        const auto colour = tint(random01() < 0.6f ? 0.0f : 0.55f);
        for (int i = 0; i < 3; ++i)
            c.colour[i] = colour[std::size_t(i)];
        c.noGround = true;
        c.frost = true;
        c.type = EffectParticle::Puff;
        add(c);
        ++s_frostCount;
    }
}

/* Spray off a wet road (kind 10): a pale mist that billows out behind the
 * wheel and hangs a moment, and fine drops thrown up and falling back; more
 * of both the faster the car it comes from (the nearest one, of the 16 at
 * 0x5e1120) goes.  Its colour is its own -- water, not the ground's (tx -1). */
void throwSpray(win32::WinApplication* app, const float at[3], const float velocity[3])
{
    float speed = 0.0f, carVelocity[3] = { velocity[0], velocity[1], velocity[2] };
    float nearest = 4.0f * 4.0f;
    for (x86::reg32 k = 0; k < 16; ++k)
    {
        const x86::reg32 car = 0x5e1120 + k * 0x9ac;
        const float d[3] = { app->getMemory<float>(car + 0x98) - at[0], app->getMemory<float>(car + 0x9c) - at[1],
                             app->getMemory<float>(car + 0xa0) - at[2] };
        const float distance = d[0] * d[0] + d[1] * d[1] + d[2] * d[2];
        if (distance < nearest)
        {
            nearest = distance;
            for (int i = 0; i < 3; ++i)
                carVelocity[i] = app->getMemory<float>(car + 0xa4 + x86::reg32(i) * 4);
            speed = std::sqrt(carVelocity[0] * carVelocity[0] + carVelocity[1] * carVelocity[1] + carVelocity[2] * carVelocity[2]);
        }
    }
    if (speed < 4.0f)
        return;
    const float pace = SDL_min(speed / 40.0f, 1.5f);
    if (random01() < (0.35f + pace * 0.6f) * setting())
    {
        Particle m{};
        for (int i = 0; i < 3; ++i)
            m.p[i] = at[i] + randomRange(-0.25f, 0.25f);
        m.p[1] = at[1] + randomRange(0.05f, 0.25f);
        for (int i = 0; i < 3; i += 2)
            m.v[i] = carVelocity[i] * randomRange(0.45f, 0.75f) + randomRange(-1.2f, 1.2f) * (0.5f + pace);
        m.v[1] = randomRange(0.3f, 1.2f) * (0.4f + pace);
        m.floor = at[1] - 0.05f;
        m.life = randomRange(0.7f, 1.4f);
        m.size = randomRange(0.3f, 0.55f);
        m.grow = randomRange(1.4f, 2.4f) * (0.5f + pace);
        m.seed = random01();
        m.alpha = randomRange(0.15f, 0.28f) * (0.6f + 0.4f * SDL_min(pace, 1.0f));
        m.colour[0] = 0.7f; m.colour[1] = 0.72f; m.colour[2] = 0.76f;
        m.noGround = true;
        m.type = EffectParticle::Puff;
        add(m);
    }
    const int drops = int((1.0f + speed / 12.0f) * setting() + random01());
    for (int k = 0; k < SDL_min(drops, 8); ++k)
    {
        Particle d{};
        for (int i = 0; i < 3; ++i)
            d.p[i] = at[i] + randomRange(-0.2f, 0.2f);
        for (int i = 0; i < 3; i += 2)
            d.v[i] = carVelocity[i] * randomRange(0.5f, 0.8f) + randomRange(-1.5f, 1.5f);
        d.v[1] = randomRange(1.0f, 3.0f) * (0.5f + pace);
        d.floor = at[1] - 0.05f;
        d.life = randomRange(0.35f, 0.7f);
        d.size = randomRange(0.008f, 0.018f);
        d.seed = random01();
        d.alpha = randomRange(0.35f, 0.6f);
        d.colour[0] = 0.82f; d.colour[1] = 0.85f; d.colour[2] = 0.9f;
        d.noGround = true;
        d.type = EffectParticle::Grain;
        add(d);
    }
}

/* Tyre smoke's density and its way with the air (TODOs.md, 2026-11-19): how
 * thick it is comes from the speed the tyre is scrubbed at and how long the
 * brake has been held -- the speed's bands are 0-50, 50-100, 100-150, 150-200
 * and 200 km/h and up, and the seconds of braking each takes to thicken fully
 * are 1, 2, 2, 4 and 4.  A wheel spun up has the throttle for its density, and
 * a slide how far sideways the tyres are dragged, so smoke comes off even at a
 * standstill.  It is heavy: it leaves the tread with almost no upward speed,
 * drags hard, falls and lies on the road, and is gone by six seconds. */
namespace smoke
{
struct Band
{
    float kph;       // the top of the band
    float seconds;   // how long the brake takes to make the smoke full
};
constexpr Band kBands[] = { { 50.0f, 1.0f }, { 100.0f, 2.0f }, { 150.0f, 2.0f }, { 200.0f, 4.0f }, { 1e9f, 4.0f } };
constexpr std::size_t kBandCount = sizeof(kBands) / sizeof(kBands[0]);
constexpr float kLeastBrake = 0.3f;                  // of the density, at the first touch of the pedal
constexpr float kSlowShare = 0.35f, kFastShare = 1.0f;   // the speed's share at 0 and 200 km/h
constexpr float kDrag = 2.2f;                        // a second
constexpr float kGravity = 3.5f;                     // m/s^2 down
constexpr float kGone = 8.0f;                        // seconds at most, from the moment it is made
constexpr float kGrounding = 0.35f;                  // of its size, its middle above the road once it lies
constexpr float kRise = 0.45f;                       // m/s up at most, before the speed's share
constexpr float kSizeSlow = 0.7f, kSizeFast = 1.05f;
constexpr float kGrow = 0.93f;                       // m a second, while it is in the air
constexpr x86::sreg32 kGapLeast = 3, kGapMost = 6;   // ticks between two clouds from one car
/* The drifting cloud -- a car that holds its speed for a second while its
 * tyres smoke: lighter and slower to fall, it keeps growing until it is full.
 * Its start is set so that, grown, it is about 1.5 times as wide and twice as
 * tall as the ordinary cloud. */
constexpr float kDriftGravity = -0.4f;              // m/s^2 up: it billows
constexpr float kDriftDrag = 1.4f;                   // a second
constexpr float kDriftStart = 0.8f;                  // of the ordinary size, where it begins
constexpr float kDriftWidth = 2.0f, kDriftHeight = 2.8f;   // of the ordinary cloud, fully grown
constexpr float kDriftGrowLeast = 0.8f, kDriftGrowMost = 1.65f;   // share of the way a second
constexpr float kDriftRiseLeast = 0.7f, kDriftRiseMost = 1.8f;     // m/s up
constexpr float kDriftSeconds = 1.0f;                // of low acceleration before it is a drift
constexpr float kEasyAccel = 1.5f;                   // m/s^2: under this is not accelerating hard
}  // namespace smoke

/* The speed's share of the smoke's density, a third at a standstill to all of
 * it from 200 km/h (NFS_TYRE_SMOKE's speed bands). */
float speedShare(float speed)
{
    return smoke::kSlowShare + (smoke::kFastShare - smoke::kSlowShare) * SDL_min(speed * 3.6f / 200.0f, 1.0f);
}

/* How thick a braking wheel's smoke is: a third of the way at once, the rest
 * over the band's seconds, times the speed's share. */
float brakeDensity(float speed, float seconds)
{
    const float kph = speed * 3.6f;
    float span = smoke::kBands[smoke::kBandCount - 1].seconds;
    for (const smoke::Band& band : smoke::kBands)
    {
        if (kph < band.kph)
        {
            span = band.seconds;
            break;
        }
    }
    const float built = SDL_min(seconds / span, 1.0f);
    return speedShare(speed) * (smoke::kLeastBrake + (1.0f - smoke::kLeastBrake) * built);
}

/* Smoke off a wheel spinning, locked or sliding -- the game's kind 6, taken
 * over: a heavy dark cloud that comes off the tread near the ground, drags and
 * falls, and lies there a moment before it fades out.  More of it and thicker
 * the denser the scrub (density, 0 to 1: see smoke above).  A drifting cloud
 * (drifting: the car has held its speed a second while its tyres smoke) starts
 * smaller and lighter, and keeps growing to a size of its own -- about half as
 * wide again and twice as tall. */
void throwSmoke(const float at[3], const float velocity[3], float density, bool drifting)
{
    const float amount = smokeSetting();
    if (amount <= 0.0f)
        return;
    density = SDL_clamp(density, 0.0f, 1.0f);
    const float speed = std::sqrt(velocity[0] * velocity[0] + velocity[1] * velocity[1] + velocity[2] * velocity[2]);
    const float pace = SDL_min(speed / 30.0f, 1.2f);
    const int clouds = int(1.0f + density * 2.0f * amount + random01() * 0.6f);
    for (int k = 0; k < SDL_min(clouds, 3); ++k)
    {
        Particle m{};
        // Its own size, and its own a little taller or wider than it is.
        const float base = randomRange(0.18f, 0.34f) * (smoke::kSizeSlow + (smoke::kSizeFast - smoke::kSizeSlow) * pace);
        m.size = base;
        m.aspect = randomRange(0.85f, 1.15f);
        for (int i = 0; i < 3; ++i)
            m.p[i] = at[i] + randomRange(-0.16f, 0.16f);
        m.p[1] = at[1] + randomRange(0.01f, 0.12f);
        for (int i = 0; i < 3; i += 2)
            m.v[i] = velocity[i] * randomRange(0.15f, 0.35f) + randomRange(-1.0f, 1.0f) * (0.3f + 0.35f * pace);
        m.v[1] = randomRange(0.05f, smoke::kRise) * (0.4f + 0.4f * pace);
        m.floor = at[1] - 0.05f;
        m.life = SDL_min(smoke::kGone, randomRange(smoke::kGone - 1.5f, smoke::kGone) * randomRange(0.97f, 1.03f));
        m.grow = smoke::kGrow * (0.5f + 0.4f * pace) * (0.7f + 0.3f * density);
        if (drifting)
        {
            /* Lighter and slower to fall, and growing until it is full: its
             * grow is the share of the way there a second, its sizeMax where
             * it stops.  Grown, it is kDriftWidth as wide and kDriftHeight as
             * tall as the ordinary cloud. */
            m.size = base * smoke::kDriftStart * randomRange(0.9f, 1.1f);
            m.sizeMax = base * smoke::kDriftWidth * randomRange(0.9f, 1.1f);
            m.aspect = (smoke::kDriftHeight / smoke::kDriftWidth) * randomRange(0.9f, 1.1f);
            m.p[1] = at[1] + randomRange(0.01f, 0.16f);
            m.v[1] = randomRange(smoke::kDriftRiseLeast, smoke::kDriftRiseMost) * (0.5f + 0.5f * pace);
            m.grow = randomRange(smoke::kDriftGrowLeast, smoke::kDriftGrowMost) * (0.85f + 0.3f * pace);
        }
        m.seed = random01();
        m.alpha = randomRange(0.26f, 0.44f) * (0.45f + 0.55f * density) * SDL_min(1.0f, 0.6f + pace);
        if (drifting)
            m.alpha *= 0.9f;   // a bigger cloud is a little thinner
        const float grey = randomRange(0.14f, 0.21f);
        for (int i = 0; i < 3; ++i)
            m.colour[i] = grey;
        m.noGround = true;
        m.type = EffectParticle::Smoke;
        add(m);
    }
}

/* What falls out of the sky, off the game's own flakes and drops (kinds 7 and
 * 8): a raindrop is a short bright streak, a snowflake a small soft speck, both
 * where the game made its own and moving as it had it -- its speed and its size
 * as it gave them.  Rain or snow is the track's (the "type" in its
 * 3trNNw.hrz, 1 rain and 2 snow).  The game's pictures of them are squares with
 * nothing cutting them out, so a flake that came near the lens was a box of
 * dimmed picture over the view. */
void throwWeather(win32::WinApplication* app, const float at[3], const float velocity[3], float scale)
{
    if (s_weatherCount >= kMostWeather)
        return;   // as many as the pool keeps of them
    ++s_weatherCount;
    bool rains = true;   // without a track of its own, the weather is the rain's
    if (const x86::reg32 track = app->getMemory<x86::reg32>(0x6fd4ac))
        rains = trackRains(track);
    Particle w{};
    for (int i = 0; i < 3; ++i)
    {
        w.p[i] = at[i];
        w.origin[i] = at[i];
        w.v[i] = velocity[i];
    }
    w.seed = random01();
    w.noGround = true;
    /* Its floor is its caller's to say (fallWeather); left at 0, a drop on a
     * track lying below the world's 0 was under it as soon as it was made, and
     * was put up there and bounced: the rain gone from those tracks. */
    w.floor = at[1] - 40.0f;
    w.alpha = rains ? randomRange(0.5f, 0.85f) : randomRange(0.6f, 0.95f);
    if (rains)
    {
        w.life = randomRange(0.35f, 0.7f);
        w.size = SDL_clamp(scale, 0.004f, 0.03f);
        w.colour[0] = 0.72f;
        w.colour[1] = 0.78f;
        w.colour[2] = 0.9f;
        w.type = EffectParticle::Droplet;
    }
    else
    {
        w.life = randomRange(1.2f, 2.6f);
        w.size = SDL_clamp(scale, 0.01f, 0.06f);
        w.colour[0] = 0.94f;
        w.colour[1] = 0.96f;
        w.colour[2] = 1.0f;
        w.type = EffectParticle::Flake;
    }
    add(w);
}


x86::reg32 playerCar(win32::WinApplication* app);   // below

/* The weather the port makes itself (fallWeather): rain or snow falling round
 * the camera, as much on average as the game threw -- the game's own drops and
 * flakes (kinds 7 and 8) are counted, not drawn, and their rate is the mean --
 * and no longer the same all race long: a slow noise brings showers and lulls,
 * from a little of it up to NFS_WEATHER_MAX times the mean (2.5).  Where the
 * game throws none to measure, kFallbackRain or kFallbackSnow a second is the
 * mean.  Each starts somewhere in a cylinder round where the camera will be in
 * a moment and falls until it reaches the ground under the player's car. */
namespace weather
{
constexpr float kMaxDefault = 2.5f;          // NFS_WEATHER_MAX: the heaviest, against the mean
constexpr float kNoiseMean = 0.3124f;        // the mean of the squared noise below, worked out
constexpr float kNoiseSeconds = 9.0f;        // between two of the noise's knots: a shower over half a minute or so
constexpr float kMeasureSeconds = 3.0f;      // the game's rate, averaged over
constexpr float kFewest = 20.0f;             // a second: the game throwing fewer than this is not a rate
constexpr float kFallbackRain = 700.0f;      // drops a second, where the game throws none
constexpr float kFallbackSnow = 120.0f;      // flakes a second
/* NFS_WEATHER_MIN (0.3): the least that falls, of the fallback, however few the
 * game throws -- its own rate eased away to nothing after a time on one track
 * (2026-11-28: the drops on the lens still came, the sky's stopped) -- so the
 * weather has its lulls but is never zero while it is raining. */
constexpr float kLeastShare = 0.3f;
constexpr float kLeastDensity = 0.2f;        // of the mean, in the noise's lowest
/* The game's rate, as many in the air at once as the game's had: its drops
 * lived about half a second, as these take to reach the ground; its flakes
 * under two seconds, where these drift down for six. */
constexpr float kRainMatch = 1.0f, kSnowMatch = 0.3f;
/* The mirror looks back at where the car has been, and rain made ahead of it
 * has reached the ground by then: while a mirror is drawn this share as much
 * again falls behind the car, seen in it alone. */
constexpr float kMirrorShare = 0.6f;
constexpr float kMirrorAhead = 0.3f;         // s along the car's way: how far it goes while a drop falls
constexpr float kMirrorBack = 11.0f;         // m behind the mirror's eye
constexpr float kRadius = 14.0f;             // m round the camera they start in
constexpr float kAhead = 0.5f;               // s along the camera's way the cylinder is centred
constexpr float kLowest = -1.0f, kHighest = 7.0f;   // m: where they start, against the camera's height
constexpr float kRainFall = 9.0f, kSnowFall = 1.0f; // m/s down as they start
constexpr float kRainSize = 0.012f, kSnowSize = 0.03f;
constexpr float kRainLife = 1.6f, kSnowLife = 9.0f; // s at most, if no ground stops them first
}  // namespace weather

float s_gameWeather = 0.0f;       // the game's drops and flakes thrown since the last frame
float s_gameWeatherRate = 0.0f;   // and a second, averaged
bool s_gameWeatherSeen = false;   // this race the game has thrown them at a rate (kFewest or more)
bool s_skyless = false;           // this frame drew no sky: under a roof (particlesSkyless)
float s_weatherOwed = 0.0f;       // this frame's share of one not yet made
float s_mirrorOwed = 0.0f;        // and of the mirror's own
float s_camera[3] = {};           // where the main view's camera is (particlesFrame)
bool s_cameraKnown = false;
float s_cameraWas[3] = {};        // where it was a frame before
float s_forward[3] = {};          // the way it looked, a frame before
bool s_viewWas = false;
/* The view turned or jumped since the last frame: the look-back key round the
 * car, a replay's cut, another car's camera.  Nothing is streaked across a cut
 * -- a drop would run from one side of the picture to the other as a line. */
bool s_cut = false;
/* The mirror's view, as last drawn: its eye, the way it looks, and in which
 * frame (s_frame) -- what it drew before that is no streak's start. */
float s_mirrorEye[3] = {}, s_mirrorForward[3] = {};
std::uint32_t s_frame = 0, s_mirrorFrame = 0;
bool mirrorShown()
{
    return s_mirrorFrame != 0 && s_frame - s_mirrorFrame <= 1;
}

/* NFS_WEATHER_MAX: the heaviest the weather comes, against the mean (2.5); 1
 * keeps it as the game had it, steady. */
float weatherMax()
{
    static const float value = [] {
        const char* text = SDL_getenv("NFS_WEATHER_MAX");
        const float parsed = text && *text ? float(SDL_atof(text)) : weather::kMaxDefault;
        return parsed >= 1.0f && parsed <= 10.0f ? parsed : weather::kMaxDefault;
    }();
    return value;
}

/* How much is falling now, against the mean: lo + (max - lo) n^2, n a smooth
 * noise from 0 to 1 over the race's time, lo chosen so the mean is 1. */
float weatherDensity(float seconds)
{
    auto knot = [](int k) {
        std::uint32_t h = std::uint32_t(k) * 0x9e3779b1u;
        h ^= h >> 15;
        h *= 0x85ebca6bu;
        h ^= h >> 13;
        return float(h & 0xffffff) / float(0x1000000);
    };
    const float at = seconds / weather::kNoiseSeconds;
    const int k = int(std::floor(at));
    const float u = smoothStep(0.0f, 1.0f, at - float(k));
    const float n = knot(k) + (knot(k + 1) - knot(k)) * u;
    const float most = weatherMax();
    const float least = SDL_max(weather::kLeastDensity, (1.0f - most * weather::kNoiseMean) / (1.0f - weather::kNoiseMean));
    return least + (most - least) * n * n;
}

bool weatherTracing()
{
    static const bool on = SDL_getenv("NFS_WEATHER_TRACE") != nullptr;
    return on;
}

void fallWeather(win32::WinApplication* app, float dt)
{
    const float measured = s_gameWeather / dt;
    s_gameWeather = 0.0f;
    s_gameWeatherRate += (measured - s_gameWeatherRate) * (1.0f - std::exp(-dt / weather::kMeasureSeconds));
    if (!s_cameraKnown || app->getMemory<x86::reg32>(0x6fd4cc) == 0)
        return;   // no weather, or no view to make it round
    bool rains = true;
    if (const x86::reg32 track = app->getMemory<x86::reg32>(0x6fd4ac))
        rains = trackRains(track);
    /* The port's own mean only on a track where the game throws none: once it
     * has this race, fewer is the game's own doing -- under a roof, in a
     * tunnel, where it throws none -- and the rain eases off with its rate
     * (kMeasureSeconds) and comes back with it.  Taken for "none to measure",
     * the fallback rained a full shower down the tunnels (Lost Canyons,
     * 2026-11-21). */
    if (s_gameWeatherRate >= weather::kFewest)
        s_gameWeatherSeen = true;
    const float mean = s_gameWeatherRate >= weather::kFewest || s_gameWeatherSeen
                           ? s_gameWeatherRate * (rains ? weather::kRainMatch : weather::kSnowMatch)
                       : rains ? weather::kFallbackRain
                               : weather::kFallbackSnow;
    const float seconds = float(app->getMemory<x86::reg32>(0x7d3684)) / 64.0f;
    const float density = weatherDensity(seconds);
    static const float leastShare = [] {
        const char* text = SDL_getenv("NFS_WEATHER_MIN");
        const float parsed = text && *text ? float(SDL_atof(text)) : weather::kLeastShare;
        return parsed >= 0.0f && parsed <= 1.0f ? parsed : weather::kLeastShare;
    }();
    const float fewest = leastShare * (rains ? weather::kFallbackRain : weather::kFallbackSnow);
    s_weatherOwed += SDL_max(mean, fewest) * density * dt;
    /* Under a roof the game draws no sky (skylessFrameDone, native_render.cpp):
     * none starts there, and what is falling runs out. */
    const bool covered = s_skyless;
    if (covered)
        s_weatherOwed = 0.0f;
    s_mirrorOwed = covered || !mirrorShown() ? 0.0f : s_mirrorOwed + SDL_max(mean, fewest) * density * dt * weather::kMirrorShare;
    // The ground: the lowest of the player's wheels; and where the camera is going.
    const x86::reg32 car = playerCar(app);
    float ground = s_camera[1] - 3.0f, ahead[3] = { 0.0f, 0.0f, 0.0f };
    if (car)
    {
        float low = 1e9f;
        for (int w = 0; w < 4; ++w)
        {
            float contact[3];
            wheelContact(app, car, w, contact);
            low = SDL_min(low, contact[1]);
        }
        if (low < 1e8f)
            ground = low;
        for (int i = 0; i < 3; ++i)
            ahead[i] = app->getMemory<float>(car + 0xa4 + 4 * x86::reg32(i)) * weather::kAhead;
    }
    int made = 0;
    auto makeOne = [&](float middleX, float middleZ) -> Particle& {
        const float angle = randomRange(0.0f, 6.2832f);
        const float r = weather::kRadius * std::sqrt(random01());   // even over the disc
        const float at[3] = { middleX + r * std::cos(angle),
                              s_camera[1] + randomRange(weather::kLowest, weather::kHighest),
                              middleZ + r * std::sin(angle) };
        const float fall = rains ? weather::kRainFall : weather::kSnowFall;
        const float velocity[3] = { randomRange(-0.3f, 0.3f), -fall * randomRange(0.85f, 1.15f), randomRange(-0.3f, 0.3f) };
        throwWeather(app, at, velocity, rains ? weather::kRainSize : weather::kSnowSize);
        Particle& w = s_particles.back();
        w.floor = ground;
        w.life = rains ? randomRange(0.6f, 1.0f) * weather::kRainLife : randomRange(0.6f, 1.0f) * weather::kSnowLife;
        ++made;
        return w;
    };
    for (; s_weatherOwed >= 1.0f && s_weatherCount < kMostWeather; s_weatherOwed -= 1.0f)
        makeOne(s_camera[0] + ahead[0], s_camera[2] + ahead[2]);
    constexpr float kAlong = weather::kMirrorAhead / weather::kAhead;
    for (; s_mirrorOwed >= 1.0f && s_weatherCount < kMostWeather; s_mirrorOwed -= 1.0f)
        makeOne(s_mirrorEye[0] + ahead[0] * kAlong + s_mirrorForward[0] * weather::kMirrorBack,
                s_mirrorEye[2] + ahead[2] * kAlong + s_mirrorForward[2] * weather::kMirrorBack).behind = true;
    s_weatherOwed = SDL_min(s_weatherOwed, 1.0f);   // what the pool had no room for is not owed
    s_mirrorOwed = SDL_min(s_mirrorOwed, 1.0f);
    if (weatherTracing())
    {
        static float said = 0.0f;
        if (seconds - said >= 1.0f || seconds < said)
        {
            said = seconds;
            SDL_Log("[WEATHER] %s: the game throws %.0f a second%s, now %.2f of the mean (most %.1f): %d this "
                    "frame, %zu in the air%s",
                    rains ? "rain" : "snow", double(s_gameWeatherRate),
                    s_gameWeatherRate >= weather::kFewest ? ""
                    : s_gameWeatherSeen               ? " (few: the game's own lull, a roof)"
                                                      : " (too few: the port's own mean)",
                    double(density),
                    double(weatherMax()), made, s_weatherCount, covered ? " (under a roof: none starts)" : "");
        }
    }
}


/* Port: the gusts that blow things across the road -- the leaves on the tracks
 * of trees (windLeaves) and the dust on the desert's (windDust).  Each kind has
 * its own gust, its own times (GustTimes), and its own things in the air; the
 * gust and the place a thing starts are worked out the same way for both.
 *
 * Every now and then a gust (gapLeast to gapMost seconds apart, the first
 * firstLeast to firstMost seconds into a race) blows across the road for
 * gustLeast to gustMost seconds, at speedLeast to speedMost m/s, from one side
 * of the camera's way to the other, slanted along the road by at most across;
 * it rises and dies away over rise seconds.  While it blows, things start on
 * the side it comes from, ahead of the camera, and it carries them over the
 * road. */
struct GustTimes
{
    float firstLeast, firstMost;        // s into a race to the first gust
    float gapLeast, gapMost;            // s from one gust's end to the next
    float testGapLeast, testGapMost;    // the same, under the kind's _TEST switch
    float gustLeast, gustMost;          // s a gust blows
    float rise;                         // s it takes to rise and to die away
    float speedLeast, speedMost;        // m/s
    float densityLeast;                 // a gust's things, against the fullest
    float across;                       // the wind's slant along the road, most
    float liftLeast, liftMost;          // m/s up: a gust lifts what it carries a little
};

struct Gust
{
    float clock = -1.0f;       // the race's seconds, as last seen (-1: none yet)
    float next = -1.0f;        // when the next gust starts (-1: none planned)
    float from = 0.0f, to = 0.0f;   // the gust blowing now, its start and end
    float wind[3] = {};        // where it blows, m/s at its fullest
    float density = 0.0f;
    float owed = 0.0f;         // the share of a thing not yet started
    float owedMore = 0.0f;     // and of a second kind of thing (dust: its clouds)
    float now[3] = {};         // the air's motion this frame, m/s (moveLeaf, moveDust)
};

Gust s_gust;       // the leaves' (windLeaves)
Gust s_dustGust;   // the dust's (windDust)

/* The level way the camera looks, of unit length. */
void levelForward(float level[3])
{
    level[0] = s_forward[0];
    level[1] = 0.0f;
    level[2] = s_forward[2];
    const float length = std::sqrt(level[0] * level[0] + level[2] * level[2]);
    if (length > 1e-3f)
    {
        level[0] /= length;
        level[2] /= length;
    }
    else
        level[0] = 1.0f;
}

/* The gust this frame: a new race starts a new plan; a gust is started when
 * one is due and `blowing` (the kind's track, its switch on, the camera
 * known).  Sets g.now, the air's motion, and returns how much of the gust
 * blows (0 to 1).  `tag` names the kind in the trace (nullptr: none). */
float stepGust(Gust& g, float seconds, const GustTimes& t, bool blowing, bool test, const char* tag)
{
    if (seconds < g.clock || g.clock < 0.0f)
    {
        g = Gust{};   // a new race
        g.next = seconds + randomRange(t.firstLeast, t.firstMost);
    }
    g.clock = seconds;
    if (blowing && s_cameraKnown && seconds >= g.next && seconds >= g.to)
    {
        // A new gust, across the way the camera looks: from its left or its right, a little slanted.
        float level[3];
        levelForward(level);
        const float side = random01() < 0.5f ? -1.0f : 1.0f;
        const float slant = randomRange(-t.across, t.across);
        const float speed = randomRange(t.speedLeast, t.speedMost);
        float dir[3] = { side * level[2] + slant * level[0], 0.0f, -side * level[0] + slant * level[2] };
        const float d = std::sqrt(dir[0] * dir[0] + dir[2] * dir[2]);
        for (int i = 0; i < 3; ++i)
            g.wind[i] = dir[i] / d * speed;
        g.wind[1] = randomRange(t.liftLeast, t.liftMost);
        g.from = seconds;
        g.to = seconds + randomRange(t.gustLeast, t.gustMost);
        g.density = randomRange(t.densityLeast, 1.0f);
        g.next = g.to + (test ? randomRange(t.testGapLeast, t.testGapMost) : randomRange(t.gapLeast, t.gapMost));
        if (tag)
            SDL_Log("[%s] t %.1f: a gust from the %s at %.1f m/s for %.1f s, %.0f%% of the most; the next at %.1f", tag,
                    double(seconds), side < 0.0f ? "right" : "left", double(speed), double(g.to - g.from),
                    double(g.density * 100.0f), double(g.next));
    }
    // The air now: the gust's rise, its fullness and its dying away.
    const float rise = smoothStep(g.from, g.from + t.rise, seconds) * (1.0f - smoothStep(g.to - t.rise, g.to, seconds));
    for (int i = 0; i < 3; ++i)
        g.now[i] = g.wind[i] * rise;
    return rise;
}

/* Where the things a gust carries start, this frame: the level way the camera
 * looks, the way upwind, the road's height (the lowest of the player's
 * wheels), and how far the car goes in `aheadOfCar` seconds -- so they start
 * where the car will be, not where it was. */
struct GustStart
{
    float level[3], upwind[3], ahead[3];
    float ground, speed;
};

bool gustStart(win32::WinApplication* app, const Gust& g, float aheadOfCar, GustStart& s)
{
    s.speed = std::sqrt(g.wind[0] * g.wind[0] + g.wind[2] * g.wind[2]);
    if (s.speed < 1e-3f)
        return false;
    s.upwind[0] = -g.wind[0] / s.speed;
    s.upwind[1] = 0.0f;
    s.upwind[2] = -g.wind[2] / s.speed;
    levelForward(s.level);
    const x86::reg32 car = playerCar(app);
    s.ground = s_camera[1] - 1.5f;
    s.ahead[0] = s.ahead[1] = s.ahead[2] = 0.0f;
    if (car)
    {
        float low = 1e9f;
        for (int w = 0; w < 4; ++w)
        {
            float contact[3];
            wheelContact(app, car, w, contact);
            low = SDL_min(low, contact[1]);
        }
        if (low < 1e8f)
            s.ground = low;
        for (int i = 0; i < 3; i += 2)
            s.ahead[i] = app->getMemory<float>(car + 0xa4 + 4 * x86::reg32(i)) * aheadOfCar;
    }
    return true;
}

/* Port: leaves on the wind (NFS_LEAVES, on; a number up to 3 for more, 0 or
 * off for none), on the tracks of trees -- Hometown and Country Woods
 * (kTracks) -- in any weather and at any hour.  While a gust blows (kTimes),
 * leaves start on the side it comes from, at every distance ahead of the
 * camera and at every height up to a tree's, and it carries them over the
 * road, fluttering, spinning and tumbling as they fall.  Between gusts the
 * last of them settle on the road and are gone.  Each is one of the atlas's
 * eight (tools/generate_leaves.py), its colour picked from green through
 * yellow and orange to brown (kPalette), darker at night and in the weather.
 * None start under a roof (s_skyless).  NFS_LEAVES_TEST blows them on every
 * track, a gust every few seconds; NFS_LEAVES_TRACE logs each gust. */
namespace leaves
{
constexpr x86::reg32 kTracks[] = { 0, 4 };              // [0x6fd4ac]: Hometown, Country Woods
constexpr GustTimes kTimes = {
    3.0f, 8.0f,     // the first gust, s into a race
    5.0f, 15.0f,    // s between gusts
    1.0f, 3.0f,     // and under NFS_LEAVES_TEST
    3.0f, 8.0f,     // s a gust blows
    1.0f,           // s to rise and to die away
    4.0f, 12.0f,    // m/s
    0.4f,           // a gust's leaves, against the fullest
    0.25f,          // the wind's slant along the road, most
    0.2f, 0.8f,     // m/s: a gust lifts them a little
};
constexpr float kRate = 40.0f;                          // leaves a second, a full gust at NFS_LEAVES 1
constexpr std::size_t kMost = 400;                      // in the air at once
constexpr float kAheadLeast = 4.0f, kAheadMore = 30.0f; // m ahead of the camera they start: to this plus the gust's speed
constexpr float kAheadOfCar = 0.6f;                     // s along the player's way the start is put
constexpr float kSideLeast = 6.0f, kSideMost = 16.0f;   // m upwind of the camera's line
constexpr float kLowest = 0.2f, kHighest = 5.0f;        // m over the road
constexpr float kSizeLeast = 0.06f, kSizeMost = 0.1f;   // m: half a leaf's length
constexpr float kLife = 10.0f;                          // s at most in the air
constexpr float kLying = 1.2f;                          // s on the road before it is gone
constexpr float kFall = 0.7f;                           // m/s down, in still air
constexpr float kFlutter = 1.1f;                        // m/s: its flutter up and down, and across
constexpr float kGrip = 1.6f;                           // a second: how fast the air takes it
constexpr float kCatch = 0.6f;                          // the least share of the wind's speed a leaf takes
constexpr float kNight = 0.38f, kWeather = 0.8f;        // its colour, at night and in the weather
constexpr float kPalette[][3] = {
    { 0.33f, 0.52f, 0.16f }, { 0.58f, 0.62f, 0.18f }, { 0.82f, 0.66f, 0.16f },
    { 0.80f, 0.42f, 0.12f }, { 0.55f, 0.22f, 0.10f }, { 0.42f, 0.30f, 0.17f },
};
constexpr int kColours = int(sizeof kPalette / sizeof kPalette[0]);
}  // namespace leaves

/* NFS_LEAVES, NFS_DUST: 1 on; up to 3, more of them; 0 or off, none. */
float windSetting(const char* name)
{
    const char* text = SDL_getenv(name);
    if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
        return 1.0f;
    if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
        return 0.0f;
    const float parsed = float(SDL_atof(text));
    return parsed > 0.0f ? SDL_min(parsed, 3.0f) : 1.0f;
}

float leavesSetting()
{
    static const float value = windSetting("NFS_LEAVES");
    return value;
}

/* A leaf in the air: it goes with the air (s_gust.now) a little behind it, as
 * much of it as it catches (its seed), falls as a leaf does, and flutters --
 * up and down and from side to side; it spins in the picture and tumbles end
 * over end.  On the road it lies a moment and is gone. */
void moveLeaf(Particle& q, float dt)
{
    if (q.settled)
        return;
    const float catches = leaves::kCatch + (1.0f - leaves::kCatch) * q.seed;
    const float phase = q.seed * 37.0f + q.age * (2.0f + 3.0f * q.seed);
    const float target[3] = {
        s_gust.now[0] * catches + leaves::kFlutter * std::sin(phase * 0.7f) * 0.6f,
        s_gust.now[1] * catches - leaves::kFall + leaves::kFlutter * std::sin(phase),
        s_gust.now[2] * catches + leaves::kFlutter * std::cos(phase * 0.9f) * 0.6f,
    };
    const float take = 1.0f - std::exp(-leaves::kGrip * dt);
    for (int i = 0; i < 3; ++i)
    {
        q.v[i] += (target[i] - q.v[i]) * take;
        q.p[i] += q.v[i] * dt;
    }
    q.turn += q.spin * dt;
    q.tumble += q.tumbleRate * dt;
    if (q.p[1] < q.floor)
    {
        q.p[1] = q.floor;
        q.v[0] = q.v[1] = q.v[2] = 0.0f;
        q.settled = true;
        q.life = SDL_min(q.life, q.age + leaves::kLying);
    }
}

void windLeaves(win32::WinApplication* app, float dt)
{
    static const bool s_test = SDL_getenv("NFS_LEAVES_TEST") != nullptr;
    static const bool s_trace = SDL_getenv("NFS_LEAVES_TRACE") != nullptr;
    const float setting = leavesSetting();
    const x86::reg32 track = app->getMemory<x86::reg32>(0x6fd4ac);
    bool trees = s_test;
    for (const x86::reg32 k : leaves::kTracks)
        trees = trees || track == k;
    const float seconds = float(app->getMemory<x86::reg32>(0x7d3684)) / 64.0f;
    Gust& g = s_gust;
    const float rise = stepGust(g, seconds, leaves::kTimes, trees && setting > 0.0f, s_test, s_trace ? "LEAVES" : nullptr);
    if (!trees || setting <= 0.0f || !s_cameraKnown)
        return;
    if (seconds >= g.to || s_skyless)
    {
        g.owed = 0.0f;
        return;
    }
    g.owed += leaves::kRate * setting * g.density * rise * dt;
    GustStart s;
    if (!gustStart(app, g, leaves::kAheadOfCar, s))
        return;
    const bool night = app->getMemory<x86::reg32>(0x6fd4c8) != 0;
    const bool weather = app->getMemory<x86::reg32>(0x6fd4cc) != 0;
    const float dim = (night ? leaves::kNight : 1.0f) * (weather ? leaves::kWeather : 1.0f);
    int made = 0;
    for (; g.owed >= 1.0f && s_leafCount < leaves::kMost; g.owed -= 1.0f, ++made, ++s_leafCount)
    {
        const float forward = randomRange(leaves::kAheadLeast, leaves::kAheadMore + s.speed);
        const float out = randomRange(leaves::kSideLeast, leaves::kSideMost);
        Particle q{};
        for (int i = 0; i < 3; i += 2)
            q.p[i] = s_camera[i] + s.ahead[i] + s.level[i] * forward + s.upwind[i] * out;
        q.floor = s.ground;
        q.p[1] = s.ground + randomRange(leaves::kLowest, leaves::kHighest);
        for (int i = 0; i < 3; ++i)
        {
            q.origin[i] = q.p[i];
            q.v[i] = g.now[i] * 0.5f;
        }
        q.life = leaves::kLife * randomRange(0.7f, 1.0f);
        q.size = randomRange(leaves::kSizeLeast, leaves::kSizeMost);
        q.seed = random01();
        q.alpha = 1.0f;
        q.noGround = true;
        q.type = EffectParticle::Leaf;
        // Its colour: between two of the palette's neighbours, at random.
        const float pick = random01() * float(leaves::kColours - 1);
        const int k = SDL_min(int(pick), leaves::kColours - 2);
        const float u = pick - float(k);
        for (int i = 0; i < 3; ++i)
            q.colour[i] = (leaves::kPalette[k][i] + (leaves::kPalette[k + 1][i] - leaves::kPalette[k][i]) * u) * dim;
        q.dry = random01() * 0.6f + 0.15f * float(k);
        q.turn = randomRange(0.0f, 6.2832f);
        q.spin = randomRange(-4.0f, 4.0f);
        q.tumble = randomRange(0.0f, 6.2832f);
        q.tumbleRate = randomRange(2.0f, 9.0f) * (random01() < 0.5f ? -1.0f : 1.0f);
        add(q);
    }
    g.owed = SDL_min(g.owed, 1.0f);
    if (s_trace)
    {
        static float said = 0.0f;
        if (seconds - said >= 1.0f || seconds < said)
        {
            said = seconds;
            SDL_Log("[LEAVES] t %.1f: the gust at %.0f%%, %d started this frame, %zu in the air", double(seconds),
                    double(rise * 100.0f), made, s_leafCount);
        }
    }
}

/* Port: dust on the wind (NFS_DUST, on; a number up to 3 for more, 0 or off
 * for none), on the desert's tracks -- Redrock Ridge and Lost Canyons
 * (kTracks) -- as the leaves blow on Hometown's (windLeaves), but more often
 * and thicker (kTimes against the leaves').  While a gust blows, two things
 * start on the side it comes from: a great many fine grains of sand, low over
 * the road and thinning out up to kGrainHighest, and a few soft clouds of
 * dust that roll along the ground, growing and fading as they go.  The wind
 * takes both nearly at its own speed, the grains swirling in it and falling out
 * of it slowly once it drops.  The sand's colour is the track's (kColour),
 * lighter than the ground (kLighter) and darker at night.  Only with the
 * weather off: wet sand does not blow.  None starts under a roof (s_skyless,
 * Lost Canyons' tunnel).  NFS_DUST_TEST blows it on every
 * track, a gust every few seconds; NFS_DUST_TRACE logs each gust. */
namespace dust
{
constexpr x86::reg32 kTracks[] = { 1, 5 };              // [0x6fd4ac]: Redrock Ridge, Lost Canyons
constexpr float kColour[][3] = {                        // the sand's, kTracks' in order
    { 0.80f, 0.56f, 0.38f },                            // Redrock's red
    { 0.78f, 0.64f, 0.46f },                            // the canyons' ochre
};
constexpr float kTestColour[3] = { 0.78f, 0.62f, 0.45f };   // NFS_DUST_TEST on another track
constexpr GustTimes kTimes = {
    2.0f, 6.0f,     // the first gust, s into a race
    3.0f, 9.0f,     // s between gusts: more often than the leaves' 5 to 15
    1.0f, 3.0f,     // and under NFS_DUST_TEST
    3.0f, 7.0f,     // s a gust blows
    1.2f,           // s to rise and to die away
    6.0f, 14.0f,    // m/s
    0.5f,           // a gust's dust, against the thickest
    0.3f,           // the wind's slant along the road, most
    0.1f, 0.5f,     // m/s: a gust lifts it a little
};
/* Seen from the car, which is what counts: grains of a real size (a
 * millimetre) are under a pixel from a few metres on, and sand on the sand
 * behind it.  So a grain here is a speck the size of a small leaf's half, lit
 * lighter than the ground (kLighter), and the clouds are thick enough to see
 * the road through them dimmed (2026-12-10: the first, 1 to 4 cm grains and 10
 * to 22% clouds, showed nothing). */
constexpr float kGrainRate = 110.0f;                    // grains a second, a full gust at NFS_DUST 1 (the leaves' 40)
constexpr float kPuffRate = 12.0f;                      // clouds a second, the same
constexpr std::size_t kMostGrains = 1100;               // in the air at once
constexpr std::size_t kMostPuffs = 120;
constexpr float kAheadLeast = 2.0f, kAheadMore = 25.0f; // m ahead of the camera they start: to this plus the gust's speed
constexpr float kAheadOfCar = 0.6f;                     // s along the player's way the start is put
constexpr float kSideLeast = 2.0f, kSideMost = 14.0f;   // m upwind of the camera's line
constexpr float kGrainLowest = 0.1f, kGrainHighest = 2.5f;    // m over the road; most of them low (squared)
constexpr float kPuffLowest = 0.3f, kPuffHighest = 1.5f;      // m over the road, the cloud's centre
constexpr float kGrainSizeLeast = 0.025f, kGrainSizeMost = 0.05f;   // m: a speck's half-width
constexpr float kPuffSizeLeast = 1.5f, kPuffSizeMost = 2.8f;        // m: a cloud's half-width as it starts
constexpr float kPuffGrowLeast = 0.4f, kPuffGrowMost = 0.8f;        // m a second it grows by
constexpr float kGrainAlphaLeast = 0.7f, kGrainAlphaMost = 1.0f;
constexpr float kPuffAlphaLeast = 0.28f, kPuffAlphaMost = 0.45f;
constexpr float kLighter = 1.25f;                       // the dust's colour against the sand's: lit in the air
constexpr float kGrainLifeLeast = 3.0f, kGrainLifeMost = 5.0f;      // s
constexpr float kPuffLifeLeast = 4.0f, kPuffLifeMost = 7.0f;        // s
constexpr float kGrainFall = 0.35f;                     // m/s down, a grain's, in still air
constexpr float kPuffRise = 0.05f;                      // m/s up, a cloud's
constexpr float kSwirl = 0.9f;                          // m/s: a grain's swirl in the wind; a cloud's half of it
constexpr float kGrip = 2.2f;                           // a second: how fast the air takes a grain; a cloud kPuffGrip of it
constexpr float kPuffGrip = 0.6f;
constexpr float kCatch = 0.75f;                         // the least share of the wind's speed it takes
constexpr float kLying = 0.3f;                          // s a grain lies on the road before it is gone
constexpr float kGrainFadeIn = 0.3f, kPuffFadeIn = 0.7f;   // s to come into sight (projectParticles)
constexpr float kNight = 0.35f;                         // its colour at night
}  // namespace dust

std::size_t s_dustGrains = 0, s_dustPuffs = 0;   // dust in the air (windDust)

float dustSetting()
{
    static const float value = windSetting("NFS_DUST");
    return value;
}

/* Dust in the air: it goes with the air (s_dustGust.now), nearly at its speed,
 * swirling in it; a grain falls out of it slowly and lies on the road a moment,
 * a cloud rolls along low and grows as it goes. */
void moveDust(Particle& q, float dt)
{
    if (q.settled)
        return;
    const bool puff = q.type == EffectParticle::Puff;
    const float catches = dust::kCatch + (1.0f - dust::kCatch) * q.seed;
    const float phase = q.seed * 53.0f + q.age * (1.5f + 2.5f * q.seed);
    const float swirl = dust::kSwirl * (puff ? 0.5f : 1.0f);
    const float* now = s_dustGust.now;
    const float target[3] = {
        now[0] * catches + swirl * std::sin(phase * 0.8f),
        now[1] * catches + (puff ? dust::kPuffRise : -dust::kGrainFall) + swirl * 0.6f * std::sin(phase),
        now[2] * catches + swirl * std::cos(phase * 0.9f),
    };
    const float take = 1.0f - std::exp(-dust::kGrip * (puff ? dust::kPuffGrip : 1.0f) * dt);
    for (int i = 0; i < 3; ++i)
    {
        q.v[i] += (target[i] - q.v[i]) * take;
        q.p[i] += q.v[i] * dt;
    }
    if (puff)
    {
        q.size += q.grow * dt;
        q.p[1] = SDL_max(q.p[1], q.floor + 0.3f * q.size);   // rolling along the ground, not into it
        return;
    }
    if (q.p[1] < q.floor)
    {
        q.p[1] = q.floor;
        q.v[0] = q.v[1] = q.v[2] = 0.0f;
        q.settled = true;
        q.life = SDL_min(q.life, q.age + dust::kLying);
    }
}

void windDust(win32::WinApplication* app, float dt)
{
    static const bool s_test = SDL_getenv("NFS_DUST_TEST") != nullptr;
    static const bool s_trace = SDL_getenv("NFS_DUST_TRACE") != nullptr;
    const float setting = dustSetting();
    const x86::reg32 track = app->getMemory<x86::reg32>(0x6fd4ac);
    const float* colour = s_test ? dust::kTestColour : nullptr;
    for (std::size_t k = 0; k < sizeof dust::kTracks / sizeof dust::kTracks[0]; ++k)
        if (track == dust::kTracks[k])
            colour = dust::kColour[k];
    const bool desert = colour != nullptr;
    const float seconds = float(app->getMemory<x86::reg32>(0x7d3684)) / 64.0f;
    Gust& g = s_dustGust;
    const float rise = stepGust(g, seconds, dust::kTimes, desert && setting > 0.0f, s_test, s_trace ? "DUST" : nullptr);
    if (!desert || setting <= 0.0f || !s_cameraKnown)
        return;
    const bool weather = app->getMemory<x86::reg32>(0x6fd4cc) != 0;
    if (seconds >= g.to || s_skyless || weather)
    {
        g.owed = g.owedMore = 0.0f;
        return;
    }
    const bool night = app->getMemory<x86::reg32>(0x6fd4c8) != 0;
    const float blow = setting * g.density * rise * dt;
    g.owed += dust::kGrainRate * blow;
    g.owedMore += dust::kPuffRate * blow;
    GustStart s;
    if (!gustStart(app, g, dust::kAheadOfCar, s))
        return;
    const float dim = night ? dust::kNight : 1.0f;
    auto start = [&](Particle& q, float lowest, float highest, bool low) {
        const float forward = randomRange(dust::kAheadLeast, dust::kAheadMore + s.speed);
        const float out = randomRange(dust::kSideLeast, dust::kSideMost);
        for (int i = 0; i < 3; i += 2)
            q.p[i] = s_camera[i] + s.ahead[i] + s.level[i] * forward + s.upwind[i] * out;
        q.floor = s.ground;
        const float u = random01();
        q.p[1] = s.ground + lowest + (highest - lowest) * (low ? u * u : u);
        for (int i = 0; i < 3; ++i)
        {
            q.origin[i] = q.p[i];
            q.v[i] = g.now[i] * 0.7f;
        }
        q.seed = random01();
        q.noGround = true;
        q.blown = true;
        const float shade = randomRange(0.9f, 1.1f) * dust::kLighter;
        for (int i = 0; i < 3; ++i)
            q.colour[i] = SDL_min(colour[i] * shade, 1.0f) * dim;
    };
    int grains = 0, puffs = 0;
    for (; g.owed >= 1.0f && s_dustGrains < dust::kMostGrains; g.owed -= 1.0f, ++grains, ++s_dustGrains)
    {
        Particle q{};
        start(q, dust::kGrainLowest, dust::kGrainHighest, true);
        q.life = randomRange(dust::kGrainLifeLeast, dust::kGrainLifeMost);
        q.size = randomRange(dust::kGrainSizeLeast, dust::kGrainSizeMost);
        q.alpha = randomRange(dust::kGrainAlphaLeast, dust::kGrainAlphaMost);
        q.type = EffectParticle::Grain;
        add(q);
    }
    for (; g.owedMore >= 1.0f && s_dustPuffs < dust::kMostPuffs; g.owedMore -= 1.0f, ++puffs, ++s_dustPuffs)
    {
        Particle q{};
        start(q, dust::kPuffLowest, dust::kPuffHighest, false);
        q.life = randomRange(dust::kPuffLifeLeast, dust::kPuffLifeMost);
        q.size = randomRange(dust::kPuffSizeLeast, dust::kPuffSizeMost);
        q.grow = randomRange(dust::kPuffGrowLeast, dust::kPuffGrowMost);
        q.alpha = randomRange(dust::kPuffAlphaLeast, dust::kPuffAlphaMost);
        q.type = EffectParticle::Puff;
        add(q);
    }
    g.owed = SDL_min(g.owed, 1.0f);
    g.owedMore = SDL_min(g.owedMore, 1.0f);
    if (s_trace)
    {
        static float said = 0.0f;
        if (seconds - said >= 1.0f || seconds < said)
        {
            said = seconds;
            SDL_Log("[DUST] t %.1f: the gust at %.0f%%, %d grains and %d clouds started this frame, %zu and %zu in the air",
                    double(seconds), double(rise * 100.0f), grains, puffs, s_dustGrains, s_dustPuffs);
        }
    }
}

constexpr float kOutOfPipe = 0.06f;     // m: how far out of its pipe a flame burns

/* Puts a flame `out` metres out of a pipe, the way the pipe blows. */
void placeFlame(Flame& flame, const ExhaustTip& tip, float out)
{
    const float mouth[3] = { tip.x, tip.y, tip.z };
    for (int i = 0; i < 3; ++i)
    {
        flame.aim[i] = tip.aim[i];
        flame.at[i] = mouth[i] + tip.aim[i] * out;
    }
}

/* One flame out of one of a car's exhausts, where the marking tool put it, in
 * the model's own space -- x to the car's right, y up, z forward -- which is the
 * car's own space here: its centre is at +0x98 and its axes at +0xc0 (right),
 * +0xcc (up) and +0xd8 (forward).  A hand's width out of the pipe, so it is out
 * of the body and shows from behind.  Which tip is the caller's.  A pop of the
 * overrun is half a flame (`scale` 0.5), and throws half the light. */
void throwFlame(const CarExhausts& exhausts, x86::reg32 car, std::size_t tip, float scale = 1.0f)
{
    Flame flame{};
    flame.car = car;
    flame.exhausts = &exhausts;
    placeFlame(flame, exhausts.tips[tip], kOutOfPipe);
    flame.life = 1.0f;
    flame.size = SDL_clamp(exhausts.tips[tip].radius * 2.6f, 0.05f, 0.16f) * scale;
    flame.light = exhausts.tips[tip].lightsRoad() ? scale : 0.0f;
    flame.seed = random01();
    for (int i = 0; i < 3; ++i)
        flame.colour[i] = exhausts.flame[i];
    if (s_flames.size() >= kMostFlames)
        s_flames.erase(s_flames.begin());   // the oldest makes room
    s_flames.push_back(flame);
}

/* A shift up: a flame out of each of the car's exhausts at once. */
void throwFlames(const CarExhausts& exhausts, x86::reg32 car)
{
    for (std::size_t tip = 0; tip < exhausts.tips.size(); ++tip)
        throwFlame(exhausts, car, tip);
}

/* The nitro's jet out of one of a car's exhausts: kNitroBeads flames, each
 * kNitroRadius times an ordinary flame's radius, strung back along the pipe so
 * the whole is kNitroLength times as long -- tip to tail exactly that, the row
 * of them spaced to just overlap.  `strength` is how hard the bottle burns, and
 * it is how much light the jet throws, not how big it is: a jet drawn at the
 * last ember of a burn would be a speck a pixel wide at the pipe's mouth, and
 * flames are only lit above kJetLeast anyway. */
void throwJet(const CarExhausts& exhausts, x86::reg32 car, std::size_t tip, float strength)
{
    /* An ordinary flame's own two measures: its radius, and the whole of it
     * (a diameter).  The jet is so many of each. */
    const float ordinary = SDL_clamp(exhausts.tips[tip].radius * 2.6f, 0.05f, 0.16f);
    const float radius = ordinary * kNitroRadius;
    const float length = 2.0f * ordinary * kNitroLength;
    const float step = (length - 2.0f * radius) / float(SDL_max(1, kNitroBeads - 1));
    for (int bead = 0; bead < kNitroBeads; ++bead)
    {
        Flame flame{};
        flame.car = car;
        flame.exhausts = &exhausts;
        placeFlame(flame, exhausts.tips[tip], kOutOfPipe + radius + step * float(bead));
        flame.life = 1.0f;
        flame.size = radius;
        flame.jet = true;
        flame.down = (radius + step * float(bead)) / length;
        /* Only the bead at the pipe's mouth lights the road: a whole jet of them
         * laid over the tarmac is a sun, not a glow. */
        flame.light = bead == 0 && exhausts.tips[tip].lightsRoad() ? kNitroRadius * strength * kNitroPool : 0.0f;
        flame.seed = float(tip) * 37.0f;   // its pipe's own stretch of the noise: all its flames share it
        /* Dimmed, the beads of a jet add up to about one flame's brightness --
         * laid over each other they would burn white through the middle. */
        for (int i = 0; i < 3; ++i)
            flame.colour[i] = exhausts.flame[i] * kNitroDim;
        /* As throwFlame: the oldest flame makes room for a new one. */
        if (s_flames.size() >= kMostFlames)
            s_flames.erase(s_flames.begin());
        s_flames.push_back(flame);
    }
}

/* A pop of the overrun -- a downshift, or the throttle lifted at the top of the
 * revs: one exhaust, half the size, a crackle rather than a flame. */
void popFlame(const CarExhausts& exhausts, x86::reg32 car)
{
    const std::size_t tip = std::size_t(random01() * float(exhausts.tips.size())) % exhausts.tips.size();
    throwFlame(exhausts, car, tip, 0.5f);
}

/* The engine's redline in rpm: the car's own data table (at [car+0x528], the one
 * the AI's pull comes from) keeps it at +0x1c4, and the drivetrain drives to it
 * -- redline less 200 rpm at full demand (0x406200, its `fild [eax+0x1c4]`), the
 * rev counter's needle at the dial's end.  Zero where the car has no table yet. */
x86::reg32 redline(win32::WinApplication* app, x86::reg32 car)
{
    const x86::reg32 table = app->getMemory<x86::reg32>(car + 0x528);
    /* Where the port maps guest memory: the image's sections from 0x400000, then
     * the simulated 128 MB above them (memmap.cpp, s_addressOffset), no further
     * than 0x11000000.  Anything else is not a table, and reading it would fault.
     * The game's own drivetrain subscribes to the same pointer for the same
     * number (sub_406160), so a car in the race has one -- the car's data, set
     * when it was loaded. */
    if (table < 0x400000 || table >= 0x11000000)
        return 0;
    const x86::sreg32 rpm = app->getMemory<x86::sreg32>(table + 0x1c4);
    return (rpm >= 2000 && rpm <= 20000) ? x86::reg32(rpm) : 0;   // if it is what we think it is
}

/* How much light the exhaust flames throw on the road (NFS_FLAME_LIGHT, on;
 * a number up to 3 for more, 0 or off for none). */
float flameLightSetting()
{
    static const float value = [] {
        const char* text = SDL_getenv("NFS_FLAME_LIGHT");
        if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(text));
        return parsed > 0.0f ? SDL_min(parsed, 3.0f) : 1.0f;
    }();
    return value;
}

bool tracing()
{
    static const bool on = SDL_getenv("NFS_EXHAUSTS_TRACE") != nullptr;
    return on;
}

/* The car the game's first view follows -- the first player's -- as every hook
 * that needs to know finds it: [0x5e10b0] is the view, its car eight bytes in
 * (sub_422bd0).  Zero where there is no view yet. */
x86::reg32 playerCar(win32::WinApplication* app)
{
    const x86::reg32 view = app->getMemory<x86::reg32>(0x5e10b0);
    return view ? x86::reg32(app->getMemory<x86::reg32>(view + 8)) : 0;
}

/* What the cars' engines are doing, each frame, for a flame out of the exhausts:
 * a car that has just shifted up (the game's 1 is neutral, 2 the first forward
 * gear, and 0x64 "none yet") throws them all; a car held at the top of its revs
 * with the throttle down and no speed (the start line) pops one now and then,
 * an exhaust at a time, as a limiter does.  Every car of the race is looked at
 * -- the opponents' as much as the player's -- a car in it being one with a
 * record of its own. */
void engineFlames(win32::WinApplication* app, float dt)
{
    /* The clock standing -- a pause, the HUD editor over the frozen picture --
     * throws nothing: a flame lit then would never age (move is not called), so
     * every frame of it would leave one more of them at the pipe's mouth, a
     * speck drawn as a pixel and never put out.  What was burning when the
     * clock stopped goes with it, rather than standing frozen there. */
    if (!(dt > 0.0f))
    {
        s_flames.clear();
        return;
    }
    auto f = [app](x86::reg32 address) { return app->getMemory<float>(address); };
    const bool trace = tracing();
    const x86::reg32 player = playerCar(app);
    for (x86::reg32 k = 0; k < 16; ++k)
    {
        const x86::reg32 car = 0x5e1120 + k * 0x9ac;
        const x86::reg32 record = app->getMemory<x86::reg32>(car + 0x220);
        if (record < 0x6fd52c || record >= 0x6fd52c + 16 * 0x6c || (record - 0x6fd52c) % 0x6c)
        {
            s_gear[k] = 0;   // not in the race: nothing remembered of it
            s_pop[k] = 0.0f;
            s_crackle[k] = 0.0f;
            s_jet[k] = 0.0f;
            s_jetLit[k] = false;
            s_revsKnown[k] = false;
            s_saidRevs[k] = 0.0f;
            s_traced[k] = 0;
            continue;
        }
        const CarExhausts* exhausts = carExhausts(app, car);
        if (!exhausts)
            continue;   // this car has none marked, and so shows no flames
        const x86::reg32 gear = app->getMemory<x86::reg8>(car + 0x50b);
        const x86::reg32 was = s_gear[k];
        s_gear[k] = gear;
        const float vx = f(car + 0xa4), vy = f(car + 0xa8), vz = f(car + 0xac);
        const float speed = SDL_sqrtf(vx * vx + vy * vy + vz * vz);
        const x86::reg32 limit = redline(app, car);
        const float revs = float(app->getMemory<x86::sreg32>(car + 0x590));
        if (was >= 1 && was <= 0x63 && gear > was && gear >= 2)
        {
            throwFlames(*exhausts, car);
            if (trace && !(s_traced[k] & 1))
            {
                s_traced[k] |= 1;
                SDL_Log("[EXHAUST] slot %u \"%s\": shifted up into %u -- %zu flames", unsigned(k),
                        exhausts->folder.c_str(), unsigned(gear), exhausts->tips.size());
            }
        }
        /* A hard downshift at speed: the overrun pops out of the exhausts as the
         * engine is dragged up to the lower gear's revs -- one exhaust at a
         * time, half a flame each, a crackle rather than a jet.  Real racing
         * cars do it on the overrun, and a downshift is the hardest overrun
         * there is. */
        if (was >= 2 && was <= 0x63 && gear >= 2 && gear < was && speed > 4.0f)
        {
            const int pops = random01() < 0.5f ? 2 : 1;
            for (int n = 0; n < pops; ++n)
                popFlame(*exhausts, car);
            if (trace && !(s_traced[k] & 4))
            {
                s_traced[k] |= 4;
                SDL_Log("[EXHAUST] slot %u \"%s\": downshifted from %u into %u at %.0f m/s -- %d pops",
                        unsigned(k), exhausts->folder.c_str(), unsigned(was), unsigned(gear), speed, pops);
            }
        }
        /* Revved at a standstill -- the start line.  A car going nowhere has no
         * throttle of its own to ask about, and what the game makes of its revs
         * there is the game's to decide, so there are three ways to be revving
         * and any will do: the player's throttle down (below), the revs pinned at
         * the redline (the top seventh, where its pull is), or climbing by 60 rpm
         * a frame, a blip no car over a walking pace can be doing without the
         * speed to go with it.  The next pop is a quarter of a second off, more
         * or less; the timer only runs while the engine is held there, so a
         * limiter's bounce cannot turn into a stream of them. */
        const bool known = s_revsKnown[k];
        const bool climbing = known && revs > s_revs[k] + 60.0f;
        s_revs[k] = revs;
        s_revsKnown[k] = true;
        const bool pinned = limit && revs >= 0.85f * float(limit);
        /* The first player's own throttle, 0 to 255, at 0x79c339 (the camera's
         * pull is off the same byte): a car does not keep one, and what a car
         * standing still does with its revs is the game's to decide -- so it is
         * asked directly, of the player's car, and the revs are only a second and
         * third opinion (native_effects.cpp's cameraToView reads it too). */
        const bool throttle = car == player && app->getMemory<x86::reg8>(0x79c339) > 0xa0;   // over five eighths
        if (speed < 3.0f && (pinned || climbing || throttle))
        {
            s_pop[k] -= dt;
            if (s_pop[k] <= 0.0f)
            {
                throwFlame(*exhausts, car, std::size_t(random01() * float(exhausts->tips.size()))
                                              % exhausts->tips.size());
                s_pop[k] = randomRange(0.15f, 0.35f);
                if (trace && !(s_traced[k] & 2))
                {
                    s_traced[k] |= 2;
                    SDL_Log("[EXHAUST] slot %u \"%s\": revving at a standstill (%s), %.0f of %u rpm -- %zu tips",
                            unsigned(k), exhausts->folder.c_str(),
                            pinned ? "at the redline" : climbing ? "climbing" : "throttle down", revs,
                            unsigned(limit), exhausts->tips.size());
                }
            }
        }
        /* Lifting off at the top of the revs on the move: the other overrun, the
         * one a driver hears as a crackle out of the exhausts for as long as the
         * engine is dragged down by the car -- a pop every eighth to a third of
         * a second, half a flame each, quieter than a gear change's.  Only the
         * player's throttle is a byte the port can read (0x79c339), so only the
         * player's car crackles here. */
        if (car == player && speed > 12.0f && limit && revs > 0.7f * float(limit)
            && app->getMemory<x86::reg8>(0x79c339) < 0x30)
        {
            s_crackle[k] = SDL_max(0.0f, s_crackle[k] - dt);
            if (s_crackle[k] <= 0.0f)
            {
                popFlame(*exhausts, car);
                s_crackle[k] = randomRange(0.1f, 0.35f);
                if (trace && !(s_traced[k] & 8))
                {
                    s_traced[k] |= 8;
                    SDL_Log("[EXHAUST] slot %u \"%s\": crackling on the overrun at %.1f m/s, %.0f of %u rpm",
                            unsigned(k), exhausts->folder.c_str(), speed, revs, unsigned(limit));
                }
            }
        }
        /* The nitro burning: a jet out of every exhaust, kept up while it burns
         * -- the player's own car of its own bottle, an opponent of its own
         * (aiNitroBurn, native_ai.cpp). */
        {
            const float nitro = car == player ? nfs3hp::nitroBurning() : nfs3hp::aiNitroBurn(car);
            const bool burning = nitro > kJetLeast;
            s_jet[k] = burning ? SDL_max(0.0f, s_jet[k] - dt) : 0.0f;
            /* Out is out: the flames of a jet that has gone out go with it,
             * rather than hanging about the pipes for the rest of their
             * second.  Nothing of the nitro's is left once the key is let go. */
            if (!burning && s_jetLit[k])
                s_flames.erase(std::remove_if(s_flames.begin(), s_flames.end(),
                                              [car](const Flame& flame) { return flame.jet && flame.car == car; }),
                               s_flames.end());
            s_jetLit[k] = burning;
            if (burning && s_jet[k] <= 0.0f)
            {
                for (std::size_t tip = 0; tip < exhausts->tips.size(); ++tip)
                    throwJet(*exhausts, car, tip, nitro);
                s_jet[k] = kNitroEvery;
                if (trace && !(s_traced[k] & 16))
                {
                    s_traced[k] |= 16;
                    SDL_Log("[EXHAUST] slot %u \"%s\": burning nitro, a jet out of %zu tips, %.2fx long "
                            "and %.2fx as thick",
                            unsigned(k), exhausts->folder.c_str(), exhausts->tips.size(),
                            double(kNitroLength * nitro), double(kNitroRadius * nitro));
                }
            }
        }
        if (trace && speed < 3.0f && revs > s_saidRevs[k] + 1000.0f)
        {
            s_saidRevs[k] = revs;   // the revs it has got to, as they climb: what to tune from
            SDL_Log("[EXHAUST] slot %u \"%s\": at rest, %.0f rpm (redline %u), %.2f m/s", unsigned(k),
                    exhausts->folder.c_str(), revs, unsigned(limit), speed);
        }
    }
}

/* The cops' lights on the world at night (NFS_COP_LIGHTS): under each cop
 * within kReach of the player, pools of red light on the road down its left
 * and blue down its right, and a fainter wash of each a little out and up --
 * on the verge, a wall or a fence beside it -- flashing as a light bar does:
 * red twice, then blue twice, kPeriod seconds round, by the race's clock (a
 * pause holds them).  The game keeps no state the port has found for when a
 * cop's bar is lit, so every cop near the player shows it.  EffectParticle::
 * Glow, the flames' light, added; each drawn a little nearer than it is
 * (kPull) so the road in front of a pool does not cut its near half away. */
namespace coplights
{
constexpr float kReach = 200.0f;            // m from the player: cops further off show nothing
constexpr float kPeriod = 0.8f;             // s: red twice, blue twice
constexpr float kFlash = 0.11f;             // s: one flash
constexpr float kSide = 1.5f;               // m: the pools out from the car's middle line
constexpr float kPoolRadius = 1.7f;         // m: each pool on the road
constexpr float kPoolAlpha = 0.5f;          // how bright, at a flash's peak
constexpr float kWashSide = 3.2f;           // m: the wash out from the middle line
constexpr float kWashHeight = 1.1f;         // m: and up
constexpr float kWashRadius = 4.0f;         // m
constexpr float kWashAlpha = 0.16f;
constexpr float kPull = 1.2f;               // m: drawn this much nearer than it is
constexpr float kRed[3] = { 1.0f, 0.08f, 0.05f };
constexpr x86::reg32 kNight = 0x6fd4c8;   // non-zero at night
constexpr float kBlue[3] = { 0.1f, 0.25f, 1.0f };
}  // namespace coplights

/* NFS_COP_LIGHTS: on (1); a number up to 3 for brighter, 0 or off for none. */
float copLightsSetting()
{
    static const float value = [] {
        const char* text = SDL_getenv("NFS_COP_LIGHTS");
        if (!text || !*text || SDL_strcasecmp(text, "on") == 0)
            return 1.0f;
        if (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0)
            return 0.0f;
        const float parsed = float(SDL_atof(text));
        return parsed > 0.0f ? SDL_min(parsed, 3.0f) : 1.0f;
    }();
    return value;
}

/* One flash of the bar's pattern, 0 to 1: two quick ones in each half of the
 * period, softened at their edges; `half` 0 for red, 1 for blue. */
float copFlash(float seconds, int half)
{
    float u = SDL_fmodf(seconds, coplights::kPeriod) - float(half) * coplights::kPeriod * 0.5f;
    float most = 0.0f;
    for (int n = 0; n < 2; ++n)
    {
        const float at = 0.03f + float(n) * 0.17f + coplights::kFlash * 0.5f;
        const float d = SDL_fabsf(u - at) / (coplights::kFlash * 0.5f);
        most = SDL_max(most, 1.0f - smoothStep(0.6f, 1.0f, d));
    }
    return most;
}

void throwSpark(const float at[3], const float velocity[3])
{
    const int count = random01() < 0.35f * setting() ? 2 : 1;
    for (int k = 0; k < count; ++k)
    {
        Particle s{};
        for (int i = 0; i < 3; ++i)
        {
            s.p[i] = at[i];
            s.origin[i] = at[i];
            s.v[i] = velocity[i] * randomRange(0.75f, 1.25f) + randomRange(-1.5f, 1.5f);
        }
        s.v[1] += randomRange(0.5f, 2.5f);
        s.floor = at[1] - 1.0f;
        s.life = randomRange(0.25f, 0.7f);
        s.size = randomRange(0.012f, 0.025f);
        s.seed = random01();
        s.alpha = 1.0f;
        s.type = EffectParticle::Spark;
        add(s);
    }
}

void move(float dt)
{
    s_weatherCount = 0;
    s_frostCount = 0;
    s_leafCount = 0;
    s_kickedCount = 0;
    s_dustGrains = s_dustPuffs = 0;
    for (const Particle& q : s_particles)
    {
        s_weatherCount += q.type == EffectParticle::Droplet || q.type == EffectParticle::Flake ? 1 : 0;
        s_frostCount += q.frost ? 1 : 0;
        s_leafCount += q.type == EffectParticle::Leaf && !q.kicked ? 1 : 0;
        s_kickedCount += q.kicked ? 1 : 0;
        s_dustGrains += q.blown && q.type == EffectParticle::Grain ? 1 : 0;
        s_dustPuffs += q.blown && q.type == EffectParticle::Puff ? 1 : 0;
    }
    for (Flame& flame : s_flames)
        flame.age += dt;
    s_jetFlow = std::fmod(s_jetFlow + dt * kJetFlow, kJetWrap);
    /* NFS_FLAME_TRACE: once a second, how many flames are in the air and how
     * many of them are the nitro's -- what a jet left behind would show up in. */
    if (SDL_getenv("NFS_FLAME_TRACE"))
    {
        static float s_said = 0.0f;
        s_said += dt;
        if (s_said >= 1.0f)
        {
            s_said = 0.0f;
            int jets = 0, tiny = 0;
            for (const Flame& flame : s_flames)
            {
                jets += flame.jet ? 1 : 0;
                tiny += flame.size < 0.02f ? 1 : 0;
            }
            SDL_Log("[FLAME] %zu alive (%d of them the nitro's), %d under 2 cm", s_flames.size(), jets, tiny);
        }
    }
    s_flames.erase(std::remove_if(s_flames.begin(), s_flames.end(),
                                  [](const Flame& flame) { return flame.age >= flame.life; }),
                   s_flames.end());
    for (Particle& q : s_particles)
    {
        q.age += dt;
        if (q.type == EffectParticle::Leaf)
        {
            moveLeaf(q, dt);
            continue;
        }
        if (q.blown)
        {
            moveDust(q, dt);
            continue;
        }
        if (q.settled)
            continue;
        const bool billowing = q.type == EffectParticle::Smoke && q.sizeMax > 0.0f;
        const float drag = q.light ? 1.9f   // snow spray drifts
                           : q.type == EffectParticle::Puff    ? 1.6f
                           : q.type == EffectParticle::Spark ? 0.4f
                           : q.type == EffectParticle::Blade ? 1.8f   // a blade flutters down
                           : q.type == EffectParticle::Smoke ? (billowing ? smoke::kDriftDrag : smoke::kDrag)
                           : q.type == EffectParticle::Droplet ? 0.2f   // it falls as it was thrown
                           : q.type == EffectParticle::Flake ? 1.2f     // a flake drifts
                           : q.type == EffectParticle::Frost ? 0.6f     // an ice chip is thrown clean
                                                             : 0.9f;
        /* Smoke is heavy: it barely rises and falls to the road, where it
         * lies and fades (below).  A drifting cloud is lighter and billows. */
        const float gravity = q.light ? 1.8f   // snow spray: lighter than dirt
                              : q.type == EffectParticle::Puff     ? -0.15f
                              : q.type == EffectParticle::Smoke  ? (billowing ? smoke::kDriftGravity : smoke::kGravity)
                              : q.type == EffectParticle::Droplet ? 9.8f
                              : q.type == EffectParticle::Flake  ? 0.8f
                              : q.type == EffectParticle::Frost  ? 7.5f
                                                                 : 9.8f;
        const float keep = std::exp(-drag * dt);
        for (int i = 0; i < 3; ++i)
            q.v[i] *= keep;
        q.v[1] -= gravity * dt;
        for (int i = 0; i < 3; ++i)
            q.p[i] += q.v[i] * dt;
        if (billowing)
        {
            // Growing all the way to its own size, a little unevenly on the way.
            const float wobble = 1.0f + 0.15f * SDL_sinf(q.seed * 6.2832f + q.age * 2.3f);
            q.size += (q.sizeMax - q.size) * SDL_min(q.grow * wobble * dt, 1.0f);
        }
        else
            q.size += q.grow * dt;
        if (q.type != EffectParticle::Puff && !billowing && q.p[1] < q.floor && q.v[1] < 0.0f)
        {
            if (q.type == EffectParticle::Smoke)
            {
                // Down on the road: it lies there, no longer growing, and fades.
                q.p[1] = q.floor + smoke::kGrounding * q.size;
                q.v[0] = q.v[1] = q.v[2] = 0.0f;
                q.settled = true;
            }
            else
            {
                q.p[1] = q.floor;
                if (q.type == EffectParticle::Droplet || q.type == EffectParticle::Flake)
                    q.life = q.age;   // a drop or a flake on the ground is gone
                else if (q.type == EffectParticle::Grain || q.type == EffectParticle::Blade
                         || q.type == EffectParticle::Frost || q.type == EffectParticle::Shard)
                {
                    // Down: it lies there a moment, then is gone.
                    q.settled = true;
                    q.life = SDL_min(q.life, q.age + (q.type == EffectParticle::Shard ? 1.2f : 0.35f));
                }
                else
                {
                    q.v[1] = -q.v[1] * 0.3f;   // a spark skips off the ground
                    q.v[0] *= 0.6f;
                    q.v[2] *= 0.6f;
                }
            }
        }
    }
    s_particles.erase(std::remove_if(s_particles.begin(), s_particles.end(),
                                     [](const Particle& q) { return q.age >= q.life; }),
                      s_particles.end());
}

}  // namespace

/* sub_4ca850's kinds 2 and 3, taken over (above): true when this made them
 * instead, the game's call then returned from with none made (eax 0). */
int groundUnder(win32::WinApplication* app, x86::reg32 car, int wheel);   // native_surface.cpp

/* Where a car's wheel (0 to 3) touches the road: the suspension record at
 * car+0x300, 0x78 bytes each, keeps it at +4 as three 16.16 fixed-point ints --
 * whole units of 1/65536, which the game itself turns into floats that way
 * (`sub_4ca160`, the dust its own wheels throw, `fild`s each and times it by
 * 1/65536).  Read as floats they are nonsense, and a particle thrown there
 * lands at the world's origin. */
void wheelContact(win32::WinApplication* app, x86::reg32 car, int wheel, float at[3])
{
    const x86::reg32 record = car + 0x300 + x86::reg32(wheel) * 0x78;
    for (int i = 0; i < 3; ++i)
        at[i] = float(app->getMemory<x86::sreg32>(record + 4 + x86::reg32(i) * 4)) * (1.0f / 65536.0f);
}

/* The kind of ground under the wheel nearest a point (within 1.2 m): as
 * groundUnder, or -1 for none near. */
int groundAt(win32::WinApplication* app, const float at[3])
{
    float nearest = 1.2f * 1.2f;
    int ground = -1;
    for (x86::reg32 k = 0; k < 16; ++k)
    {
        const x86::reg32 car = 0x5e1120 + k * 0x9ac;
        for (int w = 0; w < 4; ++w)
        {
            float wheel[3];
            wheelContact(app, car, w, wheel);
            const float d[3] = { wheel[0] - at[0], wheel[1] - at[1], wheel[2] - at[2] };
            const float distance = d[0] * d[0] + d[1] * d[1] + d[2] * d[2];
            if (distance < nearest)
            {
                nearest = distance;
                ground = groundUnder(app, car, w);
            }
        }
    }
    return ground;
}

/* Grass under a moving car's wheels throws blades -- the game throws nothing
 * there while a car only drives over it (its kind 5 comes off some grass, not
 * all: Atlantica's and Hometown's give none).  Each frame, from each wheel on
 * grass of each car going faster than 6 m/s: at most three, more often the
 * faster, from where the wheel touches. */
void grassFromWheels(win32::WinApplication* app, float dt)
{
    for (x86::reg32 k = 0; k < 16; ++k)
    {
        const x86::reg32 car = 0x5e1120 + k * 0x9ac;
        const float speed = std::fabs(float(app->getMemory<float>(car + 0xb8)));
        if (!(speed > 6.0f) || app->getMemory<uint16_t>(car + 0x164) != 0)
            continue;
        const float velocity[3] = { app->getMemory<float>(car + 0xa4), app->getMemory<float>(car + 0xa8),
                                    app->getMemory<float>(car + 0xac) };
        for (int w = 0; w < 4; ++w)
        {
            if (random01() >= SDL_min(speed / 25.0f, 1.2f) * 60.0f * dt * setting() || groundUnder(app, car, w) != 1)
                continue;
            float at[3];
            wheelContact(app, car, w, at);
            throwDirt(at, velocity, true, 1 + int(random01() * 2.5f), random01() < 0.05f);
        }
    }
}

float leavesUnderWheel(win32::WinApplication* app, x86::reg32 car, const float at[3]);   // native_leaf_ground.cpp

/* Port: fallen leaves thrown up off the road by the wheels (NFS_LEAVES_KICKED,
 * on; a number up to 3 for more, 0 or off for none) -- as grass throws
 * blades, on the road's leaves (assets/leaves/ground.txt, Hometown's).  From
 * each wheel on the ground of each car going faster than kLeast, kRate
 * leaves a second for each m/s, times the share of leaves under the wheel
 * (leavesUnderWheel): a car crawling over a few leaves lifts one now and
 * then, one at speed through a deep drift a cloud of them.  They are the
 * wind's leaves (the atlas's sprites, moveLeaf): thrown up and out off the
 * tread, faster and higher the faster the car, taken by the air and
 * fluttering, spinning and tumbling down, and gone a moment after they land;
 * dry ones, yellow through orange to brown.  Never smeared by the motion
 * blur (the renderer draws them with the grains and blades).  Only near the
 * camera (kNear). */
namespace kicked
{
constexpr float kLeast = 3.0f;                          // m/s: slower, none
constexpr float kRate = 0.9f;                           // leaves a second a wheel, for each m/s, on leaves all over
constexpr std::size_t kMost = 500;                      // in the air at once
constexpr float kNear = 90.0f;                          // m from the camera, at most
constexpr float kSizeLeast = 0.05f, kSizeMost = 0.09f;  // m: half a leaf's length
constexpr int kFirstColour = 2;                         // leaves::kPalette from this one: dry, fallen
}  // namespace kicked

float kickedSetting()
{
    static const float value = windSetting("NFS_LEAVES_KICKED");
    return value;
}

void leavesFromWheels(win32::WinApplication* app, float dt)
{
    static float s_owed[16][4] = {};
    const float amount = kickedSetting() * setting();
    if (amount <= 0.0f || !s_cameraKnown)
        return;
    const bool night = app->getMemory<x86::reg32>(0x6fd4c8) != 0;
    const bool weather = app->getMemory<x86::reg32>(0x6fd4cc) != 0;
    const float dim = (night ? leaves::kNight : 1.0f) * (weather ? leaves::kWeather : 1.0f);
    for (x86::reg32 k = 0; k < 16; ++k)
    {
        const x86::reg32 car = 0x5e1120 + k * 0x9ac;
        const float speed = std::fabs(float(app->getMemory<float>(car + 0xb8)));
        if (!(speed > kicked::kLeast) || app->getMemory<uint16_t>(car + 0x164) != 0)
        {
            for (float& owed : s_owed[k])
                owed = 0.0f;
            continue;
        }
        const float velocity[3] = { app->getMemory<float>(car + 0xa4), app->getMemory<float>(car + 0xa8),
                                    app->getMemory<float>(car + 0xac) };
        const float pace = SDL_min(speed / 30.0f, 1.5f);
        for (int w = 0; w < 4; ++w)
        {
            float at[3];
            wheelContact(app, car, w, at);
            const float d[3] = { at[0] - s_camera[0], at[1] - s_camera[1], at[2] - s_camera[2] };
            if (d[0] * d[0] + d[1] * d[1] + d[2] * d[2] > kicked::kNear * kicked::kNear)
            {
                s_owed[k][w] = 0.0f;
                continue;
            }
            const float share = leavesUnderWheel(app, car, at);
            if (share <= 0.01f)
            {
                s_owed[k][w] = 0.0f;
                continue;
            }
            float& owed = s_owed[k][w];
            owed += kicked::kRate * speed * share * amount * dt;
            for (; owed >= 1.0f && s_kickedCount < kicked::kMost; owed -= 1.0f, ++s_kickedCount)
            {
                Particle q{};
                for (int i = 0; i < 3; ++i)
                {
                    q.p[i] = at[i] + (i == 1 ? randomRange(0.02f, 0.12f) : randomRange(-0.2f, 0.2f));
                    q.origin[i] = at[i];
                }
                // Up and out off the tread, with some of the car's way.
                const float out = randomRange(0.4f, 1.8f) * (0.5f + pace);
                const float turn = randomRange(0.0f, 6.2832f);
                q.v[0] = velocity[0] * randomRange(0.25f, 0.6f) + std::cos(turn) * out;
                q.v[2] = velocity[2] * randomRange(0.25f, 0.6f) + std::sin(turn) * out;
                q.v[1] = randomRange(1.5f, 3.8f) * (0.5f + pace);
                q.floor = at[1];
                q.life = randomRange(2.5f, 4.5f);
                q.size = randomRange(kicked::kSizeLeast, kicked::kSizeMost);
                q.seed = random01();
                q.alpha = 1.0f;
                q.noGround = true;
                q.kicked = true;
                q.type = EffectParticle::Leaf;
                const float pick = kicked::kFirstColour + random01() * float(leaves::kColours - 1 - kicked::kFirstColour);
                const int c = SDL_min(int(pick), leaves::kColours - 2);
                const float u = pick - float(c);
                for (int i = 0; i < 3; ++i)
                    q.colour[i] = (leaves::kPalette[c][i] + (leaves::kPalette[c + 1][i] - leaves::kPalette[c][i]) * u) * dim;
                q.dry = random01() * 0.4f + 0.6f;
                q.turn = randomRange(0.0f, 6.2832f);
                q.spin = randomRange(-7.0f, 7.0f);
                q.tumble = randomRange(0.0f, 6.2832f);
                q.tumbleRate = randomRange(4.0f, 12.0f) * (random01() < 0.5f ? -1.0f : 1.0f);
                add(q);
            }
            owed = SDL_min(owed, 1.0f);
        }
    }
}

/* Sand, dirt and gravel under a moving car's wheels (surfaces 8, 9 and 13,
 * `groundUnder` 2) throw grains and now and then a puff of dust.  The game
 * throws its own dust there only while a car slides, and only off some of it:
 * the dirt verges of Lost Canyons and the desert tracks (surface 13) threw
 * nothing driven over, but for a few patches (2026-11-21).  As the grass,
 * each frame from each wheel on it of each car going faster than 6 m/s, more
 * often the faster; a puff kDirtDust of the times -- every car in the race
 * throws them, and the puffs are the big soft ones. */
constexpr float kDirtDust = 0.15f;

void dirtFromWheels(win32::WinApplication* app, float dt)
{
    for (x86::reg32 k = 0; k < 16; ++k)
    {
        const x86::reg32 car = 0x5e1120 + k * 0x9ac;
        const float speed = std::fabs(float(app->getMemory<float>(car + 0xb8)));
        if (!(speed > 6.0f) || app->getMemory<uint16_t>(car + 0x164) != 0)
            continue;
        const float velocity[3] = { app->getMemory<float>(car + 0xa4), app->getMemory<float>(car + 0xa8),
                                    app->getMemory<float>(car + 0xac) };
        for (int w = 0; w < 4; ++w)
        {
            if (random01() >= SDL_min(speed / 25.0f, 1.2f) * 60.0f * dt * setting() || groundUnder(app, car, w) != 2)
                continue;
            float at[3];
            wheelContact(app, car, w, at);
            throwDirt(at, velocity, false, 1 + int(random01() * 2.5f), random01() < kDirtDust);
        }
    }
}

/* Snow under a moving car's wheels throws frost -- chips of ice and a lot of
 * fine spray, lighter and wider than the dirt of a dry track.  The game throws
 * nothing for a car only driving over it (kinds 2 and 5 are its slides), so
 * every frame, from each wheel on snow (surface 15, `groundUnder` 3) of each
 * car going faster than 6 m/s, more often the faster. */
void frostFromWheels(win32::WinApplication* app, float dt)
{
    if (!snowSetting())
        return;
    for (x86::reg32 k = 0; k < 16; ++k)
    {
        const x86::reg32 car = 0x5e1120 + k * 0x9ac;
        const float speed = std::fabs(float(app->getMemory<float>(car + 0xb8)));
        if (!(speed > 6.0f) || app->getMemory<uint16_t>(car + 0x164) != 0)
            continue;
        const float velocity[3] = { app->getMemory<float>(car + 0xa4), app->getMemory<float>(car + 0xa8),
                                    app->getMemory<float>(car + 0xac) };
        for (int w = 0; w < 4; ++w)
        {
            if (random01() >= SDL_min(speed / 25.0f, 1.2f) * 3.0f * dt * setting()
                || groundUnder(app, car, w) != 3)
                continue;
            float at[3];
            wheelContact(app, car, w, at);
            throwFrost(at, velocity);
        }
    }
}

/* What makes a tyre smoke: a wheel scrubbed sideways -- cornering at the limit,
 * or sliding -- a wheel spun up from low speed, a wheel locked under braking.
 * That is when a tyre mark is laid (skidLaid in native_skids.cpp, which asks
 * back through tyreMarkSmoke what this frame's thickness is), so it is when
 * smoke comes off them.  Every frame, every car of the race, this works out how
 * thick the smoke should be -- the slide's sideways drag, the spin's throttle,
 * the brake's speed band and how long it has been held (smoke:: above) -- and
 * now and then makes a cloud at a wheel that is scrubbing, on pavement: a spin
 * at the driven end, a handbrake at the rear.  It also keeps the brake's seconds
 * and the speed a frame ago for the opponents, whose pedals are not ours. */
void tyreSmoke(win32::WinApplication* app, float dt)
{
    if (smokeSetting() <= 0.0f || dt <= 0.0f)
        return;
    auto f = [app](x86::reg32 address) { return app->getMemory<float>(address); };
    const x86::reg32 player = playerCar(app);
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(0x7d3684));
    for (x86::reg32 k = 0; k < 16; ++k)
    {
        const x86::reg32 car = 0x5e1120 + k * 0x9ac;
        const x86::reg32 record = app->getMemory<x86::reg32>(car + 0x220);
        if (record < 0x6fd52c || record >= 0x6fd52c + 16 * 0x6c || (record - 0x6fd52c) % 0x6c)
            continue;   // not in the race
        const std::size_t slot = std::size_t(k);
        const bool grounded = app->getMemory<uint16_t>(car + 0x164) == 0;
        const float velocity[3] = { f(car + 0xa4), f(car + 0xa8), f(car + 0xac) };
        const float speed = SDL_sqrtf(velocity[0] * velocity[0] + velocity[1] * velocity[1]
                                      + velocity[2] * velocity[2]);
        /* Sideways is the velocity across the car (+0xc0 is its right): over a
         * metre a second the tyres are being dragged over a road they no longer
         * roll along. */
        const float right[3] = { f(car + 0xc0), f(car + 0xc4), f(car + 0xc8) };
        const float lateral = SDL_fabsf(velocity[0] * right[0] + velocity[1] * right[1] + velocity[2] * right[2]);
        float scrub = speed > 1.0f && lateral > 1.2f ? SDL_min(1.0f, (lateral - 1.2f) / 3.0f) : 0.0f;
        bool spun = false;
        float spin = 0.0f;
        bool braking = false;
        bool rear = false;   // whether its smoke comes off the rear wheels
        if (car == player)
        {
            /* The first player's own pedals, 0 to 255: the throttle at 0x79c339,
             * the brake at 0x79c33a and the handbrake in the bits at 0x79c33b. */
            const float throttle = float(app->getMemory<x86::reg8>(0x79c339)) / 255.0f;
            const float brake = float(app->getMemory<x86::reg8>(0x79c33a)) / 255.0f;
            const bool handbrake = (app->getMemory<x86::reg8>(0x79c33b) & 0x04) != 0;
            const x86::reg32 limit = redline(app, car);
            const float revs = float(app->getMemory<x86::sreg32>(car + 0x590));
            const x86::reg32 gear = app->getMemory<x86::reg8>(car + 0x50b);
            // Spun up from a standstill: throttle down, in gear, revs up (or
            // pulling away in first), the car barely moving.
            spun = grounded && throttle > 0.55f && gear >= 2 && speed < 12.0f
                   && (speed < 8.0f || (limit && revs > 0.5f * float(limit)));
            spin = throttle;
            braking = grounded && speed > 3.0f && (brake > 0.5f || handbrake);
            rear = (spun && !braking) || (handbrake && brake <= 0.5f);
        }
        else if (s_wasMoving[slot] && speed > 5.0f)
        {
            // The opponents' hard braking is a fall in their speed.
            braking = (s_wasSpeed[slot] - speed) / dt > 3.0f;
            rear = braking;
        }
        if (braking)
            s_brakeSeconds[slot] += dt;
        else
            s_brakeSeconds[slot] = 0.0f;
        const float accel = s_wasMoving[slot] ? (speed - s_wasSpeed[slot]) / dt : 0.0f;
        s_wasSpeed[slot] = speed;
        s_wasMoving[slot] = true;
        float density = scrub;
        if (spun)
            density = SDL_max(density, 0.45f + 0.55f * spin);
        if (braking)
            density = SDL_max(density, brakeDensity(speed, s_brakeSeconds[slot]));
        s_smokeThick[slot] = density;
        /* A car that holds its speed -- hardly accelerating either way -- for a
         * second while its tyres smoke is drifting: its clouds are the big,
         * growing ones (smoke::kDrift... above). */
        if (grounded && density > 0.06f && SDL_fabsf(accel) < smoke::kEasyAccel)
            s_easySeconds[slot] += dt;
        else
            s_easySeconds[slot] = 0.0f;
        s_drifting[slot] = s_easySeconds[slot] > smoke::kDriftSeconds;
        if (!(density > 0.06f) || !grounded)
            continue;
        if (clock - s_smokeAt[slot] < s_smokeGap[slot] || random01() >= 0.25f + 0.75f * density)
            continue;
        const float forward[3] = { f(car + 0xd8), f(car + 0xdc), f(car + 0xe0) };
        const x86::reg32 first = x86::reg32((clock + k) & 3);   // which wheel is tried first
        for (int n = 0; n < 4; ++n)
        {
            const int w = int((first + x86::reg32(n)) & 3);
            if (groundUnder(app, car, w) != 0)
                continue;   // pavement: grass, dirt and snow have dust of their own
            float at[3];
            wheelContact(app, car, w, at);
            // Which end of the car it is: the contact point, along its forward axis.
            const float ahead = (at[0] - f(car + 0x98)) * forward[0] + (at[1] - f(car + 0x9c)) * forward[1]
                                + (at[2] - f(car + 0xa0)) * forward[2];
            if (rear && ahead > 0.0f)
                continue;   // spun or handbraked: the rear wheels, not both ends
            throwSmoke(at, velocity, density, s_drifting[slot]);
            s_smokeAt[slot] = clock;
            s_smokeGap[slot] = smoke::kGapLeast
                               + x86::sreg32(random01() * float(smoke::kGapMost - smoke::kGapLeast + 1));
            break;
        }
    }
}

/* A piece of a tyre mark just laid (native_skids.cpp's skidLaid calls this):
 * the wheel is being scrubbed, so smoke comes off where the mark is -- as thick
 * as this frame's tyreSmoke found that car's scrub, and no more than a cloud
 * every few ticks (a gap of its own, three to six), since a slide lays pieces at
 * the wheel's own rate.  This is what puts smoke off an opponent's slide, and
 * off every wheel the game or the port marks, not only the first player's
 * pedals. */
void tyreMarkSmoke(win32::WinApplication* app, x86::reg32 car, const float at[3], float speed)
{
    if (setting() <= 0.0f || smokeSetting() <= 0.0f || !win32::glide2x::effectParticlesDrawn()
        || app->getMemory<x86::reg32>(0x6fd3b0) == 1)
        return;   // the port draws none, or split screen (the game's own)
    if (car < 0x5e1120 || car >= 0x5e1120 + 16 * 0x9ac)
        return;
    if ((car - x86::reg32(0x5e1120)) % 0x9ac)
        return;
    const std::size_t slot = std::size_t((car - x86::reg32(0x5e1120)) / 0x9ac);
    // The frame's own thickness, or at least the speed the mark was laid at.
    const float density = SDL_max(s_smokeThick[slot], speed > 6.0f ? smoke::kLeastBrake * speedShare(speed) : 0.0f);
    if (!(density > 0.06f))
        return;
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(0x7d3684));
    if (clock - s_smokeAt[slot] < s_smokeGap[slot] || random01() >= 0.35f + 0.65f * density)
        return;
    if (groundAt(app, at) != 0)
    {
        s_smokeAt[slot] = clock;   // pavement only: grass, dirt and snow throw their own
        s_smokeGap[slot] = smoke::kGapLeast
                           + x86::sreg32(random01() * float(smoke::kGapMost - smoke::kGapLeast + 1));
        return;
    }
    const float velocity[3] = { app->getMemory<float>(car + 0xa4), app->getMemory<float>(car + 0xa8),
                                app->getMemory<float>(car + 0xac) };
    throwSmoke(at, velocity, density, s_drifting[slot]);
    s_smokeAt[slot] = clock;
    s_smokeGap[slot] = smoke::kGapLeast
                       + x86::sreg32(random01() * float(smoke::kGapMost - smoke::kGapLeast + 1));
}

bool particleTakeOver(win32::WinApplication* app, x86::CPU& cpu)
{
    static bool s_inner = false;   // the game's own call, made from here (below)
    x86::reg32 kind = cpu.eax;
    /* The game's smoke (6) -- off a wheel spinning or locked -- is the port's
     * own: on grass, grass thrown up instead of a dark cloud; anywhere else,
     * a heavy dark cloud that drags and falls (throwSmoke). */
    if (kind == 6 && !s_inner && setting() > 0.0f && win32::glide2x::effectParticlesDrawn()
        && app->getMemory<x86::reg32>(0x6fd3b0) != 1)
    {
        const float here[3] = { argument(app, cpu, 0), argument(app, cpu, 1), argument(app, cpu, 2) };
        if (groundAt(app, here) == 1)
            kind = 5;
    }
    if (kind == 7 || kind == 8)
    {
        if (!weatherSetting())
            return false;   // the game's own pictures
    }
    if (s_inner
        || (kind != 2 && kind != 3 && kind != 5 && kind != 6 && kind != 7 && kind != 8 && kind != 10)
        || setting() <= 0.0f || (kind == 6 && smokeSetting() <= 0.0f)
        || !win32::glide2x::effectParticlesDrawn() || (kind == 10 && !spraySetting()))
        return false;
    if (app->getMemory<x86::reg32>(0x6fd3b0) == 1)
        return false;   // split screen: the game's own
    const float at[3] = { argument(app, cpu, 0), argument(app, cpu, 1), argument(app, cpu, 2) };
    const float velocity[3] = { argument(app, cpu, 10), argument(app, cpu, 11), argument(app, cpu, 12) };
    /* The game's particle is still made, then let go at once (+0 0, not
     * live): what sub_4ca850 sets up as it makes the first of a kind -- the
     * pictures the weather's flakes and drops share with them -- is then set
     * up as before.  Skipping it left the snow and rain drawn as bare squares. */
    {
        x86::reg32 arguments[13];
        for (int k = 0; k < 13; ++k)
            arguments[k] = app->getMemory<x86::reg32>(cpu.esp + 4 + 4 * x86::reg32(k));
        const x86::reg32 esp = cpu.esp;
        s_inner = true;
        const bool ran = guest::call(app, cpu, 0x4ca850,
                                     { arguments[0], arguments[1], arguments[2], arguments[3], arguments[4], arguments[5],
                                       arguments[6], arguments[7], arguments[8], arguments[9], arguments[10], arguments[11],
                                       arguments[12] });
        s_inner = false;
        if (!ran)
            return true;   // the game stopped
        cpu.esp = esp;
        if (cpu.eax)
            app->getMemory<x86::reg32>(cpu.eax) = 0;
    }
    if (kind == 10)
        throwSpray(app, at, velocity);
    else if (kind == 7 || kind == 8)
        s_gameWeather += 1.0f;   // counted for the mean; what falls is fallWeather's
    else if (kind == 6)
    {
        const float speed = SDL_sqrtf(velocity[0] * velocity[0] + velocity[1] * velocity[1]
                                      + velocity[2] * velocity[2]);
        throwSmoke(at, velocity, speedShare(speed), false);
    }
    else if (kind == 2 || kind == 5)
    {
        // On snow the game's dust is the port's frost: chips of ice and spray.
        if (groundAt(app, at) == 3)
            throwFrost(at, velocity);
        else
            throwDirt(at, velocity, kind == 5);
    }
    else
        throwSpark(at, velocity);
    cpu.eax = 0;
    cpu.esp += 4 + 0x34;
    return true;
}

/* Each frame, the main view's (view: its camera at +0x38, matrix at +0x44, as
 * sub_492370 turns a point into it; the projection at [0x56009c..a8]). */
void pursuitFrame(win32::WinApplication* app, std::vector<std::array<float, 3>>& teeth);  // native_pursuit.cpp
float slipstreamOf(win32::WinApplication* app, x86::reg32 car);                           // native_surface.cpp
bool slipstreamShows(win32::WinApplication* app, x86::reg32 car);                         // native_surface.cpp

namespace
{

/* The air trails round the player's car while it slipstreams
 * (NFS_SLIPSTREAM_TRAILS, on; 0 or off for none), drawn as the air lines of a
 * cartoon: a few thin white strands beside it, three a side and three behind
 * it, each at its own place -- a little further out, higher or lower, shorter
 * or longer -- following the way the car went, narrow at their front and wider
 * towards their tail, fading as they go.  Each lives 0.6 to 1.3 s: it comes up
 * quickly, fades out briefly, and a new one starts near its place, a little
 * off it.  As strong as the slipstream.  Their places are the car's own
 * (right, up, forward, metres from its centre); where each was, every frame. */
struct TrailPoint
{
    float p[3];
    float strength;
    x86::sreg32 clock;
};
struct Strand
{
    float right, up, forward;   // its place now, by the car
    float width;                // metres at its widest
    x86::sreg32 born = -1, life = 0;
    std::vector<TrailPoint> points;
};
struct Slot
{
    float right, up, forward, width;
};
// Three a side, out from the body and staggered; three behind, wider.
constexpr Slot kSlots[] = {
    { -1.02f, 0.05f, 0.4f, 0.022f }, { -1.12f, 0.32f, -0.4f, 0.018f }, { -1.25f, -0.12f, -1.0f, 0.026f },
    { 1.02f, 0.05f, 0.4f, 0.022f },  { 1.12f, 0.32f, -0.4f, 0.018f },  { 1.25f, -0.12f, -1.0f, 0.026f },
    { -0.55f, 0.28f, -2.2f, 0.034f }, { 0.08f, 0.45f, -2.3f, 0.04f },  { 0.6f, 0.2f, -2.2f, 0.034f },
};
constexpr int kStrands = int(sizeof kSlots / sizeof kSlots[0]);
Strand s_strands[kStrands];
constexpr x86::sreg32 kTrailTicks = 18;   // how long a point of a strand stays: 0.36 s

bool trailsOn()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_SLIPSTREAM_TRAILS");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

void noteTrail(win32::WinApplication* app, x86::sreg32 clock)
{
    const x86::reg32 car = app->getMemory<x86::reg32>(0x5efa48);
    const float strength = car ? slipstreamOf(app, car) : 0.0f;
    auto f = [app](x86::reg32 address) { return float(app->getMemory<float>(address)); };
    for (int n = 0; n < kStrands; ++n)
    {
        Strand& strand = s_strands[n];
        auto& points = strand.points;
        while (!points.empty() && (clock - points.front().clock > kTrailTicks || clock < points.front().clock))
            points.erase(points.begin());
        if (clock < strand.born)
            strand.born = -1;   // a new race
        const bool alive = strand.born >= 0 && clock - strand.born < strand.life;
        if (!alive)
        {
            if (!slipstreamShows(app, car) || !points.empty())
                continue;   // a new one only once the last has gone
            // A new one, near its place, a little off it; staggered so they do not come and go together.
            const Slot& slot = kSlots[n];
            strand.right = slot.right + randomRange(-0.18f, 0.18f) * (slot.right < 0.0f ? -1.0f : 1.0f);
            strand.up = slot.up + randomRange(-0.1f, 0.1f);
            strand.forward = slot.forward + randomRange(-0.35f, 0.35f);
            strand.width = slot.width * randomRange(0.75f, 1.25f);
            strand.life = x86::sreg32(randomRange(38.0f, 84.0f));
            strand.born = clock - x86::sreg32(random01() * 6.0f);
        }
        if (!car || (!points.empty() && points.back().clock == clock))
            continue;
        TrailPoint t{};
        t.clock = clock;
        for (int i = 0; i < 3; ++i)
        {
            const x86::reg32 k = 4 * x86::reg32(i);
            t.p[i] = f(car + 0x98 + k) + f(car + 0xc0 + k) * strand.right + f(car + 0xcc + k) * strand.up
                     + f(car + 0xd8 + k) * strand.forward;
        }
        // Its life: up in the first sixth, down in the last quarter.
        const float lived = float(clock - strand.born) / float(SDL_max(strand.life, x86::sreg32(1)));
        t.strength = strength * SDL_min(1.0f, lived * 6.0f) * SDL_min(1.0f, (1.0f - lived) * 4.0f);
        points.push_back(t);
    }
}

/* The particles of the view being made -- the main one, then, behind the car,
 * the rear-view mirror's: the alpha-blended ones (grains, puffs, smoke, a
 * strip's spikes) into the first, in the order drawParticles draws them, and
 * the added ones (sparks, streaks, flames and the light they throw) into the
 * second. */
std::vector<EffectParticle> s_out;
std::vector<EffectParticle> s_sparks;
std::vector<std::array<float, 3>> s_teeth;   // Hot Pursuit's spike strips, drawn with them
bool s_showTrails = false;                  // this frame's slipstream air lines
bool s_showFlames = false;                  // and its exhaust flames
bool s_showCops = false;                    // and the cops' lights on the world
bool s_frameOn = false;                     // anything to draw at all

bool deeper(const EffectParticle& a, const EffectParticle& b)
{
    return a.depth > b.depth;   // back to front
}

/* The track's torches (props.txt): x, y, z, size, and the seconds between two bursts (0: it burns all the time) each. */
std::vector<std::array<float, 5>> s_torches;
constexpr float kTorchFar = 420.0f;   // past this it is a pixel or two
constexpr float kBurstFar = 900.0f, kBurstSeconds = 2.1f;

/* The frame's particles moved on and made: once a frame, before any view of it
 * is turned into the picture. */
void frameParticles(win32::WinApplication* app)
{
    const bool trails = s_showTrails;
    const bool flames = s_showFlames;
    auto f = [app](x86::reg32 address) { return app->getMemory<float>(address); };
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(0x7d3684));
    if (s_clock < 0 || clock < s_clock)
    {
        s_gameWeatherSeen = false;   // a new race: the game's rate measured again
        s_gameWeatherRate = 0.0f;
    }
    if (s_clock < 0 || clock < s_clock || clock - s_clock > 64)
    {
        for (x86::reg32& gear : s_gear)
            gear = 0;      // a new race, or a jump: no shift since the last frame
        for (float& pop : s_pop)
            pop = 0.0f;
        for (float& crackle : s_crackle)
            crackle = 0.0f;
        for (bool& known : s_revsKnown)
            known = false;
        for (float& said : s_saidRevs)
            said = 0.0f;
        for (unsigned& traced : s_traced)
            traced = 0;
        for (x86::reg32 k = 0; k < 16; ++k)
        {
            s_smokeThick[k] = 0.0f;
            s_brakeSeconds[k] = 0.0f;
            s_wasMoving[k] = false;
            s_easySeconds[k] = 0.0f;
            s_drifting[k] = false;
            s_smokeAt[k] = -1000;
            s_smokeGap[k] = smoke::kGapLeast
                            + x86::sreg32(random01() * float(smoke::kGapMost - smoke::kGapLeast + 1));
        }
        s_clock = clock;   // and nothing is moved by it
    }
    if (clock < 2)
    {
        s_particles.clear();
        s_flames.clear();
    }
    const float dt = float(clock - s_clock) / 64.0f;
    s_clock = clock;
    if (trails)
        noteTrail(app, clock);
    if (flames)
        engineFlames(app, dt);
    if (dt > 0.0f)
    {
        move(dt);
        if (setting() > 0.0f && weatherSetting() && app->getMemory<x86::reg32>(0x6fd3b0) != 1)
            fallWeather(app, dt);
        if (setting() > 0.0f && app->getMemory<x86::reg32>(0x6fd3b0) != 1)
        {
            windLeaves(app, dt);
            windDust(app, dt);
        }
        if (setting() > 0.0f && app->getMemory<x86::reg32>(0x6fd3b0) != 1)
        {
            grassFromWheels(app, dt);
            leavesFromWheels(app, dt);
            dirtFromWheels(app, dt);
            frostFromWheels(app, dt);
            tyreSmoke(app, dt);
        }
    }
}

/* The frame's particles and flames in one view: its camera (at +0x38 of the
 * view's record) and its matrix (+0x44) turn where each one is into that view's
 * space, and the projection ([0x56009c..a8], set for the pass) into the
 * picture.  The alpha-blended ones go to s_out, the added ones to s_sparks.
 * A spark, a drop and a flake keep where the view drew them a frame ago, for a
 * streak that carries the view's own motion: the main view (`isMain`) and the
 * mirror each its own, since a drop's place in the one is a picture's width
 * from its place in the other. */
void projectParticles(win32::WinApplication* app, x86::reg32 view, bool isMain)
{
    const bool streaks = !s_cut && (isMain || mirrorShown());
    auto f = [app](x86::reg32 address) { return app->getMemory<float>(address); };
    const bool trails = s_showTrails;
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(0x7d3684));
    const float* m = &app->getMemory<float>(view + 0x44);
    const float t[3] = { f(view + 0x38), f(view + 0x3c), f(view + 0x40) };
    const float k1 = f(0x56009c), k2 = f(0x5600a0), c1 = f(0x5600a4), c2 = f(0x5600a8);
    auto project = [&](const float p[3], float& sx, float& sy, float& z) {
        const float x = p[0] * m[0] + p[1] * m[3] + p[2] * m[6] + t[0];
        const float y = p[0] * m[1] + p[1] * m[4] + p[2] * m[7] + t[1];
        z = p[0] * m[2] + p[1] * m[5] + p[2] * m[8] + t[2];
        if (!(z > 0.3f))
            return false;
        sx = k1 * x / z + c1;
        sy = k2 * y / z + c2;
        return true;
    };
    s_out.reserve(s_out.size() + s_particles.size());
    const float scale = std::fabs(k1);
    // Where this view's camera is in the world: p M + t is 0 there, so -t M^T.
    float eye[3];
    for (int i = 0; i < 3; ++i)
        eye[i] = -(t[0] * m[i * 3] + t[1] * m[i * 3 + 1] + t[2] * m[i * 3 + 2]);
    if (!isMain)
    {
        for (int i = 0; i < 3; ++i)
        {
            s_mirrorEye[i] = eye[i];
            s_mirrorForward[i] = m[i * 3 + 2];
        }
        s_mirrorFrame = s_frame;
    }
    for (Particle& q : s_particles)
    {
        if (q.behind && isMain)
            continue;
        float (&last)[2] = isMain ? q.last : q.lastMirror;
        bool& hasLast = isMain ? q.hasLast : q.hasLastMirror;
        EffectParticle e{};
        float z = 0.0f;
        /* Not on the lens: one within 1.5 m of the camera is left out, and
         * fades in from 3.5 m -- drawn there, a quad hundreds of pixels across
         * showed its edges (the game splashes its own on the view instead,
         * sub_4ca500, and kills them). */
        if (!project(q.p, e.x, e.y, z) || z < 1.5f)
        {
            /* Behind the camera or on the lens: nothing to run a streak from
             * when it comes back. */
            hasLast = false;
            continue;
        }
        const float near = smoothStep(1.5f, 3.5f, z);
        e.depth = z;
        e.seed = q.seed;
        e.type = float(q.type);
        const float left = 1.0f - q.age / q.life;
        if (q.type == EffectParticle::Droplet || q.type == EffectParticle::Flake)
        {
            /* A drop is a short bright streak from where it was a frame ago,
             * and a flake is drawn the same way: at speed both streak past the
             * windscreen the faster the view moves, and standing still the
             * streak is no longer than the flake's own speck (2026-11-18). */
            e.r = q.colour[0];
            e.g = q.colour[1];
            e.b = q.colour[2];
            e.a = q.type == EffectParticle::Droplet
                      ? q.alpha * near
                      : q.alpha * SDL_min(1.0f, q.age / 0.08f) * SDL_min(1.0f, left * 3.0f) * near;
            e.size = SDL_max(0.8f, SDL_min(scale * q.size / z, 300.0f));
            if (streaks && hasLast)
            {
                e.tx = last[0];
                e.ty = last[1];
            }
            else
            {
                /* Thrown this frame, or the view was cut under it: a streak of
                 * its own motion alone, as a still view would draw it. */
                const float back[3] = { q.p[0] - q.v[0] * 0.03f, q.p[1] - q.v[1] * 0.03f, q.p[2] - q.v[2] * 0.03f };
                float bz;
                if (!project(back, e.tx, e.ty, bz))
                {
                    e.tx = e.x;
                    e.ty = e.y;
                }
            }
            last[0] = e.x;
            last[1] = e.y;
            hasLast = true;
            if (q.type == EffectParticle::Droplet)
                s_sparks.push_back(e);   // added to the picture, like a spark
            else
                s_out.push_back(e);      // blended over it, like a puff
            continue;
        }
        if (q.type == EffectParticle::Spark)
        {
            // White hot to yellow, orange and a dull red as it cools.
            const float heat = left;
            e.r = 1.0f;
            e.g = SDL_min(1.0f, 0.25f + 0.85f * heat);
            e.b = SDL_max(0.0f, heat * heat * 0.8f - 0.1f);
            e.a = SDL_min(1.0f, left * 1.6f) * near;
            e.size = SDL_max(0.8f, scale * q.size / z);
            if (streaks && hasLast)
            {
                e.tx = last[0];
                e.ty = last[1];
            }
            else
            {
                const float back[3] = { q.p[0] - q.v[0] * 0.025f, q.p[1] - q.v[1] * 0.025f, q.p[2] - q.v[2] * 0.025f };
                float bz;
                if (!project(back, e.tx, e.ty, bz))
                {
                    e.tx = e.x;
                    e.ty = e.y;
                }
            }
            last[0] = e.x;
            last[1] = e.y;
            hasLast = true;
            s_sparks.push_back(e);
            continue;
        }
        if (q.type == EffectParticle::Leaf)
        {
            /* A leaf: its quad turned as it spins, squeezed as it tumbles (the
             * renderer's kLeaf, tx the tumble's cosine and ty how dry it is). */
            e.size = SDL_min(scale * q.size / z, 200.0f);
            if (e.size < 0.6f)
                continue;
            e.turn = q.turn;
            e.tx = std::cos(q.tumble);
            /* How dry it is; a leaf a wheel threw up 2 more (the renderer
             * draws it with what the wheels throw, never smeared by the
             * motion blur). */
            e.ty = q.dry + (q.kicked ? 2.0f : 0.0f);
            e.r = q.colour[0];
            e.g = q.colour[1];
            e.b = q.colour[2];
            e.a = q.alpha * near * SDL_min(1.0f, q.age / (q.kicked ? 0.05f : 0.3f)) * SDL_min(1.0f, left * 3.0f);
            s_out.push_back(e);
            continue;
        }
        // A grain's quad is twice it: on grass the renderer draws a blade in it.
        const bool small = q.type == EffectParticle::Grain || q.type == EffectParticle::Blade;
        e.size = SDL_min(scale * q.size / z * (small ? 2.0f : 1.0f), small ? 120.0f : 300.0f);
        e.turn = q.type == EffectParticle::Smoke ? q.aspect
                                                 : q.seed * 6.2832f + q.age * (q.seed - 0.5f) * 14.0f;
        if (e.size < 0.6f)
            continue;
        e.r = q.colour[0];
        e.g = q.colour[1];
        e.b = q.colour[2];
        // Blown dust comes into sight slowly: it starts in the open, ahead (windDust).
        const float fadeIn = !q.blown ? 0.08f : q.type == EffectParticle::Puff ? dust::kPuffFadeIn : dust::kGrainFadeIn;
        const float in = SDL_min(1.0f, q.age / fadeIn) * near;
        const bool puffing = q.type == EffectParticle::Puff || q.type == EffectParticle::Smoke;
        e.a = q.alpha * in * (puffing ? left * left : SDL_min(1.0f, left * 3.0f));
        float oz;
        if (q.noGround || !project(q.origin, e.tx, e.ty, oz))
            e.tx = e.ty = -1.0f;
        s_out.push_back(e);
    }
    /* The road under each car's wheels, for the light its flames throw on it: a
     * wheel's contact point is at +0x304, 0x78 bytes each, and the lowest of the
     * four is the ground the car stands on.  Worked out once a frame, for the
     * cars that light something. */
    float groundY[16];
    bool groundKnown[16] = {};
    auto groundOf = [&](x86::reg32 car) {
        const x86::reg32 slot = (car - x86::reg32(0x5e1120)) / 0x9ac;
        if (car < 0x5e1120 || slot >= 16 || (car - x86::reg32(0x5e1120)) % 0x9ac)
            return f(car + 0x9c) - 0.6f;   // not one of the race's cars: under its centre
        if (!groundKnown[slot])
        {
            float low = 1e9f, at[3];
            for (int w = 0; w < 4; ++w)
            {
                wheelContact(app, car, w, at);
                low = SDL_min(low, at[1]);
            }
            groundY[slot] = low;
            groundKnown[slot] = true;
        }
        return groundY[slot];
    };
    const float light = flameLightSetting();
    /* The exhaust flames: each a ball that grows to its size in a fifth of its
     * second, holds there -- trembling, a little of the car's movement in it --
     * and is out by the end of it (native_exhausts.cpp lit them).  Added to the
     * picture rather than blended into it: light, not paint.  Each throws a pool
     * of its own light on the road under it (EffectParticle::Glow), as wide as
     * the ball is big and as bright as it burns. */
    for (const Flame& flame : s_flames)
    {
        EffectParticle e{};
        float z = 0.0f;
        /* Where it burns: the car's own space, turned into the world as the car
         * is now, so it stays at the pipe's mouth while the car goes. */
        float at[3];
        for (int i = 0; i < 3; ++i)
        {
            const x86::reg32 k = 4 * x86::reg32(i);
            at[i] = f(flame.car + 0x98 + k) + f(flame.car + 0xc0 + k) * flame.at[0]
                    + f(flame.car + 0xcc + k) * flame.at[1] + f(flame.car + 0xd8 + k) * flame.at[2];
        }
        if (!project(at, e.x, e.y, z) || z < 1.5f)
            continue;
        constexpr float grow = 0.18f;   // seconds to its size
        constexpr float hold = 0.80f;   // at its size, trembling, until this
        const float out = 1.0f - smoothStep(hold, flame.life, flame.age);   // and out
        const float size = flame.size * std::sqrt(SDL_min(1.0f, flame.age / grow)) * out;
        /* Its own car's body, where that stands between it and the camera: the
         * camera put into the car's space (its axes are its rows), and rays to
         * the flame tried against the body's triangles (native_exhausts.cpp).
         * The depth buffer did not do this for the car the flame burns on --
         * from in front of the car they showed through it, and a side pipe's
         * through the rear bumper (TODOs.md, 2026-11-18). */
        float through = 1.0f;
        if (flame.exhausts)
        {
            float local[3] = { 0.0f, 0.0f, 0.0f };
            for (int i = 0; i < 3; ++i)          // right, up, forward: +0xc0, +0xcc, +0xd8
                for (int j = 0; j < 3; ++j)      // x, y, z of each
                    local[i] += (eye[j] - f(flame.car + 0x98 + 4 * x86::reg32(j)))
                                * f(flame.car + 0xc0 + 0xc * x86::reg32(i) + 4 * x86::reg32(j));
            through = exhaustBodyLetsThrough(*flame.exhausts, local, flame.at, size);
        }
        /* A jet's flames tremble together, on the jet's clock: each on its own,
         * they would smear the licks they share. */
        const float shake = scale * size * (flame.jet ? kJetTremble : 0.12f) / z;
        const float beat = flame.jet ? s_jetFlow * 6.0f : flame.age * 47.0f;
        const float beatY = flame.jet ? s_jetFlow * 8.0f : flame.age * 59.0f;
        const float middleX = e.x, middleY = e.y;
        e.x += std::sin(beat + flame.seed * 39.0f) * shake;
        e.y += std::cos(beatY + flame.seed * 23.0f) * shake;
        e.size = SDL_min(SDL_max(1.0f, scale * size / z), 400.0f);
        e.depth = z;
        e.r = flame.colour[0];
        e.g = flame.colour[1];
        e.b = flame.colour[2];
        e.a = SDL_min(1.0f, flame.age / 0.05f) * out * smoothStep(1.5f, 3.5f, z) * through;
        e.seed = flame.seed;
        e.type = float(EffectParticle::Flame);
        e.tx = e.ty = -1.0f;
        if (flame.jet)
        {
            /* Which way the jet runs on the picture, and how much of it lies
             * across the view: its radius along the pipe's way, over the same
             * radius on the picture (g_particleShader's jet). */
            float tail[3], tailX = 0.0f, tailY = 0.0f, tailZ = 0.0f;
            for (int i = 0; i < 3; ++i)
            {
                const x86::reg32 k = 4 * x86::reg32(i);
                tail[i] = at[i] + (f(flame.car + 0xc0 + k) * flame.aim[0] + f(flame.car + 0xcc + k) * flame.aim[1]
                                   + f(flame.car + 0xd8 + k) * flame.aim[2]) * flame.size;
            }
            const bool seen = project(tail, tailX, tailY, tailZ);
            const float whole = SDL_max(1e-3f, scale * flame.size / z);
            float dx = seen ? (tailX - middleX) / whole : 0.0f, dy = seen ? (tailY - middleY) / whole : 0.0f;
            const float over = SDL_max(1.0f, std::sqrt(dx * dx + dy * dy));
            e.tx = dx / over;
            e.ty = dy / over;
            e.seed = flame.seed + s_jetFlow;   // the noise runs from the pipe to the tail
            e.turn = 1.0f + flame.down;
        }
        if (through > 0.0f)
            s_sparks.push_back(e);
        /* Its light goes with it: where the body hides the flame, the pool it
         * throws under the car is the body's to hide as well. */
        if (!(light > 0.0f) || !(through > 0.0f) || !(flame.light > 0.0f))
            continue;
        const float pool[3] = { at[0], groundOf(flame.car) + 0.04f, at[2] };
        EffectParticle glow{};
        float poolZ = 0.0f;
        if (!project(pool, glow.x, glow.y, poolZ) || poolZ < 1.5f)
            continue;
        glow.depth = poolZ;
        glow.size = SDL_min(scale * (0.35f + size * 5.0f) / poolZ, 400.0f);
        glow.r = flame.colour[0];
        glow.g = flame.colour[1];
        glow.b = flame.colour[2];
        /* Faint on purpose: light spilling out of a pipe onto the road is a
         * glow, not a puddle of paint -- a third of what the flame itself is
         * worth, so it reads as a tint under the car and nothing more. */
        glow.a = SDL_min(1.0f, flame.age / 0.08f) * out * SDL_min(light, 2.0f) * flame.light * 0.15f
                 * smoothStep(1.5f, 3.5f, poolZ) * through;
        glow.seed = flame.seed;
        glow.type = float(EffectParticle::Glow);
        glow.turn = 0.6f;
        glow.tx = glow.ty = -1.0f;
        s_sparks.push_back(glow);
    }
    /* The torches of the track: licks of fire that come out of the bowl, rise and
     * shrink, one after the other.  Where each is comes from the race's clock alone,
     * so nothing is kept, and far ones have fewer. */
    for (std::size_t n = 0; n < s_torches.size(); ++n)
    {
        const std::array<float, 5>& torch = s_torches[n];
        const float dx = torch[0] - eye[0], dz = torch[2] - eye[2], away = std::sqrt(dx * dx + dz * dz);
        if (torch[4] > 0.0f)
        {
            /* A burst: licks thrown up one after the other, thinner and darker as they rise, and their light. When it comes is the
             * clock's alone too, up to a third of the time between two sooner or later. */
            const float now = float(clock) / 64.0f, turnOf = std::floor(now / torch[4]);
            const float odd = std::sin(turnOf * 12.99f + float(n) * 4.1f) * 43758.5f, late = (odd - std::floor(odd)) * 0.6f * torch[4];
            const float t = now - turnOf * torch[4] - late;
            if (away > kBurstFar || t < 0.0f || t > kBurstSeconds)
                continue;
            constexpr int kPuffs = 16;
            for (int k = -1; k < kPuffs; ++k)     // -1: the light
            {
                const float age = t - 0.08f * float(SDL_max(k, 0)), life = 0.85f, up = age / life;
                const float whole = smoothStep(0.0f, 0.12f, t) * (1.0f - smoothStep(0.7f, kBurstSeconds, t));
                if (k >= 0 && (up <= 0.0f || up >= 1.0f))
                    continue;
                const float turn = float(k) * 2.4f + turnOf;
                const float rise = k < 0 ? 0.5f : 1.75f * up, out = k < 0 ? 0.0f : 0.12f * (1.0f - up) + 0.16f * up * up;
                const float at[3] = { torch[0] + torch[3] * out * std::cos(turn), torch[1] + torch[3] * rise, torch[2] + torch[3] * out * std::sin(turn) };
                EffectParticle e{};
                float z = 0.0f;
                if (!project(at, e.x, e.y, z) || z < 1.5f)
                    continue;
                e.depth = z;
                const float wide = (0.36f + 0.10f * std::sin(turn * 1.7f)) * (1.0f - 0.45f * up), shape = turn * 0.159f;
                const float shown = 1.0f - smoothStep(0.8f * kBurstFar, kBurstFar, away);
                e.size = SDL_min(SDL_max(1.0f, scale * torch[3] * (k < 0 ? 1.3f : wide) / z), 300.0f);
                e.seed = shape - std::floor(shape);
                e.tx = e.ty = -1.0f;
                if (k < 0)
                {
                    e.r = 1.0f, e.g = 0.45f, e.b = 0.12f;
                    e.a = 0.14f * whole * shown;
                    e.type = float(EffectParticle::Glow);
                    e.turn = 1.0f;
                    s_sparks.push_back(e);
                    continue;
                }
                /* Its body covers the sky (added to a bright blue one fire is white), yellow at the foot, red higher up, soot
                 * at the end; a little light over it. */
                const float body = SDL_min(1.0f, up / 0.08f) * (1.0f - smoothStep(0.6f, 1.0f, up)) * shown, soot = smoothStep(0.55f, 0.9f, up);
                e.r = 1.0f - 0.86f * soot;
                e.g = (0.62f - 0.50f * up) * (1.0f - soot) + 0.12f * soot;
                e.b = 0.04f + 0.08f * soot;
                e.a = 0.92f * body;
                e.type = float(EffectParticle::Smoke);
                e.turn = 1.35f;                       // taller than wide
                e.size *= 1.25f;
                s_sparks.push_back(e);
                e.r = 1.0f, e.g = 0.40f, e.b = 0.0f;
                e.a = 0.10f * body * (1.0f - soot);
                e.type = float(EffectParticle::Flame);
                e.turn = 0.0f;
                e.size *= 0.7f;
                s_sparks.push_back(e);
            }
            continue;
        }
        if (away > kTorchFar)
            continue;
        const float seconds = float(clock) / 64.0f, own = float(n) * 0.618f, shown = 1.0f - smoothStep(0.8f * kTorchFar, kTorchFar, away);
        const int licks = away < 60.0f ? 7 : away < 160.0f ? 5 : 3;
        for (int k = 0; k < licks; ++k)
        {
            const float run = seconds * 1.35f + own + float(k) / float(licks);
            const float up = run - std::floor(run), turn = std::floor(run) * 2.4f + float(k) * 1.9f + own * 5.0f;
            const float sway = 0.10f * std::sin(seconds * 3.1f + own * 9.0f) * up;
            const float at[3] = { torch[0] + torch[3] * (0.16f * std::cos(turn) * (1.0f - up) + sway),
                                  torch[1] + torch[3] * (0.05f + 1.05f * up),
                                  torch[2] + torch[3] * (0.16f * std::sin(turn) * (1.0f - up) + sway * 0.6f) };
            EffectParticle e{};
            float z = 0.0f;
            if (!project(at, e.x, e.y, z) || z < 1.5f)
                continue;
            e.depth = z;
            e.size = SDL_min(SDL_max(1.0f, scale * torch[3] * (0.42f - 0.30f * up) / z), 300.0f);
            e.r = 1.0f;
            e.g = 0.50f - 0.22f * up;
            e.b = 0.10f;
            e.a = 0.85f * SDL_min(1.0f, up / 0.12f) * (1.0f - smoothStep(0.55f, 1.0f, up)) * smoothStep(1.5f, 3.5f, z) * shown;
            const float shape = turn * 0.159f;
            e.seed = shape - std::floor(shape);
            e.type = float(EffectParticle::Flame);
            e.tx = e.ty = -1.0f;
            s_sparks.push_back(e);
        }
    }
    /* The career's lights on the road: a gate, the finish, the old line to
     * keep off (native_career_race.cpp). */
    for (const CareerMark& mark : careerMarks(app))
    {
        EffectParticle g{};
        float z = 0.0f;
        if (!project(mark.at, g.x, g.y, z) || z < 2.0f)
            continue;
        g.depth = z;
        g.size = SDL_min(SDL_max(1.0f, scale * mark.radius / z), 600.0f);
        g.r = mark.colour[0];
        g.g = mark.colour[1];
        g.b = mark.colour[2];
        g.a = mark.alpha * smoothStep(2.0f, 5.0f, z);
        g.type = float(EffectParticle::Glow);
        g.turn = 0.35f;
        g.tx = g.ty = -1.0f;
        s_sparks.push_back(g);
    }
    /* The cops' lights at night (coplights): pools down each side, a wash
     * beside, red then blue. */
    if (s_showCops && app->getMemory<x86::reg32>(coplights::kNight) != 0)
    {
        const float light = copLightsSetting();
        const float seconds = float(clock) / 64.0f;
        const float flash[2] = { copFlash(seconds, 0), copFlash(seconds, 1) };
        const x86::reg32 player = playerCar(app);
        float near[3] = { 0.0f, 0.0f, 0.0f };
        if (player)
            for (int i = 0; i < 3; ++i)
                near[i] = f(player + 0x98 + 4 * x86::reg32(i));
        auto glowAt = [&](const float at[3], float radius, float alpha, const float colour[3], float seed,
                          float slope) {
            EffectParticle g{};
            float z = 0.0f;
            if (!(alpha > 0.004f) || !project(at, g.x, g.y, z) || z < 2.0f)
                return;
            g.depth = z;
            g.size = SDL_min(SDL_max(1.0f, scale * radius / z), 600.0f);
            g.r = colour[0];
            g.g = colour[1];
            g.b = colour[2];
            g.a = SDL_min(1.0f, alpha) * smoothStep(2.0f, 5.0f, z);
            g.seed = seed;
            g.type = float(EffectParticle::Glow);
            g.turn = slope;
            g.tx = g.ty = -1.0f;
            s_sparks.push_back(g);
        };
        for (x86::reg32 k = 0; k < 16 && (flash[0] > 0.0f || flash[1] > 0.0f); ++k)
        {
            const x86::reg32 car = 0x5e1120 + k * 0x9ac;
            const x86::reg32 record = app->getMemory<x86::reg32>(car + 0x220);
            if (record < 0x6fd52c || record >= 0x6fd52c + 16 * 0x6c || (record - 0x6fd52c) % 0x6c)
                continue;   // not in the race
            if (!(app->getMemory<x86::reg8>(car + 0x200) & 0x20) || car == player)
                continue;   // not a cop, or the player's own
            float centre[3], right[3], up[3], forward[3];
            for (int i = 0; i < 3; ++i)
            {
                const x86::reg32 o = 4 * x86::reg32(i);
                centre[i] = f(car + 0x98 + o);
                right[i] = f(car + 0xc0 + o);
                up[i] = f(car + 0xcc + o);
                forward[i] = f(car + 0xd8 + o);
            }
            const float away[3] = { centre[0] - near[0], centre[1] - near[1], centre[2] - near[2] };
            if (player && away[0] * away[0] + away[1] * away[1] + away[2] * away[2] > coplights::kReach * coplights::kReach)
                continue;
            // The road under it: the mean of where its wheels touch.
            float ground[3] = { 0.0f, 0.0f, 0.0f };
            for (int w = 0; w < 4; ++w)
            {
                float at[3];
                wheelContact(app, car, w, at);
                for (int i = 0; i < 3; ++i)
                    ground[i] += at[i] * 0.25f;
            }
            for (int side = 0; side < 2; ++side)
            {
                const float sign = side == 0 ? -1.0f : 1.0f;   // red on its left, blue on its right
                const float* colour = side == 0 ? coplights::kRed : coplights::kBlue;
                const float on = flash[side] * light;
                if (on <= 0.0f)
                    continue;
                for (int along = -1; along <= 1; ++along)
                {
                    float at[3];
                    for (int i = 0; i < 3; ++i)
                        at[i] = ground[i] + right[i] * sign * coplights::kSide + forward[i] * float(along) * 1.6f
                                + up[i] * 0.05f;
                    glowAt(at, coplights::kPoolRadius, on * coplights::kPoolAlpha * (along == 0 ? 1.0f : 0.75f),
                           colour, float(k) * 0.07f + float(along) * 0.3f, coplights::kPull);
                }
                float wash[3];
                for (int i = 0; i < 3; ++i)
                    wash[i] = ground[i] + right[i] * sign * coplights::kWashSide + up[i] * coplights::kWashHeight;
                glowAt(wash, coplights::kWashRadius, on * coplights::kWashAlpha, colour, float(k) * 0.07f + 0.9f,
                       0.35f);
            }
        }
    }
    for (std::size_t k = 0; k < s_teeth.size(); ++k)
    {
        EffectParticle e{};
        float z = 0.0f;
        if (!project(s_teeth[k].data(), e.x, e.y, z))
            continue;
        // A spike and its belt, 12 cm, its quad round its middle, a little up.
        e.depth = z;
        e.size = SDL_max(1.0f, scale * 0.12f / z);
        e.y -= e.size * 0.5f;
        e.r = e.g = e.b = 1.0f;
        e.a = 1.0f;
        e.seed = float(k % 7) / 7.0f;
        e.type = float(EffectParticle::Spike);
        e.tx = e.ty = -1.0f;
        s_out.push_back(e);
    }
    /* The air trails: each strand's pieces between two frames' points a thin
     * streak, narrow at its newest end and wider towards its oldest, fading
     * with its age and its life. */
    for (int n = 0; trails && n < kStrands; ++n)
    {
        const Strand& strand = s_strands[n];
        const auto& points = strand.points;
        for (std::size_t k = 1; k < points.size(); ++k)
        {
            const TrailPoint& a = points[k - 1];
            const TrailPoint& b = points[k];
            const float age = float(clock - b.clock) / float(kTrailTicks);
            const float alpha = 0.6f * SDL_min(a.strength, b.strength) * (1.0f - age) * (1.0f - 0.5f * age);
            if (alpha < 0.01f || b.clock - a.clock > 20)
                continue;
            EffectParticle e{};
            float za = 0.0f, zb = 0.0f;
            if (!project(b.p, e.x, e.y, zb) || !project(a.p, e.tx, e.ty, za) || SDL_min(za, zb) < 1.5f)
                continue;
            e.depth = SDL_min(za, zb);
            constexpr float thick_overall = 2.0, thick_head = 0.3, thick_tail = 1.4;
            e.size = SDL_max(0.6f, scale * strand.width * 
                             thick_overall * (thick_head + thick_tail * age) / e.depth);
            e.r = e.g = e.b = 1.0f;
            e.a = alpha * smoothStep(1.5f, 3.0f, e.depth);
            e.type = float(EffectParticle::Streak);
            s_sparks.push_back(e);
        }
    }
}

/* The view's particles as the renderer takes them: the blended ones first, back
 * to front, then the added ones. */
std::vector<EffectParticle> takeOut()
{
    std::sort(s_out.begin(), s_out.end(), deeper);
    std::vector<EffectParticle> all;
    all.reserve(s_out.size() + s_sparks.size());
    all.insert(all.end(), s_out.begin(), s_out.end());
    all.insert(all.end(), s_sparks.begin(), s_sparks.end());
    s_out.clear();
    s_sparks.clear();
    return all;
}

}  // namespace

/* Whether the port draws the weather's flakes and drops itself (NFS_WEATHER_PARTICLES):
 * native_vertices.cpp leaves a particle that comes onto the camera out of the
 * game's splash when it does. */
/* The frame being moved drew no sky (skylessFrameDone, native_render.cpp). */
void particlesSkyless(bool skyless)
{
    s_skyless = skyless;
}

bool ownWeather()
{
    return weatherSetting();
}

/* Whether the game's own particle sprites are drawn at all (NFS_GAME_SPRITES):
 * off by default, and native_vertices.cpp then draws none of them -- neither
 * the pool's quads (particlesNative) nor the drops on the view (dropsNative).
 * Every picture in the game's particle set is a 565 texel with no alpha of its
 * own and nothing cuts it out (TECHNICAL.md), and the pool turns each quad to
 * its particle's spin (+0x38, +0x3c), so each one was a turned square of
 * picture over the view, brighter or dimmer than what was behind it, the
 * flakes and drops that come onto the camera worst of all.  Nothing the port
 * needs goes through that path: the dust, the grass, the spray, the smoke, the
 * exhaust flames and the weather are all made and drawn by this file, and with
 * the game's kinds taken over (particleTakeOver) it has none of its own to draw.
 *
 * They are drawn anyway wherever the port leaves a kind to the game -- its own
 * particles off, one of their switches off, or split screen, where every kind
 * is the game's -- since something is better than nothing, the squares and all.
 * `NFS_GAME_SPRITES=1`/`on` brings them back everywhere, for a comparison. */
bool gameSprites(win32::WinApplication* app)
{
    static const bool forced = [] {
        const char* text = SDL_getenv("NFS_GAME_SPRITES");
        return text && (SDL_strcmp(text, "1") == 0 || SDL_strcasecmp(text, "on") == 0);
    }();
    return forced || setting() <= 0.0f || smokeSetting() <= 0.0f || !weatherSetting() || !spraySetting()
        || app->getMemory<x86::reg32>(0x6fd3b0) == 1;
}

/* The EMP's target and the racer the player chases (native_emp.cpp), each
 * boxed on the screen: the eight corners of the car's box -- kBoxHalfWidth
 * across, kBoxHalfLength along, kBoxBelow under its centre to kBoxAbove over
 * it -- projected into the main view as the particles are (projectParticles),
 * their bounds handed to the HUD (native_emp_gauge.cpp) in the game's pixels.
 * A car with a corner behind the camera is not boxed. */
void markTargets(win32::WinApplication* app, x86::reg32 view)
{
    constexpr float kBoxHalfWidth = 1.0f, kBoxHalfLength = 2.3f, kBoxBelow = 0.6f, kBoxAbove = 0.8f;
    empClearTargetBoxes();
    if (!view)
        return;
    const x86::reg32 cars[2] = { empTargetCar(), empChaseCar(app) };
    if (!cars[0] && !cars[1])
        return;
    auto f = [app](x86::reg32 address) { return app->getMemory<float>(address); };
    const float* m = &app->getMemory<float>(view + 0x44);
    const float t[3] = { f(view + 0x38), f(view + 0x3c), f(view + 0x40) };
    const float k1 = f(0x56009c), k2 = f(0x5600a0), c1 = f(0x5600a4), c2 = f(0x5600a8);
    static const bool traced = SDL_getenv("NFS_EMP_TRACE") != nullptr;
    static bool said = false;
    if (traced && !said)
    {
        said = true;   // the projection's centre against the HUD's size: the boxes' pixels are the HUD's
        SDL_Log("[EMP] the view's projection: centre %.1f %.1f, scale %.1f %.1f; the HUD %u x %u", double(c1),
                double(c2), double(k1), double(k2), unsigned(app->getMemory<x86::reg32>(0x7cdac8)),
                unsigned(app->getMemory<x86::reg32>(0x7cdacc)));
    }
    for (int which = 0; which < 2; ++which)
    {
        const x86::reg32 car = cars[which];
        if (!car)
            continue;
        float centre[3], right[3], up[3], forward[3];
        for (int i = 0; i < 3; ++i)
        {
            const x86::reg32 o = 4 * x86::reg32(i);
            centre[i] = f(car + 0x98 + o);
            right[i] = f(car + 0xc0 + o);
            up[i] = f(car + 0xcc + o);
            forward[i] = f(car + 0xd8 + o);
        }
        float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
        bool seen = true;
        for (int corner = 0; corner < 8 && seen; ++corner)
        {
            const float a = (corner & 1) ? kBoxHalfWidth : -kBoxHalfWidth;
            const float b = (corner & 2) ? kBoxHalfLength : -kBoxHalfLength;
            const float c = (corner & 4) ? kBoxAbove : -kBoxBelow;
            float p[3];
            for (int i = 0; i < 3; ++i)
                p[i] = centre[i] + right[i] * a + forward[i] * b + up[i] * c;
            const float x = p[0] * m[0] + p[1] * m[3] + p[2] * m[6] + t[0];
            const float y = p[0] * m[1] + p[1] * m[4] + p[2] * m[7] + t[1];
            const float z = p[0] * m[2] + p[1] * m[5] + p[2] * m[8] + t[2];
            if (!(z > 0.3f))
            {
                seen = false;
                break;
            }
            const float sx = k1 * x / z + c1, sy = k2 * y / z + c2;
            x0 = SDL_min(x0, sx);
            x1 = SDL_max(x1, sx);
            y0 = SDL_min(y0, sy);
            y1 = SDL_max(y1, sy);
        }
        if (seen)
            empSetTargetBox(which, x0, y0, x1, y1);
    }
}

/* The opponents' markers (native_standings.cpp): a point kMarkerHeight over
 * each racer's centre, along its up, projected into the main view as
 * markTargets projects (the view's matrix at +0x44, its place at +0x38, the
 * projection at [0x56009c..a8]) and handed over in the game's pixels where it
 * falls on the picture, in front of the camera.  The player's car is handed
 * over too; the HUD leaves it out. */
void markOpponents(win32::WinApplication* app, x86::reg32 view)
{
    constexpr float kMarkerHeight = 1.4f;       // metres over the car's centre
    constexpr float kNearest = 0.3f;            // in front of the camera by at least this
    constexpr x86::reg32 kRacers = 0x5efc48, kRacerCount = 0x5efda0, kMostRacers = 16;
    standingsClearMarkers();
    if (!view)
        return;
    auto f = [app](x86::reg32 address) { return app->getMemory<float>(address); };
    const float* m = &app->getMemory<float>(view + 0x44);
    const float t[3] = { f(view + 0x38), f(view + 0x3c), f(view + 0x40) };
    const float k1 = f(0x56009c), k2 = f(0x5600a0), c1 = f(0x5600a4), c2 = f(0x5600a8);
    const float hudW = float(app->getMemory<x86::reg32>(0x7cdac8)), hudH = float(app->getMemory<x86::reg32>(0x7cdacc));
    const x86::reg32 count = SDL_min(app->getMemory<x86::reg32>(kRacerCount), kMostRacers);
    for (x86::reg32 k = 0; k < count; ++k)
    {
        const x86::reg32 car = app->getMemory<x86::reg32>(kRacers + k * 4);
        if (!car)
            continue;
        float p[3];
        for (int i = 0; i < 3; ++i)
        {
            const x86::reg32 o = 4 * x86::reg32(i);
            p[i] = f(car + 0x98 + o) + f(car + 0xcc + o) * kMarkerHeight;
        }
        const float x = p[0] * m[0] + p[1] * m[3] + p[2] * m[6] + t[0];
        const float y = p[0] * m[1] + p[1] * m[4] + p[2] * m[7] + t[1];
        const float z = p[0] * m[2] + p[1] * m[5] + p[2] * m[8] + t[2];
        if (!(z > kNearest))
            continue;
        const float sx = k1 * x / z + c1, sy = k2 * y / z + c2;
        if (sx >= 0.0f && sx <= hudW && sy >= 0.0f && sy <= hudH)
            standingsSetMarker(car, sx, sy);
    }
}

void lakeEye(const float at[3]);   // native_ground.cpp

void particlesFrame(win32::WinApplication* app, x86::reg32 view)
{
    s_frameOn = false;
    s_out.clear();
    s_sparks.clear();
    s_teeth.clear();
    /* The drops the game puts on the view (0x7f0bd0, 200 a player, drawn by
     * sub_4cb750): while the game's sprites are not drawn, one is a turned
     * rectangle of blurred picture over the view and nothing may show it, so
     * they are cleared once a frame and the splash that made them splashes
     * nothing -- whatever path drew them, the weather on the lens is the port's
     * own particles (throwWeather). */
    if (!gameSprites(app))
    {
        x86::reg32 live = 0;
        for (int player = 0; player < 2; ++player)
        {
            for (int drop = 0; drop < 200; ++drop)
            {
                const x86::reg32 address = 0x7f0bd0 + x86::reg32(player) * 0x3200 + x86::reg32(drop) * 0x40;
                if (app->getMemory<x86::reg32>(address) != 0)
                    ++live;
                app->getMemory<x86::reg32>(address) = 0;
            }
        }
        /* NFS_SPRITE_TRACE: how many the game had made, once each time there
         * are any -- the splash (sub_4ca500), and so the game's own particle
         * drawing, is what makes them. */
        static const bool traced = SDL_getenv("NFS_SPRITE_TRACE") != nullptr;
        static x86::reg32 s_wasLive = 0;
        if (traced && live != 0 && s_wasLive == 0)
            SDL_Log("[SPRITE] the drops on the view: %u live, cleared", unsigned(live));
        s_wasLive = live;
    }
    pursuitFrame(app, s_teeth);   // Hot Pursuit's spike strips, their spikes drawn with them
    markTargets(app, view);       // the EMP's target and the chase's, boxed on the HUD
    markOpponents(app, view);     // the opponents' markers (native_standings.cpp)
    s_showTrails = trailsOn() && app->getMemory<x86::reg32>(0x6fd3b0) != 1;
    s_showFlames = exhaustFlamesOn();
    s_showCops = copLightsSetting() > 0.0f;
    if (setting() <= 0.0f && s_teeth.empty() && !s_showTrails && !s_showFlames && !s_showCops && s_torches.empty())
        return;
    /* Where the camera is, for the weather to fall round: the view turns a
     * point p into p M + t (M at +0x44, t at +0x38), so the camera, at 0 in
     * the view, is -t M^T. */
    if (view)
    {
        const float* m = &app->getMemory<float>(view + 0x44);
        const float t[3] = { app->getMemory<float>(view + 0x38), app->getMemory<float>(view + 0x3c),
                             app->getMemory<float>(view + 0x40) };
        for (int i = 0; i < 3; ++i)
            s_camera[i] = -(t[0] * m[i * 3] + t[1] * m[i * 3 + 1] + t[2] * m[i * 3 + 2]);
        lakeEye(s_camera);   // under the water, its colour (native_ground.cpp)
        s_cameraKnown = true;
        /* Looked at from where: the way this view looks (the third row of M,
         * which is what its z is made of) and where from.  A frame that turns
         * the view round -- the look-back key, a replay's cut, another car's
         * camera -- is not the drops' motion, and nothing is streaked across
         * it; the car's own turning of a few degrees is, and is. */
        const float forward[3] = { m[2], m[5], m[8] };
        const float dx = s_camera[0] - s_cameraWas[0], dy = s_camera[1] - s_cameraWas[1];
        const float dz = s_camera[2] - s_cameraWas[2];
        const float turn = forward[0] * s_forward[0] + forward[1] * s_forward[1] + forward[2] * s_forward[2];
        s_cut = s_viewWas && (turn < 0.94f || dx * dx + dy * dy + dz * dz > 64.0f);
        SDL_memcpy(s_forward, forward, sizeof s_forward);
        SDL_memcpy(s_cameraWas, s_camera, sizeof s_cameraWas);
        s_viewWas = true;
    }
    ++s_frame;
    // The clock's state and what the cars and the engines make, once a frame.
    const Uint64 began = perfTracing() ? SDL_GetTicksNS() : 0;
    frameParticles(app);
    s_frameOn = true;
    projectParticles(app, view, true);
    win32::glide2x::effectParticles(takeOut());
    if (perfTracing())
    {
        s_cost.frameMs += double(SDL_GetTicksNS() - began) * 1e-6;
        s_cost.most = SDL_max(s_cost.most, s_particles.size());
        static Uint64 said = 0;
        if (++s_cost.frames >= 30 && SDL_GetTicksNS() - said >= SDL_NS_PER_SECOND)
        {
            said = SDL_GetTicksNS();
            const double n = double(s_cost.frames);
            SDL_Log("[PERF] particles: %.2f ms a frame, the mirror's %.2f; %zu at most (%zu weather), %.0f added a "
                    "frame, %.0f of them in a full pool",
                    s_cost.frameMs / n, s_cost.mirrorMs / n, s_cost.most, s_weatherCount, double(s_cost.added) / n,
                    double(s_cost.replaced) / n);
            s_cost = ParticleCost{};
        }
    }
}

/* The rear-view mirror: the same particles, in the mirror's own view, so that
 * what burns or smokes behind the car is behind it in the mirror too.  Called
 * for a frame's views after the first (the mirror's record is the main one's
 * +0x54), once the main view has made them.  The mirror's world is drawn after
 * the main view's whole-picture pass, over whatever that put there, so its
 * particles are handed over apart (glide2x::mirrorParticles). */
void particlesMirrorFrame(win32::WinApplication* app, x86::reg32 view)
{
    if (!s_frameOn || !view)
        return;
    const Uint64 began = perfTracing() ? SDL_GetTicksNS() : 0;
    projectParticles(app, view, false);
    win32::glide2x::mirrorParticles(takeOut());
    if (perfTracing())
        s_cost.mirrorMs += double(SDL_GetTicksNS() - began) * 1e-6;
}

void throwHayBurst(const float at[3], const float velocity[3])
{
    throwHayBurstImpl(at, velocity);
}

/* The torches that burn beside this race's road (native_world_objects.cpp). */
void worldTorches(const float (*torches)[5], int count)
{
    s_torches.resize(std::size_t(SDL_max(count, 0)));
    for (std::size_t k = 0; k < s_torches.size(); ++k)
        std::copy(torches[k], torches[k] + 5, s_torches[k].begin());
}

/* A sign smashed (native_objects.cpp): flat pieces of it turning in the air --
 * planks and splinters of a wooden board, bits of a road sign's yellow and black --
 * from all over it, on the way the car went, and the snow off it. */
void throwShards(const float at[3], const float velocity[3], float wide, float high, bool board)
{
    const float scale = setting();
    if (scale <= 0.0f)
        return;
    const float speed = std::sqrt(velocity[0] * velocity[0] + velocity[2] * velocity[2]);
    const float pace = SDL_clamp(speed / 25.0f, 0.35f, 1.5f);
    const float ax = speed > 0.1f ? -velocity[2] / speed : 1.0f, az = speed > 0.1f ? velocity[0] / speed : 0.0f;   // across the car's way
    const int pieces = int((board ? 95.0f : 34.0f) * scale);
    for (int k = 0; k < pieces; ++k)
    {
        Particle g{};
        const float off = randomRange(-1.0f, 1.0f) * SDL_min(wide, 2.2f) * 0.8f, up = randomRange(0.05f, 1.0f) * high;
        g.p[0] = at[0] + ax * off;
        g.p[1] = at[1] + up;
        g.p[2] = at[2] + az * off;
        for (int i = 0; i < 3; ++i)
            g.origin[i] = g.p[i];
        const float low = 1.0f - 0.6f * up / SDL_max(high, 0.1f);   // hit at its foot: the top drops where it stood
        const float carried = randomRange(0.25f, 0.8f) * low;
        g.v[0] = velocity[0] * carried + ax * off * randomRange(0.6f, 2.4f) + randomRange(-1.5f, 1.5f) * pace;
        g.v[2] = velocity[2] * carried + az * off * randomRange(0.6f, 2.4f) + randomRange(-1.5f, 1.5f) * pace;
        g.v[1] = randomRange(0.5f, 6.0f) * pace * low;
        g.floor = at[1] + 0.02f;
        g.life = randomRange(1.6f, 3.0f);
        g.size = (k % 3 == 0 ? randomRange(0.35f, 0.8f) : randomRange(0.10f, 0.28f)) * (board ? 1.0f : 0.7f);
        g.seed = random01();
        g.alpha = 1.0f;
        g.noGround = true;
        const float tint = randomRange(0.7f, 1.15f);
        const bool dark = !board && k % 4 == 0;
        g.colour[0] = (dark ? 0.10f : board ? 0.42f : 0.88f) * tint;
        g.colour[1] = (dark ? 0.10f : board ? 0.27f : 0.68f) * tint;
        g.colour[2] = (dark ? 0.10f : board ? 0.15f : 0.12f) * tint;
        g.type = EffectParticle::Shard;
        add(g);
    }
    const int puffs = int((board ? 9.0f : 4.0f) * scale);
    for (int k = 0; k < puffs; ++k)
    {
        Particle m{};
        for (int i = 0; i < 3; ++i)
            m.p[i] = m.origin[i] = at[i] + randomRange(-0.8f, 0.8f);
        m.p[1] = at[1] + randomRange(0.2f, 0.6f) * high;
        m.v[0] = velocity[0] * randomRange(0.1f, 0.4f) + randomRange(-1.0f, 1.0f);
        m.v[2] = velocity[2] * randomRange(0.1f, 0.4f) + randomRange(-1.0f, 1.0f);
        m.v[1] = randomRange(0.2f, 1.2f);
        m.floor = at[1];
        m.life = randomRange(0.8f, 1.6f);
        m.size = randomRange(0.4f, 0.8f);
        m.grow = randomRange(0.8f, 1.6f);
        m.seed = random01();
        m.alpha = randomRange(0.3f, 0.5f);
        m.colour[0] = 0.92f; m.colour[1] = 0.95f; m.colour[2] = 0.98f;
        m.noGround = true;
        m.type = EffectParticle::Puff;
        add(m);
    }
}

/* A car into a lake (native_ground.cpp), at the water's level: a crown of drops
 * thrown out and up, a white column over it, and foam lying where it went in;
 * all of it more with the strength (about 1 for a car at speed, under a third
 * for the churning after). */
void throwSplash(const float at[3], const float velocity[3], float level, float strength)
{
    const float scale = setting();
    if (scale <= 0.0f || strength <= 0.0f)
        return;
    const auto place = [&](Particle& q, float spread) {
        const float turn = randomRange(0.0f, 6.2832f), off = std::sqrt(random01()) * spread;
        q.p[0] = at[0] + std::cos(turn) * off;
        q.p[1] = level + 0.05f;
        q.p[2] = at[2] + std::sin(turn) * off;
        for (int i = 0; i < 3; ++i)
            q.origin[i] = q.p[i];
        q.floor = level;
        q.seed = random01();
        q.noGround = true;
        return turn;
    };
    const float tall = std::sqrt(strength);
    const int drops = int(170.0f * strength * scale + random01());
    for (int k = 0; k < drops; ++k)
    {
        Particle d{};
        const float turn = place(d, 1.9f), out = randomRange(0.8f, 5.2f) * tall;
        d.v[0] = velocity[0] * randomRange(0.15f, 0.5f) + std::cos(turn) * out;
        d.v[2] = velocity[2] * randomRange(0.15f, 0.5f) + std::sin(turn) * out;
        d.v[1] = randomRange(2.5f, 10.5f) * tall;
        d.life = randomRange(0.7f, 1.7f);
        d.size = randomRange(0.018f, 0.055f);
        d.alpha = randomRange(0.55f, 0.95f);
        const float tint = randomRange(0.86f, 1.0f);
        d.colour[0] = 0.86f * tint; d.colour[1] = 0.94f * tint; d.colour[2] = tint;
        d.type = EffectParticle::Grain;
        add(d);
    }
    const int puffs = int(16.0f * strength * scale + random01());
    for (int k = 0; k < puffs; ++k)
    {
        Particle m{};
        const float turn = place(m, 1.5f), out = randomRange(0.3f, 2.4f) * tall;
        m.v[0] = velocity[0] * randomRange(0.1f, 0.35f) + std::cos(turn) * out;
        m.v[2] = velocity[2] * randomRange(0.1f, 0.35f) + std::sin(turn) * out;
        m.v[1] = randomRange(1.5f, 7.5f) * tall;
        m.life = randomRange(0.7f, 1.5f);
        m.size = randomRange(0.35f, 0.75f) * (0.6f + 0.4f * tall);
        m.grow = randomRange(1.0f, 2.2f) * tall;
        m.alpha = randomRange(0.35f, 0.6f);
        m.colour[0] = 0.86f; m.colour[1] = 0.92f; m.colour[2] = 0.97f;
        m.type = EffectParticle::Puff;
        add(m);
    }
    const int foam = int(6.0f * strength * scale + random01());
    for (int k = 0; k < foam; ++k)
    {
        Particle f{};
        const float turn = place(f, 1.6f), out = randomRange(0.6f, 1.8f) * tall;
        f.v[0] = std::cos(turn) * out;
        f.v[2] = std::sin(turn) * out;
        f.v[1] = 0.05f;
        f.life = randomRange(1.4f, 2.6f);
        f.size = randomRange(0.5f, 0.9f);
        f.grow = randomRange(0.6f, 1.2f);
        f.alpha = randomRange(0.2f, 0.36f);
        f.colour[0] = 0.88f; f.colour[1] = 0.94f; f.colour[2] = 0.98f;
        f.type = EffectParticle::Puff;
        add(f);
    }
}

/* A car through a stream (native_ground.cpp), a few ticks' worth: a low sheet of drops off each line of
 * tyres, out to its side and back, and a little mist.  Few on purpose: the wake itself is the water's shader's. */
void throwWash(const float at[3], const float velocity[3], float level, float strength)
{
    const float scale = setting(), speed = std::hypot(velocity[0], velocity[2]);
    if (scale <= 0.0f || strength <= 0.0f || speed < 0.5f)
        return;
    const float fx = velocity[0] / speed, fz = velocity[2] / speed, tall = std::sqrt(strength);
    const auto start = [&](Particle& q, float side) {
        const float along = randomRange(0.0f, 1.0f) < 0.6f ? randomRange(1.0f, 1.6f) : randomRange(-1.6f, -1.0f);
        const float off = side * randomRange(0.75f, 1.05f);
        q.p[0] = at[0] + fx * along - fz * off;
        q.p[1] = level + 0.04f;
        q.p[2] = at[2] + fz * along + fx * off;
        for (int i = 0; i < 3; ++i)
            q.origin[i] = q.p[i];
        q.floor = level;
        q.seed = random01();
        q.noGround = true;
    };
    for (const float side : { -1.0f, 1.0f })
    {
        const int drops = int((6.0f + 22.0f * strength) * scale + random01());
        for (int k = 0; k < drops; ++k)
        {
            Particle d{};
            start(d, side);
            const float out = side * randomRange(1.2f, 5.5f) * tall, on = speed * randomRange(0.35f, 0.75f);
            d.v[0] = fx * on - fz * out;
            d.v[2] = fz * on + fx * out;
            d.v[1] = randomRange(1.4f, 5.6f) * tall;
            d.life = randomRange(0.4f, 1.0f);
            d.size = randomRange(0.018f, 0.055f);
            d.alpha = randomRange(0.5f, 0.9f);
            const float tint = randomRange(0.86f, 1.0f);
            d.colour[0] = 0.86f * tint; d.colour[1] = 0.94f * tint; d.colour[2] = tint;
            d.type = EffectParticle::Grain;
            add(d);
        }
        const int puffs = int(2.6f * strength * scale + random01());
        for (int k = 0; k < puffs; ++k)
        {
            Particle m{};
            start(m, side);
            const float out = side * randomRange(0.8f, 2.6f) * tall, on = speed * randomRange(0.3f, 0.6f);
            m.v[0] = fx * on - fz * out;
            m.v[2] = fz * on + fx * out;
            m.v[1] = randomRange(0.8f, 2.4f) * tall;
            m.life = randomRange(0.4f, 0.9f);
            m.size = randomRange(0.18f, 0.40f);
            m.grow = randomRange(0.8f, 1.6f);
            m.alpha = randomRange(0.30f, 0.55f);
            m.colour[0] = 0.86f; m.colour[1] = 0.92f; m.colour[2] = 0.97f;
            m.type = EffectParticle::Puff;
            add(m);
        }
    }
}

}  // namespace nfs3hp
