#ifndef NFS3HP_NATIVE_SUSPENSION_H
#define NFS3HP_NATIVE_SUSPENSION_H

#include <lib/winapp.h>

/* The cars standing on the road, each wheel on its own ground, and the dark
 * patches under their tyres (native_suspension.cpp has the why). */
namespace nfs3hp
{

constexpr int kWheels = 4;   // left front, right front, left rear, right rear: a model's parts 1 to 4

/* A wheel as its car's model has it (native_wheels.cpp). */
struct WheelFoot
{
    float at[3] = {};        // its lowest point, in the car's space
    float radius = 0.0f;
    float halfWidth = 0.0f;
};
bool wheelFoot(win32::WinApplication* app, x86::reg32 model, x86::reg32 wheel, WheelFoot& out);

void suspensionFrame(win32::WinApplication* app);
float carRide(win32::WinApplication* app, x86::reg32 car, float lift);
float wheelTravel(win32::WinApplication* app, const float axes[9], int wheel);
float carShadowRaise(win32::WinApplication* app, x86::reg32 car, x86::reg32 view);
void noteCarShadow(win32::WinApplication* app, x86::reg32 vertices, x86::reg32 car, x86::reg32 view);

/* The patches under a car's tyres in one view, on the screen. */
struct ShadowPatches
{
    struct Corner { float x, y, z; };   // z before the camera, metres
    struct Patch { Corner corner[4]; x86::reg32 alpha; };
    Patch patch[kWheels];
    int count = 0;
};
const ShadowPatches* carShadowPatches(x86::reg32 vertices);

}  // namespace nfs3hp

#endif
