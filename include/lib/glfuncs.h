#ifndef LIB_GLFUNCS_H_
#define LIB_GLFUNCS_H_

/* Everything past GL 1.1 has to be fetched through SDL_GL_GetProcAddress on the
 * desktop.  Both renderer.cpp and gliderenderer.cpp need the same entry points,
 * so they live here instead of being duplicated as file statics.
 *
 * On GLES the whole indirection disappears: GLES 3.0 declares and exports these
 * directly, so the declarations are compiled out and calls bind to the real
 * functions from libGLESv3. */

#include <lib/glcompat.h>

namespace win32
{

#if NFS_GL_NEEDS_LOADER

extern PFNGLBLENDFUNCSEPARATEPROC       glBlendFuncSeparate;
extern PFNGLBLENDCOLORPROC              glBlendColor;
extern PFNGLATTACHSHADERPROC            glAttachShader;
extern PFNGLCOMPILESHADERPROC           glCompileShader;
extern PFNGLCREATEPROGRAMPROC           glCreateProgram;
extern PFNGLDELETEPROGRAMPROC           glDeleteProgram;
extern PFNGLCREATESHADERPROC            glCreateShader;
extern PFNGLDELETESHADERPROC            glDeleteShader;
extern PFNGLGETSHADERIVPROC             glGetShaderiv;
extern PFNGLGETPROGRAMIVPROC            glGetProgramiv;
extern PFNGLGETPROGRAMINFOLOGPROC       glGetProgramInfoLog;
extern PFNGLGETSHADERINFOLOGPROC        glGetShaderInfoLog;
extern PFNGLLINKPROGRAMPROC             glLinkProgram;
extern PFNGLSHADERSOURCEPROC            glShaderSource;
extern PFNGLUSEPROGRAMPROC              glUseProgram;
extern PFNGLGETATTRIBLOCATIONPROC       glGetAttribLocation;
extern PFNGLBINDATTRIBLOCATIONPROC      glBindAttribLocation;
extern PFNGLVERTEXATTRIBPOINTERPROC     glVertexAttribPointer;
extern PFNGLGENVERTEXARRAYSPROC         glGenVertexArrays;
extern PFNGLDELETEVERTEXARRAYSPROC      glDeleteVertexArrays;
extern PFNGLBINDVERTEXARRAYPROC         glBindVertexArray;
extern PFNGLBUFFERDATAPROC              glBufferData;
extern PFNGLGENBUFFERSPROC              glGenBuffers;
extern PFNGLDELETEBUFFERSPROC           glDeleteBuffers;
extern PFNGLBINDBUFFERPROC              glBindBuffer;
extern PFNGLENABLEVERTEXATTRIBARRAYPROC glEnableVertexAttribArray;
extern PFNGLGETUNIFORMLOCATIONPROC      glGetUniformLocation;
extern PFNGLUNIFORMMATRIX4FVPROC        glUniformMatrix4fv;
extern PFNGLUNIFORM1IPROC               glUniform1i;
extern PFNGLUNIFORM2FPROC               glUniform2f;
extern PFNGLUNIFORM3FPROC               glUniform3f;
extern PFNGLUNIFORM4FPROC               glUniform4f;
extern PFNGLUNIFORM3IPROC               glUniform3i;
extern PFNGLUNIFORM1FPROC               glUniform1f;
extern PFNGLUNIFORM1FVPROC              glUniform1fv;
extern PFNGLUNIFORM4FVPROC              glUniform4fv;
typedef void (APIENTRYP NfsCullFaceProc)(GLenum mode);
typedef void (APIENTRYP NfsFrontFaceProc)(GLenum mode);
typedef void (APIENTRYP NfsScissorProc)(GLint x, GLint y, GLsizei width, GLsizei height);
extern NfsCullFaceProc                  glCullFace;
extern NfsFrontFaceProc                 glFrontFace;
extern NfsScissorProc                   glScissor;
extern PFNGLACTIVETEXTUREPROC           glActiveTexture;
extern PFNGLTEXSTORAGE2DPROC            glTexStorage2D;
extern PFNGLGENFRAMEBUFFERSPROC         glGenFramebuffers;
extern PFNGLDELETEFRAMEBUFFERSPROC      glDeleteFramebuffers;
extern PFNGLBINDFRAMEBUFFERPROC         glBindFramebuffer;
extern PFNGLFRAMEBUFFERTEXTURE2DPROC    glFramebufferTexture2D;
extern PFNGLFRAMEBUFFERRENDERBUFFERPROC glFramebufferRenderbuffer;
extern PFNGLGETFRAMEBUFFERATTACHMENTPARAMETERIVPROC glGetFramebufferAttachmentParameteriv;
extern PFNGLBLITFRAMEBUFFERPROC         glBlitFramebuffer;
extern PFNGLGENRENDERBUFFERSPROC        glGenRenderbuffers;
extern PFNGLDELETERENDERBUFFERSPROC     glDeleteRenderbuffers;
extern PFNGLBINDRENDERBUFFERPROC        glBindRenderbuffer;
extern PFNGLRENDERBUFFERSTORAGEPROC     glRenderbufferStorage;
extern PFNGLRENDERBUFFERSTORAGEMULTISAMPLEPROC glRenderbufferStorageMultisample;
extern PFNGLCHECKFRAMEBUFFERSTATUSPROC  glCheckFramebufferStatus;
extern PFNGLFENCESYNCPROC              glFenceSync;
extern PFNGLCLIENTWAITSYNCPROC         glClientWaitSync;
extern PFNGLDELETESYNCPROC             glDeleteSync;
extern PFNGLDRAWBUFFERSPROC             glDrawBuffers;
extern PFNGLGENSAMPLERSPROC             glGenSamplers;
extern PFNGLDELETESAMPLERSPROC          glDeleteSamplers;
extern PFNGLBINDSAMPLERPROC             glBindSampler;
extern PFNGLSAMPLERPARAMETERIPROC       glSamplerParameteri;
extern PFNGLSAMPLERPARAMETERFPROC       glSamplerParameterf;
extern PFNGLGENERATEMIPMAPPROC          glGenerateMipmap;
extern PFNGLDRAWELEMENTSINSTANCEDPROC   glDrawElementsInstanced;
extern PFNGLVERTEXATTRIBDIVISORPROC     glVertexAttribDivisor;

#endif /* NFS_GL_NEEDS_LOADER */

/* Idempotent; must be called with a current GL context.  No-op on GLES. */
void loadGlFunctions();

/* Pictures packed as BC7 (GL_ARB_texture_compression_bptc): how a level is given to the card, or nullptr where it does
 * not know them (every GLES, old cards).  Set by loadGlFunctions, before any model is read (src/lib/thrashmodels.cpp). */
constexpr unsigned kPackedFormat = 0x8E8C;   // GL_COMPRESSED_RGBA_BPTC_UNORM
using PackedLevel = void (APIENTRY*)(unsigned target, int level, int x, int y, int width, int height, unsigned format, int size, const void* data);
extern PackedLevel s_packedLevel;

}

#endif /* !LIB_GLFUNCS_H_ */
