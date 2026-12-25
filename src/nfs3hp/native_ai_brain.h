#ifndef NFS3HP_NATIVE_AI_BRAIN_H_
#define NFS3HP_NATIVE_AI_BRAIN_H_

#include <cpu.h>
#include <lib/winapp.h>
#include <cstdint>

namespace nfs3hp
{

/* Port: zero-gimmick native opponent driving AI, full-track racing-line
 * optimizer, randomized driver archetypes, dynamic corridor avoidance, and
 * continuous linear difficulty scaling (NFS_DIFFICULTY in [0.0, 1.0]).
 *
 * When NFS_AI_BRAIN is enabled (default on), opponents drive through real
 * body-frame engine pull (from carp.txt's AI ACC table, never > 1.0x), real
 * braking deceleration, friction-circle tire forces, and physically bounded
 * yaw torque -- without gyro, fake 2.5x grip, realign snap, or rubber-band
 * teleporting.  NFS_AI_BRAIN=0 restores the legacy driving helpers. */

/* Whether the new native AI brain is active (NFS_AI_BRAIN, default on). */
bool aiBrainOn();

/* Current linear difficulty in [0.0, 1.0]: 0.0 Beginner -> 1.0 Aggressive.
 * Priority: UI slider / setAiDifficulty() -> NFS_AUTORACE_DIFFICULTY ->
 * NFS_DIFFICULTY env/ini -> guest [0x6fd4f0] (Beginner=0.15, Expert=0.75). */
float aiDifficulty(win32::WinApplication* app = nullptr);
/* Whether it was set on its own, and back to the game's Skill (a career race over). */
bool aiDifficultySet();
void forgetAiDifficulty();

/* Set difficulty explicitly (UI slider or autorace). When `persist` is true,
 * writes NFS_DIFFICULTY to nfs3hp.ini and saves. */
void setAiDifficulty(float value, bool persist);

/* Reset per-race state and re-shuffle opponent personalities. */
void aiBrainResetRace();

/* Name of the randomly assigned archetype for car slot `slotIndex`. */
const char* aiArchetypeName(int slotIndex);

/* Nitro parameters driven by linear difficulty and driver archetype. */
float aiNitroFillSeconds(win32::WinApplication* app, int slotIndex);
float aiNitroAggression(int slotIndex);

/* Whether an opponent flashes headlights when held up behind the player, and
 * how many seconds it waits first. */
bool aiWantsFlash(int slotIndex, float& waitSeconds);

/* Called from aiDrive (sub_408600 hook) for non-player AI racers.
 * Returns true if the brain completely drove this tick (caller skips original
 * sub_408600), or false to delegate edge states (airborne, upside-down,
 * reversing, pre-start countdown) to the original code. */
bool aiBrainDrive(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, int slotIndex);

/* Query runtime-learned collision hazards from native_ai.cpp. */
struct BrainHazard
{
    float x, z, radius;
};
int aiLearnedHazards(win32::WinApplication* app, BrainHazard* out, int maxCount);

}  // namespace nfs3hp

#endif
