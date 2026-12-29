#ifndef LIB_THRASHRENDERER_H_
#define LIB_THRASHRENDERER_H_

#include <lib/gliderenderer.h>
#include <lib/effectparticle.h>
#include <lib/overlay.h>
#include <atomic>
#include <cstdint>
#include <memory>
#include <string>
#include <array>
#include <unordered_map>
#include <vector>

namespace win32
{

constexpr int kMaxThrashVinylLayers = 128;
constexpr int kVinylDataTexWidth = 256; // holds up to 128 placed + 1 live ghost preview
struct ThrashVinylLayer
{
    float pos[3] = {};
    float normal[3] = { 0.0f, 1.0f, 0.0f };
    float scale = 0.5f;
    float angle = 0.0f;
    float uvRect[4] = {};
    float color[3] = { 1.0f, 1.0f, 1.0f };
    float aspect = 1.0f;
    bool tintable = false;
    bool strip = false;
    bool symmetry = true;
    bool mirrorX = false;
    bool flipY = false;
};

/* 40 bytes: position and Glide's depth, the colour, s/w, t/w and 1/w, the
 * colour and alpha combine factors (0 or 1), facing and fogged, and normalized
 * car-local coordinates for procedural vinyl projection (NFS_VINYLS). */
struct ThrashVertex
{
    float           x, y, z;
    x86::reg32      color;
    float           u, v, oow;
    x86::reg8       combine[4];
    std::int16_t    carPos[4];
};
static_assert(sizeof(ThrashVertex) == 40, "the attribute offsets in thrashrenderer.cpp assume this layout");

struct ThrashDraw;

/* NFS_SPRITE_TRACE: the frame being drawn, and whether it drew anything the
 * trace flagged (a sprite over the view, a turned quad with no alpha to cut it
 * out).  The renderer's present() keeps the frames that did, as pictures beside
 * the trace, so that a line of it can be *seen*. */
extern bool traceFrameInteresting;
extern x86::reg32 traceFrameNumber;

/* The native THRASH driver's renderer: what the game draws through voodoo2a,
 * straight to OpenGL ES, with nothing of the Voodoo2 emulated under it.
 *
 * GlideRenderer keeps every texture in one atlas, as the Voodoo2 kept them in
 * its texture memory, and its shader filters, wraps and clamps each texel by
 * hand, four fetches a pixel, so neighbouring tiles never bleed into each
 * other.  Here each of the game's textures is a texture of OpenGL's, with the
 * mipmap chain the game supplies, and the GPU does all of that in one fetch.
 * Only a texture drawn with a chroma key is still filtered by hand: the
 * Voodoo2 keyed texels out before filtering, which no GPU filter does.
 *
 * Everything else -- the batching, the GL thread, the fog table, the 16-bit
 * depth steps, the clip window, the far texture coordinates brought back -- is
 * GlideRenderer's, so the picture is the same up to how a GPU rounds its
 * bilinear weights.  NFS_THRASH_GL=0 draws through GlideRenderer instead. */
class ThrashRenderer: public GlideBackend
{
public:
    explicit ThrashRenderer(Renderer* renderer);
    ~ThrashRenderer();

    void clear(x86::reg32 color) override;
    void swap() override;
    void render(x86::reg32 buffer) override;
    void atlasFreeSpace(x86::reg32& texels, x86::reg32& wholeTiles, x86::reg32& total) const override;
    x86::reg32 getTextureMemSize(x86::reg32 tmu, x86::reg32 largeMipmapSize, TextureFormat format) override;
    void setZWrite(bool enable) override;
    void setZTest(bool enable) override;
    void setDepthAlways(bool always) override;
    void setAlphaBlendDst(AlphaBlend method) override;
    void setDither(bool enable) override;
    void setCullMode(x86::reg32 mode) override;
    void setChromakeyMode(bool enable) override;
    /* Port: what is drawn is a car's body, which the ground's grain leaves
     * alone (glide2x::carSurface, from the car's mesh in native_vertices.cpp). */
    void setCarSurface(bool car);
    /* The paint of the car whose parts are drawn now (glide2x::carPaint): one
     * of m_paint's, or -1 for the one chosen in the menus. */
    void setCarPaint(int paint);
    /* Port: procedural & projected decal car vinyls (glide2x::carVinyl / vinylLayers, NFS_VINYLS). */
    void setCarVinyl(int pattern);
    void setVinylStyle(int pattern, float r, float g, float b, bool customColor, bool symmetry);
    void setVinylLayers(const ThrashVinylLayer* layers, int count);
    void setPendingPaintMask(x86::reg32 tmuAddress, x86::reg32 size, std::vector<x86::reg8>&& rg);
    /* A car's HD texture for the next upload to `tmuAddress`, in place of the game's. */
    void setPendingSkin(x86::reg32 tmuAddress, x86::reg32 side, std::vector<x86::reg8>&& rgba);
    bool vinylsEnabled() const { return m_vinylsEnabled; }
    /* Port: whether the texture selected is a car's shadow, which
     * native_thrash.cpp stretches away from the sun. */
    bool drawingShadow() const { return m_textureShadow; }
    // glw4, the lamps' streak on a wet road (the port's softening knows it).
    bool drawingWetStreak() const { return m_textureWetStreak; }
    // A lamp's glow (the port's softening knows it); native_thrash.cpp leaves
    // the ones the game lays on a wet road by day out.
    bool drawingLight() const { return m_textureLight; }
    /* Port: how wet the road is (0 dry to 1), from the frame on; the GL
     * thread's reflection of the last frame is taken while it is above 0. */
    void setWetRoad(float wetness) { m_wetness = wetness; }
    /* Port: whether the lights on a wet road (glw4 and its 4444 kin, the
     * textures flagged wetStreak) are drawn; false by day, when no lamp is lit
     * to make them. */
    void setWetLightsLit(bool lit) { m_wetLightsLit = lit; }
    /* The race's colour grade (glide2x::colourGrade): a tint, a saturation and
     * a contrast, each 1 for none; the picture before its HUD is graded. */
    /* The player's headlights in the view, and the projection (glide2x::headlights). */
    void setHeadlights(bool on, const float origin[3], const float direction[3], const float up[3], float scaleX,
                       float scaleY, float centreX, float centreY)
    {
        for (int k = 0; k < 3; ++k)
            m_head[11 + k] = up[k];
        m_head[0] = on ? 1.0f : 0.0f;
        for (int k = 0; k < 3; ++k)
        {
            m_head[1 + k] = origin[k];
            m_head[4 + k] = direction[k];
        }
        m_head[7] = scaleX; m_head[8] = scaleY; m_head[9] = centreX; m_head[10] = centreY;
    }
    /* The sun in the view for the shadows of what stands by the road (glide2x::sunShadows). */
    void setSunShadows(float strength, const float sun[3], const float up[3], float scaleX, float scaleY,
                       float centreX, float centreY, float glare)
    {
        m_sun[0] = strength;
        m_sun[11] = glare;
        for (int k = 0; k < 3; ++k)
        {
            m_sun[1 + k] = sun[k];
            m_sun[8 + k] = up[k];
        }
        m_sun[4] = scaleX; m_sun[5] = scaleY; m_sun[6] = centreX; m_sun[7] = centreY;
    }
    /* Port: warm/cool tint of the sun's glare by time of day (glide2x::sunGlareTint). */
    void setGlareTint(float r, float g, float b)
    {
        m_glareTint[0] = r; m_glareTint[1] = g; m_glareTint[2] = b;
    }
    /* Port: replaces a loaded texture slot with a high-resolution RGBA8 image
     * (e.g. procedural sun/moon sky asset). */
    void replaceTextureRGBA(x86::reg32 tmuAddress, int side, const std::vector<x86::reg8>& rgba);
    /* Port: smooth scale for the night-lift gamma across twilight (0..1). */
    void setNightLiftScale(float scale) { m_nightLiftScale = scale; }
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
    static constexpr int kMists = 4;
    void setMists(int count, const float (*mists)[8])
    {
        m_mistCount = count < 0 ? 0 : count > kMists ? kMists : count;
        std::copy(&mists[0][0], &mists[0][0] + m_mistCount * 8, &m_mists[0][0]);
    }
    void setWaterView(const float eye[3], const float axes[9])
    {
        for (int k = 0; k < 3; ++k)
            m_waterView[k] = eye[k];
        for (int k = 0; k < 9; ++k)
            m_waterView[3 + k] = axes[k];
    }
    /* Cars' ways through a stream (glide2x::waterWakes). */
    static constexpr int kWakes = 8;
    void setWakes(int count, const float (*wakes)[8])
    {
        m_wakeCount = count < 0 ? 0 : count > kWakes ? kWakes : count;
        for (int i = 0; i < m_wakeCount; ++i)
            for (int k = 0; k < 8; ++k)
                m_wakes[i][k] = wakes[i][k];
    }
    /* Port: an overlay drawn at this point of the frame (glide2x::overlayInFrame),
     * with the textures of its layer. */
    struct InFrameOverlay
    {
        x86::reg32 afterBatch = 0;
        int layer = 0;
        std::shared_ptr<const Overlay> overlay;
    };
    void drawOverlayInFrame(std::shared_ptr<const Overlay> overlay, int layer);
    /* Port: the frame of the last swap shown again, the overlay over it on the
     * window (glide2x::presentHeld). */
    void presentHeld(std::shared_ptr<const Overlay> overlay, int layer);
    /* The camera's motion over the last tick (glide2x::cameraMotion): R, T and
     * whether they are known, for the motion blur. */
    void setCameraMotion(bool known, const float R[9], const float T[3])
    {
        m_camera[12] = known ? 1.0f : 0.0f;
        for (int k = 0; k < 9; ++k)
            m_camera[k] = R[k];
        for (int k = 0; k < 3; ++k)
            m_camera[9 + k] = T[k];
    }
    /* The cars' paint effect, as the car screens' Effect row chooses it
     * (glide2x::paint): one of m_paint's. */
    void setPaint(int paint) { m_paintWanted = paint; }
    /* The world's up in the main view, for the height fog (glide2x::level). */
    void setLevel(bool known, const float up[3])
    {
        m_level[3] = known ? 1.0f : 0.0f;
        for (int k = 0; k < 3; ++k)
            m_level[k] = up[k];
    }
    /* The lightning in night rain (glide2x::lightning): the flash on the whole
     * picture, the bolt's brightness (0 for none), its seed, and its line --
     * top x, y, foot x, y -- in the picture's pixels. */
    void setLightning(float flash, float bolt, float seed, const float line[4])
    {
        m_lightning[0] = flash;
        m_lightning[1] = bolt;
        m_lightning[2] = seed;
        for (int k = 0; k < 4; ++k)
            m_lightning[3 + k] = line[k];
    }
    /* The EMP's flash (glide2x::empFlash): its strength, 0 for none, and the
     * seed of the bands it tears. */
    void setEmpFlash(float flash, float seed)
    {
        m_emp[0] = flash;
        m_emp[1] = seed;
    }
    /* Whether a race is being drawn (glide2x::raceView): the haze and the
     * whole-picture pass are for it alone, never the menus. */
    void setRaceView(bool race)
    {
        m_raceView = race;
        if (!race)
            m_particles.reset();   // none left over for the next race's first frame
    }
    /* How fast the first player goes, m/s (glide2x::motion): the motion blur's. */
    /* `nitro`, 0 to 1: how hard the bottle burns, doubling the motion blur's
     * strength while it does (a night race has none to double). */
    void setMotion(float speed, bool night, float nitro = 0.0f)
    {
        m_speed = speed;
        m_night = night;
        m_nitro = nitro;
    }
    /* The main view's Glide depth mapping (far = (offset+scale)*glide/65536,
     * span = scale*glide/65536), for reconstructing true z from m_postDepth;
     * and the mirror's, from m_mirrorDepth. */
    void setDepthRange(float far, float span, bool mirror)
    {
        float (&range)[2] = mirror ? m_mirrorRange : m_depthRange;
        range[0] = far;
        range[1] = span;
    }
    /* The port's own particles for this frame (glide2x::effectParticles). */
    void setParticles(std::vector<EffectParticle>&& particles)
    {
        m_particles = std::make_shared<const std::vector<EffectParticle>>(std::move(particles));
    }
    /* The rear-view mirror's (glide2x::mirrorParticles), as its view begins: the
     * main view's pass is over by the time the mirror's world is drawn, so they
     * have one of their own (drawMirrorParticles). */
    void setMirrorParticles(std::vector<EffectParticle>&& particles);
    // Whether the whole-picture pass is on to draw them (initPost).
    bool particlesDrawn() const { return m_particlesOn; }
    /* The port's overlay (glide2x::overlay): what the race's frames show from
     * the next on, over the HUD (drawOverlay), a layer at a time; a layer set
     * `oneFrame` is shown by the next frame only, and must be set again for
     * the one after (the minimap, made as the HUD is drawn). */
    void setOverlay(std::shared_ptr<const Overlay> overlay, int layer = OverlayNowPlaying, bool oneFrame = false)
    {
        if (layer < 0 || layer >= OverlayLayerCount)
            return;
        m_overlays[std::size_t(layer)] = std::move(overlay);
        m_overlayOneFrame[std::size_t(layer)] = oneFrame;
    }
    /* Port: the camera of the view drawn now, for the 3D models that stand in
     * for some of the game's flat trees (thrashmodels.cpp): the view's 3x3
     * matrix and move (a world point p is p M + T in the view, M row-major),
     * the projection's scale and centre (what sub_4bf4c0 uses), and a
     * vertex's depth for Glide from its 1/w, offset + scale (1 - 1/w)
     * (polygonDepth's, times voodoo2a's z to ooz).  Read from `source`
     * (glide2x::modelCameraSource) at the first tree card of each view
     * (modelViewBegun); a view with none known draws the game's trees. */
    typedef bool (*ModelCameraSource)(float matrix[9], float move[3], float projection[4], float depth[2]);
    static void setModelCameraSource(ModelCameraSource source);
    /* The world's own objects (assets/objects/objects.txt), animated: each frame,
     * the ones to draw -- their model's name, where they stand (the game's
     * world), the way their nose points and up, their scale -- and the race's
     * seconds, for their animation.  Drawn in each view (drawWorldExtras). */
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
    void setWorldObjects(const WorldObject* objects, int count, double seconds);
    /* What hides them: quads of the world, four corners each (x y z), a little inside of what is drawn.  Kept until the next. */
    void setOccluders(const float* quads, int count);
    void modelViewBegun();
    void setModelView(const float matrix[9], const float move[3], float scaleX, float scaleY, float centreX,
                      float centreY, float depthScale, float depthOffset);
    void setColourGrade(float red, float green, float blue, float saturation, float contrast)
    {
        m_grade[0] = red; m_grade[1] = green; m_grade[2] = blue; m_grade[3] = saturation; m_grade[4] = contrast;
    }
    void setTexClampMode(bool wrapS, bool wrapT) override;
    void setChromakeyValue(x86::reg32 color) override;
    void setClipWindow(x86::reg32 minX, x86::reg32 minY, x86::reg32 maxX, x86::reg32 maxY) override;
    void setGamma(float correction) override;
    void setColorFactor(float colorFactor) override;
    void setAlphaFactor(float alphaFactor) override;
    void setFogMode(x86::reg32 mode) override;
    void setFogColor(x86::reg32 color) override;
    void setFogTable(const x86::reg8* table) override;
    void setAlphaTestRef(x86::reg32 value) override;
    void setTexture(x86::reg32 tmu, x86::reg32 address) override;
    void setTextureData(x86::reg32 tmu, x86::reg32 address, const void* data,
                        x86::reg32 largeMipmap, x86::reg32 smallMimmap, TextureFormat format) override;
    // setTextureData's work (NFS_PERF_TRACE times it).
    /* GL thread: a texture's companion paint mask (RG8), or none of it any more. */
    void uploadPaintMask(x86::reg32 index, x86::reg32 size, bool has, const std::vector<x86::reg8>& maskRG);
    void uploadTexture(x86::reg32 tmu, x86::reg32 address, const void* data, x86::reg32 largeMipmap,
                       x86::reg32 smallMipmap, TextureFormat format);
    void drawTriangle(const GrVertex* a, const GrVertex* b, const GrVertex* c) override;
    void resetTextures() override;

    /* A triangle's corner as the native THRASH driver hands it over, worked
     * out straight from the game's vertex (nfs3hp::thrashCorner): what
     * drawTriangle keeps of a GrVertex, the colour already as bytes,
     * r | g << 8 | b << 16 | a << 24. */
    struct Corner
    {
        float x, y, ooz, oow, sow, tow;
        x86::reg32 color;
    };
    void drawCorners(const Corner& a, const Corner& b, const Corner& c);

    /* The native driver's way in, without a Corner between: room for one
     * triangle in the batch, which the caller fills -- x, y, z (Glide's ooz),
     * color, u and v (s/w, t/w) and oow -- and then hands to finishTriangle,
     * which brings far texture coordinates back and marks the three as
     * drawCorners does.  Nothing else may be drawn in between. */
    ThrashVertex* reserveTriangle()
    {
        if (m_vertexCount + 3 > s_maxVertices)
            renderPending();
        return m_vertices + m_vertexCount;
    }
    void finishTriangle(ThrashVertex* corners);

    static const x86::reg32 s_maxVertices = 128000;

private:
    /* One batch: the state it is drawn with, and the triangles up to `end`. */
    struct Batch
    {
        x86::reg32 end;
        x86::reg32 texture;     // index into m_glTextures on the GL thread
        x86::reg32 levels;      // its mipmap levels, for the hand-filtered chroma key
        int format;             // 0 RGBA8, 1 565, 2 1555, 3 4444: how the chroma key compares
        bool wrapS, wrapT;
        bool zTest, zTestAlways, zBuffer, alphaBlend, cull, chromaKey;
        x86::reg32 chromaKeyColor;   // the key it is cut out by: each sheet has its own
        float alphaRef;              // and what it is cut out at, which each material sets too
        x86::reg32 cullMode;
        x86::reg32 clipMinX, clipMinY, clipMaxX, clipMaxY;
        float gamma;
        int fogTable;
        bool detail;            // the ground's grain over it (initGl)
        bool surface;           // the rest of the world: its own, fainter grain (initGl)
        bool sharpen;           // drawn in the world: magnified bicubic (initGl)
        bool flat = false;      // a menu's flat picture or lettering, drawn larger than it is (markFlat)
        bool carShine;          // a car's reflection pass, shaped by its facing (initGl)
        bool headlit;           // lit by the player's headlights in the shader (initGl)
        bool car;               // a car's or an effect's: casts no object shadow (postProcess's shadows)
        bool carBody = false;   // a car's own surface (setCarSurface): 0 into the picture's alpha
        int paint = -1;         // that car's paint effect (setCarPaint), -1 the one chosen (m_paint)
        int vinyl = 0;          // that car's vinyl pattern (setCarVinyl, NFS_VINYLS), 0 none
        bool vinylSymmetry = true;
        bool vinylCustomColor = false;
        float vinylColor[3] = { 0.94f, 0.94f, 0.92f };
        int vinylLayerSet = -1; // index into ThrashDraw::vinylLayerSets, -1 none
        int vinylLayerCount = 0;
        bool hasPaintMask = false; // companion RG8 paintable/seam mask available for batch.texture
        float bodyLuma = 0.5f;  // average luminance of primary paintable texels for auto vinyl contrast
        bool decal;             // a car's shadow on the road: no depth, the road's alpha kept
        bool light;             // a lamp's glow: drawn into the light layer too (initPost)
        bool wetLight = false;  // a light on a wet road (glw4, the 4444 strip): never the HUD's start
        bool pool = false;      // the projected headlights' pool (glw2): never masked by leaves
        bool skid = false;      // one of the four tyre-mark shapes (skidPicture): never masked by leaves
        bool sign = false;      // a road sign's (recogniseSign): u_retro
        bool glass = false;     // a window's glass (the texture pack's glass.txt): u_glass
        int water = 0;          // water (thrashrenderer.cpp's water::Kind): u_waterKind
        bool leaves = false;    // a road picture with fallen leaves (the pack's leaves.txt): its leaves over the lines
        /* A quad or two that covers a quarter of the view and more: a sprite
         * drawn over the view, never a piece of the track.  NFS_SPRITE_TRACE
         * logs it, NFS_TEXTURE_DUMP saves its picture (flush, draw). */
        bool suspicious = false;
        /* A car's shadow with NFS_CAR_SHADOW=off: in the list, not in the
         * picture. */
        bool skipDraw = false;
        /* How bright the picture is, 0 to 1: for the sprite trace. */
        float textureMean = 0.0f;
    };
    friend struct ThrashDraw;

    /* A texture of the game's, as the game thread knows it: the index of its
     * GL texture, its size and levels, and the render pass it was last
     * selected in. */
    struct Texture
    {
        x86::reg32 index;
        x86::reg32 size;
        x86::reg32 levels;
        x86::reg32 useStamp;
        int format;
        bool shadow;            // a car's shadow (the port's softening, thrashrenderer.cpp)
        bool light;             // a lamp's glow, glw0 or glw3 (the light layer, thrashrenderer.cpp)
        bool wetStreak = false; // glw4, a lamp's streak on a wet road
        bool pool = false;      // glw2, the projected headlights' pool on the road
        bool sign = false;      // a road sign: it shines back under the headlights (recogniseSign)
        bool glass = false;     // a window's glass: it shines by the angle it is seen at (glass.txt)
        int water = 0;          // water (water::Kind)
        bool leaves = false;    // a road picture with fallen leaves (leaves.txt): its leaves over the lines
        float meanLuma = 0.0f;  // how bright its picture is, for NFS_SPRITE_TRACE
        bool skid = false;      // one of the four tyre-mark shapes (skidPicture)
        int model = -1;         // a 3D model drawn for it (thrashmodels.cpp), -1 for none
        bool hasPaintMask = false;
        float bodyLuma = 0.5f;
    };

    void initGl();
    void compileShaders(int depthBits, const char* renderer);
    void clearFrame(x86::reg32 color, x86::reg32 clipMinX, x86::reg32 clipMinY,
                    x86::reg32 clipMaxX, x86::reg32 clipMaxY);
    void flush();
    void renderPending();
    void drawPending(const ThrashDraw& draw);
    void upload(x86::reg32 index, x86::reg32 size, x86::reg32 levels, TextureFormat format,
                std::vector<x86::reg8>& texels);

    /* The 3D models drawn in place of some of the game's flat trees
     * (thrashmodels.cpp; NFS_TREES_3D).  The model for a picture of the game's
     * by its pack name (<side>_<hash>.png), -1 for none; a triangle of such a
     * picture taken as the tree it is part of and the model drawn there instead
     * (true: the triangle is not drawn); the frame's end. */
    struct GpuModelInstance
    {
        float           foot[3];
        float           depthOffset;
        float           axisX[3];
        float           depthScale;
        float           axisY[3];
        x86::reg32      color;      // r | g << 8 | b << 16 | 0xff000000u
        float           axisZ[3];
        float           fogMost;    // how much of the haze it takes at most; 0: all
    };
    static_assert(sizeof(GpuModelInstance) == 64, "the attribute offsets in thrashrenderer.cpp assume this layout");

    struct QueuedModelInstance
    {
        int                 model;
        x86::reg32          texture;
        x86::reg32          second = 0;   // a land's other picture (its ground)
        bool                land = false;
        bool                glow = false; // light, added over the world once it is drawn (runGlows)
        float               flow = -1.0f; // falling water, drawn then too: how far its picture has run, 0 to 1
        bool                near;
        std::uint8_t        thin = 0;     // 1, 2: from the thinner meshes
        bool                cutout = false;
        float               nearest = 0.0f;   // m ahead: its nearest place
        GpuModelInstance    gpu;
    };

    struct ModelDrawGroup
    {
        x86::reg32  afterBatch;
        float       scaleX, scaleY, centreX, centreY;
        x86::reg32  clipMinX, clipMinY, clipMaxX, clipMaxY;
        float       gamma;
        int         fogTable;
        bool        fogged;
        x86::reg32  instanceOffset, instanceCount;
    };

    struct GpuModelMesh
    {
        unsigned int    vbo = 0;
        unsigned int    ebo = 0;
        int             farIndices = 0;
        int             totalIndices = 0;
        int             thinEnds[3] = {};   // the thinner meshes' indices: from, to, to (modelview.h)
    };

    struct ModelSet;
    struct ModelCorner;
    int modelFor(const std::string& picture);
    bool drawModelFin(const ThrashVertex* fin);
    void drawModel(int model, const double foot[3], const double up[3], const double right[3], double reach,
                   double height, x86::reg32 rgb, const float* positions = nullptr);
    void drawModelBasis(int model, const double foot[3], const double X[3], const double Y[3], const double Z[3],
                        double screenHeight, x86::reg32 rgb, const float* positions = nullptr, float fogMost = 0.0f);
    void ensureModelGpuMesh(int model);
    void flushModels();
    void compileModelShaders(bool opaque);
    void initBackdropProgram();
    void ensureBackdropTextures(int trackId);
    void releaseBackdropResources();
    void drawBackdropPass(const ThrashDraw& draw, const BackdropPass& pass, int targetW, int targetH,
                          float sx, float sy);
    std::vector<BackdropPass> m_backdropPasses;
    // Water (thrashwater.cpp).
    enum SeaUniform
    {
        SeaFrameSize, SeaViewProj, SeaCamRow0, SeaCamRow1, SeaCamRow2, SeaEye, SeaHeight, SeaTime, SeaStrength,
        SeaLightDir, SeaSunColor, SeaDeep, SeaShallow, SeaFoam, SeaZenith, SeaHorizonSun, SeaHorizonSide,
        SeaHorizonOpp, SeaMirrored, SeaFeet, SeaFootCount, SeaUniforms
    };
    void ensureWaterTextures();
    void releaseWaterResources();
    void linkSeaProgram(unsigned int vertex, unsigned int fragment);
    static const char* seaVertexShader();
    static const char* seaFragmentShader();
    void noteWaterDrawn();
    void drawSeaPass(const SeaPass& pass, float frameW, float frameH, int targetW, int targetH, float sx, float sy, float time);
    std::vector<SeaPass>    m_seaPasses;
    int                     m_mistCount = 0;        // the game thread's: the track's valleys of mist (setMists)
    float                   m_mists[kMists][8] = {};
    float                   m_waterView[12] = {};   // the game thread's: the main view's eye and axes
    int                     m_wakeCount = 0;        // the game thread's, too
    float                   m_wakes[kWakes][8] = {};
    unsigned int            m_seaProgram = 0, m_seaArray = 0;
    int                     m_seaAt[SeaUniforms] = {};
    unsigned int            m_waterBed = 0, m_waterFlow = 0;    // a stream's bed; falling and foaming water
    std::vector<InFrameOverlay> m_inFrameOverlays;
    unsigned int            m_backdropProgram = 0;
    unsigned int            m_backdropArray = 0;
    int                     m_backdropTrackId = -1;
    unsigned int            m_backdropColorTex[3] = { 0, 0, 0 };
    unsigned int            m_backdropNormalTex[3] = { 0, 0, 0 };
    unsigned int            m_backdropEmissiveTex[3] = { 0, 0, 0 };
    bool                    m_backdropHasEmissive[3] = { false, false, false };
    int                     m_backdropLayerCount = 0;
    bool                    m_backdropLoadFailed = false;
    struct
    {
        int frameSize, viewProj, camRow0, camRow1, camRow2, camMove;
        int trackCenter, trackRadius, hrzRadius, hrzTop, hrzBottom, hrzRotTurn;
        int layerRadii, layerHaze, layerVertOffset, layerCount;
        int lightDir, sunColor, ambientColor, horizonSun, horizonSide, horizonOpp, earthColor;
        int rimColor, rimStrength, fogDensity, emissiveStrength, emissiveWeight;
        int layerColor[3], layerNormal[3], emissive[3];
    } m_backdropLoc{};
    void drawModelGroup(const ThrashDraw& draw, const ModelDrawGroup& group, int targetW, int targetH,
                        float sx, float sy, float headlight, float haze, bool glow = false);
    void drawWorldExtras();   // a view's known field patches and world objects (thrashmodels.cpp)
    bool modelsPending();     // a view's extras not drawn yet (and now they will be)
    void emitModelTriangle(const ModelCorner (&corners)[3]);
    bool drawModelRow(int model, const void* corners, x86::reg32 rgb);     // a field's rows (thrashmodels.cpp)
    bool drawModelFence(int model, const void* corners, x86::reg32 rgb);   // a fence's bays (thrashmodels.cpp)
    x86::reg32 modelTexture(int model, bool second = false);
    void readTrackModels();
    void modelFrameDone();
    std::shared_ptr<ModelSet> m_models;   // made when first asked (thrashmodels.cpp)
    int                     m_textureModel = -1;    // the selected picture's model
    bool                    m_drawingModel = false; // a model's triangles are being added: its batch's own state
    bool                    m_modelsGpu = true;     // NFS_MODELS_GPU: static VBO/EBO + instanced draw (on by default)
    std::vector<QueuedModelInstance> m_modelInstances;
    std::vector<ModelDrawGroup>      m_modelGroups;
    x86::reg32              m_modelGroupStart = 0;
    float                   m_modelGroupProj[4] = {};
    x86::reg32              m_modelGroupClip[4] = {};
    float                   m_modelGroupGamma = 1.0f;
    int                     m_modelGroupFogTable = 0;
    bool                    m_modelGroupFogged = true;

private:
    Renderer*               m_renderer;
    // The GL thread's.
    unsigned int            m_depthBuffer;
    unsigned int            m_framebuffer;
    unsigned int            m_vertexBuffer;
    unsigned int            m_vertexArray;
    unsigned int            m_program;
    unsigned int            m_modelProgram = 0, m_modelProgramOpaque = 0;   // the second for pictures without holes
    unsigned int            m_modelVertexArray = 0;
    unsigned int            m_modelInstanceBuffer = 0;
    struct ModelLocations
    {
        int frameSize, viewProj, fogW, fogTable, fogColor, fogged, alphaRef, gamma, screen, texture,
            detailTexture, surface, sky, haze, headlight, headOrigin, headDir, headUp, projScale,
            projCentre, level, heightFog, nightLift, land, glow, flow, ground, mistCount, mists, mistTurns, eye, axes[3];
    } m_modelLocations{}, m_modelLocationsOpaque{};
    std::vector<GpuModelMesh>        m_glModelMeshes;
    std::vector<QueuedModelInstance> m_glModelSortScratch;
    std::vector<float>          m_glModelNearest;      // each model's nearest instance in the group drawn now
    std::vector<GpuModelInstance>    m_glModelInstScratch;
    unsigned int            m_samplers[4];  // [wrapS + 2 * wrapT]
    std::vector<unsigned int> m_glTextures;
    struct
    {
        int position, color, texCoord, combine;
        int transform, fogW, fogTable, fogColor, alphaRef, depthCut, chromaKey, chromaKeyColor, gamma, wrap, levels, texture,
            format, detail, detailTexture, detailScale, wet, reflection, screen, surface, sharpen, flat, carShine, haze, sky, headlight, headOrigin, headDir, headUp, retro, glass, water, waterKind, waterFloor, waterEye, waterAxes[3], mistCount, mists, mistTurns, wakeCount, wakeBox, wakes, waterBed, waterFlow, waterTime, waterSun, mirrored, projection, projCentre, nightLift, level, heightFog, paint, paintPass, leafMask, leafMaskOn,
            carPos, vinyl, vinylSymmetry, vinylColor, paintMask,
            vinylAtlas, vinylLayerCount, vinylData;
    } m_locations;
    unsigned int            m_detailTexture = 0;
    bool                    m_carSurface = false;   // the game thread's
    int                     m_carPaint = -1;        // the game thread's (setCarPaint)
    int                     m_carVinyl = 0;         // the game thread's (setCarVinyl)
    bool                    m_vinylsEnabled = false;
    int                     m_vinylPattern = 0;
    bool                    m_vinylSymmetry = true;
    bool                    m_vinylCustomColor = false;
    float                   m_vinylColor[3] = { 0.94f, 0.94f, 0.92f };
    std::vector<ThrashVinylLayer> m_vinylLayers;
    int                     m_vinylLayerCount = 0;
    bool                    m_vinylLayerSetDirty = true;
    std::vector<std::vector<ThrashVinylLayer>> m_vinylLayerSets;
    unsigned int            m_vinylAtlas = 0;       // GL thread: 2048x2048 RGBA8 decal atlas on unit 6
    unsigned int            m_vinylDataTex = 0;     // GL thread: 256x5 RGBA32F layer data texture on unit 7
    bool                    m_vinylAtlasTried = false;
    std::vector<unsigned int> m_glPaintMasks;       // GL thread: companion RG8 paint masks, indexed like m_glTextures
    unsigned int            m_dummyPaintMask = 0;   // GL thread: 1x1 RG8 {0, 204} fallback
    bool                    m_textureHasPaintMask = false;
    float                   m_textureBodyLuma = 0.5f;
    x86::reg32              m_pendingMaskAddress = 0;
    x86::reg32              m_pendingMaskSize = 0;
    std::vector<x86::reg8>  m_pendingMaskRG;
    x86::reg32              m_pendingSkinAddress = 0;
    x86::reg32              m_pendingSkinSide = 0;  // 0 for none pending
    std::vector<x86::reg8>  m_pendingSkinRGBA;
    bool                    m_textureShadow = false;
    bool                    m_textureWetStreak = false;
    bool                    m_texturePool = false;
    bool                    m_textureLight = false;
    bool                    m_textureSign = false;
    bool                    m_textureGlass = false;
    int                     m_textureWater = 0;
    bool                    m_textureLeaves = false;
    float                   m_wetness = 0.0f;
    bool                    m_wetLightsLit = true;
    // The GL thread's: the last frame, for the wet road's reflection.
    unsigned int            m_reflection = 0;
    int                     m_reflectionW = 0, m_reflectionH = 0;
    bool                    m_reflectionValid = false;
    bool                    m_reflectionTaken = false;  // this frame's, as its HUD began
    bool                    m_sceneDrawn = false;       // this frame has drawn some of the world
    bool                    m_roadDrawn = false;        // and some of its road (batch.detail)
    std::string             m_traceKinds;               // NFS_WET_TRACE: this frame's draws after the scene
    std::vector<std::shared_ptr<ThrashDraw>> m_glowsLeft;   // this frame's parts already drawn whose lights are not yet (runGlows)
    int                     m_traceDraws = 0;           // and how many drawPending calls it took
    bool                    m_traceWet = false;         // and whether any of them drew the road wet
    float                   m_traceWetness = 0.0f;      // and how wet the game thread said it was
    void takeReflection(int width, int height);
    // The haze's sky and the whole-picture effects (thrashrenderer.cpp, initPost).
    void initPost();
    void takeSky(int width, int height);
    void allocateLightLayer(int width, int height);
    void initSmaa();
    void runSmaa(unsigned int picture, int width, int height);
    /* What a pass of particles is drawn from: the particles, the picture under
     * them and its depth, and where they are drawn; `marked` for the main
     * view's, whose thrown ones mark the picture for the motion blur.  The soft
     * ones go through a half-size layer, each view its own: the mirror is drawn
     * at the frame's size and the main view at the world's (NFS_RENDER_SCALE),
     * and one between them would be made again twice a frame. */
    struct SoftLayer
    {
        unsigned int texture = 0, framebuffer = 0;
        int width = 0, height = 0;
    };
    struct ParticlePass
    {
        const std::vector<EffectParticle>& list;
        unsigned int source, depth;
        const float (&range)[2];      // the depth's (setDepthRange)
        unsigned int target;          // the framebuffer
        SoftLayer& soft;
        const int* area;              // left, top, right, bottom of what is drawn; null for all of it
        bool marked;
    };
    void drawParticles(const ThrashDraw& draw, const ParticlePass& pass, int width, int height);
    void placeMirrorParticles(ThrashDraw& draw);
    void drawMirrorParticles(const ThrashDraw& draw);
    void drawOverlays(const std::array<std::shared_ptr<const Overlay>, OverlayLayerCount>& overlays, int width,
                      int height, const int* window = nullptr);
    void postProcess(const ThrashDraw& draw);
    /* The world drawn smaller than the frame (NFS_RENDER_SCALE): its own
     * target, made or remade to its size (false if it cannot be made); a
     * frame that never reached its whole-picture pass blitted up from it at
     * the end; and the target the world is drawn into now. */
    bool sceneFor(int width, int height);
    void sceneUp(int width, int height);
    unsigned int worldFramebuffer() const { return m_sceneScaled ? m_sceneFramebuffer : m_framebuffer; }
    bool meterExposure();
    void meterSkyOpen(bool raining);
    float                   m_grade[5] = { 1.0f, 1.0f, 1.0f, 1.0f, 1.0f };  // the game thread's
    float                   m_head[14] = {};        // the game thread's: on, origin, direction, projection, up
    float                   m_headStrength = 0.0f;  // NFS_HEADLIGHT_OBJECTS
    float                   m_retroStrength = 0.0f; // NFS_SIGN_REFLECT: the road signs' shine back
    float                   m_glassStrength = 0.0f; // NFS_GLASS: the windows' shine by the angle they are seen at
    bool                    m_glassProjected = false;   // the GL thread's: this draw's projection set (u_projScale)
    float                   m_waterStrength = 0.0f; // NFS_WATER: the port's open water over the game's picture of it
    bool                    m_waterProjected = false;   // the GL thread's: this draw's water has all it needs
    int                     m_waterDrawn = 0;       // the game thread's: frames for which the last one is still kept
    /* The leaves over the road's lines (NFS_LANES_UNDER_LEAVES): their lifted
     * 16-bit depth written into an offscreen GL_RG8 mask (m_leafMask,
     * g_leafFragmentShader) instead of the shared depth buffer, so headlights,
     * wet-road lights, car shadows, tyre marks and SSAO still see the true
     * road depth. */
    float                   m_leafLift = 0.0f;
    unsigned int            m_leafProgram = 0;
    int                     m_leafTransform = -1, m_leafProjScale = -1, m_leafProjCentre = -1, m_leafLevel = -1,
                            m_leafLiftAt = -1;
    unsigned int            m_leafMask = 0, m_leafMaskFbo = 0, m_leafMaskDepth = 0;
    int                     m_leafMaskW = 0, m_leafMaskH = 0;
    bool                    m_leafMaskHasData = false;
    bool                    m_leafMaskBroken = false;
    bool ensureLeafMask(int width, int height, unsigned int depthBuffer);
    float                   m_sun[12] = {};         // the game thread's: strength, sun, projection, up, glare
    float                   m_glareTint[3] = { 1.0f, 0.86f, 0.64f };   // the game thread's: glare RGB tint
    float                   m_nightLiftScale = 1.0f; // the game thread's: smooth twilight scaling (0..1)
    float                   m_camera[13] = {};      // the game thread's: R, T, known (setCameraMotion)
    int                     m_compositeCamR[3] = { -1, -1, -1 };   // u_camR0..2
    unsigned int            m_postDepth = 0, m_depthFramebuffer = 0;  // the GL thread's: the depth, copied
    float                   m_haze = 0.0f;          // NFS_HAZE
    float                   m_sharpenAmount = 0.0f; // NFS_SHARPEN: the race picture's, on its way to the window
    float                   m_renderScale = 1.0f;   // NFS_RENDER_SCALE: the world's share of the frame's size, each way
    /* NFS_RENDER_SCALE_AUTO (adaptScale): the share this frame's world is drawn
     * at, from kLeastRenderScale up to m_renderScale, moved by how the frames
     * keep their time; the game thread's, handed on with each frame. */
    bool                    m_scaleAuto = true;
    float                   m_scale = 1.0f;
    Uint64                  m_scaleCheckNs = 0, m_scaleUpFromNs = 0;
    std::atomic<bool>       m_scaleBroken{ false };  // the scaled target could not be made: whole size from then on
    void adaptScale();
    unsigned int            m_sceneFramebuffer = 0, m_sceneColor = 0, m_sceneDepth = 0;   // the scaled world's target
    int                     m_sceneW = 0, m_sceneH = 0;   // its size
    /* The menus at the window's size (NFS_MENU_SMOOTH): their target, with
     * samples, and the texture it is resolved into at the swap. */
    bool menuFor(int width, int height);
    void markFlat(x86::reg32 first, x86::reg32 end);
    unsigned int            m_menuFramebuffer = 0, m_menuColor = 0, m_menuDepth = 0;
    unsigned int            m_menuResolve = 0, m_menuTexture = 0;
    int                     m_menuW = 0, m_menuH = 0;
    int                     m_menuLines = 0;        // at most so many lines; 0 for the game's own size
    bool                    m_menuBroken = false;   // it could not be made
    bool                    m_menuPicture = false;  // the picture shown is in it: from a menu's draw to a race's
    bool                    m_sceneScaled = false;  // this frame's world is drawn into it (from drawPending to swap)
    float                   m_heightFog = 0.0f;     // NFS_HEIGHT_FOG: how much
    float                   m_heightFogScale = 50.0f;   // NFS_HEIGHT_FOG_SCALE: metres the fog thins by e over
    float                   m_lightning[7] = {};    // the game thread's: setLightning's
    float                   m_emp[2] = {};          // the game thread's: setEmpFlash's
    float                   m_level[4] = {};        // the game thread's: the world's up in the view, known (setLevel)
    float                   m_depthRange[2] = { 1.0f, 1.0f };  // the game thread's: main view depth (far, span)
    float                   m_bloom = 0.0f;         // NFS_BLOOM
    bool                    m_gradeOn = false;      // NFS_GRADE
    bool                    m_antialias = false;    // NFS_AA: FXAA
    bool                    m_smaa = false;         // NFS_AA: SMAA (initSmaa, runSmaa)
    unsigned int            m_smaaEdgeProgram = 0, m_smaaWeightProgram = 0, m_smaaBlendProgram = 0;
    unsigned int            m_smaaArea = 0, m_smaaSearch = 0;                     // its two tables
    unsigned int            m_smaaEdges = 0, m_smaaWeights = 0, m_smaaResult = 0; // the picture's, per size
    int                     m_smaaW = 0, m_smaaH = 0;
    float                   m_exposure = 0.0f;      // NFS_EXPOSURE; the GL thread's from here on
    float                   m_lensRain = 0.0f;      // NFS_LENS_RAIN
    float                   m_lensSlide = 0.0f;     // NFS_LENS_RAIN_SLIDE
    float                   m_lensTurn = 0.0f;      // NFS_LENS_RAIN_TURN
    // The turns' push on the lens's drops, in cells (lens::kTurn), and what it was the last
    // 8 seconds, 16 a second, the newest at m_lensHistoryHead.
    float                   m_lensDrift = 0.0f;
    float                   m_lensHistory[128] = {};
    int                     m_lensHistoryHead = 0;
    unsigned long long      m_lensHistoryNs = 0;
    unsigned long long      m_lensLastNs = 0;
    float                   m_lensFrameSeconds = 1.0f / 30.0f;
    bool                    m_exposureTrace = false;  // NFS_EXPOSURE_TRACE
    unsigned int            m_meter = 0, m_adapt[2] = {}, m_meterProgram = 0, m_adaptProgram = 0;
    int                     m_adaptIndex = 0;       // m_adapt's, this frame's
    unsigned int            m_skyOpen[2] = {}, m_skyOpenProgram = 0;   // how much sky is overhead (meterSkyOpen)
    int                     m_skyIndex = 0;
    Uint64                  m_skyOpenNs = 0;
    Uint64                  m_adaptNs = 0, m_exposureSaidNs = 0;
    unsigned int            m_sky = 0;              // the GL thread's, from here on
    unsigned int            m_snowAtlas = 0;
    unsigned int            m_leafAtlas = 0;        // the flying leaves' sprites (loadLeafAtlas); 0: no leaves drawn
    float                   m_snowAmount = 0.0f, m_snowSpeed = 0.0f;   // the snow on the glass's shares, eased
    Uint64                  m_snowEasedNs = 0;
    int                     m_skyW = 0, m_skyH = 0;
    bool                    m_skyTaken = false;     // this frame's
    bool                    m_skyValid = false;
    bool                    m_skyDrawn = false;     // this frame drew something flat before the world: its sky
    unsigned int            m_postCopy = 0, m_bright = 0, m_postFramebuffer = 0, m_postArray = 0;
    unsigned int            m_brightProgram = 0, m_compositeProgram = 0;
    int                     m_postW = 0, m_postH = 0;
    /* The object shadows' ray march at half size (NFS_SHADOW_HALF; g_shadowMaskShader),
     * read back filtered by the composite. */
    unsigned int            m_shadowMask = 0, m_shadowProgram = 0;
    bool                    m_shadowHalf = true;
    float                   m_carSun = 1.0f;          // NFS_CAR_SUN: the sun's sheen on the cars, 0 to 3
    bool                    m_postDone = false;     // this frame's
    bool                    m_hudBegun = false;     // this frame's
    bool                    m_raceView = false;     // the game thread's
    float                   m_speed = 0.0f;         // the game thread's
    float                   m_nitro = 0.0f;         // and the nitro's burn, 0 to 1
    bool                    m_night = false;        // the game thread's: a night race (no motion blur, the night lift)
    float                   m_nightLift = 0.0f;     // NFS_NIGHT_LIGHT
    float                   m_blurFringe = 0.0f;    // NFS_BLUR_FRINGE
    int                     m_compositeFringe = -1;
    float                   m_motionBlur = 0.0f;    // NFS_MOTION_BLUR
    bool                    m_blurTrace = false;    // NFS_BLUR_TRACE: [BLUR] once a second
    bool                    m_blurDebug = false;    // NFS_BLUR_TRACE=2: the blur's decisions drawn in colours
    bool                    m_blurHalfOn = true;    // NFS_BLUR_HALF: the blur worked out at half size
    bool                    m_blurBench = false;    // NFS_BLUR_BENCH: the blur whole, standing still (tools/bench_fps.sh)
    unsigned int            m_blurHalf = 0;         // and its target, the world's half size
    int                     m_blurHalfW = 0, m_blurHalfH = 0;
    bool                    m_postSmallOn = true;   // NFS_POST_SMALL: the composite at the scaled world's size
    unsigned int            m_postSmall = 0, m_postSmallFramebuffer = 0;
    int                     m_postSmallW = 0, m_postSmallH = 0;
    float                   m_ao = 0.6f;            // NFS_SSAO: the ambient occlusion's strength, 0 for none
    unsigned int            m_aoBlurProgram = 0, m_aoBlurred = 0;   // and its blur (g_aoBlurShader), at half size
    unsigned int            m_lensProgram = 0, m_lensMap = 0;       // half-res lens rain refraction map
    unsigned int            m_lightPostProgram = 0, m_lightPost = 0; // half-res lamp halo/flare/trails
    bool                    m_fsrOn = true;         // NFS_FSR: the scaled world taken up by FSR 1's upscaling
    unsigned int            m_easuProgram = 0;      // and its pass (g_easuShader)
    int                     m_easuSource = -1, m_easuInSize = -1, m_easuOutSize = -1;
    bool                    m_gpuFrameBegun = false;   // NFS_GPU_TIMERS: the frame's first draw marked
    float                   m_lightGlow = 0.0f;     // NFS_LIGHT_GLOW
    float                   m_lightTrails = 0.0f;   // NFS_LIGHT_TRAILS
    // The GL thread's: the frame's lamps alone (the halo's and the trails').
    unsigned int            m_lightLayer = 0, m_lightFramebuffer = 0, m_lightDepth = 0;
    // The port's particles: the game thread's for the next frame, and how they are drawn.
    std::shared_ptr<const std::vector<EffectParticle>> m_particles;
    std::shared_ptr<const std::vector<EffectParticle>> m_mirrorParticles;
    float                   m_mirrorRange[2] = { 0.2f, 0.2f };   // the game thread's (setDepthRange)
    std::size_t             m_mirrorFrom = 0;       // the batches drawn before the mirror's view
    unsigned int            m_mirrorCopy = 0, m_mirrorDepth = 0, m_mirrorFramebuffer = 0;   // GL thread: its picture and depth
    int                     m_mirrorW = 0, m_mirrorH = 0;
    bool                    m_particlesOn = true;
    unsigned int            m_particleProgram = 0, m_particleArray = 0, m_particleBuffer = 0;
    unsigned int            m_particleNoise = 0;    // the particles' noise (makeNoise)
    // The overlay: the game thread's, and the GL thread's way of drawing it (drawOverlay).
    std::array<std::shared_ptr<const Overlay>, OverlayLayerCount> m_overlays;
    std::array<bool, OverlayLayerCount> m_overlayOneFrame{};
    struct OverlayTextures
    {
        const OverlayArt* uploaded = nullptr;
        unsigned int font = 0, icon = 0, map = 0;
    };
    std::array<OverlayTextures, OverlayLayerCount> m_overlayTextures;   // each layer's pictures, uploaded
    unsigned int            m_overlayProgram = 0, m_overlayArray = 0, m_overlayBuffer = 0;
    int                     m_overlaySize = -1, m_overlayPanel = -1, m_overlayGlow = -1, m_overlayUnit = -1;
    int m_overlayDown = -1;          // 1 into a texture, whose first row is the picture's top; -1 on the window
    std::vector<float>      m_overlayCorners;   // a layer's corners, its storage kept from frame to frame
    bool                    m_overlayFailed = false;
    // The soft particles' half-size layer (drawParticles; NFS_PARTICLES_HALF).
    unsigned int            m_softLayerProgram = 0;
    SoftLayer               m_soft, m_mirrorSoft;
    bool                    m_softHalf = true;
    bool                    m_postDirect = true;    // NFS_POST_DIRECT (postProcess)
    int                     m_brightSource = -1, m_compositeSource = -1, m_compositeBright = -1,
                            m_compositePixel = -1, m_compositeBloom = -1, m_compositeGrade = -1,
                            m_compositeTint = -1, m_compositeAa = -1, m_compositeDepth = -1, m_compositeShadow = -1,
                            m_compositeSun = -1, m_compositeScale = -1, m_compositeCentre = -1, m_compositeUp = -1,
                            m_compositeSize = -1, m_compositeBlur = -1, m_compositeBlurRadius = -1, m_compositeBlurDepth = -1, m_compositeFlare = -1, m_compositeBlurDebug = -1, m_compositeNightLift = -1, m_compositeCamT = -1, m_compositeCamOn = -1, m_compositeLight = -1, m_compositeHalo = -1,
                            m_compositeTrailOn = -1, m_compositeGlare = -1, m_compositeGlareAt = -1,
                            m_compositeGlareTint = -1,
                            m_compositeAdapt = -1, m_compositeExposure = -1, m_compositeSnow = -1,
                            m_compositeSnowSprites = -1,
                            m_compositeLensMap = -1, m_compositeLensOn = -1,
                            m_compositeLightPost = -1, m_compositeLightPostOn = -1;
    float                   m_detailStrength = 0.0f;  // NFS_ROAD_DETAIL; 0 for none
    float                   m_surfaceStrength = 0.0f; // NFS_OBJECT_DETAIL; 0 for none
    bool                    m_sharpen = false;        // NFS_TEXTURE_SHARP
    float                   m_carShine = 0.0f;        // NFS_CAR_SHINE
    int                     m_paint = 0;              // NFS_PAINT: 0 gloss (the game's), 1 chrome, 2 matte, 3 iridescent, 4 candy, 5 pearl
    std::atomic<int>        m_paintWanted{ 0 };       // the car screens' choice (setPaint), taken up as a frame is drawn
    float                   m_textureMean = 0.0f;     // the selected picture's brightness, for the trace
    bool                    m_depth16;
    bool                    m_makeMipmaps = false;  // levels made for the textures (initGl)

    // The game thread's.
    ThrashVertex*           m_vertices;
    x86::reg32              m_vertexCount;
    std::vector<Batch>      m_batches;
    std::unordered_map<x86::reg32, Texture> m_textures;  // by the address the game downloaded to
    x86::reg32              m_nextTexture;
    x86::reg32              m_texture;
    x86::reg32              m_textureLevels;
    int                     m_textureFormat;
    /* A tyre mark's picture drawn now: its RGB is left out of the combine, so
     * the piece's own colour shows. */
    bool                    m_textureSkid = false;
    x86::reg32              m_renderStamp;
    Uint64                  m_lastShownNs = 0;   // while loading: when a frame last went out (swap)
    std::vector<std::array<float, 64>> m_fogTables;
    int                     m_fogTableIndex;
    x86::reg8               m_fogTableRaw[64];
    bool                    m_fogTableValid;
    x86::reg32              m_fogMode;
    float                   m_fogColor[3];
    float                   m_alphaTestRef;
    float                   m_colorFactor;
    float                   m_alphaFactor;
    bool                    m_zBuffer;
    bool                    m_zTest;
    bool                    m_depthAlways;
    bool                    m_alphaBlend;
    bool                    m_cull;
    bool                    m_chromaKey;
    bool                    m_wrapS;
    bool                    m_wrapT;
    x86::reg32              m_cullMode;
    x86::reg32              m_chromaKeyColor;
    x86::reg32              m_clipMinX;
    x86::reg32              m_clipMinY;
    x86::reg32              m_clipMaxX;
    x86::reg32              m_clipMaxY;
    float                   m_gamma;
};

}

#endif
