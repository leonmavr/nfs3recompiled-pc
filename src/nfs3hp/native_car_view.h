#ifndef NFS3HP_NATIVE_CAR_VIEW_H_
#define NFS3HP_NATIVE_CAR_VIEW_H_

#include "native_frontend.h"

/* Port: the camera on the car screens (car1, car2) goes up and down as the car
 * is dragged, and nearer and further with the wheel (native_car_view.cpp). */
namespace nfs3hp
{

/* The desktop's mouse wheel turned (SDL's thread). */
void carViewWheel(float notches);

namespace fe
{

/* The screen opens; and each pass of it, `model` its turning car's item. */
void carViewEnter(Guest& guest, x86::reg32 model);
void carViewFrame(Guest& guest, x86::reg32 menu, x86::reg32 model);
/* Whether an Up or Down key just read is a notch of the wheel over the car. */
bool carViewWheelKey(Guest& guest, x86::reg32 menu);

}  // namespace fe
}  // namespace nfs3hp

#endif  // NFS3HP_NATIVE_CAR_VIEW_H_
