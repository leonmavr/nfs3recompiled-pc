#ifndef NFS3HP_NATIVE_VINYL_MENU_H_
#define NFS3HP_NATIVE_VINYL_MENU_H_

#include "native_frontend.h"
#include <cstdint>
#include <string>

namespace nfs3hp
{
namespace fe
{

/* Port: interactive Vinyl Studio panel under Effect on car1/car2.
 * Strictly gated by vinylsEnabled() (NFS_VINYLS=0 / off hides everything)
 * and disabled on cop cars. */
void vinylMenuCarFrame(Guest& guest, x86::reg32 menu, const std::string& carFolder, bool isCop);
bool vinylMenuIsOpen();
void openVinylMenu(Guest& guest);
void closeVinylMenu(bool apply);
void vinylMenuWheel(float dy, bool shift);
void vinylMenuRightClick();
bool vinylMenuHitSummary(Guest& guest, x86::reg32 menu);
void drawVinylMenu(Guest& guest, x86::reg32 menu);
void handleVinylMenuInput(Guest& guest, x86::reg32 menu, std::uint16_t key);

}  // namespace fe
}  // namespace nfs3hp

#endif
