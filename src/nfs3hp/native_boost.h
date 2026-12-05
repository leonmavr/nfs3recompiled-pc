#ifndef NFS3HP_NATIVE_BOOST_H_
#define NFS3HP_NATIVE_BOOST_H_

#include <nfs3hp.h>

/* Port: the player's slingshot out of a slipstream and the launch at the start
 * (native_boost.cpp). */
namespace nfs3hp
{

/* On the race's clock, after the slipstream (surfaceFrame). */
void boostFrame(win32::WinApplication* app, int ticks);

/* How many slingshots the player has thrown, and the seconds left of the one
 * going (0 for none): the action slot's cues. */
unsigned boostSlingshots();
float boostSlingshotLeft();

/* How many perfect starts the player has made. */
unsigned boostPerfectStarts();

}  // namespace nfs3hp

#endif
