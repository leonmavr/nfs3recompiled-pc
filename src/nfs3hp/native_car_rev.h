#ifndef NFS3HP_NATIVE_CAR_REV_H_
#define NFS3HP_NATIVE_CAR_REV_H_

#include <string>

/* Port: a car's engine revved as it is chosen on a car screen's list
 * (native_car_rev.cpp; NFS_CAR_REV). */
namespace nfs3hp
{

/* Where the game's folder is (checkGameData). */
void setCarRevFolder(const std::string& folder);

/* The car in gamedata/carmodel/`body` revved once, at `volume` of the Audio
 * screen's engine volume (0 to 127); a rev still sounding gives way to it.
 * On the game's thread. */
void revCar(const std::string& body, int volume);

/* The sound thread's side (native_mixer.cpp): the next `frames` of the rev, in
 * stereo and the mixer's units, over `out`.  False when none sounds. */
bool carRevMix(float* out, int frames);

}  // namespace nfs3hp

#endif  // NFS3HP_NATIVE_CAR_REV_H_
