#ifndef NFS3HP_NATIVE_VINYL_MENU_H_
#define NFS3HP_NATIVE_VINYL_MENU_H_

#include "native_frontend.h"
#include <cstdint>
#include <string>

namespace nfs3hp
{
namespace fe
{

/* Port: the vinyl editor of car1/car2, opened from their Vinyl row.  While it
 * is open it has the screen to itself: the game's own rows are not drawn, the
 * car stands to the left and the editor is a panel on the right.
 * Strictly gated by vinylsEnabled() (NFS_VINYLS=0 / off hides everything)
 * and disabled on cop cars. */
void vinylMenuCarFrame(Guest& guest, x86::reg32 menu, const std::string& carFolder, bool isCop);
bool vinylMenuIsOpen();
/* Whether the car is the editor's to place: open, or the car on its way back. */
bool vinylMenuHasCar();
/* Whether the editor hides this item of the screen (drawItems): the buttons,
 * lists and car name; the pictures, the title and the car stay. */
bool vinylMenuHidesItem(Guest& guest, x86::reg32 item);
/* Whether `item` is the car and Ctrl has the mouse turning it: drawn as the
 * selected item then, for the game's own drag of it (sub_4667d0). */
bool vinylMenuTurnsCar(Guest& guest, x86::reg32 item);
void openVinylMenu(Guest& guest);
void closeVinylMenu(Guest& guest);
/* The car screen is being left: closed, title and car put back at once. */
void leaveVinylMenu(Guest& guest);
void vinylMenuWheel(float dy, bool shift);
void vinylMenuRightClick();
bool vinylMenuHitSummary(Guest& guest, x86::reg32 menu);
void drawVinylMenu(Guest& guest, x86::reg32 menu);
void handleVinylMenuInput(Guest& guest, x86::reg32 menu, std::uint16_t key);

}  // namespace fe
}  // namespace nfs3hp

#endif
