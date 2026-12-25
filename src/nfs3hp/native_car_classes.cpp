#include "native_car_classes.h"
#include <SDL3/SDL.h>
#include "car_slots.h"
#include <map>

namespace nfs3hp
{
namespace
{
const char* const kNames[kSubclasses] = { "AAA", "AA", "A", "BB", "B", "CC", "C" };
const int kGroups[kSubclasses] = { 1, 1, 1, 2, 2, 3, 3 };

std::map<std::string, int> s_subclasses;
std::map<std::string, std::string> s_nameFolder;   // a string of some fedata.eng -> its folder, "" when two have it
bool s_namesRead = false;
std::string s_root;
bool s_known = false;

std::string lower(std::string text)
{
    for (char& c : text)
        if (c >= 'A' && c <= 'Z')
            c = char(c - 'A' + 'a');
    return text;
}
}  // namespace

const char* subclassName(int subclass)
{
    return subclass >= 0 && subclass < kSubclasses ? kNames[subclass] : "";
}

int subclassGroup(int subclass)
{
    return subclass >= 0 && subclass < kSubclasses ? kGroups[subclass] : 0;
}

int plainSubclass(int group)
{
    return group == 1 ? 2 : group == 2 ? 4 : group == 3 ? 6 : -1;
}

void setSubclassFolder(const std::string& folder)
{
    s_root = folder.empty() || folder.back() == '/' ? folder : folder + "/";
    s_namesRead = false;
    s_nameFolder.clear();
    s_subclasses.clear();
    s_known = false;
    size_t size = 0;
    char* loaded = static_cast<char*>(SDL_LoadFile(((folder.empty() || folder.back() == '/' ? folder : folder + "/") + "gamedata/subclasses.txt").c_str(), &size));
    if (!loaded)
        return;
    const std::string all(loaded, size);
    SDL_free(loaded);
    size_t start = 0;
    while (start < all.size())
    {
        size_t end = all.find('\n', start);
        if (end == std::string::npos)
            end = all.size();
        std::string line = all.substr(start, end - start);
        start = end + 1;
        const size_t first = line.find_first_not_of(" \t");
        if (first == std::string::npos || line[first] == '#')
            continue;
        const size_t space = line.find_first_of(" \t", first);
        if (space == std::string::npos)
            continue;
        const size_t second = line.find_first_not_of(" \t", space);
        if (second == std::string::npos)
            continue;
        size_t last = line.find_last_not_of(" \t\r");
        const std::string name = line.substr(second, last - second + 1);
        for (int i = 0; i < kSubclasses; ++i)
            if (name == kNames[i])
                s_subclasses[lower(line.substr(first, space - first))] = i;
    }
    s_known = !s_subclasses.empty();
    SDL_Log("[CARS] sub-classes: %d cars in gamedata/subclasses.txt", int(s_subclasses.size()));
}

bool subclassesKnown()
{
    return s_known;
}

/* Which folder holds a car, told from the car's name.  The record's [+0x31c]
 * is a 16-byte identity, not a name, and a car's place is not its position in
 * the folder list, so the one thing the record and a folder share is the car's
 * full name: [record + 0x10] there, and in the folder's fedata.eng a string of
 * its own.  Every folder's strings are read once; a name that only one folder
 * has points at it. */
namespace
{
constexpr unsigned char kLatin1Printable = 0xa0;   // from here up; below, control codes

void readNames()
{
    s_namesRead = true;
    if (s_root.empty())
        return;
    const std::string carmodel = s_root + "gamedata/carmodel/";
    SDL_EnumerateDirectory(carmodel.c_str(), [](void* data, const char* dir, const char* entry) {
        (void)data;
        if (entry[0] == '.')
            return SDL_ENUM_CONTINUE;
        const std::string folder = lower(entry);
        size_t size = 0;
        unsigned char* bytes = static_cast<unsigned char*>(SDL_LoadFile((std::string(dir) + entry + "/fedata.eng").c_str(), &size));
        if (!bytes)
            return SDL_ENUM_CONTINUE;
        std::string run;
        auto flush = [&] {
            while (!run.empty() && run.back() == ' ')
                run.pop_back();
            if (run.size() >= 4)
            {
                auto found = s_nameFolder.find(run);
                if (found == s_nameFolder.end())
                    s_nameFolder[run] = folder;
                else if (found->second != folder)
                    found->second.clear();
            }
            run.clear();
        };
        for (size_t i = 0; i < size; ++i)
        {
            // Latin-1's letters too: the 300 SLR Coup\xe9 and the El Ni\xf1o had no folder, so no sub-class
            // and no place in the career (2026-12-25).
            if ((bytes[i] >= 0x20 && bytes[i] < 0x7f) || bytes[i] >= kLatin1Printable)
                run += char(bytes[i]);
            else
                flush();
        }
        flush();
        SDL_free(bytes);
        return SDL_ENUM_CONTINUE;
    }, nullptr);
    SDL_Log("[CARS] %d strings of the cars' fedata.eng read", int(s_nameFolder.size()));
}
}  // namespace

std::string carFolderOfPlace(win32::WinApplication* app, int place)
{
    static std::map<int, std::string> s_known;
    if (place < 0 || place >= int(kCarSlots))
        return std::string();
    const auto known = s_known.find(place);
    if (known != s_known.end())
        return known->second;
    const x86::reg32 record = carSlotRecord(x86::reg32(place));
    if (record == 0)
        return std::string();
    if (!s_namesRead)
        readNames();
    std::string name;
    for (x86::reg32 i = 0; i < 48; ++i)
    {
        const char c = char(app->getMemory<x86::reg8>(record + 0x10 + i));
        if (c == 0)
            break;
        name += c;
    }
    while (!name.empty() && name.back() == ' ')
        name.pop_back();
    const auto found = s_nameFolder.find(name);
    const std::string folder = found == s_nameFolder.end() ? std::string() : found->second;
    static int s_logged = 0;
    if (s_logged < 8)
    {
        ++s_logged;
        SDL_Log("[CARS] place %d: '%s' is folder '%s', sub-class %d", place, name.c_str(), folder.c_str(), subclassOf(folder));
    }
    if (!folder.empty())
        s_known[place] = folder;
    return folder;
}

int subclassOf(const std::string& folder)
{
    const auto found = s_subclasses.find(lower(folder));
    return found == s_subclasses.end() ? -1 : found->second;
}

x86::reg32 carClassTextBias(win32::WinApplication* app, x86::reg32 place)
{
    constexpr x86::reg32 kClassField = 0x388;   // the record's own class, 0 to 2
    const int sub = subclassOfPlace(app, int(place));
    if (sub >= 0)
        return kLetterText + x86::reg32(sub) - 0xbe;
    const x86::reg32 record = place < kCarSlots ? carSlotRecord(place) : 0;
    return record ? x86::reg32(app->getMemory<x86::reg32>(record + kClassField)) : x86::reg32(0);
}

x86::reg32 classSuffixKey(win32::WinApplication* app, x86::reg32 place)
{
    if (subclassOfPlace(app, int(place)) >= 0)
        return 3;
    const x86::reg32 record = place < kCarSlots ? carSlotRecord(place) : 0;
    return record ? x86::reg32(app->getMemory<x86::reg32>(record + 0x388)) : x86::reg32(0);
}

x86::reg32 subclassLabelled(win32::WinApplication* app, x86::reg32 name, x86::reg32 place)
{
    constexpr x86::reg32 kBuffers = 0xA9F000;   // the port's own section (car_arrays.h)
    constexpr x86::reg32 kBytes = 48;
    static const bool on = [] {
        const char* value = SDL_getenv("NFS_CAR_SUBCLASS");
        return !(value && value[0] == '0');
    }();
    const int sub = subclassOfPlace(app, int(place));
    if (!on || sub < 0 || place >= 512)
        return name;
    char text[kBytes];
    std::size_t length = 0;
    while (length < kBytes - 8)
    {
        const char c = char(app->getMemory<x86::reg8>(name + x86::reg32(length)));
        if (c == 0)
            break;
        text[length++] = c;
    }
    // The game's own class letter, if its name has one, is not kept: a car has one.
    while (length > 0 && text[length - 1] == ' ')
        --length;
    if (length > 4 && text[length - 1] == ')')
    {
        std::size_t open = length;
        while (open > 0 && text[open - 1] != '(' && length - open < 5)
            --open;
        if (open > 1 && text[open - 1] == '(' && text[open - 2] == ' ')
        {
            bool letters = open < length;
            for (std::size_t i = open; i + 1 < length; ++i)
                letters = letters && (text[i] == 'A' || text[i] == 'B' || text[i] == 'C');
            if (letters)
                length = open - 2;
        }
    }
    SDL_snprintf(text + length, kBytes - length, " (%s)", subclassName(sub));
    const x86::reg32 at = kBuffers + place * kBytes;
    for (x86::reg32 i = 0; i < kBytes; ++i)
    {
        app->getMemory<x86::reg8>(at + i) = x86::reg8(text[i]);
        if (text[i] == 0)
            break;
    }
    return at;
}

int subclassOfPlace(win32::WinApplication* app, int place)
{
    return subclassOf(carFolderOfPlace(app, place));
}

}
