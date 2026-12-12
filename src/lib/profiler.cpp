#include <lib/profiler.h>
#include <SDL3/SDL.h>

/* NFS_PROFILE: a sampling profile of the game thread's CPU, for working on the
 * port's speed.  Every kPeriodNs of the thread's own CPU time a signal stops
 * it and its call stack is kept (backtrace); every kWriteEveryNs the stacks
 * so far are written to NFS_PROFILE_OUT (game/bench/profile.raw beside the
 * executable by default: build/game/bench/): the executable's mapping from
 * /proc/self/maps, then a line of addresses a sample, innermost first.
 * tools/profile_report.py makes a report of it with the executable's symbols.
 * Linux only (timer_create on the thread's CPU clock, SIGPROF to the thread). */
#if defined(__linux__) && !defined(__ANDROID__)

#include <execinfo.h>
#include <pthread.h>
#include <signal.h>
#include <time.h>
#include <unistd.h>
#include <sys/syscall.h>
#include <atomic>
#include <cstdio>
#include <cstring>
#include <string>
#include <utility>
#include <vector>

namespace profiler
{

namespace
{

constexpr long kPeriodNs = 1000000;                   // 1 ms of the thread's CPU
constexpr int kDepth = 32;                            // frames a sample
constexpr std::size_t kMostSamples = 120000;          // two minutes at 1 kHz
constexpr Uint64 kWriteEveryNs = 5 * SDL_NS_PER_SECOND;

struct Sample
{
    void* frames[kDepth];
    int depth;
};

std::vector<Sample> s_samples;
std::atomic<std::size_t> s_count{ 0 };
bool s_armed = false;
Uint64 s_writtenNs = 0;
std::size_t s_written = 0;
std::vector<std::pair<std::size_t, std::string>> s_marks;   // (samples before it, its label)

void onSignal(int, siginfo_t*, void*)
{
    const std::size_t at = s_count.load(std::memory_order_relaxed);
    if (at >= s_samples.size())
        return;
    Sample& sample = s_samples[at];
    sample.depth = backtrace(sample.frames, kDepth);
    s_count.store(at + 1, std::memory_order_release);
}

const char* outPath()
{
    static std::string path = [] {
        const char* asked = SDL_getenv("NFS_PROFILE_OUT");
        if (asked && *asked)
            return std::string(asked);
        const char* base = SDL_GetBasePath();   // the executable's folder: build/
        return std::string(base ? base : "./") + "game/bench/profile.raw";
    }();
    return path.c_str();
}

void write()
{
    const std::size_t count = s_count.load(std::memory_order_acquire);
    if (count == s_written)
        return;
    FILE* out = std::fopen(outPath(), "w");
    if (!out)
        return;
    // The executable's mappings, so the addresses can be put back to its symbols.
    char self[512] = {};
    const ssize_t length = readlink("/proc/self/exe", self, sizeof self - 1);
    if (FILE* maps = std::fopen("/proc/self/maps", "r"))
    {
        char line[1024];
        while (std::fgets(line, sizeof line, maps))
            if (length > 0 && std::strstr(line, self))
                std::fprintf(out, "map %s", line);
        std::fclose(maps);
    }
    for (const auto& m : s_marks)
        std::fprintf(out, "mark %zu %s\n", m.first, m.second.c_str());
    for (std::size_t i = 0; i < count; ++i)
    {
        std::fputs("s", out);
        for (int k = 0; k < s_samples[i].depth; ++k)
            std::fprintf(out, " %p", s_samples[i].frames[k]);
        std::fputc('\n', out);
    }
    std::fclose(out);
    s_written = count;
    SDL_Log("[PROFILE] %zu samples of the game thread written to %s", count, outPath());
}

}  // namespace

void frame()
{
    static const bool wanted = [] {
        const char* value = SDL_getenv("NFS_PROFILE");
        return value && *value && SDL_strcmp(value, "0") != 0 && SDL_strcasecmp(value, "off") != 0;
    }();
    if (!wanted)
        return;
    const Uint64 now = SDL_GetTicksNS();
    if (!s_armed)
    {
        s_armed = true;
        s_samples.resize(kMostSamples);
        SDL_CreateDirectory((std::string(SDL_GetBasePath() ? SDL_GetBasePath() : "./") + "game/bench").c_str());
        void* warm[4];
        backtrace(warm, 4);   // its first call loads what it needs: not in the signal
        struct sigaction action {};
        action.sa_sigaction = onSignal;
        action.sa_flags = SA_SIGINFO | SA_RESTART;
        sigemptyset(&action.sa_mask);
        sigaction(SIGPROF, &action, nullptr);
        clockid_t clock;
        sigevent event {};
        event.sigev_notify = SIGEV_THREAD_ID;
        event.sigev_signo = SIGPROF;
        event._sigev_un._tid = pid_t(syscall(SYS_gettid));
        timer_t timer;
        if (pthread_getcpuclockid(pthread_self(), &clock) != 0 || timer_create(clock, &event, &timer) != 0)
        {
            SDL_Log("[PROFILE] no timer on this thread's clock: no profile");
            return;
        }
        itimerspec every {};
        every.it_interval.tv_nsec = kPeriodNs;
        every.it_value.tv_nsec = kPeriodNs;
        timer_settime(timer, 0, &every, nullptr);
        s_writtenNs = now;
        SDL_Log("[PROFILE] the game thread sampled every %ld us of its CPU, to %s", kPeriodNs / 1000, outPath());
        return;
    }
    if (now - s_writtenNs >= kWriteEveryNs)
    {
        s_writtenNs = now;
        write();
    }
}

void mark(const char* label)
{
    if (!s_armed)
        return;
    s_marks.emplace_back(s_count.load(std::memory_order_acquire), label ? label : "");
    s_written = std::size_t(-1);   // written again, mark and all, even with no new samples
}

void flush()
{
    if (s_armed)
        write();
}

}  // namespace profiler

#else

namespace profiler
{
void frame() {}
void mark(const char*) {}
void flush() {}
}

#endif
