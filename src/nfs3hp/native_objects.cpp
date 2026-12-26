#include <nfs3hp.h>
#include "native_guest.h"
#include "native_object_shapes.h"
#include <SDL3/SDL.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <string>
#include <unordered_map>
#include <vector>

/* Port: trees and lamp posts knocked down like the signs (NFS_KNOCK_TREES).
 *
 * How the game knocks a sign down.  A car's touch of a track object
 * (sub_430da0) asks sub_41d350(car, index) what to do; index is the object's
 * place among its block's REFXOBJ records ([[car+0xc]+0x5a4], 20 bytes each:
 * the point it stands on at +0, its global number at +0xe, its kind at +0x13).
 * Each global number has three bytes at 0x5dd230: 0xff standing, 0xfe lying
 * (the way it fell in the second byte, its yaw in the third), anything else
 * the slot of the animation it is flying through.  Kind 2 is a sign: standing
 * and hit at 11 (|vx| + |vz|, m/s; a cop at any speed) or more, it is given an
 * animation slot (sub_40f3b0: 24 bytes from 0x56f234 -- the animation, its
 * start on the race clock, its flags), keyframed, the slow one (2) below 25
 * and the fast one (3) above; and the answer is -1, nothing to bounce off.
 * Below that speed, and for kind 1 -- everything else solid, the trees and
 * lamp posts among it -- the answer is 1: the car bounces off.  The game never
 * stands a sign up again until the next race (sub_41de40).
 *
 * Here a kind-1 object whose model (its XOBJ, type 4, crossno = index, in one
 * of its block's four lists at +0x564) is a lamp post -- tall and thin -- or a
 * tree -- 2.5 to 45 m tall, within 10 m of its foot, one to two quads (a
 * billboard or two crossed: Redrock's and Hometown's trees, Atlantica's palms,
 * Country Woods' pines; nearly every kind-1 object is one) -- is taken
 * as a sign for that one question (its kind 2 while sub_41d350 runs), so it is
 * knocked down at the same speeds.  Then:
 *   - it always flies the slow animation, and slower than a sign (kSpin), the
 *     heavier the slower: it is played at that share of the clock;
 *   - the car loses what an inelastic hit with that mass takes away from its
 *     speed on the ground: v * m / (m + mass), m kCarMass;
 *   - after NFS_KNOCK_RESPAWN seconds (10) it stands again, once no car is within kClearance.
 * NFS_KNOCK_TREES (on; 0 or off: they stand as the game has them),
 * NFS_TREE_MASS and NFS_LAMP_MASS (1: times 150 and 70 kg; 0 for no slowing),
 * NFS_KNOCK_TRACE logs every touch.
 *
 * Objects hit by their own walls (NFS_OBJECT_SHAPES).  The game's touch test
 * (sub_430da0) takes each object of the car's block as a circle round the
 * point it stands on, the record's +0xc word (halved for kind 1) its radius
 * -- an eighth of how far the model reaches, on every track: on Atlantica
 * 0.5 m for a pillar 6 m across, elsewhere 3.9 m for a wall 58 m long -- and asks
 * sub_430ce0 whether the car's box (its half width +0x114 across +0xc0, its
 * half length +0x11c along +0xd8) reaches that circle; and it looks only at
 * the car's own block.  A car drove through most of a boulder in the lane,
 * of a pillar or a wall standing out from the side -- all but a small round
 * patch of it -- and through anything of the next block.  Now
 * (objectTouch, at 0x430eaf, tools/apply_object_shapes.py) a kind-1 object
 * that is neither a tree nor a lamp post is hit by its own model: each of its
 * polygons that stands up (a normal within kWall.steepest of level, kWall.least
 * tall), cut to the car's height (kWall.below to kWall.above of its centre)
 * and seen from above, against the car's box (native_object_shapes.h: the
 * separating axes).  The piece it is deepest in gives the game's circle to
 * bounce off: a point behind the car on the way out of the wall, with the
 * radius that puts its edge on the wall's face, so sub_42efe0 pushes the
 * car's deepest corner back to the face and takes the speed into it as from
 * any object.  A floor, a slope, a ribbon of ground and a beam overhead are
 * not walls.  objectNeighbours (after sub_430da0 in sub_4311d0) asks the same
 * of the blocks either side of the car's, its block lent to theirs for the
 * call, those walls alone.  NFS_OBJECT_SHAPES (on; 0/off the game's test),
 * NFS_OBJECT_TRACE logs every hit.
 *
 * The scenery's walls in the road (NFS_SCENERY_WALLS, on): the polygons of
 * a block's scenery levels that stand up inside the road's walls -- a planter,
 * a pillar, a board across a lane, which the game never tested at all -- hit
 * the same way (sceneryOf, sceneryTouch), and steered round by the opponents
 * (hardObjects).  TECHNICAL.md, "The scenery's walls in the road". */
namespace nfs3hp
{

void wallForget();   // native_effects.cpp: a hit not the walls'
void groundBoxes(win32::WinApplication* app, x86::reg32 first, x86::reg32 last, std::vector<std::array<std::array<float, 3>, 4>>& walls);   // native_ground.cpp
void groundCases(win32::WinApplication* app, x86::reg32 first, x86::reg32 last, std::vector<std::array<std::array<float, 3>, 4>>& feet);
int groundSmash(win32::WinApplication* app, x86::reg32 global);
bool groundKeeps(win32::WinApplication* app, float x, float z);
void throwShards(const float at[3], const float velocity[3], float wide, float high, bool board);   // native_particles.cpp

namespace
{

// The game's.
constexpr x86::reg32 kRaceClock = 0x7d3684;          // 64 ticks a second
constexpr x86::reg32 kObjectStates = 0x5dd230;       // 3 bytes a global number
constexpr x86::reg32 kObjectStateCount = 0x200;
constexpr x86::reg32 kAnimSlots = 0x56f234;          // 24 bytes a slot
constexpr x86::reg32 kAnimSlotSize = 0x18;
constexpr x86::reg32 kAnimSlotStart = 4;             // its start on the race clock
constexpr x86::reg32 kAnimations = 0x570a34;         // the knock-down animations, a pointer each
constexpr x86::reg32 kSlowKnock = 2;                 // the animation below 25 m/s
constexpr x86::reg32 kCarBlock = 0xc;                // car: its track block
constexpr x86::reg32 kCarPosition = 0x98, kCarVelocity = 0xa4, kCarForward = 0xd8;
constexpr x86::reg32 kPlayerCar = 0x5efa48;
constexpr x86::reg32 kCarList = 0x5efc48, kCarCount = 0x5efda0;   // the race's cars, a pointer each
constexpr x86::reg32 kMaxCars = 16;
constexpr x86::reg32 kBlocks = 0x571370, kBlockSize = 0x5c0, kBlockCount = 0x5dd83c;   // the track's blocks; the last one's number
constexpr x86::reg32 kBlockRefs = 0x5a4;             // block: its REFXOBJ records
constexpr x86::reg32 kBlockRefCount = 0x5a0;
constexpr x86::reg32 kBlockObjectLists = 0x564;      // block: four object lists, 8 bytes each
constexpr x86::reg32 kRefSize = 20, kRefGlobal = 0xe, kRefKind = 0x13;
constexpr x86::reg8 kKindSolid = 1, kKindSign = 2;
constexpr x86::reg8 kStanding = 0xff, kLying = 0xfe;
constexpr x86::reg32 kXobjSize = 0x34, kXobjType = 0, kXobjCross = 4, kXobjPoint = 0xc, kXobjVerts = 0x20, kXobjVertList = 0x24;
constexpr x86::reg32 kXobjStatic = 4;
constexpr x86::reg32 kXobjPolygons = 0x2c, kXobjPolygonList = 0x30, kPolygonSize = 14;   // 4 vertex numbers (words) first
constexpr x86::reg32 kCarHeight = 0x9c, kCarRight = 0xc0;
constexpr x86::reg32 kCarHalfWidth = 0x114, kCarHalfLength = 0x11c, kCarReach = 0x120;
// sub_430da0's frame: the car, the object's number, its radius, its point, sub_430ce0's answer.
constexpr x86::reg32 kTouchCar = x86::reg32(-0x10), kTouchIndex = x86::reg32(-0x14), kTouchRadius = x86::reg32(-0x1c);
constexpr x86::reg32 kTouchPoint = x86::reg32(-0x3c), kTouchOffset = x86::reg32(-0x54);
constexpr x86::reg32 kObjectTouch = 0x430da0;
constexpr x86::reg32 kCarHitBy = 0x170, kCarHitAt = 0x178, kCarHit = 0x168, kCarFlags = 0x200;
constexpr x86::reg32 kTouchedObject = 0x6000a;      // [car+0x170] after a track object's hit
constexpr float kHitKept = 0.5f;                     // [0x53745c]: of [car+0x168] after one
constexpr x86::reg8 kFlagAfterHit = 2;               // [car+0x200]: sub_406120 after a hit
constexpr x86::reg32 kBump = 0x471440, kPushBack = 0x42efe0, kAfterHit = 0x406120;
// A block's vertices, and its polygons at eleven levels: 4 and 5 its most detailed
// (the track's buildings, walls and fences; 5 only on some tracks, all of it fences),
// 6 the road, 7 to 10 the scenery's objects.
constexpr x86::reg32 kBlockVertexCount = 0x58, kBlockVertices = 0x70;
constexpr x86::reg32 kBlockLevelCounts = 0, kBlockLevelLists = 0x2c;
// The track's nodes ([0x5dd948], 0x24 bytes each): the middle (16.16) at +0, its
// right (signed bytes) at +0x18, the walls' distances left and right (16.16) at +0x1c, +0x20.
constexpr x86::reg32 kNodes = 0x5dd948, kNodeCount = 0x5dd940, kNodeSize = 0x24;
constexpr x86::reg32 kNodeRight = 0x18, kNodeLeftWall = 0x1c, kNodeRightWall = 0x20;
// The track's pictures' records ([0x552df4], [0x552df8] of them, 47 bytes each, the
// FRD's texture blocks): a polygon's picture is the word at +8 (low 11 bits); the
// record's flags at +0x28: 4 cut out by its key (trees, hedges, railings), 2 blended
// (shade and fades: the game sorts them and draws them last, native_vertices.cpp).
constexpr x86::reg32 kPictures = 0x552df4, kPictureCount = 0x552df8, kPictureSize = 47, kPictureFlags = 0x28;
constexpr x86::reg32 kPolygonPicture = 8, kPictureMask = 0x7ff;
constexpr x86::reg32 kDetailLevel = 4;              // a block's most detailed polygons
constexpr x86::reg8 kSeeThrough = 4 | 2;
constexpr x86::reg8 kCutOut = 4, kBlended = 2;
constexpr x86::reg32 kPictureCorners = 8, kPictureQfs = 45;   // a record's four corners' s, t (floats); its .qfs index
constexpr x86::reg32 kTrack = 0x6fd4ac;

// The port's.
struct Heavy
{
    float mass;    // kg, times its NFS_ setting
    float spin;    // the share of the clock its fall is played at
    const char* setting;
};
constexpr Heavy kTree{ 150.0f, 0.5f, "NFS_TREE_MASS" };
constexpr Heavy kLamp{ 70.0f, 0.65f, "NFS_LAMP_MASS" };
constexpr float kCarMass = 1400.0f;                  // kg, every car
constexpr float kRespawnSeconds = 10.0f;             // NFS_KNOCK_RESPAWN
constexpr float kClearance = 5.0f;                   // m: no car this near when it stands again

struct Shape
{
    float lampHeight = 4.0f, lampRadius = 0.6f;               // a lamp post: taller, thinner
    float treeLow = 2.5f, treeHigh = 45.0f, treeRadius = 10.0f; // a tree: a billboard or crossed ones (Rocky Pass's pines, on slopes: up to 41 m from foot to top)
    x86::reg32 treeVerts = 8;
};
constexpr Shape kShape{};
constexpr x86::reg32 kOutline = 96;   // vertices kept of a model, for the opponents' steering

// What of a model is a wall a car hits (objectTouch).
struct Wall
{
    float steepest = 0.75f;    // |normal's y| at most: steeper than about 41 degrees
    float least = 0.3f;        // m tall at least
    float below = 1.0f;        // m under the car's centre ...
    float above = 1.2f;        // ... and over it: the height a car hits at
    x86::reg32 most = 512;     // polygons read of a model
    float firstRadius = 1.0f;  // m: the least radius of the circle given the game
};
constexpr Wall kWall{};

// The scenery's walls (sceneryTouch): which of its polygons, and how they are put for the opponents.
struct SceneryRule
{
    float inside = 0.5f;          // m inside the road's walls at least: none snagged while scraping one
    float meshLeast = 0.6f;       // m tall at least, of the track's own mesh: a kerb or a step is driven over
    float under = 0.5f;           // m under the road ...
    float over = 2.0f;            // ... to over it: the polygon reaches the height a car is at
    float footLow = -0.5f, footHigh = 1.5f;   // m about the road: its foot, for the opponents
    float gap = 1.0f;             // m: feet nearer than this are one thing to steer round
    float longest = 12.0f;        // m: and no longer than this, so a long divider follows the road
    float groundFlat = 0.85f;     // |normal's y| at least: a polygon of the track's mesh that lies flat
    float groundShare = 0.5f;     // of a picture's area on the track's mesh lying flat: the ground's, never a wall
    x86::reg32 mostPerBlock = 4096;
};
constexpr SceneryRule kScenery{};
// The levels whose polygons can stand in the road, and how tall one is to be a wall.
struct SceneryLevel
{
    x86::reg32 level;
    float least;
};
constexpr SceneryLevel kSceneryLevels[] = { { 4, kScenery.meshLeast }, { 5, kScenery.meshLeast }, { 7, kWall.least },
                                            { 8, kWall.least }, { 9, kWall.least }, { 10, kWall.least } };

enum class Kind { Other, Tree, Lamp };

struct Fallen
{
    x86::reg32 ref;          // its REFXOBJ record
    x86::reg32 global;
    x86::sreg32 since;
    Kind kind;
    float owed = 0.0f;       // clock ticks its animation is still to be held back
    x86::sreg32 seen = 0;
};

struct Model
{
    Kind kind = Kind::Other;
    float at[3] = {};        // where it stands (its XOBJ's point)
    float radius = 0.0f;     // how far its model reaches across the ground from there
    bool found = false;      // its model was found
    std::vector<float> outline;   // its vertices across the ground from its point, x z pairs (at most kOutline)
    std::vector<std::array<float, 3>> points;   // its vertices, from its point
    std::vector<std::vector<x86::reg32>> walls; // its polygons that stand up, numbers into points
};
std::unordered_map<x86::reg32, Model> s_kinds;   // by REFXOBJ record
std::vector<Fallen> s_fallen;
x86::reg32 s_ref = 0, s_car = 0;                // the question being asked
Kind s_asked = Kind::Other;
bool s_neighbours = false;                      // objectNeighbours' call of sub_430da0 is on

float settingOf(const char* name, float otherwise)
{
    const char* v = SDL_getenv(name);
    if (!v || !*v)
        return otherwise;
    if (!SDL_strcasecmp(v, "off"))
        return 0.0f;
    return SDL_max(0.0f, float(SDL_atof(v)));
}

bool on()
{
    static const bool enabled = settingOf("NFS_KNOCK_TREES", 1.0f) > 0.0f;
    return enabled;
}

bool tracing()
{
    static const bool trace = SDL_getenv("NFS_KNOCK_TRACE") != nullptr;
    return trace;
}

bool shapesOn()
{
    static const bool enabled = settingOf("NFS_OBJECT_SHAPES", 1.0f) > 0.0f;
    return enabled;
}

bool shapesTraced()
{
    static const bool trace = SDL_getenv("NFS_OBJECT_TRACE") != nullptr;
    return trace;
}

// The polygons of a model that stand up: walls a car hits.
void readWalls(win32::WinApplication* app, x86::reg32 object, Model& model)
{
    const x86::reg32 verts = app->getMemory<x86::reg32>(object + kXobjVerts);
    const x86::reg32 at = app->getMemory<x86::reg32>(object + kXobjVertList);
    const x86::reg32 polygons = app->getMemory<x86::reg32>(object + kXobjPolygons);
    const x86::reg32 list = app->getMemory<x86::reg32>(object + kXobjPolygonList);
    if (!at || !list)
        return;
    for (x86::reg32 v = 0; v < verts; ++v)
        model.points.push_back({ app->getMemory<float>(at + v * 12), app->getMemory<float>(at + v * 12 + 4),
                                 app->getMemory<float>(at + v * 12 + 8) });
    for (x86::reg32 p = 0; p < polygons && p < kWall.most; ++p)
    {
        std::vector<x86::reg32> corners;
        for (x86::reg32 k = 0; k < 4; ++k)
        {
            const x86::sreg32 n = x86::sreg32(int16_t(app->getMemory<uint16_t>(list + p * kPolygonSize + 2 * k)));
            if (n < 0 || x86::reg32(n) >= verts)
                continue;
            if (std::find(corners.begin(), corners.end(), x86::reg32(n)) == corners.end())
                corners.push_back(x86::reg32(n));
        }
        if (corners.size() < 3)
            continue;
        // Newell's normal; and how tall it stands.
        float normal[3] = {}, low = 1e9f, high = -1e9f;
        for (std::size_t k = 0; k < corners.size(); ++k)
        {
            const auto& a = model.points[corners[k]];
            const auto& b = model.points[corners[(k + 1) % corners.size()]];
            normal[0] += (a[1] - b[1]) * (a[2] + b[2]);
            normal[1] += (a[2] - b[2]) * (a[0] + b[0]);
            normal[2] += (a[0] - b[0]) * (a[1] + b[1]);
            low = SDL_min(low, a[1]);
            high = SDL_max(high, a[1]);
        }
        const float length = std::sqrt(normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]);
        if (length <= 0.0f || std::fabs(normal[1]) > kWall.steepest * length || high - low < kWall.least)
            continue;
        model.walls.push_back(corners);
    }
}

const Heavy& heavyOf(Kind kind) { return kind == Kind::Lamp ? kLamp : kTree; }

float massOf(Kind kind)
{
    static const float tree = settingOf(kTree.setting, 1.0f), lamp = settingOf(kLamp.setting, 1.0f);
    return heavyOf(kind).mass * (kind == Kind::Lamp ? lamp : tree);
}

// What the model of the object at `index` of `block` is.
Kind kindOf(win32::WinApplication* app, x86::reg32 block, x86::reg32 index, x86::reg32 ref)
{
    if (const auto known = s_kinds.find(ref); known != s_kinds.end())
        return known->second.kind;
    Model model;
    auto word = [app](x86::reg32 a) { return app->getMemory<x86::reg32>(a); };
    Kind kind = Kind::Other;
    for (x86::reg32 list = 0; list < 4; ++list)
    {
        const x86::reg32 count = word(block + kBlockObjectLists + 8 * list);
        const x86::reg32 objects = word(block + kBlockObjectLists + 8 * list + 4);
        for (x86::reg32 i = 0; objects && i < count && i < 4096; ++i)
        {
            const x86::reg32 object = objects + i * kXobjSize;
            if (word(object + kXobjType) != kXobjStatic || word(object + kXobjCross) != index)
                continue;
            const x86::reg32 verts = word(object + kXobjVerts);
            const x86::reg32 at = word(object + kXobjVertList);
            float low = 1e9f, high = -1e9f, radius = 0.0f;
            for (x86::reg32 v = 0; at && v < verts; ++v)
            {
                const float x = app->getMemory<float>(at + v * 12), y = app->getMemory<float>(at + v * 12 + 4),
                            z = app->getMemory<float>(at + v * 12 + 8);
                low = SDL_min(low, y);
                high = SDL_max(high, y);
                radius = SDL_max(radius, std::sqrt(x * x + z * z));
            }
            const float height = high - low;
            for (x86::reg32 k = 0; k < 3; ++k)
                model.at[k] = app->getMemory<float>(object + kXobjPoint + 4 * k);
            model.radius = radius;
            model.found = verts > 0 && at;
            readWalls(app, object, model);
            {
                const x86::reg32 stride = (verts + kOutline - 1) / kOutline > 1 ? (verts + kOutline - 1) / kOutline : 1;
                for (x86::reg32 v = 0; at && v < verts; v += stride)
                {
                    model.outline.push_back(app->getMemory<float>(at + v * 12));
                    model.outline.push_back(app->getMemory<float>(at + v * 12 + 8));
                }
            }
            if (height >= kShape.lampHeight && radius <= kShape.lampRadius)
                kind = Kind::Lamp;
            else if (height >= kShape.treeLow && height <= kShape.treeHigh && radius <= kShape.treeRadius
                     && verts <= kShape.treeVerts)
                kind = Kind::Tree;
            if (tracing())
                SDL_Log("[KNOCK] model of ref %x: %u verts, %.2f m tall, %.2f m round: %s", unsigned(ref), unsigned(verts),
                        height, radius, kind == Kind::Lamp ? "lamp" : kind == Kind::Tree ? "tree" : "other");
            list = 4;
            break;
        }
    }
    model.kind = kind;
    s_kinds[ref] = model;
    return kind;
}

bool sceneryOn()
{
    static const bool enabled = settingOf("NFS_SCENERY_WALLS", 1.0f) > 0.0f;
    return enabled;
}

// A polygon of a block's scenery that stands up inside the road's walls.
struct ScenePiece
{
    std::vector<std::array<float, 3>> corners;   // world metres
    float x = 0.0f, z = 0.0f, radius = 0.0f;     // across the ground: its middle and reach
    float low = 0.0f, high = 0.0f;
};
// What the opponents steer round: pieces near one another, their feet together.
struct SceneThing
{
    float x = 0.0f, z = 0.0f, radius = 0.0f;
    std::vector<float> outline;                  // x z pairs from (x, z)
};
struct SceneBlock
{
    bool built = false;
    std::vector<ScenePiece> pieces;
    std::vector<SceneThing> things;
};
std::vector<SceneBlock> s_scenery;   // by block number, for this race
/* Each of the track's pictures, whether it is never a wall: see-through (cut
 * out or blended -- trees' and bushes' cards, railings, the shade planes) or
 * the ground's (kScenery.groundShare of its area on the track's mesh lying
 * flat -- grass and rock, which a slope too steep to climb is still only
 * the side of).  Worked out once a race (notWalls). */
std::vector<bool> s_notWall;
/* A cut-out picture's solid texels (assets/collision/cutouts.txt,
 * tools/collision_cutouts.py): kCutGrid x kCutGrid cells, each solid or not, a
 * row at a time from the picture's top.  By the track's picture (record), for
 * this race; a cut-out picture with none is never a wall. */
constexpr int kCutGrid = 16;
struct CutOut
{
    std::uint8_t solid[kCutGrid][kCutGrid];
    float corner[4][2];   // the record's corners' s, t (the polygon's four corners in order)
};
std::unordered_map<x86::reg32, CutOut> s_cutOuts;
constexpr float kCutBand = 1.6f;   // m over a cut-out polygon's foot: the height whose solid part is the wall

/* cutouts.txt's grids for a track, by .qfs index. */
std::unordered_map<x86::reg32, std::array<std::uint8_t, kCutGrid * kCutGrid>> cutGrids(x86::reg32 track)
{
    std::unordered_map<x86::reg32, std::array<std::uint8_t, kCutGrid * kCutGrid>> out;
    const char* base = SDL_GetBasePath();
    const std::string path = std::string(base ? base : "") + "assets/collision/cutouts.txt";
    std::size_t length = 0;
    char* text = static_cast<char*>(SDL_LoadFile(path.c_str(), &length));
    if (!text)
    {
        SDL_Log("[OBJECT] no %s: the cut-out pictures (fences, railings) are never walls", path.c_str());
        return out;
    }
    const std::string all(text, length);
    SDL_free(text);
    bool ours = false;
    std::size_t at = 0;
    while (at < all.size())
    {
        std::size_t end = all.find('\n', at);
        if (end == std::string::npos)
            end = all.size();
        const std::string line = all.substr(at, end - at);
        at = end + 1;
        unsigned number = 0;
        char bits[kCutGrid * kCutGrid / 4 + 2] = {};
        if (SDL_sscanf(line.c_str(), "track %u", &number) == 1)
            ours = number == track;
        else if (ours && SDL_sscanf(line.c_str(), "picture %u %65s", &number, bits) == 2
                 && SDL_strlen(bits) == kCutGrid * kCutGrid / 4)
        {
            std::array<std::uint8_t, kCutGrid * kCutGrid> grid{};
            for (int k = 0; k < kCutGrid * kCutGrid / 4; ++k)
            {
                const char c = bits[k];
                const int nibble = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : 0;
                for (int b = 0; b < 4; ++b)
                    grid[std::size_t(k * 4 + b)] = std::uint8_t(nibble >> (3 - b) & 1);
            }
            out[number] = grid;
        }
    }
    return out;
}

/* A cut-out polygon cut down to its solid part (s_cutOuts): over the polygon --
 * its corners as the record's corners -- the samples within kCutBand of its foot
 * whose picture is solid there; the polygon kept only across their span along
 * its level way (the other way whole).  False when none is solid: no wall. */
bool solidPart(const CutOut& cut, std::vector<std::array<float, 3>>& corners)
{
    if (corners.size() != 4)
        return true;   // a triangle of it: kept whole
    auto at = [&](float a, float b) {
        std::array<float, 3> p{};
        for (int k = 0; k < 3; ++k)
            p[k] = (1 - a) * (1 - b) * corners[0][k] + a * (1 - b) * corners[1][k] + a * b * corners[2][k]
                   + (1 - a) * b * corners[3][k];
        return p;
    };
    // The level way: the edge (0-1, a; or 1-2, b) that rises least for its length.
    auto rise = [&](int i, int j) {
        const float dx = corners[j][0] - corners[i][0], dy = corners[j][1] - corners[i][1], dz = corners[j][2] - corners[i][2];
        return std::fabs(dy) / (std::sqrt(dx * dx + dy * dy + dz * dz) + 1e-6f);
    };
    const bool alongA = rise(0, 1) <= rise(1, 2);
    float foot = 1e9f;
    for (const auto& c : corners)
        foot = SDL_min(foot, c[1]);
    constexpr int kSamples = 24;
    float lo = 2.0f, hi = -1.0f;
    for (int i = 0; i <= kSamples; ++i)
        for (int j = 0; j <= kSamples; ++j)
        {
            const float a = float(i) / kSamples, b = float(j) / kSamples;
            const float y = at(a, b)[1];
            if (y < foot - 0.01f || y > foot + kCutBand)
                continue;
            float st[2];
            for (int k = 0; k < 2; ++k)
                st[k] = (1 - a) * (1 - b) * cut.corner[0][k] + a * (1 - b) * cut.corner[1][k] + a * b * cut.corner[2][k]
                        + (1 - a) * b * cut.corner[3][k];
            const float u = st[0] - std::floor(st[0]), v = st[1] - std::floor(st[1]);
            const int col = SDL_min(kCutGrid - 1, int(u * kCutGrid)), row = SDL_min(kCutGrid - 1, int(v * kCutGrid));
            if (!cut.solid[row][col])
                continue;
            const float level = alongA ? a : b;
            lo = SDL_min(lo, level);
            hi = SDL_max(hi, level);
        }
    if (hi < lo)
        return false;
    lo = SDL_max(0.0f, lo - 0.5f / kSamples);
    hi = SDL_min(1.0f, hi + 0.5f / kSamples);
    if (alongA)
        corners = { at(lo, 0), at(hi, 0), at(hi, 1), at(lo, 1) };
    else
        corners = { at(0, lo), at(1, lo), at(1, hi), at(0, hi) };
    return true;
}

// The node nearest (x, z), by the track's nodes; -1 for none.
x86::sreg32 nearestNode(win32::WinApplication* app, float x, float z)
{
    const x86::reg32 base = app->getMemory<x86::reg32>(kNodes);
    const x86::reg32 count = app->getMemory<x86::reg32>(kNodeCount);
    if (base < 0x400000 || base >= 0x11000000 || count < 2 || count > 50000)
        return -1;
    x86::sreg32 best = -1;
    float nearest = 1e30f;
    for (x86::reg32 k = 0; k < count; ++k)
    {
        const float nx = float(x86::sreg32(app->getMemory<x86::reg32>(base + k * kNodeSize))) / 65536.0f;
        const float nz = float(x86::sreg32(app->getMemory<x86::reg32>(base + k * kNodeSize + 8))) / 65536.0f;
        const float d = (nx - x) * (nx - x) + (nz - z) * (nz - z);
        if (d < nearest)
        {
            nearest = d;
            best = x86::sreg32(k);
        }
    }
    return best;
}

/* s_notWall for this track: the pictures' flags, and how much of each lies
 * flat over the most detailed level of every block. */
void notWalls(win32::WinApplication* app)
{
    auto word = [app](x86::reg32 a) { return app->getMemory<x86::reg32>(a); };
    const x86::reg32 pictures = word(kPictures), count = word(kPictureCount);
    s_notWall.assign(count < 0x10000 ? count : 0, false);
    if (!pictures)
        return;
    std::vector<float> area(s_notWall.size(), 0.0f), flat(s_notWall.size(), 0.0f);
    s_cutOuts.clear();
    const auto grids = cutGrids(word(kTrack));
    const x86::reg32 blocks = word(kBlockCount) + 1;
    for (x86::reg32 number = 0; number < blocks && number < 0x400; ++number)
    {
        const x86::reg32 block = kBlocks + number * kBlockSize;
        const x86::reg32 vertexCount = word(block + kBlockVertexCount), vertices = word(block + kBlockVertices);
        const x86::reg32 polygons = word(block + kBlockLevelCounts + 4 * kDetailLevel);
        const x86::reg32 list = word(block + kBlockLevelLists + 4 * kDetailLevel);
        if (!vertices || !list || vertexCount > 0x10000)
            continue;
        for (x86::reg32 p = 0; p < polygons && p < kScenery.mostPerBlock; ++p)
        {
            const x86::reg32 polygon = list + p * kPolygonSize;
            const x86::reg32 picture = app->getMemory<uint16_t>(polygon + kPolygonPicture) & kPictureMask;
            if (picture >= area.size())
                continue;
            std::array<float, 3> c[4];
            int n = 0;
            for (x86::reg32 k = 0; k < 4; ++k)
            {
                const x86::sreg32 at = x86::sreg32(int16_t(app->getMemory<uint16_t>(polygon + 2 * k)));
                if (at < 0 || x86::reg32(at) >= vertexCount)
                    continue;
                const x86::reg32 v = vertices + x86::reg32(at) * 12;
                c[n++] = { app->getMemory<float>(v), app->getMemory<float>(v + 4), app->getMemory<float>(v + 8) };
            }
            float normal[3] = {};
            for (int k = 0; k < n; ++k)
            {
                const auto& a = c[k];
                const auto& b = c[(k + 1) % n];
                normal[0] += (a[1] - b[1]) * (a[2] + b[2]);
                normal[1] += (a[2] - b[2]) * (a[0] + b[0]);
                normal[2] += (a[0] - b[0]) * (a[1] + b[1]);
            }
            const float length = std::sqrt(normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]);
            if (n < 3 || length <= 0.0f)
                continue;
            area[picture] += length;
            if (std::fabs(normal[1]) > kScenery.groundFlat * length)
                flat[picture] += length;
        }
    }
    for (std::size_t k = 0; k < s_notWall.size(); ++k)
    {
        const x86::reg32 record = pictures + x86::reg32(k) * kPictureSize;
        const x86::reg8 flags = app->getMemory<x86::reg8>(record + kPictureFlags);
        bool not_wall = (flags & kBlended) != 0 || (area[k] > 0.0f && flat[k] > kScenery.groundShare * area[k]);
        if (!not_wall && (flags & kCutOut))
        {
            // A cut-out picture: a wall where it is solid (solidPart), if its shape is known.
            const auto grid = grids.find(app->getMemory<uint16_t>(record + kPictureQfs));
            if (grid == grids.end())
                not_wall = true;
            else
            {
                CutOut cut{};
                for (int r = 0; r < kCutGrid; ++r)
                    for (int c = 0; c < kCutGrid; ++c)
                        cut.solid[r][c] = grid->second[std::size_t(r * kCutGrid + c)];
                for (int i = 0; i < 4; ++i)
                    for (int j = 0; j < 2; ++j)
                        cut.corner[i][j] = app->getMemory<float>(record + kPictureCorners + x86::reg32(i * 8 + j * 4));
                s_cutOuts[x86::reg32(k)] = cut;
            }
        }
        s_notWall[k] = not_wall;
    }
}

/* The block's scenery walls: its polygons at the scenery's four levels and at
 * its two most detailed levels of the track's own mesh (kSceneryLevels) --
 * none of a see-through picture or the ground's (s_notWall) -- that
 * stand up (as a model's walls, kWall; the mesh's kScenery.meshLeast tall),
 * inside the road's walls by kScenery.inside at the nearest node and reaching
 * the height a car is at there -- a planter, a pillar, a board in the road, a
 * building's wall or a fence standing out ahead of the road's own wall -- once
 * a race. */
SceneBlock& sceneryOf(win32::WinApplication* app, x86::reg32 number)
{
    // Another track's (a race's first ticks run before objectsFrame sees the clock start again).
    static x86::reg32 s_track = 0;
    const x86::reg32 track = app->getMemory<x86::reg32>(kBlocks + kBlockVertices) ^ app->getMemory<x86::reg32>(kBlockCount);
    if (track != s_track)
    {
        s_scenery.clear();
        s_track = track;
        notWalls(app);
    }
    if (s_scenery.size() <= number)
        s_scenery.resize(number + 1);
    SceneBlock& scene = s_scenery[number];
    if (scene.built)
        return scene;
    scene.built = true;
    auto word = [app](x86::reg32 a) { return app->getMemory<x86::reg32>(a); };
    auto fixed = [&](x86::reg32 a) { return float(x86::sreg32(word(a))) / 65536.0f; };
    const x86::reg32 block = kBlocks + number * kBlockSize;
    const x86::reg32 vertexCount = word(block + kBlockVertexCount);
    const x86::reg32 vertices = word(block + kBlockVertices);
    const x86::reg32 nodes = word(kNodes);
    if (!vertices || vertexCount > 0x10000)
        return scene;
    for (const SceneryLevel& kind : kSceneryLevels)
    {
        const x86::reg32 level = kind.level;
        const x86::reg32 count = word(block + kBlockLevelCounts + 4 * level);
        const x86::reg32 list = word(block + kBlockLevelLists + 4 * level);
        for (x86::reg32 p = 0; list && p < count && p < kScenery.mostPerBlock; ++p)
        {
            // Never a wall: a see-through picture's, or the ground's (notWalls).
            const x86::reg32 picture = app->getMemory<uint16_t>(list + p * kPolygonSize + kPolygonPicture) & kPictureMask;
            if (picture < s_notWall.size() && s_notWall[picture])
                continue;
            ScenePiece piece;
            std::vector<x86::reg32> seen;
            for (x86::reg32 k = 0; k < 4; ++k)
            {
                const x86::sreg32 n = x86::sreg32(int16_t(app->getMemory<uint16_t>(list + p * kPolygonSize + 2 * k)));
                if (n < 0 || x86::reg32(n) >= vertexCount || std::find(seen.begin(), seen.end(), x86::reg32(n)) != seen.end())
                    continue;
                seen.push_back(x86::reg32(n));
                const x86::reg32 v = vertices + x86::reg32(n) * 12;
                piece.corners.push_back({ app->getMemory<float>(v), app->getMemory<float>(v + 4), app->getMemory<float>(v + 8) });
            }
            if (piece.corners.size() < 3)
                continue;
            // A cut-out picture's polygon: only its solid part a wall (fences, railings), or none.
            if (const auto cut = s_cutOuts.find(picture); cut != s_cutOuts.end() && !solidPart(cut->second, piece.corners))
                continue;
            float normal[3] = {};
            piece.low = 1e9f;
            piece.high = -1e9f;
            for (std::size_t k = 0; k < piece.corners.size(); ++k)
            {
                const auto& a = piece.corners[k];
                const auto& b = piece.corners[(k + 1) % piece.corners.size()];
                normal[0] += (a[1] - b[1]) * (a[2] + b[2]);
                normal[1] += (a[2] - b[2]) * (a[0] + b[0]);
                normal[2] += (a[0] - b[0]) * (a[1] + b[1]);
                piece.low = SDL_min(piece.low, a[1]);
                piece.high = SDL_max(piece.high, a[1]);
                piece.x += a[0] / float(piece.corners.size());
                piece.z += a[2] / float(piece.corners.size());
            }
            const float length = std::sqrt(normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]);
            if (length <= 0.0f || std::fabs(normal[1]) > kWall.steepest * length || piece.high - piece.low < kind.least)
                continue;
            if (groundKeeps(app, piece.x, piece.z))
                continue;
            // Inside the road's walls, at the height a car is at, by the nearest node.
            const x86::sreg32 node = nearestNode(app, piece.x, piece.z);
            if (node < 0)
                continue;
            const x86::reg32 record = nodes + x86::reg32(node) * kNodeSize;
            const float rx = float(x86::sreg8(app->getMemory<x86::reg8>(record + kNodeRight)));
            const float rz = float(x86::sreg8(app->getMemory<x86::reg8>(record + kNodeRight + 2)));
            const float rl = std::hypot(rx, rz);
            const float left = fixed(record + kNodeLeftWall), right = fixed(record + kNodeRightWall);
            const float road = fixed(record + 4);
            if (rl <= 0.0f || (left <= 0.0f && right <= 0.0f))
                continue;
            const float across = ((piece.x - fixed(record)) * rx + (piece.z - fixed(record + 8)) * rz) / rl;
            if (across <= -left + kScenery.inside || across >= right - kScenery.inside)
                continue;
            if (piece.low > road + kScenery.over || piece.high < road - kScenery.under)
                continue;
            for (const auto& c : piece.corners)
                piece.radius = SDL_max(piece.radius, std::hypot(c[0] - piece.x, c[2] - piece.z));
            // Its foot, for the opponents: put with what it is near.
            const std::vector<shapes::Point> foot = shapes::hull(shapes::slice(piece.corners, road + kScenery.footLow, road + kScenery.footHigh));
            scene.pieces.push_back(piece);
            if (foot.size() < 2)
                continue;
            SceneThing* with = nullptr;
            for (SceneThing& thing : scene.things)
            {
                const float apart = std::hypot(thing.x - piece.x, thing.z - piece.z);
                if (apart <= thing.radius + piece.radius + kScenery.gap
                    && apart + piece.radius + thing.radius <= kScenery.longest * 2.0f)
                {
                    with = &thing;
                    break;
                }
            }
            std::vector<shapes::Point> points;
            if (with)
                for (std::size_t k = 0; k + 1 < with->outline.size(); k += 2)
                    points.push_back({ with->x + with->outline[k], with->z + with->outline[k + 1] });
            points.insert(points.end(), foot.begin(), foot.end());
            points = shapes::hull(points);
            if (!with)
            {
                scene.things.emplace_back();
                with = &scene.things.back();
            }
            with->x = with->z = with->radius = 0.0f;
            for (const auto& q : points)
            {
                with->x += q.x / float(points.size());
                with->z += q.z / float(points.size());
            }
            with->outline.clear();
            for (const auto& q : points)
            {
                with->outline.push_back(q.x - with->x);
                with->outline.push_back(q.z - with->z);
                with->radius = SDL_max(with->radius, std::hypot(q.x - with->x, q.z - with->z));
            }
        }
    }
    // What the track's ground.txt says stops a car as a box (native_ground.cpp): houses.
    std::vector<std::array<std::array<float, 3>, 4>> boxes;
    groundBoxes(app, number * 8, number * 8 + 7, boxes);
    for (const auto& wall : boxes)
    {
        ScenePiece piece;
        piece.corners.assign(wall.begin(), wall.end());
        piece.low = wall[0][1];
        piece.high = wall[2][1];
        piece.x = (wall[0][0] + wall[1][0]) * 0.5f;
        piece.z = (wall[0][2] + wall[1][2]) * 0.5f;
        piece.radius = std::hypot(wall[0][0] - piece.x, wall[0][2] - piece.z);
        scene.pieces.push_back(piece);
    }
    // And of those the ones in the road's own way: the opponents steer round them.
    std::vector<std::array<std::array<float, 3>, 4>> cases;
    groundCases(app, number * 8, number * 8 + 7, cases);
    for (const auto& foot : cases)
    {
        SceneThing thing;
        for (const auto& c : foot)
        {
            thing.x += c[0] * 0.25f;
            thing.z += c[2] * 0.25f;
        }
        for (const auto& c : foot)
        {
            thing.outline.push_back(c[0] - thing.x);
            thing.outline.push_back(c[2] - thing.z);
            thing.radius = SDL_max(thing.radius, std::hypot(c[0] - thing.x, c[2] - thing.z));
        }
        scene.things.push_back(std::move(thing));
    }
    if (shapesTraced())
        SDL_Log("[OBJECT] block %u: %zu scenery walls in the road, %zu things to steer round", unsigned(number),
                scene.pieces.size(), scene.things.size());
    return scene;
}

// The car's box across the ground; false when it has none.
bool carBox(win32::WinApplication* app, x86::reg32 car, shapes::Box& box)
{
    auto value = [app](x86::reg32 a) { return app->getMemory<float>(a); };
    auto flat = [&](x86::reg32 axis, shapes::Point& out) {
        const float x = value(car + axis), z = value(car + axis + 8), length = std::hypot(x, z);
        out = { length > 0.0f ? x / length : 0.0f, length > 0.0f ? z / length : 0.0f };
        return length > 0.0f;
    };
    box.centre = { value(car + kCarPosition), value(car + kCarPosition + 8) };
    box.halfWidth = value(car + kCarHalfWidth);
    box.halfLength = value(car + kCarHalfLength);
    return flat(kCarRight, box.right) && flat(kCarForward, box.forward);
}

/* The car hits the scenery's wall it is deepest in among the blocks either
 * side of its own and its own: what sub_430da0 does for an object it bounces
 * off -- the jolt (0x471440), the push back to the wall's face and the speed
 * into it gone (sub_42efe0, the face's point and its normal), the hit kept
 * for the sound and sparks as a track object's, and sub_406120 for a car
 * that has it. */
void sceneryTouch(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car, x86::reg32 number, x86::reg32 blocks)
{
    shapes::Box box;
    if (!carBox(app, car, box))
        return;
    const float reach = app->getMemory<float>(car + kCarReach);
    const float height = app->getMemory<float>(car + kCarHeight);
    shapes::Touch deepest{}, touch{};
    bool hit = false;
    for (const x86::reg32 next : { number + blocks - 1, number, number + 1 })
    {
        const SceneBlock& scene = sceneryOf(app, next % blocks);
        for (const ScenePiece& piece : scene.pieces)
        {
            if (std::hypot(box.centre.x - piece.x, box.centre.z - piece.z) > piece.radius + reach
                || piece.high < height - kWall.below || piece.low > height + kWall.above)
                continue;
            const std::vector<shapes::Point> cut = shapes::hull(shapes::slice(piece.corners, height - kWall.below, height + kWall.above));
            if (shapes::overlap(box, cut, touch) && (!hit || touch.depth > deepest.depth))
            {
                deepest = touch;
                hit = true;
            }
        }
    }
    if (!hit)
        return;
    const float front = box.centre.x * deepest.out.x + box.centre.z * deepest.out.z - deepest.reach;
    const float at[3] = { box.centre.x - deepest.out.x * front, height, box.centre.z - deepest.out.z * front };
    const x86::reg32 saved[] = { cpu.eax, cpu.ebx, cpu.ecx, cpu.edx, cpu.esi, cpu.edi, cpu.ebp, cpu.esp };
    const x86::reg32 scratch = (cpu.esp - 0x400) & ~0xfu;   // below the stack, free while this runs
    const float normal[3] = { deepest.out.x, 0.0f, deepest.out.z };
    for (int k = 0; k < 3; ++k)
    {
        app->getMemory<float>(scratch + 4 * x86::reg32(k)) = normal[k];
        app->getMemory<float>(scratch + 12 + 4 * x86::reg32(k)) = at[k];
    }
    bool ran = true;
    wallForget();
    cpu.eax = car;
    cpu.edx = 1;   // bounced off
    cpu.ecx = x86::reg32(x86::sreg32(std::lround((at[2] - box.centre.z) * 65536.0f)));
    cpu.ebx = x86::reg32(x86::sreg32(std::lround((at[0] - box.centre.x) * 65536.0f)));
    cpu.esp = scratch - 0x40;
    ran = guest::call(app, cpu, kBump);
    if (ran)
    {
        cpu.eax = car;
        cpu.edx = scratch;
        cpu.ebx = scratch + 12;
        ran = guest::call(app, cpu, kPushBack, { 0u });
    }
    if (ran && (app->getMemory<x86::reg32>(car + kCarHit) & 0x7fffffffu))
    {
        app->getMemory<x86::reg32>(car + kCarHitBy) = kTouchedObject;
        for (x86::reg32 k = 0; k < 3; ++k)
            app->getMemory<float>(car + kCarHitAt + 4 * k) = app->getMemory<float>(car + kCarPosition + 4 * k);
        app->getMemory<float>(car + kCarHit) = app->getMemory<float>(car + kCarHit) * kHitKept;
    }
    if (ran && (app->getMemory<x86::reg8>(car + kCarFlags) & kFlagAfterHit))
    {
        cpu.eax = car;
        ran = guest::call(app, cpu, kAfterHit);
    }
    if (!ran)
        return;   // the game stopped in it: everything left as it is
    cpu.eax = saved[0];
    cpu.ebx = saved[1];
    cpu.ecx = saved[2];
    cpu.edx = saved[3];
    cpu.esi = saved[4];
    cpu.edi = saved[5];
    cpu.ebp = saved[6];
    cpu.esp = saved[7];
    if (shapesTraced())
        SDL_Log("[OBJECT] t %d car %x hits the scenery: %.2f m in, out %.2f %.2f",
                int(app->getMemory<x86::reg32>(kRaceClock)), unsigned(car), double(deepest.depth),
                double(deepest.out.x), double(deepest.out.z));
}

}  // namespace

/* Whether a lamp post that is down -- falling or lying, till it stands again --
 * stands under a light at (x, y, z), world metres: the lamp's light is the
 * track's own glow (sub_491190, native_render.cpp's `glow`), not part of the
 * post's model, and it hung on in the air over the fallen post at night
 * (2026-11-22).  Under it is within kLampReach of its foot across the ground,
 * an arm over the road and all, and kLampLow to kLampHigh above it. */
constexpr float kLampReach = 4.5f, kLampLow = 2.0f, kLampHigh = 15.0f;   // m

bool lampDownNear(float x, float y, float z)
{
    for (const Fallen& f : s_fallen)
    {
        if (f.kind != Kind::Lamp)
            continue;
        const auto known = s_kinds.find(f.ref);
        if (known == s_kinds.end())
            continue;
        const float* foot = known->second.at;
        const float dx = x - foot[0], dz = z - foot[2], up = y - foot[1];
        if (dx * dx + dz * dz <= kLampReach * kLampReach && up >= kLampLow && up <= kLampHigh)
            return true;
    }
    return false;
}

/* The solid objects in `block` that stay where they are -- the scenery's walls
 * in the road (sceneryOf), then a boulder, a wall, a pillar: kind 1 and neither
 * a tree nor a lamp post (those are knocked down, above) -- standing, as places
 * on the ground with how far they reach: up to `max` of them in `out`, the
 * count as the answer.  What the opponents steer round (native_ai.cpp, dodge). */
struct HardObject { float x, z, radius; const float* outline; int points; };   // as in native_ai.cpp

int hardObjects(win32::WinApplication* app, x86::reg32 block, HardObject* out, int max)
{
    if (!block)
        return 0;
    const x86::reg32 refs = on() ? x86::reg32(app->getMemory<x86::reg32>(block + kBlockRefs)) : 0u;
    const x86::reg32 count = app->getMemory<x86::reg32>(block + kBlockRefCount);
    int n = 0;
    // The scenery in the road (sceneryOf) first: planters, pillars, boards.
    const x86::reg32 blocks = app->getMemory<x86::reg32>(kBlockCount) + 1;
    if (sceneryOn() && block >= kBlocks && (block - kBlocks) % kBlockSize == 0 && (block - kBlocks) / kBlockSize < blocks)
        for (const SceneThing& thing : sceneryOf(app, (block - kBlocks) / kBlockSize).things)
        {
            if (n >= max)
                break;
            out[n++] = { thing.x, thing.z, thing.radius, thing.outline.data(), int(thing.outline.size() / 2) };
        }
    for (x86::reg32 i = 0; refs && i < count && i < 256 && n < max; ++i)
    {
        const x86::reg32 ref = refs + i * kRefSize;
        if (app->getMemory<x86::reg8>(ref + kRefKind) != kKindSolid)
            continue;
        if (kindOf(app, block, i, ref) != Kind::Other)
            continue;
        const Model& m = s_kinds[ref];
        if (!m.found)
            continue;
        const x86::reg32 global = app->getMemory<uint16_t>(ref + kRefGlobal);
        if (global < kObjectStateCount && app->getMemory<x86::reg8>(kObjectStates + global * 3) != kStanding)
            continue;
        out[n++] = { m.at[0], m.at[2], m.radius, m.outline.data(), int(m.outline.size() / 2) };
    }
    return n;
}

/* At 0x430eaf in sub_430da0, the object at [ebp-0x14] of the car's block
 * near enough to the car [ebp-0x10] by the game's measure or not: 1 hit, its
 * circle ([ebp-0x3c], [ebp-0x1c]) and sub_430ce0's answer ([ebp-0x54]) made
 * of the wall it hit; 0 not; -1 the game's own test for it (above). */
int objectTouch(win32::WinApplication* app, x86::reg32 ebp)
{
    const int game = s_neighbours ? 0 : -1;   // the next blocks: their walls alone
    if (!shapesOn())
        return game;
    auto value = [app](x86::reg32 a) { return app->getMemory<float>(a); };
    const x86::reg32 car = app->getMemory<x86::reg32>(ebp + kTouchCar);
    const x86::reg32 index = app->getMemory<x86::reg32>(ebp + kTouchIndex);
    const x86::reg32 block = app->getMemory<x86::reg32>(car + kCarBlock);
    const x86::reg32 refs = block ? x86::reg32(app->getMemory<x86::reg32>(block + kBlockRefs)) : 0u;
    if (!refs || index >= app->getMemory<x86::reg32>(block + kBlockRefCount))
        return game;
    const x86::reg32 ref = refs + index * kRefSize;
    const x86::reg8 kind = app->getMemory<x86::reg8>(ref + kRefKind) & 0xf;
    if (kind == 0)
        return 0;   // explicitly non-collidable visual scenery: never fall back to the game's circle test
    if (kind != kKindSolid || kindOf(app, block, index, ref) != Kind::Other)
        return game;
    const Model& model = s_kinds[ref];
    if (!model.found || model.walls.empty())
        return game;

    shapes::Box box;
    box.centre = { value(car + kCarPosition), value(car + kCarPosition + 8) };
    const float reach = value(car + kCarReach);
    const float apart = std::hypot(box.centre.x - model.at[0], box.centre.z - model.at[2]);
    if (apart > model.radius + reach)
        return 0;
    auto flat = [&](x86::reg32 axis, shapes::Point& out) {
        const float x = value(car + axis), z = value(car + axis + 8), length = std::hypot(x, z);
        out = { length > 0.0f ? x / length : 0.0f, length > 0.0f ? z / length : 0.0f };
        return length > 0.0f;
    };
    if (!flat(kCarRight, box.right) || !flat(kCarForward, box.forward))
        return game;
    box.halfWidth = value(car + kCarHalfWidth);
    box.halfLength = value(car + kCarHalfLength);

    // Each wall cut to the car's height, from above, the deepest the car is in.
    const float height = value(car + kCarHeight) - model.at[1];
    shapes::Touch deepest{}, touch{};
    bool hit = false;
    std::vector<std::array<float, 3>> polygon;
    for (const auto& wall : model.walls)
    {
        polygon.clear();
        for (const x86::reg32 n : wall)
            polygon.push_back(model.points[n]);
        std::vector<shapes::Point> piece = shapes::slice(polygon, height - kWall.below, height + kWall.above);
        for (auto& p : piece)
        {
            p.x += model.at[0];
            p.z += model.at[2];
        }
        piece = shapes::hull(piece);
        if (shapes::overlap(box, piece, touch) && (!hit || touch.depth > deepest.depth))
        {
            deepest = touch;
            hit = true;
        }
    }
    if (!hit)
        return 0;

    /* The game's circle: its middle behind the car on the way out, its edge on
     * the wall's face -- the normal sub_42efe0 is given is the car's centre
     * less the middle, and the point it pushes the car back to is the edge. */
    const float front = box.centre.x * deepest.out.x + box.centre.z * deepest.out.z - deepest.reach;
    const float radius = SDL_max(kWall.firstRadius, kWall.firstRadius - front);
    const float behind = front + radius;
    const float x = box.centre.x - deepest.out.x * behind, z = box.centre.z - deepest.out.z * behind;
    app->getMemory<float>(ebp + kTouchPoint) = x;
    app->getMemory<float>(ebp + kTouchPoint + 8) = z;
    app->getMemory<float>(ebp + kTouchRadius) = radius;
    app->getMemory<float>(ebp + kTouchOffset) = x - box.centre.x;
    app->getMemory<float>(ebp + kTouchOffset + 4) = 0.0f;
    app->getMemory<float>(ebp + kTouchOffset + 8) = z - box.centre.z;
    if (shapesTraced())
        SDL_Log("[OBJECT] t %d car %x hits ref %x%s: %.2f m in, out %.2f %.2f",
                int(app->getMemory<x86::reg32>(kRaceClock)), unsigned(car), unsigned(ref),
                s_neighbours ? " (the next block's)" : "", double(deepest.depth), double(deepest.out.x),
                double(deepest.out.z));
    return 1;
}

/* At 0x431223 in sub_4311d0: sub_430da0 (and objectNeighbours after it) run
 * for a car only on a slice of road flagged for objects -- bit 0x40 of
 * [car+0x188], sub_4207e0's word for the slice -- and the scenery in the road
 * has no such flag, nor has a slice beside an object met from across the road
 * (a T): the car went through.  Now every tick, the reset's no-collision time
 * ([car+0x174]) still kept. */
bool objectsEveryTick()
{
    return shapesOn() || sceneryOn();
}

/* After sub_430da0 in sub_4311d0: the scenery's walls in the road
 * (sceneryTouch), and the objects' walls of the blocks either side of the
 * car's, the car's block lent to each of theirs for a call of sub_430da0. */
void objectNeighbours(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car)
{
    if (!car)
        return;
    const x86::reg32 block = app->getMemory<x86::reg32>(car + kCarBlock);
    const x86::reg32 blocks = app->getMemory<x86::reg32>(kBlockCount) + 1;
    if (block < kBlocks || (block - kBlocks) % kBlockSize != 0 || blocks > 1000)
        return;
    const x86::reg32 number = (block - kBlocks) / kBlockSize;
    if (number >= blocks)
        return;
    if (sceneryOn())
    {
        sceneryTouch(app, cpu, car, number, blocks);
        if (cpu.terminate)
            return;
    }
    if (!shapesOn())
        return;
    const x86::reg32 eax = cpu.eax;
    s_neighbours = true;
    for (const x86::reg32 next : { number + blocks - 1, number + 1 })
    {
        const x86::reg32 other = kBlocks + (next % blocks) * kBlockSize;
        if (other == block)
            continue;
        app->getMemory<x86::reg32>(car + kCarBlock) = other;
        cpu.eax = car;
        const bool ran = guest::call(app, cpu, kObjectTouch);
        app->getMemory<x86::reg32>(car + kCarBlock) = block;
        if (!ran)
            break;
    }
    s_neighbours = false;
    cpu.eax = eax;
}

/* At 0x430f02, before sub_41d350(car eax, index edx). */
/* Signs that break (ground.txt's, native_ground.cpp): hit at kSmashSpeed or
 * more, a sign flies to flat pieces of itself (throwShards) and is gone --
 * its model's polygons none, its state lying, so nothing is bounced off --
 * till it stands again, as a tree does. */
struct Smashed
{
    x86::reg32 object, vertices, polygons, global;
    x86::sreg32 since;
    float at[3];
};
std::vector<Smashed> s_smashed;
constexpr float kSmashSpeed = 4.0f;   // m/s
constexpr float kSmashKeep = 0.94f;   // of the car's speed

bool smashSign(win32::WinApplication* app, x86::reg32 car, x86::reg32 block, x86::reg32 index, x86::reg32 ref)
{
    const x86::reg32 global = app->getMemory<uint16_t>(ref + kRefGlobal);
    if (global >= kObjectStateCount || app->getMemory<x86::reg8>(kObjectStates + global * 3) != kStanding)
        return false;
    const int what = groundSmash(app, global);
    if (!what)
        return false;
    float v[3];
    for (x86::reg32 k = 0; k < 3; ++k)
        v[k] = app->getMemory<float>(car + kCarVelocity + 4 * k);
    if (std::hypot(v[0], v[2]) < kSmashSpeed)
        return false;
    auto word = [app](x86::reg32 a) { return app->getMemory<x86::reg32>(a); };
    for (x86::reg32 list = 0; list < 4; ++list)
    {
        const x86::reg32 count = word(block + kBlockObjectLists + 8 * list), objects = word(block + kBlockObjectLists + 8 * list + 4);
        for (x86::reg32 i = 0; objects && i < count && i < 4096; ++i)
        {
            const x86::reg32 object = objects + i * kXobjSize;
            if (word(object + kXobjType) != kXobjStatic || word(object + kXobjCross) != index)
                continue;
            const x86::reg32 verts = word(object + kXobjVerts), list_ = word(object + kXobjVertList);
            float low = 1e9f, high = -1e9f, wide = 0.0f;
            for (x86::reg32 n = 0; list_ && n < verts; ++n)
            {
                low = SDL_min(low, float(app->getMemory<float>(list_ + n * 12 + 4)));
                high = SDL_max(high, float(app->getMemory<float>(list_ + n * 12 + 4)));
                wide = SDL_max(wide, std::hypot(float(app->getMemory<float>(list_ + n * 12)), float(app->getMemory<float>(list_ + n * 12 + 8))));
            }
            Smashed s{ object, list_, word(object + kXobjPolygons), global, x86::sreg32(word(kRaceClock)), {} };
            for (x86::reg32 k = 0; k < 3; ++k)
                s.at[k] = app->getMemory<float>(object + kXobjPoint + 4 * k);
            app->getMemory<x86::reg32>(object + kXobjPolygons) = 0;
            app->getMemory<x86::reg8>(kObjectStates + global * 3) = kLying;
            throwShards(s.at, v, wide, high, what == 2);
            for (x86::reg32 k = 0; k < 3; k += 2)
                app->getMemory<float>(car + kCarVelocity + 4 * k) = v[k] * kSmashKeep;
            s_smashed.push_back(s);
            if (tracing())
                SDL_Log("[KNOCK] t %d sign %u smashed at %.1f m/s", int(s.since), unsigned(global), double(std::hypot(v[0], v[2])));
            return true;
        }
    }
    return false;
}

void objectHitBefore(win32::WinApplication* app, x86::reg32 car, x86::reg32 index)
{
    wallForget();   // an object's hit, not a wall's (native_effects.cpp)
    s_ref = 0;
    s_asked = Kind::Other;
    if (!on())
        return;
    const x86::reg32 block = app->getMemory<x86::reg32>(car + kCarBlock);
    const x86::reg32 refs = block ? x86::reg32(app->getMemory<x86::reg32>(block + kBlockRefs)) : 0u;
    if (!refs)
        return;
    const x86::reg32 ref = refs + index * kRefSize;
    const x86::reg8 kind = app->getMemory<x86::reg8>(ref + kRefKind);
    if (tracing())
        SDL_Log("[KNOCK] car %x touches ref %x (index %u) kind %u", unsigned(car), unsigned(ref), unsigned(index), unsigned(kind));
    if ((kind & 0xf) == kKindSign && smashSign(app, car, block, index, ref))
        return;
    if (kind != kKindSolid)
        return;
    const Kind what = kindOf(app, block, index, ref);
    if (what == Kind::Other)
        return;
    const x86::reg32 global = app->getMemory<uint16_t>(ref + kRefGlobal);
    if (global >= kObjectStateCount)
        return;
    // Standing, it is knocked down as a sign is; down, it is driven over as a fallen sign is (answer 0).
    app->getMemory<x86::reg8>(ref + kRefKind) = kKindSign;
    s_ref = ref;
    s_car = car;
    s_asked = what;
}

/* After it, its answer in eax: -1 knocked down. */
void objectHitAfter(win32::WinApplication* app, x86::reg32 answer)
{
    if (!s_ref)
        return;
    const x86::reg32 ref = s_ref;
    s_ref = 0;
    app->getMemory<x86::reg8>(ref + kRefKind) = kKindSolid;
    if (answer != 0xffffffffu)
        return;
    const x86::reg32 global = app->getMemory<uint16_t>(ref + kRefGlobal);
    const x86::reg8 state = app->getMemory<x86::reg8>(kObjectStates + global * 3);
    if (state < 0x80)
    {
        // The slow fall, always.
        const x86::reg32 slot = kAnimSlots + x86::reg32(state) * kAnimSlotSize;
        if (const x86::reg32 slow = app->getMemory<x86::reg32>(kAnimations + kSlowKnock * 4))
            app->getMemory<x86::reg32>(slot) = slow;
    }
    // The car slowed by what the hit took.
    const float mass = massOf(s_asked);
    const float keep = kCarMass / (kCarMass + mass);
    float speed = 0.0f;
    for (int k = 0; k < 3; k += 2)
    {
        const x86::reg32 at = s_car + kCarVelocity + 4 * x86::reg32(k);
        const float v = app->getMemory<float>(at);
        speed += v * v;
        app->getMemory<float>(at) = v * keep;
    }
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    s_fallen.push_back({ ref, global, clock, s_asked, 0.0f, clock });
    if (tracing())
        SDL_Log("[KNOCK] t %d %s %u down at %.1f m/s, the car keeps %.0f%%", int(clock),
                s_asked == Kind::Lamp ? "lamp" : "tree", unsigned(global), std::sqrt(speed), keep * 100.0f);
}

/* Each frame: the falls slowed, and the fallen stood up again. */
void objectsFrame(win32::WinApplication* app)
{
    const x86::sreg32 clock = x86::sreg32(app->getMemory<x86::reg32>(kRaceClock));
    static x86::sreg32 last = 0;
    if (clock < last)
    {
        s_kinds.clear();   // a new race, maybe a new track
        s_scenery.clear();
    }
    last = clock;
    if (tracing())
    {
        // Once a race: every block's objects of kind 1 and 2, and their models.
        static bool listed = false;
        if (clock < 64)
            listed = false;
        if (!listed && clock > 64)
        {
            listed = true;
            const x86::reg32 blocks = app->getMemory<x86::reg32>(kBlockCount);
            for (x86::reg32 b = 0; b <= blocks && b < 1000; ++b)
            {
                const x86::reg32 block = kBlocks + b * kBlockSize;
                const x86::reg32 refs = app->getMemory<x86::reg32>(block + kBlockRefs);
                const x86::reg32 count = app->getMemory<x86::reg32>(block + kBlockRefCount);
                for (x86::reg32 n = 0; refs && n < count && n < 256; ++n)
                {
                    const x86::reg32 r = refs + n * kRefSize;
                    const x86::reg8 k = app->getMemory<x86::reg8>(r + kRefKind);
                    if (k == kKindSolid || k == kKindSign)
                    {
                        s_kinds.erase(r);
                        kindOf(app, block, n, r);
                    }
                }
            }
        }
    }
    if (SDL_getenv("NFS_KNOCK_TEST"))
    {
        /* Test only: 4 s on the clock the player's car is put 12 m short of the
         * nearest tree or lamp post of its block, at 30 m/s straight at it. */
        static bool put = false;
        if (clock < 64)
            put = false;
        const x86::reg32 car = app->getMemory<x86::reg32>(kPlayerCar);
        const x86::reg32 block = car ? x86::reg32(app->getMemory<x86::reg32>(car + kCarBlock)) : 0u;
        const x86::reg32 refs = block ? x86::reg32(app->getMemory<x86::reg32>(block + kBlockRefs)) : 0u;
        const bool lamp = SDL_strcmp(SDL_getenv("NFS_KNOCK_TEST"), "lamp") == 0;
        const bool sign = SDL_strcmp(SDL_getenv("NFS_KNOCK_TEST"), "sign") == 0;
        for (x86::reg32 n = 0; !put && refs && clock > 4 * 64 && n < 64; ++n)
        {
            const x86::reg32 r = refs + n * kRefSize;
            if (app->getMemory<x86::reg8>(r + kRefKind) != (sign ? kKindSign : kKindSolid))
                continue;
            if (kindOf(app, block, n, r) != (sign ? Kind::Other : lamp ? Kind::Lamp : Kind::Tree))
                continue;
            put = true;
            const Model& m = s_kinds[r];
            float d[3] = { app->getMemory<float>(car + kCarForward), 0.0f, app->getMemory<float>(car + kCarForward + 8) };
            const float len = SDL_max(0.1f, std::sqrt(d[0] * d[0] + d[2] * d[2]));
            d[0] /= len;
            d[2] /= len;
            app->getMemory<float>(car + kCarPosition) = m.at[0] - d[0] * 12.0f;
            app->getMemory<float>(car + kCarPosition + 4) = m.at[1] + 0.5f;
            app->getMemory<float>(car + kCarPosition + 8) = m.at[2] - d[2] * 12.0f;
            app->getMemory<float>(car + kCarVelocity) = d[0] * 30.0f;
            app->getMemory<float>(car + kCarVelocity + 4) = 0.0f;
            app->getMemory<float>(car + kCarVelocity + 8) = d[2] * 30.0f;
            SDL_Log("[KNOCK] test: car put before ref %u at %.1f %.1f %.1f", unsigned(n), m.at[0], m.at[1], m.at[2]);
        }
    }
    for (std::size_t i = 0; i < s_smashed.size();)
    {
        const Smashed& f = s_smashed[i];
        auto word = [app](x86::reg32 a) { return app->getMemory<x86::reg32>(a); };
        const bool same = word(f.object + kXobjType) == kXobjStatic && word(f.object + kXobjVertList) == f.vertices && word(f.object + kXobjPolygons) == 0;
        bool back = !same || clock < f.since;   // the track let go, or a new race
        if (!back && clock - f.since >= x86::sreg32(settingOf("NFS_KNOCK_RESPAWN", kRespawnSeconds) * 64.0f))
        {
            back = true;
            const x86::reg32 cars = app->getMemory<x86::reg32>(kCarCount);
            for (x86::reg32 c = 0; c < cars && c < kMaxCars && back; ++c)
                if (const x86::reg32 car = app->getMemory<x86::reg32>(kCarList + 4 * c))
                    back = std::hypot(float(app->getMemory<float>(car + kCarPosition)) - f.at[0], float(app->getMemory<float>(car + kCarPosition + 8)) - f.at[2]) > kClearance;
        }
        if (!back)
        {
            ++i;
            continue;
        }
        if (same)
        {
            app->getMemory<x86::reg32>(f.object + kXobjPolygons) = f.polygons;
            app->getMemory<x86::reg8>(kObjectStates + f.global * 3) = kStanding;
        }
        if (tracing())
            SDL_Log("[KNOCK] t %d sign %u stands again", int(clock), unsigned(f.global));
        s_smashed.erase(s_smashed.begin() + std::ptrdiff_t(i));
    }
    for (std::size_t i = 0; i < s_fallen.size();)
    {
        Fallen& f = s_fallen[i];
        if (clock < f.since)
        {
            s_fallen.erase(s_fallen.begin() + std::ptrdiff_t(i));   // a new race
            continue;
        }
        const x86::reg32 state = kObjectStates + f.global * 3;
        const x86::reg8 now = app->getMemory<x86::reg8>(state);
        const x86::sreg32 ticks = SDL_max(0, clock - f.seen);
        f.seen = clock;
        if (now < 0x80)
        {
            // Held back to its share of the clock.
            f.owed += float(ticks) * (1.0f - heavyOf(f.kind).spin);
            const x86::sreg32 whole = x86::sreg32(f.owed);
            if (whole > 0)
            {
                app->getMemory<x86::reg32>(kAnimSlots + x86::reg32(now) * kAnimSlotSize + kAnimSlotStart) += x86::reg32(whole);
                f.owed -= float(whole);
            }
        }
        static const x86::sreg32 respawn = x86::sreg32(settingOf("NFS_KNOCK_RESPAWN", kRespawnSeconds) * 64.0f);
        if (clock - f.since < respawn)
        {
            ++i;
            continue;
        }
        // Stood up again, once no car is near.
        bool clear = true;
        const x86::reg32 count = app->getMemory<x86::reg32>(kCarCount);
        for (x86::reg32 c = 0; c < count && c < kMaxCars && clear; ++c)
        {
            const x86::reg32 car = app->getMemory<x86::reg32>(kCarList + 4 * c);
            if (!car)
                continue;
            float d2 = 0.0f;
            for (int k = 0; k < 3; k += 2)
            {
                const float d = app->getMemory<float>(car + kCarPosition + 4 * x86::reg32(k)) - s_kinds[f.ref].at[k];
                d2 += d * d;
            }
            clear = d2 > kClearance * kClearance;
            if (!clear && tracing() && ticks > 0)
                SDL_Log("[KNOCK] t %d %u waits: car %x %.1f m away", int(clock), unsigned(f.global), unsigned(car), std::sqrt(d2));
        }
        if (!clear)
        {
            ++i;
            continue;
        }
        if (now < 0x80)
        {
            const x86::reg32 slot = kAnimSlots + x86::reg32(now) * kAnimSlotSize;
            app->getMemory<x86::reg32>(slot) = 0;
            app->getMemory<x86::reg32>(slot + kAnimSlotStart) = 0xffffffffu;
            app->getMemory<x86::reg32>(slot + 8) = 0;
        }
        app->getMemory<x86::reg8>(state) = kStanding;
        app->getMemory<x86::reg8>(state + 1) = 0;
        app->getMemory<x86::reg8>(state + 2) = 0;
        if (tracing())
            SDL_Log("[KNOCK] t %d %u stands again", int(clock), unsigned(f.global));
        s_fallen.erase(s_fallen.begin() + std::ptrdiff_t(i));
    }
}

}  // namespace nfs3hp
