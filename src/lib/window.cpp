#include <lib/window.h>
#include <lib/thread.h>
#include <lib/glplatform.h>
#include <SDL3/SDL.h>
#include <cstring>
#include <cstdarg>

#define WM_KEYDOWN  0x0100
#define WM_KEYUP    0x0101
#define WM_CHAR     0x0102

namespace win32
{

Uint32 g_userEvent   = 0;
Uint32 g_userEvent1  = 0;
Uint32 g_userEvent2  = 0;
Uint32 g_wmCharEvent = 0;

static struct CustomEventRegistrar
{
    CustomEventRegistrar()
    {
        Uint32 base = SDL_RegisterEvents(4);
        g_userEvent   = base + 0;
        g_userEvent1  = base + 1;
        g_userEvent2  = base + 2;
        g_wmCharEvent = base + 3;
    }
} s_customEventRegistrar;

#ifdef NFS_TRACE_MSG
unsigned g_traceFrames = 0;

/* Woken-for-nothing counters, per pumping thread.  SDL_WaitEvent returning is
 * not the same as the game receiving a message: everything the switch below
 * drops on the floor is a wakeup the guest never learns about.  Counted, not
 * logged one by one -- at mouse-motion rates the logging would itself change
 * what is being measured. */
static thread_local unsigned s_ignoredEvents = 0;
/* Thread-targeted wakeups (g_userEvent2) that belonged to a different guest
 * thread.  The port has one global SDL queue and no per-thread queues, so
 * every blocked pump wakes for all of them. */
static thread_local unsigned s_foreignWakes = 0;

void msgTrace(const char* fmt, ...)
{
    char buffer[512];
    va_list args;
    va_start(args, fmt);
    SDL_vsnprintf(buffer, sizeof(buffer), fmt, args);
    va_end(args);
    SDL_Log("[MSG] f%u t%u %ums %s",
            g_traceFrames,
            unsigned(Thread::currentThreadId()),
            unsigned(SDL_GetTicks()),
            buffer);
}

bool msgTraceRateLimit(unsigned& hits)
{
    ++hits;
    return hits <= 8u || (hits % 64u) == 0u;
}
#endif


static const x86::reg32 WM_QUIT = 0x0012;
static const x86::reg32 WM_USER = 0x0400;
static const x86::reg32 WM_USER_END = 0xC000;
static WindowClass* s_class;

static bool s_keyDown[256];

#ifndef __ANDROID__
/* The Return key-up of an Alt+Enter that toggled fullscreen: the game never saw
 * its key-down, so it must not see the release either. */
static bool s_swallowReturnUp = false;
#endif

bool Window::isKeyDown(int vkCode)
{
    return vkCode >= 0 && vkCode < 256 && s_keyDown[vkCode];
}

/* SDL's scancode (USB HID usage) to the scan code Windows puts in a key
 * message's lParam: hardware differences aside, the PC's set 1, which is also
 * the way the game names a key.  The first hundred are the letters, digits and
 * punctuation, the arrows and the function keys; past them the modifiers, which
 * Windows sends too and the game's own key handler marks down (0x564818) once
 * it has a scan code -- before, they all came out as code 0 and were lost. */
static const x86::reg8 s_scancodeTable[256] =
{
    0x00, 0x00, 0x00, 0x00, 0x1E, 0x30, 0x2E, 0x20, 0x12, 0x21,
    0x22, 0x23, 0x17, 0x24, 0x25, 0x26, 0x32, 0x31, 0x18, 0x19,
    0x10, 0x13, 0x1F, 0x14, 0x16, 0x2F, 0x11, 0x2D, 0x15, 0x2C,
    0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B,
    0x1C, 0x01, 0x0E, 0x0F, 0x39, 0x0C, 0x0D, 0x1A, 0x1B, 0x2B,
    0x00, 0x27, 0x28, 0x29, 0x33, 0x34, 0x35, 0x3A, 0x3B, 0x3C,
    0x3D, 0x3E, 0x3F, 0x40, 0x41, 0x42, 0x43, 0x44, 0x57, 0x58,
    0x37, 0x46, 0x59, 0x52, 0x47, 0x49, 0x53, 0x4F, 0x51, 0x4D,
    0x4B, 0x50, 0x48, 0x45, 0x35, 0x37, 0x4A, 0x4E, 0x1C, 0x4F,
    0x50, 0x51, 0x4B, 0x4C, 0x4D, 0x47, 0x48, 0x49, 0x52, 0x53,
    // 100 to 223: the rest of the keyboard, which the game does not name
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00,
    // 224: the modifiers -- left ctrl, shift, alt; right ctrl, shift, alt
    0x1D, 0x2A, 0x38, 0x00, 0x00, 0x36, 0x38, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00
};


WindowClass::WindowClass(x86::reg32 windowProc)
    :   m_wndProc(windowProc)
{
    s_class = this;
}

WindowClass::~WindowClass()
{
}

namespace
{

/* GL attributes select the pixel format, so they must be set before the window
 * exists.  Upstream set none and took SDL's default, which is a desktop GL
 * context -- on Android that fails outright. */
SDL_WindowFlags requestGlContext()
{
#if NFS_GLES
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_ES);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 3);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 0);
    SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 16);
    /* Android owns the whole screen; a resizable window means nothing there. */
    return SDL_WINDOW_OPENGL | SDL_WINDOW_FULLSCREEN;
#else
    return SDL_WINDOW_RESIZABLE | SDL_WINDOW_OPENGL;
#endif
}

#ifndef __ANDROID__
/* A desktop window's size.  The game asks for 800x600, a monitor's size in
 * 1998; a desktop has more screen than that.  1280x720 is the smallest 16:9
 * the Graphics menu offers (tools/apply_widescreen.py) and what a race draws
 * at by default -- and, since Dynamic Fullscreen takes its size from the
 * window, what a race is then drawn at too.  A display with no room for it
 * gets it shrunk, keeping its shape.  NFS_WINDOW=WIDTHxHEIGHT picks another. */
void desktopWindowSize(int& w, int& h)
{
    int width = 1280, height = 720;
    const char* requested = SDL_getenv("NFS_WINDOW");
    if (requested && *requested)
    {
        int askedW = 0, askedH = 0;
        if (SDL_sscanf(requested, "%dx%d", &askedW, &askedH) == 2 && askedW >= 320 && askedH >= 240)
        {
            w = askedW;
            h = askedH;
            return;
        }
        SDL_Log("window: NFS_WINDOW=\"%s\" is not WIDTHxHEIGHT", requested);
    }
    if (const SDL_DisplayMode* display = SDL_GetDesktopDisplayMode(SDL_GetPrimaryDisplay()))
    {
        if (display->w > 0 && display->h > 0)
        {
            const int mostW = display->w * 9 / 10, mostH = display->h * 9 / 10;
            if (width > mostW || height > mostH)
            {
                width = SDL_min(width, mostW) & ~3;
                height = width * 9 / 16;
                if (height > mostH)
                {
                    height = mostH & ~1;
                    width = (height * 16 / 9) & ~3;
                }
            }
        }
    }
    w = width;
    h = height;
}

/* Alt+Enter: the window between the desktop and a borderless fullscreen, the
 * fullscreen mode being the display's own.  Nothing else changes: the renderer
 * letterboxes whatever the game draws into the new size, and Dynamic Fullscreen
 * measures the window again when the next race opens its mode. */
bool toggleFullscreen(SDL_Window* window)
{
    if (!window)
        return false;
    const bool fullscreen = (SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN) != 0;
    if (!SDL_SetWindowFullscreen(window, !fullscreen))
    {
        SDL_Log("[SCREEN] fullscreen: %s", SDL_GetError());
        return false;
    }
    SDL_Log("[SCREEN] %s", fullscreen ? "windowed" : "fullscreen");
    return true;
}
#endif

}

Window::Window(const char *title, int /*x*/, int /*y*/, int w, int h)
    :   m_window(nullptr)
{
#ifndef __ANDROID__
    desktopWindowSize(w, h);
#endif
    SDL_WindowFlags flags = requestGlContext();
    /* NFS_HEADLESS: no window on the screen -- an automatic race run
     * by tools/tune_difficulty.py (native_autorace.cpp) draws all the same. */
    if (const char* headless = SDL_getenv("NFS_HEADLESS"))
        if (*headless && SDL_strcmp(headless, "0") != 0 && SDL_strcasecmp(headless, "off") != 0)
            flags |= SDL_WINDOW_HIDDEN;
#ifndef __ANDROID__
    /* NFS_HIGH_DPI (on): the window's buffer in the screen's own pixels.
     * Without it, under a desktop scaled by 125% a 1920x1080 screen gave a
     * 1536x864 buffer: the game's 1920x1080 frame shrunk into it, and the
     * compositor scaling it up again on the same GPU every frame, its work
     * queued behind the game's -- the swap then waited 60 to 130 ms for a
     * buffer back several times a second (2026-12-12).  In the screen's pixels
     * a fullscreen buffer can go to the screen as it is.  The renderer, Dynamic
     * Fullscreen and the mouse all count in pixels already. */
    const char* highDpi = SDL_getenv("NFS_HIGH_DPI");
    if (!highDpi || (SDL_strcmp(highDpi, "0") != 0 && SDL_strcasecmp(highDpi, "off") != 0))
        flags |= SDL_WINDOW_HIGH_PIXEL_DENSITY;
#endif
    m_window = SDL_CreateWindow(title, w, h, flags);
    if (!m_window)
    {
        SDL_LogError(SDL_LOG_CATEGORY_VIDEO, "Failed to create window: %s", SDL_GetError());
        return;
    }
#ifndef __ANDROID__
    SDL_SetWindowPosition(m_window, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED);
    /* A game opens on the whole screen: borderless, so no title bar and no
     * frame, as Alt+Enter's fullscreen is.  The renderer keeps the picture's
     * own shape and pads the rest with black (renderer.cpp), so a screen of
     * another shape gets bars rather than a stretched picture.  NFS_FULLSCREEN=0
     * opens a window instead, as the port did before. */
    const char* fullscreen = SDL_getenv("NFS_FULLSCREEN");
    if (!fullscreen || SDL_strcmp(fullscreen, "0") != 0)
        toggleFullscreen(m_window);
    int openedW = 0, openedH = 0;
    SDL_GetWindowSizeInPixels(m_window, &openedW, &openedH);
    SDL_Log("[SCREEN] window %dx%d", openedW, openedH);
#endif
}

Window::~Window()
{
}

x86::reg32 Window::getMessage(const x86::CPU& cpu, MSG* result, Window *window, x86::reg32 filterMin, x86::reg32 msgMax)
{
#ifdef NFS_TRACE_MSG
    const Uint64 waitStart = SDL_GetTicks();
    const unsigned framesAtEntry = g_traceFrames;
    s_ignoredEvents = 0;
    s_foreignWakes = 0;
    const x86::reg32 more = getMessageImpl(cpu, result, window, filterMin, msgMax);
    /* blocked= is the whole point: a pump that returns immediately every time
     * is being fed by something, one that sits at 3000 ms is waiting for input
     * nobody is sending.  frames_meanwhile= says whether the picture moved
     * while it waited (someone else presenting) or stood still with it. */
    msgTrace("GetMessageA   <- msg=0x%04x wParam=0x%08x lParam=0x%08x hWnd=%u "
             "blocked=%ums frames_meanwhile=%u ignored=%u foreign_wakes=%u more=%u",
             unsigned(result->message), unsigned(result->wParam),
             unsigned(result->lParam), unsigned(result->hWindow),
             unsigned(SDL_GetTicks() - waitStart),
             g_traceFrames - framesAtEntry,
             s_ignoredEvents, s_foreignWakes, unsigned(more));
    return more;
#else
    return getMessageImpl(cpu, result, window, filterMin, msgMax);
#endif
}

x86::reg32 Window::getMessageImpl(const x86::CPU& cpu, MSG* result, Window *window, x86::reg32 filterMin, x86::reg32 msgMax)
{
    NFS2_USE(window);
    NFS2_USE(filterMin);
    NFS2_USE(msgMax);
    static LPARAM s_lastLParam;
    memset(result, 0, sizeof(MSG));
    SDL_Event event;
    for (;;)
    {
        if (SDL_WaitEvent(&event))
        {
            if (cpu.terminate)
                return 0;
            if (event.type == g_userEvent || event.type == g_userEvent1)
            {
                result->message = x86::reg32(event.user.code);
                result->wParam = static_cast<x86::reg32>(reinterpret_cast<intptr_t>(event.user.data1));
                result->lParam = static_cast<x86::reg32>(reinterpret_cast<intptr_t>(event.user.data2));
                result->hWindow = event.user.windowID;
                return result->message != WM_QUIT;
            }
            else if (event.type == g_userEvent2)
            {
                const x86::reg32 tid = static_cast<x86::reg32>(reinterpret_cast<intptr_t>(event.user.data1));
                if (tid == Thread::currentThreadId())
                {
                    return 0;
                }
#ifdef NFS_TRACE_MSG
                else
                {
                    ++s_foreignWakes;
                }
#endif
            }
            else if (event.type == g_wmCharEvent)
            {
                result->message = WM_CHAR;
                result->wParam = static_cast<x86::reg32>(reinterpret_cast<intptr_t>(event.user.data1));
                result->lParam = static_cast<x86::reg32>(reinterpret_cast<intptr_t>(event.user.data2));
                return 1;
            }
            else
            {
                switch (event.type)
                {
                case SDL_EVENT_QUIT:
                    // Said, because a game that closes by itself leaves nothing else behind.
                    SDL_Log("[EXIT] SDL asked the game to quit");
                    result->message = WM_QUIT;
                    return 0;
                case SDL_EVENT_KEY_DOWN:
                case SDL_EVENT_KEY_UP:
                    {
                        SDL_Scancode scancode = event.key.scancode;
                        SDL_Keycode sym = event.key.key;

#ifndef __ANDROID__
                        /* Alt+Enter: fullscreen, as a desktop expects.  Both
                         * halves of the press are eaten -- the game's menus
                         * would take a Return they have no key-down for as a
                         * confirm. */
                        if (sym == SDLK_RETURN || sym == SDLK_KP_ENTER)
                        {
                            if (event.type == SDL_EVENT_KEY_DOWN && (event.key.mod & SDL_KMOD_ALT))
                            {
                                if (!event.key.repeat)
                                    toggleFullscreen(SDL_GetWindowFromID(event.key.windowID));
                                s_swallowReturnUp = true;
                                continue;
                            }
                            if (s_swallowReturnUp)
                            {
                                if (event.type == SDL_EVENT_KEY_UP)
                                    s_swallowReturnUp = false;
                                continue;
                            }
                        }
#endif

                        BOOL isWMChar = false;

                        result->lParam = 1;

                        switch (sym)
                        {
                            case SDLK_LSHIFT:
                            case SDLK_RSHIFT:
                                result->wParam = 0x10;
                                break;
                            case SDLK_PAGEDOWN:
                                result->wParam = 0x21;
                                break;
                            case SDLK_PAGEUP:
                                result->wParam = 0x22;
                                break;
                            case SDLK_END:
                                result->wParam = 0x23;
                                break;
                            case SDLK_HOME:
                                result->wParam = 0x24;
                                break;
                            case SDLK_LEFT:
                                result->wParam = 0x25;
                                break;
                            case SDLK_UP:
                                result->wParam = 0x26;
                                break;
                            case SDLK_RIGHT:
                                result->wParam = 0x27;
                                break;
                            case SDLK_DOWN:
                                result->wParam = 0x28;
                                break;
                            case SDLK_INSERT:
                                result->wParam = 0x2D;
                                break;
                            case SDLK_DELETE:
                                result->wParam = 0x2E;
                                break;
                            case SDLK_KP_0:
                                result->wParam = 0x60;
                                break;
                            case SDLK_KP_1:
                                result->wParam = 0x61;
                                break;
                            case SDLK_KP_2:
                                result->wParam = 0x62;
                                break;
                            case SDLK_KP_3:
                                result->wParam = 0x63;
                                break;
                            case SDLK_KP_4:
                                result->wParam = 0x64;
                                break;
                            case SDLK_KP_5:
                                result->wParam = 0x65;
                                break;
                            case SDLK_KP_6:
                                result->wParam = 0x66;
                                break;
                            case SDLK_KP_7:
                                result->wParam = 0x67;
                                break;
                            case SDLK_KP_8:
                                result->wParam = 0x68;
                                break;
                            case SDLK_KP_9:
                                result->wParam = 0x69;
                                break;
                            case SDLK_KP_MULTIPLY:
                                result->wParam = 0x6A;
                                break;
                            case SDLK_KP_PLUS:
                                result->wParam = 0x6B;
                                break;
                            case SDLK_KP_MINUS:
                                result->wParam = 0x6D;
                                break;
                            case SDLK_KP_PERIOD:
                                result->wParam = 0x6E;
                                break;
                            case SDLK_KP_DIVIDE:
                                result->wParam = 0x6F;
                                break;
                            case SDLK_EQUALS:
                                result->wParam = 0xBB;
                                break;
                            case SDLK_MINUS:
                                result->wParam = 0xBD;
                                break;
                            case SDLK_PERIOD:
                                result->wParam = 0xBE;
                                break;
                            case SDLK_GRAVE:
                                result->wParam = 0xC0;
                                break;
                            case SDLK_APOSTROPHE:
                                result->wParam = 0xDE;
                                break;
                            case SDLK_KP_ENTER:
                                sym = SDLK_RETURN;
                            [[fallthrough]];
                            default:
                                if (!(sym & 0x40000000))
                                {
                                    isWMChar = sym >= SDLK_BACKSPACE && sym < SDLK_SPACE;
                                    result->wParam = DWORD(sym);
                                }
                        }

                        if (result->lParam == 1 && scancode < 256)
                            result->lParam |= s_scancodeTable[scancode] << 16;
                        s_lastLParam = result->lParam;

                        SDL_Event event2;
                        event2.type = g_wmCharEvent;
                        if (event.type == SDL_EVENT_KEY_UP)
                            result->message = WM_KEYUP;
                        else if (event.type == SDL_EVENT_KEY_DOWN)
                        {
                            result->message = WM_KEYDOWN;
                            if (isWMChar)
                            {
                                event2.user.data1 = reinterpret_cast<void*>(static_cast<intptr_t>(result->wParam));
                                event2.user.data2 = reinterpret_cast<void*>(static_cast<intptr_t>(result->lParam));
                                SDL_PushEvent(&event2);
                            }
                            /* A printable key's character, as TranslateMessage
                             * gives it on Windows: the game takes letters,
                             * digits and the like only as WM_CHAR (its WM_KEYDOWN
                             * handler, sub_4cd020, queues just the arrows and the
                             * function keys), so without it the Controllers
                             * screen never saw a letter pressed and a control
                             * could only be bound to an arrow.  While typed text
                             * is on (a name being entered) SDL's own
                             * SDL_EVENT_TEXT_INPUT brings the character instead. */
                            else if (sym >= 0x20 && sym < 0x7f
                                     && !SDL_TextInputActive(SDL_GetWindowFromID(event.key.windowID)))
                            {
                                x86::reg32 character = x86::reg32(sym);
                                if (character >= 'a' && character <= 'z' && (event.key.mod & SDL_KMOD_SHIFT))
                                    character -= 0x20;
                                event2.user.data1 = reinterpret_cast<void*>(static_cast<intptr_t>(character));
                                event2.user.data2 = reinterpret_cast<void*>(static_cast<intptr_t>(result->lParam));
                                SDL_PushEvent(&event2);
                            }
                        }

                        if (sym >= SDLK_A && sym <= SDLK_Z)
                            result->wParam = sym & ~0x20;

                        /* result->wParam is the finished Win32 virtual-key code at
                         * this point (all the special-casing above is exactly what
                         * turns an SDL keycode into one) -- record it so
                         * GetAsyncKeyState/GetKeyState can answer for it below. */
                        if (result->wParam < 256)
                            s_keyDown[result->wParam] = (event.type == SDL_EVENT_KEY_DOWN);
                    }
                    return 1;
                /* No gamepad case here, and none is wanted: sdl-backend/gamepad.cpp
                 * polls the pads, pushes their buttons as the key events above
                 * and hands their sticks and triggers to the game's controls as
                 * a joystick's axes.  Joystick and gamepad events could not be
                 * used anyway -- a Gamepad, made when the game's controls open
                 * the pads, calls SDL_SetJoystickEventsEnabled(false), which
                 * starves SDL3's joystick-to-gamepad event watcher before a single
                 * frame is drawn. */
                case SDL_EVENT_TEXT_INPUT:
                    {
                        result->message = WM_CHAR;
                        result->wParam = event.text.text[0];
                        result->lParam = s_lastLParam;
                    }
                    return 1;
                default:
#ifdef NFS_TRACE_MSG
                    /* SDL woke the pump for an event that never becomes a
                     * Win32 message.  Surfaces as the ignored= count on the
                     * next delivered message. */
                    ++s_ignoredEvents;
#endif
                    break;
                }
            }
        }
    }
}

x86::reg32 Window::postMessage(x86::reg32 hWnd, x86::reg32 message, x86::reg32 wParam, x86::reg32 lParam)
{
    NFS_MSG_TRACE("postMessage   -> msg=0x%04x wParam=0x%08x lParam=0x%08x hWnd=%u",
                  unsigned(message), unsigned(wParam), unsigned(lParam), unsigned(hWnd));
    SDL_Event event;
    if (message >= WM_USER && message < WM_USER_END)
    {
        event.type = g_userEvent;
    }
    else
    {
        event.type = g_userEvent1;
    }
    event.user.code = int(message);
    event.user.data1 = reinterpret_cast<void*>(static_cast<intptr_t>(wParam));
    event.user.data2 = reinterpret_cast<void*>(static_cast<intptr_t>(lParam));
    event.user.windowID = hWnd;
    SDL_PushEvent(&event);
    return 1;
}

x86::reg32 Window::getMessageHandler()
{
    return s_class->m_wndProc;
}

}
