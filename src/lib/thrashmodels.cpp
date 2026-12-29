#include <lib/thrashrenderer.h>
#include <lib/renderer.h>
#include <lib/glcompat.h>
#include <lib/glfuncs.h>
#include <lib/glthread.h>
#include <lib/modelfin.h>
#include "modelpicture.h"
#include "modelview.h"
#include <SDL3/SDL.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <future>
#include <map>
#include <memory>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

/* Port: 3D trees in place of some of the game's flat ones (NFS_TREES_3D).
 *
 * The game's tree is a few cards standing out from its trunk -- Hometown's
 * autumn tree (trk000, tr000.qfs #165) three of them at about 120 degrees,
 * each half of the picture, the trunk on the picture's right edge and its foot
 * on the bottom one -- seen as flat as soon as the camera passes one edge on.
 * A picture listed in assets/trees/models.txt is drawn as a mesh instead
 * (grown in Blender by Sapling Tree Gen, tools/make_tree3d.py; its picture
 * drawn from the game's, tools/make_tree_pictures.py; the list of trees in
 * tools/trees3d.py), the game's cards never.
 *
 * Nothing of the game's has to know: each triangle of such a picture that
 * reaches the renderer (finishTriangle) -- a card whole, or a piece of one the
 * game cut at the screen's edge or the near plane, or subdivided -- tells the
 * whole tree, and is never drawn.  Its corners come back into the view from
 * the screen and their 1/w through the view's projection (read at its first
 * card, setModelView: what sub_4bf4c0 uses), and with their texture coordinates the card's plane, its
 * two upright edges, its height and reach (include/lib/modelfin.h,
 * cardFrame).  Which edge is the trunk -- a third of the game's cards have the
 * picture laid the other way round, its trunk at the card's far edge -- is the
 * one it shares with another card of the tree, or that a tree of an earlier
 * frame stands on; the tree is drawn once a view, at the first card that says
 * so (modelfin::Trees).  So a tree knocked down (native_objects.cpp) falls
 * with its cards, collisions are the game's own, and the mirror's view draws
 * its trees as the main one does.
 *
 * The mesh: its foot at 0, height along y from 0 to 1 (times the card's
 * height), x and z from -1 to 1 (times the card's reach): as tall and as wide
 * across, every way, as the game's tree.  Turned about the trunk by a yaw
 * of its own, kept from frame to frame (modelfin::Trees).  Its triangles go
 * into the picture as the game's do -- the depth buffer, the fog, the
 * headlights, the object shadows and the ambient occlusion from the depth
 * (postProcess) -- with a state of their own: depth tested and written,
 * blended, cut out at kAlphaRef, both faces; their depth Glide's from 1/w as
 * the game's (setModelView; or, should the cards' own corners say otherwise,
 * the line through them).  Colour: the game's own light on the card (its
 * corners' colours, the night and the track's shade in them) times the mesh's
 * own shade (the crown darker inside and below).  Clipped at kNearestZ in the
 * view.  The cut-out leaves have no halo: the picture's see-through texels
 * hold their nearest leaf's colour (tools/make_tree_pictures.py), and each
 * smaller level keeps as much of the leaves as the whole one (coverage, at the
 * alpha test's level), so a far tree does not thin to nothing.  The near-only
 * triangles (a mesh's lod 1) only for a tree kNearPixels tall on the screen
 * and more, and never in the mirror (the frame's second view).  NFS_TREES_3D (on; 0/off: the game's trees), NFS_MODEL_TRACE=1
 * logs, once a second, the trees and triangles drawn a frame. */
namespace win32
{

namespace
{
constexpr double kGlideSpan = modelfin::kGlideSpan;
constexpr double kNearestZ = 1.0;         // m: nearer is clipped (1/w past 1 has no depth of its own)
constexpr double kDepthSlack = 16.0;      // Glide's depth (of 65536): a card's corner off the formula by more
constexpr unsigned kDepthTrial = 300;     // corners held to the formula before it is given up for the cards' own
constexpr float kNearPixels = 110.0f;     // a tree this tall on the screen gets its near-only triangles
constexpr float kThinPixels = 60.0f, kFaintPixels = 24.0f;     // ... and under these a model is drawn from fewer (modelview.h)
constexpr float kThinShare = 0.32f, kFaintShare = 0.12f;       // of a tree's leaves
constexpr std::size_t kSolidLeast = 1500;                      // triangles a solid model has at least to be thinned
constexpr double kSeenPixels = 0.8;                            // a model's reach on the screen: under this it is not drawn
using modelpicture::kAlphaRef;            // the leaves cut out where their alpha is below
constexpr double kRowFront = 0.45;        // a kept card's rows this far out in front of it (of the patch's half length)
constexpr double kTreeFar = 460.0;        // m: individual 3D tree cards farther than this fall back to 2D
constexpr double kObjectFar = 460.0;      // m: world objects farther than this are skipped
constexpr double kRowFar = 480.0;         // m: a field's or a forest's card farther than this is the game's (drawModelRow)
constexpr double kFenceFar = 260.0;       // m: a fence card farther than this is drawn flat by the game
constexpr x86::reg32 kModelAddress = 0xfff00000u;   // the textures' addresses: past any of the game's
constexpr int kMostSide = 4096;

ThrashRenderer::ModelCameraSource s_cameraSource = nullptr;   // the game's (setModelCameraSource)

/* A model: its mesh and picture, read once (ThrashRenderer::modelFor). */
struct ModelMesh
{
    std::string picture;                  // the game's, by its pack name
    std::vector<float> vertices;          // x, y, z, u, v, shade
    std::vector<std::uint32_t> triangles; // three each
    std::vector<std::uint8_t> lod;        // one each: 1 near only
    int side = 0;
    std::shared_ptr<const std::vector<std::vector<unsigned char>>> levels;   // RGBA, the whole first
    x86::reg32 address = 0;
    /* A field's rows ("row" in models.txt): drawn along the card, a patch every
     * rowLength metres, the plants standing up from its ground edge -- the
     * picture's s (rowAxis 0) or t (1) at rowBase -- rowHeight of the
     * picture's span that way tall. */
    bool row = false;
    int rowAxis = 0;
    double rowBase = 0.0, rowHeight = 0.0, rowLength = 2.0;
    /* The plant height the mesh is made for, and the most it is drawn at: a
     * taller card's field is drawn at most rowMost tall, and the patch grows
     * with its plants every way (rowLength too), so they keep their shape. */
    double rowDesign = 0.0, rowMost = 0.0;
    bool rowKeep = false;  // "keep": the card drawn too, behind its rows (the field's depth)
    bool rowSet = false;   // "set": a thing with a front (a house), never turned end for end
    bool hidden = false;   // "-  -  hide": the game's picture drawn as nothing (its field's other cards stand for it)
    bool centred = false;  // "centre": a whole-card or crossed-card tree whose trunk is at s=128
    bool fence = false;    // "fence <s|t><0|1> <panelLen_m>": UV-locked slope-following fence bays
    double fenceLength = 3.0;
    /* An animated mesh ("anim N seconds", then "frame k" and a "p x y z" for
     * each vertex): its corners' places in each of N frames, a cycle of
     * `period` seconds, drawn between the two frames either side. */
    std::vector<std::vector<float>> frames;
    double period = 0.0;
    /* A track's own (readModelFile): its corners are in metres.  A land's picture is its rock; its ground is the other. */
    bool land = false;
    bool glow = false;     // light only: its corners' shade how strong
    bool flow = false;     // falling water: its picture runs down it, once in `period` seconds; drawn over the world as light is
    double radius = 0.0, tall = 0.0;
    int secondSide = 0;
    std::shared_ptr<const std::vector<std::vector<unsigned char>>> secondLevels;
    x86::reg32 secondAddress = 0;
    std::string pictures[2];
    bool gpuUploaded = false;
    bool hasNearLod = false;
    int thinCount[2] = {};         // triangles of them
    bool thinned = false;          // has the meshes for kThinPixels and under
    bool cutout = false;           // its picture is not opaque all over
    float low[3] = {}, high[3] = {};   // its box, in its own places
    int farTriangleCount = 0;
};
}  // namespace

struct ThrashRenderer::ModelCorner
{
    double x, y, z;       // in the view
    double s, t;          // the picture's, 0 to 256
    x86::reg32 color;
};

struct ThrashRenderer::ModelSet
{
    using Model = ModelMesh;
    bool read = false;
    bool on = true;
    bool mirror = false;   // NFS_MODELS_MIRROR: 3D models in the rear-view mirror (off by default: 2D cards there)
    std::vector<Model> models;
    std::unordered_map<std::string, int> byPicture;
    // This view's camera (setModelView); none known: the game's trees.
    bool known = false;
    bool stale = false;                          // a view begun whose camera is not read yet (modelViewBegun)
    int view = 0;                                // the frame's views begun: 1 the main one, then the mirror's
    double matrix[9] = {}, move[3] = {};
    double scaleX = 1, scaleY = 1, centreX = 0, centreY = 0, depthScale = 0, depthOffset = 0;
    modelfin::Trees trees;                       // which trees are drawn, and each one's yaw
    std::unordered_set<long long> rowsDrawn;     // the field's patches drawn in this view, by where they stand
    /* Every patch a card has told, kept by where it stands while the camera is
     * within kRowForget of it: drawn in each view whether or not its card is
     * (a card seen from behind, off the screen or cut by it is not sent, and
     * its patches flickered with the angle). */
    struct RowPatch
    {
        int model;
        double world[3], up[3], right[3];
        double reach, height;
        x86::reg32 rgb;
    };
    std::unordered_map<long long, RowPatch> rowKnown;
    bool pending = false;                        // a view begun whose known patches and objects are not drawn yet
    std::unordered_map<std::string, int> byName; // the world's objects' models (objects.txt)
    std::vector<WorldObject> objects;            // this frame's (setWorldObjects)
    std::vector<int> objectModel;                // each one's model, -1 not known (yet)
    modelview::Occluders occluders;              // what hides them (setOccluders)
    unsigned tracedHidden = 0, tracedSmall = 0;
    Uint64 tracedCull[2] = {};                   // ns: what hides drawn, the things gone through
    /* A track's own models, read away from the game's thread once they are asked for by name (readTrackModels). */
    std::unordered_set<std::string> asked;
    std::future<std::vector<std::pair<std::string, ModelMesh>>> reading;
    std::map<std::string, x86::reg32> pictureAddress;   // one texture for a picture several of them have
    double seconds = 0.0;
    std::vector<float> animated;                 // an animated mesh's corners now (kept: no allocation an object)
    /* The depth the game's cards have against what setModelView says they
     * should: corners held to it, and how many were off by more than
     * kDepthSlack.  Most of the first kDepthTrial off, and each tree takes
     * the depth of its own card instead (fitted to its corners). */
    unsigned depthChecked = 0, depthMissed = 0;
    bool depthFromCards = false;
    double treeDepth[2] = {};                    // the tree drawn now: offset, scale
    std::vector<ModelCorner> corners;            // and its corners in the view (kept: no allocation a tree)
    std::vector<ThrashVertex> screen;            // and on the screen, each projected once (the ones past kNearestZ)
    int trace = 0;
    unsigned tracedTrees = 0, tracedTriangles = 0, tracedFrames = 0;
    unsigned tracedViews = 0, tracedCards = 0, tracedBlind = 0;   // views set; cards' triangles seen, with no view known
    Uint64 tracedNs = 0;
};

namespace
{

double dot3(const double a[3], const double b[3]) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }

void cross3(const double a[3], const double b[3], double out[3])
{
    out[0] = a[1] * b[2] - a[2] * b[1];
    out[1] = a[2] * b[0] - a[0] * b[2];
    out[2] = a[0] * b[1] - a[1] * b[0];
}

bool normalise3(double v[3])
{
    const double length = std::sqrt(dot3(v, v));
    if (!(length > 1e-9))
        return false;
    for (int k = 0; k < 3; ++k)
        v[k] /= length;
    return true;
}

std::string folder()
{
    const char* base = SDL_GetBasePath();
    return std::string(base ? base : "") + "assets/trees/";
}

bool settingOn(const char* name)
{
    const char* value = SDL_getenv(name);
    return !(value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0));
}

std::vector<std::string> words(const std::string& line)
{
    std::vector<std::string> out;
    std::string word;
    for (char c : line)
    {
        if (c == ' ' || c == '\t' || c == '\r')
        {
            if (!word.empty())
                out.push_back(word);
            word.clear();
        }
        else
            word += c;
    }
    if (!word.empty())
        out.push_back(word);
    return out;
}

std::vector<std::string> lines(const std::string& path)
{
    std::vector<std::string> out;
    std::size_t length = 0;
    void* text = SDL_LoadFile(path.c_str(), &length);
    if (!text)
        return out;
    std::string line;
    const char* at = static_cast<const char*>(text);
    for (std::size_t i = 0; i <= length; ++i)
    {
        const char c = i < length ? at[i] : '\n';
        if (c == '\n')
        {
            out.push_back(line);
            line.clear();
        }
        else
            line += c;
    }
    SDL_free(text);
    return out;
}

/* A mesh file (tools/make_tree3d.py): "v x y z u v shade", "t a b c lod". */
bool readMesh(const std::string& path, ModelMesh& model)
{
    const std::vector<std::string> all = lines(path);
    if (all.empty() || words(all[0]) != std::vector<std::string>{ "nfs3-model", "1" })
        return false;
    std::size_t wanted = 0;
    for (const std::string& line : all)
    {
        const std::vector<std::string> w = words(line);
        if (w.size() == 3 && w[0] == "anim")
        {
            wanted = std::size_t(SDL_atoi(w[1].c_str()));
            model.period = SDL_atof(w[2].c_str());
        }
        else if (w.size() == 2 && w[0] == "frame")
            model.frames.emplace_back();
        else if (w.size() == 4 && w[0] == "p" && !model.frames.empty())
            for (int k = 1; k < 4; ++k)
                model.frames.back().push_back(float(SDL_atof(w[std::size_t(k)].c_str())));
        else if (w.size() == 7 && w[0] == "v")
            for (int k = 1; k < 7; ++k)
                model.vertices.push_back(float(SDL_atof(w[std::size_t(k)].c_str())));
        else if (w.size() == 5 && w[0] == "t")
        {
            for (int k = 1; k < 4; ++k)
                model.triangles.push_back(std::uint32_t(SDL_atoi(w[std::size_t(k)].c_str())));
            model.lod.push_back(std::uint8_t(SDL_atoi(w[4].c_str()) != 0));
        }
    }
    const std::size_t count = model.vertices.size() / 6;
    for (std::uint32_t index : model.triangles)
        if (index >= count)
            return false;
    // An animation whose frames do not each place every corner is left out (the mesh drawn still).
    bool whole = wanted > 0 && model.frames.size() == wanted && model.period > 0.0;
    for (const std::vector<float>& f : model.frames)
        whole = whole && f.size() == count * 3;
    if (!whole)
    {
        model.frames.clear();
        model.period = 0.0;
    }
    model.farTriangleCount = 0;
    model.hasNearLod = false;
    for (std::uint8_t isNear : model.lod)
    {
        if (isNear)
            model.hasNearLod = true;
        else
            ++model.farTriangleCount;
    }
    return count > 0 && !model.triangles.empty();
}

/* The picture packed (modelpicture.h's .bc7 beside it), if the graphics card knows that and the file is this picture's. */
std::shared_ptr<std::vector<std::vector<unsigned char>>> readPacked(const std::string& path, int& side)
{
    static const bool off = [] {
        const char* text = SDL_getenv("NFS_TEXTURE_BC7");
        return text && (SDL_strcmp(text, "0") == 0 || SDL_strcasecmp(text, "off") == 0);
    }();
    if (off || !s_packedLevel || path.size() < 4)
        return nullptr;
    struct File
    {
        void* data;
        std::size_t size = 0;
        explicit File(const std::string& name) : data(SDL_LoadFile(name.c_str(), &size)) {}
        ~File() { SDL_free(data); }
    };
    const File packed(path.substr(0, path.size() - 4) + ".bc7");
    if (!packed.data || packed.size < modelpicture::kHead || std::memcmp(packed.data, modelpicture::kMagic, 4) != 0)
        return nullptr;
    const unsigned char* bytes = static_cast<const unsigned char*>(packed.data);
    std::uint32_t wide = 0;
    std::uint64_t hash = 0;
    std::memcpy(&wide, bytes + 4, 4);
    wide &= ~modelpicture::kOpaque;
    std::memcpy(&hash, bytes + 8, 8);
    const File own(path);
    if (!own.data || modelpicture::fileHash(own.data, own.size) != hash || wide < 4 || wide > std::uint32_t(kMostSide) || (wide & (wide - 1)) != 0)
        return nullptr;
    auto levels = std::make_shared<std::vector<std::vector<unsigned char>>>();
    std::size_t at = modelpicture::kHead;
    for (int s = int(wide); s >= 1; s /= 2)
    {
        const std::size_t size = modelpicture::packedSize(s);
        if (at + size > packed.size)
            return nullptr;
        levels->emplace_back(bytes + at, bytes + at + size);
        at += size;
    }
    side = int(wide);
    return levels;
}

/* Whether nothing of a picture just read is seen through. */
bool pictureOpaque(const std::string& path, const std::vector<std::vector<unsigned char>>& levels, int side)
{
    if (levels[0].size() == std::size_t(side) * std::size_t(side) * 4)
        return modelpicture::opaque(levels[0]);
    std::uint32_t head[2] = {};
    if (SDL_IOStream* file = SDL_IOFromFile((path.substr(0, path.size() - 4) + ".bc7").c_str(), "rb"))
    {
        SDL_ReadIO(file, head, sizeof head);
        SDL_CloseIO(file);
    }
    return (head[1] & modelpicture::kOpaque) != 0;
}

/* The picture with its smaller levels (modelpicture.h): RGBA, or packed as it is on the graphics card -- a byte a pixel then,
 * which is how modelTexture tells. */
std::shared_ptr<std::vector<std::vector<unsigned char>>> readPicture(const std::string& path, int& side)
{
    if (auto packed = readPacked(path, side))
        return packed;
    SDL_Surface* loaded = SDL_LoadPNG(path.c_str());
    if (!loaded)
        return nullptr;
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_ABGR8888);
    SDL_DestroySurface(loaded);
    if (!rgba)
        return nullptr;
    side = rgba->w;
    if (rgba->w != rgba->h || side < 1 || side > kMostSide || (side & (side - 1)) != 0)
    {
        SDL_DestroySurface(rgba);
        return nullptr;
    }
    std::vector<unsigned char> whole(std::size_t(side) * side * 4);
    for (int y = 0; y < side; ++y)
        std::memcpy(&whole[std::size_t(y) * side * 4], static_cast<const unsigned char*>(rgba->pixels) + std::size_t(y) * rgba->pitch,
                    std::size_t(side) * 4);
    SDL_DestroySurface(rgba);
    return std::make_shared<std::vector<std::vector<unsigned char>>>(modelpicture::pictureLevels(std::move(whole), side));
}

}  // namespace

namespace
{
/* A track's own model, tools/build_desert_track.py's (assets/objects/<name>.nfm): "NFM2", 1 a land, 2 light alone, 3 falling water, its
 * corners, triangles and frames, seconds an animation lasts, its reach from its foot and its height, two pictures' names
 * (48 bytes each, beside it), then the corners (x y z u v shade), the triangles, each one's lod, the frames' corners. */
bool readModelFile(const std::string& path, ModelMesh& model)
{
    std::size_t length = 0;
    char* const data = static_cast<char*>(SDL_LoadFile(path.c_str(), &length));
    if (!data)
        return false;
    struct Free { void* p; ~Free() { SDL_free(p); } } const free{ data };
    std::uint32_t head[4];
    float size[3];
    constexpr std::size_t kHead = 4 + sizeof head + sizeof size + 96;
    if (length < kHead || std::memcmp(data, "NFM2", 4) != 0)
        return false;
    std::memcpy(head, data + 4, sizeof head);
    std::memcpy(size, data + 4 + sizeof head, sizeof size);
    const std::size_t corners = head[1], triangles = head[2], frames = head[3];
    if (corners > 2000000 || triangles > 2000000 || frames > 64
        || length != kHead + corners * 24 + triangles * 13 + frames * corners * 12)
        return false;
    model.land = head[0] == 1;
    model.flow = head[0] == 3;
    model.glow = head[0] == 2 || model.flow;
    model.period = double(size[0]);
    model.radius = double(size[1]);
    model.tall = double(size[2]);
    for (int k = 0; k < 2; ++k)
        model.pictures[k] = std::string(data + kHead - 96 + 48 * k, strnlen(data + kHead - 96 + 48 * k, 48));
    const char* at = data + kHead;
    model.vertices.resize(corners * 6);
    std::memcpy(model.vertices.data(), at, corners * 24);
    at += corners * 24;
    model.triangles.resize(triangles * 3);
    std::memcpy(model.triangles.data(), at, triangles * 12);
    at += triangles * 12;
    model.lod.resize(triangles);
    std::memcpy(model.lod.data(), at, triangles);
    at += triangles;
    for (std::size_t f = 0; f < frames; ++f, at += corners * 12)
    {
        model.frames.emplace_back(corners * 3);
        std::memcpy(model.frames.back().data(), at, corners * 12);
    }
    for (std::uint32_t index : model.triangles)
        if (index >= corners)
            return false;
    std::fill(std::begin(model.low), std::end(model.low), 1e9f);
    std::fill(std::begin(model.high), std::end(model.high), -1e9f);
    for (std::size_t v = 0; v < corners; ++v)
        for (std::size_t k = 0; k < 3; ++k)
        {
            model.low[k] = std::min(model.low[k], model.vertices[v * 6 + k]);
            model.high[k] = std::max(model.high[k], model.vertices[v * 6 + k]);
        }
    model.thinned = !model.land && !model.glow && (std::any_of(model.lod.begin(), model.lod.end(), [](std::uint8_t n) { return n != 0; }) || triangles >= kSolidLeast)
                    && frames == 0 && model.tall > 0.1;
    for (std::uint8_t isNear : model.lod)
        isNear ? void(model.hasNearLod = true) : void(++model.farTriangleCount);
    return corners > 0 && triangles > 0;
}
}  // namespace

/* The track's own models the race's objects name and nobody read yet: read in the background, there once they are. */
void ThrashRenderer::readTrackModels()
{
    ModelSet& set = *m_models;
    if (set.reading.valid())
    {
        if (set.reading.wait_for(std::chrono::seconds(0)) != std::future_status::ready)
            return;
        for (auto& [name, model] : set.reading.get())
        {
            const auto address = [&](const std::string& picture) {
                const auto [it, fresh] = set.pictureAddress.emplace(picture, 0);
                if (fresh)
                    it->second = kModelAddress + 0x8000u + x86::reg32(set.pictureAddress.size());
                return it->second;
            };
            model.address = address(model.pictures[0]);
            if (model.secondLevels)
                model.secondAddress = address(model.pictures[1]);
            set.byName[name] = int(set.models.size());
            set.models.push_back(std::move(model));
        }
    }
    std::vector<std::string> names;
    for (std::size_t i = 0; i < set.objects.size(); ++i)
        if (const WorldObject& o = set.objects[i]; o.own && set.objectModel[i] < 0)
        {
            std::string name(o.name, strnlen(o.name, sizeof o.name));
            if (set.asked.insert(name).second)
                names.push_back(std::move(name));
        }
    if (names.empty())
        return;
    const char* base = SDL_GetBasePath();
    set.reading = std::async(std::launch::async, [names, folder = std::string(base ? base : "") + "assets/objects/"]() {
        const Uint64 began = SDL_GetTicks();
        using Picture = std::pair<std::shared_ptr<const std::vector<std::vector<unsigned char>>>, int>;
        std::vector<std::pair<std::string, ModelMesh>> found, out;
        std::map<std::string, std::future<Picture>> asked;      /* each picture once, all of them at the same time */
        std::map<std::string, Picture> pictures;
        std::map<std::string, bool> solid;
        std::size_t triangles = 0;
        for (const std::string& name : names)
        {
            ModelMesh model;
            if (!readModelFile(folder + name + ".nfm", model))
            {
                SDL_Log("[MODEL] cannot read %s%s.nfm: left out", folder.c_str(), name.c_str());
                continue;
            }
            const std::string beside = folder + name.substr(0, name.find_last_of('/') + 1);
            for (std::string& picture : model.pictures)
            {
                if (picture.empty())
                    continue;
                picture = beside + picture;
                if (!asked.count(picture))
                    asked[picture] = std::async(std::launch::async, [picture]() {
                        int side = 0;
                        auto levels = readPicture(picture, side);
                        return Picture(levels, side);
                    });
            }
            found.emplace_back(name, std::move(model));
        }
        for (auto& [picture, read] : asked)
        {
            pictures[picture] = read.get();
            if (const Picture& p = pictures[picture]; p.first)
                solid[picture] = pictureOpaque(picture, *p.first, p.second);
        }
        for (auto& [name, model] : found)
        {
            std::tie(model.levels, model.side) = pictures[model.pictures[0]];
            if (model.land)
                std::tie(model.secondLevels, model.secondSide) = pictures[model.pictures[1]];
            if (!model.levels || (model.land && !model.secondLevels))
            {
                SDL_Log("[MODEL] %s has no picture: left out", name.c_str());
                continue;
            }
            model.cutout = !solid[model.pictures[0]];
            triangles += model.lod.size();
            out.emplace_back(name, std::move(model));
        }
        SDL_Log("[MODEL] the track's own: %zu models, %zu triangles, %zu pictures in %.1f s", out.size(), triangles, pictures.size(),
                double(SDL_GetTicks() - began) * 1e-3);
        return out;
    });
}

/* assets/trees/models.txt: "<the game's picture, side_hash.png> <mesh> <picture>" a line. */
int ThrashRenderer::modelFor(const std::string& picture)
{
    if (!m_models)
        m_models = std::make_shared<ModelSet>();
    ModelSet& set = *m_models;
    if (!set.read)
    {
        set.read = true;
        set.on = settingOn("NFS_TREES_3D");
        m_modelsGpu = settingOn("NFS_MODELS_GPU");
        {
            const char* v = SDL_getenv("NFS_MODELS_MIRROR");
            set.mirror = v && *v && SDL_strcmp(v, "0") != 0 && SDL_strcasecmp(v, "off") != 0;
        }
        if (const char* trace = SDL_getenv("NFS_MODEL_TRACE"))
            set.trace = SDL_atoi(trace);
        if (set.on)
        {
            const std::string where = folder();
            for (const std::string& line : lines(where + "models.txt"))
            {
                const std::vector<std::string> w = words(line);
                if (w.size() < 3 || w[0][0] == '#')
                    continue;
                ModelSet::Model model;
                model.picture = w[0];
                for (char& c : model.picture)
                    c = char(SDL_tolower((unsigned char)c));
                if (w.size() >= 4 && w[1] == "-" && w[3] == "hide")
                {
                    model.hidden = true;
                    model.address = kModelAddress + x86::reg32(set.models.size());
                    set.byPicture[model.picture] = int(set.models.size());
                    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[MODEL] the game's %s: not drawn", model.picture.c_str());
                    set.models.push_back(std::move(model));
                    continue;
                }
                /* "row <s|t><0|1> <height share> <metres>": a field's rows along the
                 * card, its ground at the picture's s or t of 0 or 256 (drawModelRow). */
                if (w.size() >= 7 && w[3] == "row" && w[4].size() == 2)
                {
                    model.row = true;
                    model.rowAxis = w[4][0] == 't' ? 1 : 0;
                    model.rowBase = w[4][1] == '1' ? kGlideSpan : 0.0;
                    model.rowHeight = SDL_atof(w[5].c_str());
                    model.rowLength = SDL_atof(w[6].c_str());
                    model.rowDesign = w.size() >= 9 && w[7][0] != '#' ? SDL_atof(w[7].c_str()) : 0.0;
                    model.rowMost = w.size() >= 9 && w[8][0] != '#' ? SDL_atof(w[8].c_str()) : 0.0;
                    model.rowKeep = w.size() >= 10 && w[9] == "keep";
                    model.rowSet = w.size() >= 10 && w[9] == "set";
                    if (!(model.rowHeight > 0.0 && model.rowLength > 0.1))
                        model.row = false;
                }
                if (w.size() >= 4 && w[3] == "centre")
                    model.centred = true;
                if (w.size() >= 6 && w[3] == "fence" && w[4].size() == 2)
                {
                    model.fence = true;
                    model.rowAxis = w[4][0] == 't' ? 1 : 0;
                    model.rowBase = w[4][1] == '1' ? kGlideSpan : 0.0;
                    model.fenceLength = std::max(0.5, SDL_atof(w[5].c_str()));
                }
                for (char& c : model.picture)
                    c = char(SDL_tolower((unsigned char)c));
                if (!readMesh(where + w[1], model))
                {
                    SDL_Log("[MODEL] cannot read %s%s: left out", where.c_str(), w[1].c_str());
                    continue;
                }
                auto levels = readPicture(where + w[2], model.side);
                if (!levels)
                {
                    SDL_Log("[MODEL] cannot read %s%s (a square power of two up to %d): left out", where.c_str(),
                            w[2].c_str(), kMostSide);
                    continue;
                }
                model.levels = levels;
                model.address = kModelAddress + x86::reg32(set.models.size());
                set.byPicture[model.picture] = int(set.models.size());
                SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[MODEL] %s for the game's %s: %zu triangles",
                            w[1].c_str(), model.picture.c_str(), model.triangles.size());
                set.models.push_back(std::move(model));
            }
            /* assets/objects/objects.txt: "<name> <mesh> <picture>" a line -- the
             * world's own objects, placed by the game (setWorldObjects). */
            const char* base = SDL_GetBasePath();
            const std::string objects = std::string(base ? base : "") + "assets/objects/";
            for (const std::string& line : lines(objects + "objects.txt"))
            {
                const std::vector<std::string> w = words(line);
                if (w.size() < 3 || w[0][0] == '#')
                    continue;
                ModelSet::Model model;
                model.picture = "object:" + w[0];
                if (!readMesh(objects + w[1], model) || !(model.levels = readPicture(objects + w[2], model.side)))
                {
                    SDL_Log("[MODEL] cannot read the object %s (%s, %s): left out", w[0].c_str(), w[1].c_str(), w[2].c_str());
                    continue;
                }
                model.address = kModelAddress + x86::reg32(set.models.size());
                set.byName[w[0]] = int(set.models.size());
                SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[MODEL] object %s: %zu triangles, %zu frames over %.1f s",
                            w[0].c_str(), model.triangles.size() / 3, model.frames.size(), model.period);
                set.models.push_back(std::move(model));
            }
        }
    }
    if (!set.on)
        return -1;
    const auto found = set.byPicture.find(picture);
    // NFS_MODEL_TRACE=2: every picture of the game's by its name, once, to find one's.
    if (set.trace >= 2)
    {
        static std::unordered_map<std::string, bool> said;
        if (said.emplace(picture, true).second)
            SDL_Log("[MODEL] the game's %s uploaded%s", picture.c_str(), found == set.byPicture.end() ? "" : ": a model's");
    }
    else if (set.trace && found != set.byPicture.end())
        SDL_Log("[MODEL] the game's %s uploaded: drawn as %d", picture.c_str(), found->second);
    return found == set.byPicture.end() ? -1 : found->second;
}

void ThrashRenderer::setModelView(const float matrix[9], const float move[3], float scaleX, float scaleY,
                                  float centreX, float centreY, float depthScale, float depthOffset)
{
    if (!m_models)
        return;   // no picture of the game's has a model: nothing to draw
    ModelSet& set = *m_models;
    set.known = scaleX != 0.0f && scaleY != 0.0f;
    for (int k = 0; k < 9; ++k)
        set.matrix[k] = matrix[k];
    for (int k = 0; k < 3; ++k)
        set.move[k] = move[k];
    set.scaleX = scaleX;
    set.scaleY = scaleY;
    set.centreX = centreX;
    set.centreY = centreY;
    set.depthScale = depthScale;
    set.depthOffset = depthOffset;
    set.trees.beginView(set.matrix, set.move);
    set.rowsDrawn.clear();
    if (set.trace)
        ++set.tracedViews;
}

void ThrashRenderer::setOccluders(const float* quads, int count)
{
    if (!m_models)
        modelFor(std::string());
    m_models->occluders.set(quads, std::size_t(std::max(0, count)));
}

void ThrashRenderer::setModelCameraSource(ModelCameraSource source)
{
    s_cameraSource = source;
}

void ThrashRenderer::modelViewBegun()
{
    if (!m_models)
        return;
    if (m_modelGroupStart < m_modelInstances.size())
    {
        flush();
        flushModels();
    }
    m_models->known = false;
    m_models->stale = true;
    m_models->pending = true;
    ++m_models->view;
}

void ThrashRenderer::modelFrameDone()
{
    if (!m_models)
        return;
    if (m_modelGroupStart < m_modelInstances.size())
    {
        flush();
        flushModels();
    }
    ModelSet& set = *m_models;
    set.known = false;
    set.stale = false;
    set.view = 0;
    set.trees.endFrame();
    set.rowsDrawn.clear();
    if (set.trace)
    {
        ++set.tracedFrames;
        const Uint64 now = SDL_GetTicksNS();
        if (!set.tracedNs)
            set.tracedNs = now;
        if (now - set.tracedNs >= 1000000000ull)
        {
            SDL_Log("[MODEL] %.1f trees and %.0f triangles a frame; %.1f views, %.0f cards' triangles (%.0f with no "
                    "view) a frame; %zu trees known; depth %s (%u of %u corners off)",
                    double(set.tracedTrees) / set.tracedFrames, double(set.tracedTriangles) / set.tracedFrames,
                    double(set.tracedViews) / set.tracedFrames, double(set.tracedCards) / set.tracedFrames,
                    double(set.tracedBlind) / set.tracedFrames, set.trees.known(),
                    set.depthFromCards ? "the cards'" : "the view's", set.depthMissed, set.depthChecked);
            SDL_Log("[MODEL] a frame: %.0f things hidden by others, %.0f too small to be seen; %.2f ms to draw what hides, %.2f for all the things",
                    double(set.tracedHidden) / set.tracedFrames, double(set.tracedSmall) / set.tracedFrames,
                    double(set.tracedCull[0]) * 1e-6 / set.tracedFrames, double(set.tracedCull[1]) * 1e-6 / set.tracedFrames);
            set.tracedCull[0] = set.tracedCull[1] = 0;
            set.tracedHidden = set.tracedSmall = 0;
            set.tracedTrees = set.tracedTriangles = set.tracedFrames = 0;
            set.tracedViews = set.tracedCards = set.tracedBlind = 0;
            set.tracedNs = now;
        }
    }
}

/* The model's picture as one of the game's textures, at an address of its
 * own: uploaded again after the game's are all let go (resetTextures). */
x86::reg32 ThrashRenderer::modelTexture(int model, bool second)
{
    ModelSet::Model& m = m_models->models[std::size_t(model)];
    const x86::reg32 address = second ? m.secondAddress : m.address;
    auto found = m_textures.find(address);
    if (found != m_textures.end())
        return found->first;
    Texture texture{};
    texture.index = m_nextTexture++;
    texture.size = x86::reg32(second ? m.secondSide : m.side);
    texture.levels = x86::reg32((second ? m.secondLevels : m.levels)->size());
    texture.format = 0;
    m_textures.emplace(address, texture);
    const x86::reg32 index = texture.index;
    const int side = second ? m.secondSide : m.side;
    std::shared_ptr<const std::vector<std::vector<unsigned char>>> levels = second ? m.secondLevels : m.levels;
    glthread::post(m_renderer, [this, index, side, levels]() {
        if (index >= m_glTextures.size())
            m_glTextures.resize(index + 1, 0);
        GLuint& name = m_glTextures[index];
        if (name)
            glDeleteTextures(1, &name);
        glGenTextures(1, &name);
        glBindTexture(GL_TEXTURE_2D, name);
        const bool packed = (*levels)[0].size() < std::size_t(side) * std::size_t(side) * 4;
        glTexStorage2D(GL_TEXTURE_2D, GLsizei(levels->size()), packed ? kPackedFormat : GL_RGBA8, side, side);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        int at = side;
        if (packed)
            for (std::size_t level = 0; level < levels->size(); ++level, at = std::max(1, at / 2))
                s_packedLevel(GL_TEXTURE_2D, GLint(level), 0, 0, at, at, kPackedFormat, GLsizei((*levels)[level].size()),
                              (*levels)[level].data());
        else
        for (std::size_t level = 0; level < levels->size(); ++level, at = std::max(1, at / 2))
            glTexSubImage2D(GL_TEXTURE_2D, GLint(level), 0, 0, at, at, GL_RGBA, GL_UNSIGNED_BYTE,
                            (*levels)[level].data());
        glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    });
    return address;
}

/* A triangle of a tree's card: the tree it tells drawn, once a view (true),
 * or the triangle drawn as the game has it (false: no camera known). */
bool ThrashRenderer::drawModelFin(const ThrashVertex* fin)
{
    ModelSet& set = *m_models;
    if (set.view > 1 && !set.mirror)
        return false;
    const ModelSet::Model& picked = set.models[std::size_t(m_textureModel)];
    if (picked.hidden)
    {
        // Drawn as nothing (another card of its field stands for it) -- but far off, as the game draws it (kRowFar).
        const float nearest = std::max(std::max(fin[0].oow, fin[1].oow), fin[2].oow);
        return !(nearest > 0.0f && 1.0 / nearest > kRowFar);
    }
    if (!picked.row && !picked.fence)
    {
        const float nearest = std::max(std::max(fin[0].oow, fin[1].oow), fin[2].oow);
        if (nearest > 0.0f && 1.0 / double(nearest) > kTreeFar)
            return false;
    }
    if (set.trace)
    {
        ++set.tracedCards;
        set.tracedBlind += !set.known;
    }
    // The view's camera, read at its first card: the projection it was put on the screen through.
    if (!set.known && set.stale && s_cameraSource)
    {
        set.stale = false;
        float matrix[9], move[3], projection[4], depth[2];
        if (s_cameraSource(matrix, move, projection, depth))
            setModelView(matrix, move, projection[0], projection[1], projection[2], projection[3], depth[0], depth[1]);
    }
    if (!set.known)
        return false;
    modelfin::ScreenCorner corners[3];
    unsigned colour[3] = {};
    for (int i = 0; i < 3; ++i)
    {
        const double w = fin[i].oow;
        corners[i] = { double(fin[i].x), double(fin[i].y), w, w > 0.0 ? double(fin[i].u) / w : 0.0,
                       w > 0.0 ? double(fin[i].v) / w : 0.0 };
        for (int c = 0; c < 3; ++c)
            colour[c] += fin[i].color >> (8 * c) & 0xff;
    }
    // The world's up (y) in the view: a card whose picture runs the other way is turned over.
    double worldUp[3] = { set.matrix[3], set.matrix[4], set.matrix[5] };
    const bool upKnown = normalise3(worldUp);
    const ModelSet::Model& m = set.models[std::size_t(m_textureModel)];
    modelfin::Frame frame;
    if (!modelfin::cardFrame(corners, { set.scaleX, set.scaleY, set.centreX, set.centreY }, upKnown ? worldUp : nullptr,
                             frame, m.centred))
        return true;   // a piece that tells no tree: its tree's other pieces do
    /* Its depth: setModelView's (polygonDepth's) -- unless the cards' own
     * corners have said otherwise, then the line through them, depth against
     * 1 - 1/w. */
    double fit[2] = { set.depthOffset, set.depthScale };
    {
        double q[3], meanQ = 0.0, meanZ = 0.0;
        for (int i = 0; i < 3; ++i)
        {
            q[i] = 1.0 - std::min(1.0, double(fin[i].oow));
            meanQ += q[i] / 3.0;
            meanZ += double(fin[i].z) / 3.0;
            if (set.depthChecked < kDepthTrial)
            {
                ++set.depthChecked;
                set.depthMissed += std::fabs(set.depthOffset + set.depthScale * q[i] - double(fin[i].z)) > kDepthSlack;
            }
        }
        if (!set.depthFromCards && set.depthChecked >= kDepthTrial && set.depthMissed * 2 > set.depthChecked)
        {
            set.depthFromCards = true;
            SDL_Log("[MODEL] %u of %u of the cards' corners off the depth the view gave: each tree takes its card's",
                    set.depthMissed, set.depthChecked);
        }
        double spread = 0.0, together = 0.0;
        for (int i = 0; i < 3; ++i)
        {
            spread += (q[i] - meanQ) * (q[i] - meanQ);
            together += (q[i] - meanQ) * (double(fin[i].z) - meanZ);
        }
        if (set.depthFromCards && spread > 1e-10)
        {
            fit[1] = together / spread;
            fit[0] = meanZ - fit[1] * meanQ;
        }
    }
    // A field's rows: its patches along this triangle of the card.
    if (set.models[std::size_t(m_textureModel)].row)
    {
        const x86::reg32 rgb = m_colorFactor == 0.0f ? 0xffffffu
                                                     : (colour[0] / 3) | (colour[1] / 3) << 8 | (colour[2] / 3) << 16;
        set.treeDepth[0] = fit[0];
        set.treeDepth[1] = fit[1];
        return drawModelRow(m_textureModel, corners, rgb);
    }
    // A fence quad: UV-locked slope-following bays spanning [0, 256].
    if (set.models[std::size_t(m_textureModel)].fence)
    {
        const x86::reg32 rgb = m_colorFactor == 0.0f ? 0xffffffu
                                                     : (colour[0] / 3) | (colour[1] / 3) << 8 | (colour[2] / 3) << 16;
        set.treeDepth[0] = fit[0];
        set.treeDepth[1] = fit[1];
        return drawModelFence(m_textureModel, corners, rgb);
    }
    // Which edge is the trunk, and whether its tree is drawn already in this view.
    modelfin::Trees::Placed tree;
    if (!(m.centred ? set.trees.centredCard(frame, tree) : set.trees.card(frame, tree)))
        return true;
    const double* foot = tree.foot;
    const double* up = tree.up;
    // Turned from the world's x seen across the trunk.
    double ref[3] = { set.matrix[0], set.matrix[1], set.matrix[2] };
    double lean = dot3(ref, up);
    for (int c = 0; c < 3; ++c)
        ref[c] -= lean * up[c];
    if (!normalise3(ref))
    {
        for (int c = 0; c < 3; ++c)
            ref[c] = set.matrix[6 + c];
        lean = dot3(ref, up);
        for (int c = 0; c < 3; ++c)
            ref[c] -= lean * up[c];
        if (!normalise3(ref))
            return true;
    }
    double side[3];
    cross3(up, ref, side);
    double right[3];
    const double cy = std::cos(tree.yaw), sy = std::sin(tree.yaw);
    for (int c = 0; c < 3; ++c)
        right[c] = ref[c] * cy + side[c] * sy;
    // The card's light: its corners' colours, white where the game draws it by its texture alone.
    const x86::reg32 rgb = m_colorFactor == 0.0f ? 0xffffffu
                                                 : (colour[0] / 3) | (colour[1] / 3) << 8 | (colour[2] / 3) << 16;
    set.treeDepth[0] = fit[0];
    set.treeDepth[1] = fit[1];
    drawModel(m_textureModel, foot, up, right, tree.reach, tree.height, rgb);
    return true;
}

/* A field's rows along one triangle of its card (a "row" model): the card's
 * plane from the triangle (modelfin::cardAxes), its ground edge (the
 * picture's s or t at rowBase), the way the plants stand up (the world's up,
 * or the card's own from its ground edge when the world's is not known), and
 * the run along the card across that.  Over the triangle's reach along the
 * run, a patch of the field every rowLength metres (modelfin::rowSlots), its
 * middle on the ground edge; each drawn once a view (the card's other
 * triangle, and the pieces the game cut it in, reach the same patches: kept
 * by where they stand in the world), half of them turned end for end (by
 * where they stand, the same every frame) so the patch does not repeat. */
bool ThrashRenderer::drawModelRow(int model, const void* cornersIn, x86::reg32 rgb)
{
    constexpr int kMostSlots = 64;          // patches from one triangle, at most
    constexpr double kBehind = -2.0;        // m: a patch's ground this far behind the eye or more is left out
    ModelSet& set = *m_models;
    const ModelSet::Model& m = set.models[std::size_t(model)];
    const modelfin::ScreenCorner (&corners)[3] = *static_cast<const modelfin::ScreenCorner (*)[3]>(cornersIn);
    // Far off, the game's own card (kRowFar): a whole field or forest of patches is not worth it there.
    if (std::min(std::min(corners[0].oow, corners[1].oow), corners[2].oow) > 0.0
        && 1.0 / std::max(std::max(corners[0].oow, corners[1].oow), corners[2].oow) > kRowFar)
        return false;
    double origin[3], along[3], down[3];
    if (!modelfin::cardAxes(corners, { set.scaleX, set.scaleY, set.centreX, set.centreY }, origin, along, down))
        return true;
    /* Which way the plants stand up and where their ground is: models.txt's,
     * unless the world's up says otherwise -- the picture's axis nearer it,
     * the ground at its lower end (cards of objects lie either way round). */
    int axis = m.rowAxis;
    double base = m.rowBase;
    {
        double worldUp[3] = { set.matrix[3], set.matrix[4], set.matrix[5] };
        if (normalise3(worldUp))
        {
            const double a = std::fabs(dot3(along, worldUp)) / std::max(1e-12, std::sqrt(dot3(along, along)));
            const double d = std::fabs(dot3(down, worldUp)) / std::max(1e-12, std::sqrt(dot3(down, down)));
            if (std::max(a, d) > 0.5)
            {
                axis = a > d ? 0 : 1;
                const double* way = axis == 0 ? along : down;
                base = dot3(way, worldUp) > 0.0 ? 0.0 : kGlideSpan;   // rising with it: the ground at 0
            }
        }
    }
    const double* grow = axis == 0 ? along : down;
    const double* run = axis == 0 ? down : along;
    const double growPerUnit = std::sqrt(dot3(grow, grow));
    double height = m.rowHeight * growPerUnit * kGlideSpan;
    if (!(height > 0.2 && height < 80.0))
        return true;
    if (m.rowMost > 0.0)
        height = std::min(height, m.rowMost);
    // The patch grows with its plants every way (rowDesign: the height its mesh is made for).
    const double grown = m.rowDesign > 0.0 ? height / m.rowDesign : 1.0;
    const double length = m.rowLength * grown;
    // Up: the world's, or the card's from its ground edge.
    double up[3] = { set.matrix[3], set.matrix[4], set.matrix[5] };
    double cardUp[3];
    const double away = base > 0.5 * kGlideSpan ? -1.0 : 1.0;
    for (int c = 0; c < 3; ++c)
        cardUp[c] = grow[c] * away / growPerUnit;
    if (!normalise3(up) || dot3(up, cardUp) < 0.3)
        std::copy(cardUp, cardUp + 3, up);
    double right[3];
    const double lean = dot3(run, up);
    for (int c = 0; c < 3; ++c)
        right[c] = run[c] - lean * up[c];
    const double runPerUnit = std::sqrt(dot3(right, right));
    if (!normalise3(right) || !(runPerUnit > 1e-6))
        return true;
    double from = 1e30, to = -1e30;
    for (int i = 0; i < 3; ++i)
    {
        const double r = axis == 0 ? corners[i].t : corners[i].s;
        from = std::min(from, r);
        to = std::max(to, r);
    }
    const double slot = length / runPerUnit;
    /* A field whose card is drawn too ("keep"): its rows stood out in front of
     * the card (the side the camera sees it from), not half behind it. */
    double front[3] = { 0.0, 0.0, 0.0 };
    if (m.rowKeep)
    {
        double normal[3];
        cross3(along, down, normal);
        if (normalise3(normal))
        {
            const double toward = dot3(normal, origin) > 0.0 ? -1.0 : 1.0;
            for (int c = 0; c < 3; ++c)
                front[c] = normal[c] * toward * kRowFront * 0.5 * length;
        }
    }
    long long first = 0;
    const int count = modelfin::rowSlots(from, to, slot, kMostSlots, first);
    for (int k = 0; k < count; ++k)
    {
        const double at = (double(first + k) + 0.5) * slot;
        const double s = axis == 0 ? base : at, t = axis == 0 ? at : base;
        double foot[3];
        for (int c = 0; c < 3; ++c)
            foot[c] = origin[c] + s * along[c] + t * down[c] + front[c];
        if (foot[2] < kBehind)
            continue;
        double world[3];
        for (int j = 0; j < 3; ++j)
            world[j] = (foot[0] - set.move[0]) * set.matrix[j * 3 + 0] + (foot[1] - set.move[1]) * set.matrix[j * 3 + 1]
                     + (foot[2] - set.move[2]) * set.matrix[j * 3 + 2];
        const double cell = 0.5 * length;
        const long long gx = std::llround(world[0] / cell), gy = std::llround(world[1] / cell),
                        gz = std::llround(world[2] / cell);
        const long long key = (gx & 0x1fffff) | (gy & 0x1fffff) << 21 | (gz & 0x1fffff) << 42;
        if (!set.rowsDrawn.insert(key).second)
            continue;
        const bool turned = !m.rowSet && (((gx * 73856093LL) ^ (gz * 19349663LL)) & 1);
        double way[3];
        for (int c = 0; c < 3; ++c)
            way[c] = turned ? -right[c] : right[c];
        // Kept, in the world's terms, for the views its card is not sent in (drawWorldExtras).
        ModelSet::RowPatch patch{};
        patch.model = model;
        std::copy(world, world + 3, patch.world);
        for (int j = 0; j < 3; ++j)
        {
            patch.up[j] = up[0] * set.matrix[j * 3 + 0] + up[1] * set.matrix[j * 3 + 1] + up[2] * set.matrix[j * 3 + 2];
            patch.right[j] = way[0] * set.matrix[j * 3 + 0] + way[1] * set.matrix[j * 3 + 1] + way[2] * set.matrix[j * 3 + 2];
        }
        patch.reach = 0.5 * length;
        patch.height = height;
        patch.rgb = rgb;
        set.rowKnown[key] = patch;
        drawModel(model, foot, up, way, 0.5 * length, height, rgb);
    }
    return !m.rowKeep;
}

/* A UV-locked, slope-following fence quad ("fence" in models.txt): the full
 * [0, kGlideSpan] run is split into N = round(totalLen / fenceLength) integer
 * bays so adjacent panels join post-to-post with zero gaps on curves or hills.
 * X follows the quad's actual sloped edge, Y stands upright along the quad,
 * and Z scales thickness only by height (never fattening on long quads). */
bool ThrashRenderer::drawModelFence(int model, const void* cornersIn, x86::reg32 rgb)
{
    ModelSet& set = *m_models;
    const ModelSet::Model& m = set.models[std::size_t(model)];
    const modelfin::ScreenCorner (&corners)[3] = *static_cast<const modelfin::ScreenCorner (*)[3]>(cornersIn);
    if (std::min(std::min(corners[0].oow, corners[1].oow), corners[2].oow) > 0.0
        && 1.0 / std::max(std::max(corners[0].oow, corners[1].oow), corners[2].oow) > kFenceFar)
        return false;
    double origin[3], along[3], down[3];
    if (!modelfin::cardAxes(corners, { set.scaleX, set.scaleY, set.centreX, set.centreY }, origin, along, down))
        return false;
    int axis = m.rowAxis;
    double base = m.rowBase;
    {
        double worldUp[3] = { set.matrix[3], set.matrix[4], set.matrix[5] };
        if (!normalise3(worldUp))
            return false;
        const double a = std::fabs(dot3(along, worldUp)) / std::max(1e-12, std::sqrt(dot3(along, along)));
        const double d = std::fabs(dot3(down, worldUp)) / std::max(1e-12, std::sqrt(dot3(down, down)));
        if (std::max(a, d) < 0.5)
            return false;
        axis = a > d ? 0 : 1;
        const double* way = axis == 0 ? along : down;
        base = dot3(way, worldUp) > 0.0 ? 0.0 : kGlideSpan;
    }
    const double* grow = axis == 0 ? along : down;
    const double* run = axis == 0 ? down : along;
    const double height = std::sqrt(dot3(grow, grow)) * kGlideSpan;
    const double totalLen = std::sqrt(dot3(run, run)) * kGlideSpan;
    if (!(height > 0.3 && height < 10.0 && totalLen > 0.3 && totalLen < 40.0))
        return false;
    const int panels = std::max(1, std::min(16, int(std::lround(totalLen / m.fenceLength))));
    const double slot = kGlideSpan / double(panels);
    const double away = base > 0.5 * kGlideSpan ? -1.0 : 1.0;
    double X[3], Y[3], Z[3];
    for (int c = 0; c < 3; ++c)
    {
        X[c] = run[c] * (0.5 * slot);
        Y[c] = grow[c] * (away * kGlideSpan);
    }
    cross3(X, Y, Z);
    if (!normalise3(Z))
        return false;
    for (int c = 0; c < 3; ++c)
        Z[c] *= height;
    double from = 1e30, to = -1e30;
    for (int i = 0; i < 3; ++i)
    {
        const double r = axis == 0 ? corners[i].t : corners[i].s;
        from = std::min(from, r);
        to = std::max(to, r);
    }
    int first = 0;
    const int count = modelfin::fenceSlots(from, to, panels, first);
    const double bayLen = totalLen / double(panels);
    for (int k = 0; k < count; ++k)
    {
        const double at = (double(first + k) + 0.5) * slot;
        const double s = axis == 0 ? base : at, t = axis == 0 ? at : base;
        double foot[3];
        for (int c = 0; c < 3; ++c)
            foot[c] = origin[c] + s * along[c] + t * down[c];
        if (foot[2] < -(height + 2.0 * bayLen))
            continue;
        double world[3];
        for (int j = 0; j < 3; ++j)
            world[j] = (foot[0] - set.move[0]) * set.matrix[j * 3 + 0] + (foot[1] - set.move[1]) * set.matrix[j * 3 + 1]
                     + (foot[2] - set.move[2]) * set.matrix[j * 3 + 2];
        const double cell = std::max(0.25, 0.25 * bayLen);
        const long long gx = std::llround(world[0] / cell), gy = std::llround(world[1] / cell),
                        gz = std::llround(world[2] / cell);
        // Mix model index into key so fence bays never collide with nearby row keys.
        const long long key = ((gx & 0xfffff) | (gy & 0xfffff) << 20 | (gz & 0xfffff) << 40)
                            ^ (static_cast<long long>(model + 1) * 0x9e3779b97f4a7c15LL);
        if (!set.rowsDrawn.insert(key).second)
            continue;
        drawModelBasis(model, foot, X, Y, Z, height, rgb);
    }
    return true;
}

/* A world point (the game's) into this view: p M + T. */
static void intoView(const double matrix[9], const double move[3], const double world[3], double view[3], bool point)
{
    for (int k = 0; k < 3; ++k)
        view[k] = world[0] * matrix[0 * 3 + k] + world[1] * matrix[1 * 3 + k] + world[2] * matrix[2 * 3 + k]
                + (point ? move[k] : 0.0);
}

bool ThrashRenderer::modelsPending()
{
    const bool pending = m_models->pending;
    m_models->pending = false;
    return pending;
}

void ThrashRenderer::setWorldObjects(const WorldObject* objects, int count, double seconds)
{
    if (!m_models)
        modelFor(std::string());   // objects.txt is read with the models
    ModelSet& set = *m_models;
    /* A city has thousands, the same ones from frame to frame: each one's model is looked up by its name only when the
     * name at its place is new, or was not known. */
    set.objectModel.resize(std::size_t(std::max(0, count)), -1);
    for (std::size_t i = 0; i < set.objectModel.size(); ++i)
        if (set.objectModel[i] < 0 || i >= set.objects.size() || std::memcmp(set.objects[i].name, objects[i].name, sizeof objects[i].name) != 0)
        {
            const auto found = set.byName.find(std::string(objects[i].name, strnlen(objects[i].name, sizeof objects[i].name)));
            set.objectModel[i] = found == set.byName.end() ? -1 : found->second;
        }
    set.objects.assign(objects, objects + std::max(0, count));
    if (set.on)
        readTrackModels();
    set.seconds = seconds;
}

/* A view's own drawing, at its first triangle of the world (finishTriangle):
 * the field patches known within kRowNear in front of the camera (whether or
 * not their cards are sent this view), forgetting those past kRowForget; and
 * the world's objects, each at its frame of its animation. */
void ThrashRenderer::drawWorldExtras()
{
    constexpr double kRowNear = 480.0;     // m: known patches drawn this near
    constexpr double kRowForget = 650.0;   // m: and forgotten this far
    ModelSet& set = *m_models;
    if (!set.known && set.stale && s_cameraSource)
    {
        set.stale = false;
        float matrix[9], move[3], projection[4], depth[2];
        if (s_cameraSource(matrix, move, projection, depth))
            setModelView(matrix, move, projection[0], projection[1], projection[2], projection[3], depth[0], depth[1]);
    }
    if (!set.known || !set.on)
        return;
    set.treeDepth[0] = set.depthOffset;
    set.treeDepth[1] = set.depthScale;
    double eye[3];
    for (int j = 0; j < 3; ++j)
        eye[j] = -(set.move[0] * set.matrix[j * 3 + 0] + set.move[1] * set.matrix[j * 3 + 1] + set.move[2] * set.matrix[j * 3 + 2]);
    for (auto it = set.rowKnown.begin(); it != set.rowKnown.end();)
    {
        const ModelSet::RowPatch& p = it->second;
        const double d[3] = { p.world[0] - eye[0], p.world[1] - eye[1], p.world[2] - eye[2] };
        const double far = std::sqrt(dot3(d, d));
        if (far > kRowForget || p.model >= int(set.models.size()))
        {
            it = set.rowKnown.erase(it);
            continue;
        }
        if (far <= kRowNear && set.view <= 1)   // the main view's (the mirror's is small: its cards' own)
        {
            double foot[3], up[3], right[3];
            intoView(set.matrix, set.move, p.world, foot, true);
            intoView(set.matrix, set.move, p.up, up, false);
            intoView(set.matrix, set.move, p.right, right, false);
            const double z = std::max(1.0, foot[2]);
            const double halfSpan = std::fabs(set.centreX / set.scaleX) * z + p.reach * 3.5 + p.height;
            if (foot[2] > -(p.height + 3.0 * p.reach) && std::fabs(foot[0]) <= halfSpan && set.rowsDrawn.insert(it->first).second)
                drawModel(p.model, foot, up, right, p.reach, p.height, p.rgb);
        }
        ++it;
    }
    /* What of the screen the view has: its clip rectangle (the mirror's middle is the screen's, its picture a small piece of it). */
    modelview::View view{};
    std::copy(std::begin(set.matrix), std::end(set.matrix), view.matrix);
    std::copy(std::begin(set.move), std::end(set.move), view.move);
    view.scaleX = set.scaleX, view.scaleY = set.scaleY, view.centreX = set.centreX, view.centreY = set.centreY;
    const bool clipped = m_clipMaxX > m_clipMinX && m_clipMaxY > m_clipMinY;
    view.left = clipped ? double(m_clipMinX) : 0.0, view.top = clipped ? double(m_clipMinY) : 0.0;
    view.right = clipped ? double(m_clipMaxX) : 2.0 * set.centreX, view.bottom = clipped ? double(m_clipMaxY) : 2.0 * set.centreY;
    static const bool s_cull = settingOn("NFS_MODELS_CULL");
    const Uint64 cullBegan = set.trace ? SDL_GetTicksNS() : 0;
    if (s_cull)
        set.occluders.begin(view);
    const Uint64 cullDrawn = set.trace ? SDL_GetTicksNS() : 0;
    for (std::size_t i = 0; i < set.objects.size(); ++i)
    {
        const WorldObject& o = set.objects[i];
        const int model = set.objectModel[i];
        if (model < 0)
            continue;
        const ModelSet::Model& m = set.models[std::size_t(model)];
        const double at[3] = { o.at[0], o.at[1], o.at[2] }, nose[3] = { o.nose[0], o.nose[1], o.nose[2] },
                     upW[3] = { o.up[0], o.up[1], o.up[2] };
        if (set.view > 1 && !set.mirror && !m.land && !(o.own && o.far > 480.0f))
            continue;   // the mirror's view: a track's land, without which the sky would stand there
        double foot[3], up[3], right[3];
        intoView(set.matrix, set.move, at, foot, true);
        if (o.own)
        {
            const double reach = m.radius * double(o.scale);
            if (foot[2] < -reach || foot[2] - reach > double(o.far) || view.outside(foot, reach))
                continue;
            if (s_cull && foot[2] > reach && reach * std::fabs(set.scaleY) < kSeenPixels * foot[2])
            {
                ++set.tracedSmall;
                continue;
            }
            /* The last of its way it grows out of the ground: no fog hides where it begins (props.txt's air). */
            constexpr double kGrowFrom = 600.0, kGrowTo = 1200.0, kGrowOver = 0.18;
            const double grown = o.far < kGrowFrom || o.far > kGrowTo ? 1.0
                               : std::clamp((double(o.far) - foot[2]) / (kGrowOver * double(o.far)), 0.05, 1.0);
            double axes[3][3];
            const float* const from[3] = { o.nose, o.up, o.across };
            for (int a = 0; a < 3; ++a)
            {
                const double w[3] = { double(from[a][0] * o.scale) * grown, double(from[a][1] * o.scale) * grown, double(from[a][2] * o.scale) * grown };
                intoView(set.matrix, set.move, w, axes[a], false);
            }
            if (s_cull && set.occluders.hidden(m.low, m.high, foot, axes[0], axes[1], axes[2]))
            {
                ++set.tracedHidden;
                continue;
            }
            const float* positions = nullptr;
            if (!m.frames.empty() && o.phase < -1.0f)
            {
                const double pos = std::clamp(-double(o.phase) - 1.0, 0.0, 1.0) * double(m.frames.size() - 1);
                const std::size_t a = std::min(std::size_t(pos), m.frames.size() - 1), b = std::min(a + 1, m.frames.size() - 1);
                const float f = float(pos - std::floor(pos));
                set.animated.resize(m.frames[a].size());
                for (std::size_t i = 0; i < set.animated.size(); ++i)
                    set.animated[i] = m.frames[a][i] + (m.frames[b][i] - m.frames[a][i]) * f;
                positions = set.animated.data();
            }
            x86::reg32 light = 0;
            for (int k = 0; k < 3; ++k)
                light |= x86::reg32(std::clamp(o.light[k], 0.0f, 1.0f) * 255.0f + 0.5f) << (8 * k);
            drawModelBasis(model, foot, axes[0], axes[1], axes[2], m.tall * double(o.scale) * grown, light, positions, o.fogMost);
            continue;
        }
        if (foot[2] < -10.0 || foot[2] > kObjectFar)
            continue;
        const double z = std::max(1.0, foot[2]);
        const double bound = 3.5 * double(o.scale);
        const double halfSpan = std::fabs(set.centreX / set.scaleX) * z + bound;
        if (std::fabs(foot[0]) > halfSpan)
            continue;
        intoView(set.matrix, set.move, upW, up, false);
        intoView(set.matrix, set.move, nose, right, false);
        if (!normalise3(up) || !normalise3(right))
            continue;
        const float* positions = nullptr;
        if (!m.frames.empty())
        {
            if (o.phase < 0.0f)
            {
                // One-shot clamped animation: phase = -(1.0 + t), t in [0, 1].
                const double t = std::clamp(-double(o.phase) - 1.0, 0.0, 1.0);
                if (t > 1e-4)
                {
                    const double pos = t * double(m.frames.size() - 1);
                    const std::size_t a = std::min(std::size_t(pos), m.frames.size() - 1);
                    const std::size_t b = std::min(a + 1, m.frames.size() - 1);
                    const float f = float(pos - std::floor(pos));
                    set.animated.resize(m.frames[a].size());
                    for (std::size_t i = 0; i < set.animated.size(); ++i)
                        set.animated[i] = m.frames[a][i] + (m.frames[b][i] - m.frames[a][i]) * f;
                    positions = set.animated.data();
                }
            }
            else if (foot[2] <= 90.0)
            {
                // Its own place in the cycle (phase), so that a herd is not in step.
                const double cycle = std::fmod(std::max(0.0, set.seconds) / m.period + double(o.phase), 1.0)
                                   * double(m.frames.size());
                const std::size_t a = std::size_t(cycle) % m.frames.size(), b = (a + 1) % m.frames.size();
                const float f = float(cycle - std::floor(cycle));
                set.animated.resize(m.frames[a].size());
                for (std::size_t i = 0; i < set.animated.size(); ++i)
                    set.animated[i] = m.frames[a][i] + (m.frames[b][i] - m.frames[a][i]) * f;
                positions = set.animated.data();
            }
        }
        // The mesh is made in metres (x, z over its reach, y over its height): 1.5 and 1.6 at scale 1 (objects.txt).
        drawModel(model, foot, up, right, 1.5 * o.scale, 1.6 * o.scale, 0xffffffu, positions);
    }
    if (set.trace)
    {
        set.tracedCull[0] += cullDrawn - cullBegan;
        set.tracedCull[1] += SDL_GetTicksNS() - cullDrawn;
    }
}

/* A triangle of a model, clipped at kNearestZ, onto the screen as the game's
 * corners are: x, y through the projection, 1/w, Glide's depth from it, s and t
 * over 1/w. */
void ThrashRenderer::emitModelTriangle(const ModelCorner (&corners)[3])
{
    ModelSet& set = *m_models;
    ModelCorner polygon[4];
    const int count = modelfin::clipNear(corners, kNearestZ, polygon);
    for (int fan = 1; fan + 1 < count; ++fan)
    {
        ThrashVertex* out = reserveTriangle();
        const ModelCorner* three[3] = { &polygon[0], &polygon[fan], &polygon[fan + 1] };
        for (int i = 0; i < 3; ++i)
        {
            const ModelCorner& c = *three[i];
            const double w = 1.0 / c.z;
            out[i].x = float(set.centreX + set.scaleX * c.x * w);
            out[i].y = float(set.centreY + set.scaleY * c.y * w);
            out[i].z = float(set.treeDepth[0] + set.treeDepth[1] * (1.0 - std::min(1.0, w)));
            out[i].oow = float(w);
            out[i].u = float(c.s * w);
            out[i].v = float(c.t * w);
            out[i].color = c.color;
            out[i].combine[2] = 0;
            std::memset(out[i].carPos, 0, sizeof out[i].carPos);
        }
        finishTriangle(out);
        if (set.trace)
            ++set.tracedTriangles;
    }
}

void ThrashRenderer::drawModel(int model, const double foot[3], const double up[3], const double right[3],
                               double reach, double height, x86::reg32 rgb, const float* positions)
{
    double across[3];
    cross3(right, up, across);
    double X[3], Y[3], Z[3];
    for (int c = 0; c < 3; ++c)
    {
        X[c] = right[c] * reach;
        Y[c] = up[c] * height;
        Z[c] = across[c] * reach;
    }
    drawModelBasis(model, foot, X, Y, Z, height, rgb, positions);
}

void ThrashRenderer::ensureModelGpuMesh(int model)
{
    ModelSet::Model& m = m_models->models[std::size_t(model)];
    if (m.gpuUploaded)
        return;
    m.gpuUploaded = true;
    auto verts = std::make_shared<std::vector<float>>(m.vertices);
    auto indices = std::make_shared<std::vector<std::uint32_t>>();
    indices->reserve(m.triangles.size());
    for (std::size_t k = 0; k < m.lod.size(); ++k)
        if (!m.lod[k])
        {
            indices->push_back(m.triangles[k * 3]);
            indices->push_back(m.triangles[k * 3 + 1]);
            indices->push_back(m.triangles[k * 3 + 2]);
        }
    const int farIndices = int(indices->size());
    for (std::size_t k = 0; k < m.lod.size(); ++k)
        if (m.lod[k])
        {
            indices->push_back(m.triangles[k * 3]);
            indices->push_back(m.triangles[k * 3 + 1]);
            indices->push_back(m.triangles[k * 3 + 2]);
        }
    const int totalIndices = int(indices->size());
    // The thinner meshes after them.
    int thin[3] = { totalIndices, totalIndices, totalIndices };
    if (m.thinned)
    {
        const std::vector<std::uint32_t> far(indices->begin(), indices->begin() + farIndices);
        std::vector<std::uint32_t> more;
        for (int k = 0; k < 2; ++k)
        {
            if (m.hasNearLod)
                modelview::thinTree(*verts, far, float(m.tall), k ? kFaintShare : kThinShare, more);
            else
                modelview::thinSolid(*verts, far, float(m.tall) / ((k ? kFaintPixels : kThinPixels) * 1.25f), more);
            thin[k + 1] = totalIndices + int(more.size());
            m.thinCount[k] = (thin[k + 1] - thin[k]) / 3;
        }
        indices->insert(indices->end(), more.begin(), more.end());
    }
    const std::array<int, 3> ends{ thin[0], thin[1], thin[2] };
    glthread::post(m_renderer, [this, model, verts, indices, farIndices, totalIndices, ends]() {
        if (std::size_t(model) >= m_glModelMeshes.size())
            m_glModelMeshes.resize(std::size_t(model) + 1);
        GpuModelMesh& mesh = m_glModelMeshes[std::size_t(model)];
        if (mesh.vbo)
            glDeleteBuffers(1, &mesh.vbo);
        if (mesh.ebo)
            glDeleteBuffers(1, &mesh.ebo);
        glGenBuffers(1, &mesh.vbo);
        glBindBuffer(GL_ARRAY_BUFFER, mesh.vbo);
        glBufferData(GL_ARRAY_BUFFER, GLsizeiptr(verts->size() * sizeof(float)), verts->data(), GL_STATIC_DRAW);
        glGenBuffers(1, &mesh.ebo);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, mesh.ebo);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, GLsizeiptr(indices->size() * sizeof(std::uint32_t)), indices->data(),
                     GL_STATIC_DRAW);
        mesh.farIndices = farIndices;
        mesh.totalIndices = totalIndices;
        std::copy(ends.begin(), ends.end(), mesh.thinEnds);
    });
}

void ThrashRenderer::flushModels()
{
    if (m_modelGroupStart >= m_modelInstances.size())
        return;
    ModelDrawGroup group{};
    group.afterBatch = x86::reg32(m_batches.size());
    group.scaleX = m_modelGroupProj[0];
    group.scaleY = m_modelGroupProj[1];
    group.centreX = m_modelGroupProj[2];
    group.centreY = m_modelGroupProj[3];
    group.clipMinX = m_modelGroupClip[0];
    group.clipMinY = m_modelGroupClip[1];
    group.clipMaxX = m_modelGroupClip[2];
    group.clipMaxY = m_modelGroupClip[3];
    group.gamma = m_modelGroupGamma;
    group.fogTable = m_modelGroupFogTable;
    group.fogged = m_modelGroupFogged;
    group.instanceOffset = m_modelGroupStart;
    group.instanceCount = x86::reg32(m_modelInstances.size()) - m_modelGroupStart;
    m_modelGroups.push_back(group);
    m_modelGroupStart = x86::reg32(m_modelInstances.size());
}

void ThrashRenderer::drawModelBasis(int model, const double foot[3], const double X[3], const double Y[3],
                                    const double Z[3], double screenHeight, x86::reg32 rgb, const float* positions, float fogMost)
{
    ModelSet& set = *m_models;
    const ModelSet::Model& m = set.models[std::size_t(model)];
    // How tall it stands on the screen, for its near-only triangles.
    const double middle = std::max(kNearestZ, foot[2] + 0.5 * Y[2]);
    // The mirror's view (the frame's second) a small picture: its trees always the far ones.
    const float pixels = float(screenHeight * std::fabs(set.scaleY) / middle);
    const bool near = set.view <= 1 && pixels >= kNearPixels;

    // GPU-instanced fast path for static meshes (animated objects and NFS_MODELS_GPU=0 use CPU path below).
    if (m_modelsGpu && positions == nullptr && set.treeDepth[1] > 1.0)
    {
        ensureModelGpuMesh(model);
        const x86::reg32 second = m.land ? m_textures[modelTexture(model, true)].index : 0;
        const Texture& own = m_textures[modelTexture(model)];
        const bool fogged = (m_fogMode & 0x3) == 0x2;
        const bool pendingVerts = m_vertexCount != (m_batches.empty() ? 0 : m_batches.back().end);
        const bool hasOpen = m_modelGroupStart < m_modelInstances.size();
        const bool stateChanged = hasOpen && (
            pendingVerts
            || m_modelGroupProj[0] != float(set.scaleX) || m_modelGroupProj[1] != float(set.scaleY)
            || m_modelGroupProj[2] != float(set.centreX) || m_modelGroupProj[3] != float(set.centreY)
            || m_modelGroupClip[0] != m_clipMinX || m_modelGroupClip[1] != m_clipMinY
            || m_modelGroupClip[2] != m_clipMaxX || m_modelGroupClip[3] != m_clipMaxY
            || m_modelGroupGamma != m_gamma
            || m_modelGroupFogTable != m_fogTableIndex
            || m_modelGroupFogged != fogged);
        if (stateChanged)
        {
            flush();
            flushModels();
        }
        else if (!hasOpen && pendingVerts)
        {
            flush();
        }
        if (m_modelGroupStart == m_modelInstances.size())
        {
            m_modelGroupProj[0] = float(set.scaleX);
            m_modelGroupProj[1] = float(set.scaleY);
            m_modelGroupProj[2] = float(set.centreX);
            m_modelGroupProj[3] = float(set.centreY);
            m_modelGroupClip[0] = m_clipMinX;
            m_modelGroupClip[1] = m_clipMinY;
            m_modelGroupClip[2] = m_clipMaxX;
            m_modelGroupClip[3] = m_clipMaxY;
            m_modelGroupGamma = m_gamma;
            m_modelGroupFogTable = m_fogTableIndex;
            m_modelGroupFogged = fogged;
        }
        QueuedModelInstance inst{};
        inst.model = model;
        inst.texture = own.index;
        inst.second = second;
        inst.land = m.land;
        inst.glow = m.glow;
        inst.flow = m.flow ? float(std::fmod(std::max(0.0, set.seconds) / std::max(0.05, m.period), 1.0)) : -1.0f;
        static const bool s_thin = settingOn("NFS_MODELS_THIN");
        inst.near = near && m.hasNearLod;
        inst.thin = !s_thin || !m.thinned || pixels >= kThinPixels ? 0 : pixels >= kFaintPixels ? 1 : 2;
        inst.cutout = m.cutout;
        inst.nearest = float(foot[2] - m.radius * std::sqrt(dot3(Y, Y)));
        inst.gpu.foot[0] = float(foot[0]);
        inst.gpu.foot[1] = float(foot[1]);
        inst.gpu.foot[2] = float(foot[2]);
        inst.gpu.depthOffset = float(set.treeDepth[0]);
        inst.gpu.axisX[0] = float(X[0]);
        inst.gpu.axisX[1] = float(X[1]);
        inst.gpu.axisX[2] = float(X[2]);
        inst.gpu.depthScale = float(set.treeDepth[1]);
        inst.gpu.axisY[0] = float(Y[0]);
        inst.gpu.axisY[1] = float(Y[1]);
        inst.gpu.axisY[2] = float(Y[2]);
        inst.gpu.color = (rgb & 0x00ffffffu) | 0xff000000u;
        inst.gpu.axisZ[0] = float(Z[0]);
        inst.gpu.axisZ[1] = float(Z[1]);
        inst.gpu.axisZ[2] = float(Z[2]);
        inst.gpu.fogMost = fogMost;
        m_modelInstances.push_back(inst);
        if (set.trace)
        {
            ++set.tracedTrees;
            set.tracedTriangles += unsigned(inst.near ? m.lod.size() : inst.thin ? std::size_t(m.thinCount[inst.thin - 1]) : std::size_t(m.farTriangleCount));
        }
        return;
    }

    if (m.glow)
        return;
    // Its own state, the game's put back after.
    flush();
    flushModels();
    const x86::reg32 texture = m_texture, levels = m_textureLevels;
    const int format = m_textureFormat, textureModel = m_textureModel;
    const bool shadow = m_textureShadow, light = m_textureLight, wetStreak = m_textureWetStreak,
               pool = m_texturePool, sign = m_textureSign, glass = m_textureGlass,
               leaves = m_textureLeaves, skid = m_textureSkid;
    const bool zTest = m_zTest, zBuffer = m_zBuffer, always = m_depthAlways, blend = m_alphaBlend, cull = m_cull,
               key = m_chromaKey, wrapS = m_wrapS, wrapT = m_wrapT, carSurface = m_carSurface;
    const x86::reg32 cullMode = m_cullMode;
    const float alphaRef = m_alphaTestRef, colorFactor = m_colorFactor, alphaFactor = m_alphaFactor;

    const Texture& own = m_textures[modelTexture(model)];
    m_texture = own.index;
    m_textureLevels = own.levels;
    m_textureFormat = 0;
    m_textureModel = -1;
    m_textureShadow = m_textureLight = m_textureWetStreak = m_texturePool = m_textureSign = m_textureGlass
        = m_textureLeaves = m_textureSkid = false;
    m_zTest = m_zBuffer = true;
    m_depthAlways = false;
    m_alphaBlend = true;
    m_cull = false;
    m_cullMode = 0;
    m_chromaKey = false;
    m_wrapS = m_wrapT = false;
    m_carSurface = false;
    m_alphaTestRef = kAlphaRef;
    m_colorFactor = m_alphaFactor = 1.0f;
    m_drawingModel = true;

    const std::size_t count = m.vertices.size() / 6;
    std::vector<ModelCorner>& corners = set.corners;
    corners.resize(count);
    for (std::size_t i = 0; i < count; ++i)
    {
        const float* v = &m.vertices[i * 6];
        const float shade = v[5] < 0.0f ? (-v[5] - std::floor(-v[5])) * 2.0f : v[5];   // (under 0: a wall's colour is in it, thrashrenderer.cpp)
        const float* p = positions ? positions + i * 3 : v;   // an animation's frame, or the mesh at rest
        ModelCorner& c = corners[i];
        c.x = foot[0] + p[0] * X[0] + p[1] * Y[0] + p[2] * Z[0];
        c.y = foot[1] + p[0] * X[1] + p[1] * Y[1] + p[2] * Z[1];
        c.z = foot[2] + p[0] * X[2] + p[1] * Y[2] + p[2] * Z[2];
        c.s = double(v[3]) * kGlideSpan;
        c.t = double(v[4]) * kGlideSpan;
        x86::reg32 colour = 0xff000000u;
        for (int k = 0; k < 3; ++k)
            colour |= x86::reg32(std::min(255.0f, float(rgb >> (8 * k) & 0xff) * shade + 0.5f)) << (8 * k);
        c.color = colour;
    }
    /* Each corner onto the screen once, as emitModelTriangle puts one; a
     * triangle wholly past the near plane takes its three as they are, one cut
     * by it is clipped (emitModelTriangle). */
    std::vector<ThrashVertex>& screen = set.screen;
    screen.resize(count);
    for (std::size_t i = 0; i < count; ++i)
    {
        const ModelCorner& c = corners[i];
        if (c.z < kNearestZ)
            continue;
        const double w = 1.0 / c.z;
        ThrashVertex& out = screen[i];
        out.x = float(set.centreX + set.scaleX * c.x * w);
        out.y = float(set.centreY + set.scaleY * c.y * w);
        out.z = float(set.treeDepth[0] + set.treeDepth[1] * (1.0 - std::min(1.0, w)));
        out.oow = float(w);
        out.u = float(c.s * w);
        out.v = float(c.t * w);
        out.color = c.color;
        out.combine[2] = 0;
        std::memset(out.carPos, 0, sizeof out.carPos);
    }
    for (std::size_t k = 0; k < m.lod.size(); ++k)
    {
        if (m.lod[k] && !near)
            continue;
        const std::uint32_t a = m.triangles[k * 3], b = m.triangles[k * 3 + 1], c = m.triangles[k * 3 + 2];
        const bool inA = corners[a].z >= kNearestZ, inB = corners[b].z >= kNearestZ, inC = corners[c].z >= kNearestZ;
        if (!inA && !inB && !inC)
            continue;
        if (inA && inB && inC)
        {
            ThrashVertex* out = reserveTriangle();
            out[0] = screen[a];
            out[1] = screen[b];
            out[2] = screen[c];
            finishTriangle(out);
            if (set.trace)
                ++set.tracedTriangles;
            continue;
        }
        const ModelCorner three[3] = { corners[a], corners[b], corners[c] };
        emitModelTriangle(three);
    }
    if (set.trace)
        ++set.tracedTrees;
    flush();

    m_drawingModel = false;
    m_texture = texture;
    m_textureLevels = levels;
    m_textureFormat = format;
    m_textureModel = textureModel;
    m_textureShadow = shadow;
    m_textureLight = light;
    m_textureWetStreak = wetStreak;
    m_texturePool = pool;
    m_textureSign = sign;
    m_textureGlass = glass;
    m_textureLeaves = leaves;
    m_textureSkid = skid;
    m_zTest = zTest;
    m_zBuffer = zBuffer;
    m_depthAlways = always;
    m_alphaBlend = blend;
    m_cull = cull;
    m_cullMode = cullMode;
    m_chromaKey = key;
    m_wrapS = wrapS;
    m_wrapT = wrapT;
    m_carSurface = carSurface;
    m_alphaTestRef = alphaRef;
    m_colorFactor = colorFactor;
    m_alphaFactor = alphaFactor;
}

}  // namespace win32
