#ifndef NFS3HP_NATIVE_NITRO_H_
#define NFS3HP_NATIVE_NITRO_H_

#include <x86.h>

namespace win32
{
class WinApplication;
}

/* Port: nitro (native_nitro.cpp, NFS_NITRO): the first player's bottle -- how
 * full it is, the key that lights it, and the push it gives the car while it
 * burns.  The gauge that shows it and the feel it adds read it from here. */
namespace nfs3hp
{

/* Once a frame, on the race's clock: lit while the key is held and there is
 * something in the bottle, the car pushed along its own way. */
void nitroFrame(win32::WinApplication* app, int ticks);

/* The first player's bottle, 0 (empty) to 1 (full). */
float nitroCharge();

/* How hard it burns, 0 to 1, eased: for the gauge and the feel. */
float nitroBurning();

/* How much wider the view is pulled while it burns: 1 for none, kicked to
 * kKickPull over a fifth of a second as it lights and held at kHoldPull after. */
float nitroPull();

/* How many times the bottle has lit: its edge, for the sound (native_mixer.cpp
 * plays a whoosh each time the count goes up). */
unsigned nitroIgnitions();

/* How many near misses the player has made (passing traffic close and fast,
 * untouched): its edge, for the action icon (native_slipstream.cpp). */
unsigned nitroNearMisses();

/* What the bottle pushes with, m/s2 before the taper by speed, the speed it is
 * gone by, m/s, and how long a full one burns, s: the player's switches
 * (NFS_NITRO, NFS_NITRO_PUSH, NFS_NITRO_SECONDS), which the opponents' own
 * (native_ai.cpp) burns and pushes with too. */
float nitroPush();
float nitroTaper();
float nitroSeconds();

/* The preset the player's bottle burns by, 0 (Endurance: the bottle as it was,
 * burning as long as it can) to 1 (Power: it empties 30% faster and pushes 40%
 * harder), anywhere between; the tuning screen's Nitro slider sets it
 * (NFS_NITRO_PRESET). */
float nitroPreset();
void setNitroPreset(float preset);

/* How much of its push a car's class gives it: 1 for class A, less for B and
 * C (the car's own class, from its race record).  The opponents' own burns use
 * it too (native_ai.cpp). */
float nitroClassScale(win32::WinApplication* app, x86::reg32 car);

/* The key that lights it, in the game's own shape for a binding: a character,
 * a scan code and the device (4 is the keyboard). */
x86::reg32 nitroKey();
void setNitroKey(x86::reg32 code);

}  // namespace nfs3hp

#endif /* !NFS3HP_NATIVE_NITRO_H_ */
