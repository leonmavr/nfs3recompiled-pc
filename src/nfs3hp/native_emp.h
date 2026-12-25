#ifndef NFS3HP_NATIVE_EMP_H_
#define NFS3HP_NATIVE_EMP_H_

#include <x86.h>

namespace win32
{
class WinApplication;
}

/* Port: the cops' EMP (native_emp.cpp, NFS_EMP): a cop that keeps behind a
 * racer, lined up with it, long enough, hits it with an EMP -- its gears cut
 * short and its steering made to fight the driver for a while.  A player who
 * drives a cop has one too, on a key of its own, with a charger on the HUD
 * (native_emp_gauge.cpp). */
namespace nfs3hp
{

/* Once a frame, on the race's clock (surfaceFrame, after the nitro): the cops
 * watched and fired, the player's charger filled and its key read, and every
 * car hit kept under its EMP. */
void empFrame(win32::WinApplication* app, int ticks);

/* Whether the first player drives a cop and so has an EMP of its own. */
bool empPlayerArmed();

/* The player's charger, 0 (just fired) to 1 (charged). */
float empCharge();

/* Whether the player's EMP can be fired now: charged, and lined up behind a
 * racer long enough. */
bool empReady();

/* How far the player's lock on its target has come, 0 to 1 (1: locked); < 0
 * with no target picked. */
float empLock();

/* The player's target: how far off, m (< 0 for none); whether near enough to
 * lock on; whether it is under an EMP already (and cannot be fired at). */
float empTargetDistance();
bool empTargetInRange();
bool empTargetStunned();

/* The player's EMP target's car (0 for none), and the racer it chases -- the
 * game's own chase, the siren's, [car+0x624] -- (0 for none): each boxed on
 * the screen. */
x86::reg32 empTargetCar();
x86::reg32 empChaseCar(win32::WinApplication* app);

/* The boxes round them in the main view, the game's pixels (native_particles.cpp's
 * markTargets, as the view is drawn): `which` 0 the EMP's, 1 the chase's.
 * Cleared each frame first; drawn by the HUD (native_emp_gauge.cpp). */
void empClearTargetBoxes();
void empSetTargetBox(int which, float x0, float y0, float x1, float y1);

/* How many presses of the key could not fire: its edge, for the HUD. */
unsigned empRefusals();

/* The flash on the picture now, 0 to 1 (the player hit, or firing), and a seed
 * that changes as it flickers: for the renderer's post-processing. */
float empFlash();
float empFlashSeed();

/* Seconds the player's own car has left under an EMP (0 for none), and how
 * long an EMP lasts (NFS_EMP_SECONDS). */
float empPlayerHitLeft();

/* Whether the player's handbrake is held by an EMP that has just hit it: its
 * bit set as the controls are read (native_controls_pipeline.cpp). */
bool empHandbrakeHeld();

/* The speed an opponent under an EMP is held under, m/s (< 0 for none): its
 * aim and its pull are held to it as it drives (native_ai.cpp). */
float empSpeedCap(x86::reg32 car);
float empLength();
/* The player's shot taking (its target to be held within reach for
 * NFS_EMP_ACTIVATE_SECONDS): how far, 0 to 1; -1 none. */
float empFiring();
/* Whether the player's last shot failed a moment ago: the HUD says FAILED. */
bool empFailed();

/* The career's EMP shield: one bought (native_career_race.cpp's careerShields),
 * used up at a press of its key, takes an EMP off the player's own car and
 * keeps every other off for empShieldLength() seconds (NFS_EMP_SHIELD_SECONDS).
 * What is left of it now, s; how many shots it has stopped (its edge, for the
 * HUD); and the key, NFS_EMP_SHIELD_KEY, E by default as the EMP's own is: a
 * player has the one or the other. */
float empShieldLeft();
float empShieldLength();
unsigned empShieldStops();
x86::reg32 empShieldKey();
void setEmpShieldKey(x86::reg32 code);

/* The key that picks its target and so arms it (it fires by itself, charged
 * and locked), in the game's own shape for a binding: a character, a scan
 * code and the device (4 is the keyboard).  E by default. */
x86::reg32 empKey();
void setEmpKey(x86::reg32 code);


}  // namespace nfs3hp

#endif /* !NFS3HP_NATIVE_EMP_H_ */
