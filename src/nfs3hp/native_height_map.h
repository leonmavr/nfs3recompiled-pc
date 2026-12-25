#ifndef NFS3HP_NATIVE_HEIGHT_MAP_H
#define NFS3HP_NATIVE_HEIGHT_MAP_H

#include <cstdint>
#include <vector>

/* A sculpted, greyscale height map of a track with its iso-height lines
 * (native_height_map.cpp; TECHNICAL.md, "The height map").  A draft: nothing in
 * the game calls it yet.  It knows nothing of the game or of SDL -- triangles
 * and a road in, a picture out -- so tools/height_map.cpp can make one of any
 * track's files, and a loading screen or a page of the menu could show one. */
namespace nfs3hp::heightmap
{

struct Point
{
    float x, y, z;   // metres, y up
};

// What is drawn: the ground's triangles (three points each) and the road's middle, a closed line.
struct Track
{
    std::vector<Point> ground;
    std::vector<Point> road;
};

struct Style
{
    int width = 1024;                 // pixels; the height follows from the track's shape
    float margin = 40.0f;             // metres of paper round it
    float step = 10.0f;               // metres between two lines
    int thickEvery = 5;               // every so many lines a thick one, with its height
    float exaggerate = 1.6f;          // how much steeper the light sees the land
    float sunFrom = 315.0f;           // degrees from north: the maps' own light, from the upper left
    float sunHigh = 42.0f;
    float smooth = 1.6f;              // pixels, the land's
    float darkest = 0.20f, brightest = 0.92f;   // the tint of the lowest and the highest ground
    float roadWidth = 3.0f;           // pixels, and a white edge round it
    std::uint32_t paper = 0xfff0f1f4, roadColour = 0xffff5a1f;   // 0xAARRGGBB; paper 0: clear where there is no land
};

struct Label
{
    float x, y;                       // pixels, its middle
    float angle;                      // radians, along its line and never upside down
    int metres;
};

struct Picture
{
    int width = 0, height = 0;
    std::vector<std::uint32_t> pixels;     // 0xAARRGGBB, the top row first; north up
    std::vector<Label> labels;             // the thick lines' heights, for whoever has a font
    float metresPerPixel = 1.0f;
    float originX = 0.0f, originZ = 0.0f;  // the world at the picture's top left
    float lowest = 0.0f, highest = 0.0f;   // the road's
};

Picture draw(const Track& track, const Style& style = {});

// Where a place of the world is on it, in pixels (a car's dot).
inline void toPicture(const Picture& p, float x, float z, float& px, float& py)
{
    px = (x - p.originX) / p.metresPerPixel;
    py = (p.originZ - z) / p.metresPerPixel;
}

}  // namespace nfs3hp::heightmap

#endif
