#include <nfs3hp.h>
#include <SDL3/SDL.h>
#include <cmath>

/* Port: the gear change heard in every view (NFS_SHIFT_SOUND).
 *
 * A gear change plays patch 2 of the car's own bank (car.bnk) through
 * sub_416d90, called with -1, 0xd by the automatic gearbox (sub_4a90a0) and
 * the player's (sub_4a9bc4).  The game goes on with it only when the view's
 * mode, sub_423b00's answer, is 1 -- the cockpit -- and is silent in the
 * others.  shiftSound, just after that call, answers 1 for the others too when
 * the car is the player's own, and sets the volume (ecx, 127 there) the way
 * sub_417390 sets the engine's: its three steps by how far the listener is
 * from the car, and its fade to nothing at 75 m, so that the shift stays as
 * loud against the engine as it is in the cockpit.  The Engine volume of the
 * Audio screen is over both.
 *
 * NFS_SHIFT_SOUND: 1, up to 2 for louder outside the cockpit; 0/off is the
 * game's, the cockpit only.  The cockpit's own is never changed. */
namespace nfs3hp
{

namespace
{

namespace shift
{
// The game's.
constexpr x86::reg32 kCockpit = 1;               // sub_423b00's mode
constexpr x86::reg32 kCars = 0x5efa48;           // the players' cars, a pointer each
constexpr x86::reg32 kPlayer = 0x6fd4f4;         // which of them plays here
constexpr x86::reg32 kSplitScreen = 0x6fd3b0;    // 1: two players
constexpr x86::reg32 kListener = 0x570a78;       // floats x, y, z
constexpr x86::reg32 kCarPos = 0x98;             // floats x, y, z
/* The car is not among sub_416d90's arguments, but its callers keep it in
 * their frames: their ebp is what [ebp] holds. */
constexpr x86::reg32 kCarInAutomatic = 0x38;     // sub_4a90a0: [ebp-0x38]
constexpr x86::reg32 kCarInManual = 0x1c;        // sub_4a9bc4: [ebp-0x1c]
// The engine's volume by the square of its distance, m2 (sub_417390).
constexpr float kInside = 4.0f, kNear = 35.0f, kSilent = 5625.0f;
constexpr float kInsideLevel = 115.0f, kNearLevel = 62.0f, kFarLevel = 50.0f;
constexpr float kFullVolume = 127.0f;

// The port's.
constexpr float kSettingDefault = 1.0f, kSettingMost = 2.0f;

float setting()
{
    static const float s = []() {
        const char* v = SDL_getenv("NFS_SHIFT_SOUND");
        if (!v || !*v || !SDL_strcasecmp(v, "on"))
            return kSettingDefault;
        if (!SDL_strcasecmp(v, "off"))
            return 0.0f;
        return SDL_clamp(float(SDL_atof(v)), 0.0f, kSettingMost);
    }();
    return s;
}
}  // namespace shift

}  // namespace

/* In sub_416d90 after sub_423b00 (0x416e17): `frame` its ebp, `mode` the
 * view's in eax, `volume` 0 to 127 in ecx. */
void shiftSound(win32::WinApplication* app, x86::reg32 frame, x86::reg32& mode, x86::reg32& volume)
{
    using namespace shift;
    if (mode == kCockpit || setting() <= 0.0f || app->getMemory<x86::reg32>(kSplitScreen) == 1)
        return;
    const x86::reg32 car = app->getMemory<x86::reg32>(kCars + 4 * app->getMemory<x86::reg32>(kPlayer));
    const x86::reg32 caller = app->getMemory<x86::reg32>(frame);
    if (!car || (app->getMemory<x86::reg32>(caller - kCarInAutomatic) != car
                 && app->getMemory<x86::reg32>(caller - kCarInManual) != car))
        return;   // another car's
    float square = 0.0f;
    for (x86::reg32 k = 0; k < 12; k += 4)
    {
        const float d = app->getMemory<float>(car + kCarPos + k) - app->getMemory<float>(kListener + k);
        square += d * d;
    }
    if (!(square < kSilent))
        return;
    const float level = square < kInside ? kInsideLevel : square < kNear ? kNearLevel : kFarLevel;
    const float loud = kFullVolume * setting() * level / kInsideLevel * (1.0f - square / kSilent);
    volume = x86::reg32(SDL_clamp(int(std::lround(loud)), 0, int(kFullVolume)));
    mode = kCockpit;
}

}  // namespace nfs3hp
