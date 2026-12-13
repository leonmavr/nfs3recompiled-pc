#pragma once
/* Port: a car's three stats -- acceleration, top speed, handling -- as bars
 * under the car screens' turning car (native_car_stats.cpp), from
 * gamedata/carstats.txt (tools/car_stats.py). */
#include <x86.h>
#include <nfs3hp.h>
#include <string>

namespace nfs3hp
{

/* Where the game's folder is (checkGameData): reads carstats.txt. */
void setCarStatsFolder(const std::string& folder);

/* A car screen's pass (car1, car2): the stats of the car at `place` to be shown. */
void carStatsShown(win32::WinApplication* app, x86::reg32 place);

/* Once a frame (onSwap): the bars, while a car screen is up. */
void carStatsTick(win32::WinApplication* app);

}  // namespace nfs3hp
