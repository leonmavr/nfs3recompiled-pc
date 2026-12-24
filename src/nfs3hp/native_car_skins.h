#ifndef NFS3HP_NATIVE_CAR_SKINS_H_
#define NFS3HP_NATIVE_CAR_SKINS_H_

#include <cpu.h>
#include <vector>

namespace win32 { class WinApplication; }

namespace nfs3hp
{

/* A car's texture at the size it was drawn (NFS_CAR_SKINS, on), in place of the
 * 256 x 256 the game makes of car00.tga: gamedata/carmodel/<car>/car00-hd.png,
 * the same picture bigger (a square power of two up to 4096), beside the
 * car00.tga it stands for.  TECHNICAL.md, "A car's texture in HD".
 *
 * noteCarSkin is asked at the top of sub_49cd00 (from noteCarPaintMask), which
 * makes the game's own texels of the archive's picture; takeCarSkin as those
 * texels are uploaded (THRASH_tupdate): RGBA, painted, top row first as the
 * game's.  False for a car with no such picture. */
void noteCarSkin(win32::WinApplication* app, x86::CPU& cpu);
bool takeCarSkin(x86::reg32 texels, x86::reg32& side, std::vector<x86::reg8>& rgba);

}  // namespace nfs3hp

#endif
