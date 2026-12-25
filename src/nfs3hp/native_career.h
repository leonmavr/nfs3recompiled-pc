#ifndef NFS3HP_NATIVE_CAREER_H_
#define NFS3HP_NATIVE_CAREER_H_

#include "native_frontend.h"
#include "career_core.h"
#include <lib/overlay.h>
#include <cpu.h>
#include <string>
#include <vector>

/* The career in the game (Single Player > Career).
 *
 *   career_core.cpp          the rules, the data, the save: no game memory
 *   career_tune.cpp          a car's file with its upgrades in it
 *   native_career_menu.cpp   its screens, over the game's first screen
 *   native_career_race.cpp   its races: a single race (or Hot Pursuit) set up
 *                            as the event says, watched each step, and ended
 *
 * NFS_CAREER=0 takes Career away. */
namespace nfs3hp
{
namespace career
{

bool careerOn();
/* The rules with the data and the save read, once; nullptr when the data is
 * wrong (logged). */
Career* theCareer();
void keepSave();

/* --- the race (native_career_race.cpp) --- */

/* The game's race settings kept, then set for `event` in the current car.
 * False, with nothing changed, when the car or the track is not there. */
bool prepareRace(fe::Guest& guest, const Event& event);
/* Back in the menus: the settings as they were; what the race came to when one
 * was on. */
bool raceDone(fe::Guest& guest, const Event*& event, Outcome& outcome);
/* Whether the race loading or running is the career's. */
bool racing();

/* The track's road for the map on a tile, from its .col: x, z a point, metres. */
struct RoadMap
{
    std::vector<std::pair<float, float>> points;
    std::vector<float> at;                 // metres along at each
    float length = 0.0f;
};
const RoadMap& roadMap(const Track& track);

/* The EMP shield's icon (assets/career/emp_shield.png) into a layer's pictures; any picture so (native_career_menu.cpp). */
bool readIcon(const std::vector<std::string>& paths, OverlayArt& out);
bool readShieldIcon(OverlayArt& out);

/* The physics text of a car as it is on disk (its gear chart). */
std::string stockCarp(const std::string& folder);
/* The place the game numbers a car by; -1 when it is not installed. */
int placeOfFolder(win32::WinApplication* app, const std::string& folder);

}  // namespace career

/* --- hooks --- */

/* Each step of a race, before the cars take the inputs (autoRaceStep). */
void careerRaceStep(win32::WinApplication* app, x86::CPU& cpu);
/* Whether the player's car has nitro: in the career, with a bottle bought for it (native_nitro.cpp). */
bool careerNitro();
/* The EMP shields the player can use now -- driving in a career race with the
 * police after it -- and one of them used up, the save kept (native_emp.cpp). */
int careerShields();
bool careerUseShield();
/* Once a frame (onSwap): the career's own HUD. */
void careerHudTick(win32::WinApplication* app);
/* The grid's counts as the event has them (gridTraffic, pursuitGrid). */
bool careerGrid(win32::WinApplication* app);
/* A cop's car in the last run (copModel); 0 for the game's. */
x86::reg32 careerCopModel(int number);
/* An opponent's car (sub_4734d0): its place, or -1 for the game's draw. */
int careerOpponent(win32::WinApplication* app);
/* A boss's way of driving, by its archetype's name; nullptr for a drawn one. */
const char* careerArchetype();
/* The file to read (or write) in place of `path` in a career race: the tuned
 * car, and records of the career's own. */
std::string careerFile(const std::string& path, bool writing);
/* A rival's health over its car, 0 to 1; negative for none shown. */
float careerHealth(x86::reg32 car);
/* A rival with no health left, or out of the race, stands still (aiDrive). */
bool careerHeld(x86::reg32 car);

/* Lights on the road: a zone to keep off, a gate, the finish. */
struct CareerMark
{
    float at[3];
    float radius;
    float colour[3];
    float alpha;
};
const std::vector<CareerMark>& careerMarks(win32::WinApplication* app);

/* The racing line the opponents drive (native_ai_brain.cpp): how far to the
 * right of a node's middle, m, and the node's own middle and right; false
 * before it is worked out. */
void aiLineReady(win32::WinApplication* app, x86::reg32 car);
bool aiLineAt(int node, float centre[3], float right[2], float& lateral);

namespace fe
{
/* --- the screens (native_career_menu.cpp), as the vinyl editor's are --- */
bool careerMenuIsOpen();
/* Whether an item of the game's screen is drawn under them (its turning car). */
bool careerMenuShows(Guest& guest, x86::reg32 item);
/* careerMenuFrame's answers besides the game's own: to the car screen, and out of the menus. */
constexpr x86::reg32 kMenuCareerCar = 0x43, kLeaveTheMenus = 3;
void openCareerMenu(Guest& guest);
/* Each pass of the menu loop: back from a career race the screens open by
 * themselves.  Nonzero: the action that leaves the menus or the screen. */
x86::reg32 careerMenuFrame(Guest& guest, x86::reg32 menu);
void drawCareerMenu(Guest& guest);
void handleCareerMenuKey(Guest& guest, std::uint16_t key);
void careerMenuWheel(float dy);
}  // namespace fe

}  // namespace nfs3hp

#endif
