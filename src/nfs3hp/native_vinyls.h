#ifndef NFS3HP_NATIVE_VINYLS_H_
#define NFS3HP_NATIVE_VINYLS_H_

#include <cpu.h>
#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace win32 { class WinApplication; }

namespace nfs3hp
{

/* Experimental car vinyl system (NFS_VINYLS):
 *   - Procedural stripes (fallback when no decal layers placed or via CLI)
 *   - Multi-layer 3D projected RGBA PNG decals from assets/vinyls/
 *
 * Switch semantics:
 *   NFS_VINYLS=0 / off / false : completely disabled (no masks, no shader pass, no menu row).
 *   NFS_VINYLS unset / 1 / on  : enabled, menu chooses vinyls for regular player cars only.
 *   NFS_VINYLS=<pat>[:<col>[:sym|asym]] : enabled, pre-selects procedural style for all cars.
 *   NFS_VINYLS_TEST_DEMO=1     : seeds showcase projected decals on regular cars. */
bool vinylsEnabled();
int vinylPatternSetting();
bool vinylApplyToAll();

struct VinylStyle
{
    int pattern = 0;      // 0 None, 1 Twin Stripes, 2 Offset Stripe, 3 Side Stripes (CLI also supports 4..8)
    int colorIndex = 0;   // 0..7 preset palette index
    bool symmetry = true; // true = mirrored across x=0, false = single/asymmetric side
};

struct VinylCatalogEntry
{
    std::string id;
    std::string name;
    std::string category; // "strip", "mono", "color"
    bool tintable = false;
    bool strip = false;
    float uvRect[4] = {};
    float aspect = 1.0f;
};

struct PlacedVinyl
{
    int catalogIndex = 0;
    float pos[3] = { 0.0f, 0.25f, 0.0f };
    float normal[3] = { 0.0f, 1.0f, 0.0f };
    float scale = 0.55f;
    float angle = 0.0f;   // radians
    float color[3] = { 0.94f, 0.94f, 0.92f };   // any colour, 0 to 1 (used when the catalog entry is tintable)
    bool symmetry = true;
    bool mirrorX = false; // horizontal flip
    bool flipY = false;   // vertical upside-down flip
};

constexpr int kVinylMenuDesignCount = 4;   // legacy procedural None + 3 stripe designs
constexpr int kVinylColorCount = 8;

const char* vinylDesignName(int pattern);
const char* vinylColorName(int colorIndex);
void vinylColorRgb(int colorIndex, float (&rgb)[3]);

/* Projected decal catalog loaded lazily from assets/vinyls/manifest.txt. */
const std::vector<VinylCatalogEntry>& vinylCatalog();
int findVinylCatalogIndex(const char* id);

/* Per-car decal layers & cop car exclusion. */
void setCurrentVinylCar(const std::string& folder, bool isCop);
bool currentVinylCarIsCop();
const std::string& currentVinylCarFolder();
const std::vector<PlacedVinyl>& currentCarVinylLayers();
void setVinylGhostPreview(const PlacedVinyl* ghost);
bool addCarVinylLayer(const PlacedVinyl& layer);
bool removeCarVinylLayerAt(const float pos[3], const float normal[3]);
/* The car's vinyls as they were before the last change (a decal placed or
 * removed, all cleared, a set loaded), up to kUndoSteps back. */
bool undoCarVinyls();
bool canUndoCarVinyls();
void clearCarVinylLayers();

/* Vinyl sets: a car's decals kept as a text file, `vinyls/<name>.vinyl` beside
 * nfs3hp.ini, to load on any car and in any game after.  Decals are named by
 * their catalog id and placed in shares of the car's size, so a set fits
 * whatever car it is loaded on. */
constexpr std::size_t kVinylSetNameLength = 20;
bool vinylSetNameChar(char c);
std::vector<std::string> vinylSetNames();
bool vinylSetExists(const std::string& name);
bool saveVinylSet(const std::string& name);
/* False, the car's vinyls as they were, where the file cannot be read;
 * `skipped` counts its decals that are not in the catalog (or do not fit). */
bool loadVinylSet(const std::string& name, int& skipped);

/* 3D surface raycast / triangle hit test against the showroom car at 640x480 menu point. */
bool pickCarSurfaceAtMenuPoint(win32::WinApplication* app, float menuX, float menuY,
                               float hitPos[3], float hitNormal[3]);

VinylStyle vinylCommitted();
VinylStyle vinylActive();
void setVinylPreview(const VinylStyle& style);
void clearVinylPreview();
void commitVinyl(const VinylStyle& style);
void syncVinylToRenderer();

/* Called at the top of sub_49cd00 (tools/apply_vinyls.py) to capture the
 * per-texel primary-paint mask (1 <= alpha < 0x80) and normalized panel-line
 * shading from 32-bit car00.tga before it is reduced to 16-bit ARGB1555. */
void noteCarPaintMask(win32::WinApplication* app, x86::CPU& cpu);

/* Matches a pending mask captured in sub_49cd00 against a THRASH_tupdate
 * texels pointer.  Returns true and moves out the RG8 buffer on match. */
bool takePendingCarPaintMask(x86::reg32 texels, x86::reg32& side, std::vector<x86::reg8>& rg);

/* Called from bodyMotionPart (sub_49de20) to set the car's vinyls and
 * register normalized car-local vertex coordinates for body parts. */
void noteCarPartVinyl(win32::WinApplication* app, x86::reg32 fce, x86::reg32 part,
                      int carSlot, bool isCop = false);

/* Looks up normalized car-local coordinates for a vertex address (screen
 * vertex array or clipped fan buffer 0x7cdbb0).  Writes {0,0,0,0} and returns
 * false if the vertex does not belong to a registered car body part. */
bool carLocalPos(x86::reg32 vertex, std::int16_t out[4]);

/* Temporary clipped-fan coordinates written by clipPolygonNative around its
 * THRASH_drawtrifan call (0x7cdbb0). */
void setClippedCarVinyl(const std::int16_t (*coords)[4], std::size_t count);
void clearClippedCarVinyl();
bool hasClippedCarVinyl(x86::reg32 vertex);

/* Called once per frame in carVerticesDone(). */
void carVinylsDone();

}  // namespace nfs3hp

#endif
