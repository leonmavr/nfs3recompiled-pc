#ifndef NFS3HP_NATIVE_TRACK_IMPORTS_H_
#define NFS3HP_NATIVE_TRACK_IMPORTS_H_

#include <cpu.h>
#include <lib/winapp.h>
#include <string>

/* Port: tracks past the game's nine -- NFS3 add-on tracks, each in a folder of
 * its own (gamedata/tracks/trk009 on, written by tools/import_track.py with a
 * track.ini: its name and the slot it was made for, its base).
 *
 * The game knows nine tracks: [0x6fd4ac] indexes nine-entry tables all over it
 * (the art, the places, the cops' regions, the music, the records), and an
 * add-on is made to stand in one of the nine slots.  So an imported track is
 * raced as its base: [0x6fd4ac] is the base's number, and every file the game
 * opens from the base's folder (gamedata\tracks\TRK00N\...) is opened from the
 * imported track's folder instead, as if the add-on had been installed over
 * it -- but only for that race, and the base's own files are never touched.
 *
 * The menus' list "tracks" (Location, the main screen's Location cascade,
 * Track Info) gets the imported ones after the nine; its choice is a word of
 * the port's, kept in step with [0x6fd4ac] (syncTrackChoice).  The game's
 * records for an imported track are its own, in its folder's records.dat. */
namespace nfs3hp
{
namespace fe
{
class Guest;
}

namespace tracks
{

constexpr x86::reg32 kGameTracks = 9;
/* How many imported tracks the list holds; tools/import_track.py's MOST_IMPORTED. */
constexpr x86::reg32 kMostImported = 32;
/* The language-text numbers of their names (specialText): 0x920 to 0x93f, after
 * the paint effects' (0x900) and before the far cars' (kCarTextFar, 0x940). */
constexpr x86::reg32 kTrackTextFirst = 0x920;

/* Read the imported tracks' folders and hand the file layer its substitutes;
 * once, at startup, after the settings. */
void installImportedTracks();

/* The file to read in place of `path` (win32::File::setReadSubstitute, through
 * menu_data.cpp's): in a race on an imported track, its own files where the
 * game asks for its base's; "" for the file as it is. */
std::string importedTrackFile(const std::string& path);

/* The menus' list "tracks" with the imported tracks after the nine, made once
 * as the menus load; false where the table is not as the game left it. */
bool installTrackList(fe::Guest& guest);

/* The list's choice and [0x6fd4ac] kept in step: a choice made on a list is
 * put into [0x6fd4ac] (an imported track's base), and a track the game set
 * itself is shown on the list.  Every frame of the menus. */
void syncTrackChoice(fe::Guest& guest);

/* The menus left for a race (or a replay): it is on the imported track chosen,
 * if one is and the race is a single one on this machine.  Back in the menus,
 * no race is. */
void intoRace(fe::Guest& guest);
void backInMenus();

/* Whether an imported track is the one chosen (the Track Info screen has no
 * map places or spoken description for it), and its name; nullptr for none. */
bool importedChosen();
const char* chosenName();

/* The folder a race on track `track` reads, from the game data's root
 * ("gamedata/tracks/trk010"): the imported track's in a race on one. */
std::string raceFolder(x86::reg32 track);

/* Whether the race on track `track` is on an imported one: what the game does at
 * places of its own track of that number does not belong there. */
bool raceIsImported(x86::reg32 track);

/* The text of number `id` when it is an imported track's name; 0 for any
 * other or before the list is made. */
x86::reg32 trackNameText(x86::reg32 id);

/* NFS_AUTORACE_TRACK: an imported track by its name or folder ("Mystic Peaks",
 * trk011), chosen as the Location screen would; its base, or -1 for none. */
int chooseImportedByName(win32::WinApplication* app, const char* name);
/* One of the game's nine chosen, as the Location screen would: no imported one. */
void chooseGameTrack(win32::WinApplication* app, x86::reg32 track);
/* The chosen imported track's name for a log line, or "". */
std::string chosenLabel();

/* The chosen imported track's 3D map in the menus (native_track_map.cpp): made
 * from the files in `folder`, raced as `base`, into an archive in `cache` named
 * by `key`; its path, or "" for none.  Kept until the files change. */
std::string makeTrackMap(const std::string& folder, const std::string& key, unsigned base, const std::string& cache);
/* The archive the menus' map is read from in place of trkgo.viv: "" for the game's. */
const std::string& mapArchive();
/* The port's folder for what it makes (menu_data.cpp). */
std::string cacheFolder();

}  // namespace tracks
}  // namespace nfs3hp

#endif
