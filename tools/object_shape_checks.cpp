#include "native_object_shapes.h"
#include <cmath>
#include <cstdio>
#include <stdexcept>
#include <string>

/* A car's box against track objects' walls, checked: the cut to the car's
 * height, the hull from above, and where the box is deepest in a piece
 * (src/nfs3hp/native_object_shapes.h, used by native_objects.cpp's
 * objectTouch).  Build with -DNFS_BUILD_OBJECT_TESTS=ON and run the
 * `object_shape_checks` target. */
namespace
{

using namespace nfs3hp::shapes;

int s_checks = 0;

void check(bool ok, const std::string& what)
{
    if (!ok)
        throw std::runtime_error("failed: " + what);
    ++s_checks;
}

bool near(float a, float b, float within = 1e-3f) { return std::fabs(a - b) <= within; }

// A car 2 m wide and 4.6 m long at (x, z), facing +z (or +x, sideways).
Box car(float x, float z, bool sideways = false)
{
    Box b;
    b.centre = { x, z };
    b.forward = sideways ? Point{ 1.0f, 0.0f } : Point{ 0.0f, 1.0f };
    b.right = sideways ? Point{ 0.0f, -1.0f } : Point{ 1.0f, 0.0f };
    b.halfWidth = 1.0f;
    b.halfLength = 2.3f;
    return b;
}

}  // namespace

int main()
{
    try
    {
        // A wall straight up, x from -5 to 5 at z = 10, 0 to 8 m tall, cut 0..2: seen edge on.
        const std::vector<std::array<float, 3>> wall = { { -5, 0, 10 }, { 5, 0, 10 }, { 5, 8, 10 }, { -5, 8, 10 } };
        std::vector<Point> piece = hull(slice(wall, -1.0f, 2.0f));
        check(piece.size() == 2, "a wall straight up is a segment from above");

        Touch t{};
        check(!overlap(car(0.0f, 7.0f), piece, t), "a car 0.7 m short of the wall does not touch it");
        check(overlap(car(0.0f, 8.0f), piece, t), "a car 0.3 m into the wall touches it");
        check(near(t.out.x, 0.0f) && near(t.out.z, -1.0f), "it is pushed back the way it came");
        check(near(t.depth, 0.3f), "0.3 m in");
        // The plane it is pushed back to: the wall's face, z = 10, along -z.
        check(near(t.reach, -10.0f), "back to the wall's face");

        // The same wall hit side on (a T), the car across it: its side 0.2 m in.
        check(overlap(car(0.0f, 9.2f, true), piece, t), "a car side on into the wall touches it");
        check(near(t.out.z, -1.0f) && near(t.depth, 0.2f), "side on: pushed back 0.2 m");

        // Past its end the wall is not there; near its end it is.
        check(!overlap(car(6.1f, 8.0f), piece, t), "past the wall's end, nothing");
        check(overlap(car(5.8f, 8.0f), piece, t), "the car's corner on the wall's end");

        // Above the car (a beam 5 m up) or a floor: nothing at the car's height.
        const std::vector<std::array<float, 3>> beam = { { -5, 5, 10 }, { 5, 5, 10 }, { 5, 6, 10 }, { -5, 6, 10 } };
        check(hull(slice(beam, -1.0f, 2.0f)).empty(), "a beam overhead is not at the car's height");

        // A pillar 2 m square, 0..10 m tall: its four sides, one piece each, from above.
        const float s = 1.0f;
        const std::vector<std::array<float, 3>> side = { { -s, 0, -s }, { s, 0, -s }, { s, 10, -s }, { -s, 10, -s } };
        check(hull(slice(side, -1.0f, 2.0f)).size() == 2, "a pillar's side is a segment");
        // The car's nose 0.4 m into the pillar's near side (z = -1).
        check(overlap(car(0.0f, -1.0f - 2.3f + 0.4f), hull(slice(side, -1.0f, 2.0f)), t), "nose into a pillar");
        check(near(t.out.z, -1.0f) && near(t.depth, 0.4f), "nose into a pillar: pushed back 0.4 m");

        // A boulder seen from above as a hexagon, 3 m round, the car's corner in it.
        std::vector<Point> rock;
        for (int k = 0; k < 6; ++k)
            rock.push_back({ 3.0f * std::cos(k * 1.0472f), 3.0f * std::sin(k * 1.0472f) });
        rock = hull(rock);
        check(rock.size() == 6, "a hexagon's hull is itself");
        check(overlap(car(3.0f, -3.5f), rock, t), "a car's corner in a boulder");
        check(t.depth > 0.0f && t.depth < 1.0f, "a corner in, less than a metre");
        check(t.out.x * 3.0f + t.out.z * -3.5f > 0.0f, "pushed out away from the boulder");
        check(!overlap(car(5.0f, -6.0f), rock, t), "clear of the boulder");

        // A slope (a ramp's face at 20 degrees) cut to the car's height is a strip; the caller
        // leaves slopes out (native_objects.cpp, readWalls), the cut itself still works.
        const std::vector<std::array<float, 3>> ramp = { { -2, 0, 0 }, { 2, 0, 0 }, { 2, 3.64f, 10 }, { -2, 3.64f, 10 } };
        const std::vector<Point> strip = hull(slice(ramp, -1.0f, 2.0f));
        check(strip.size() == 4, "a slope's cut is a strip");
        float far = 0.0f;
        for (const Point& p : strip)
            far = std::fmax(far, p.z);
        check(near(far, 2.0f / 3.64f * 10.0f, 1e-2f), "cut at 2 m up the slope");

        std::printf("object shape checks: %d passed\n", s_checks);
        return 0;
    }
    catch (const std::exception& e)
    {
        std::printf("object shape checks: %s (after %d passed)\n", e.what(), s_checks);
        return 1;
    }
}
