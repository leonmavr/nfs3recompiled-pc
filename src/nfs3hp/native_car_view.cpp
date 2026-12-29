#include "native_car_view.h"
#include "native_career.h"
#include "native_vinyl_menu.h"
#include <SDL3/SDL.h>
#include <algorithm>
#include <atomic>
#include <cmath>

/* Port: the camera on the car screens.
 *
 * The turning car is an `obj3d` item: a place in the view (x right, y up, z
 * away) and three angles, in turns.  Held with the mouse it spins about its
 * own upright, a turn for the picture's 640 pixels (sub_4667d0).  Here the
 * same drag, up and down, turns it about the view's x as well, which is the
 * camera going over it: from the floor's level, never under it, to nearly
 * straight above.  The wheel over the car brings the camera nearer or further:
 * the whole place is scaled, so the car stays where it is in the picture.
 *
 * The game drew the car's reflection two half heights lower in the picture,
 * whatever the camera's height; that is right only from the floor's level.  It
 * is put two half heights down the car's own upright (carViewReflection,
 * tools/apply_car_view.py). */
namespace nfs3hp
{

namespace
{

constexpr x86::reg32 kMouseX = 0x55e5e4;
constexpr x86::reg32 kMouseY = 0x55e5e8;
constexpr x86::reg32 kDialogShown = 0x4438b0;
constexpr std::int32_t kNoItem = 100;             // a screen's selected item: none
// The item's.
constexpr x86::reg32 kModel = 0x3c;               // the car, once loaded
constexpr x86::reg32 kPlace = 0x5c;               // float[3]
constexpr x86::reg32 kPitch = 0x68;               // float, turns; the spin's is the next
constexpr x86::reg32 kHeld = 0x88;                // byte: the mouse has it
constexpr x86::reg32 kHalfWidth = 0x28, kHalfHeight = 0x2c, kHalfLength = 0x30;   // of the car

constexpr float kPi = 3.14159265f;
constexpr float kLevel = 0.5f;                    // the pitch that looks along the floor; less is from above
constexpr float kDragTurns = 1.0f / 1000.0f;      // of a turn a pixel
constexpr float kLowest = 0.0f;                   // the camera's height, turns above the floor's level
constexpr float kHighest = 80.0f / 360.0f;
constexpr float kNotch = 0.90f;                   // of the distance, a notch nearer
constexpr float kFurthest = 1.4f;                 // of the screen's own distance
constexpr float kNearestAir = 1.1f;               // from the camera to the car's nearest corner: less is cut by the view's near side
constexpr float kEaseSeconds = 0.09f;
constexpr int kWheelUnit = 100;                   // a notch, in s_wheel's units
constexpr Uint64 kWheelKeyMs = 250;               // the game makes a key of a notch, this soon after it
// The picture's part the car stands in, clear of the rows on the left and the bars below.
constexpr std::int32_t kStageLeft = 230, kStageTop = 60, kStageBottom = 400;

struct View
{
    x86::reg32 item = 0;
    float home[3] = {};                           // the item's place as the screen has it
    bool fresh = false;                           // the angles not yet read
    float height = 0.0f;                          // turns
    float distance = 1.0f, wanted = 1.0f;         // of the home place
    bool held = false;
    std::int32_t mouseY = 0;
    Uint64 lastNs = 0;
};
View s_view;

std::atomic<int> s_wheel{ 0 };
std::atomic<Uint64> s_wheelAt{ 0 };

/* The car is the career's or the vinyl editor's to place. */
bool placedByOthers()
{
    return fe::careerMenuIsOpen() || fe::vinylMenuHasCar();
}

/* The pointer is over the car, or over nothing in its part of the picture. */
bool overCar(fe::Guest& guest, x86::reg32 menu)
{
    if (!s_view.item || placedByOthers() || (guest.call(kDialogShown) & 0xff) != 0)
        return false;
    const std::int32_t selected = std::int16_t(guest.word(menu + fe::menu::kSelected));
    if (selected != kNoItem)
        return fe::item::kTable + x86::reg32(guest.word(menu + fe::menu::kFirstItem) + selected) * fe::item::kSize
               == s_view.item;
    const std::int32_t x = std::int32_t(guest.dword(kMouseX)), y = std::int32_t(guest.dword(kMouseY));
    return x >= kStageLeft && y >= kStageTop && y < kStageBottom;
}

/* The least distance, whichever way the car is turned: from above, less than
 * from the floor's level, where its nose comes round towards the camera. */
float nearest(fe::Guest& guest)
{
    const x86::reg32 model = guest.dword(s_view.item + kModel);
    if (model == 0 || s_view.home[2] <= 0.0f)
        return 1.0f;
    const float angle = s_view.height * 2.0f * kPi;
    const float round = std::hypot(guest.floatAt(model + kHalfWidth), guest.floatAt(model + kHalfLength));
    const float reach = round * std::cos(angle) + guest.floatAt(model + kHalfHeight) * std::sin(angle);
    return std::clamp((reach + kNearestAir) / s_view.home[2], 0.5f, 1.0f);
}

}  // namespace

void carViewWheel(float notches)
{
    s_wheel.fetch_add(int(std::lround(notches * float(kWheelUnit))));
    s_wheelAt.store(SDL_GetTicks());
}

namespace fe
{

void carViewEnter(Guest& guest, x86::reg32 model)
{
    // The place is the .MNU's and outlives the screen; the angles are set again as its items are shown.
    if (model != 0 && model == s_view.item)
        for (int k = 0; k < 3; ++k)
            guest.setFloat(model + kPlace + x86::reg32(4 * k), s_view.home[k]);
    s_view = {};
    s_view.item = model;
    s_view.fresh = true;
    if (model != 0)
        for (int k = 0; k < 3; ++k)
            s_view.home[k] = guest.floatAt(model + kPlace + x86::reg32(4 * k));
}

void carViewFrame(Guest& guest, x86::reg32 menu, x86::reg32 model)
{
    if (model == 0 || model != s_view.item)
        return;
    const Uint64 now = SDL_GetTicksNS();
    const float dt = s_view.lastNs ? float(now - s_view.lastNs) / float(SDL_NS_PER_SECOND) : 0.0f;
    s_view.lastNs = now;
    if (s_view.fresh)
    {
        s_view.height = std::clamp(kLevel - guest.floatAt(model + kPitch), kLowest, kHighest);
        s_view.fresh = false;
    }
    const int turned = s_wheel.exchange(0);
    if (careerMenuIsOpen())
        return;

    // Dragged down, the car's top comes down with the pointer: the camera goes up.
    const std::int32_t mouseY = std::int32_t(guest.dword(kMouseY));
    const bool held = guest.byte(model + kHeld) != 0;
    if (held && s_view.held && mouseY != s_view.mouseY)
    {
        s_view.height = std::clamp(s_view.height + float(mouseY - s_view.mouseY) * kDragTurns, kLowest, kHighest);
        guest.setFloat(model + kPitch, kLevel - s_view.height);
    }
    s_view.held = held;
    s_view.mouseY = mouseY;

    if (placedByOthers())
        return;
    if (turned != 0 && SDL_GetTicks() - s_wheelAt.load() <= kWheelKeyMs && overCar(guest, menu))
        s_view.wanted *= std::pow(kNotch, float(turned) / float(kWheelUnit));
    // Tilted down from a near place above, the camera backs off as it must.
    const float least = nearest(guest);
    s_view.wanted = std::clamp(s_view.wanted, least, kFurthest);
    if (s_view.distance == s_view.wanted)
        return;
    s_view.distance += (s_view.wanted - s_view.distance) * (1.0f - std::exp(-dt / kEaseSeconds));
    s_view.distance = std::max(s_view.distance, least);
    if (std::fabs(s_view.wanted - s_view.distance) < 0.0005f)
        s_view.distance = s_view.wanted;
    for (int k = 0; k < 3; ++k)
        guest.setFloat(model + kPlace + x86::reg32(4 * k), s_view.home[k] * s_view.distance);
}

bool carViewWheelKey(Guest& guest, x86::reg32 menu)
{
    const x86::reg32 name = guest.dword(menu + menu::kName);
    return name != 0 && (guest.holds(name, "car1") || guest.holds(name, "car2"))
           && SDL_GetTicks() - s_wheelAt.load() <= kWheelKeyMs && overCar(guest, menu);
}

}  // namespace fe

/* In the 3D item's drawing (sub_466cf0), its reflection's place just made at
 * `place` (the car's, two half heights lower): for a car screen's, moved to
 * two half heights down the car's upright, `upright` in the view. */
void carViewReflection(win32::WinApplication* app, x86::reg32 item, x86::reg32 place, x86::reg32 upright)
{
    if (item == 0 || item != s_view.item || fe::careerMenuIsOpen())
        return;
    const float down = 2.0f * app->getMemory<float>(app->getMemory<x86::reg32>(item + kModel) + kHalfHeight);
    for (x86::reg32 k = 0; k < 12; k += 4)
        app->getMemory<float>(place + k) = app->getMemory<float>(item + kPlace + k) - down * app->getMemory<float>(upright + k);
}

}  // namespace nfs3hp
