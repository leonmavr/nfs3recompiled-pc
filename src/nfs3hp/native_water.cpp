/* The sea of Atlantica and Aquatica (NFS_WATER; TECHNICAL.md, "Water").  The
 * game draws no water there: what shows past the shore is the lower half of its
 * horizon's gradient, and the walls that go down into it are cards fading out
 * (kSubmergedPictures, thrashrenderer.cpp) from the waterline down.  Here each view's
 * sea is a plane at that waterline, drawn over the sky (thrashwater.cpp). */
#include "native_water.h"
#include "native_track_imports.h"
#include <lib/winapp.h>
#include <winapi/glide2x.h>
#include <algorithm>
#include <cmath>

namespace nfs3hp
{
namespace
{

constexpr x86::reg32 kTrack = 0x6fd4ac;
constexpr x86::reg32 kViewMove = 0x38, kViewMatrix = 0x44;     // of a view
constexpr x86::reg32 kProjection = 0x56009c;                   // four floats: scale x, y, centre x, y
constexpr x86::reg32 kAtlantica = 2, kAquatica = 6;

constexpr float kLeastOver = 1.5f;        // m: the sea is never nearer under the eye than this
constexpr float kFootNear = 220.0f;       // m: a waterfall's foam is drawn this near
constexpr float kTunnel = -11.5f;         // m: an eye lower than this in Aquatica is in the tunnel under the sea

/* The waterlines, from the tops of the submerged cards: where, and how high.
 * Between two the sea slopes from one to the other, further off than shows. */
struct Shore
{
    float x, z, height;
};
constexpr Shore kAtlanticaShores[] = {
    { -122.0f, 245.0f, 4.8f }, { 219.0f, -314.0f, -5.0f }, { -182.0f, -368.0f, 8.0f }, { -229.0f, -480.0f, 8.0f },
    { 294.0f, -1169.0f, -9.4f }, { -253.0f, -1091.0f, -9.4f },
};
constexpr Shore kAquaticaShores[] = {
    { -138.0f, 254.0f, 4.8f }, { 1038.0f, -724.0f, -4.4f }, { 578.0f, -1147.0f, -9.4f }, { 90.0f, -1157.0f, -9.4f },
    { -253.0f, -1091.0f, -9.4f },
};

/* The feet of the waterfalls that fall into the sea: x, z of a stretch's two ends. */
struct Foot
{
    float x0, z0, x1, z1;
};
constexpr Foot kSharedFeet[] = {
    { -121.5f, 169.8f, -116.3f, 198.4f }, { -116.3f, 198.4f, -105.7f, 254.5f }, { -105.7f, 254.5f, -101.5f, 267.1f },
    { -101.5f, 267.1f, -96.3f, 285.8f },
};
constexpr Foot kAtlanticaFeet[] = {
    { 200.0f, -210.0f, 190.0f, -220.0f }, { 190.0f, -220.0f, 190.0f, -250.0f }, { 190.0f, -250.0f, 200.0f, -260.0f },
    { 200.0f, -260.0f, 200.0f, -280.0f }, { 200.0f, -280.0f, 210.0f, -290.0f }, { 210.0f, -340.0f, 200.0f, -350.0f },
    { 200.0f, -350.0f, 200.0f, -380.0f }, { 200.0f, -380.0f, 209.7f, -388.2f }, { 209.7f, -388.2f, 220.0f, -397.0f },
};

template <std::size_t N> float waterline(const Shore (&shores)[N], float x, float z)
{
    float sum = 0.0f, weights = 0.0f;
    for (const Shore& s : shores)
    {
        const float d2 = (x - s.x) * (x - s.x) + (z - s.z) * (z - s.z) + 1.0f;
        const float weight = 1.0f / (d2 * d2 * d2);
        sum += s.height * weight;
        weights += weight;
    }
    return sum / weights;
}

template <std::size_t N> void addFeet(const Foot (&feet)[N], win32::glide2x::SeaPass& pass)
{
    for (const Foot& f : feet)
    {
        const float dx = 0.5f * (f.x0 + f.x1) - pass.eye[0], dz = 0.5f * (f.z0 + f.z1) - pass.eye[2];
        if (pass.footCount >= win32::glide2x::SeaPass::kFeet || dx * dx + dz * dz > kFootNear * kFootNear)
            continue;
        float* to = pass.feet[pass.footCount++];
        to[0] = f.x0;
        to[1] = f.z0;
        to[2] = f.x1;
        to[3] = f.z1;
    }
}

}  // namespace

bool trackSea(win32::WinApplication* app, float& level);        // native_ground.cpp

bool seaTrack(win32::WinApplication* app)
{
    float level = 0.0f;
    if (!app || tracks::importedChosen())
        return app && trackSea(app, level);
    const x86::reg32 track = app->getMemory<x86::reg32>(kTrack);
    return track == kAtlantica || track == kAquatica;
}

/* A track's sky is painted at the height of its road (the .hrz's base of the shaded area, a place in the world): from Raceway
 * #5's hills, 250 m up, the pale of the horizon lay nine degrees under the true one, behind the sea, and the sea met the blue
 * further up in a hard line.  A track added with a sea of its own has it go up with the eye. */
float skyLift(win32::WinApplication* app, x86::reg32 view)
{
    float level = 0.0f;
    if (!app || !view || !tracks::importedChosen() || !trackSea(app, level))
        return 0.0f;
    float up = 0.0f;
    for (x86::reg32 k = 0; k < 3; ++k)
        up -= app->getMemory<float>(view + kViewMove + 4 * k) * app->getMemory<float>(view + kViewMatrix + 4 * (3 + k));
    return std::max(up, 0.0f);
}

int streamWakes(win32::WinApplication* app, float out[8][8]);   // native_ground.cpp

void drawWaterOfView(win32::WinApplication* app, x86::reg32 view)
{
    if (!app || !view)
        return;
    win32::glide2x::SeaPass pass{};
    float move[3];
    for (int k = 0; k < 9; ++k)
        pass.matrix[k] = app->getMemory<float>(view + kViewMatrix + x86::reg32(k) * 4);
    for (int k = 0; k < 3; ++k)
        move[k] = app->getMemory<float>(view + kViewMove + x86::reg32(k) * 4);
    for (int j = 0; j < 3; ++j)
        pass.eye[j] = -(move[0] * pass.matrix[3 * j] + move[1] * pass.matrix[3 * j + 1] + move[2] * pass.matrix[3 * j + 2]);
    win32::glide2x::waterView(pass.eye, pass.matrix);
    float wakes[8][8];
    win32::glide2x::waterWakes(streamWakes(app, wakes), wakes);
    if (!seaTrack(app))
        return;
    float own = 0.0f;
    const bool added = tracks::importedChosen() && trackSea(app, own);
    const bool atlantica = !added && app->getMemory<x86::reg32>(kTrack) == kAtlantica;
    if (!added && !atlantica && pass.eye[1] < kTunnel)
        return;
    for (int k = 0; k < 4; ++k)
        pass.proj[k] = app->getMemory<float>(kProjection + x86::reg32(k) * 4);
    pass.height = added ? own
                : atlantica ? waterline(kAtlanticaShores, pass.eye[0], pass.eye[2])
                : waterline(kAquaticaShores, pass.eye[0], pass.eye[2]);
    pass.height = std::min(pass.height, pass.eye[1] - kLeastOver);
    const SeaLight light = seaLight(app);
    auto copy = [](const float (&from)[3], float (&to)[3]) { std::copy(from, from + 3, to); };
    copy(light.lightDir, pass.lightDir);
    copy(light.sun, pass.sunColor);
    copy(light.deep, pass.deep);
    copy(light.shallow, pass.shallow);
    copy(light.foam, pass.foam);
    copy(light.zenith, pass.zenith);
    copy(light.horizonSun, pass.horizonSun);
    copy(light.horizonSide, pass.horizonSide);
    copy(light.horizonOpp, pass.horizonOpp);
    if (!added)
        addFeet(kSharedFeet, pass);
    else
        pass.footCount = -1;    // no backdrop on its horizon: the sea's haze goes on up into the sky
    if (atlantica)
        addFeet(kAtlanticaFeet, pass);
    win32::glide2x::drawSea(pass);
}

}  // namespace nfs3hp
