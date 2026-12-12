#ifndef LIB_PROFILER_H_
#define LIB_PROFILER_H_

/* NFS_PROFILE: a sampling profile of the game thread's CPU (profiler.cpp);
 * tools/profile_report.py reads what it writes. */
namespace profiler
{

// Once a frame, on the game thread: arms the sampling the first time, writes
// the samples so far every few seconds.
void frame();

// A moment in the profile: "mark <samples so far> <label>" in the file, so a
// report can take only what came after (tools/race_bench.py: "go", as a race
// starts).  Nothing unless the profile is running.
void mark(const char* label);

// The samples so far written now, as the game is about to end at once.
void flush();

}  // namespace profiler

#endif
