#include "native_car_handling.h"
#include <SDL3/SDL.h>
#include <cstdlib>
#include <cstring>
#include <map>
#include <vector>

namespace nfs3hp
{
namespace
{
/* tools/car_handling.py: G_PER_GRIP and DOWNFORCE_SCALE. */
constexpr float kGravity = 9.81f;
constexpr float kGravityPerGrip = 0.30f;
constexpr float kDownforceScale = 0.03f;

constexpr int kFieldBrake = 18, kFieldGrip = 30, kFieldDownforce = 31, kFieldTurningCircle = 34;

std::string s_folder;
std::map<std::string, CarHandling> s_cars;

unsigned be32(const unsigned char* p)
{
    return unsigned(p[0]) << 24 | unsigned(p[1]) << 16 | unsigned(p[2]) << 8 | unsigned(p[3]);
}

/* carp.txt out of a BIGF archive (the layout archiveEntries in nfs3hp_main.cpp
 * reads): a name line `label(index)` and a value line after it. */
bool carpOf(const std::string& archive, std::string& text)
{
    size_t size = 0;
    unsigned char* data = static_cast<unsigned char*>(SDL_LoadFile(archive.c_str(), &size));
    if (!data)
        return false;
    bool found = false;
    if (size >= 16 && std::memcmp(data, "BIGF", 4) == 0)
    {
        const unsigned count = be32(data + 8);
        size_t at = 16;
        for (unsigned i = 0; i != count && at + 8 < size; ++i)
        {
            const unsigned offset = be32(data + at), length = be32(data + at + 4);
            at += 8;
            const char* name = reinterpret_cast<const char*>(data + at);
            const size_t nameLength = ::strnlen(name, size - at);
            at += nameLength + 1;
            if (SDL_strcasecmp(std::string(name, nameLength).c_str(), "carp.txt") == 0 && offset <= size
                && length <= size - offset)
            {
                text.assign(reinterpret_cast<const char*>(data + offset), length);
                found = true;
                break;
            }
        }
    }
    SDL_free(data);
    return found;
}

/* The value line after the label ending in `(index)`. */
bool field(const std::string& text, int index, float& value)
{
    const std::string label = "(" + std::to_string(index) + ")";
    size_t at = 0;
    while (at < text.size())
    {
        size_t end = text.find('\n', at);
        if (end == std::string::npos)
            end = text.size();
        size_t last = end;
        while (last > at && (text[last - 1] == '\r' || text[last - 1] == ' '))
            --last;
        if (last - at > label.size() && text.compare(last - label.size(), label.size(), label) == 0)
        {
            if (end >= text.size())
                return false;
            value = float(SDL_atof(text.c_str() + end + 1));
            return true;
        }
        at = end + 1;
    }
    return false;
}
}

void setHandlingFolder(const std::string& folder)
{
    s_folder = folder;
    if (!s_folder.empty() && s_folder.back() != '/')
        s_folder += '/';
    s_cars.clear();
}

const CarHandling& carHandling(const std::string& body)
{
    static const CarHandling none;
    if (s_folder.empty() || body.empty())
        return none;
    const auto have = s_cars.find(body);
    if (have != s_cars.end())
        return have->second;
    CarHandling car;
    std::string text;
    if (carpOf(s_folder + "gamedata/carmodel/" + body + "/car.viv", text))
    {
        car.known = field(text, kFieldGrip, car.grip) && field(text, kFieldBrake, car.brake);
        field(text, kFieldDownforce, car.downforce);
        field(text, kFieldTurningCircle, car.turningCircle);
        /* Not a real car: a value no road car has is a file read wrongly. */
        if (!(car.grip > 0.5f && car.grip < 12.0f && car.brake > 2.0f && car.brake < 40.0f))
            car.known = false;
        SDL_Log("[AI] handling of %s: grip %.2f, downforce %.2f, brakes %.1f m/s2%s", body.c_str(), double(car.grip),
                double(car.downforce), double(car.brake), car.known ? "" : " (not used)");
    }
    return s_cars.emplace(body, car).first->second;
}

float lateralLimit(const CarHandling& handling, float speed)
{
    return handling.grip * kGravityPerGrip * kGravity * (1.0f + handling.downforce * speed * speed * kDownforceScale);
}

}
