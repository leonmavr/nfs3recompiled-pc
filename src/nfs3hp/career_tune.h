#ifndef NFS3HP_CAREER_TUNE_H_
#define NFS3HP_CAREER_TUNE_H_

#include "career_core.h"
#include <string>
#include <vector>

/* A car with its upgrades: the game reads a car's physics from carp.txt inside
 * its car.viv, so the career writes a copy of the archive with that text
 * changed and hands it to the game in the original's place, for the career's
 * races alone (native_career_race.cpp).  The original is never touched. */
namespace nfs3hp
{
namespace career
{

/* carp.txt with the upgrades in it:
 *   acceleration  the whole torque curve up by kTorqueGain;
 *   top speed     the top speed and its cap up by kTopGain, the upper part of
 *                 the torque curve up to pull there, and the last gears made
 *                 long enough to reach it under the redline;
 *   handling      grip by kGripGain, brakes and turn-in by a little more;
 *   gearbox       the final drive and each gear's own ratio, with the rpm a
 *                 m/s that goes with them.
 * The AI's own acceleration table goes up with them, so a tuned rival drives as
 * tuned too. */
std::string tunedCarp(const std::string& carp, const Tuning& tuning);

/* A BIGF archive with its carp.txt tuned; empty when it is not one or has none. */
std::vector<unsigned char> tunedArchive(const std::vector<unsigned char>& archive, const Tuning& tuning);

/* A carp.txt's field by its number: the numbers on the line after its label. */
std::vector<double> carpField(const std::string& carp, int number);
std::string carpOfArchive(const std::vector<unsigned char>& archive);

/* For the gear chart: each forward gear's top speed at the redline, m/s. */
std::vector<double> gearSpeeds(const std::string& carp);

/* How far a gear or the final drive goes for a step of its slider. */
constexpr double kFinalStep = 0.015;      // 15% at the slider's end
constexpr double kGearStep = 0.010;       // 10%

}  // namespace career
}  // namespace nfs3hp

#endif
