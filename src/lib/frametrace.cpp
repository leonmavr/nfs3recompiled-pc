#include <lib/frametrace.h>
#include <SDL3/SDL.h>
#include <atomic>
#if !defined(_WIN32)
#include <time.h>
#endif

namespace frametrace
{

namespace
{

constexpr Uint64 kReportNs = SDL_NS_PER_SECOND;
const char* const kNames[WaitKinds] = { "present", "pace", "context", "sleep", "events" };

std::atomic<SDL_ThreadID> s_thread{ 0 };
std::atomic<Uint64> s_waits[WaitKinds];
std::atomic<Uint64> s_counts[CountKinds];
Uint64 s_startNs = 0, s_startCpuNs = 0;
unsigned s_frames = 0;

// The calling thread's own CPU time, ns; 0 where it cannot be read.
Uint64 threadCpuNs()
{
#if !defined(_WIN32)
    timespec now{};
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &now) == 0)
        return Uint64(now.tv_sec) * SDL_NS_PER_SECOND + Uint64(now.tv_nsec);
#endif
    return 0;
}

}  // namespace

bool on()
{
    static const bool asked = [] {
        const char* value = SDL_getenv("NFS_FRAME_TRACE");
        return value && *value && SDL_strcmp(value, "0") != 0 && SDL_strcasecmp(value, "off") != 0;
    }();
    return asked;
}

void addWait(Wait kind, unsigned long long ns)
{
    if (!on() || SDL_GetCurrentThreadID() != s_thread.load(std::memory_order_relaxed))
        return;
    s_waits[kind].fetch_add(ns, std::memory_order_relaxed);
}

void addCount(Count kind, unsigned long long amount)
{
    if (on())
        s_counts[kind].fetch_add(amount, std::memory_order_relaxed);
}

void frame()
{
    if (!on())
        return;
    const Uint64 now = SDL_GetTicksNS();
    const Uint64 cpu = threadCpuNs();
    if (s_thread.load(std::memory_order_relaxed) != SDL_GetCurrentThreadID())
    {
        s_thread.store(SDL_GetCurrentThreadID(), std::memory_order_relaxed);
        s_startNs = now;
        s_startCpuNs = cpu;
        s_frames = 0;
        for (auto& wait : s_waits)
            wait.store(0, std::memory_order_relaxed);
        return;
    }
    ++s_frames;
    if (now - s_startNs < kReportNs || s_frames == 0)
        return;
    const double frames = double(s_frames);
    const double wall = double(now - s_startNs) * 1e-6 / frames;
    const double own = double(cpu - s_startCpuNs) * 1e-6 / frames;
    double waited = 0.0;
    char parts[256];
    int at = 0;
    for (int k = 0; k < WaitKinds; ++k)
    {
        const double ms = double(s_waits[k].exchange(0, std::memory_order_relaxed)) * 1e-6 / frames;
        waited += ms;
        at += SDL_snprintf(parts + at, sizeof parts - size_t(at), "%s%s %.1f", k ? ", " : "", kNames[k], ms);
    }
    const double glBusy = double(s_counts[CountGlBusyNs].exchange(0, std::memory_order_relaxed)) * 1e-6 / frames;
    const double batches = double(s_counts[CountBatches].exchange(0, std::memory_order_relaxed)) / frames;
    const double vertices = double(s_counts[CountVertices].exchange(0, std::memory_order_relaxed)) / frames;
    SDL_Log("[FRAME] %u frames, %.1f ms a frame: the game thread's CPU %.1f; waiting: %s; the rest %.1f; "
            "the GL thread busy %.1f ms; %.0f batches, %.0f vertices",
            s_frames, wall, own, parts, wall - own - waited, glBusy, batches, vertices);
    s_startNs = now;
    s_startCpuNs = cpu;
    s_frames = 0;
}

}  // namespace frametrace
