#ifndef NFS3HP_NATIVE_FEEDBACK_H_
#define NFS3HP_NATIVE_FEEDBACK_H_

#include <nfs_debug_tools.h>
#include <cpu.h>
#include <lib/winapp.h>

/* Port, for working on it: notes typed over a race (native_feedback.cpp).
 * Built only with NFS_FEEDBACK 1 (nfs_debug_tools.h) -- a Debug build, or cmake
 * -DNFS_DEBUG_TOOLS=ON; any other build has these empty stand-ins. */
namespace nfs3hp
{

#if NFS_FEEDBACK

/* Once, at startup: the keyboard watched for the key.  `mayOpen` says whether
 * the player is driving a race that one player may stop. */
void feedbackInstall(win32::WinApplication* app, bool (*mayOpen)(win32::WinApplication* app));

/* After a frame's swap, on the game's thread: a note asked for is taken here,
 * and the call returns once it is closed. */
void feedbackSwap(win32::WinApplication* app, x86::CPU& cpu);

/* Whether a note is being typed: the game's time is the note's to start again. */
bool feedbackOpen();

#else

inline void feedbackInstall(win32::WinApplication*, bool (*)(win32::WinApplication*)) {}
inline void feedbackSwap(win32::WinApplication*, x86::CPU&) {}
inline bool feedbackOpen() { return false; }

#endif

}  // namespace nfs3hp

#endif
