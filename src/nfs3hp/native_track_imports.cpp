#include "native_career.h"
#include "native_track_imports.h"
#include "native_frontend.h"
#include "native_settings.h"
#include <lib/file.h>
#include <SDL3/SDL.h>
#include <algorithm>
#include <cctype>
#include <cstdint>
#include <string>
#include <vector>

/* Port: tracks past the game's nine (native_track_imports.h, TECHNICAL.md's
 * "Tracks past the nine"; tools/import_track.py makes their folders). */
namespace nfs3hp
{
namespace tracks
{
namespace
{

// The game's.
constexpr x86::reg32 kTrack = 0x6fd4ac;             // the track chosen, 0 to 8
constexpr x86::reg32 kRaceType = 0x6fd3b8;          // 1 and 2 the series, which choose their own tracks
constexpr x86::reg32 kTournament = 1, kKnockout = 2;
constexpr x86::reg32 kNetworkConnected = 0x7a22e0;
constexpr x86::reg32 kMalloc = 0x4f7900;            // _nmalloc: eax bytes; the block

/* The menus' named lists (native_frontend_cars.cpp, installPaintList): 20-byte
 * entries, the list's name, its lines (int16 text numbers, 0 after the last),
 * a word for each line (1 shown, 0 not: sub_442b60 sets a track's when it is
 * won), a third array, the dword its choice is kept in.  "tracks" as the game
 * has it: */
constexpr x86::reg32 kTracksEntry = 0x5563fc;
constexpr x86::reg32 kTracksName = 0x537e34;        // "tracks"
constexpr x86::reg32 kGameLines = 0x55636e;         // 0x66 .. 0x6d, 0x1e4 (shared with "rectrk")
constexpr x86::reg32 kGameShown = 0x556382;
constexpr x86::reg32 kEntryLines = 4, kEntryShown = 8, kEntryChoice = 16;

// The files a race reads, found by the end of their path in lower case.
constexpr const char* kTracksFolder = "gamedata/tracks/";
constexpr const char* kSlidesFolder = "fedata/art/slides/";
constexpr const char* kRecords = "fedata/stats/records.dat";
constexpr const char* kIni = "track.ini";
// records.dat as the game makes it when there is none (sub_44f510): this many
// bytes, zero but for the version in the first dword.
constexpr std::uint32_t kRecordsBytes = 0x4197c;
constexpr std::uint32_t kRecordsVersion = 0x10;
// The folders looked at: trk009 on, as many as the list has room for and a few
// numbers' gap more.
constexpr int kFolderNumbersLooked = 64;
// The setting the chosen imported track is remembered in, by its folder.
constexpr const char* kChosenSetting = "NFS_IMPORTED_TRACK";

struct Imported
{
    std::string folder;        // "trk010"
    std::string name;          // "Autumn Valley Speedway"
    x86::reg32 base = 0;       // the game's track it was made to replace
    x86::reg32 nameAt = 0;     // its name in guest memory, once the list is made
};

std::vector<Imported> s_tracks;
int s_chosen = -1;             // the imported track chosen on a list, -1 for one of the nine
int s_racing = -1;             // the imported track the race now is on
int s_wanted = -1;             // the one remembered from the last run, until it is shown
x86::reg32 s_choice = 0;       // the list's choice: 0..8 the game's, 9 on the imported
x86::reg32 s_lines = 0, s_shown = 0;
std::string s_mapArchive;      // the map being loaded, or shown: its archive (loadingTrackMap)
std::uint32_t s_lastChoice = ~0u, s_lastTrack = ~0u;

std::string lower(std::string text)
{
    for (char& c : text)
        c = char(std::tolower(static_cast<unsigned char>(c)));
    return text;
}

std::string trim(const std::string& text)
{
    const size_t first = text.find_first_not_of(" \t\r\n");
    if (first == std::string::npos)
        return std::string();
    return text.substr(first, text.find_last_not_of(" \t\r\n") - first + 1);
}

bool exists(const std::string& path)
{
    return SDL_GetPathInfo(path.c_str(), nullptr);
}

bool automaticRace()
{
    const char* value = SDL_getenv("NFS_AUTORACE");
    return value && *value && SDL_strcmp(value, "0") != 0;
}

/* The [track] section's name and base; false for a file that has neither. */
bool readIni(const std::string& path, Imported& track)
{
    size_t size = 0;
    char* text = static_cast<char*>(SDL_LoadFile(path.c_str(), &size));
    if (!text)
        return false;
    const std::string all(text, size);
    SDL_free(text);
    bool named = false, based = false;
    size_t at = 0;
    while (at < all.size())
    {
        size_t end = all.find('\n', at);
        if (end == std::string::npos)
            end = all.size();
        const std::string line = all.substr(at, end - at);
        at = end + 1;
        const size_t equals = line.find('=');
        if (equals == std::string::npos)
            continue;
        const std::string key = lower(trim(line.substr(0, equals)));
        const std::string value = trim(line.substr(equals + 1));
        if (key == "name" && !value.empty())
        {
            track.name = value;
            named = true;
        }
        else if (key == "base")
        {
            const int base = SDL_atoi(value.c_str());
            if (base >= 0 && base < int(kGameTracks) && !value.empty())
            {
                track.base = x86::reg32(base);
                based = true;
            }
        }
    }
    return named && based;
}

std::string folderPath(const Imported& track)
{
    return win32::File::dataDirectory() + kTracksFolder + track.folder + "/";
}

/* "gamedata/tracks/trk00N/" as the game names the base's folder (TRK%03x). */
std::string baseFolder(x86::reg32 base)
{
    char name[32];
    SDL_snprintf(name, sizeof name, "%strk%03x/", kTracksFolder, unsigned(base));
    return name;
}

/* Where `ending` ends `path`, after a '/' or at its start; npos for not. */
size_t endsAt(const std::string& path, const std::string& ending)
{
    if (path.size() < ending.size())
        return std::string::npos;
    const size_t at = path.size() - ending.size();
    if (path.compare(at, std::string::npos, ending) != 0)
        return std::string::npos;
    return at == 0 || path[at - 1] == '/' ? at : std::string::npos;
}

/* records.dat for an imported track, as the game makes one when there is none:
 * its loader reads the file it is handed without asking whether it opened. */
void makeRecords(const Imported& track)
{
    const std::string path = folderPath(track) + "records.dat";
    if (exists(path))
        return;
    std::vector<std::uint8_t> fresh(kRecordsBytes, 0);
    for (int i = 0; i < 4; ++i)
        fresh[size_t(i)] = std::uint8_t(kRecordsVersion >> (8 * i));
    if (!SDL_SaveFile(path.c_str(), fresh.data(), fresh.size()))
        SDL_Log("[TRACK] %s: cannot make %s: %s", track.name.c_str(), path.c_str(), SDL_GetError());
}

/* The file to open in place of `path` in a race on an imported track: its
 * base's track files from its own folder (a file the add-on does not have is
 * missing, as it was with the add-on installed over the base), the loading
 * screen's slide when it has one (tools/make_loading_screen.py), and its own records. */
std::string substitute(const std::string& path, bool writing)
{
    if (s_racing < 0)
        return std::string();
    const Imported& track = s_tracks[size_t(s_racing)];
    const std::string lowered = lower(path);
    if (const size_t at = endsAt(lowered, kRecords); at != std::string::npos)
        return folderPath(track) + "records.dat";
    if (writing)
        return std::string();
    const size_t slash = lowered.rfind('/');
    const std::string file = slash == std::string::npos ? lowered : lowered.substr(slash + 1);
    const std::string folder = slash == std::string::npos ? std::string() : lowered.substr(0, slash + 1);
    if (endsAt(folder, baseFolder(track.base)) != std::string::npos)
        return folderPath(track) + file;
    char slide[8];
    SDL_snprintf(slide, sizeof slide, "t%u_", unsigned(track.base));
    if (endsAt(folder, kSlidesFolder) != std::string::npos && file.rfind(slide, 0) == 0
        && exists(folderPath(track) + file))
        return folderPath(track) + file;
    /* The game shows the picture of the player's car (NN_NN.qfs) and the track's only
     * for a car that has none; an added track's own is shown whatever the car. */
    unsigned car = 0, picture = 0;
    char left = 0;
    if (endsAt(folder, kSlidesFolder) != std::string::npos
        && SDL_sscanf(file.c_str(), "%2u_%2u.qf%c", &car, &picture, &left) == 3 && left == 's')
        if (const std::string own = folderPath(track) + slide + "00.qfs"; exists(own))
            return own;
    return std::string();
}

std::string writeSubstitute(const std::string& path)
{
    if (std::string own = careerFile(path, true); !own.empty())
        return own;   // the career's records (native_career_race.cpp)
    return substitute(path, true);
}

void remember(int chosen)
{
    if (automaticRace())
        return;
    settingsSet(kChosenSetting, chosen >= 0 ? s_tracks[size_t(chosen)].folder : std::string());
    settingsSave();
}

void choose(int chosen, bool byPlayer)
{
    if (chosen == s_chosen)
        return;
    s_chosen = chosen;
    if (chosen >= 0)
        SDL_Log("[TRACK] %s chosen (%s), raced as track %u", s_tracks[size_t(chosen)].name.c_str(),
                s_tracks[size_t(chosen)].folder.c_str(), unsigned(s_tracks[size_t(chosen)].base));
    if (byPlayer)
        remember(chosen);
}

/* The list's lines: the game's nine as the game has them now (a track won
 * turns on), then the imported ones, shown as their base is. */
void refreshLines(fe::Guest& guest)
{
    for (x86::reg32 i = 0; i < kGameTracks; ++i)
    {
        guest.setWord(s_lines + 2 * i, guest.word(kGameLines + 2 * i));
        guest.setWord(s_shown + 2 * i, guest.word(kGameShown + 2 * i));
    }
    for (size_t k = 0; k < s_tracks.size(); ++k)
    {
        const x86::reg32 line = kGameTracks + x86::reg32(k);
        guest.setWord(s_lines + 2 * line, std::uint16_t(kTrackTextFirst + k));
        guest.setWord(s_shown + 2 * line, guest.word(kGameShown + 2 * s_tracks[k].base));
    }
    const x86::reg32 end = kGameTracks + x86::reg32(s_tracks.size());
    guest.setWord(s_lines + 2 * end, 0);
    guest.setWord(s_shown + 2 * end, 0);
}

}  // namespace

void installImportedTracks()
{
    s_tracks.clear();
    for (int number = int(kGameTracks); number < int(kGameTracks) + kFolderNumbersLooked; ++number)
    {
        if (s_tracks.size() >= kMostImported)
            break;
        Imported track;
        char folder[16];
        SDL_snprintf(folder, sizeof folder, "trk%03d", number);
        track.folder = folder;
        const std::string ini = folderPath(track) + kIni;
        if (!exists(ini))
            continue;
        if (!readIni(ini, track))
        {
            SDL_Log("[TRACK] %s: no name or base in its %s, left out", folder, kIni);
            continue;
        }
        SDL_Log("[TRACK] imported: %s (%s), made for track %u", track.name.c_str(), folder, unsigned(track.base));
        s_tracks.push_back(track);
    }
    const std::string wanted = settingsGet(kChosenSetting);
    for (size_t k = 0; k < s_tracks.size(); ++k)
        if (!wanted.empty() && lower(wanted) == s_tracks[k].folder)
            s_wanted = int(k);
    win32::File::setWriteSubstitute(writeSubstitute);
}

std::string importedTrackFile(const std::string& path)
{
    return substitute(path, false);
}

bool installTrackList(fe::Guest& guest)
{
    if (s_choice != 0)
        return true;
    if (s_tracks.empty())
        return false;
    // The table as the game left it, or nothing is changed.
    if (guest.dword(kTracksEntry) != kTracksName || guest.dword(kTracksEntry + kEntryLines) != kGameLines
        || guest.dword(kTracksEntry + kEntryShown) != kGameShown || guest.dword(kTracksEntry + kEntryChoice) != kTrack)
    {
        SDL_Log("[TRACK] the list \"tracks\" is not as the game has it: the imported tracks are not listed");
        return false;
    }
    const x86::reg32 lines = kGameTracks + kMostImported + 1;
    x86::reg32 size = 4 + 4 * lines;
    for (const Imported& track : s_tracks)
        size += x86::reg32(track.name.size() + 1);
    const x86::reg32 block = guest.call(kMalloc, fe::args({ (size + 3) & ~3u }));
    if (block == 0)
        return false;
    x86::reg32 at = block;
    s_choice = at;
    at += 4;
    s_lines = at;
    at += 2 * lines;
    s_shown = at;
    at += 2 * lines;
    for (Imported& track : s_tracks)
    {
        track.nameAt = at;
        for (const char c : track.name)
            guest.setByte(at++, std::uint8_t(c));
        guest.setByte(at++, 0);
    }
    refreshLines(guest);
    // The choice as it was left: the remembered imported track when its base
    // is the track chosen, else the track chosen.
    const x86::reg32 track = guest.dword(kTrack);
    if (s_wanted >= 0 && s_tracks[size_t(s_wanted)].base == track)
    {
        choose(s_wanted, false);
        s_wanted = -1;
    }
    guest.setDword(s_choice, s_chosen >= 0 ? kGameTracks + x86::reg32(s_chosen) : track);
    guest.setDword(kTracksEntry + kEntryLines, s_lines);
    guest.setDword(kTracksEntry + kEntryShown, s_shown);
    guest.setDword(kTracksEntry + kEntryChoice, s_choice);
    s_lastChoice = guest.dword(s_choice);
    s_lastTrack = track;
    SDL_Log("[TRACK] the list \"tracks\": %u of the game's and %u imported", unsigned(kGameTracks),
            unsigned(s_tracks.size()));
    return true;
}

void syncTrackChoice(fe::Guest& guest)
{
    if (s_choice == 0)
        return;
    refreshLines(guest);
    const std::uint32_t choice = guest.dword(s_choice);
    const std::uint32_t track = guest.dword(kTrack);
    if (choice != s_lastChoice)
    {
        // Chosen on a list.
        if (choice < kGameTracks)
        {
            guest.setDword(kTrack, choice);
            choose(-1, true);
        }
        else if (choice - kGameTracks < s_tracks.size())
        {
            const int k = int(choice - kGameTracks);
            guest.setDword(kTrack, s_tracks[size_t(k)].base);
            choose(k, true);
        }
        else
            guest.setDword(s_choice, track);
    }
    else if (track != s_lastTrack)
    {
        // Set by the game: a series, a saved setting read in, a network race.
        // The track remembered from the last run is chosen when it is its base.
        if (s_wanted >= 0 && s_tracks[size_t(s_wanted)].base == track)
            choose(s_wanted, false);
        else
            choose(-1, false);
        s_wanted = -1;
        guest.setDword(s_choice, s_chosen >= 0 ? kGameTracks + x86::reg32(s_chosen) : track);
    }
    s_lastChoice = guest.dword(s_choice);
    s_lastTrack = guest.dword(kTrack);
}

void intoRace(fe::Guest& guest)
{
    syncTrackChoice(guest);
    const x86::reg32 type = guest.dword(kRaceType);
    s_racing = -1;
    if (s_chosen < 0)
        return;
    const Imported& track = s_tracks[size_t(s_chosen)];
    if (type == kTournament || type == kKnockout || guest.dword(kNetworkConnected) != 0
        || guest.dword(kTrack) != track.base)
        return;
    makeRecords(track);
    s_racing = s_chosen;
    SDL_Log("[TRACK] the race is on %s: %s in place of track %u's files", track.name.c_str(),
            folderPath(track).c_str(), unsigned(track.base));
}

void backInMenus()
{
    s_racing = -1;
}

bool importedChosen()
{
    return s_chosen >= 0;
}

const char* chosenName()
{
    return s_chosen >= 0 ? s_tracks[size_t(s_chosen)].name.c_str() : nullptr;
}

bool raceIsImported(x86::reg32 track)
{
    return s_racing >= 0 && s_tracks[size_t(s_racing)].base == track;
}

std::string raceFolder(x86::reg32 track)
{
    if (s_racing >= 0 && s_tracks[size_t(s_racing)].base == track)
        return std::string(kTracksFolder) + s_tracks[size_t(s_racing)].folder;
    char name[32];
    SDL_snprintf(name, sizeof name, "%strk%03u", kTracksFolder, unsigned(track));
    return name;
}

x86::reg32 trackNameText(x86::reg32 id)
{
    if (id < kTrackTextFirst || id >= kTrackTextFirst + s_tracks.size())
        return 0;
    return s_tracks[id - kTrackTextFirst].nameAt;
}

int chooseImportedByName(win32::WinApplication* app, const char* name)
{
    if (!name)
        return -1;
    const std::string wanted = lower(name);
    for (size_t k = 0; k < s_tracks.size(); ++k)
    {
        if (wanted != lower(s_tracks[k].name) && wanted != s_tracks[k].folder)
            continue;
        const x86::reg32 base = s_tracks[k].base;
        app->getMemory<x86::reg32>(kTrack) = base;
        if (s_choice != 0)
            app->getMemory<x86::reg32>(s_choice) = kGameTracks + x86::reg32(k);
        choose(int(k), false);
        s_wanted = -1;
        s_lastChoice = s_choice != 0 ? kGameTracks + x86::reg32(k) : s_lastChoice;
        s_lastTrack = base;
        return int(base);
    }
    return -1;
}

void chooseGameTrack(win32::WinApplication* app, x86::reg32 track)
{
    app->getMemory<x86::reg32>(kTrack) = track;
    if (s_choice != 0)
        app->getMemory<x86::reg32>(s_choice) = track;
    choose(-1, false);
    s_wanted = -1;
    s_lastChoice = s_choice != 0 ? track : s_lastChoice;
    s_lastTrack = track;
}

const std::string& mapArchive()
{
    return s_mapArchive;
}

std::string chosenLabel()
{
    return s_chosen >= 0 ? s_tracks[size_t(s_chosen)].name + " (" + s_tracks[size_t(s_chosen)].folder + ")"
                         : std::string();
}

}  // namespace tracks

/* The menus' 3D map (sub_468670, sub_467c40; tools/apply_added_track_map.py).
 * They load another when the number of the one shown is not the track's: an
 * imported track's is its own, past the game's, so that two raced as the same
 * track each have their map. */
x86::reg32 trackMapNumber(x86::reg32 track)
{
    constexpr x86::reg32 kImportedMaps = 0x100;
    return tracks::s_chosen >= 0 && tracks::s_tracks[size_t(tracks::s_chosen)].base == track
        ? kImportedMaps + x86::reg32(tracks::s_chosen) : track;
}

/* ... and the same as a map's loading begins: the archive all of it is read
 * from is settled here, whatever is chosen while it loads. */
x86::reg32 loadingTrackMap(x86::reg32 track)
{
    const x86::reg32 number = trackMapNumber(track);
    tracks::s_mapArchive.clear();
    if (number != track)
    {
        const tracks::Imported& chosen = tracks::s_tracks[size_t(tracks::s_chosen)];
        tracks::s_mapArchive = tracks::makeTrackMap(tracks::folderPath(chosen), chosen.folder, chosen.base, tracks::cacheFolder());
    }
    return number;
}

/* The race's track as sub_47a4c0 asks it for Lost Canyons' long tunnel, its nodes 906 to 1064,
 * where it draws no sky: an imported track in that one's place has its tunnels elsewhere. */
x86::reg32 skylessTrack(x86::reg32 track)
{
    return tracks::raceIsImported(track) ? 0xffffffffu : track;
}

}  // namespace nfs3hp
