#ifndef NFS3HP_CAR_SLOTS_H_
#define NFS3HP_CAR_SLOTS_H_

#include <x86.h>

/* How many cars the game can hold, by the place a car has in the list of
 * loaded cars -- the order the game scans `carmodel` in (tools/apply_car_slots.py).
 *
 * The game itself keeps this table in its data segment, 50 pointers from
 * 0x5f3c00 (sub_439a50 rejects an index past 0x31), and the car count sits at
 * 0x5f3cc8 immediately after it, so it could not simply be made longer.  The
 * port keeps it instead: kCarSlots pointers, in host memory, reached through
 * carSlotRecord() and setCarSlotRecord(), which the patched sub_439a50 calls.
 * Nothing else reads it.
 *
 * 512, twice the id range, because the game asks this same table with two
 * different numbers: a car's place in the list (0 to the number of cars) and
 * traffic body ids, which run to 0x1f3.  The tables the scan fills
 * (car_arrays.h) are sized for the second of those, so that both fit, and a
 * car's id may be any of the 256 values a byte has. */
namespace nfs3hp
{

constexpr x86::reg32 kCarSlots = 512;

/* The language-text number of the car at place 0: the scan gives each car the
 * text id `place + kCarTextFirst`, and the car lists read its name by that
 * (specialText, native_frontend_text.cpp).  The game's own 0x7bd was room for
 * fifty cars -- the port's text answered only 0x7bd to 0x7ee, so the fifty-first
 * car had a blank row in every car list -- and the ids after it are the
 * controllers' (0x855) and then the port's own (0x900).  0x1000 is clear of
 * all of them, with room for kCarSlots cars, and fits the 16-bit table the id
 * is kept in. */
constexpr x86::reg32 kCarTextFirst = 0x1000;

/* The record for car `index`, 0 when it has not been loaded yet. */
x86::reg32 carSlotRecord(x86::reg32 index);

/* `record` kept for car `index`. */
void setCarSlotRecord(x86::reg32 index, x86::reg32 record);

/* Every slot emptied: sub_4399f0, when the list of loaded cars is rebuilt or
 * re-sorted and a place has to be looked up again. */
void clearCarSlotRecords();

}

#endif /* !NFS3HP_CAR_SLOTS_H_ */
