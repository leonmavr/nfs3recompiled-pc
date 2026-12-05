#ifndef NFS3HP_NATIVE_ACTIONS_H_
#define NFS3HP_NATIVE_ACTIONS_H_

#include <nfs3hp.h>

/* Port: what the player's car is doing that the HUD's action slot shows
 * (native_actions.cpp): one action at a time, the last one to start. */
namespace nfs3hp
{

enum ActionKind
{
    ActionNone = -1,
    ActionSlipstream = 0,
    ActionDrift,
    ActionAir,
    ActionNearMiss,
    ActionPerfectStart,
    ActionSlingshot,
    ActionCount
};

/* The action to show and the number of its start (a new number each time an
 * action starts, or an event such as a near miss comes again). */
struct ActionNow
{
    ActionKind kind = ActionNone;
    unsigned start = 0;
    float seconds = 0.0f;   // how long it has been going: a slipstream, a drift, air; 0 for an event
};

/* Once a frame (from slipstreamTick): `dt` the race clock's seconds since the
 * last frame (0 in a pause), `restart` a new race. */
ActionNow actionTick(win32::WinApplication* app, float dt, bool restart);

}  // namespace nfs3hp

#endif
