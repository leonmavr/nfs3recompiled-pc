#ifndef LIB_GPUTIMER_H_
#define LIB_GPUTIMER_H_

/* NFS_GPU_TIMERS: where the GPU's time goes in a frame, without stalling it.
 * A timestamp query at each mark (the GL thread's, in the order its work was
 * sent), read back frames later when the GPU has got there; each mark's
 * segment is the time from the mark before it.  Once a second a line,
 * `[GPU]`, of each segment's average over that second's frames.  Desktop GL
 * only (ARB_timer_query, in GL 3.3); nothing on GLES or with the switch unset. */
namespace gputimer
{

bool on();
// The work sent since the last mark, ended: `name` must be a string literal.
void mark(const char* name);
// The frame's last mark (after the swap); its segments read when they are ready.
void frameEnd();

}  // namespace gputimer

#endif
