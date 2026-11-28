#pragma once
/* The sub-classes (AAA, AA, A, BB, B, CC, C) of the cars: what tools/car_classes.py
 * wrote to `gamedata/subclasses.txt`, and where the game's car places (the
 * order it numbers the cars in, carorder.txt) lead to a folder.  Seven rows
 * at the end of the opponent list draw from them (native_ai.cpp,
 * opponentSubclassRows) and the car screens name a car's (native_frontend_cars.cpp). */
#include <x86.h>
#include <nfs3hp.h>
#include <string>
#include <vector>

namespace nfs3hp
{

constexpr int kSubclasses = 7;

/* In the order of the opponent list's rows. */
const char* subclassName(int subclass);
/* The class a sub-class belongs to, as the game's group (1 A, 2 B, 3 C). */
int subclassGroup(int subclass);
/* The plain class's own sub-class: A, B, C. */
int plainSubclass(int group);

/* Where the game's folder is (checkGameData): reads subclasses.txt. */
void setSubclassFolder(const std::string& folder);
/* Whether subclasses.txt was found, so the sub-classes mean anything. */
bool subclassesKnown();

/* The language's text ids of the rows (specialText answers them): the seven
 * sub-classes' own, then "Class A - all", "Class B - all", "Class C - all". */
constexpr x86::reg32 kSubclassText = 0xC00;
constexpr x86::reg32 kClassAllText = kSubclassText + kSubclasses;
/* And the bare letters, "AAA" to "C", for the class beside a car's name, which is too narrow for "Class AAA". */
constexpr x86::reg32 kLetterText = kClassAllText + 3;
/* Where the strings are: in the port's own section (car_arrays.h), after the
 * car groups; 0 for an id that is not one of them. */
x86::reg32 classTextAddress(x86::reg32 id);

/* Whether the opponent setting (the opponent list's row, 0x6fd4d4) is one of
 * the sub-class rows at the end of the list, and which; -1 when it is not. */
int opponentSubclassRow(x86::reg32 setting);
/* The place of the car the opponent setting stands for on the screens that
 * show one car (showcase, compare): for a sub-class row the first car of that
 * sub-class (the list has no single cars). */
x86::reg32 opponentPlace(win32::WinApplication* app, x86::reg32 setting);
/* How many rows the opponent list has, and the class (0 A, 1 B, 2 C) of the
 * row at `index` less four, for the game's code that steps through it. */
x86::reg32 opponentRowCount();
x86::reg32 opponentRowClass(win32::WinApplication* app, x86::reg32 index);
/* Writes the list (startup, once subclasses.txt is read): None, the three
 * classes, then the seven sub-classes. */
void installOpponentRows(win32::WinApplication* app);
/* The text id of one of the game's class rows (0xbe to 0xc0): "Class A - all"
 * once the list has sub-classes. */
x86::reg32 classRowText(x86::reg32 id);

/* What the car lists add to 0xbe for the italic class beside a car's name
 * (sub_439730's answer, the class 0 to 2, there): the text id of its
 * sub-class, "Class AAA", less 0xbe when it has one. */
x86::reg32 carClassTextBias(win32::WinApplication* app, x86::reg32 place);

/* The class the game's " (A)" after a list's text is chosen by (sub_439730's
 * answer, 0 to 2): 3, which it puts nothing for, when the name already carries
 * the car's sub-class. */
x86::reg32 classSuffixKey(win32::WinApplication* app, x86::reg32 place);
/* The opponent setting as the screen's 3D car sees it: a sub-class row is a
 * class (its group, 1 to 3), which has no car to show. */
x86::reg32 opponentSettingForModel(win32::WinApplication* app);

/* A car's name for the lists, with its sub-class after it -- "Ferrari F50
 * (AAA)" -- when subclasses.txt lists it: `name` is the guest string of the
 * car's name, `place` the car's; the answer is the guest string to show,
 * `name` itself when there is nothing to add.  NFS_CAR_SUBCLASS=0 leaves the
 * names alone. */
x86::reg32 subclassLabelled(win32::WinApplication* app, x86::reg32 name, x86::reg32 place);

/* The folder (body name, lower case) of the car at a place, from the car's own
 * record, [record + 0x31c], which is what the game itself looks a car up by;
 * "" when the car is not loaded.  The one place a car is told from another by. */
std::string carFolderOfPlace(win32::WinApplication* app, int place);

/* A car's sub-class by its folder, or by its place; -1 when the file does not
 * list it (it then counts as its class's plain sub-class). */
int subclassOf(const std::string& folder);
int subclassOfPlace(win32::WinApplication* app, int place);

}
