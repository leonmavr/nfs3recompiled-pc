#ifndef LIB_FRAMETRACE_H_
#define LIB_FRAMETRACE_H_

/* NFS_FRAME_TRACE: where the game thread's time goes, frame by frame -- its own
 * CPU, and each kind of waiting -- once a second as `[FRAME]` (frametrace.cpp).
 * The waits are counted only on the thread that ends the frames (the one that
 * calls frame()); nothing is timed with the switch unset. */
namespace frametrace
{

enum Wait
{
    WaitPresent = 0,   // for the GL thread to finish the last frame (glthread::presentPosted)
    WaitPace,          // for the frame's time by the clock (Renderer::paceFrame, NFS_FPS_CAP)
    WaitContext,       // for another of the game's threads to hand the context over
    WaitSleep,         // in the game's own Sleep
    WaitEvent,         // in the game's own WaitForSingleObject / WaitForMultipleObjects
    WaitKinds
};

/* Counted from any thread, a frame's worth each, for the same line. */
enum Count
{
    CountGlBusyNs = 0,  // the GL thread's work (glthread's jobs), ns
    CountBatches,       // the native THRASH renderer's batches handed to it
    CountVertices,      // and their vertices
    CountKinds
};

bool on();
void addCount(Count kind, unsigned long long amount);
// A wait of `ns` on the calling thread, counted if it is the frames' thread.
void addWait(Wait kind, unsigned long long ns);
// Once a frame, on the thread that draws the frames.
void frame();

}  // namespace frametrace

#endif
