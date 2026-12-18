#include <lib/thrashrenderer.h>
#include <lib/renderer.h>
#include <lib/glcompat.h>
#include <lib/glfuncs.h>
#include <lib/glthread.h>
#include <lib/modelfin.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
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
constexpr float kNearPixels = 70.0f;      // a tree this tall on the screen gets its near-only triangles
constexpr float kAlphaRef = 0.5f;         // the leaves cut out where their alpha is below
constexpr double kRowFar = 300.0;         // m: a field's or a forest's card farther than this is the game's (drawModelRow)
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
    bool hidden = false;   // "-  -  hide": the game's picture drawn as nothing (its field's other cards stand for it)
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
    for (const std::string& line : all)
    {
        const std::vector<std::string> w = words(line);
        if (w.size() == 7 && w[0] == "v")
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
    return count > 0 && !model.triangles.empty();
}

/* The picture and its smaller levels, each keeping as much of the leaves as
 * the whole one does at the alpha test's level (a plain average thins a
 * cut-out to nothing far off): its alpha scaled until the share above
 * kAlphaRef is the whole picture's. */
std::shared_ptr<std::vector<std::vector<unsigned char>>> readPicture(const std::string& path, int& side)
{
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
    auto levels = std::make_shared<std::vector<std::vector<unsigned char>>>();
    std::vector<unsigned char> whole(std::size_t(side) * side * 4);
    for (int y = 0; y < side; ++y)
        std::memcpy(&whole[std::size_t(y) * side * 4], static_cast<const unsigned char*>(rgba->pixels) + std::size_t(y) * rgba->pitch,
                    std::size_t(side) * 4);
    SDL_DestroySurface(rgba);
    const unsigned char ref = (unsigned char)(kAlphaRef * 255.0f);
    auto coverage = [ref](const std::vector<unsigned char>& texels, double scale) {
        std::size_t above = 0, count = texels.size() / 4;
        for (std::size_t i = 0; i < count; ++i)
            above += double(texels[i * 4 + 3]) * scale > double(ref);
        return count ? double(above) / double(count) : 0.0;
    };
    const double wanted = coverage(whole, 1.0);
    levels->push_back(std::move(whole));
    for (int at = side / 2; at >= 1; at /= 2)
    {
        const std::vector<unsigned char>& up = levels->back();
        const int from = at * 2;
        std::vector<unsigned char> next(std::size_t(at) * at * 4);
        for (int y = 0; y < at; ++y)
            for (int x = 0; x < at; ++x)
            {
                double sum[4] = {}, weight = 0;
                for (int k = 0; k < 4; ++k)
                {
                    const unsigned char* p = &up[(std::size_t(y * 2 + k / 2) * from + std::size_t(x * 2 + k % 2)) * 4];
                    const double a = p[3] / 255.0 + 1e-3;   // the see-through ones' colour counts a little
                    for (int c = 0; c < 3; ++c)
                        sum[c] += p[c] * a;
                    sum[3] += p[3];
                    weight += a;
                }
                unsigned char* q = &next[(std::size_t(y) * at + std::size_t(x)) * 4];
                for (int c = 0; c < 3; ++c)
                    q[c] = (unsigned char)std::lround(std::min(255.0, sum[c] / weight));
                q[3] = (unsigned char)std::lround(sum[3] / 4.0);
            }
        // The scale whose share above the test is the whole picture's (by halves).
        double low = 0.5, high = 4.0;
        for (int step = 0; step < 14; ++step)
        {
            const double mid = 0.5 * (low + high);
            (coverage(next, mid) < wanted ? low : high) = mid;
        }
        for (std::size_t i = 0; i < next.size() / 4; ++i)
            next[i * 4 + 3] = (unsigned char)std::min(255.0, std::round(next[i * 4 + 3] * high));
        levels->push_back(std::move(next));
    }
    return levels;
}

}  // namespace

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
                    if (!(model.rowHeight > 0.0 && model.rowLength > 0.1))
                        model.row = false;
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

void ThrashRenderer::setModelCameraSource(ModelCameraSource source)
{
    s_cameraSource = source;
}

void ThrashRenderer::modelViewBegun()
{
    if (!m_models)
        return;
    m_models->known = false;
    m_models->stale = true;
    ++m_models->view;
}

void ThrashRenderer::modelFrameDone()
{
    if (!m_models)
        return;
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
            set.tracedTrees = set.tracedTriangles = set.tracedFrames = 0;
            set.tracedViews = set.tracedCards = set.tracedBlind = 0;
            set.tracedNs = now;
        }
    }
}

/* The model's picture as one of the game's textures, at an address of its
 * own: uploaded again after the game's are all let go (resetTextures). */
x86::reg32 ThrashRenderer::modelTexture(int model)
{
    ModelSet::Model& m = m_models->models[std::size_t(model)];
    auto found = m_textures.find(m.address);
    if (found != m_textures.end())
        return found->first;
    Texture texture{};
    texture.index = m_nextTexture++;
    texture.size = x86::reg32(m.side);
    texture.levels = x86::reg32(m.levels->size());
    texture.format = 0;
    m_textures.emplace(m.address, texture);
    const x86::reg32 index = texture.index;
    const int side = m.side;
    std::shared_ptr<const std::vector<std::vector<unsigned char>>> levels = m.levels;
    glthread::post(m_renderer, [this, index, side, levels]() {
        if (index >= m_glTextures.size())
            m_glTextures.resize(index + 1, 0);
        GLuint& name = m_glTextures[index];
        if (name)
            glDeleteTextures(1, &name);
        glGenTextures(1, &name);
        glBindTexture(GL_TEXTURE_2D, name);
        glTexStorage2D(GL_TEXTURE_2D, GLsizei(levels->size()), GL_RGBA8, side, side);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        int at = side;
        for (std::size_t level = 0; level < levels->size(); ++level, at = std::max(1, at / 2))
            glTexSubImage2D(GL_TEXTURE_2D, GLint(level), 0, 0, at, at, GL_RGBA, GL_UNSIGNED_BYTE,
                            (*levels)[level].data());
        glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    });
    return m.address;
}

/* A triangle of a tree's card: the tree it tells drawn, once a view (true),
 * or the triangle drawn as the game has it (false: no camera known). */
bool ThrashRenderer::drawModelFin(const ThrashVertex* fin)
{
    ModelSet& set = *m_models;
    if (set.models[std::size_t(m_textureModel)].hidden)
    {
        // Drawn as nothing (another card of its field stands for it) -- but far off, as the game draws it (kRowFar).
        const float nearest = std::max(std::max(fin[0].oow, fin[1].oow), fin[2].oow);
        return !(nearest > 0.0f && 1.0 / nearest > kRowFar);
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
    modelfin::Frame frame;
    if (!modelfin::cardFrame(corners, { set.scaleX, set.scaleY, set.centreX, set.centreY }, upKnown ? worldUp : nullptr,
                             frame))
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
    // Which edge is the trunk, and whether its tree is drawn already in this view.
    modelfin::Trees::Placed tree;
    if (!set.trees.card(frame, tree))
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
    if (!(height > 0.2 && height < 40.0))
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
    long long first = 0;
    const int count = modelfin::rowSlots(from, to, slot, kMostSlots, first);
    for (int k = 0; k < count; ++k)
    {
        const double at = (double(first + k) + 0.5) * slot;
        const double s = axis == 0 ? base : at, t = axis == 0 ? at : base;
        double foot[3];
        for (int c = 0; c < 3; ++c)
            foot[c] = origin[c] + s * along[c] + t * down[c];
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
        const bool turned = ((gx * 73856093LL) ^ (gz * 19349663LL)) & 1;
        double way[3];
        for (int c = 0; c < 3; ++c)
            way[c] = turned ? -right[c] : right[c];
        drawModel(model, foot, up, way, 0.5 * length, height, rgb);
    }
    return true;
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
        }
        finishTriangle(out);
        if (set.trace)
            ++set.tracedTriangles;
    }
}

void ThrashRenderer::drawModel(int model, const double foot[3], const double up[3], const double right[3],
                               double reach, double height, x86::reg32 rgb)
{
    ModelSet& set = *m_models;
    const ModelSet::Model& m = set.models[std::size_t(model)];
    double across[3];
    cross3(right, up, across);
    double X[3], Y[3], Z[3];
    for (int c = 0; c < 3; ++c)
    {
        X[c] = right[c] * reach;
        Y[c] = up[c] * height;
        Z[c] = across[c] * reach;
    }
    // How tall it stands on the screen, for its near-only triangles.
    const double middle = std::max(kNearestZ, foot[2] + 0.5 * Y[2]);
    // The mirror's view (the frame's second) a small picture: its trees always the far ones.
    const bool near = set.view <= 1 && float(height * std::fabs(set.scaleY) / middle) >= kNearPixels;

    // Its own state, the game's put back after.
    flush();
    const x86::reg32 texture = m_texture, levels = m_textureLevels;
    const int format = m_textureFormat, textureModel = m_textureModel;
    const bool shadow = m_textureShadow, light = m_textureLight, wetStreak = m_textureWetStreak,
               sign = m_textureSign, glass = m_textureGlass, skid = m_textureSkid;
    const bool zTest = m_zTest, zBuffer = m_zBuffer, always = m_depthAlways, blend = m_alphaBlend, cull = m_cull,
               key = m_chromaKey, wrapS = m_wrapS, wrapT = m_wrapT, carSurface = m_carSurface;
    const x86::reg32 cullMode = m_cullMode;
    const float alphaRef = m_alphaTestRef, colorFactor = m_colorFactor, alphaFactor = m_alphaFactor;

    const Texture& own = m_textures[modelTexture(model)];
    m_texture = own.index;
    m_textureLevels = own.levels;
    m_textureFormat = 0;
    m_textureModel = -1;
    m_textureShadow = m_textureLight = m_textureWetStreak = m_textureSign = m_textureGlass = m_textureSkid = false;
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
        ModelCorner& c = corners[i];
        c.x = foot[0] + v[0] * X[0] + v[1] * Y[0] + v[2] * Z[0];
        c.y = foot[1] + v[0] * X[1] + v[1] * Y[1] + v[2] * Z[1];
        c.z = foot[2] + v[0] * X[2] + v[1] * Y[2] + v[2] * Z[2];
        c.s = double(v[3]) * kGlideSpan;
        c.t = double(v[4]) * kGlideSpan;
        x86::reg32 colour = 0xff000000u;
        for (int k = 0; k < 3; ++k)
            colour |= x86::reg32(std::min(255.0f, float(rgb >> (8 * k) & 0xff) * v[5] + 0.5f)) << (8 * k);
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
    m_textureSign = sign;
    m_textureGlass = glass;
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
