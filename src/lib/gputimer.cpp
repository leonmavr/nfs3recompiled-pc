#include <lib/gputimer.h>
#include <lib/glcompat.h>
#include <SDL3/SDL.h>
#include <array>
#include <cstring>
#include <string>
#include <vector>

namespace gputimer
{

#if !NFS_GLES

namespace
{

constexpr int kFrames = 6;        // frames of queries in flight, read the oldest
constexpr int kMarks = 24;        // marks a frame, at most
constexpr Uint64 kReportNs = SDL_NS_PER_SECOND;

PFNGLGENQUERIESPROC s_genQueries = nullptr;
PFNGLQUERYCOUNTERPROC s_queryCounter = nullptr;
PFNGLGETQUERYOBJECTIVPROC s_getQueryObjectiv = nullptr;
PFNGLGETQUERYOBJECTUI64VPROC s_getQueryObjectui64v = nullptr;

struct Frame
{
    std::array<GLuint, kMarks> queries{};
    std::array<const char*, kMarks> names{};
    int count = 0;
    bool closed = false;
};

struct Totals
{
    std::vector<const char*> names;   // in the order first seen
    std::vector<double> ms;
    int frames = 0;
};

std::array<Frame, kFrames> s_frames;
int s_current = 0;
SDL_GLContext s_context = nullptr;
Totals s_totals;
Uint64 s_reportedNs = 0;

bool wanted()
{
    static const bool asked = [] {
        const char* value = SDL_getenv("NFS_GPU_TIMERS");
        return value && *value && SDL_strcmp(value, "0") != 0 && SDL_strcasecmp(value, "off") != 0;
    }();
    return asked;
}

bool loaded()
{
    static int state = 0;   // 0 not tried, 1 loaded, -1 not there
    if (state == 0)
    {
        s_genQueries = reinterpret_cast<PFNGLGENQUERIESPROC>(SDL_GL_GetProcAddress("glGenQueries"));
        s_queryCounter = reinterpret_cast<PFNGLQUERYCOUNTERPROC>(SDL_GL_GetProcAddress("glQueryCounter"));
        s_getQueryObjectiv = reinterpret_cast<PFNGLGETQUERYOBJECTIVPROC>(SDL_GL_GetProcAddress("glGetQueryObjectiv"));
        s_getQueryObjectui64v =
            reinterpret_cast<PFNGLGETQUERYOBJECTUI64VPROC>(SDL_GL_GetProcAddress("glGetQueryObjectui64v"));
        state = s_genQueries && s_queryCounter && s_getQueryObjectiv && s_getQueryObjectui64v ? 1 : -1;
        SDL_Log("[GPU] timers %s", state > 0 ? "on" : "not offered by this GL");
    }
    return state > 0;
}

/* A race and the menus each have a context of their own: queries made in the
 * last are let go (not deleted there), new ones made in this. */
void followContext()
{
    const SDL_GLContext now = SDL_GL_GetCurrentContext();
    if (now == s_context)
        return;
    s_context = now;
    for (Frame& frame : s_frames)
    {
        s_genQueries(kMarks, frame.queries.data());
        frame.count = 0;
        frame.closed = false;
    }
    s_current = 0;
}

void add(const char* name, double ms)
{
    for (std::size_t i = 0; i < s_totals.names.size(); ++i)
        if (s_totals.names[i] == name || std::strcmp(s_totals.names[i], name) == 0)
        {
            s_totals.ms[i] += ms;
            return;
        }
    s_totals.names.push_back(name);
    s_totals.ms.push_back(ms);
}

/* A closed frame whose last query is done: its segments into the totals. */
bool read(Frame& frame)
{
    if (!frame.closed || frame.count < 2)
        return false;
    GLint ready = 0;
    s_getQueryObjectiv(frame.queries[std::size_t(frame.count - 1)], GL_QUERY_RESULT_AVAILABLE, &ready);
    if (!ready)
        return false;
    GLuint64 last = 0;
    s_getQueryObjectui64v(frame.queries[0], GL_QUERY_RESULT, &last);
    for (int i = 1; i < frame.count; ++i)
    {
        GLuint64 at = 0;
        s_getQueryObjectui64v(frame.queries[std::size_t(i)], GL_QUERY_RESULT, &at);
        add(frame.names[std::size_t(i)], at > last ? double(at - last) * 1e-6 : 0.0);
        last = at;
    }
    ++s_totals.frames;
    frame.count = 0;
    frame.closed = false;
    return true;
}

void report()
{
    const Uint64 now = SDL_GetTicksNS();
    if (now - s_reportedNs < kReportNs || s_totals.frames == 0)
        return;
    s_reportedNs = now;
    std::string line;
    double total = 0.0;
    char part[96];
    for (std::size_t i = 0; i < s_totals.names.size(); ++i)
    {
        const double ms = s_totals.ms[i] / s_totals.frames;
        total += ms;
        SDL_snprintf(part, sizeof part, "%s%s %.2f", line.empty() ? "" : ", ", s_totals.names[i], ms);
        line += part;
    }
    SDL_Log("[GPU] ms a frame over %d frames: %s; all %.2f", s_totals.frames, line.c_str(), total);
    s_totals = Totals();
}

}  // namespace

bool on()
{
    return wanted() && loaded();
}

void mark(const char* name)
{
    if (!on())
        return;
    followContext();
    Frame& frame = s_frames[std::size_t(s_current)];
    if (frame.closed || frame.count >= kMarks)
        return;
    s_queryCounter(frame.queries[std::size_t(frame.count)], GL_TIMESTAMP);
    frame.names[std::size_t(frame.count)] = name;
    ++frame.count;
}

void frameEnd()
{
    if (!on())
        return;
    mark("swap");
    s_frames[std::size_t(s_current)].closed = true;
    // The oldest frames read as they come ready; a frame still not ready when
    // its slot comes round again is dropped.
    for (int k = 1; k <= kFrames; ++k)
        read(s_frames[std::size_t((s_current + k) % kFrames)]);
    s_current = (s_current + 1) % kFrames;
    Frame& next = s_frames[std::size_t(s_current)];
    next.count = 0;
    next.closed = false;
    // The next frame's segments run from here.
    mark("idle");   // its first segment is named by its next mark; this one only starts it
    report();
}

#else

bool on() { return false; }
void mark(const char*) {}
void frameEnd() {}

#endif

}  // namespace gputimer
