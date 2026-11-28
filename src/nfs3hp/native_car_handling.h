#pragma once
/* What a car's carp.txt says about how it takes a corner and brakes, for the
 * opponents' driving (native_ai.cpp, bendCap).  The game's own handling code is
 * not decompiled and where it keeps these fields is not known, so they are read
 * where they come from: the car's archive, `gamedata/carmodel/<folder>/car.viv`,
 * which holds carp.txt (tools/car_perf.py, `handling`, writes the same file). */
#include <string>

namespace nfs3hp
{

struct CarHandling
{
    bool known = false;
    float grip = 0.0f;           // field 30, `lateral acceleration grip multiplier`
    float downforce = 0.0f;      // field 31, `aerodynamic downforce multiplier`
    float brake = 0.0f;          // field 18, `maximum braking deceleration`, m/s^2
    float turningCircle = 0.0f;  // field 34, m
};

/* Where the game's folder is (checkGameData); until then nothing is known. */
void setHandlingFolder(const std::string& folder);

/* The handling of the car whose folder (body name) is `body`; known is false
 * when its archive or its carp.txt cannot be read. */
const CarHandling& carHandling(const std::string& body);

/* The sideways acceleration its tyres give at `speed` (m/s), m/s^2:
 * tools/car_handling.py's model. */
float lateralLimit(const CarHandling& handling, float speed);

}
