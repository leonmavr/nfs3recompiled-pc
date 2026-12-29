#ifndef glide2x_H_
#define glide2x_H_

#include <x86.h>
#include <cpu.h>
#include <winapi/types.h>
#include <vector>
#include <lib/effectparticle.h>
#include <lib/overlay.h>
#include <memory>

namespace win32
{

class WinApplication;
class Library;
struct GrVertex;
class ThrashRenderer;

}

namespace win32 { namespace glide2x
{

extern Library* s_glide2xRegistry;

/* Called on the game thread after every buffer swap, with the guest context
 * held, so a game-specific layer can look at the game's state once a frame
 * without this one knowing anything about it.  One observer; null removes it. */
using SwapObserver = void (*)(WinApplication* app);
void setSwapObserver(SwapObserver observer);
/* The same moment, with the guest's registers: an observer that calls into
 * the game (below esp, every register put back after) does it here. */
using SwapGuestObserver = void (*)(WinApplication* app, x86::CPU& cpu);
void setSwapGuestObserver(SwapGuestObserver observer);

/* Where the game's picture sits inside the window, in window pixels, and the
 * size of the picture itself.  This is the letterbox rectangle the renderer
 * blits into, so it is what turns a touch on the screen into a pixel of the
 * game.  False while no Glide window is open. */
bool screenRect(int& x, int& y, int& w, int& h, int& pictureWidth, int& pictureHeight);
/* Port: what is drawn from now on is a car (on) or not (off) -- the road's
 * grain stays off the cars' paint (ThrashRenderer::setCarSurface). */
void carSurface(bool on);
/* Port: how wet the road is, 0 to 1 -- its darkening and its reflection
 * (ThrashRenderer::setWetRoad). */
void wetRoad(float wetness);
/* Port: whether the lights the game lays on a wet road are lit -- at night;
 * by day they are left out (ThrashRenderer::setWetLightsLit). */
void wetLightsLit(bool lit);
/* The race's colour grade: a tint, a saturation and a contrast, each 1 for
 * none (the native THRASH renderer's whole-picture pass, NFS_GRADE). */
/* Whether a race is being drawn (the haze and whole-picture pass are for it). */
void raceView(bool race);
/* How fast the first player goes, m/s (the motion blur; 0 for none), and how
 * hard the nitro burns, 0 to 1 (doubling the blur while it does). */
void motion(float speed, bool night = false, float nitro = 0.0f);
/* Port: this frame's particles of the port's own (native_particles.cpp), back
 * to front, the sparks last; false when the renderer cannot draw them (the
 * game's own are kept then). */
bool effectParticles(std::vector<EffectParticle>&& particles);
bool effectParticlesDrawn();
/* The same particles as the rear-view mirror has them, handed over as its view
 * begins: drawn over the mirror's own world, once that is drawn. */
bool mirrorParticles(std::vector<EffectParticle>&& particles);
/* The port's overlay over the race's finished frames (lib/overlay.h): from
 * the next frame on what to draw, null for nothing. */
void overlay(std::shared_ptr<const Overlay> overlay);
/* A layer of it for the next frame alone (lib/overlay.h, OverlayLayer), set
 * again each frame it is to be seen; false when there is no renderer to draw it. */
bool overlayFrame(int layer, std::shared_ptr<const Overlay> overlay);
/* The same within the frame being drawn: over what the game has drawn so far
 * and under what it draws next, so a menu's text and pointer stay on top. */
bool overlayInFrame(int layer, std::shared_ptr<const Overlay> overlay);
/* The last frame shown once more, with this overlay over it on the window, for
 * a game that draws no frame meanwhile; right after a swap, on its thread.
 * False when there is no renderer to do it. */
bool presentHeld(int layer, std::shared_ptr<const Overlay> overlay);
void colourGrade(float red, float green, float blue, float saturation, float contrast);
/* The player's headlights in the view (origin, direction, the car's up) and the
 * projection's scale and centre, for lighting what stands beside the road. */
void headlights(bool on, const float origin[3], const float direction[3], const float up[3], float scaleX, float scaleY,
                float centreX, float centreY);
/* The sun and up in the view, the projection, how dark the shadows of what
 * stands beside the road are (0 for none), and how strong the sun's glare is
 * (0 for none). */
void sunShadows(float strength, const float sun[3], const float up[3], float scaleX, float scaleY, float centreX,
                float centreY, float glare);
/* Port: glare RGB tint and smooth night-lift scaling by time of day. */
void sunGlareTint(float r, float g, float b);
void nightLiftScale(float scale);
/* Port: replace a loaded texture slot with a high-res RGBA8 image. */
void replaceTextureRGBA(x86::reg32 tmuAddress, int side, const std::vector<x86::reg8>& rgba);
/* Port: high-resolution 3-layer 2D parallax horizon backdrop pass. */
struct BackdropPass
{
    x86::reg32 afterBatch = 0;
    int trackId = -1;
    float matrix[9];
    float move[3];
    float proj[4];
    x86::reg32 clipMinX, clipMinY, clipMaxX, clipMaxY;
    float trackCenter[3];
    float trackRadius;
    float hrzRadius, hrzTop, hrzBottom, hrzRotTurn;
    float layerRadii[3];
    float layerHaze[3];
    float layerVertOffset[3];
    float lightDir[3];
    float sunColor[3];
    float ambientColor[3];
    float horizonSun[3], horizonSide[3], horizonOpp[3];
    float earthColor[3];
    float rimColor[3];
    float rimStrength;
    float fogDensity;
    float emissiveStrength;
    int emissiveLayerMask;
};
void drawBackdrop(const BackdropPass& pass);
/* Port: a view's sea (thrashwater.cpp), over its sky. */
struct SeaPass
{
    static constexpr int kFeet = 8;
    x86::reg32 afterBatch = 0;
    x86::reg32 clipMinX, clipMinY, clipMaxX, clipMaxY;
    float matrix[9], eye[3], proj[4];
    float height;                        // the waterline's
    float lightDir[3], sunColor[3], deep[3], shallow[3], foam[3];
    float zenith[3], horizonSun[3], horizonSide[3], horizonOpp[3];
    float feet[kFeet][4];                // waterfalls' feet: x, z of a stretch's two ends
    int footCount;
};
void drawSea(const SeaPass& pass);
/* Port: where the view's eye is in the world and the world's axes in the view (its matrix), for the falling water. */
void waterView(const float eye[3], const float axes[9]);
/* Port: the ways cars went through a stream, 8 at most: x, z of a stretch's two ends, the seconds since the car was
 * at each, how strong (0 to 1), nothing. */
void waterWakes(int count, const float (*wakes)[8]);
/* Port: a track's valleys of mist (props.txt, native_world_objects.cpp), 4 at most: x, z of its middle, half its length
 * and width, the way it lies (radians), its ground's height, how thick (a metre there), metres it thins by e over upwards. */
void mists(int count, const float (*mists)[8]);
/* What hides a track's things (ThrashRenderer::setOccluders). */
void occluders(const float* quads, int count);

/* The 3D trees' camera (ThrashRenderer::setModelCameraSource): a function the
 * renderer calls at the first tree card of each view, which reads that view's
 * matrix and move (a world point p is p M + T in it), the projection's scale
 * and centre, and Glide's depth at 1/w, offset + scale (1 - 1/w), as depth[0]
 * the scale and depth[1] the offset; false for none known. */
typedef bool (*ModelCameraSource)(float matrix[9], float move[3], float projection[4], float depth[2]);
void modelCameraSource(ModelCameraSource source);
/* A view's drawing begins: its camera is read again at its first tree card. */
void modelViewBegun();
/* A view's normalized Glide depth mapping (far, span), the main one's or the mirror's, so particles
 * reconstruct true view-space z from the depth buffer. */
void depthRange(float far, float span, bool mirror = false);

/* The world's own animated objects (assets/objects/objects.txt; native_world_objects.cpp
 * places them): each frame, the ones to draw -- their model's name, where they stand in
 * the game's world, the way their nose points, up, their scale -- and the race's seconds
 * for their animation.  ThrashRenderer::WorldObject's layout. */
struct WorldObject
{
    char name[48];
    float at[3], nose[3], up[3];
    float scale;
    float phase;   // >= 0: looping cycle offset 0..1; < 0: one-shot progress -(1 + t), t in 0..1
    /* A track's own (props.txt): its mesh is in metres and its axes are nose, up and across as they are; drawn as
     * far as `far` metres, in its own light, and faded into the haze by `fogMost` at most. */
    bool own = false;
    float across[3] = {};
    float far = 0.0f, fogMost = 1.0f;
    float light[3] = { 1.0f, 1.0f, 1.0f };
};
void worldObjects(const WorldObject* objects, int count, double seconds);

/* The camera's motion over the race's last tick, for the motion blur: a point
 * p in this view was at p R + T in the last tick's (R row-major); on false,
 * none known. */
void cameraMotion(bool known, const float R[9], const float T[3]);
/* The cars' paint effect (NFS_PAINT's: 0 gloss, 1 chrome, 2 matte, 3 iridescent,
 * 4 candy, 5 pearl), from the car screens' Effect row. */
void paint(int effect);
/* The paint of the car whose parts are drawn next: one of those, or -1 for the
 * one chosen (paint above).  An opponent's in a race (native_body.cpp). */
void carPaint(int effect);
/* Multi-layer projected decal vinyls (NFS_VINYLS). */
constexpr int kMaxVinylLayers = 128;
struct VinylLayer
{
    float pos[3] = {};
    float normal[3] = { 0.0f, 1.0f, 0.0f };
    float scale = 0.5f;
    float angle = 0.0f;       // radians
    float uvRect[4] = {};     // u0, v0, u1, v1 in vinyl-atlas.png
    float color[3] = { 1.0f, 1.0f, 1.0f };
    float aspect = 1.0f;      // original width / height
    bool tintable = false;
    bool strip = false;
    bool symmetry = true;
    bool mirrorX = false;
    bool flipY = false;
};

/* The vinyl stripe pattern of the car whose parts are drawn next (NFS_VINYLS). */
void carVinyl(int pattern);
/* Live vinyl style for the car selection menu (preview and apply). */
void vinylStyle(int pattern, float r, float g, float b, bool customColor, bool symmetry);
/* Projected decal layers for the car currently being drawn (0..kMaxVinylLayers). */
void vinylLayers(const VinylLayer* layers, int count);
/* Stages a companion RG8 primary-paint mask for the next texture upload to
 * `tmuAddress`, regardless of screen-fit mode (loading screens fit to 4:3). */
void pendingPaintMask(x86::reg32 tmuAddress, x86::reg32 size, std::vector<x86::reg8>&& rg);
/* Stages a car's HD texture (RGBA, side x side) to go up in place of the next
 * one uploaded to `tmuAddress` (native_car_skins.cpp). */
void pendingCarSkin(x86::reg32 tmuAddress, x86::reg32 side, std::vector<x86::reg8>&& rgba);
/* The world's up in the main view, for the height fog; on false, none known. */
void level(bool known, const float up[3]);
/* The lightning in night rain (native_lightning.cpp): the whole picture's flash,
 * the bolt's brightness and seed, and its line -- top x, y, foot x, y -- in the
 * picture's pixels, as the sun's glare is put. */
void lightning(float flash, float bolt, float seed, const float line[4]);
/* The EMP's flash (native_emp_gauge.cpp): how strong, 0 for none, and a seed
 * for the bands it tears, changed as it flickers. */
void empFlash(float flash, float seed);

/* The texture atlas: free texels, whole 256x256 tiles among them, and its size
 * in texels.  False while no Glide window is open. */
bool atlasFreeSpace(x86::reg32& freeTexels, x86::reg32& freeTiles, x86::reg32& totalTexels);

/* 4:3 in the middle of a wider picture: while on, everything the game draws is
 * squeezed sideways into the 4:3 rectangle centred on the picture, as it would
 * have been drawn on a 4:3 screen.  For a screen the game only knows how to
 * stretch.  No effect on a picture no wider than 4:3. */
void fitFourThree(bool on);
/* The frames go out unpaced while on (a race loading; Renderer::setUnpaced). */
void unpacedFrames(bool on);

/* While on, every triangle is narrowed by the same factor towards its own left
 * corner: a picture of its own, like a dialog's emblem, keeps its shape on a
 * wide screen while everything around it stays as the game stretched it. */
void squeezeToLeft(bool on);

/* The whole picture black, whatever clip window the game has set: the bars
 * beside a 4:3 rectangle, before it is drawn. */
void clearPicture(WinApplication* app, x86::CPU& cpu);

/* Texture atlas size for the next Glide window: 2048, what the game's own
 * textures were made for, or 4096 for a game layer that asks for more of them
 * at full size.  The renderer still takes 2048 where the GPU cannot do 4096. */
void setPreferredAtlasSize(x86::reg32 size);

/* The next Glide window draws through ThrashRenderer, the native THRASH
 * driver's own renderer, rather than the Voodoo2 emulated over an atlas.
 * Only for a game whose driver calls are all native: the generated driver
 * code would reach Glide functions ThrashRenderer does not stand behind. */
void useThrashRenderer(bool on);

/* Screen resolutions Glide never had: the ids a game layer puts in its
 * driver's mode table, and grSstWinOpen opens.  Above every
 * GR_RESOLUTION_* of Glide 2 and 3. */
static const x86::reg32 kResolution1280x720 = 0x80;
static const x86::reg32 kResolution1600x900 = 0x81;
static const x86::reg32 kResolution1920x1080 = 0x82;
/* Dynamic Fullscreen: a size the game layer works out from the screen it runs
 * on and sets (setDynamicResolution) before the window opens. */
static const x86::reg32 kResolutionDynamic = 0x83;
void setDynamicResolution(x86::reg32 width, x86::reg32 height);

/* A texture format Glide 2 never had: eight bits a channel, numbered as Glide 3
 * numbers it for the Voodoo 4 and 5 (GR_TEXFMT_ARGB_8888), each texel a
 * little-endian 0xAARRGGBB.  A game layer maps its driver's 32-bit format to
 * it, and the texels reach the atlas as they are.  Offered unless
 * NFS_TEXTURES32 is 0 (fullColourTextures). */
static const x86::reg32 kTexFmtArgb8888 = 0x12;
bool fullColourTextures();

/* grDrawTriangle for a native stand-in that builds the vertices itself (the
 * game's THRASH_drawtri): the same fitting, the same renderer.  Nothing when no
 * Glide window is open. */
void drawTriangle(const GrVertex* a, const GrVertex* b, const GrVertex* c);

/* grDrawLine for a native stand-in, likewise (the game's THRASH_drawline). */
void drawLine(const GrVertex* a, const GrVertex* b);

/* NFS_NATIVE_CHECK: while set, every triangle either path hands over is also
 * appended here, three vertices each, as the caller passed them; a line as its
 * two ends and the second again. */
void traceTriangles(std::vector<GrVertex>* trace);
/* Whether a trace is being taken: a check nested in another must not take it over. */
bool tracingTriangles();

/* Glide's state calls for a native stand-in (native_thrash.cpp), made straight
 * rather than through a guest call: the same functions voodoo2a reaches
 * through its table. */
namespace direct
{
void chromakeyValue(WinApplication* app, x86::CPU& cpu, x86::reg32 color);
void colorCombine(WinApplication* app, x86::CPU& cpu, x86::reg32 function, x86::reg32 factor, x86::reg32 local,
                  x86::reg32 other, x86::reg32 invert);
void alphaCombine(WinApplication* app, x86::CPU& cpu, x86::reg32 function, x86::reg32 factor, x86::reg32 local,
                  x86::reg32 other, x86::reg32 invert);
void alphaBlendFunction(WinApplication* app, x86::CPU& cpu, x86::reg32 rgbSource, x86::reg32 rgbDestination,
                        x86::reg32 alphaSource, x86::reg32 alphaDestination);
void cullMode(WinApplication* app, x86::CPU& cpu, x86::reg32 mode);
void texFilterMode(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu, x86::reg32 minification,
                   x86::reg32 magnification);
void ditherMode(WinApplication* app, x86::CPU& cpu, x86::reg32 mode);
void chromakeyMode(WinApplication* app, x86::CPU& cpu, x86::reg32 mode);
void alphaTestFunction(WinApplication* app, x86::CPU& cpu, x86::reg32 function);
void depthBufferMode(WinApplication* app, x86::CPU& cpu, x86::reg32 mode);
void depthBufferFunction(WinApplication* app, x86::CPU& cpu, x86::reg32 function);
void depthMask(WinApplication* app, x86::CPU& cpu, x86::reg32 mask);
void fogColorValue(WinApplication* app, x86::CPU& cpu, x86::reg32 colour);
void fogMode(WinApplication* app, x86::CPU& cpu, x86::reg32 mode);
void fogTable(WinApplication* app, x86::CPU& cpu, const x86::reg8* table);
void gammaCorrectionValue(WinApplication* app, x86::CPU& cpu, float gamma);
void depthBiasLevel(WinApplication* app, x86::CPU& cpu, x86::sreg16 bias);
void texMipMapMode(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu, x86::reg32 mode, x86::reg32 lodBlend);
void texCombine(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu, x86::reg32 rgbFunction, x86::reg32 rgbFactor,
                x86::reg32 alphaFunction, x86::reg32 alphaFactor, x86::reg32 rgbInvert, x86::reg32 alphaInvert);
void texClampMode(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu, x86::reg32 s, x86::reg32 t);
void texLodBiasValue(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu, float bias);
x86::reg32 texCalcMemRequired(WinApplication* app, x86::CPU& cpu, x86::reg32 smallLod, x86::reg32 largeLod,
                              x86::reg32 aspect, x86::reg32 format);
x86::reg32 texMinAddress(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu);
x86::reg32 texMaxAddress(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu);
/* `info`: the guest address of a GrTexInfo, as voodoo2a passes its records. */
void texSource(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu, x86::reg32 start, x86::reg32 evenOdd, x86::reg32 info);
void texDownloadMipMap(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu, x86::reg32 start, x86::reg32 evenOdd,
                       x86::reg32 info);
void texDownloadTable(WinApplication* app, x86::CPU& cpu, x86::reg32 tmu, x86::reg32 type, x86::reg32 data);
void renderBuffer(WinApplication* app, x86::CPU& cpu, x86::reg32 buffer);
void bufferClear(WinApplication* app, x86::CPU& cpu, x86::reg32 colour, x86::reg8 alpha, x86::reg16 depth);
void bufferSwap(WinApplication* app, x86::CPU& cpu, x86::reg32 interval);
x86::sreg32 bufferNumPending(WinApplication* app, x86::CPU& cpu);
x86::reg32 sstStatus(WinApplication* app, x86::CPU& cpu);
x86::reg32 sstVRetraceOn(WinApplication* app, x86::CPU& cpu);
void sstIdle(WinApplication* app, x86::CPU& cpu);
void sstIsBusy(WinApplication* app, x86::CPU& cpu);
void clipWindow(WinApplication* app, x86::CPU& cpu, x86::reg32 minX, x86::reg32 minY, x86::reg32 maxX, x86::reg32 maxY);
/* `info` and `data`: guest addresses. */
x86::reg32 lfbLock(WinApplication* app, x86::CPU& cpu, x86::reg32 type, x86::reg32 buffer, x86::reg32 writeMode,
                   x86::reg32 origin, x86::reg32 pixelPipeline, x86::reg32 info);
x86::reg32 lfbUnlock(WinApplication* app, x86::CPU& cpu, x86::reg32 type, x86::reg32 buffer);
x86::reg32 lfbReadRegion(WinApplication* app, x86::CPU& cpu, x86::reg32 buffer, x86::reg32 x, x86::reg32 y,
                         x86::reg32 width, x86::reg32 height, x86::reg32 stride, x86::reg32 data);
/* THRASH_treset: the renderer gives up every texture (ThrashRenderer). */
void resetTextures();
/* The ThrashRenderer, when a triangle may go to it as it is -- drawn by it,
 * not traced, not narrowed or fitted to the screen -- and so straight from
 * the game's vertices (ThrashRenderer::drawCorners); null otherwise. */
ThrashRenderer* thrashRenderer();
x86::reg32 sstControl(WinApplication* app, x86::CPU& cpu, x86::reg32 code);
}

}}

#endif
