#include "native_time_of_day.h"
#include "native_frontend.h"
#include "native_settings.h"
#include "native_track_imports.h"
#include "native_water.h"
#include <lib/winapp.h>
#include <winapi/glide2x.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

/* Port: 24-hour Time of Day system replacing Location's binary Night Driving
 * (ON/OFF) toggle with an hourly selector ("00:00" .. "23:00").
 *
 * Controls:
 *  - Named menu list "night" (0x556460) patched to 24 entries ("00:00".."23:00")
 *  - [0x6fd4c8] synced to isNightHour(hour) (19:00..05:00) so headlights, lit
 *    windows, street lamps, night HUD, wet streaks and night rain lightning all
 *    follow automatically
 *  - Sky zenith/horizon/earth/fog palettes & ambient light percentages at track
 *    load (sub_478340), respecting overcast/rainy weather ([0x6fd4cc] != 0)
 *  - Sun/Moon world position, radius, color, glare intensity & tint
 *  - Cloud dome vertex tinting (preserving starfields at clear night)
 *  - High-resolution 512x512 procedural RGBA8 sun & moon textures replacing the
 *    pixelated 64x64 sky.fsh assets. */

namespace nfs3hp
{
namespace
{

constexpr float kPi = 3.14159265358979323846f;
constexpr float kDegToRad = kPi / 180.0f;

// Guest memory addresses used by NFS3.
constexpr x86::reg32 kRaceType = 0x6fd3b8;        // 0 single race, 1/2 series
constexpr x86::reg32 kNight = 0x6fd4c8;           // nonzero at night
constexpr x86::reg32 kWeather = 0x6fd4cc;         // nonzero in rain/snow

// Sky/HRZ globals populated by sub_478340.
constexpr x86::reg32 kAmbientR = 0x55d148;
constexpr x86::reg32 kAmbientG = 0x55d14c;
constexpr x86::reg32 kAmbientB = 0x55d150;
constexpr x86::reg32 kBlackHorizon = 0x55d158;
constexpr x86::reg32 kSkyZenithColor = 0x55d178;  // BGRA
constexpr x86::reg32 kSkyHorizonRing = 0x55d17c;  // 17 x BGRA
constexpr x86::reg32 kEarthTopColor = 0x55d1c0;   // BGRA
constexpr x86::reg32 kEarthBaseColor = 0x55d1c4;  // BGRA
constexpr x86::reg32 kHorizonRotTurn = 0x55d1cc;  // float turns [0, 1)
constexpr x86::reg32 kCloudVisualHeight = 0x55d208;
constexpr x86::reg32 kFogB = 0x55d26c;
constexpr x86::reg32 kFogG = 0x55d26d;
constexpr x86::reg32 kFogR = 0x55d26e;
constexpr x86::reg32 kFogRegionCount = 0x55d274;
constexpr x86::reg32 kFogRegionsPtr = 0x55d278;   // stride 0x24
constexpr x86::reg32 kSunEnabled = 0x55d27c;
constexpr x86::reg32 kSunPosX = 0x55d280;
constexpr x86::reg32 kSunPosY = 0x55d284;
constexpr x86::reg32 kSunPosZ = 0x55d288;
constexpr x86::reg32 kSunRadius = 0x55d298;
constexpr x86::reg32 kSunBillboard = 0x55d29c;    // 1 = camera-facing
constexpr x86::reg32 kSunAdditive = 0x55d2a0;     // 1 = additive, 0 = alpha blend
constexpr x86::reg32 kSunInFront = 0x55d2a4;      // 0 = behind clouds, 1 = in front
constexpr x86::reg32 kFlatSkyColor = 0x6ff9f8;    // BGRA
constexpr x86::reg32 kSunTexRecord = 0x6ff9cc;    // +4 = THRASH texture record
constexpr x86::reg32 kCloudDomeVerts = 0x6fdc50;  // 13 x 13 vertices, stride 0x20, BGRA at +0x10
constexpr int kCloudDomeVertCount = 169;
constexpr x86::reg32 kLightDirX = 0x55e6a0;
constexpr x86::reg32 kLightDirY = 0x55e6a4;
constexpr x86::reg32 kLightDirZ = 0x55e6a8;

// Named list table entry 6 ("night") and Watcom malloc.
constexpr x86::reg32 kNightListEntry = 0x556460;
constexpr x86::reg32 kMalloc = 0x4f7900;

struct RGB
{
    std::uint8_t r, g, b;
};

struct TimeOfDaySpec
{
    // Celestial body (sun during 05..18, moon during 20..04, none during 19)
    bool hasCelestial;
    bool isSun;
    float azimuthDeg;   // 90 = East, 180 = South/noon, 270 = West
    float elevationDeg; // degrees above horizon
    float radius;       // world billboard radius at distance 3000
    x86::reg32 quadColor; // 0xAARRGGBB

    // Glare (clear daytime only)
    float glareIntensity;
    float glareTint[3];

    // Clear sky palette
    RGB zenith;
    RGB horizonSun;
    RGB horizonSide;
    RGB horizonOpp;
    RGB earthTop;
    RGB earthBase;
    RGB fog;
    float cloudTint[3];
    int ambR, ambG, ambB;

    // Rain/overcast sky palette
    RGB wetZenith;
    RGB wetHorizonSun;
    RGB wetHorizonOpp;
    RGB wetFog;
    float wetCloudTint[3];
    int wetAmbR, wetAmbG, wetAmbB;

    // Post-processing parameters
    float gradeR, gradeG, gradeB, gradeSat, gradeContrast;
    float shadowScale;
    float nightLiftScale;
};

// 24 distinct, physically cohesive hours from 00:00 through 23:00.
constexpr TimeOfDaySpec kSpecs[kTimeOfDayHours] = {
    // 00:00 - Midnight
    { true, false, 180.0f, 58.0f, 250.0f, 0xffe6eeffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 6, 8, 18 }, { 20, 24, 38 }, { 16, 20, 34 }, { 14, 18, 30 }, { 4, 5, 10 }, { 2, 3, 6 }, { 10, 12, 22 },
      { 0.24f, 0.28f, 0.42f }, 6, 10, 15,
      { 6, 8, 14 }, { 18, 20, 26 }, { 16, 18, 24 }, { 12, 14, 20 },
      { 0.16f, 0.18f, 0.24f }, 5, 8, 13,
      0.94f, 0.97f, 1.08f, 0.86f, 1.02f, 0.35f, 1.00f },

    // 01:00 - Deep Night
    { true, false, 199.0f, 53.0f, 250.0f, 0xffe4ecffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 6, 8, 18 }, { 19, 23, 36 }, { 16, 19, 32 }, { 13, 17, 29 }, { 4, 5, 10 }, { 2, 3, 6 }, { 10, 12, 21 },
      { 0.23f, 0.27f, 0.41f }, 6, 10, 15,
      { 6, 8, 14 }, { 18, 20, 25 }, { 16, 18, 23 }, { 12, 14, 19 },
      { 0.16f, 0.18f, 0.24f }, 5, 8, 13,
      0.94f, 0.97f, 1.08f, 0.86f, 1.02f, 0.35f, 1.00f },

    // 02:00 - Deep Night
    { true, false, 218.0f, 44.0f, 250.0f, 0xffe4ecffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 7, 9, 20 }, { 20, 24, 38 }, { 17, 21, 34 }, { 14, 18, 31 }, { 5, 6, 11 }, { 2, 3, 7 }, { 11, 13, 22 },
      { 0.25f, 0.29f, 0.43f }, 6, 10, 15,
      { 7, 9, 15 }, { 19, 21, 27 }, { 17, 19, 25 }, { 13, 15, 21 },
      { 0.17f, 0.19f, 0.25f }, 5, 8, 13,
      0.94f, 0.97f, 1.07f, 0.86f, 1.02f, 0.35f, 1.00f },

    // 03:00 - Late Night
    { true, false, 236.0f, 30.0f, 250.0f, 0xffe2eaffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 8, 11, 22 }, { 22, 26, 42 }, { 18, 22, 37 }, { 15, 19, 32 }, { 5, 7, 12 }, { 3, 4, 8 }, { 13, 16, 26 },
      { 0.27f, 0.31f, 0.45f }, 7, 11, 17,
      { 8, 10, 17 }, { 20, 22, 29 }, { 18, 20, 27 }, { 14, 16, 23 },
      { 0.18f, 0.20f, 0.26f }, 6, 9, 14,
      0.95f, 0.98f, 1.07f, 0.87f, 1.02f, 0.35f, 1.00f },

    // 04:00 - Pre-dawn Dark
    { true, false, 255.0f, 14.0f, 250.0f, 0xdce6f8ffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 10, 14, 28 }, { 34, 34, 52 }, { 26, 32, 48 }, { 20, 24, 40 }, { 7, 9, 16 }, { 4, 6, 10 }, { 18, 22, 35 },
      { 0.30f, 0.33f, 0.48f }, 9, 13, 20,
      { 10, 12, 20 }, { 26, 28, 36 }, { 22, 24, 32 }, { 18, 20, 28 },
      { 0.20f, 0.22f, 0.28f }, 7, 10, 15,
      0.95f, 0.98f, 1.06f, 0.88f, 1.01f, 0.38f, 0.90f },

    // 05:00 - Blue Hour (sun barely peeking on eastern horizon, lights still ON, crisp blue dawn light)
    { true, true, 82.0f, 1.8f, 340.0f, 0xc8ffdcbcu,
      0.22f, { 0.82f, 0.86f, 1.00f },
      { 14, 28, 66 }, { 122, 132, 164 }, { 44, 72, 122 }, { 20, 38, 78 }, { 14, 20, 34 }, { 8, 12, 22 }, { 42, 54, 74 },
      { 0.42f, 0.56f, 0.80f }, 26, 36, 52,
      { 18, 26, 44 }, { 48, 58, 76 }, { 32, 42, 60 }, { 34, 42, 54 },
      { 0.28f, 0.35f, 0.48f }, 18, 24, 34,
      0.88f, 0.96f, 1.13f, 0.92f, 1.02f, 0.48f, 0.35f },

    // 06:00 - Cool Dawn / Early Sunrise (between 05:00 blue hour and 07:00 early morning)
    { true, true, 90.0f, 6.0f, 360.0f, 0xffffdfb8u,
      0.95f, { 1.00f, 0.84f, 0.66f },
      { 36, 72, 138 }, { 222, 192, 162 }, { 122, 152, 190 }, { 64, 96, 152 }, { 44, 50, 56 }, { 60, 62, 68 }, { 126, 136, 152 },
      { 0.84f, 0.86f, 0.94f }, 66, 74, 88,
      { 52, 62, 82 }, { 100, 108, 120 }, { 82, 92, 108 }, { 88, 94, 104 },
      { 0.46f, 0.50f, 0.58f }, 46, 52, 62,
      0.96f, 0.99f, 1.06f, 0.98f, 1.01f, 0.78f, 0.0f },

    // 07:00 - Early Morning
    { true, true, 102.0f, 16.0f, 320.0f, 0xffffd898u,
      1.15f, { 1.00f, 0.76f, 0.46f },
      { 74, 130, 205 }, { 246, 208, 148 }, { 196, 198, 194 }, { 132, 174, 212 }, { 92, 78, 36 }, { 150, 122, 82 }, { 184, 172, 152 },
      { 1.00f, 0.92f, 0.82f }, 92, 82, 70,
      { 88, 96, 108 }, { 138, 140, 146 }, { 126, 130, 138 }, { 132, 135, 142 },
      { 0.64f, 0.66f, 0.70f }, 66, 68, 74,
      1.04f, 1.00f, 0.95f, 1.04f, 1.01f, 0.92f, 0.0f },

    // 08:00 - Morning
    { true, true, 115.0f, 28.0f, 300.0f, 0xfffef0d0u,
      1.00f, { 1.00f, 0.86f, 0.64f },
      { 90, 156, 228 }, { 236, 224, 192 }, { 182, 206, 220 }, { 142, 186, 222 }, { 106, 96, 24 }, { 178, 148, 100 }, { 176, 178, 180 },
      { 1.00f, 0.98f, 0.94f }, 96, 94, 90,
      { 98, 108, 120 }, { 148, 152, 158 }, { 138, 142, 150 }, { 146, 148, 151 },
      { 0.70f, 0.73f, 0.77f }, 72, 75, 80,
      1.02f, 1.00f, 0.98f, 1.02f, 1.00f, 0.96f, 0.0f },

    // 09:00 - Mid Morning
    { true, true, 130.0f, 41.0f, 285.0f, 0xfffff5e0u,
      0.95f, { 1.00f, 0.91f, 0.74f },
      { 98, 166, 236 }, { 228, 228, 212 }, { 184, 210, 230 }, { 154, 196, 228 }, { 112, 104, 22 }, { 190, 158, 106 }, { 172, 176, 182 },
      { 1.00f, 1.00f, 0.98f }, 98, 98, 96,
      { 106, 116, 128 }, { 156, 160, 166 }, { 146, 150, 158 }, { 152, 155, 158 },
      { 0.74f, 0.77f, 0.81f }, 75, 78, 84,
      1.01f, 1.00f, 0.99f, 1.00f, 1.00f, 0.98f, 0.0f },

    // 10:00 - Late Morning
    { true, true, 146.0f, 54.0f, 270.0f, 0xfffff8e8u,
      0.92f, { 1.00f, 0.94f, 0.82f },
      { 100, 170, 240 }, { 220, 228, 228 }, { 186, 214, 234 }, { 166, 202, 232 }, { 115, 106, 20 }, { 198, 162, 108 }, { 172, 177, 184 },
      { 1.00f, 1.00f, 1.00f }, 100, 100, 99,
      { 112, 122, 134 }, { 160, 164, 170 }, { 152, 156, 164 }, { 155, 158, 161 },
      { 0.76f, 0.79f, 0.83f }, 76, 78, 84,
      1.00f, 1.00f, 1.00f, 1.00f, 1.00f, 1.00f, 0.0f },

    // 11:00 - Almost Noon
    { true, true, 162.0f, 65.0f, 270.0f, 0xfffff8e8u,
      0.90f, { 1.00f, 0.95f, 0.84f },
      { 98, 170, 242 }, { 214, 226, 236 }, { 188, 214, 236 }, { 172, 206, 234 }, { 117, 108, 18 }, { 204, 164, 108 }, { 173, 179, 186 },
      { 1.00f, 1.00f, 1.00f }, 100, 100, 100,
      { 116, 126, 138 }, { 164, 168, 174 }, { 156, 160, 166 }, { 156, 159, 163 },
      { 0.78f, 0.81f, 0.85f }, 76, 78, 84,
      1.00f, 1.00f, 1.00f, 1.00f, 1.00f, 1.00f, 0.0f },

    // 12:00 - High Noon
    { true, true, 180.0f, 72.0f, 270.0f, 0xfffff8e8u,
      0.90f, { 1.00f, 0.96f, 0.86f },
      { 96, 168, 242 }, { 208, 224, 240 }, { 190, 216, 236 }, { 178, 208, 234 }, { 118, 108, 18 }, { 208, 166, 108 }, { 174, 180, 187 },
      { 1.00f, 1.00f, 1.00f }, 100, 100, 100,
      { 116, 126, 138 }, { 164, 168, 174 }, { 156, 160, 166 }, { 156, 159, 163 },
      { 0.78f, 0.81f, 0.85f }, 76, 78, 84,
      1.00f, 1.00f, 1.00f, 1.00f, 1.00f, 1.00f, 0.0f },

    // 13:00 - Early Afternoon
    { true, true, 198.0f, 66.0f, 270.0f, 0xfffff8e8u,
      0.90f, { 1.00f, 0.95f, 0.84f },
      { 102, 170, 240 }, { 214, 224, 230 }, { 188, 214, 232 }, { 168, 202, 230 }, { 117, 107, 17 }, { 206, 162, 104 }, { 170, 175, 181 },
      { 1.00f, 1.00f, 1.00f }, 100, 100, 100,
      { 114, 124, 136 }, { 162, 166, 172 }, { 154, 158, 164 }, { 155, 158, 161 },
      { 0.77f, 0.80f, 0.84f }, 76, 78, 84,
      1.00f, 1.00f, 1.00f, 1.00f, 1.00f, 1.00f, 0.0f },

    // 14:00 - Classic NFS3 Afternoon
    { true, true, 214.0f, 54.0f, 270.0f, 0xfffff4dfu,
      0.96f, { 1.00f, 0.92f, 0.76f },
      { 110, 174, 238 }, { 224, 216, 174 }, { 180, 202, 216 }, { 138, 182, 216 }, { 117, 106, 15 }, { 207, 153, 98 }, { 160, 162, 164 },
      { 1.00f, 0.99f, 0.95f }, 100, 100, 98,
      { 110, 120, 132 }, { 158, 162, 168 }, { 150, 154, 160 }, { 153, 156, 159 },
      { 0.75f, 0.78f, 0.82f }, 75, 77, 83,
      1.01f, 1.00f, 0.99f, 1.01f, 1.00f, 1.00f, 0.0f },

    // 15:00 - Warm Afternoon
    { true, true, 230.0f, 41.0f, 285.0f, 0xffffead0u,
      1.04f, { 1.00f, 0.87f, 0.65f },
      { 106, 166, 232 }, { 232, 210, 156 }, { 178, 196, 212 }, { 132, 174, 210 }, { 110, 98, 16 }, { 198, 146, 90 }, { 158, 160, 162 },
      { 1.00f, 0.96f, 0.88f }, 99, 96, 92,
      { 104, 114, 126 }, { 154, 156, 162 }, { 144, 148, 156 }, { 149, 151, 155 },
      { 0.72f, 0.75f, 0.79f }, 74, 76, 82,
      1.02f, 1.00f, 0.97f, 1.02f, 1.01f, 0.98f, 0.0f },

    // 16:00 - Late Afternoon
    { true, true, 245.0f, 28.0f, 300.0f, 0xffffd8a2u,
      1.14f, { 1.00f, 0.80f, 0.50f },
      { 94, 146, 214 }, { 242, 196, 126 }, { 178, 176, 186 }, { 116, 156, 198 }, { 96, 82, 22 }, { 176, 128, 76 }, { 172, 154, 134 },
      { 1.00f, 0.90f, 0.74f }, 96, 88, 78,
      { 92, 100, 112 }, { 142, 142, 148 }, { 132, 134, 142 }, { 136, 138, 144 },
      { 0.66f, 0.68f, 0.72f }, 68, 70, 76,
      1.04f, 1.00f, 0.94f, 1.04f, 1.02f, 0.94f, 0.0f },

    // 17:00 - Golden Hour
    { true, true, 258.0f, 16.0f, 330.0f, 0xffffb86cu,
      1.30f, { 1.00f, 0.70f, 0.36f },
      { 66, 108, 176 }, { 255, 166, 78 }, { 196, 142, 126 }, { 104, 130, 176 }, { 78, 58, 26 }, { 132, 86, 50 }, { 182, 132, 98 },
      { 1.00f, 0.78f, 0.54f }, 94, 80, 64,
      { 78, 84, 96 }, { 126, 122, 126 }, { 112, 114, 122 }, { 118, 118, 124 },
      { 0.58f, 0.59f, 0.63f }, 60, 60, 66,
      1.06f, 0.99f, 0.90f, 1.08f, 1.04f, 0.88f, 0.0f },

    // 18:00 - Sunset
    { true, true, 270.0f, 7.0f, 380.0f, 0xffff9a50u,
      1.45f, { 1.00f, 0.48f, 0.22f },
      { 44, 56, 114 }, { 255, 118, 56 }, { 192, 106, 98 }, { 68, 76, 124 }, { 48, 30, 22 }, { 82, 46, 34 }, { 156, 92, 72 },
      { 1.00f, 0.56f, 0.40f }, 82, 60, 48,
      { 62, 64, 78 }, { 112, 100, 102 }, { 92, 92, 102 }, { 96, 94, 100 },
      { 0.50f, 0.48f, 0.52f }, 52, 50, 56,
      1.10f, 0.96f, 0.86f, 1.12f, 1.05f, 0.82f, 0.0f },

    // 19:00 - Dusk Twilight (no sun/moon disc; western afterglow, headlights ON)
    { false, true, 280.0f, -4.0f, 0.0f, 0xffffffffu,
      0.0f, { 1.0f, 0.50f, 0.30f },
      { 22, 24, 58 }, { 138, 68, 56 }, { 68, 48, 72 }, { 30, 34, 62 }, { 18, 14, 22 }, { 12, 10, 16 }, { 58, 42, 52 },
      { 0.62f, 0.42f, 0.48f }, 32, 27, 38,
      { 24, 26, 38 }, { 48, 44, 54 }, { 38, 40, 50 }, { 36, 38, 46 },
      { 0.30f, 0.31f, 0.36f }, 18, 20, 26,
      1.02f, 0.95f, 1.05f, 0.94f, 1.02f, 0.45f, 0.35f },

    // 20:00 - Late Dusk / Early Night (moon rises)
    { true, false, 105.0f, 14.0f, 250.0f, 0xdce6f8ffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 12, 16, 34 }, { 44, 38, 56 }, { 30, 32, 48 }, { 24, 28, 44 }, { 9, 9, 18 }, { 5, 6, 12 }, { 24, 24, 38 },
      { 0.34f, 0.34f, 0.48f }, 15, 18, 27,
      { 12, 14, 22 }, { 26, 28, 36 }, { 22, 24, 32 }, { 18, 20, 28 },
      { 0.22f, 0.24f, 0.30f }, 10, 12, 18,
      0.96f, 0.97f, 1.06f, 0.89f, 1.02f, 0.40f, 0.55f },

    // 21:00 - Night
    { true, false, 123.0f, 28.0f, 250.0f, 0xffe2eaffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 9, 12, 26 }, { 26, 28, 44 }, { 22, 25, 40 }, { 18, 22, 36 }, { 6, 7, 13 }, { 3, 4, 8 }, { 15, 18, 29 },
      { 0.28f, 0.32f, 0.46f }, 9, 13, 20,
      { 9, 11, 18 }, { 22, 24, 31 }, { 19, 21, 28 }, { 15, 17, 24 },
      { 0.19f, 0.21f, 0.27f }, 7, 10, 15,
      0.95f, 0.98f, 1.06f, 0.87f, 1.02f, 0.36f, 1.00f },

    // 22:00 - Night
    { true, false, 142.0f, 42.0f, 250.0f, 0xffe4ecffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 7, 10, 22 }, { 22, 26, 40 }, { 18, 22, 36 }, { 15, 19, 32 }, { 5, 6, 11 }, { 2, 3, 7 }, { 12, 15, 25 },
      { 0.26f, 0.30f, 0.44f }, 6, 10, 15,
      { 7, 9, 16 }, { 20, 22, 28 }, { 17, 19, 25 }, { 13, 15, 21 },
      { 0.17f, 0.19f, 0.25f }, 6, 9, 14,
      0.94f, 0.97f, 1.07f, 0.86f, 1.02f, 0.35f, 1.00f },

    // 23:00 - Late Night
    { true, false, 161.0f, 52.0f, 250.0f, 0xffe6eeffu,
      0.0f, { 1.0f, 0.9f, 0.8f },
      { 6, 9, 19 }, { 20, 24, 38 }, { 17, 21, 34 }, { 14, 18, 30 }, { 4, 5, 10 }, { 2, 3, 6 }, { 11, 13, 22 },
      { 0.24f, 0.28f, 0.42f }, 6, 10, 15,
      { 6, 8, 14 }, { 18, 20, 26 }, { 16, 18, 24 }, { 12, 14, 20 },
      { 0.16f, 0.18f, 0.24f }, 5, 8, 13,
      0.94f, 0.97f, 1.08f, 0.86f, 1.02f, 0.35f, 1.00f },
};

int clampHour(int hour)
{
    if (hour < 0 || hour >= kTimeOfDayHours)
        return kDefaultTimeOfDayHour;
    return hour;
}

int parseHourString(const std::string& raw)
{
    if (raw.empty())
        return kDefaultTimeOfDayHour;
    const size_t colon = raw.find(':');
    const int parsed = colon != std::string::npos ? std::atoi(raw.substr(0, colon).c_str()) : std::atoi(raw.c_str());
    return (parsed >= 0 && parsed < kTimeOfDayHours) ? parsed : kDefaultTimeOfDayHour;
}

bool s_loaded = false;
int s_hour = kDefaultTimeOfDayHour;
x86::reg32 s_choice = 0;
x86::reg32 s_hourStrings[kTimeOfDayHours] = {};
int s_appliedChoice = -1;

void ensureLoaded()
{
    if (s_loaded)
        return;
    s_loaded = true;
    const std::string value = settingsGet("NFS_TIME_OF_DAY", std::to_string(kDefaultTimeOfDayHour));
    s_hour = parseHourString(value);
}

std::uint32_t packBGRA(RGB c)
{
    return 0xff000000u | (std::uint32_t(c.r) << 16) | (std::uint32_t(c.g) << 8) | std::uint32_t(c.b);
}

float smoothStep(float edge0, float edge1, float x)
{
    const float t = std::clamp((x - edge0) / (edge1 - edge0), 0.0f, 1.0f);
    return t * t * (3.0f - 2.0f * t);
}

RGB lerpRGB(RGB a, RGB b, float t)
{
    t = std::clamp(t, 0.0f, 1.0f);
    return RGB{
        std::uint8_t(std::lround(float(a.r) + (float(b.r) - float(a.r)) * t)),
        std::uint8_t(std::lround(float(a.g) + (float(b.g) - float(a.g)) * t)),
        std::uint8_t(std::lround(float(a.b) + (float(b.b) - float(a.b)) * t)),
    };
}

void celestialUnitDir(const TimeOfDaySpec& spec, float dir[3])
{
    const float az = spec.azimuthDeg * kDegToRad;
    const float el = spec.elevationDeg * kDegToRad;
    const float cosEl = std::cos(el);
    dir[0] = std::sin(az) * cosEl;
    dir[1] = std::sin(el);
    dir[2] = std::cos(az) * cosEl;
}

float hash2(int x, int y)
{
    std::uint32_t h = std::uint32_t(x) * 374761393u + std::uint32_t(y) * 668265263u;
    h = (h ^ (h >> 13)) * 1274126177u;
    h ^= h >> 16;
    return float(h & 0xffffu) / 65535.0f;
}

float valueNoise(float x, float y)
{
    const int ix = int(std::floor(x));
    const int iy = int(std::floor(y));
    const float fx = x - float(ix);
    const float fy = y - float(iy);
    const float sx = fx * fx * (3.0f - 2.0f * fx);
    const float sy = fy * fy * (3.0f - 2.0f * fy);
    const float a = hash2(ix, iy);
    const float b = hash2(ix + 1, iy);
    const float c = hash2(ix, iy + 1);
    const float d = hash2(ix + 1, iy + 1);
    const float ab = a + (b - a) * sx;
    const float cd = c + (d - c) * sx;
    return ab + (cd - ab) * sy;
}

float fbmNoise(float x, float y)
{
    float sum = 0.0f;
    float amp = 0.5f;
    float freq = 1.0f;
    for (int i = 0; i < 4; ++i)
    {
        sum += amp * valueNoise(x * freq, y * freq);
        freq *= 2.07f;
        amp *= 0.5f;
    }
    return sum;
}

constexpr int kCelestialTexSize = 512;

/* High-resolution 512x512 RGBA8 solar disc + corona + smooth aureole.
 * Kept neutral white-warm so vertex colors tint it by time of day. */
const std::vector<x86::reg8>& highResSunRGBA()
{
    static const std::vector<x86::reg8> s_tex = [] {
        std::vector<x86::reg8> rgba(std::size_t(kCelestialTexSize) * kCelestialTexSize * 4);
        const float discR = 0.165f;
        for (int y = 0; y < kCelestialTexSize; ++y)
        {
            const float py = (float(y) + 0.5f) / float(kCelestialTexSize) * 2.0f - 1.0f;
            for (int x = 0; x < kCelestialTexSize; ++x)
            {
                const float px = (float(x) + 0.5f) / float(kCelestialTexSize) * 2.0f - 1.0f;
                const float r = std::sqrt(px * px + py * py);
                const float edge = 1.0f - smoothStep(discR - 0.008f, discR + 0.012f, r);
                float core = 0.0f;
                if (r < discR + 0.012f)
                {
                    const float normR = std::min(1.0f, r / discR);
                    const float mu = std::sqrt(std::max(0.0f, 1.0f - normR * normR));
                    const float limb = 0.82f + 0.18f * std::pow(mu, 0.35f);
                    core = edge * limb;
                }
                const float innerCorona = std::exp(-(r * r) / 0.022f) * 0.82f;
                const float midHalo = std::exp(-r / 0.17f) * 0.42f;
                const float outerAureole = std::exp(-r / 0.32f) * 0.15f;
                const float window = 1.0f - smoothStep(0.50f, 0.96f, r);
                const float dither = (hash2(x, y) - 0.5f) * (0.8f / 255.0f);

                const float alpha = std::clamp((core + innerCorona + midHalo + outerAureole) * window + dither, 0.0f, 1.0f);
                // White-hot core transitioning gently to slightly warmer corona
                const float glowMix = std::clamp(edge, 0.0f, 1.0f);
                const float rr = std::clamp(1.0f + dither, 0.0f, 1.0f);
                const float gg = std::clamp(0.90f + 0.10f * glowMix + dither, 0.0f, 1.0f);
                const float bb = std::clamp(0.76f + 0.24f * glowMix + dither, 0.0f, 1.0f);

                const std::size_t idx = (std::size_t(y) * kCelestialTexSize + x) * 4;
                rgba[idx + 0] = x86::reg8(std::lround(rr * 255.0f));
                rgba[idx + 1] = x86::reg8(std::lround(gg * 255.0f));
                rgba[idx + 2] = x86::reg8(std::lround(bb * 255.0f));
                rgba[idx + 3] = x86::reg8(std::lround(alpha * 255.0f));
            }
        }
        return rgba;
    }();
    return s_tex;
}

/* High-resolution 512x512 RGBA8 moon disc with subtle lunar maria and soft glow. */
const std::vector<x86::reg8>& highResMoonRGBA()
{
    static const std::vector<x86::reg8> s_tex = [] {
        std::vector<x86::reg8> rgba(std::size_t(kCelestialTexSize) * kCelestialTexSize * 4);
        const float discR = 0.23f;
        for (int y = 0; y < kCelestialTexSize; ++y)
        {
            const float py = (float(y) + 0.5f) / float(kCelestialTexSize) * 2.0f - 1.0f;
            for (int x = 0; x < kCelestialTexSize; ++x)
            {
                const float px = (float(x) + 0.5f) / float(kCelestialTexSize) * 2.0f - 1.0f;
                const float r = std::sqrt(px * px + py * py);
                const float discMask = 1.0f - smoothStep(discR - 0.008f, discR + 0.008f, r);
                const float halo = std::exp(-std::max(0.0f, r - discR) / 0.16f) * 0.20f
                                   * (1.0f - smoothStep(0.45f, 0.94f, r));
                const float dither = (hash2(x + 17, y + 31) - 0.5f) * (0.8f / 255.0f);

                float rr = 0.80f, gg = 0.86f, bb = 1.00f;
                float alpha = halo;
                if (discMask > 0.001f)
                {
                    const float nx = px / discR;
                    const float ny = py / discR;
                    const float nz = std::sqrt(std::max(0.0f, 1.0f - std::min(1.0f, nx * nx + ny * ny)));
                    // Subtle lunar maria and craters via layered noise
                    const float n1 = fbmNoise(nx * 2.1f + 4.3f, ny * 2.1f + 7.1f);
                    const float n2 = fbmNoise(nx * 5.2f - 2.7f, ny * 5.2f + 1.9f);
                    const float maria = smoothStep(0.42f, 0.62f, n1) * 0.22f;
                    const float detail = (n2 - 0.5f) * 0.10f;
                    // Gentle spherical shading biased slightly upper-left
                    const float shade = 0.64f + 0.36f * std::clamp(nz * 0.92f - nx * 0.12f - ny * 0.12f, 0.0f, 1.0f);
                    const float lum = std::clamp((0.96f - maria + detail) * shade, 0.42f, 1.0f);
                    const float mr = std::clamp(lum * 0.97f, 0.0f, 1.0f);
                    const float mg = std::clamp(lum * 0.98f, 0.0f, 1.0f);
                    const float mb = std::clamp(lum * 1.02f, 0.0f, 1.0f);
                    rr = rr * (1.0f - discMask) + mr * discMask;
                    gg = gg * (1.0f - discMask) + mg * discMask;
                    bb = bb * (1.0f - discMask) + mb * discMask;
                    alpha = std::max(halo, discMask);
                }

                const std::size_t idx = (std::size_t(y) * kCelestialTexSize + x) * 4;
                rgba[idx + 0] = x86::reg8(std::lround(std::clamp(rr + dither, 0.0f, 1.0f) * 255.0f));
                rgba[idx + 1] = x86::reg8(std::lround(std::clamp(gg + dither, 0.0f, 1.0f) * 255.0f));
                rgba[idx + 2] = x86::reg8(std::lround(std::clamp(bb + dither, 0.0f, 1.0f) * 255.0f));
                rgba[idx + 3] = x86::reg8(std::lround(std::clamp(alpha + dither, 0.0f, 1.0f) * 255.0f));
            }
        }
        return rgba;
    }();
    return s_tex;
}

bool isWeatherOn(win32::WinApplication* app)
{
    return app && app->getMemory<x86::reg32>(kWeather) != 0;
}

void writeLightDir(win32::WinApplication* app, const TimeOfDaySpec& spec)
{
    float dir[3];
    if (spec.isSun && spec.elevationDeg > 2.0f)
        celestialUnitDir(spec, dir);
    else if (spec.hasCelestial && !spec.isSun)
        celestialUnitDir(spec, dir);
    else
    {
        // Twilight: gentle low grazing direction from glow side
        const float az = spec.azimuthDeg * kDegToRad;
        const float el = 12.0f * kDegToRad;
        dir[0] = std::sin(az) * std::cos(el);
        dir[1] = std::sin(el);
        dir[2] = std::cos(az) * std::cos(el);
    }
    app->getMemory<float>(kLightDirX) = dir[0];
    app->getMemory<float>(kLightDirY) = dir[1];
    app->getMemory<float>(kLightDirZ) = dir[2];
}

}  // namespace

int timeOfDayHour()
{
    ensureLoaded();
    return s_hour;
}

void setTimeOfDayHour(int hour, bool save)
{
    ensureLoaded();
    s_hour = clampHour(hour);
    if (save)
    {
        settingsSet("NFS_TIME_OF_DAY", std::to_string(s_hour));
        settingsSave();
    }
}

bool isNightHour(int hour)
{
    const int h = clampHour(hour);
    return h >= 19 || h <= 5;
}

int activeRaceHour(win32::WinApplication* app)
{
    ensureLoaded();
    if (!app)
        return s_hour;
    const x86::reg32 raceType = app->getMemory<x86::reg32>(kRaceType);
    if (raceType == 1 || raceType == 2)
    {
        const bool gameNight = app->getMemory<x86::reg32>(kNight) != 0;
        if (gameNight != isNightHour(s_hour))
            return gameNight ? 23 : 14;
    }
    return s_hour;
}

x86::reg32 timeOfDayText(x86::reg32 id)
{
    if (id < kTimeOfDayTextFirst || id >= kTimeOfDayTextFirst + kTimeOfDayHours)
        return 0;
    return s_hourStrings[id - kTimeOfDayTextFirst];
}

namespace fe
{

bool installTimeOfDayList(Guest& guest)
{
    ensureLoaded();
    if (s_choice != 0)
        return true;
    const x86::reg32 namePtr = guest.dword(kNightListEntry);
    const x86::reg32 valPtr = guest.dword(kNightListEntry + 16);
    if (!guest.holds(namePtr, "night") || valPtr != kNight)
        return false;

    // 4-byte choice dword + 25 int16 text ids (24 + null terminator) + 24 * "HH:00\0"
    const x86::reg32 size = 4 + 2 * (kTimeOfDayHours + 1) + kTimeOfDayHours * 6;
    const x86::reg32 block = guest.call(kMalloc, fe::args({ (size + 3) & ~3u }));
    if (block == 0)
        return false;

    x86::reg32 at = block;
    const x86::reg32 choice = at;
    guest.setDword(choice, x86::reg32(s_hour));
    at += 4;

    const x86::reg32 lines = at;
    for (int h = 0; h < kTimeOfDayHours; ++h)
        guest.setWord(lines + 2 * x86::reg32(h), std::uint16_t(kTimeOfDayTextFirst + h));
    guest.setWord(lines + 2 * x86::reg32(kTimeOfDayHours), 0);
    at += 2 * (kTimeOfDayHours + 1);

    for (int h = 0; h < kTimeOfDayHours; ++h)
    {
        char label[6];
        SDL_snprintf(label, sizeof label, "%02d:00", h);
        s_hourStrings[h] = at;
        for (int i = 0; i < 6; ++i)
            guest.setByte(at++, std::uint8_t(label[i]));
    }

    guest.setDword(kNightListEntry + 4, lines);
    guest.setDword(kNightListEntry + 16, choice);
    guest.setDword(kNight, isNightHour(s_hour) ? 1 : 0);
    s_choice = choice;
    s_appliedChoice = s_hour;
    return true;
}

void timeOfDayFrame(Guest& guest, x86::reg32)
{
    if (s_choice == 0)
        return;
    int choice = int(guest.dword(s_choice));
    if (choice < 0 || choice >= kTimeOfDayHours)
    {
        choice = clampHour(s_hour);
        guest.setDword(s_choice, x86::reg32(choice));
    }
    if (choice == s_appliedChoice)
        return;
    const bool first = s_appliedChoice < 0;
    s_appliedChoice = choice;
    s_hour = choice;
    guest.setDword(kNight, isNightHour(choice) ? 1 : 0);
    if (!first)
    {
        settingsSet("NFS_TIME_OF_DAY", std::to_string(choice));
        settingsSave();
        SDL_Log("[TIME] Time of Day -> %02d:00 (%s)", choice, isNightHour(choice) ? "night" : "day");
    }
}

}  // namespace fe

bool timeOfDayEnsureSunLoaded(win32::WinApplication* app)
{
    if (!app)
        return false;
    const int hour = activeRaceHour(app);
    return !isWeatherOn(app) && kSpecs[hour].hasCelestial;
}

x86::reg32 timeOfDaySunQuadColor(win32::WinApplication* app)
{
    if (!app)
        return 0xffffffffu;
    const TimeOfDaySpec& spec = kSpecs[activeRaceHour(app)];
    return spec.quadColor;
}

void applyTimeOfDayOnTrackLoad(win32::WinApplication* app)
{
    if (!app)
        return;
    const int hour = activeRaceHour(app);
    const bool weather = isWeatherOn(app);
    const TimeOfDaySpec& spec = kSpecs[hour];

    const RGB zenith = weather ? spec.wetZenith : spec.zenith;
    const RGB hSun = weather ? spec.wetHorizonSun : spec.horizonSun;
    const RGB hOpp = weather ? spec.wetHorizonOpp : spec.horizonOpp;
    const RGB hSide = weather ? lerpRGB(hSun, hOpp, 0.5f) : spec.horizonSide;
    const RGB fog = weather ? spec.wetFog : spec.fog;

    const std::uint32_t zenithBGRA = packBGRA(zenith);
    app->getMemory<x86::reg32>(kSkyZenithColor) = zenithBGRA;
    if (app->getMemory<x86::reg32>(kBlackHorizon) == 0)
        app->getMemory<x86::reg32>(kFlatSkyColor) = zenithBGRA;

    // Align horizon ring peak glow with the sun/afterglow azimuth (matching sub_479160).
    float sunDir[3];
    const float az = spec.azimuthDeg * kDegToRad;
    sunDir[0] = std::sin(az);
    sunDir[1] = 0.0f;
    sunDir[2] = std::cos(az);
    float sunTurn = std::atan2(sunDir[0], sunDir[2]) / (2.0f * kPi) + 0.5f + app->getMemory<float>(kHorizonRotTurn);
    sunTurn -= std::floor(sunTurn);

    for (int i = 0; i < 16; ++i)
    {
        const float ringTurn = float(i) / 16.0f;
        const float angle = (ringTurn - sunTurn) * 2.0f * kPi;
        const float c = std::cos(angle);
        RGB col;
        if (c >= 0.0f)
            col = lerpRGB(hSide, hSun, std::pow(c, 1.35f));
        else
            col = lerpRGB(hSide, hOpp, std::pow(-c, 1.1f));
        app->getMemory<x86::reg32>(kSkyHorizonRing + x86::reg32(4 * i)) = packBGRA(col);
    }
    app->getMemory<x86::reg32>(kSkyHorizonRing + 64) = app->getMemory<x86::reg32>(kSkyHorizonRing);

    // Earth gradient & base fog.
    RGB earthTop = weather ? lerpRGB(spec.earthTop, fog, 0.55f) : spec.earthTop;
    RGB earthBase = weather ? lerpRGB(spec.earthBase, fog, 0.55f) : spec.earthBase;
    if (seaTrack(app))
    {
        // Atlantica's and Aquatica's earth is the sea: blue, not the ground's olive.
        const SeaLight sea = seaLight(app);
        auto toRGB = [](const float (&c)[3]) {
            auto byte = [](float v) { return std::uint8_t(std::lround(std::clamp(v, 0.0f, 1.0f) * 255.0f)); };
            return RGB{ byte(c[0]), byte(c[1]), byte(c[2]) };
        };
        earthTop = lerpRGB(toRGB(sea.shallow), hSide, 0.35f);
        earthBase = toRGB(sea.deep);
    }
    app->getMemory<x86::reg32>(kEarthTopColor) = packBGRA(earthTop);
    app->getMemory<x86::reg32>(kEarthBaseColor) = packBGRA(earthBase);
    app->getMemory<x86::reg8>(kFogR) = fog.r;
    app->getMemory<x86::reg8>(kFogG) = fog.g;
    app->getMemory<x86::reg8>(kFogB) = fog.b;

    // Blend dynamic fog regions toward the hour's fog color (stride 0x24: +0..2, +4..6, +8..10 BGR).
    const std::int32_t regionCount = app->getMemory<std::int32_t>(kFogRegionCount);
    const x86::reg32 regionsPtr = app->getMemory<x86::reg32>(kFogRegionsPtr);
    if (regionsPtr != 0 && regionCount > 0 && regionCount <= 128)
    {
        for (std::int32_t i = 0; i < regionCount; ++i)
        {
            const x86::reg32 base = regionsPtr + x86::reg32(i) * 0x24u;
            for (const x86::reg32 off : { 0u, 4u, 8u })
            {
                const RGB orig{
                    app->getMemory<x86::reg8>(base + off + 2),
                    app->getMemory<x86::reg8>(base + off + 1),
                    app->getMemory<x86::reg8>(base + off + 0),
                };
                const RGB blended = lerpRGB(orig, fog, 0.96f);
                app->getMemory<x86::reg8>(base + off + 2) = blended.r;
                app->getMemory<x86::reg8>(base + off + 1) = blended.g;
                app->getMemory<x86::reg8>(base + off + 0) = blended.b;
            }
        }
    }

    // World ambient light percentages (read immediately after sub_478340 by sub_419660).
    app->getMemory<x86::reg32>(kAmbientR) = x86::reg32(weather ? spec.wetAmbR : spec.ambR);
    app->getMemory<x86::reg32>(kAmbientG) = x86::reg32(weather ? spec.wetAmbG : spec.ambG);
    app->getMemory<x86::reg32>(kAmbientB) = x86::reg32(weather ? spec.wetAmbB : spec.ambB);

    // World directional light vector for cars & shadows.
    writeLightDir(app, spec);

    // Sun/Moon billboard & high-res texture replacement.
    if (weather || !spec.hasCelestial)
    {
        app->getMemory<x86::reg32>(kSunEnabled) = 0;
    }
    else
    {
        float dir[3];
        celestialUnitDir(spec, dir);
        constexpr float kDist = 3000.0f;
        app->getMemory<x86::reg32>(kSunEnabled) = 1;
        app->getMemory<float>(kSunPosX) = dir[0] * kDist;
        app->getMemory<float>(kSunPosY) = dir[1] * kDist;
        app->getMemory<float>(kSunPosZ) = dir[2] * kDist;
        app->getMemory<float>(kSunRadius) = spec.radius;
        app->getMemory<x86::reg32>(kSunBillboard) = 1;
        app->getMemory<x86::reg32>(kSunAdditive) = spec.isSun ? 1 : 0;
        app->getMemory<x86::reg32>(kSunInFront) = spec.isSun ? 0 : 1;

        const x86::reg32 thrashRec = app->getMemory<x86::reg32>(kSunTexRecord + 4);
        const x86::reg32 tmuAddr = thrashRec ? x86::reg32(app->getMemory<x86::reg32>(thrashRec + 0x14)) : x86::reg32(0);
        if (tmuAddr != 0)
            win32::glide2x::replaceTextureRGBA(tmuAddr, kCelestialTexSize,
                                               spec.isSun ? highResSunRGBA() : highResMoonRGBA());
    }

    SDL_Log("[TIME] Applied %02d:00 (%s): %s, az=%.0f el=%.0f", hour, weather ? "wet" : "dry",
            (weather || !spec.hasCelestial) ? "hidden" : (spec.isSun ? "sun" : "moon"),
            double(spec.azimuthDeg), double(spec.elevationDeg));
}

void tintCloudDomeVertices(win32::WinApplication* app)
{
    if (!app)
        return;
    const int hour = activeRaceHour(app);
    const bool weather = isWeatherOn(app);
    const TimeOfDaySpec& spec = kSpecs[hour];

    // Tracks with visual height 0 at clear night use the cloud dome as a starfield (CLDN).
    const bool starfield = isNightHour(hour) && !weather && app->getMemory<float>(kCloudVisualHeight) == 0.0f;
    float tr, tg, tb;
    if (starfield)
    {
        const float starDim = (hour == 5) ? 0.25f : (hour == 19) ? 0.55f : (hour == 20 || hour == 4) ? 0.80f : 1.0f;
        tr = 0.92f * starDim;
        tg = 0.95f * starDim;
        tb = 1.00f * starDim;
    }
    else
    {
        const float* tint = weather ? spec.wetCloudTint : spec.cloudTint;
        tr = tint[0];
        tg = tint[1];
        tb = tint[2];
    }

    for (int i = 0; i < kCloudDomeVertCount; ++i)
    {
        const x86::reg32 cAddr = kCloudDomeVerts + x86::reg32(i) * 0x20u + 0x10u;
        const std::uint8_t b = app->getMemory<x86::reg8>(cAddr + 0);
        const std::uint8_t g = app->getMemory<x86::reg8>(cAddr + 1);
        const std::uint8_t r = app->getMemory<x86::reg8>(cAddr + 2);
        app->getMemory<x86::reg8>(cAddr + 0) = x86::reg8(std::clamp(int(std::lround(float(b) * tb)), 0, 255));
        app->getMemory<x86::reg8>(cAddr + 1) = x86::reg8(std::clamp(int(std::lround(float(g) * tg)), 0, 255));
        app->getMemory<x86::reg8>(cAddr + 2) = x86::reg8(std::clamp(int(std::lround(float(r) * tr)), 0, 255));
    }
}

void timeOfDayLightDir(win32::WinApplication* app, float dir[3])
{
    if (!app)
    {
        dir[0] = 0.0f;
        dir[1] = 1.0f;
        dir[2] = 0.0f;
        return;
    }
    const TimeOfDaySpec& spec = kSpecs[activeRaceHour(app)];
    writeLightDir(app, spec);
    dir[0] = app->getMemory<float>(kLightDirX);
    dir[1] = app->getMemory<float>(kLightDirY);
    dir[2] = app->getMemory<float>(kLightDirZ);
}

float timeOfDayGlareIntensity(win32::WinApplication* app)
{
    if (!app || isWeatherOn(app))
        return 0.0f;
    const TimeOfDaySpec& spec = kSpecs[activeRaceHour(app)];
    return (spec.hasCelestial && spec.isSun) ? spec.glareIntensity : 0.0f;
}

void timeOfDayGlareTint(win32::WinApplication* app, float rgb[3])
{
    if (!app)
    {
        rgb[0] = 1.0f;
        rgb[1] = 0.86f;
        rgb[2] = 0.64f;
        return;
    }
    const TimeOfDaySpec& spec = kSpecs[activeRaceHour(app)];
    rgb[0] = spec.glareTint[0];
    rgb[1] = spec.glareTint[1];
    rgb[2] = spec.glareTint[2];
}

float timeOfDayShadowScale(win32::WinApplication* app)
{
    if (!app)
        return 1.0f;
    return kSpecs[activeRaceHour(app)].shadowScale;
}

void timeOfDayColourGrade(win32::WinApplication* app, float& r, float& g, float& b, float& sat, float& contrast)
{
    if (!app)
        return;
    const TimeOfDaySpec& spec = kSpecs[activeRaceHour(app)];
    if (isWeatherOn(app))
    {
        // Under rain, damp out warm sunrise/sunset grades toward overcast neutrality.
        r *= 0.5f + 0.5f * spec.gradeR;
        g *= 0.5f + 0.5f * spec.gradeG;
        b *= 0.5f + 0.5f * spec.gradeB;
        sat *= 0.5f + 0.5f * spec.gradeSat;
        contrast *= spec.gradeContrast;
    }
    else
    {
        r *= spec.gradeR;
        g *= spec.gradeG;
        b *= spec.gradeB;
        sat *= spec.gradeSat;
        contrast *= spec.gradeContrast;
    }
}

float timeOfDayNightLiftScale(win32::WinApplication* app)
{
    if (!app)
        return 0.0f;
    return kSpecs[activeRaceHour(app)].nightLiftScale;
}

namespace
{

struct BackdropTrackCfg
{
    bool valid = false;
    float layerRadii[3] = { 3200.0f, 1550.0f, 720.0f };
    float layerHaze[3] = { 0.25f, 0.13f, 0.05f };
    float layerVertOffset[3] = { 0.0f, 0.0f, 0.0f };
    int emissiveLayerMask = 0;
};

BackdropTrackCfg s_backdropCfg[16];
bool s_backdropCfgLoaded = false;

void ensureBackdropConfigs()
{
    if (s_backdropCfgLoaded)
        return;
    s_backdropCfgLoaded = true;
    const char* base = SDL_GetBasePath();
    if (!base)
        return;
    const std::string path = std::string(base) + "assets/backdrops/backdrops.txt";
    std::size_t len = 0;
    char* text = static_cast<char*>(SDL_LoadFile(path.c_str(), &len));
    if (!text)
        return;
    const std::string all(text, len);
    SDL_free(text);
    std::size_t at = 0;
    while (at < all.size())
    {
        std::size_t end = all.find('\n', at);
        if (end == std::string::npos)
            end = all.size();
        const std::string line = all.substr(at, end - at);
        at = end + 1;
        if (line.empty() || line[0] == '#')
            continue;
        int tid = -1;
        BackdropTrackCfg cfg{};
        const int parsed = std::sscanf(line.c_str(), "%d %f %f %f %f %f %f %f %f %f %d",
                                       &tid,
                                       &cfg.layerRadii[0], &cfg.layerRadii[1], &cfg.layerRadii[2],
                                       &cfg.layerHaze[0], &cfg.layerHaze[1], &cfg.layerHaze[2],
                                       &cfg.layerVertOffset[0], &cfg.layerVertOffset[1], &cfg.layerVertOffset[2],
                                       &cfg.emissiveLayerMask);
        if (parsed == 11 && tid >= 0 && tid < 16)
        {
            cfg.valid = true;
            s_backdropCfg[tid] = cfg;
        }
    }
}

bool backdropsEnabled()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_BACKDROPS");
        return !(text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0));
    }();
    return on;
}

x86::reg32 s_cachedTrackId = 0xffffffffu;
x86::reg32 s_cachedNodeCount = 0;
float s_cachedTrackCenter[3] = { 0.0f, 0.0f, 0.0f };
float s_cachedTrackRadius = 800.0f;

void updateTrackBounds(win32::WinApplication* app, x86::reg32 trackId)
{
    constexpr x86::reg32 kNodes = 0x5dd948;
    constexpr x86::reg32 kNodeCount = 0x5dd940;
    constexpr x86::reg32 kNodeSize = 0x24;
    const x86::reg32 count = app->getMemory<x86::reg32>(kNodeCount);
    if (trackId == s_cachedTrackId && count == s_cachedNodeCount)
        return;
    s_cachedTrackId = trackId;
    s_cachedNodeCount = count;
    const x86::reg32 nodesPtr = app->getMemory<x86::reg32>(kNodes);
    if (!nodesPtr || count == 0 || count > 8192)
    {
        s_cachedTrackCenter[0] = 0.0f;
        s_cachedTrackCenter[1] = 0.0f;
        s_cachedTrackCenter[2] = 0.0f;
        s_cachedTrackRadius = 800.0f;
        return;
    }
    float minX = 1e9f, maxX = -1e9f;
    float minY = 1e9f, maxY = -1e9f;
    float minZ = 1e9f, maxZ = -1e9f;
    for (x86::reg32 i = 0; i < count; ++i)
    {
        const x86::reg32 p = nodesPtr + i * kNodeSize;
        const float x = float(x86::sreg32(app->getMemory<x86::reg32>(p + 0))) / 65536.0f;
        const float y = float(x86::sreg32(app->getMemory<x86::reg32>(p + 4))) / 65536.0f;
        const float z = float(x86::sreg32(app->getMemory<x86::reg32>(p + 8))) / 65536.0f;
        minX = std::min(minX, x); maxX = std::max(maxX, x);
        minY = std::min(minY, y); maxY = std::max(maxY, y);
        minZ = std::min(minZ, z); maxZ = std::max(maxZ, z);
    }
    const float cx = 0.5f * (minX + maxX);
    const float cy = 0.5f * (minY + maxY);
    const float cz = 0.5f * (minZ + maxZ);
    float maxR = 250.0f;
    for (x86::reg32 i = 0; i < count; ++i)
    {
        const x86::reg32 p = nodesPtr + i * kNodeSize;
        const float x = float(x86::sreg32(app->getMemory<x86::reg32>(p + 0))) / 65536.0f;
        const float z = float(x86::sreg32(app->getMemory<x86::reg32>(p + 8))) / 65536.0f;
        const float dx = x - cx, dz = z - cz;
        maxR = std::max(maxR, std::sqrt(dx * dx + dz * dz));
    }
    s_cachedTrackCenter[0] = cx;
    s_cachedTrackCenter[1] = cy;
    s_cachedTrackCenter[2] = cz;
    s_cachedTrackRadius = maxR;
}

void computeBackdropLighting(int hour, bool wet,
                             float sunColor[3], float ambientColor[3],
                             float rimColor[3], float& rimStrength,
                             float& fogDensity, float& emissiveStrength)
{
    const TimeOfDaySpec& spec = kSpecs[hour];
    // Continuous daylight/twilight/night bands calibrated for u_nightLift at night.
    if (hour >= 21 || hour <= 4)
    {
        // Deep night: genuinely dark silhouettes so snow peaks never glow white after u_nightLift.
        ambientColor[0] = wet ? 0.008f : 0.012f;
        ambientColor[1] = wet ? 0.010f : 0.018f;
        ambientColor[2] = wet ? 0.016f : 0.034f;
        sunColor[0] = wet ? 0.005f : 0.032f;
        sunColor[1] = wet ? 0.007f : 0.044f;
        sunColor[2] = wet ? 0.012f : 0.072f;
        rimColor[0] = 0.04f; rimColor[1] = 0.06f; rimColor[2] = 0.12f;
        rimStrength = wet ? 0.0f : 0.06f;
        fogDensity = wet ? 0.42f : 0.12f;
        emissiveStrength = 0.48f;
    }
    else if (hour == 5)
    {
        // Blue hour pre-dawn: cool cobalt silhouettes, subtle pale blue-silver dawn rim, lights still on.
        ambientColor[0] = wet ? 0.042f : 0.055f;
        ambientColor[1] = wet ? 0.058f : 0.088f;
        ambientColor[2] = wet ? 0.092f : 0.165f;
        sunColor[0] = wet ? 0.025f : 0.10f;
        sunColor[1] = wet ? 0.032f : 0.13f;
        sunColor[2] = wet ? 0.048f : 0.19f;
        rimColor[0] = 0.42f; rimColor[1] = 0.58f; rimColor[2] = 0.88f;
        rimStrength = wet ? 0.0f : 0.24f;
        fogDensity = wet ? 0.48f : 0.18f;
        emissiveStrength = 0.40f;
    }
    else if (hour == 19)
    {
        // Dusk twilight: deep indigo-violet silhouettes with warm horizon glow.
        ambientColor[0] = wet ? 0.045f : 0.065f;
        ambientColor[1] = wet ? 0.050f : 0.058f;
        ambientColor[2] = wet ? 0.072f : 0.115f;
        sunColor[0] = wet ? 0.025f : 0.14f;
        sunColor[1] = wet ? 0.026f : 0.075f;
        sunColor[2] = wet ? 0.034f : 0.095f;
        rimColor[0] = 0.72f; rimColor[1] = 0.34f; rimColor[2] = 0.24f;
        rimStrength = wet ? 0.0f : 0.32f;
        fogDensity = wet ? 0.48f : 0.16f;
        emissiveStrength = 0.42f;
    }
    else if (hour == 20)
    {
        // Late dusk / moonrise.
        ambientColor[0] = wet ? 0.018f : 0.030f;
        ambientColor[1] = wet ? 0.020f : 0.032f;
        ambientColor[2] = wet ? 0.030f : 0.060f;
        sunColor[0] = wet ? 0.010f : 0.055f;
        sunColor[1] = wet ? 0.012f : 0.058f;
        sunColor[2] = wet ? 0.018f : 0.095f;
        rimColor[0] = 0.25f; rimColor[1] = 0.18f; rimColor[2] = 0.28f;
        rimStrength = wet ? 0.0f : 0.12f;
        fogDensity = wet ? 0.45f : 0.14f;
        emissiveStrength = 0.46f;
    }
    else if (hour == 6)
    {
        // Cool dawn between blue hour and early morning: cool blue shadows with soft pale-gold sunrise.
        ambientColor[0] = wet ? 0.16f : 0.16f;
        ambientColor[1] = wet ? 0.18f : 0.21f;
        ambientColor[2] = wet ? 0.24f : 0.34f;
        sunColor[0] = wet ? 0.13f : 0.76f;
        sunColor[1] = wet ? 0.14f : 0.68f;
        sunColor[2] = wet ? 0.17f : 0.56f;
        rimColor[0] = 0.92f; rimColor[1] = 0.80f; rimColor[2] = 0.66f;
        rimStrength = wet ? 0.0f : 0.30f;
        fogDensity = wet ? 0.50f : 0.15f;
        emissiveStrength = 0.12f;
    }
    else if (hour == 18)
    {
        // Sunset: warm directional sun + cool purple-blue shadows + golden ridge rim.
        ambientColor[0] = wet ? 0.18f : 0.19f;
        ambientColor[1] = wet ? 0.18f : 0.20f;
        ambientColor[2] = wet ? 0.22f : 0.33f;
        sunColor[0] = wet ? 0.14f : 1.10f;
        sunColor[1] = wet ? 0.13f : 0.62f;
        sunColor[2] = wet ? 0.15f : 0.30f;
        rimColor[0] = 1.00f; rimColor[1] = 0.58f; rimColor[2] = 0.26f;
        rimStrength = wet ? 0.0f : 0.46f;
        fogDensity = wet ? 0.52f : 0.16f;
        emissiveStrength = 0.22f;
    }
    else if (hour == 7 || hour == 16 || hour == 17)
    {
        // Golden hour / early morning.
        const float warm = (hour == 17) ? 1.0f : 0.65f;
        ambientColor[0] = wet ? 0.26f : 0.24f + 0.04f * (1.0f - warm);
        ambientColor[1] = wet ? 0.28f : 0.26f + 0.05f * (1.0f - warm);
        ambientColor[2] = wet ? 0.32f : 0.36f + 0.04f * (1.0f - warm);
        sunColor[0] = wet ? 0.18f : 0.88f + 0.12f * warm;
        sunColor[1] = wet ? 0.19f : 0.72f - 0.10f * warm + 0.08f * warm;
        sunColor[2] = wet ? 0.22f : 0.52f - 0.14f * warm + 0.04f * warm;
        rimColor[0] = 1.00f; rimColor[1] = 0.72f; rimColor[2] = 0.40f;
        rimStrength = wet ? 0.0f : (0.18f + 0.16f * warm);
        fogDensity = wet ? 0.48f : 0.10f;
        emissiveStrength = 0.0f;
    }
    else
    {
        // Clear daylight (08..15) or cool overcast diffuse in rain.
        ambientColor[0] = wet ? 0.36f : 0.26f;
        ambientColor[1] = wet ? 0.39f : 0.33f;
        ambientColor[2] = wet ? 0.44f : 0.45f;
        sunColor[0] = wet ? 0.20f : 0.98f;
        sunColor[1] = wet ? 0.22f : 0.95f;
        sunColor[2] = wet ? 0.25f : 0.88f;
        rimColor[0] = 0.95f; rimColor[1] = 0.92f; rimColor[2] = 0.82f;
        rimStrength = wet ? 0.0f : 0.08f;
        fogDensity = wet ? 0.50f : 0.06f;
        emissiveStrength = 0.0f;
    }
    (void)spec;
}

bool s_hasPendingBackdrop = false;
win32::glide2x::BackdropPass s_pendingBackdrop{};

}  // namespace

bool queueTimeOfDayBackdrop(win32::WinApplication* app, x86::reg32 view)
{
    s_hasPendingBackdrop = false;
    if (!app || !view || !backdropsEnabled())
        return false;
    if (tracks::importedChosen())
        return false;
    if (app->getMemory<x86::reg32>(0x55d160) == 0)
        return false;
    ensureBackdropConfigs();
    const x86::reg32 trackId = app->getMemory<x86::reg32>(0x6fd4ac);
    if (trackId >= 16 || !s_backdropCfg[trackId].valid)
        return false;

    const float projX = app->getMemory<float>(0x56009c);
    const float projY = app->getMemory<float>(0x5600a0);
    if (projX == 0.0f || projY == 0.0f)
        return false;

    updateTrackBounds(app, trackId);
    const BackdropTrackCfg& cfg = s_backdropCfg[trackId];
    const int hour = activeRaceHour(app);
    const bool wet = isWeatherOn(app);
    const TimeOfDaySpec& spec = kSpecs[hour];

    win32::glide2x::BackdropPass pass{};
    pass.trackId = int(trackId);
    for (int k = 0; k < 9; ++k)
        pass.matrix[k] = app->getMemory<float>(view + 0x44u + x86::reg32(k) * 4u);
    for (int k = 0; k < 3; ++k)
        pass.move[k] = app->getMemory<float>(view + 0x38u + x86::reg32(k) * 4u);
    pass.proj[0] = projX;
    pass.proj[1] = projY;
    pass.proj[2] = app->getMemory<float>(0x5600a4);
    pass.proj[3] = app->getMemory<float>(0x5600a8);

    pass.trackCenter[0] = s_cachedTrackCenter[0];
    pass.trackCenter[1] = s_cachedTrackCenter[1];
    pass.trackCenter[2] = s_cachedTrackCenter[2];
    pass.trackRadius = s_cachedTrackRadius;

    const float baseY = app->getMemory<float>(0x55d164);
    pass.hrzRadius = std::max(float(app->getMemory<float>(0x55d1c8)), 200.0f);
    pass.hrzTop = baseY + float(app->getMemory<float>(0x55d170));
    pass.hrzBottom = baseY + float(app->getMemory<float>(0x55d174));
    pass.hrzRotTurn = float(app->getMemory<float>(0x55d1cc));

    for (int k = 0; k < 3; ++k)
    {
        pass.layerRadii[k] = cfg.layerRadii[k];
        pass.layerHaze[k] = cfg.layerHaze[k];
        pass.layerVertOffset[k] = cfg.layerVertOffset[k];
    }

    float ldir[3];
    celestialUnitDir(spec, ldir);
    pass.lightDir[0] = ldir[0];
    pass.lightDir[1] = std::max(ldir[1], 0.08f);
    pass.lightDir[2] = ldir[2];

    const RGB hSun = wet ? spec.wetHorizonSun : spec.horizonSun;
    const RGB hSide = wet ? lerpRGB(spec.wetHorizonSun, spec.wetHorizonOpp, 0.5f) : spec.horizonSide;
    const RGB hOpp = wet ? spec.wetHorizonOpp : spec.horizonOpp;
    pass.horizonSun[0] = float(hSun.r) / 255.0f;
    pass.horizonSun[1] = float(hSun.g) / 255.0f;
    pass.horizonSun[2] = float(hSun.b) / 255.0f;
    pass.horizonSide[0] = float(hSide.r) / 255.0f;
    pass.horizonSide[1] = float(hSide.g) / 255.0f;
    pass.horizonSide[2] = float(hSide.b) / 255.0f;
    pass.horizonOpp[0] = float(hOpp.r) / 255.0f;
    pass.horizonOpp[1] = float(hOpp.g) / 255.0f;
    pass.horizonOpp[2] = float(hOpp.b) / 255.0f;

    // Balanced, slightly desaturated valley-floor tone matching horizonSide without blue bias.
    const float sideL = 0.299f * pass.horizonSide[0] + 0.587f * pass.horizonSide[1] + 0.114f * pass.horizonSide[2];
    pass.earthColor[0] = (0.55f * pass.horizonSide[0] + 0.45f * sideL) * 0.34f;
    pass.earthColor[1] = (0.55f * pass.horizonSide[1] + 0.45f * sideL) * 0.34f;
    pass.earthColor[2] = (0.55f * pass.horizonSide[2] + 0.45f * sideL) * 0.35f;

    computeBackdropLighting(hour, wet, pass.sunColor, pass.ambientColor,
                            pass.rimColor, pass.rimStrength,
                            pass.fogDensity, pass.emissiveStrength);
    pass.emissiveLayerMask = cfg.emissiveLayerMask;

    s_pendingBackdrop = pass;
    s_hasPendingBackdrop = true;
    return true;
}

/* The hour's light on the sea: its own colours by the world's ambient light,
 * its reflections by the sky's (native_water.cpp). */
SeaLight seaLight(win32::WinApplication* app)
{
    constexpr float kDeep[3] = { 0.016f, 0.140f, 0.240f }, kShallow[3] = { 0.050f, 0.340f, 0.430f },
                    kFoam[3] = { 0.90f, 0.95f, 0.97f };
    constexpr float kGreyed = 0.35f;     // how much an overcast sky takes of the colours
    const bool wet = isWeatherOn(app);
    const TimeOfDaySpec& spec = kSpecs[activeRaceHour(app)];
    const RGB hSun = wet ? spec.wetHorizonSun : spec.horizonSun, hOpp = wet ? spec.wetHorizonOpp : spec.horizonOpp;
    const RGB hSide = wet ? lerpRGB(hSun, hOpp, 0.5f) : spec.horizonSide, zenith = wet ? spec.wetZenith : spec.zenith;
    SeaLight sea{};
    auto unpack = [](RGB c, float (&to)[3]) {
        to[0] = float(c.r) / 255.0f;
        to[1] = float(c.g) / 255.0f;
        to[2] = float(c.b) / 255.0f;
    };
    unpack(zenith, sea.zenith);
    unpack(hSun, sea.horizonSun);
    unpack(hSide, sea.horizonSide);
    unpack(hOpp, sea.horizonOpp);
    const float ambient[3] = { float(wet ? spec.wetAmbR : spec.ambR) / 100.0f, float(wet ? spec.wetAmbG : spec.ambG) / 100.0f,
                               float(wet ? spec.wetAmbB : spec.ambB) / 100.0f };
    auto lit = [&](const float (&colour)[3], float (&to)[3]) {
        const float grey = 0.299f * colour[0] + 0.587f * colour[1] + 0.114f * colour[2];
        for (int k = 0; k < 3; ++k)
            to[k] = (wet ? colour[k] + (grey - colour[k]) * kGreyed : colour[k]) * ambient[k];
    };
    lit(kDeep, sea.deep);
    lit(kShallow, sea.shallow);
    lit(kFoam, sea.foam);
    celestialUnitDir(spec, sea.lightDir);
    const bool shines = !wet && spec.hasCelestial;
    for (int k = 0; k < 3; ++k)
        sea.sun[k] = !shines ? 0.0f : spec.isSun ? spec.glareTint[k] : 0.35f;
    return sea;
}

void flushTimeOfDayBackdrop()
{
    if (!s_hasPendingBackdrop)
        return;
    s_hasPendingBackdrop = false;
    win32::glide2x::drawBackdrop(s_pendingBackdrop);
}

x86::reg32 timeOfDayHorizonVertexColor(win32::WinApplication* app)
{
    if (!app)
        return 0xffffffffu;
    const int hour = activeRaceHour(app);
    const bool wet = isWeatherOn(app);
    float r = 1.0f, g = 1.0f, b = 1.0f;
    if (hour >= 21 || hour <= 4)
    {
        r = wet ? 0.06f : 0.10f;
        g = wet ? 0.07f : 0.12f;
        b = wet ? 0.10f : 0.19f;
    }
    else if (hour == 5)
    {
        r = wet ? 0.20f : 0.24f;
        g = wet ? 0.24f : 0.33f;
        b = wet ? 0.34f : 0.50f;
    }
    else if (hour == 19)
    {
        r = wet ? 0.22f : 0.34f;
        g = wet ? 0.22f : 0.25f;
        b = wet ? 0.28f : 0.36f;
    }
    else if (hour == 20)
    {
        r = wet ? 0.12f : 0.18f;
        g = wet ? 0.13f : 0.19f;
        b = wet ? 0.18f : 0.28f;
    }
    else if (hour == 6)
    {
        r = wet ? 0.46f : 0.72f;
        g = wet ? 0.50f : 0.78f;
        b = wet ? 0.58f : 0.90f;
    }
    else if (hour == 18)
    {
        r = wet ? 0.50f : 1.00f;
        g = wet ? 0.48f : 0.68f;
        b = wet ? 0.52f : 0.48f;
    }
    else if (hour == 7 || hour == 16 || hour == 17)
    {
        r = wet ? 0.62f : 1.00f;
        g = wet ? 0.64f : 0.88f;
        b = wet ? 0.68f : 0.72f;
    }
    else
    {
        r = wet ? 0.70f : 1.00f;
        g = wet ? 0.73f : 1.00f;
        b = wet ? 0.78f : 1.00f;
    }
    const auto cr = x86::reg32(std::clamp(int(std::lround(r * 255.0f)), 0, 255));
    const auto cg = x86::reg32(std::clamp(int(std::lround(g * 255.0f)), 0, 255));
    const auto cb = x86::reg32(std::clamp(int(std::lround(b * 255.0f)), 0, 255));
    return 0xff000000u | (cr << 16) | (cg << 8) | cb;
}

}  // namespace nfs3hp
