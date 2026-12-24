#include <nfs3hp.h>
#include "native_frontend.h"
#include <SDL3/SDL.h>
#include <atomic>
#include <cctype>

/* Port: conveniences of the droplists (widget 0x1d: the car screens' car
 * list, the opponents' and the rest), hooked into the game's own code by
 * tools/apply_droplist.py.
 *
 * Scrolling at the edge (dropListRow).  An open droplist's frame (sub_4634d0)
 * asks which row the pointer is on (sub_49c1c0: -1 above the rows, the row's
 * number below them past the last).  Above or below the rows it scrolls a row
 * at a time (one every 16 of the game's ticks), and on a row it picks it.  The
 * pointer within kEdge pixels of the rows' top or bottom now counts as above or
 * below them, so the list scrolls with the pointer still on it -- while there
 * are rows to scroll to that way; at the list's end the edge row is picked as
 * before.
 *
 * The wheel (dropListWheel, from the desktop's mouse watch in nfs3hp_main.cpp)
 * scrolls an open droplist kWheelRows rows a notch, in its frame (dropListRow);
 * the row under the pointer is then picked as ever.  Notches older than
 * kWheelStale, turned with no list open, are let go.
 *
 * Jumping to a letter (dropListKey).  A letter or a digit pressed on a droplist
 * goes to the next row offered whose text starts with it, case aside, from the
 * row chosen now and round past the end: L on the car list goes to the first
 * car starting with L, pressed again to the next.  Open, the row is highlighted
 * and scrolled into sight and the pointer put on it, as the arrows do; shut,
 * it is chosen, as left and right choose.
 *
 * A row picked (dropListChosen, dropListTakeChosen): a click or Enter on a row
 * of an open list is kept for the screen to ask after, which cannot tell it
 * from the setting alone when the row is the one it had -- the car screens rev
 * the car picked (native_car_rev.h). */
namespace nfs3hp
{

namespace
{

namespace droplist
{
// The game's.
constexpr x86::reg32 kMouseY = 0x55e5e8;
constexpr x86::reg32 kListName = 0x64;        // item: its list's name
constexpr x86::reg32 kOpen = 0x40;            // word: dropped down
constexpr x86::reg32 kRowsTop = 0x1a;         // word: the rows' top, in screen pixels
constexpr x86::reg32 kRowsLeft = 0x1c;        // word
constexpr x86::reg32 kRowsWidth = 0x1e;       // word
constexpr x86::reg32 kHighlighted = 0x56;     // word: the row highlighted while open
constexpr x86::reg32 kMostShown = 0x58;       // word: maxvisitem
constexpr x86::reg32 kShown = 0x5a;           // word: rows shown, at most kMostShown
constexpr x86::reg32 kFirstShown = 0x5c;      // word
constexpr x86::reg32 kLastShown = 0x5e;       // word
constexpr std::int32_t kRowHeight = 16;
constexpr x86::reg32 kFrameCount = 0x30;      // sub_4634d0's [ebp - 0x30]: the list's length
constexpr x86::reg32 kListTexts = 0x442c80;   // eax a list's name, edx where its choice's address goes: its rows' text ids
constexpr x86::reg32 kListOffered = 0x442bf0; // eax a list's name: a word a row, 0 not offered; 0 for all offered
constexpr x86::reg32 kListLength = 0x442c50;  // eax a list's name
constexpr x86::reg32 kText = 0x4d1850;        // eax a text id: its string
constexpr x86::reg32 kSetMousePosition = 0x49bfc0;  // eax x, edx y
constexpr x86::reg32 kHandled = 2;            // the key handler's result for a key it took
// The port's.
constexpr std::int32_t kEdge = 4;             // pixels inside the rows' top and bottom that scroll
constexpr x86::reg32 kScratch = 16;           // bytes of stack for the choice's address
constexpr std::int32_t kWheelRows = 3;        // rows a notch of the wheel scrolls
constexpr int kWheelUnit = 100;               // a notch, in s_wheel's units (a trackpad turns parts of one)
constexpr Uint64 kWheelStale = 250;           // ms: notches older than this are let go
}  // namespace droplist

// The wheel's turn not yet scrolled, up positive, and when it was last turned.
std::atomic<int> s_wheel{ 0 };
std::atomic<Uint64> s_wheelAt{ 0 };

// The setting the last row was picked for, 0 once asked after.
x86::reg32 s_chosen = 0;

/* Whole notches of the wheel turned since last asked, the part of one kept. */
std::int32_t wheelNotches()
{
    using namespace droplist;
    const int turned = s_wheel.exchange(0);
    if (turned == 0)
        return 0;
    if (SDL_GetTicks() - s_wheelAt.load() > kWheelStale)
        return 0;
    const int notches = turned / kWheelUnit;
    s_wheel.fetch_add(turned - notches * kWheelUnit);
    return notches;
}

std::int32_t sword(win32::WinApplication* app, x86::reg32 address)
{
    return std::int16_t(app->getMemory<x86::reg16>(address));
}

/* The registers a hook that calls into the game hands back as it found them. */
struct SavedRegisters
{
    explicit SavedRegisters(x86::CPU& cpu)
        : cpu(cpu), eax(cpu.eax), ebx(cpu.ebx), ecx(cpu.ecx), edx(cpu.edx), esi(cpu.esi), edi(cpu.edi),
          ebp(cpu.ebp), esp(cpu.esp)
    {
    }
    ~SavedRegisters()
    {
        cpu.eax = eax;
        cpu.ebx = ebx;
        cpu.ecx = ecx;
        cpu.edx = edx;
        cpu.esi = esi;
        cpu.edi = edi;
        cpu.ebp = ebp;
        cpu.esp = esp;
    }
    x86::CPU& cpu;
    x86::reg32 eax, ebx, ecx, edx, esi, edi, ebp, esp;
};

}  // namespace

/* The desktop's mouse wheel turned (SDL_EVENT_MOUSE_WHEEL, on SDL's thread). */
void dropListWheel(float notches)
{
    s_wheel.fetch_add(int(notches * float(droplist::kWheelUnit)));
    s_wheelAt.store(SDL_GetTicks());
}

/* In the key handler, a row picked and its number just put in the setting at
 * `choice`. */
void dropListChosen(x86::reg32 choice)
{
    s_chosen = choice;
}

/* That setting's address, once; 0 for none since last asked. */
x86::reg32 dropListTakeChosen()
{
    const x86::reg32 chosen = s_chosen;
    s_chosen = 0;
    return chosen;
}

/* In an open droplist's frame (esi), the pointer's row just found (eax): the
 * rows' top and bottom kEdge pixels count as past them while the list can
 * scroll that way. */
x86::reg32 dropListRow(win32::WinApplication* app, x86::CPU& cpu)
{
    using namespace droplist;
    const x86::reg32 item = cpu.esi;
    const std::int32_t row = std::int32_t(cpu.eax);
    const std::int32_t shown = sword(app, item + kShown);
    if (shown <= 0 || sword(app, item + kOpen) == 0)
        return cpu.eax;
    const std::int32_t mouseY = std::int32_t(app->getMemory<x86::reg32>(kMouseY));
    const std::int32_t top = sword(app, item + kRowsTop);
    const std::int32_t bottom = top + shown * kRowHeight;
    const std::int32_t length = std::int32_t(app->getMemory<x86::reg32>(cpu.ebp - kFrameCount));
    if (const std::int32_t notches = wheelNotches())
    {
        const std::int32_t first = SDL_clamp(sword(app, item + kFirstShown) - notches * kWheelRows, 0,
                                             SDL_max(0, length - shown));
        app->getMemory<x86::reg16>(item + kFirstShown) = x86::reg16(first);
        app->getMemory<x86::reg16>(item + kLastShown) = x86::reg16(first + shown - 1);
    }
    if (row == 0 && mouseY - top <= kEdge && sword(app, item + kFirstShown) > 0)
        return x86::reg32(-1);
    if (row == shown - 1 && bottom - mouseY <= kEdge && sword(app, item + kLastShown) < length - 1)
        return x86::reg32(shown);
    return cpu.eax;
}

/* At the top of a droplist's key handler (sub_463ff0: eax the item, bx the
 * key): a letter or a digit taken here, the handler's return done. */
bool dropListKey(win32::WinApplication* app, x86::CPU& cpu)
{
    using namespace droplist;
    const std::uint16_t key = std::uint16_t(cpu.ebx);
    if (key > 0xff || !std::isalnum(key))
        return false;
    const char wanted = char(std::tolower(key));
    const x86::reg32 item = cpu.eax;
    {
        SavedRegisters saved(cpu);
        fe::Guest guest(app, cpu);
        try
        {
            cpu.esp -= kScratch;
            const x86::reg32 choiceAt = cpu.esp;
            guest.setDword(choiceAt, 0);
            const x86::reg32 name = guest.dword(item + kListName);
            const x86::reg32 texts = guest.call(kListTexts, fe::args({ name, choiceAt }));
            const x86::reg32 choice = guest.dword(choiceAt);
            const x86::reg32 offered = guest.call(kListOffered, fe::args({ name }));
            const std::int32_t length = std::int32_t(guest.call(kListLength, fe::args({ name })));
            if (texts == 0 || choice == 0 || length <= 0)
                return false;
            const bool open = guest.word(item + kOpen) != 0;
            const std::int32_t now = open ? sword(app, item + kHighlighted) : std::int32_t(guest.dword(choice));
            std::int32_t found = -1;
            for (std::int32_t step = 1; step <= length && found < 0; ++step)
            {
                const std::int32_t row = ((now + step) % length + length) % length;
                if (offered != 0 && guest.word(offered + x86::reg32(2 * row)) == 0)
                    continue;
                const std::int16_t id = std::int16_t(guest.word(texts + x86::reg32(2 * row)));
                if (id == 0)
                    continue;
                x86::reg32 text = guest.call(kText, fe::args({ x86::reg32(std::int32_t(id)) }));
                while (text != 0 && guest.byte(text) == ' ')
                    ++text;
                if (text != 0 && std::tolower(guest.byte(text)) == wanted)
                    found = row;
            }
            if (found < 0)
                return false;
            guest.setWord(item + kHighlighted, std::uint16_t(found));
            if (open)
            {
                const std::int32_t shown = sword(app, item + kShown);
                std::int32_t first = sword(app, item + kFirstShown);
                if (found < first)
                    first = found;
                else if (found > first + shown - 1)
                    first = found - (shown - 1);
                guest.setWord(item + kFirstShown, std::uint16_t(first));
                guest.setWord(item + kLastShown, std::uint16_t(first + shown - 1));
                const std::int32_t x = sword(app, item + kRowsLeft) + sword(app, item + kRowsWidth) / 2;
                const std::int32_t y = sword(app, item + kRowsTop) + (found - first) * kRowHeight + kRowHeight / 2;
                guest.call(kSetMousePosition, fe::args({ x86::reg32(x), x86::reg32(y) }));
            }
            else
                guest.setDword(choice, x86::reg32(found));
        }
        catch (const fe::Terminated&)
        {
            return false;
        }
    }
    // As the handler's own ret: its result, the return address popped.
    cpu.eax = kHandled;
    cpu.esp += 4;
    return true;
}

}  // namespace nfs3hp
