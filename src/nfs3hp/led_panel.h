#ifndef NFS3HP_LED_PANEL_H
#define NFS3HP_LED_PANEL_H

#include <lib/overlay.h>
#include <memory>

/* Port: a panel of round lamps that spells text, drawn with the port's overlay
 * (lib/overlay.h).  Its pictures are worked out in code (no asset): the start's
 * countdown shows 3, 2, 1, GO on it (native_countdown.cpp).
 *
 * This file knows nothing of the game: what is lit, how bright and where are
 * the caller's. */
namespace nfs3hp
{
namespace led
{

/* What the panel shows in one frame. */
struct PanelState
{
    const char* text = "";       // A to Z, 0 to 9, space, '!' and '-'; centred, cut at the panel's sides
    float glow = 0.0f;           // 0 to 1: the text's flare over its steady light
    const char* cooling = "";    // the text just put out...
    float coolingLevel = 0.0f;   // ...and what is left of its light, 1 to 0
    float opacity = 1.0f;        // the whole panel's
};

/* The pictures, premultiplied RGBA: made once.  A tenth of a second or two of work:
 * not for the game's own thread in a race. */
std::shared_ptr<const OverlayArt> makePanelArt();

/* A frame of it, its centre at (centreX, centreY), HUD units, `scale` times its size. */
std::shared_ptr<Overlay> drawPanel(std::shared_ptr<const OverlayArt> art, const PanelState& state, float centreX,
                                   float centreY, float scale);

}  // namespace led
}  // namespace nfs3hp

#endif
