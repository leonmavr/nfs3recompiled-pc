#include <lib/thrashrenderer.h>
#include <lib/renderer.h>
#include <SDL3/SDL.h>
#include <lib/glcompat.h>
#include <lib/glfuncs.h>
#include <lib/glthread.h>
#include <lib/frametrace.h>
#include <lib/gputimer.h>
#include <lib/file.h>
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <unordered_map>
#include <unordered_set>
#include <string>
#include <utility>
#include <vector>
#include "../../third_party/smaa/AreaTex.h"
#include "../../third_party/smaa/SearchTex.h"
#include "../../third_party/smaa/smaa_glsl.h"

namespace win32
{

static const char g_preamble[] = NFS_GLSL_PREAMBLE;

// EXT_texture_filter_anisotropic's, core in OpenGL 4.6.
static const GLenum kTextureMaxAnisotropy = 0x84FE;
static const GLenum kMaxTextureMaxAnisotropy = 0x84FF;

/* GlideRenderer's vertex shader without the atlas: the fog factor from the
 * draw's table at the corner's w, worked out here (see gliderenderer.cpp). */
/* A valley's mist (setMists): what the ray from the eye goes through of an ellipse of ground, the air over it thinning by
 * e every so many metres up.  Its edge needs no softening: a ray that only grazes it goes through next to none. */
#define NFS_MIST_GLSL \
"const float FAR_FOG = 0.52;" \
"uniform int u_mistCount;" \
"uniform vec4 u_mists[8];" \
"uniform vec4 u_mistTurns[4];" \
"float mistAt(vec3 eye, vec3 to)" \
"{" \
"    float deep = 0.0;" \
"    vec3 way = to - eye;" \
"    for (int i = 0; i < u_mistCount; ++i) {" \
"        vec4 a = u_mists[2 * i], b = u_mists[2 * i + 1];" \
"        vec2 c = u_mistTurns[i].xy;" \
"        vec2 o = eye.xz - a.xy;" \
"        vec2 p = vec2(dot(o, c), dot(o, vec2(-c.y, c.x))) / a.zw, d = vec2(dot(way.xz, c), dot(way.xz, vec2(-c.y, c.x))) / a.zw;" \
"        float A = dot(d, d), B = dot(p, d), D = B * B - A * (dot(p, p) - 1.0);" \
"        if (D <= 0.0 || A < 1e-9) continue;" \
"        float r = sqrt(D), t0 = clamp((-B - r) / A, 0.0, 1.0), t1 = clamp((-B + r) / A, 0.0, 1.0);" \
"        if (t1 <= t0) continue;" \
"        float h0 = max(eye.y + way.y * t0 - b.y, 0.0) / b.w, h1 = max(eye.y + way.y * t1 - b.y, 0.0) / b.w;" \
"        float dh = h1 - h0;" \
"        float air = abs(dh) < 1e-2 ? exp(-0.5 * (h0 + h1)) : (exp(-h0) - exp(-h1)) / dh;" \
"        deep += b.z * length(way) * (t1 - t0) * air;" \
"    }" \
"    return 1.0 - exp(-min(deep, 0.8));" \
"}"

static const char g_vertexShader[] = ""
"in vec3 g_position;"
"in vec4 g_color;"
"in vec3 g_texCoord;"
"in vec4 g_combine;"
"in vec4 g_carPos;"
"out vec3 v_texCoord;"
"out vec4 v_color;"
"out float v_fog;"
"flat out vec4 v_combine;"
"out float v_facing;"
"out vec4 v_carPos;"
"uniform mat4 u_transform;"
"uniform float u_fogW[64];"
"uniform float u_fogTable[64];"
"float fogFactor(float oow)"
"{"
"    if (oow <= 0.0) return 0.0;"
"    float w = 1.0 / oow;"
"    if (w <= u_fogW[0]) return u_fogTable[0];"
"    if (w >= u_fogW[63]) return u_fogTable[63];"
"    int octave = 4 * (int(floatBitsToUint(w) >> 23u) - 127);"
"    int lo = octave + int(w >= u_fogW[octave + 1]) + int(w >= u_fogW[octave + 2])"
"           + int(w >= u_fogW[octave + 3]);"
"    float span = u_fogW[lo + 1] - u_fogW[lo];"
"    float t = span > 0.0 ? (w - u_fogW[lo]) / span : 0.0;"
"    return u_fogTable[lo] + (u_fogTable[lo + 1] - u_fogTable[lo]) * t;"
"}"
"void main()"
"{"
"    v_texCoord = g_texCoord;"
"    v_combine = g_combine;"
"    v_facing = g_combine.p;"
"    v_color = g_color;"
"    v_carPos = g_carPos * vec4(1.25, 1.25, 1.25, 1.0) * g_texCoord.p;"
"    v_fog = g_combine.q > 0.5 ? fogFactor(g_texCoord.p) : 0.0;"
"    gl_Position = u_transform * vec4(g_position, 1.0);"
"}";

/* The texture through the GPU's own sampler: bilinear, the nearest mipmap
 * level, wrapped or clamped -- what the game asks the Voodoo2 for, in one
 * fetch.  A Glide coordinate spans 256 over the whole texture, whatever its
 * size.
 *
 * With a chroma key the texels of the key colour have to be dropped before
 * filtering, as the Voodoo2 did, or a halo of half-keyed colour rings every
 * cut-out edge; for those draws the four texels are fetched and weighed here,
 * as GlideRenderer does for everything. */
static const char g_fragmentShader[] =
"in vec3 v_texCoord;"
"in vec4 v_color;"
"flat in vec4 v_combine;"
"in float v_facing;"
"in float v_fog;"
"in vec4 v_carPos;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_texture;"
"uniform vec3 u_fogColor;"
"uniform float u_alphaRef;"
"uniform float u_depthCut;"
"uniform bool u_chromaKey;"
"uniform ivec3 u_chromaKeyBytes;"
"uniform int u_format;"
"uniform float u_gamma;"
"uniform vec2 u_wrap;"
"uniform float u_levels;"
"uniform float u_detail;"
"uniform float u_detailScale;"
"uniform sampler2D u_detailTexture;"
"uniform float u_wet;"
"uniform sampler2D u_reflection;"
"uniform vec2 u_screen;"
"uniform float u_surface;"
"uniform bool u_sharpen;"
"uniform bool u_flat;"        /* a menu's flat picture, larger than it is (markFlat) */
"uniform float u_carShine;"
"uniform int u_paint;"        /* NFS_PAINT: 0 the game's gloss, 1 chrome, 2 matte, 3 iridescent, 4 candy, 5 pearl */
"uniform int u_paintPass;"    /* 1 a car's body, 2 its reflection, 0 anything else */
"uniform int u_vinyl;"        /* NFS_VINYLS: 0 none, 1 twin, 2 offset, 3 side, 4 single, 5 combo, 6 diagonal, 7 chevron */
"uniform int u_vinylSymmetry;" /* 1 symmetric (mirrored across x=0), 0 asymmetric */
"uniform vec3 u_vinylColor;"
"uniform sampler2D u_paintMask;"
"uniform sampler2D u_vinylAtlas;"
"uniform int u_vinylLayerCount;"
"uniform sampler2D u_vinylData;" /* 256x5 RGBA32F: row0=pos+scale, 1=norm+ang, 2=uvRect, 3=col+tint, 4=aspect+strip+sym+flip */
"uniform float u_nightLift;"   /* the mirror's world at night: the composite's lift (u_nightLift there) */
"uniform float u_haze;"
"uniform float u_headlight;"
"uniform float u_retro;"      /* a road sign (recogniseSign): how much it shines back under the headlights, 0 none */
"uniform float u_glass;"      /* a window's glass (the texture pack's glass.txt): how much it shines, 0 none */
"uniform float u_water;"      /* open water (water.txt and kWaterPictures): how much of it is the port's, 0 the game's picture */
"uniform int u_waterKind;"    /* water::Kind */
"uniform int u_waterFloor;"   /* what a stream runs over: 0 stones, 1 desert sand, 2 nothing drawn, what is there shows through */
"uniform vec3 u_waterEye;"    /* where the eye is in the world, and its axes in the view */
"uniform vec3 u_waterAxes[3];"
NFS_MIST_GLSL
"uniform int u_wakeCount;"    /* cars through a stream (native_ground.cpp): how many stretches, and the ground they lie in */
"uniform vec4 u_wakeBox;"
"uniform vec4 u_wakes[16];"   /* a stretch: x, z of its ends; seconds since the car was at each, its strength */
"uniform sampler2D u_waterBed;"    /* a stream's stones, and the light on them in its alpha (thrashwater.cpp) */
"uniform sampler2D u_waterFlow;"   /* threads, foam, a slow mottle */
"uniform float u_waterTime;"
"uniform vec4 u_waterSun;"    /* the way to the sun in the view, and its glint's strength */
"uniform bool u_mirrored;"    /* u_reflection holds the last frame */
"uniform vec3 u_headOrigin;"
"uniform vec3 u_headDir;"
"uniform vec3 u_headUp;"
"uniform vec2 u_projScale;"
"uniform vec2 u_projCentre;"
"uniform vec3 u_level;"       /* the world's up in the view (setLevel) */
"uniform vec2 u_heightFog;"   /* how much (0 for none), metres the fog thins by e over */
"uniform sampler2D u_sky;"
"uniform bool u_leafMaskOn;"
"uniform sampler2D u_leafMask;"
"uniform float u_fogTable[64];"
/* Exact closed-form inverse of fogW[i] = 2^(3 + (i>>2)) / (8 - (i&3)): zero
 * dynamic u_fogW array lookups per fragment. */
"float pixelFog(float oow)"
"{"
"    if (oow <= 0.0) return 0.0;"
"    float w = 1.0 / oow;"
"    if (w <= 1.0) return u_fogTable[0];"
"    if (w >= 52428.8) return u_fogTable[63];"
"    uint bits = floatBitsToUint(w);"
"    int octave = 4 * (int(bits >> 23u) - 127);"
"    float m = uintBitsToFloat((bits & 0x007fffffu) | 0x3f800000u);"
"    int sub = clamp(int(8.0 - 8.0 / m), 0, 3);"
"    int lo = clamp(octave + sub, 0, 62);"
"    float wLo = 8.0 / float(8 - sub);"
"    float wHi = 8.0 / float(7 - sub);"
"    float t = clamp((m - wLo) / (wHi - wLo), 0.0, 1.0);"
"    return u_fogTable[lo] + (u_fogTable[lo + 1] - u_fogTable[lo]) * t;"
"}"
/* Whether a texel is the key colour, compared as GlideRenderer compares it:
 * against the bytes its own conversion to RGBA8 gave the texel -- 565 widened
 * by a shift, 1555 scaled, 4444 and 8888 exact -- so a key matches the texels
 * it matched before the textures stayed in their own formats. */
"bool keyed(vec4 t)"
"{"
"    ivec3 bytes;"
"    if (u_format == 1)"
"        bytes = ivec3(int(round(t.r * 31.0)) << 3, int(round(t.g * 63.0)) << 2, int(round(t.b * 31.0)) << 3);"
"    else if (u_format == 2)"
"        bytes = ivec3(round(t.rgb * 31.0)) * 255 / 31;"
"    else"
"        bytes = ivec3(round(t.rgb * 255.0));"
"    if (all(equal(bytes, u_chromaKeyBytes)))"
"        return true;"
/* A 565 texel's byte is either the 5- or 6-bit value shifted up (0 to 248) or
 * that value scaled to 0 to 255: the game's own keys are given in one of the
 * two, its pictures being 565 as often as not (the weather's drops are, their
 * blank green 0x07e0 around them), so both are compared. */
"    return u_format == 1 && all(equal(ivec3(round(t.rgb * 255.0)), u_chromaKeyBytes));"
"}"
/* How much of a quad is inside its circle: 1 well inside, 0 at its rim and
 * beyond.  A cloud's or a flake's ragged edge is scaled by its noise, which
 * leaves it out of reach of the edge itself -- and the straight side of the quad
 * showed, a turned square of dimmed picture over the view. */
"float inside(vec2 uv)"
"{"
"    return 1.0 - smoothstep(0.75, 1.0, length(uv));"
"}"
"vec4 texel(vec2 at, float size, int level)"
"{"
"    vec2 t = mix(clamp(at, 0.0, size - 1.0), mod(at, size), u_wrap);"
"    return texelFetch(u_texture, ivec2(t), level);"
"}"
/* A texture seen larger than it is (initGl, NFS_TEXTURE_SHARP): Catmull-Rom
 * over the sixteen texels around the point, in five bilinear reads (below), instead
 * of the GPU's bilinear over four -- the track's 64 x 64 pictures spread over
 * a wall or a hillside keep their edges instead of melting into a cross-hatched
 * blur -- in the world only (what is fogged): the menus' lettering, cut out
 * of its own small pictures, came out ringed and smeared.  Where a texel is a
 * pixel or smaller the GPU's own filtering (the
 * levels, trilinear, anisotropic) is the better one and is what is used; the
 * two are blended across the step, so no line shows where one gives way. */
/* Five of the nine (2026-11-18): the four corner reads carry the products of
 * the curve's two small end weights, a few hundredths, and are left out, the
 * rest renormalised -- no difference to be seen -- and the GPU's own filtered
 * read is made only where it is blended in, not under every magnified pixel
 * (with 16x anisotropic filtering, the dearest read of them all). */
"vec4 sharpTexture(vec2 uv, vec2 gx, vec2 gy)"
"{"
"    vec2 size = vec2(textureSize(u_texture, 0));"
"    float rho = max(length(gx * size), length(gy * size));"
"    if (rho >= 1.0) return textureGrad(u_texture, uv, gx, gy);"
"    vec2 p = uv * size;"
"    vec2 t1 = floor(p - 0.5) + 0.5;"
"    vec2 f = p - t1;"
"    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));"
"    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);"
"    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));"
"    vec2 w3 = f * f * (-0.5 + 0.5 * f);"
"    vec2 w12 = w1 + w2;"
"    vec2 a = (t1 - 1.0) / size, b = (t1 + w2 / w12) / size, c = (t1 + 2.0) / size;"
"    float wn = w12.x * w0.y, ww = w0.x * w12.y, wm = w12.x * w12.y, we = w3.x * w12.y, ws = w12.x * w3.y;"
"    vec4 sum = textureLod(u_texture, vec2(b.x, a.y), 0.0) * wn"
"             + textureLod(u_texture, vec2(a.x, b.y), 0.0) * ww"
"             + textureLod(u_texture, vec2(b.x, b.y), 0.0) * wm"
"             + textureLod(u_texture, vec2(c.x, b.y), 0.0) * we"
"             + textureLod(u_texture, vec2(b.x, c.y), 0.0) * ws;"
"    vec4 sharp = clamp(sum / (wn + ww + wm + we + ws), 0.0, 1.0);"
"    float blend = smoothstep(1.0, 0.6, rho);"
"    if (blend >= 1.0) return sharp;"
"    return mix(textureGrad(u_texture, uv, gx, gy), sharp, blend);"
"}"
"float vinylBand(float coord, float center, float halfWidth)"
"{"
"    float aa = max(fwidth(coord) * 0.75, 0.002);"
"    return 1.0 - smoothstep(halfWidth - aa, halfWidth + aa, abs(coord - center));"
"}"
"float evalVinyl(int pattern, vec3 p, vec3 cn, int sym)"
"{"
"    float topWrap = smoothstep(0.75, 0.45, abs(cn.x)) * smoothstep(-0.62, -0.48, p.y);"
"    float sideWrap = smoothstep(0.35, 0.65, abs(cn.x));"
"    float sideOne = smoothstep(0.35, 0.65, -cn.x) * step(p.x, 0.05);"
"    if (pattern == 1) {"
"        float x = sym != 0 ? abs(p.x) : p.x;"
"        float c = sym != 0 ? 0.165 : -0.165;"
"        float pin = sym != 0 ? 0.31 : -0.31;"
"        float s = max(vinylBand(x, c, 0.105), vinylBand(x, pin, 0.015));"
"        return s * topWrap;"
"    }"
"    if (pattern == 2) {"
"        float x = sym != 0 ? abs(p.x) : p.x;"
"        float c = sym != 0 ? 0.24 : -0.24;"
"        float pin = sym != 0 ? 0.075 : -0.075;"
"        float s = max(vinylBand(x, c, 0.115), vinylBand(x, pin, 0.028));"
"        return s * topWrap;"
"    }"
"    if (pattern == 3) {"
"        float az = abs(p.z);"
"        float zaa = max(fwidth(az) * 0.75, 0.004);"
"        float zcap = 1.0 - smoothstep(0.88 - zaa, 0.88 + zaa, az);"
"        float s = max(vinylBand(p.y, -0.22, 0.095), max(vinylBand(p.y, -0.075, 0.020), vinylBand(p.y, -0.365, 0.020)));"
"        return s * zcap * (sym != 0 ? sideWrap : sideOne);"
"    }"
"    if (pattern == 4) {"
"        float s = max(vinylBand(p.x, 0.0, 0.18), vinylBand(abs(p.x), 0.235, 0.020));"
"        return s * topWrap;"
"    }"
"    if (pattern == 5) {"
"        float top = vinylBand(abs(p.x), 0.165, 0.100) * topWrap;"
"        float az = abs(p.z);"
"        float zaa = max(fwidth(az) * 0.75, 0.004);"
"        float zcap = 1.0 - smoothstep(0.88 - zaa, 0.88 + zaa, az);"
"        float side = max(vinylBand(p.y, -0.22, 0.095), max(vinylBand(p.y, -0.075, 0.020), vinylBand(p.y, -0.365, 0.020))) * zcap * (sym != 0 ? sideWrap : sideOne);"
"        return max(top, side);"
"    }"
"    if (pattern == 6) {"
"        float coord = p.z * 0.85 + p.y * 0.52;"
"        float s = max(vinylBand(coord, -0.30, 0.065), max(vinylBand(coord, -0.06, 0.050), vinylBand(coord, 0.16, 0.038)));"
"        float ycap = smoothstep(-0.54, -0.49, p.y) * (1.0 - smoothstep(0.42, 0.47, p.y));"
"        return s * ycap * (sym != 0 ? sideWrap : sideOne);"
"    }"
"    if (pattern == 7) {"
"        float coord = p.z - (sym != 0 ? abs(p.x) : p.x) * 1.15;"
"        float zaa = max(fwidth(p.z) * 0.75, 0.004);"
"        float zgate = smoothstep(-0.35 - zaa, -0.35 + zaa, p.z);"
"        float chev = max(vinylBand(coord, 0.28, 0.095), vinylBand(coord, 0.05, 0.055)) * zgate;"
"        float center = vinylBand(p.x, 0.0, 0.028);"
"        return max(chev, center) * topWrap;"
"    }"
"    return 0.0;"
"}"
"vec4 evalProjectedCopy(vec3 p, vec3 cn, vec3 anchor, vec3 anorm, float scale, float angle,"
"                       vec4 uvRect, vec3 tint, float tintable, float isStrip, float aspect, float flipBits)"
"{"
"    vec3 aa = abs(anorm);"
"    float face = 0.0;"
"    vec2 uv01 = vec2(-1.0);"
"    float endFade = 1.0;"
"    float cs = cos(angle), sn = sin(angle);"
"    if (aa.x >= 0.55) {"
"        float sgn = anorm.x >= 0.0 ? 1.0 : -1.0;"
"        face = smoothstep(0.32, 0.62, abs(cn.x)) * smoothstep(-0.08, 0.08, p.x * sgn);"
"        if (isStrip > 0.5) {"
"            float u = (1.0 - p.z) * 0.5;"
"            if (sgn < 0.0) u = 1.0 - u;"
"            float halfH = max(scale * 0.36, 0.035);"
"            float v = 0.5 - (p.y - anchor.y) * 0.62 / (2.0 * halfH);"
"            endFade = 1.0 - smoothstep(0.92, 0.99, abs(p.z));"
"            uv01 = vec2(u, v);"
"        } else {"
"            float sideSign = sgn > 0.0 ? 1.0 : -1.0;"
"            vec2 d = vec2((p.z - anchor.z) * 2.2 * sideSign, (p.y - anchor.y) * 0.62);"
"            float rAng = angle * (sgn > 0.0 ? 1.0 : -1.0);"
"            float rc = cos(rAng), rs = sin(rAng);"
"            vec2 rot = vec2(d.x * rc - d.y * rs, d.x * rs + d.y * rc);"
"            float span = max(scale * 0.68, 0.06);"
"            float halfW = span * (aspect >= 1.0 ? 1.0 : max(aspect, 0.25));"
"            float halfH = span * (aspect >= 1.0 ? 1.0 / max(aspect, 0.25) : 1.0);"
"            uv01 = vec2(0.5 + rot.x / (2.0 * halfW), 0.5 - rot.y / (2.0 * halfH));"
"        }"
"    } else if (aa.z >= 0.72) {"
"        float sgn = anorm.z >= 0.0 ? 1.0 : -1.0;"
"        face = smoothstep(0.42, 0.72, abs(cn.z)) * smoothstep(-0.08, 0.08, p.z * sgn);"
"        if (isStrip > 0.5) {"
"            float u = 0.5 + p.x * 0.5;"
"            float halfH = max(scale * 0.36, 0.035);"
"            float v = 0.5 - (p.y - anchor.y) * 0.62 / (2.0 * halfH);"
"            endFade = 1.0 - smoothstep(0.92, 0.99, abs(p.x));"
"            uv01 = vec2(u, v);"
"        } else {"
"            float frontSign = sgn >= 0.0 ? 1.0 : -1.0;"
"            vec2 d = vec2((p.x - anchor.x) * frontSign, (p.y - anchor.y) * 0.62);"
"            vec2 rot = vec2(d.x * cs - d.y * sn, d.x * sn + d.y * cs);"
"            float span = max(scale * 0.62, 0.06);"
"            float halfW = span * (aspect >= 1.0 ? 1.0 : max(aspect, 0.25));"
"            float halfH = span * (aspect >= 1.0 ? 1.0 / max(aspect, 0.25) : 1.0);"
"            uv01 = vec2(0.5 + rot.x / (2.0 * halfW), 0.5 - rot.y / (2.0 * halfH));"
"        }"
"    } else {"
"        face = smoothstep(0.76, 0.42, abs(cn.x)) * smoothstep(-0.62, -0.46, p.y) * smoothstep(0.28, 0.56, abs(cn.y));"
"        if (isStrip > 0.5) {"
"            float u = (1.0 - p.z) * 0.5;"
"            float halfW = max(scale * 0.45, 0.035);"
"            float v = 0.5 + (p.x - anchor.x) / (2.0 * halfW);"
"            endFade = 1.0 - smoothstep(0.94, 0.995, abs(p.z));"
"            uv01 = vec2(u, v);"
"        } else {"
"            vec2 d = vec2(p.x - anchor.x, (p.z - anchor.z) * 2.2);"
"            vec2 rot = vec2(d.x * cs - d.y * sn, d.x * sn + d.y * cs);"
"            float span = max(scale * 0.70, 0.06);"
"            float halfW = span * (aspect >= 1.0 ? 1.0 : max(aspect, 0.25));"
"            float halfH = span * (aspect >= 1.0 ? 1.0 / max(aspect, 0.25) : 1.0);"
"            uv01 = vec2(0.5 + rot.x / (2.0 * halfW), 0.5 + rot.y / (2.0 * halfH));"
"        }"
"    }"
"    if (face <= 0.001 || endFade <= 0.001) return vec4(0.0);"
"    if (uv01.x < 0.0 || uv01.x > 1.0 || uv01.y < 0.0 || uv01.y > 1.0) return vec4(0.0);"
"    float edgeMask = 1.0;"
"    vec2 aaUv = max(fwidth(uv01), vec2(0.002));"
"    edgeMask *= smoothstep(0.0, aaUv.x, uv01.x) * smoothstep(0.0, aaUv.x, 1.0 - uv01.x);"
"    edgeMask *= smoothstep(0.0, aaUv.y, uv01.y) * smoothstep(0.0, aaUv.y, 1.0 - uv01.y);"
"    vec2 suv = uv01;"
"    if (mod(floor(flipBits + 0.5), 2.0) > 0.5) suv.x = 1.0 - suv.x;"
"    if (flipBits >= 1.5) suv.y = 1.0 - suv.y;"
"    vec2 auv = mix(uvRect.xy, uvRect.zw, clamp(suv, vec2(0.002), vec2(0.998)));"
"    vec4 tex = texture(u_vinylAtlas, auv);"
"    vec3 rgb = tintable > 0.5 ? tint : tex.rgb;"
"    float a = tex.a * face * endFade * edgeMask;"
"    return vec4(rgb, a);"
"}"
/* Falling water: a waterfall's quad, and the steep places of a stream.  It is found by where it is
 * in the world (`at`, metres), not by the picture's corners, so that a fall made of any number of
 * quads is one sheet: threads drawn on the two upright planes and weighed by the way the wall
 * faces (`side`).  They wander, thin out and close up; where they are thin the rock behind shows, wet and
 * darker (the result's alpha).  `down`, 0 at the lip and 1 at the foot, frays the lip; `foot`, how
 * far it still has to fall in metres, turns the last of it to foam that heaves.  Its light is the
 * quad's own (v_color). */
"vec4 fallingOn(vec2 at, float t)"      /* across, how far fallen: the threads (r, g), how much water is there (b), foam (a) */
"{"
"    float bend = texture(u_waterFlow, at / vec2(11.0, 17.0) + vec2(0.0, -t * 0.012)).b - 0.5;"
"    float across = at.x + bend * 1.1;"
"    vec4 threads = texture(u_waterFlow, vec2(across / 13.0, (at.y - t) / 15.0));"
"    float fine = texture(u_waterFlow, vec2(across / 5.3 + 0.37, (at.y - t * 1.4) / 10.0)).r;"
"    float body = texture(u_waterFlow, vec2(across / 19.0 + 0.13, (at.y - t * 0.55) / 60.0)).b;"
"    float clumps = texture(u_waterFlow, vec2(across / 3.7, (at.y - t * 1.15) / 9.0)).g;"
"    return vec4(threads.r, fine, body, clumps);"
"}"
"vec4 fallingWater(vec3 at, vec2 side, float down, float foot, vec3 light)"
"{"
"    float t = u_waterTime * 5.5;"        /* metres a second */
"    float faces = smoothstep(0.30, 0.70, side.x / max(side.x + side.y, 1e-4));"
"    vec4 seen = mix(fallingOn(vec2(at.x, -at.y), t), fallingOn(vec2(at.z + 5.0, -at.y), t), faces);"
"    float threads = seen.r * 0.45 + seen.g * 0.30 + seen.a * 0.25;"
"    float lip = 1.0 - smoothstep(0.0, 0.22, down);"
"    float thick = smoothstep(0.30, 0.72, seen.b * 0.62 + threads * 0.50 + lip * 0.06);"
"    float white = smoothstep(0.34, 0.74, threads) * mix(0.55, 1.0, thick);"
"    vec3 water = mix(vec3(0.16, 0.24, 0.26), vec3(0.52, 0.66, 0.70), thick);"
"    water = mix(water, vec3(0.90, 0.95, 0.97), white);"
"    float a = clamp(0.30 + 0.45 * thick + 0.45 * white, 0.0, 0.96);"
"    vec2 spray = vec2(mix(at.x, at.z, faces), foot);"
"    float churn = 0.5 * texture(u_waterFlow, spray * vec2(0.16, 0.22) - vec2(0.0, u_waterTime * 0.55)).g"
"                + 0.5 * texture(u_waterFlow, spray * vec2(0.27, 0.31) + vec2(0.41, u_waterTime * 0.38)).g;"
"    float foam = smoothstep(0.0, 1.6, churn * 4.2 - 0.6 - foot);"
"    water = mix(water, vec3(0.88, 0.93, 0.95) * (0.74 + 0.40 * churn), foam);"
"    a = max(a, foam * 0.94);"
"    return vec4(water * mix(vec3(dot(light, vec3(0.299, 0.587, 0.114)) * 1.10), light, 0.35), a);"
"}"
"void main()"
"{"
"    vec2 uv = (v_texCoord.st / v_texCoord.p) / 256.0;"
"    vec2 gx = dFdx(uv), gy = dFdy(uv);"
"    vec4 textureColor;"
"    if (u_chromaKey) {"
"        float size = float(textureSize(u_texture, 0).x);"
"        vec2 texelPos = uv * size;"
"        float rho = max(length(dFdx(texelPos)), length(dFdy(texelPos)));"
"        float lod = clamp(floor(log2(max(rho, 1e-6)) + 0.5), 0.0, max(u_levels - 1.0, 0.0));"
"        float scale = exp2(lod);"
"        float tile = max(size / scale, 1.0);"
"        vec2 pos = texelPos / scale;"
"        pos = mix(pos, mod(pos, tile), u_wrap);"
"        pos = mix(clamp(pos, 0.5, max(tile - 0.5, 0.5)), pos, u_wrap);"
"        vec2 base = floor(pos - 0.5);"
"        vec2 w = pos - 0.5 - base;"
"        int level = int(lod);"
"        vec4 t00 = texel(base, tile, level);"
"        vec4 t10 = texel(base + vec2(1.0, 0.0), tile, level);"
"        vec4 t01 = texel(base + vec2(0.0, 1.0), tile, level);"
"        vec4 t11 = texel(base + vec2(1.0, 1.0), tile, level);"
"        vec4 keep = vec4(keyed(t00) ? 0.0 : 1.0, keyed(t10) ? 0.0 : 1.0,"
"                         keyed(t01) ? 0.0 : 1.0, keyed(t11) ? 0.0 : 1.0);"
"        vec4 wgt = vec4((1.0 - w.x) * (1.0 - w.y), w.x * (1.0 - w.y),"
"                        (1.0 - w.x) * w.y,         w.x * w.y) * keep;"
"        float wsum = wgt.x + wgt.y + wgt.z + wgt.w;"
"        if (wsum <= 0.0) discard;"
"        textureColor = (t00 * wgt.x + t10 * wgt.y + t01 * wgt.z + t11 * wgt.w) / wsum;"
"    } else if (u_sharpen && v_combine.q > 0.5) {"
"        textureColor = sharpTexture(uv, gx, gy);"
"    } else if (u_flat && max(length(gx), length(gy)) * float(textureSize(u_texture, 0).x) < 1.0) {"
/* A menu's picture or letter larger than it is: bilinear, each texel weighing
 * by its alpha -- what is cut out is black, and a dark line ran along each cut
 * -- and none from outside the piece drawn (its corners in v_carPos): the
 * letters' neighbours in their sheet showed as slivers beside them. */
"        float size = float(textureSize(u_texture, 0).x);"
"        vec4 box = floor(v_carPos / (1.25 * v_texCoord.p) * vec4(1.0, 1.0, 1.0, 1.25) * size + 0.5);"
"        vec2 p = clamp(uv * size - 0.5, box.xy, max(box.zw - 1.0, box.xy));"
"        vec2 base = floor(p), w = p - base;"
"        vec2 next = min(base + 1.0, max(box.zw - 1.0, box.xy));"
"        vec4 t00 = texelFetch(u_texture, ivec2(base), 0), t10 = texelFetch(u_texture, ivec2(next.x, base.y), 0);"
"        vec4 t01 = texelFetch(u_texture, ivec2(base.x, next.y), 0), t11 = texelFetch(u_texture, ivec2(next), 0);"
"        vec4 wgt = vec4((1.0 - w.x) * (1.0 - w.y), w.x * (1.0 - w.y), (1.0 - w.x) * w.y, w.x * w.y)"
"                   * vec4(t00.a, t10.a, t01.a, t11.a);"
"        float a = wgt.x + wgt.y + wgt.z + wgt.w;"
"        textureColor = vec4((t00.rgb * wgt.x + t10.rgb * wgt.y + t01.rgb * wgt.z + t11.rgb * wgt.w) / max(a, 1e-4), a);"
"    } else {"
"        textureColor = texture(u_texture, uv);"
"    }"
"    vec4 color = vec4(mix(v_color.rgb, v_color.rgb * textureColor.rgb, v_combine.s),"
"                      mix(v_color.a, v_color.a * textureColor.a, v_combine.t));"
"    if (color.a <= u_alphaRef) discard;"
/* What is blended in and writes its depth too -- the game's flakes and spray
 * sprites -- writes it only where it shows: the all but clear rest of its
 * square left the square's depth over what lies behind, and the port's
 * particles (drawParticles), hidden behind it, left a hole of its shape. */
"    if (color.a < u_depthCut && !(u_water > 0.0 && u_waterKind >= 2 && u_waterKind != 5)) discard;"
/* The lines under the leaves (NFS_LANES_UNDER_LEAVES): discard fragments behind
 * the 5 cm lifted leaf depth stored in m_leafMask (encoded 1..65535 in RG8; 0
 * means no leaf).  The shared depth buffer keeps the true road depth. */
"    if (u_leafMaskOn) {"
"        vec2 rg = floor(texelFetch(u_leafMask, ivec2(gl_FragCoord.xy), 0).rg * 255.0 + 0.5);"
"        float q = rg.x * 256.0 + rg.y;"
"        if (q > 0.5 && gl_FragCoord.z > (q - 1.0) / 65534.0) discard;"
"    }"
/* The player's headlights on what stands beside and across the road (initGl,
 * NFS_HEADLIGHT_OBJECTS): the walls, fences, trees, signs and buildings, which
 * the game's own patch of light on the road never reached.  The pixel's
 * place in the view comes back from the screen and its own 1/w through the
 * projection (u_projScale, u_projCentre: what sub_4bf4c0 uses), its facing
 * from how that place changes across the screen; the lamps' place and aim are
 * the game's (native_render.cpp, noteHeadlight).  A cone, bright on its axis
 * and soft to its edge, falling off with distance, brighter on what faces the
 * lamps -- and the surface's own texture colour lit by it, added. */
"    if (u_headlight > 0.0 && v_combine.s > 0.5 && v_combine.q > 0.5) {"
"        float z = 1.0 / max(v_texCoord.p, 1e-6);"
"        vec3 P = vec3((gl_FragCoord.xy - u_projCentre) * z / u_projScale, z);"
"        vec3 L = u_headOrigin - P;"
"        float dist = length(L);"
"        vec3 toLight = L / max(dist, 1e-3);"
/* Wide and soft (2026-11-17): a narrow cone bright on its axis showed as a
 * brighter beam of its own inside the game's patch on the road. */
"        const float kConeOuter = 0.45, kConeInner = 0.95, kLevelShare = 0.08;"
"        float cone = smoothstep(kConeOuter, kConeInner, dot(-toLight, u_headDir));"
"        cone *= cone;"
"        float reach = 1.0 / (1.0 + dist * dist / 400.0) * (1.0 - smoothstep(45.0, 70.0, dist));"
"        vec3 n = cross(dFdx(P), dFdy(P));"
"        vec3 nn = dot(n, n) > 0.0 ? normalize(n) : -toLight;"
"        float facing = abs(dot(nn, toLight));"
/* What lies level -- the road, which has the game's own patch of light, and
 * the ground -- gets a quarter of it; what stands up gets all of it. */
"        float level = smoothstep(0.6, 0.9, abs(dot(nn, u_headUp)));"
"        float lit = u_headlight * cone * reach * (0.3 + 0.7 * facing) * mix(1.0, kLevelShare, level);"
"        color.rgb += textureColor.rgb * vec3(1.0, 0.96, 0.86) * lit;"
/* A road sign (u_retro, NFS_SIGN_REFLECT): its sheeting sends the lamps'
 * light straight back the way it came, to the driver just behind them -- so
 * it shines many times brighter than paint would, much farther off (kRetroNear
 * metres to half of it, gone from kRetroFrom to kRetroTo), and nearly however
 * it is turned to the lamps.  Its own colour lit: the yellow blazes, the black
 * of its symbol stays black. */
"        if (u_retro > 0.0) {"
"            const float kRetroNear = 60.0, kRetroFrom = 110.0, kRetroTo = 150.0, kRetroFacing = 0.4;"
"            float distant = 1.0 / (1.0 + dist * dist / (kRetroNear * kRetroNear)) * (1.0 - smoothstep(kRetroFrom, kRetroTo, dist));"
"            float back = u_headlight * u_retro * cone * distant * mix(kRetroFacing, 1.0, facing);"
"            color.rgb += textureColor.rgb * vec3(1.0, 0.97, 0.9) * back;"
"        }"
"    }"
/* A window's glass (u_glass, NFS_GLASS; the texture pack lists its pictures in
 * glass.txt): it shines by the angle it is seen at, as glass does -- little
 * seen square on, most at a grazing angle (Schlick's curve), the sky's colour
 * at the horizon (the fog's) taking the place of what is behind it.  Its
 * facing comes as the headlights' does: the pixel's place in the view from the
 * screen and its 1/w (u_projScale, u_projCentre), the surface's normal from
 * how that place changes across the screen.  Only the panes shine: the
 * texels bluer than they are red and not pale, not the frames between. */
"    if (u_glass > 0.0 && v_combine.q > 0.5) {"
"        float z = 1.0 / max(v_texCoord.p, 1e-6);"
"        vec3 P = vec3((gl_FragCoord.xy - u_projCentre) * z / u_projScale, z);"
"        vec3 n = cross(dFdx(P), dFdy(P));"
"        if (dot(n, n) > 0.0) {"
"            float facing = abs(dot(normalize(n), normalize(P)));"
"            float edge = 1.0 - facing;"
"            float fresnel = 0.05 + 0.95 * edge * edge * edge * edge * edge;"
"            float l = dot(textureColor.rgb, vec3(0.299, 0.587, 0.114));"
"            float pane = smoothstep(0.02, 0.10, textureColor.b - textureColor.r) * (1.0 - smoothstep(0.55, 0.8, l));"
"            vec3 sky = min(u_fogColor * 1.15, vec3(1.0));"
"            color.rgb = mix(color.rgb, sky, clamp(u_glass * pane * (0.12 + 0.88 * fresnel), 0.0, 0.85));"
"        }"
"    }"
/* Open water (NFS_WATER; TECHNICAL.md, "Water").  The game's is a picture of
 * waves, four of them flipped through.  This is the same quad with three things
 * a real surface has, none of them needing another pass:
 *
 * - waves: a height made of sines, each a whole number of times across the
 *   picture so that one quad's water goes on into the next one's, moving at its
 *   own pace, bent by the grain's noise.  Only its slope is used.  A wave
 *   smaller than a pixel is let go, or the far shore would sparkle.
 * - what it reflects: the last frame (u_reflection), read where the ray
 *   reflected off the wave meets three distances -- near bank, far bank, the
 *   hills -- and averaged, which draws the tall smear that ripples make of a
 *   shore; the haze's colour where that is outside the picture.
 * - Fresnel: at a grazing angle nearly all reflection, looking down into it
 *   its own dark colour (the picture's average).
 *
 * And the sun's glitter on the waves that face it.
 *
 * What is under the surface goes by the kind of water (u_waterKind,
 * water::Kind).  A lake (1) is as above.  A stream (2) is clear and shallow:
 * the look goes on under the surface, bent, down to a bed of stones the quad
 * does not have -- found in the picture's own coordinates, so the quads' beds
 * join -- lit through the ripples, the water taking the red first and the
 * more the deeper; where it is steep it falls (fallingWater).  A waterfall (3,
 * and 4 a tall one of several quads, whose foot is at a known height) falls.
 * A wall going down into the sea (5) is seen through it: tinted, gone where
 * the surface mirrors, a line of foam where it goes in. */
"    if (u_water > 0.0 && v_combine.q > 0.5) {"
"        const float TAU = 6.2831853;"
"        const vec4 kWave0 = vec4(3.0, 1.0, 0.055, 0.9), kWave1 = vec4(-2.0, 3.0, 0.050, 1.1);"   /* across, along the picture; height, m; pace */
"        const vec4 kWave2 = vec4(5.0, -4.0, 0.026, 1.6), kWave3 = vec4(7.0, 6.0, 0.017, 2.1);"
"        const vec4 kWave4 = vec4(-11.0, 8.0, 0.0095, 2.9), kWave5 = vec4(15.0, -13.0, 0.0055, 3.7);"
"        const float kSteep = 0.55, kDeepest = 0.96, kBank = 14.0, kFarBank = 55.0, kHills = 260.0;"
"        float z = 1.0 / max(v_texCoord.p, 1e-6);"
"        vec3 P = vec3((gl_FragCoord.xy - u_projCentre) * z / u_projScale, z);"
"        vec3 px = dFdx(P), py = dFdy(P);"
"        vec3 n = cross(px, py);"
"        float det = gx.x * gy.y - gx.y * gy.x;"
"        vec3 up = u_level;"
"        float upright = dot(n, n) > 0.0 && abs(det) > 1e-14 ? abs(dot(normalize(n), up)) : -1.0;"
"        vec4 falling = vec4(0.0);"
"        vec3 inWorld = u_waterEye + vec3(dot(P, u_waterAxes[0]), dot(P, u_waterAxes[1]), dot(P, u_waterAxes[2]));"
"        float falls = 0.0;"
"        if (u_waterKind >= 2 && upright >= 0.0 && (u_waterKind != 2 || upright < 0.985)) {"
"            vec3 du = (px * gy.y - py * gx.y) / det, dv = (py * gx.x - px * gy.x) / det;"   /* metres a picture */
"            float drop = abs(dot(normalize(du), up)) > abs(dot(normalize(dv), up)) ? 1.0 : 0.0;"
"            vec3 fall = mix(dv, du, drop);"
"            float down = mix(uv.y, uv.x, drop), across = mix(uv.x, uv.y, drop);"
"            if (dot(fall, up) > 0.0) { down = 1.0 - down; fall = -fall; }"
"            float metres = length(fall);"
"            if (u_waterKind == 5) {"
"                float depth = clamp(down, 0.0, 1.0) * metres;"
"                float lap = texture(u_waterFlow, vec2(across + u_waterTime * 0.02, u_waterTime * 0.05)).g;"
"                float seenThrough = 1.0 - clamp(-dot(normalize(P), up), 0.0, 1.0);"
"                seenThrough = 1.0 - (0.03 + 0.80 * pow(seenThrough, 5.0));"
"                vec3 wall = vec3(0.55, 0.80, 0.82) * (0.86 + 0.28 * lap);"
"                float left = max(textureColor.r, textureColor.b);"      /* the picture is how much of it is still seen */
"                color.rgb = mix(vec3(0.05, 0.30, 0.38), wall, left) * v_color.rgb;"
"                color.a = min(left * 1.6, 1.0) * 0.62 * seenThrough;"
"                float line = 1.0 - smoothstep(0.02, 0.10 + 0.32 * lap, depth);"
"                color = mix(color, vec4(vec3(0.80, 0.88, 0.90) * v_color.rgb, 0.85), line * 0.75);"
"            } else {"
/* A tall fall's feet, in the world's heights: Redrock Ridge's two (32_5ed4e215 and its fellows). */
"                const float kUpperFoot = 20.0, kLowerFoot = 6.5, kLip = 78.0;"
"                float foot = max(1.0 - down, 0.0) * metres;"
"                if (u_waterKind == 4) {"
"                    float high = inWorld.y;"
"                    foot = high - (high > kUpperFoot ? kUpperFoot : kLowerFoot);"
"                    metres = kLip - kUpperFoot;"                       /* one sheet over all its quads */
"                    down = (kLip - high) / metres;"
"                } else if (u_waterKind == 2)"
"                    foot = 1.6 + 1.2 * texture(u_waterFlow, uv * vec2(1.0, 2.0)).b;"   /* rapids foam all the way */
"                falling = fallingWater(inWorld, abs(vec2(dot(n, u_waterAxes[0]), dot(n, u_waterAxes[2]))), down, foot, v_color.rgb);"
/* One picture is a whole fall from side to side: its sides fray. */
/* The game's falls hang before the open sky, and a stream's rapids have no bed: a wet wall is drawn behind (Redrock Ridge's of its rock). */
"                if (u_waterKind != 6) {"
"                    float grain = texture(u_waterFlow, vec2(inWorld.x + inWorld.z, inWorld.y * 1.7) / 6.0).b;"
"                    vec3 wall = (u_waterKind == 4 ? vec3(0.36, 0.25, 0.15) : vec3(0.28, 0.34, 0.36)) * (0.75 + 0.5 * grain) * v_color.rgb;"
"                    falling = vec4(mix(wall, falling.rgb, falling.a), 1.0);"
"                }"
"                if (u_waterKind == 6) {"
"                    float in1 = min(across, 1.0 - across) * length(mix(du, dv, drop));"
"                    float ragged = texture(u_waterFlow, vec2(inWorld.y + u_waterTime * 4.0, 0.0) / vec2(13.0, 1.0) + step(0.5, across) * 0.37).b;"
"                    falling.a *= smoothstep(0.0, 1.0, in1 / 0.9 - ragged * 1.3);"
"                }"
"                falls = u_waterKind == 2 ? 1.0 - smoothstep(0.90, 0.985, upright) : 1.0;"
"            }"
"        }"
"        if (u_waterKind <= 2 && upright > (u_waterKind == 2 ? 0.80 : 0.93)) {"
"            vec3 along = (px * gy.y - py * gx.y) / det, across = (py * gx.x - px * gy.x) / det;"   /* metres a picture */
"            vec2 bend = texture(u_detailTexture, uv * 1.0 + u_waterTime * vec2(0.011, 0.007)).rr - 0.5;"
"            float fine = length(max(abs(gx), abs(gy)));"
"            vec2 slope = vec2(0.0);"
"            vec4 waves[6] = vec4[6](kWave0, kWave1, kWave2, kWave3, kWave4, kWave5);"
"            for (int i = 0; i < 6; ++i) {"
"                vec4 w = waves[i];"
"                float seen = 1.0 - smoothstep(0.12, 0.45, fine * length(w.xy));"
"                slope += w.xy * TAU * w.z * seen * cos(TAU * (dot(w.xy, uv) + bend.x * 0.35) + u_waterTime * w.w);"
"            }"
/* A car's way through it: along each line of tyres the water is cut open, two curled edges running
 * apart from it, and ripples go out to both sides, wider and fainter with the seconds since. */
"            vec2 swell = vec2(0.0);"
"            float froth = 0.0, cut = 0.0, crest = 0.0, calm = 0.0;"
"            if (u_wakeCount > 0 && all(greaterThan(inWorld.xz, u_wakeBox.xy)) && all(lessThan(inWorld.xz, u_wakeBox.zw))) {"
"                for (int i = 0; i < u_wakeCount; ++i) {"
"                    vec4 way = u_wakes[2 * i], when = u_wakes[2 * i + 1];"
"                    vec2 ab = way.zw - way.xy, from = inWorld.xz - way.xy;"
"                    float long2 = max(dot(ab, ab), 1e-4), h = dot(from, ab) / long2;"
"                    float over = max(-h, h - 1.0) * sqrt(long2);"      /* metres past its ends */
"                    if (over > 1.0) continue;"
"                    float past = mix(when.x, when.y, clamp(h, 0.0, 1.0));"
"                    vec2 aside = vec2(-ab.y, ab.x) / sqrt(long2);"
"                    float lateral = dot(from, aside), off = abs(lateral + (texture(u_waterFlow, inWorld.xz / 7.0).b - 0.5) * 0.5 * min(past, 1.0)) - 0.78;"
"                    float strength = when.z * (1.0 - smoothstep(0.0, 1.0, over));"
"                    float run = abs(off) - 0.45 - 1.9 * past, wide = 0.45 + 0.75 * past;"
"                    float fade = strength * exp(-past * 0.7);"
"                    float ring = fade * exp(-run * run / (wide * wide));"
"                    float turn = TAU * run / (0.42 + 0.20 * past);"
"                    swell += aside * (sign(lateral) * sign(off) * ring * cos(turn));"
"                    calm = max(calm, ring);"      /* where the ripples run the bed is lost to sight */
"                    crest += ring * smoothstep(0.35, 1.0, sin(turn));"
"                    float curl = (abs(off) - 0.16 - 1.15 * past) / (0.09 + 0.30 * past);"
"                    froth = max(froth, strength * (off > 0.0 ? 1.0 : 0.55) * exp(-past * 1.5) * exp(-curl * curl));"
"                    cut = max(cut, strength * exp(-past * 1.8) * (1.0 - smoothstep(0.08, 0.20 + 0.7 * past, abs(off))));"
"                }"
"            }"
"            vec3 lean = along * (slope.x / dot(along, along)) + across * (slope.y / dot(across, across));"
"            vec3 wave = normalize(up - lean * (u_waterKind == 2 ? kSteep * 0.5 : kSteep) - (u_waterAxes[0] * swell.x + u_waterAxes[2] * swell.y) * 0.6);"   /* a stream's quads are smaller: its waves would be steeper */
"            vec3 look = normalize(P);"
"            float facing = clamp(-dot(look, wave), 0.0, 1.0);"
"            float edge = 1.0 - facing;"
"            float fresnel = min(0.03 + 0.97 * edge * edge * edge * edge * edge, kDeepest);"
"            vec3 ray = reflect(look, wave);"
"            ray = normalize(ray + up * max(0.02 - dot(ray, up), 0.0));"
"            vec3 haze = min(u_fogColor * 1.08, vec3(1.0));"
"            vec3 mirror = vec3(0.0);"
"            vec3 reach = vec3(kBank, kFarBank, kHills);"
"            for (int i = 0; i < 3; ++i) {"
"                vec3 Q = P + ray * reach[i];"
"                vec3 seen = haze;"
"                if (u_mirrored && Q.z > 0.5) {"
"                    vec2 at = (Q.xy / Q.z * u_projScale + u_projCentre) / u_screen;"
"                    vec2 in2 = smoothstep(vec2(0.0), vec2(0.06), at) * smoothstep(vec2(0.0), vec2(0.06), 1.0 - at);"
"                    vec3 last = textureLod(u_reflection, clamp(at, 0.0, 1.0), 0.0).rgb;"
"                    if (u_gamma != 1.0) last = pow(max(last, vec3(0.0)), vec3(max(u_gamma, 0.001)));"
"                    seen = mix(haze, last, in2.x * in2.y);"
"                }"
"                mirror += seen;"
"            }"
"            mirror /= 3.0;"
"            vec3 deep = textureLod(u_texture, uv, 12.0).rgb;"
"            deep *= mix(1.0, 0.45, smoothstep(0.30, 0.65, dot(deep, vec3(0.299, 0.587, 0.114)))) * v_color.rgb;"   /* a picture pale with foam */
"            vec3 body = deep * (0.80 + 0.5 * bend.y);"
"            float seeThrough = 0.0;"
"            if (u_waterKind == 2) {"
"                const float kShallows = 0.35, kPools = 1.25;"                 /* metres deep */
"                const vec3 kTaken = vec3(0.34, 0.13, 0.12);"                 /* by a metre of water: red goes first */
"                const vec3 kOwn = vec3(0.13, 0.22, 0.20);"
"                float deepness = mix(kShallows, kPools, smoothstep(0.25, 0.75, texture(u_waterFlow, uv * 0.5).b));"
"                vec3 bent = refract(look, wave, 0.75);"
"                float steepness = max(-dot(bent, up), 0.3);"
"                vec3 to = bent * (deepness / steepness);"
"                vec2 onBed = uv + vec2(dot(to, along) / dot(along, along), dot(to, across) / dot(across, across));"
"                vec2 tiles = vec2(dot(along, along) > 81.0 ? 2.0 : 1.0, dot(across, across) > 81.0 ? 2.0 : 1.0);"
"                if (u_waterFloor == 1)"      /* by its place in the world: the quads' pictures do not join at half their size */
"                    deepness = 0.55 + 1.1 * mix(kShallows, kPools, smoothstep(0.25, 0.75, texture(u_waterFlow, inWorld.xz / 64.0).b));"
"                else if (u_waterFloor == 2) deepness = kShallows;"
"                vec3 stones = textureGrad(u_waterBed, onBed * tiles, gx * tiles, gy * tiles).rgb;"
"                vec2 bedAt = onBed * tiles;"
"                if (u_waterFloor == 1) bedAt = inWorld.xz / 9.0 + (onBed - uv);"
"                if (u_waterFloor == 1)"      /* Raceway #4's red sand, in soft patches */
"                    stones = vec3(0.60, 0.39, 0.27) * (0.72 + 0.22 * texture(u_waterFlow, inWorld.xz / 37.0 + (onBed - uv)).b + 0.20 * texture(u_waterFlow, inWorld.zx / 11.3 + (onBed - uv)).b"
"                             + 0.20 * texture(u_detailTexture, inWorld.xz / 5.0 + (onBed - uv)).r);"
"                float net = min(textureGrad(u_waterBed, bedAt + u_waterTime * vec2(0.031, 0.022), gx * tiles, gy * tiles).a,"
"                                textureGrad(u_waterBed, bedAt * vec2(1.0, -1.0) + u_waterTime * vec2(-0.027, 0.035) + 0.31, gx * tiles, gy * tiles).a);"
"                stones *= 1.15 + net * (u_waterSun.w > 0.0 ? 1.2 : 0.3) * (1.0 - 0.4 * deepness);"
"                vec3 left = exp(-kTaken * deepness * (1.0 + 1.0 / steepness));"
"                body = (stones * left + kOwn * (1.0 - left)) * v_color.rgb;"
"                body *= 1.0 - 0.45 * cut;"
"                body = mix(body, kOwn * 1.2 * v_color.rgb, clamp(calm * 0.8, 0.0, 0.6));"
"                fresnel *= 0.85 * (1.0 - 0.7 * cut);"
"                if (u_waterFloor == 2) {"      /* the road itself under it: wet, so darker, and the light's net on it */
"                    const float kWet = 0.30;"
"                    body = (kOwn * 0.55 + vec3(0.30, 0.34, 0.32) * net * (u_waterSun.w > 0.0 ? 0.9 : 0.2)) * v_color.rgb;"
"                    seeThrough = (1.0 - fresnel) * (1.0 - kWet - 0.12 * net) * (1.0 - 0.6 * calm);"
"                }"
"            }"
"            vec3 water = mix(body, mirror * vec3(0.90, 0.95, 0.98), fresnel);"
"            float glint = pow(max(dot(ray, u_waterSun.xyz), 0.0), 220.0) * u_waterSun.w;"
"            water += vec3(1.0, 0.95, 0.85) * glint;"
"            water = mix(water, vec3(0.80, 0.88, 0.90) * v_color.rgb, clamp(crest * 2.6, 0.0, 1.0) * 0.52);"
"            if (froth > 0.01) {"
"                float bubbles = 0.5 * texture(u_waterFlow, inWorld.xz / 3.1).g + 0.5 * texture(u_waterFlow, inWorld.xz / 1.3 + 0.3).g;"
"                water = mix(water, vec3(0.90, 0.95, 0.97) * v_color.rgb, 0.72 * smoothstep(0.02, 0.55, froth) * smoothstep(0.50 - 0.42 * froth, 0.90 - 0.42 * froth, bubbles + 0.12));"
"            }"
"            if (seeThrough > 0.0) {"
"                vec3 over = body * max(1.0 - fresnel - seeThrough, 0.0) + mirror * vec3(0.90, 0.95, 0.98) * fresnel;"
"                float foam = clamp(max(crest * 1.3, froth) + glint, 0.0, 1.0);"
"                float solid = max(mix(1.0 - seeThrough, 1.0, foam), 0.01);"
"                water = mix(over / max(1.0 - seeThrough, 0.01), water, foam);"
"                color.a = mix(color.a, solid * v_color.a, min(u_water, 1.0));"
"            }"
"            color.rgb = mix(color.rgb, water, min(u_water, 1.0));"
"        }"
"        if (falls > 0.0) {"
"            color.rgb = mix(color.rgb, falling.rgb, falls * min(u_water, 1.0));"
"            if (u_waterKind == 6) {"      /* rock stands behind it; the others have a wall drawn, above */
"                color.a = mix(color.a, falling.a * v_color.a, min(u_water, 1.0));"
"                if (color.a < 0.02) discard;"
"            }"
"        }"
"    }"
/* The rest of the world's grain (initGl, NFS_OBJECT_DETAIL): the same noise,
 * fainter and twice to a texture, on the walls, the buildings, the grass and
 * the rocks -- the opaque texels only, so smoke and glass stay as they are. */
"    if (u_surface > 0.0 && v_combine.s > 0.5 && v_combine.q > 0.5 && textureColor.a > 0.99) {"
"        float fine = textureGrad(u_detailTexture, uv * 2.0 + vec2(0.21, 0.53), gx * 2.0, gy * 2.0).r;"
"        color.rgb *= 1.0 + u_surface * (fine - 0.5) * 2.0;"
"    }"
/* The ground's grain (initGl): a fine noise over the texture, in its own
 * coordinates so it lies on the surface, lighter and darker by u_detail.  Far
 * off its mipmaps average to grey and it is gone of itself. */
"    if (u_detail > 0.0 && v_combine.s > 0.5 && v_combine.q > 0.5) {"
"        float grain = texture(u_detailTexture, uv * u_detailScale).r;"
"        color.rgb *= 1.0 + u_detail * (grain - 0.5) * 2.0;"
/* A wet road (setWetRoad): darker, puddled, and reflecting.  1/w is linear
 * down the screen over a level surface and reaches 0 at the horizon, so the
 * horizon's y is here's less 1/w over its rate down the screen.  Seen in the
 * road, what stands far beyond appears mirrored about the horizon, and what
 * stands close by just above the point; so the last frame (u_reflection) is
 * read at five points from here up to the mirror image and blended -- the
 * streaks a wet road draws under lights.  Strongest at a grazing angle (near
 * the horizon), faint looking down; only on surfaces that lie level (1/w
 * changing down the screen, not across), and not from the HUD's top band. */
"        if (u_wet > 0.0) {"
"            float puddle = smoothstep(0.42, 0.62, texture(u_detailTexture, uv * 1.3 + vec2(0.37, 0.71)).r);"
"            float wet = u_wet * (0.55 + 0.45 * puddle);"
"            color.rgb *= 1.0 - 0.32 * wet;"
"            float rate = dFdy(v_texCoord.p);"
"            float across = abs(dFdx(v_texCoord.p));"
"            if (rate > 0.0 && across < 0.6 * rate) {"
"                float y = gl_FragCoord.y;"
"                float horizon = y - v_texCoord.p / rate;"
"                float below = (y - horizon) / u_screen.y;"
"                if (horizon > 0.0 && below > 0.0) {"
"                    float mirror = 2.0 * horizon - y;"
"                    float ripple = (grain - 0.5) * 0.012 * u_screen.x;"
"                    vec3 sum = vec3(0.0);"
"                    vec3 brightest = vec3(0.0);"
"                    for (int i = 1; i <= 5; ++i) {"
"                        float ry = mix(y, mirror, float(i) / 5.0);"
"                        float fade = smoothstep(0.10 * u_screen.y, 0.17 * u_screen.y, ry);"
"                        vec3 c = texture(u_reflection, vec2((gl_FragCoord.x + ripple * float(i) * 0.4) / u_screen.x, ry / u_screen.y)).rgb * fade;"
"                        sum += c;"
"                        brightest = max(brightest, c);"
"                    }"
"                    vec3 seen = sum / 5.0 + max(brightest - 0.6, 0.0) * 1.5;"
"                    float fresnel = 0.08 + 0.55 * (1.0 - smoothstep(0.0, 0.3, below));"
/* Not over what is laid on the road half seen -- the tyre marks: lit by the
 * reflection as brightly as the road around them, they were gone in the rain
 * (2026-11-17).  The road under them reflects, through them. */
"                    color.rgb += seen * fresnel * wet * (0.35 + 0.65 * puddle) * step(0.98, color.a);"
"                }"
"            }"
"        }"
"    }"
/* A car's paint (initGl, NFS_CAR_SHINE): its reflection, the pass the game
 * adds over the body from a sphere map, shaped by how squarely the body faces
 * the view there (v_facing, per vertex from the reflection's own normals,
 * 1 edge-on to 255 face-on): faint where the paint faces the eye, strong
 * towards the edges as a lacquer reflects (Schlick's curve), and its bright
 * parts brought up and its dim ones down, so the highlights are sharp spots
 * and streaks instead of a wash over the whole car.  Facing interpolates
 * smoothly across each triangle, so the shine follows the body's curves
 * rather than its facets. */
"    if (u_carShine > 0.0 && v_facing > 0.5 && (u_paint == 0 || u_paintPass != 2)) {"
"        float facing = clamp((v_facing - 1.0) / 254.0, 0.0, 1.0);"
"        float edge = 1.0 - facing;"
"        float fresnel = 0.3 + 2.2 * edge * edge * edge;"
"        vec3 r = color.rgb;"
"        vec3 shaped = (r * 0.45 + r * r * 1.9) * fresnel;"
"        color.rgb = mix(r, shaped, u_carShine);"
"    }"
/* The cars' paint (NFS_PAINT), for every car: what the body puts down
 * (u_paintPass 1, its texture lit) and what the reflection pass does over it
 * (2, the sphere map, by how squarely the body faces the view there).  The
 * reflection pass never sees the paint under it, so chrome changes how it is
 * blended (drawPending): the body times a factor, 0 to 2, instead of light
 * added -- the mirror the body becomes, dark where the sphere map is and bright
 * where it is, and the tyres, the glass and the grille, dark in the body's
 * texture, dark still.  The factor goes out as rgb + 1 - a (the blend
 * GL_DST_COLOR, GL_ONE_MINUS_SRC_ALPHA), after the fog and the gamma below,
 * eased towards 1 as the fog takes the car (u_chrome).  Matte keeps its colour
 * a shade flatter and loses the lacquer: only a faint, broad sheen towards the
 * edges.  Iridescent adds a thin film's colour that turns with the angle --
 * from one hue face-on round the spectrum to the edges -- over the gloss, so a
 * dark car shows it as well as a light one.  Candy is chrome's blend over a
 * deeper, richer body: the highlights times the paint, so they burn in its
 * own colour rather than white.  Pearl is milky: the body a little paler and
 * softer, and chrome's blend over it, a factor tinting it by which way the
 * body there turns from the view: mint where it turns to the left of the
 * screen, pink where it turns to the right -- the sphere map's u, its normal's
 * x in the view (envMapLoop), says which -- most towards the edges, where the
 * body turns from the eye, and softly over the flats; with a soft gloss on it.  Added, the pale tints only
 * whitened a light car (2026-11-26); a factor recolours it. */
"    if ((u_vinylLayerCount > 0 || u_vinyl > 0) && u_paintPass == 1 && v_combine.s > 0.5) {"
"        vec4 carP = v_carPos / max(v_texCoord.p, 1e-6);"
"        if (carP.w > 0.5) {"
"            vec2 maskSample = texture(u_paintMask, uv).rg;"
"            float paintMask = smoothstep(0.42, 0.62, maskSample.r);"
"            if (paintMask > 0.001) {"
"                vec3 phys = carP.xyz * vec3(1.0, 0.62, 2.2);"
"                vec3 n = cross(dFdx(phys), dFdy(phys));"
"                vec3 cn = dot(n, n) > 1e-12 ? normalize(n) : vec3(0.0, 1.0, 0.0);"
"                float panelShade = mix(1.0, maskSample.g * 1.25, 0.65);"
"                if (u_vinylLayerCount > 0) {"
"                    for (int li = 0; li < u_vinylLayerCount; ++li) {"
"                        if (li >= 256) break;"
"                        vec4 a = texelFetch(u_vinylData, ivec2(li, 0), 0);"
"                        vec4 b = texelFetch(u_vinylData, ivec2(li, 1), 0);"
"                        vec4 c = texelFetch(u_vinylData, ivec2(li, 2), 0);"
"                        vec4 d = texelFetch(u_vinylData, ivec2(li, 3), 0);"
"                        vec4 e = texelFetch(u_vinylData, ivec2(li, 4), 0);"
"                        vec4 s1 = evalProjectedCopy(carP.xyz, cn, a.xyz, b.xyz, a.w, b.w, c, d.rgb, d.w, e.y, e.x, e.w);"
"                        if (s1.a > 0.002)"
"                            color.rgb = mix(color.rgb, s1.rgb * panelShade * v_color.rgb, s1.a * paintMask);"
"                        if (e.z > 0.5 && (abs(a.x) >= 0.025 || abs(b.x) >= 0.55)) {"
"                            vec3 ma = vec3(-a.x, a.y, a.z);"
"                            vec3 mb = vec3(-b.x, b.y, b.z);"
"                            vec4 s2 = evalProjectedCopy(carP.xyz, cn, ma, mb, a.w, -b.w, c, d.rgb, d.w, e.y, e.x, e.w);"
"                            if (s2.a > 0.002)"
"                                color.rgb = mix(color.rgb, s2.rgb * panelShade * v_color.rgb, s2.a * paintMask);"
"                        }"
"                    }"
"                } else {"
"                    float stripe = evalVinyl(u_vinyl, carP.xyz, cn, u_vinylSymmetry);"
"                    if (stripe > 0.001) {"
"                        vec3 vinylLit = u_vinylColor * panelShade * v_color.rgb;"
"                        color.rgb = mix(color.rgb, vinylLit, stripe * paintMask);"
"                    }"
"                }"
"            }"
"        }"
"    }"
"    vec3 chrome = vec3(-1.0);"
"    if (u_paint != 0 && u_paintPass != 0) {"
"        float luma = dot(color.rgb, vec3(0.299, 0.587, 0.114));"
"        if (u_paintPass == 1) {"
"            if (u_paint == 1)"
"                color.rgb = pow(max(mix(vec3(luma), color.rgb, 0.7), vec3(0.0)), vec3(0.85));"
"            else if (u_paint == 2)"
"                color.rgb = mix(color.rgb, vec3(luma), 0.12) * 0.96;"
/* Pearl's paler body: towards white by as much as the body is lit -- a fixed
 * share of white lifted a dark body at night into a pale ghost (2026-12-11). */
"            else if (u_paint == 5) {"
"                const float kPearlPale = 0.08, kPearlLit = 0.35;"
"                vec3 soft = mix(color.rgb, vec3(luma), 0.15);"
"                color.rgb = soft + (vec3(1.0) - soft) * kPearlPale * clamp(luma / kPearlLit, 0.0, 1.0);"
"            }"
"            else if (u_paint == 4)"
"                color.rgb = pow(clamp(mix(vec3(luma), color.rgb, 1.4), 0.0, 1.0), vec3(1.25));"
"        } else {"
"            float facing = v_facing > 0.5 ? clamp((v_facing - 1.0) / 254.0, 0.0, 1.0) : 1.0;"
"            float edge = 1.0 - facing;"
"            vec3 r = color.rgb * color.a;"
"            if (u_paint == 1) {"
"                float l = dot(r, vec3(1.0 / 3.0));"
"                vec3 seen = mix(vec3(l), r, 0.35);"
"                vec3 hot = max(seen - 0.6, vec3(0.0));"
"                chrome = clamp((0.5 + 0.8 * seen + 5.5 * hot * hot) * (1.0 + 0.4 * edge * edge), 0.0, 2.0);"
"                color = vec4(1.0);"
"            } else if (u_paint == 5) {"
"                float side = clamp((uv.x - 0.5) * 8.0, -1.0, 1.0);"
"                vec3 hue = mix(vec3(0.5, 1.22, 0.96), vec3(1.28, 0.58, 0.96), 0.5 + 0.5 * side);"
"                vec3 tint = mix(vec3(1.0), hue, 0.3 + 0.7 * smoothstep(0.0, 0.8, edge));"
"                float l = dot(r, vec3(1.0 / 3.0));"
"                float hot = max(l - 0.6, 0.0);"
"                float gloss = 0.95 + 0.12 * l + 1.2 * hot * hot / 0.16;"
"                chrome = clamp(tint * gloss * (1.0 + 0.15 * edge * edge), 0.0, 2.0);"
"                color = vec4(1.0);"
"            } else if (u_paint == 4) {"
"                float l = dot(r, vec3(1.0 / 3.0));"
"                float hot = max(l - 0.55, 0.0);"
"                chrome = vec3(clamp((0.9 + 0.2 * l + 2.2 * hot * hot / 0.2) * (1.0 + 0.35 * edge * edge), 0.0, 2.0));"
"                color = vec4(1.0);"
"            } else if (u_paint == 2) {"
"                float l = dot(r, vec3(1.0 / 3.0));"
"                color = vec4(vec3(l * 0.12 * (0.4 + edge * edge)), 1.0);"
"            } else {"
"                vec3 film = 0.5 + 0.5 * cos(6.2832 * (1.3 * edge + 0.15 + vec3(0.0, 0.33, 0.67)));"
"                vec3 shaped = (r * 0.4 + r * r * 1.6) * (0.35 + 1.8 * edge * edge * edge);"
/* The film's own glow at the edges as strong as the light the sphere map
 * gives there: added whatever the light, it glowed pale over a car at night
 * (2026-12-11). */
"                const float kFilmLit = 0.3;"
"                float lit = clamp(dot(r, vec3(1.0 / 3.0)) / kFilmLit, 0.0, 1.0);"
"                color = vec4(shaped * mix(vec3(1.0), film * 1.6, 0.7) + film * 0.22 * edge * edge * lit, 1.0);"
"            }"
"        }"
"    }"
/* Haze (initGl, NFS_HAZE): the fog worked out at each pixel instead of at
 * the corners -- a long polygon no longer fogs in a straight ramp across it --
 * and fading into the sky behind it rather than into one flat colour: the sky
 * as the frame drew it before the world (u_sky, taken by takeSky), blurred
 * down its levels, read at this pixel and brought back from the gamma the
 * picture went out at.  Far hills turn the sky's own colour where they meet
 * it, blue above and pale at the horizon, and the seam between the two goes. */
"    float fog = v_fog;"
"    vec3 fogColor = u_fogColor;"
"    if (u_haze > 0.0 && v_combine.q > 0.5)"
"        fog = pixelFog(v_texCoord.p);"
"    if (u_heightFog.x > 0.0 && v_combine.q > 0.5 && fog > 0.01 && fog < 0.995) {"
"        float z = 1.0 / max(v_texCoord.p, 1e-6);"
"        vec3 P = vec3((gl_FragCoord.xy - u_projCentre) * z / u_projScale, z);"
"        float x = clamp(dot(P, u_level) / u_heightFog.y, -4.0, 8.0);"
"        float m = abs(x) < 1e-3 ? 1.0 - 0.5 * x : (1.0 - exp(-x)) / x;"
"        m = clamp(mix(1.0, m, u_heightFog.x), 0.65, 1.45);"
"        fog = 1.0 - pow(1.0 - clamp(fog, 0.0, 1.0), m);"
"    }"
/* A track with far valleys shows them through its fog: that never closes. */
"    if (u_mistCount > 0 && v_combine.q > 0.5) fog = min(fog, FAR_FOG);"
"    if (fog > 0.001) {"
"        if (u_haze > 0.0 && v_combine.q > 0.5) {"
"            vec3 sky = textureLod(u_sky, gl_FragCoord.xy / u_screen, 4.5).rgb;"
"            if (u_gamma != 1.0)"
"                sky = pow(max(sky, vec3(0.0)), vec3(max(u_gamma, 0.001)));"
"            float skyL = dot(sky, vec3(0.299, 0.587, 0.114));"
"            sky = mix(vec3(skyL), sky, 0.45);"
"            fogColor = mix(u_fogColor, sky, u_haze * 0.75);"
"        }"
"        float fogL = dot(fogColor, vec3(0.299, 0.587, 0.114));"
"        float coolExcess = max(fogColor.b - fogColor.r, 0.0);"
"        if (coolExcess > 0.0) {"
"            float damp = clamp(coolExcess * 3.8, 0.0, 0.78);"
"            fogColor = mix(fogColor, vec3(fogL), damp);"
"        }"
"        color.rgb = mix(color.rgb, fogColor, clamp(fog, 0.0, 1.0));"
"    }"
"    if (u_mistCount > 0 && v_combine.q > 0.5) {"
"        float z = 1.0 / max(v_texCoord.p, 1e-6);"
"        vec3 P = vec3((gl_FragCoord.xy - u_projCentre) * z / u_projScale, z);"
"        color.rgb = mix(color.rgb, u_fogColor, mistAt(u_waterEye, u_waterEye + vec3(dot(P, u_waterAxes[0]), dot(P, u_waterAxes[1]), dot(P, u_waterAxes[2]))));"
"    }"
"    if (u_gamma != 1.0)"
"        color.rgb = pow(max(color.rgb, vec3(0.0)), vec3(1.0 / max(u_gamma, 0.001)));"
/* The night's lift of the darks (NFS_NIGHT_LIGHT), as the whole-picture pass
 * gives the main view: the rear-view mirror is drawn after that pass, and
 * stayed all but black at night.  Set for the mirror's world alone
 * (drawPending: the HUD begun, writing depth). */
"    if (u_nightLift > 0.0) {"
"        vec3 lifted = pow(max(color.rgb, vec3(0.0)), vec3(1.0 / (1.0 + u_nightLift)));"
"        color.rgb += (lifted - color.rgb) * vec3(0.92, 0.97, 1.08);"
"    }"
"    if (chrome.r >= 0.0) {"
"        vec3 f = mix(chrome, vec3(1.0), clamp(fog, 0.0, 1.0));"
"        float over = clamp(max(max(f.r, f.g), f.b) - 1.0, 0.0, 1.0);"
"        color = vec4(clamp(f - over, 0.0, 1.0), 1.0 - over);"
"    }"
"    o_color = color;"
/* The Voodoo's 16-bit depth steps where the buffer has finer ones
 * (needsDepthSteps, gliderenderer.cpp). */
"\n#ifdef NFS_DEPTH16\n"
"    gl_FragDepth = (floor(gl_FragCoord.z * 65536.0) + 0.5) / 65536.0;"
"\n#endif\n"
"}";

/* The leaves over the road's lines (NFS_LANES_UNDER_LEAVES, on; 0 or off: the
 * game's order, the lines over everything).  A line (a lane polygon: the FRD's
 * chunk 6) lies 2.5 cm over the road and is drawn after it, so it covered the
 * fallen leaves the texture pack laid on Hometown's road.  Each batch of a
 * picture the pack's leaves.txt names is drawn again at once into an offscreen
 * GL_RG8 mask (m_leafMask) against the road's depth buffer read-only, leaving
 * the shared depth buffer untouched so headlights (glw2), wet-road streaks, car
 * shadows, tyre marks, road glow pools and SSAO still see the true road depth.
 * On leaf texels (warm, coloured) the mask stores the 16-bit depth of the plane
 * m_leafLift (5 cm) over the road along the pixel's own ray, shifted by 1
 * (1..65535; 0 means no leaf).  Non-leaf asphalt texels and pixels where the
 * lifted depth is not nearer than z write 0, clearing any farther leaf behind
 * them. */
static const char g_leafVertexShader[] = ""
"in vec3 g_position;"
"in vec3 g_texCoord;"
"out vec3 v_texCoord;"
"uniform mat4 u_transform;"
"void main()"
"{"
"    v_texCoord = g_texCoord;"
"    gl_Position = u_transform * vec4(g_position, 1.0);"
"}";
static const char g_leafFragmentShader[] =
"in vec3 v_texCoord;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_texture;"
"uniform vec2 u_projScale;"
"uniform vec2 u_projCentre;"
"uniform vec3 u_level;"
"uniform float u_lift;"
"void main()"
"{"
"    float oow = v_texCoord.p;"
"    float z = gl_FragCoord.z;"
"    vec2 dz = vec2(dFdx(z), dFdy(z));"
"    vec2 dw = vec2(dFdx(oow), dFdy(oow));"
"    vec2 uv = (v_texCoord.st / max(oow, 1e-9)) / 256.0;"
"    vec3 c = texture(u_texture, uv).rgb;"
"    float hi = max(max(c.r, c.g), c.b), lo = min(min(c.r, c.g), c.b);"
"    float sat = (hi - lo) / (hi + 0.004);"
"    if (c.r < c.g * 1.15 || sat < 0.33 || hi < 0.05) {"
"        o_color = vec4(0.0);"
"        return;"
"    }"
"    float w = 1.0 / max(oow, 1e-6);"
"    vec3 d = vec3((gl_FragCoord.xy - u_projCentre) / u_projScale, 1.0);"
"    float down = -dot(d, u_level);"
"    float nearer = min(u_lift / max(down, 0.03), 0.4 * w);"
"    float k = abs(dw.x) >= abs(dw.y) ? (abs(dw.x) > 1e-12 ? dz.x / dw.x : 0.0)"
"                                      : dz.y / dw.y;"
"    float moved = z + k * (1.0 / (w - nearer) - oow);"
"    if (!(moved < z)) {"
"        o_color = vec4(0.0);"
"        return;"
"    }"
"    float q = floor(clamp(moved, 0.0, 1.0) * 65534.0 + 0.5) + 1.0;"
"    float hiByte = floor(q / 256.0);"
"    float loByte = q - hiByte * 256.0;"
"    o_color = vec4(hiByte / 255.0, loByte / 255.0, 0.0, 1.0);"
"}";

/* GPU-instanced 3D models (trees, forest strips, fences, static world objects;
 * thrashmodels.cpp, NFS_MODELS_GPU).  Static mesh vertices stay in a VBO/EBO
 * on the GPU and each instance sends a 64-byte basis + depth + colour record.
 * Matches drawModelBasis's projection, depth curve, alpha cutout, headlights,
 * object grain, fog, haze, height fog, gamma and mirror night lift. */
static const char g_modelVertexShader[] =
"layout (location=0) in vec3 a_pos;"
"layout (location=1) in vec2 a_uv;"
"layout (location=2) in float a_shade;"
"layout (location=3) in vec4 a_footDepth;"
"layout (location=4) in vec4 a_axisXDepth;"
"layout (location=5) in vec3 a_axisY;"
"layout (location=6) in vec4 a_axisZ;"      /* w: how much of the haze it takes at most, 0 all */
"layout (location=7) in vec4 a_instColor;"
"out vec2 v_uv;"
"out vec4 v_color;"
"out vec3 v_local;"
"out vec3 v_view;"
"out float v_fogMost;"
"out float v_fog;"
"out vec3 v_tint;"
"out float v_lamp;"           /* a shade over 1.5 is no shade: the corner is a light, a house's lit window (tools/make_snow_lodges.py) */
"uniform vec2 u_frameSize;"
"uniform vec4 u_viewProj;"
"uniform int u_fogged;"
"uniform float u_fogW[64];"
"uniform float u_fogTable[64];"
"float fogFactor(float oow)"
"{"
"    if (oow <= 0.0) return 0.0;"
"    float w = 1.0 / oow;"
"    if (w <= u_fogW[0]) return u_fogTable[0];"
"    if (w >= u_fogW[63]) return u_fogTable[63];"
"    int octave = 4 * (int(floatBitsToUint(w) >> 23u) - 127);"
"    int lo = octave + int(w >= u_fogW[octave + 1]) + int(w >= u_fogW[octave + 2])"
"           + int(w >= u_fogW[octave + 3]);"
"    float span = u_fogW[lo + 1] - u_fogW[lo];"
"    float t = span > 0.0 ? (w - u_fogW[lo]) / span : 0.0;"
"    return u_fogTable[lo] + (u_fogTable[lo + 1] - u_fogTable[lo]) * t;"
"}"
"uniform bool u_land;"
"uniform float u_flow;"
"void main()"
"{"
"    vec3 P = a_footDepth.xyz + a_pos.x * a_axisXDepth.xyz + a_pos.y * a_axisY + a_pos.z * a_axisZ.xyz;"
"    v_local = a_pos;"
"    v_view = P;"
"    v_fogMost = a_axisZ.w > 0.0 ? a_axisZ.w : 1.0;"
"    float z = P.z;"
"    float d0 = a_footDepth.w;"
"    float d1 = a_axisXDepth.w;"
"    float dSum = min(d0 + d1, 65535.5);"
"    float clipX = (2.0 / u_frameSize.x) * (u_viewProj.x * P.x + u_viewProj.z * z) - z;"
"    float clipY = (2.0 / u_frameSize.y) * (u_viewProj.y * P.y + u_viewProj.w * z) - z;"
"    float clipZ = ((2.0 / 65536.0) * dSum - 1.0) * z - (2.0 / 65536.0) * d1;"
"    gl_Position = vec4(clipX, clipY, clipZ, z);"
"    v_uv = a_uv - vec2(0.0, max(u_flow, 0.0));"
/* A shade under 0 has a wall's colour in it (tools/port_city_props.py, tinted): 5 bits each of red, green, blue, .5 to 1.5, then half the shade. */
"    float shade = a_shade;"
"    v_tint = vec3(1.0);"
"    if (a_shade < 0.0) {"
"        float code = floor(-a_shade);"
"        shade = (-a_shade - code) * 2.0;"
"        v_tint = 0.5 + vec3(floor(code / 1024.0), floor(mod(code, 1024.0) / 32.0), mod(code, 32.0)) / 31.0;"
"    }"
"    v_lamp = step(1.5, shade);"
"    v_color = vec4(min(a_instColor.rgb * mix(shade, 1.0, v_lamp), vec3(1.0)), 1.0);"
/* A track's land has the baked light of the road beside it: from the desert's violet shade to its warm sun
 * (tools/build_desert_track.py, SHADE and SUNLIT). */
"    if (u_land) v_color.rgb = a_instColor.rgb * mix(vec3(0.541, 0.518, 0.549), vec3(1.0, 0.965, 0.886), shade);"
"    v_fog = u_fogged != 0 ? fogFactor(1.0 / max(z, 1.0)) : 0.0;"
"}";

/* NFS_LEAN=0: the shaders without what saves the GPU work at (as good as) the same picture -- to compare. */
static bool leanSetting()
{
    static const bool on = [] {
        const char* value = SDL_getenv("NFS_LEAN");
        return !(value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0));
    }();
    return on;
}
static const char* leanDefine() { return leanSetting() ? "#define NFS_LEAN 1\n" : ""; }

static const char g_modelFragmentShader[] =
"in vec2 v_uv;"
"in vec4 v_color;"
"in vec3 v_local;"
"in vec3 v_view;"
"in float v_fogMost;"
"in float v_fog;"
"uniform vec3 u_eye;"
"uniform vec3 u_axes[3];"
"uniform bool u_land;"
"uniform bool u_glow;"
"uniform sampler2D u_ground;"
NFS_MIST_GLSL
"in vec3 v_tint;"
"in float v_lamp;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_texture;"
"uniform sampler2D u_detailTexture;"
"uniform sampler2D u_sky;"
"uniform vec3 u_fogColor;"
"uniform int u_fogged;"
"uniform float u_alphaRef;"
"uniform float u_gamma;"
"uniform vec2 u_screen;"
"uniform float u_surface;"
"uniform float u_haze;"
"uniform float u_headlight;"
"uniform vec3 u_headOrigin;"
"uniform vec3 u_headDir;"
"uniform vec3 u_headUp;"
"uniform vec2 u_projScale;"
"uniform vec2 u_projCentre;"
"uniform vec3 u_level;"
"uniform vec2 u_heightFog;"
"uniform float u_nightLift;"
"void main()"
"{"
"    vec2 gx = dFdx(v_uv), gy = dFdy(v_uv);"
"    vec4 textureColor;"
/* A track's land past its road (props.txt's): its u and v are its normal's x and z, its corners metres.  Rock from the
 * sides where it is steep, ground from above, the one coming through the other by the rock's own light and dark. */
/* Where it meets the city's concrete (tools/port_city_land.py: green 31 in its shade, red how near the grass is, u_texture
 * the grass): grass creeps over the concrete, ragged, with soil along its edge. */
"    if (u_land && v_tint.g > 1.4) {"
"        vec3 q = v_local / 12.0, qx = dFdx(q), qy = dFdy(q);"
"        vec3 w = q * 0.23 + 0.11 * q.zxy, wx = qx * 0.23 + 0.11 * qx.zxy, wy = qy * 0.23 + 0.11 * qy.zxy;"
"        float off = smoothstep(90.0, 320.0, v_view.z);"
"        const vec3 third = vec3(1.0 / 3.0);"
"        vec3 evenGrass = textureLod(u_texture, vec2(0.5), 12.0).rgb, evenGround = textureLod(u_ground, vec2(0.5), 12.0).rgb;"
"        float broadGrass = dot(texture(u_texture, q.xz * 0.137 + 0.3).rgb - evenGrass, third);"
"        float broadGround = dot(texture(u_ground, q.xz * 0.137 + 0.3).rgb - evenGround, third);"
"        vec3 grass = mix(textureGrad(u_texture, q.xz, qx.xz, qy.xz).rgb, textureGrad(u_texture, w.xz + 0.2, wx.xz, wy.xz).rgb, off * 0.7);"
"        vec3 ground = mix(textureGrad(u_ground, q.xz, qx.xz, qy.xz).rgb, textureGrad(u_ground, w.xz + 0.2, wx.xz, wy.xz).rgb, off * 0.7);"
"        float near = clamp(v_tint.r - 0.5, 0.0, 1.0);"
"        float ragged = broadGrass * 2.0 + dot(texture(u_texture, q.zx * 0.61 + 0.17).rgb - evenGrass, third) * 1.6"
"                     + dot(grass - evenGrass, third) * 1.2 - dot(ground - evenGround, third) * 0.8;"
"        near += clamp(ragged, -0.45, 0.45) * 4.0 * near * (1.0 - near);"
"        float turf = smoothstep(0.44, 0.60, near), soil = smoothstep(0.12, 0.50, near) * 0.85;"
"        vec3 dirt = vec3(0.36, 0.29, 0.20) * (0.55 + 0.45 * dot(ground, third) / max(dot(evenGround, third), 0.05));"
"        textureColor = vec4(mix(mix(ground * (1.0 + broadGround * 0.8), dirt, soil), grass * (1.0 + broadGrass * 0.8), turf), 1.0);"
"    } else if (u_land) {"
"        vec3 q = v_local / 12.0, qx = dFdx(q), qy = dFdy(q);"
"        vec3 n = vec3(v_uv.x, sqrt(max(0.0, 1.0 - dot(v_uv, v_uv))), v_uv.y);"
"        vec3 a = abs(n);"
"        float side = smoothstep(-0.12, 0.12, a.x - a.z);"
/* Far off its pictures four times as large, turned a little: no pattern of theirs shows on a whole mountain; past 320 m
 * those alone, the near ones being one colour by then.  Only what shows is looked up: a mountain fills the picture. */
"        float off = smoothstep(90.0, 320.0, v_view.z);"
"        vec3 even = textureLod(u_texture, vec2(0.5), 12.0).rgb, evenGround = textureLod(u_ground, vec2(0.5), 12.0).rgb;"
"        const vec3 third = vec3(1.0 / 3.0);"
"        float broad = dot(texture(u_ground, q.xz * 0.137 + 0.3).rgb - evenGround, third);"
"        float lean = 0.74 - n.y + broad * 0.5;"
"        vec3 rock = even, ground = evenGround;"
"        if (lean > -0.4) {"
"            if (off < 1.0)"
"                rock = side <= 0.0 ? textureGrad(u_texture, vec2(q.x, -q.y), vec2(qx.x, -qx.y), vec2(qy.x, -qy.y)).rgb"
"                     : side >= 1.0 ? textureGrad(u_texture, vec2(q.z + 0.37, -q.y), vec2(qx.z, -qx.y), vec2(qy.z, -qy.y)).rgb"
"                     : mix(textureGrad(u_texture, vec2(q.x, -q.y), vec2(qx.x, -qx.y), vec2(qy.x, -qy.y)).rgb,"
"                           textureGrad(u_texture, vec2(q.z + 0.37, -q.y), vec2(qx.z, -qx.y), vec2(qy.z, -qy.y)).rgb, side);"
"            if (off > 0.0) {"
"                vec3 w = q * 0.23 + 0.11 * q.zxy, wx = qx * 0.23 + 0.11 * qx.zxy, wy = qy * 0.23 + 0.11 * qy.zxy;"
"                vec3 big = side <= 0.0 ? textureGrad(u_texture, vec2(w.x, -w.y), vec2(wx.x, -wx.y), vec2(wy.x, -wy.y)).rgb"
"                         : side >= 1.0 ? textureGrad(u_texture, vec2(w.z + 0.37, -w.y), vec2(wx.z, -wx.y), vec2(wy.z, -wy.y)).rgb"
"                         : mix(textureGrad(u_texture, vec2(w.x, -w.y), vec2(wx.x, -wx.y), vec2(wy.x, -wy.y)).rgb,"
"                               textureGrad(u_texture, vec2(w.z + 0.37, -w.y), vec2(wx.z, -wx.y), vec2(wy.z, -wy.y)).rgb, side);"
"                rock = mix(rock, even + (big - even) * 1.35 + (rock - even) * 0.3, off * 0.85);"
"            }"
"        }"
"        float steep = smoothstep(-0.09, 0.09, lean + dot(rock - even, third) * 0.45);"
"        if (steep < 1.0) {"
"            if (off < 1.0) ground = textureGrad(u_ground, q.xz, qx.xz, qy.xz).rgb;"
"            if (off > 0.0) {"
"                vec3 w = q * 0.23 + 0.11 * q.zxy, wx = qx * 0.23 + 0.11 * qx.zxy, wy = qy * 0.23 + 0.11 * qy.zxy;"
"                ground = mix(ground, textureGrad(u_ground, w.xz + 0.2, wx.xz, wy.xz).rgb, off * 0.7);"
"            }"
"        }"
"        textureColor = vec4(mix(ground, rock, steep) * (1.0 + broad * 0.8), 1.0);"
"    } else"
"        textureColor = texture(u_texture, v_uv);"
/* Light on what is there (a lit window, and what it throws on its wall and the ground): added, the haze only takes of it. */
"    if (u_glow) {"
"        o_color = vec4(textureColor.rgb, textureColor.a * v_color.r * (1.0 - clamp(min(v_fog, v_fogMost), 0.0, 1.0)));"
"        return;"
"    }"
/* The walls are painted, the glass is not: what is bluer than red keeps its own colour. */
"    if (!u_land) textureColor.rgb *= mix(v_tint, vec3(dot(v_tint, vec3(0.3333))), clamp((textureColor.b - textureColor.r - 0.024) / 0.055, 0.0, 1.0));"
"    vec4 color = vec4(mix(v_color.rgb, vec3(1.0), v_lamp) * textureColor.rgb, textureColor.a);"
"\n#ifdef NFS_OPAQUE\n"          /* its picture has no holes: no discard, so the GPU's early depth test and its blocks' work whole */
"    color.a = 1.0;"
"\n#else\n"
"    if (color.a <= u_alphaRef) discard;"
"\n#endif\n"
"    float oow = gl_FragCoord.w;"
"    if (u_headlight > 0.0 && u_fogged != 0) {"
"        float z = 1.0 / max(oow, 1e-6);"
"        vec3 P = vec3((gl_FragCoord.xy - u_projCentre) * z / u_projScale, z);"
"        vec3 L = u_headOrigin - P;"
"        float dist = length(L);"
"        vec3 n = cross(dFdx(P), dFdy(P));"
"        vec3 toLight = L / max(dist, 1e-3);"
"        const float kConeOuter = 0.45, kConeInner = 0.95, kLevelShare = 0.08;"
"        float cone = smoothstep(kConeOuter, kConeInner, dot(-toLight, u_headDir));"
"        cone *= cone;"
"        float reach = 1.0 / (1.0 + dist * dist / 400.0) * (1.0 - smoothstep(45.0, 70.0, dist));"
"        if (cone * reach > 0.0) {"
"        vec3 nn = dot(n, n) > 0.0 ? normalize(n) : -toLight;"
"        float facing = abs(dot(nn, toLight));"
"        float level = smoothstep(0.6, 0.9, abs(dot(nn, u_headUp)));"
"        float lit = u_headlight * cone * reach * (0.3 + 0.7 * facing) * mix(1.0, kLevelShare, level);"
"        color.rgb += textureColor.rgb * vec3(1.0, 0.96, 0.86) * lit;"
"        }"
"    }"
"    if (u_surface > 0.0 && u_fogged != 0 && textureColor.a > 0.99 && !u_land) {"
"        float fine = textureGrad(u_detailTexture, v_uv * 2.0 + vec2(0.21, 0.53), gx * 2.0, gy * 2.0).r;"
"        color.rgb *= 1.0 + u_surface * (fine - 0.5) * 2.0;"
"    }"
"    float fog = v_fog;"
"    if (u_heightFog.x > 0.0 && u_fogged != 0 && fog > 0.01 && fog < 0.995) {"
"        float z = 1.0 / max(oow, 1e-6);"
"        vec3 P = vec3((gl_FragCoord.xy - u_projCentre) * z / u_projScale, z);"
"        float x = clamp(dot(P, u_level) / u_heightFog.y, -4.0, 8.0);"
"        float m = abs(x) < 1e-3 ? 1.0 - 0.5 * x : (1.0 - exp(-x)) / x;"
"        m = clamp(mix(1.0, m, u_heightFog.x), 0.65, 1.45);"
"        fog = 1.0 - pow(1.0 - clamp(fog, 0.0, 1.0), m);"
"    }"
"    fog = min(fog, u_mistCount > 0 ? min(v_fogMost, FAR_FOG) : v_fogMost);"
"    if (fog > 0.001) {"
"        vec3 fogColor = u_fogColor;"
"        if (u_haze > 0.0 && u_fogged != 0) {"
"            vec3 sky = textureLod(u_sky, gl_FragCoord.xy / u_screen, 4.5).rgb;"
"            if (u_gamma != 1.0)"
"                sky = pow(max(sky, vec3(0.0)), vec3(max(u_gamma, 0.001)));"
"            float skyL = dot(sky, vec3(0.299, 0.587, 0.114));"
"            sky = mix(vec3(skyL), sky, 0.45);"
"            fogColor = mix(u_fogColor, sky, u_haze * 0.75);"
"        }"
"        float fogL = dot(fogColor, vec3(0.299, 0.587, 0.114));"
"        float coolExcess = max(fogColor.b - fogColor.r, 0.0);"
"        if (coolExcess > 0.0) {"
"            float damp = clamp(coolExcess * 3.8, 0.0, 0.78);"
"            fogColor = mix(fogColor, vec3(fogL), damp);"
"        }"
"        color.rgb = mix(color.rgb, fogColor, clamp(fog, 0.0, 1.0));"
"    }"
"    if (u_mistCount > 0 && u_fogged != 0)"
"        color.rgb = mix(color.rgb, u_fogColor, mistAt(u_eye, u_eye + vec3(dot(v_view, u_axes[0]), dot(v_view, u_axes[1]), dot(v_view, u_axes[2]))));"
"    if (u_gamma != 1.0)"
"        color.rgb = pow(max(color.rgb, vec3(0.0)), vec3(1.0 / max(u_gamma, 0.001)));"
"    if (u_nightLift > 0.0) {"
"        vec3 lifted = pow(max(color.rgb, vec3(0.0)), vec3(1.0 / (1.0 + u_nightLift)));"
"        color.rgb += (lifted - color.rgb) * vec3(0.92, 0.97, 1.08);"
"    }"
"    o_color = color;"
"\n#ifdef NFS_DEPTH16\n"
"    gl_FragDepth = (floor(gl_FragCoord.z * 65536.0) + 0.5) / 65536.0;"
"\n#endif\n"
"}";

static const x86::reg32 s_maxVertices = ThrashRenderer::s_maxVertices;

static std::mutex s_poolMutex;
static std::vector<ThrashVertex*> s_pool;

static ThrashVertex* takeVertices()
{
    {
        std::lock_guard<std::mutex> lock(s_poolMutex);
        if (!s_pool.empty())
        {
            ThrashVertex* vertices = s_pool.back();
            s_pool.pop_back();
            return vertices;
        }
    }
    return new ThrashVertex[s_maxVertices];
}

static void giveVertices(ThrashVertex* vertices)
{
    std::lock_guard<std::mutex> lock(s_poolMutex);
    s_pool.push_back(vertices);
}

/* What renderPending() hands the GL thread. */
static const char g_backdropVertexShader[] =
"out vec2 v_ndc;"
"void main()"
"{"
"    vec2 p = vec2((gl_VertexID == 1) ? 3.0 : -1.0, (gl_VertexID == 2) ? 3.0 : -1.0);"
"    v_ndc = p;"
"    gl_Position = vec4(p, 0.0, 1.0);"
"}";

static const char g_backdropFragmentShader[] =
"in vec2 v_ndc;"
"layout (location=0) out vec4 o_color;"
"uniform vec2 u_frameSize;"
"uniform vec4 u_viewProj;"
"uniform vec3 u_camRow0;"
"uniform vec3 u_camRow1;"
"uniform vec3 u_camRow2;"
"uniform vec3 u_camMove;"
"uniform vec3 u_trackCenter;"
"uniform float u_trackRadius;"
"uniform float u_hrzRadius;"
"uniform float u_hrzTop;"
"uniform float u_hrzBottom;"
"uniform float u_hrzRotTurn;"
"uniform float u_layerRadii[3];"
"uniform float u_layerHaze[3];"
"uniform float u_layerVertOffset[3];"
"uniform int u_layerCount;"
"uniform vec3 u_lightDir;"
"uniform vec3 u_sunColor;"
"uniform vec3 u_ambientColor;"
"uniform vec3 u_horizonSun;"
"uniform vec3 u_horizonSide;"
"uniform vec3 u_horizonOpp;"
"uniform vec3 u_earthColor;"
"uniform vec3 u_rimColor;"
"uniform float u_rimStrength;"
"uniform float u_fogDensity;"
"uniform float u_emissiveStrength;"
"uniform float u_emissiveWeight[3];"
"uniform sampler2D u_layerColor0;"
"uniform sampler2D u_layerColor1;"
"uniform sampler2D u_layerColor2;"
"uniform sampler2D u_layerNormal0;"
"uniform sampler2D u_layerNormal1;"
"uniform sampler2D u_layerNormal2;"
"uniform sampler2D u_emissive0;"
"uniform sampler2D u_emissive1;"
"uniform sampler2D u_emissive2;"
"const float kTwoPi = 6.28318530718;"
"vec3 sampleLayerEmissive(int k, vec2 uv)"
"{"
"    if (k == 0) return texture(u_emissive0, uv).rgb;"
"    if (k == 1) return texture(u_emissive1, uv).rgb;"
"    return texture(u_emissive2, uv).rgb;"
"}"
"vec4 sampleLayerColor(int k, vec2 uv)"
"{"
"    if (k == 0) return texture(u_layerColor0, uv);"
"    if (k == 1) return texture(u_layerColor1, uv);"
"    return texture(u_layerColor2, uv);"
"}"
"vec4 sampleLayerColorLod(int k, vec2 uv, float lod)"
"{"
"    if (k == 0) return textureLod(u_layerColor0, uv, lod);"
"    if (k == 1) return textureLod(u_layerColor1, uv, lod);"
"    return textureLod(u_layerColor2, uv, lod);"
"}"
"vec4 sampleLayerNormal(int k, vec2 uv)"
"{"
"    if (k == 0) return texture(u_layerNormal0, uv);"
"    if (k == 1) return texture(u_layerNormal1, uv);"
"    return texture(u_layerNormal2, uv);"
"}"
"void main()"
"{"
"    vec2 px = (v_ndc * 0.5 + 0.5) * u_frameSize;"
"    vec3 dirView = vec3((px.x - u_viewProj.z) / u_viewProj.x, (px.y - u_viewProj.w) / u_viewProj.y, 1.0);"
"    vec3 rayDir = normalize(vec3(dot(dirView, u_camRow0), dot(dirView, u_camRow1), dot(dirView, u_camRow2)));"
"    vec3 camPos = -vec3(dot(u_camMove, u_camRow0), dot(u_camMove, u_camRow1), dot(u_camMove, u_camRow2));"
"    vec2 rayXZ = rayDir.xz;"
"    float rayXZLen = length(rayXZ);"
"    if (rayXZLen < 1e-4) discard;"
"    vec2 lightXZ = u_lightDir.xz;"
"    float lightXZLen = length(lightXZ);"
"    float azCos = lightXZLen > 1e-4 ? dot(rayXZ / rayXZLen, lightXZ / lightXZLen) : 0.0;"
"    vec3 horizonHaze = azCos >= 0.0 ? mix(u_horizonSide, u_horizonSun, azCos)"
"                                    : mix(u_horizonSide, u_horizonOpp, -azCos);"
"    float tanTop = u_hrzTop / max(u_hrzRadius, 1.0);"
"    float tanBot = u_hrzBottom / max(u_hrzRadius, 1.0);"
"    float tanSpan = max(tanTop - tanBot, 1e-4);"
"    vec3 lightDir = normalize(u_lightDir);"
"    float sunAlign = pow(max(dot(rayDir, lightDir), 0.0), 5.0);"
"    float hzL = dot(horizonHaze, vec3(0.299, 0.587, 0.114));"
"    vec3 mistyHorizon = mix(vec3(hzL), horizonHaze, 0.72);"
"    vec3 valleyTop = mix(u_earthColor, mistyHorizon, 0.78);"
"    vec3 valleyDeep = mix(u_earthColor, mistyHorizon * 0.50, 0.45);"
"    vec4 outColor = vec4(0.0);"
"    float vertParallax[3];"
"    vertParallax[0] = 0.04; vertParallax[1] = 0.09; vertParallax[2] = 0.16;"
"    for (int k = 0; k < 3; ++k) {"
"        if (k >= u_layerCount) break;"
"        float R = max(u_trackRadius + u_layerRadii[k], 400.0);"
"        vec2 oXZ = camPos.xz - u_trackCenter.xz;"
"        float oLen = length(oXZ);"
"        if (oLen > R * 0.90) oXZ *= (R * 0.90) / oLen;"
"        float a = dot(rayXZ, rayXZ);"
"        float b = dot(oXZ, rayXZ);"
"        float c = dot(oXZ, oXZ) - R * R;"
"        float disc = max(b * b - a * c, 0.0);"
"        float t = (-b + sqrt(disc)) / max(a, 1e-6);"
"        vec2 hXZ = oXZ + t * rayXZ;"
"        float hY = camPos.y + t * rayDir.y;"
"        float u = atan(hXZ.x, hXZ.y) / kTwoPi + 0.5 + u_hrzRotTurn;"
"        float refY = mix(camPos.y, u_trackCenter.y, vertParallax[k]);"
"        refY = clamp(refY, camPos.y - 120.0, camPos.y + 120.0);"
"        float effDist = mix(R, length(hXZ - oXZ), 0.35);"
"        float tanElev = (hY - refY) / max(effDist, 1.0);"
"        float v = (tanTop - tanElev) / tanSpan + u_layerVertOffset[k];"
"        if (v < -0.02) continue;"
"        float mistWave = 0.020 * sin(u * kTwoPi * 3.0 + float(k) * 1.7)"
"                       + 0.012 * sin(u * kTwoPi * 7.0 - float(k) * 2.3)"
"                       + 0.006 * sin(u * kTwoPi * 13.0 + 0.9);"
"        float edgeFade = smoothstep(0.75 + mistWave, 0.975 + mistWave * 0.35, v);"
"        float deepT = smoothstep(tanBot + 0.03 * tanSpan, tanBot - 0.55 * tanSpan, tanElev);"
"        float wisp = 0.5 + 0.5 * sin(u * kTwoPi * 5.0 + deepT * 5.5) * cos(u * kTwoPi * 9.0 - deepT * 3.0);"
"        vec3 valleyMist = mix(valleyTop, valleyDeep, deepT);"
"        valleyMist *= 1.0 + (wisp - 0.5) * 0.045 * (1.0 - deepT * 0.55);"
"        if (edgeFade >= 0.999) {"
"            vec4 src = vec4(valleyMist, 1.0);"
"            outColor = src + outColor * (1.0 - src.a);"
"            continue;"
"        }"
"        vec2 uv = vec2(u, clamp(v, 0.0, 1.0));"
"        vec4 tex = sampleLayerColor(k, uv);"
"        if (edgeFade > 0.01) {"
"            vec3 blurred = sampleLayerColorLod(k, uv, mix(1.5, 4.5, edgeFade)).rgb;"
"            tex.rgb = mix(tex.rgb, blurred, edgeFade * 0.65);"
"        }"
"        float topFade = smoothstep(-0.02, 0.015, v);"
"        float alpha = tex.a * topFade;"
"        if (alpha <= 0.003) continue;"
"        vec4 nrmS = sampleLayerNormal(k, uv);"
"        float nx = (nrmS.r * 2.0 - 1.0) * (1.0 - edgeFade);"
"        float ny = (nrmS.g * 2.0 - 1.0) * (1.0 - edgeFade);"
"        float nz = sqrt(max(1.0 - nx * nx - ny * ny, 0.08));"
"        float ao = mix(mix(0.28, 1.0, nrmS.b), 0.85, edgeFade);"
"        float height0 = nrmS.a;"
"        vec3 front = -normalize(vec3(hXZ.x, 0.0, hXZ.y));"
"        vec3 tang = vec3(-front.z, 0.0, front.x);"
"        vec3 N = normalize(tang * nx + vec3(0.0, ny, 0.0) + front * nz);"
"        float rawNdotL = dot(N, lightDir);"
"        float diff = clamp((rawNdotL + 0.08) / 1.08, 0.0, 1.0);"
"        float sunLum = dot(u_sunColor, vec3(0.299, 0.587, 0.114));"
"        float ambLum = dot(u_ambientColor, vec3(0.299, 0.587, 0.114));"
"        float shadowEnable = clamp((sunLum / max(sunLum + ambLum, 1e-4) - 0.36) * 2.4, 0.0, 1.0);"
"        float shadow = 1.0;"
"        if (diff > 0.01 && shadowEnable > 0.02) {"
"            float sunU = dot(lightDir, tang);"
"            float sunY = lightDir.y;"
"            float sunZ = dot(lightDir, front);"
"            vec2 marchDir = vec2(sunU * 0.0042, -sunY * 0.024);"
"            float raySlope = mix(0.018, 0.095, clamp(max(sunZ, 0.0) * 0.70 + sunY * 0.50, 0.0, 1.0));"
"            float steps[6];"
"            steps[0] = 1.0; steps[1] = 2.1; steps[2] = 3.6;"
"            steps[3] = 5.5; steps[4] = 8.0; steps[5] = 11.0;"
"            float occ = 0.0;"
"            for (int s = 0; s < 6; ++s) {"
"                float st = steps[s];"
"                vec2 suv = uv + marchDir * st;"
"                if (suv.y < 0.0) break;"
"                float hSample = sampleLayerNormal(k, suv).a;"
"                float delta = hSample - (height0 + raySlope * st);"
"                if (delta > 0.0) {"
"                    float pen = clamp(delta * (5.2 / (1.0 + st * 0.22)), 0.0, 1.0);"
"                    occ = max(occ, pen);"
"                }"
"            }"
"            shadow = 1.0 - occ * (0.82 * shadowEnable);"
"        }"
"        shadow = mix(shadow, 1.0, edgeFade);"
"        vec3 lit = tex.rgb * (u_ambientColor * ao + u_sunColor * (diff * shadow));"
"        float ridgeFactor = smoothstep(0.48, 0.05, v) * (0.65 + 0.55 * height0);"
"        lit += u_rimColor * (u_rimStrength * sunAlign * ridgeFactor);"
"        float baseHaze = clamp(u_layerHaze[k] + u_fogDensity * (0.28 + 0.35 * (1.0 - float(k) * 0.35)), 0.0, 0.88);"
"        float bottomMist = smoothstep(0.65, 1.05, v) * 0.18;"
"        float depthHaze = (1.0 - height0) * (0.14 * (1.0 - float(k) * 0.35));"
"        float hazeAmt = clamp(baseHaze + (bottomMist + depthHaze) * (1.0 - baseHaze), 0.0, 0.92);"
"        vec3 layerRgb = mix(lit, horizonHaze, hazeAmt);"
"        if (u_emissiveWeight[k] > 0.5 && u_emissiveStrength > 0.001 && v <= 1.02) {"
"            vec3 em = sampleLayerEmissive(k, uv);"
"            layerRgb += em * (u_emissiveStrength * (1.0 - hazeAmt * 0.55) * (1.0 - edgeFade));"
"        }"
"        layerRgb = mix(layerRgb, valleyMist, edgeFade * edgeFade * (3.0 - 2.0 * edgeFade));"
"        vec4 src = vec4(layerRgb * alpha, alpha);"
"        outColor = src + outColor * (1.0 - src.a);"
"    }"
"    if (outColor.a <= 0.003) discard;"
"    o_color = outColor;"
"}";

/* Open water (g_fragmentShader's u_water). */
namespace water
{
enum Kind : int { None = 0, Lake = 1, Stream = 2, Fall = 3, TallFall = 4, Submerged = 5, WholeFall = 6,
                  SandStream = 7, ClearStream = 8 };   // streams, over sand and over what is there: u_waterFloor
constexpr int kBedUnit = 11, kFlowUnit = 12;    // texture units
constexpr int kKeepFrames = 30;             // the last frame is kept this long after water was last drawn
constexpr Uint64 kClockWrap = 600;          // seconds
constexpr float kGlint = 0.9f;              // the sun's glitter, by day with a clear sky
}

struct ThrashDraw
{
    ThrashVertex*                       vertices;
    x86::reg32                          vertexCount;
    std::vector<ThrashRenderer::Batch>  batches;
    std::vector<ThrashRenderer::BackdropPass> backdropPasses;
    std::vector<ThrashRenderer::SeaPass> seaPasses;
    int                                 mistCount = 0;
    float                               mists[ThrashRenderer::kMists][8];
    float                               waterView[12]; // where the main view's eye is in the world, and its axes in the view
    int                                 wakeCount;
    float                               wakes[ThrashRenderer::kWakes][8];
    std::vector<ThrashRenderer::InFrameOverlay> inFrameOverlays;
    std::vector<ThrashRenderer::QueuedModelInstance> modelInstances;
    std::vector<ThrashRenderer::ModelDrawGroup>      modelGroups;
    std::vector<std::vector<ThrashVinylLayer>> vinylLayerSets;
    std::vector<std::array<float, 64>>  fogTables;
    float                               fogColor[3];
    float                               wetness;
    bool                                water;       // open water drawn lately: the last frame is kept for it
    float                               grade[5];
    float                               head[14];
    float                               sun[12];
    float                               glareTint[3];
    float                               nightLiftScale;
    float                               camera[13];   // setCameraMotion's
    float                               level[4];     // setLevel's
    float                               depthRange[2]; // setDepthRange's (far, span)
    float                               renderScale;  // the world's share of the frame's size (adaptScale)
    float                               lightning[7]; // setLightning's
    float                               emp[2];       // setEmpFlash's
    bool                                race;
    float                               speed;
    bool                                night;       // a night race: the night lift
    float                               nitro;       // the bottle burning, 0 to 1: doubles the blur
    std::shared_ptr<const std::vector<EffectParticle>> particles;  // the port's own (drawParticles)
    std::shared_ptr<const std::vector<EffectParticle>> mirrorParticles;   // the mirror's, none where it is not drawn
    float                               mirrorRange[2];    // setDepthRange's for the mirror
    std::size_t                         mirrorAfter = 0;   // the batch its world ends with
    float                               alphaTestRef;
    x86::reg32                          chromaKeyColor;
    x86::reg32                          width;
    x86::reg32                          height;
};

/* Glide's fog table w(i), as gliderenderer.cpp has it. */
static void fogW(float (&w)[64])
{
    for (int i = 0; i < 64; ++i)
        w[i] = float(std::pow(2.0, 3.0 + double(i >> 2)) / double(8 - (i & 3)));
}

static bool parseVinylColor(const char* name, float (&rgb)[3])
{
    if (!name || !*name || SDL_strcasecmp(name, "auto") == 0)
        return false;
    if (SDL_strcasecmp(name, "white") == 0) { rgb[0] = 0.94f; rgb[1] = 0.94f; rgb[2] = 0.92f; return true; }
    if (SDL_strcasecmp(name, "black") == 0) { rgb[0] = 0.10f; rgb[1] = 0.10f; rgb[2] = 0.12f; return true; }
    if (SDL_strcasecmp(name, "red") == 0) { rgb[0] = 0.85f; rgb[1] = 0.12f; rgb[2] = 0.10f; return true; }
    if (SDL_strcasecmp(name, "blue") == 0) { rgb[0] = 0.10f; rgb[1] = 0.34f; rgb[2] = 0.88f; return true; }
    if (SDL_strcasecmp(name, "gold") == 0 || SDL_strcasecmp(name, "yellow") == 0)
        { rgb[0] = 0.95f; rgb[1] = 0.78f; rgb[2] = 0.15f; return true; }
    if (SDL_strcasecmp(name, "silver") == 0 || SDL_strcasecmp(name, "grey") == 0 || SDL_strcasecmp(name, "gray") == 0)
        { rgb[0] = 0.75f; rgb[1] = 0.77f; rgb[2] = 0.80f; return true; }
    if (SDL_strcasecmp(name, "orange") == 0) { rgb[0] = 0.96f; rgb[1] = 0.42f; rgb[2] = 0.08f; return true; }
    if (SDL_strcasecmp(name, "green") == 0) { rgb[0] = 0.12f; rgb[1] = 0.72f; rgb[2] = 0.24f; return true; }
    if (SDL_strcasecmp(name, "cyan") == 0) { rgb[0] = 0.10f; rgb[1] = 0.82f; rgb[2] = 0.90f; return true; }
    if (name[0] == '#' && SDL_strlen(name) == 7)
    {
        auto hexVal = [](char c) -> int {
            if (c >= '0' && c <= '9') return c - '0';
            if (c >= 'a' && c <= 'f') return c - 'a' + 10;
            if (c >= 'A' && c <= 'F') return c - 'A' + 10;
            return -1;
        };
        int vals[6];
        for (int i = 0; i < 6; ++i)
        {
            vals[i] = hexVal(name[1 + i]);
            if (vals[i] < 0) return false;
        }
        rgb[0] = float((vals[0] << 4) | vals[1]) / 255.0f;
        rgb[1] = float((vals[2] << 4) | vals[3]) / 255.0f;
        rgb[2] = float((vals[4] << 4) | vals[5]) / 255.0f;
        return true;
    }
    return false;
}

static void parseVinylConfig(bool& enabled, int& pattern, bool& symmetry, bool& customColor, float (&rgb)[3],
                             std::string& label)
{
    enabled = true;
    pattern = 0;
    symmetry = true;
    customColor = false;
    rgb[0] = 0.94f; rgb[1] = 0.94f; rgb[2] = 0.92f;
    label = "menu (none)";
    const char* env = SDL_getenv("NFS_VINYLS");
    if (!env || !*env)
        return;
    std::string raw(env);
    std::string patPart = raw;
    std::string colPart;
    std::string symPart;
    const std::size_t colon1 = raw.find(':');
    if (colon1 != std::string::npos)
    {
        patPart = raw.substr(0, colon1);
        const std::size_t colon2 = raw.find(':', colon1 + 1);
        if (colon2 != std::string::npos)
        {
            colPart = raw.substr(colon1 + 1, colon2 - colon1 - 1);
            symPart = raw.substr(colon2 + 1);
        }
        else
        {
            colPart = raw.substr(colon1 + 1);
        }
    }
    if (SDL_strcasecmp(patPart.c_str(), "0") == 0 || SDL_strcasecmp(patPart.c_str(), "off") == 0
        || SDL_strcasecmp(patPart.c_str(), "false") == 0)
    { enabled = false; pattern = 0; label = "off"; return; }
    if (patPart.empty() || SDL_strcasecmp(patPart.c_str(), "1") == 0 || SDL_strcasecmp(patPart.c_str(), "on") == 0)
    { pattern = 0; label = "menu (none)"; }
    else if (SDL_strcasecmp(patPart.c_str(), "none") == 0)
    { pattern = 0; label = "none"; }
    else if (SDL_strcasecmp(patPart.c_str(), "dual") == 0 || SDL_strcasecmp(patPart.c_str(), "twin") == 0)
    { pattern = 1; label = "twin"; }
    else if (SDL_strcasecmp(patPart.c_str(), "offset") == 0 || SDL_strcasecmp(patPart.c_str(), "asym") == 0
             || SDL_strcasecmp(patPart.c_str(), "asymmetric") == 0)
    { pattern = 2; symmetry = false; label = "offset"; }
    else if (SDL_strcasecmp(patPart.c_str(), "side") == 0 || SDL_strcasecmp(patPart.c_str(), "rocker") == 0
             || SDL_strcasecmp(patPart.c_str(), "sill") == 0)
    { pattern = 3; label = "side"; }
    else if (SDL_strcasecmp(patPart.c_str(), "single") == 0 || SDL_strcasecmp(patPart.c_str(), "center") == 0
             || SDL_strcasecmp(patPart.c_str(), "broad") == 0)
    { pattern = 4; label = "single"; }
    else if (SDL_strcasecmp(patPart.c_str(), "combo") == 0 || SDL_strcasecmp(patPart.c_str(), "racing") == 0
             || SDL_strcasecmp(patPart.c_str(), "rally") == 0 || SDL_strcasecmp(patPart.c_str(), "full") == 0)
    { pattern = 5; label = "combo"; }
    else if (SDL_strcasecmp(patPart.c_str(), "diagonal") == 0 || SDL_strcasecmp(patPart.c_str(), "slash") == 0
             || SDL_strcasecmp(patPart.c_str(), "drift") == 0)
    { pattern = 6; label = "diagonal"; }
    else if (SDL_strcasecmp(patPart.c_str(), "chevron") == 0 || SDL_strcasecmp(patPart.c_str(), "hood") == 0
             || SDL_strcasecmp(patPart.c_str(), "v") == 0)
    { pattern = 7; label = "chevron"; }
    else if (SDL_strcasecmp(patPart.c_str(), "random") == 0 || SDL_strcasecmp(patPart.c_str(), "mix") == 0
             || SDL_strcasecmp(patPart.c_str(), "all") == 0)
    { pattern = 8; label = "random"; }
    if (!colPart.empty())
    {
        if (SDL_strcasecmp(colPart.c_str(), "sym") == 0 || SDL_strcasecmp(colPart.c_str(), "symon") == 0)
            symmetry = true;
        else if (SDL_strcasecmp(colPart.c_str(), "asym") == 0 || SDL_strcasecmp(colPart.c_str(), "symoff") == 0)
            symmetry = false;
        else
        {
            customColor = parseVinylColor(colPart.c_str(), rgb);
            if (customColor)
                label += ":" + colPart;
        }
    }
    if (!symPart.empty())
    {
        if (SDL_strcasecmp(symPart.c_str(), "sym") == 0 || SDL_strcasecmp(symPart.c_str(), "on") == 0
            || SDL_strcasecmp(symPart.c_str(), "1") == 0)
            symmetry = true;
        else if (SDL_strcasecmp(symPart.c_str(), "asym") == 0 || SDL_strcasecmp(symPart.c_str(), "off") == 0
                 || SDL_strcasecmp(symPart.c_str(), "0") == 0)
            symmetry = false;
        label += symmetry ? ":sym" : ":asym";
    }
}

ThrashRenderer::ThrashRenderer(Renderer* renderer)
    :   m_renderer(renderer)
    ,   m_depthBuffer(0)
    ,   m_framebuffer(0)
    ,   m_vertexBuffer(0)
    ,   m_vertexArray(0)
    ,   m_program(0)
    ,   m_samplers{0, 0, 0, 0}
    ,   m_locations{}
    ,   m_depth16(false)
    ,   m_vertices(takeVertices())
    ,   m_vertexCount(0)
    ,   m_nextTexture(0)
    ,   m_texture(0)
    ,   m_textureLevels(1)
    ,   m_textureFormat(0)
    ,   m_renderStamp(1)
    ,   m_fogTableIndex(0)
    ,   m_fogTableValid(false)
    ,   m_fogMode(0)
    ,   m_alphaTestRef(0.f)
    ,   m_colorFactor(1.f)
    ,   m_alphaFactor(1.f)
    ,   m_zBuffer(true)
    ,   m_zTest(true)
    ,   m_depthAlways(false)
    ,   m_alphaBlend(true)
    ,   m_cull(false)
    ,   m_chromaKey(false)
    ,   m_wrapS(true)
    ,   m_wrapT(true)
    ,   m_cullMode(0)
    ,   m_chromaKeyColor(0)
    ,   m_clipMinX(0)
    ,   m_clipMinY(0)
    ,   m_clipMaxX(0)
    ,   m_clipMaxY(0)
    ,   m_gamma(1.f)
{
    m_fogColor[0] = m_fogColor[1] = m_fogColor[2] = 0.f;
    m_fogTables.assign(1, std::array<float, 64>());
    std::string vinylLabel;
    parseVinylConfig(m_vinylsEnabled, m_vinylPattern, m_vinylSymmetry, m_vinylCustomColor, m_vinylColor, vinylLabel);
    glthread::post(m_renderer, [this]() { initGl(); });
    glthread::finish();
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] car vinyls: %s", vinylLabel.c_str());
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] native THRASH renderer: a texture of OpenGL's for each of the game's");
}

ThrashRenderer::~ThrashRenderer()
{
    const unsigned int framebuffer = m_framebuffer, depthBuffer = m_depthBuffer, program = m_program;
    const unsigned int vertexBuffer = m_vertexBuffer, vertexArray = m_vertexArray;
    glthread::post(m_renderer, [this, framebuffer, depthBuffer, program, vertexBuffer, vertexArray]() {
        for (unsigned int& texture : m_glTextures)
            if (texture)
                glDeleteTextures(1, &texture);
        m_glTextures.clear();
        for (unsigned int& mask : m_glPaintMasks)
            if (mask)
                glDeleteTextures(1, &mask);
        m_glPaintMasks.clear();
        if (m_dummyPaintMask)
            glDeleteTextures(1, &m_dummyPaintMask);
        if (m_vinylAtlas)
            glDeleteTextures(1, &m_vinylAtlas);
        if (m_vinylDataTex)
            glDeleteTextures(1, &m_vinylDataTex);
        glDeleteSamplers(4, m_samplers);
        if (m_reflection)
            glDeleteTextures(1, &m_reflection);
        if (m_detailTexture)
            glDeleteTextures(1, &m_detailTexture);
        for (unsigned int texture : { m_mirrorCopy, m_mirrorDepth, m_soft.texture, m_mirrorSoft.texture, m_sky, m_postCopy, m_bright, m_postDepth, m_snowAtlas, m_leafAtlas, m_leafMask, m_shadowMask, m_blurHalf, m_postSmall, m_aoBlurred, m_lensMap, m_lightPost })
            if (texture)
                glDeleteTextures(1, &texture);
        for (unsigned int framebuffer : { m_menuFramebuffer, m_menuResolve })
            if (framebuffer)
                glDeleteFramebuffers(1, &framebuffer);
        for (unsigned int buffer : { m_menuColor, m_menuDepth })
            if (buffer)
                glDeleteRenderbuffers(1, &buffer);
        if (m_menuTexture)
            glDeleteTextures(1, &m_menuTexture);
        for (unsigned int texture : { m_smaaArea, m_smaaSearch, m_smaaEdges, m_smaaWeights, m_smaaResult })
            if (texture)
                glDeleteTextures(1, &texture);
        for (unsigned int smaaProgram : { m_smaaEdgeProgram, m_smaaWeightProgram, m_smaaBlendProgram })
            if (smaaProgram)
                glDeleteProgram(smaaProgram);
        if (m_postFramebuffer)
            glDeleteFramebuffers(1, &m_postFramebuffer);
        if (m_postSmallFramebuffer)
            glDeleteFramebuffers(1, &m_postSmallFramebuffer);
        if (m_depthFramebuffer)
            glDeleteFramebuffers(1, &m_depthFramebuffer);
        if (m_leafMaskFbo)
            glDeleteFramebuffers(1, &m_leafMaskFbo);
        if (m_postArray)
            glDeleteVertexArrays(1, &m_postArray);
        if (m_brightProgram)
            glDeleteProgram(m_brightProgram);
        if (m_shadowProgram)
            glDeleteProgram(m_shadowProgram);
        if (m_compositeProgram)
            glDeleteProgram(m_compositeProgram);
        if (m_aoBlurProgram)
            glDeleteProgram(m_aoBlurProgram);
        if (m_lensProgram)
            glDeleteProgram(m_lensProgram);
        if (m_lightPostProgram)
            glDeleteProgram(m_lightPostProgram);
        if (m_easuProgram)
            glDeleteProgram(m_easuProgram);
        if (m_leafProgram)
            glDeleteProgram(m_leafProgram);
        for (GpuModelMesh& mesh : m_glModelMeshes)
        {
            if (mesh.vbo)
                glDeleteBuffers(1, &mesh.vbo);
            if (mesh.ebo)
                glDeleteBuffers(1, &mesh.ebo);
        }
        m_glModelMeshes.clear();
        if (m_modelInstanceBuffer)
            glDeleteBuffers(1, &m_modelInstanceBuffer);
        if (m_modelVertexArray)
            glDeleteVertexArrays(1, &m_modelVertexArray);
        if (m_modelProgram)
            glDeleteProgram(m_modelProgram);
        if (m_modelProgramOpaque)
            glDeleteProgram(m_modelProgramOpaque);
        releaseBackdropResources();
        releaseWaterResources();
        glDeleteFramebuffers(1, &framebuffer);
        glDeleteRenderbuffers(1, &depthBuffer);
        glDeleteProgram(program);
        glDeleteBuffers(1, &vertexBuffer);
        glDeleteVertexArrays(1, &vertexArray);
    });
    glthread::finish();
    giveVertices(m_vertices);
}

/* The ground's grain: 256 x 256, tiling, around a mean of a half -- asphalt's
 * own speckle, a texel or two across, over a softer mottle of a few dozen.
 * Value noise on a wrapped lattice, so the tile has no seam; a fixed seed, so
 * every run looks the same. */
static std::vector<x86::reg8> grainTexels()
{
    const int size = 256;
    std::vector<float> sum(size * size, 0.0f);
    std::uint32_t seed = 0x9e3779b9u;
    auto next = [&seed]() {
        seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5;
        return float(seed & 0xffffff) / float(0xffffff);
    };
    struct Octave { int cell; float weight; };
    const Octave octaves[] = { { 1, 0.55f }, { 2, 0.25f }, { 8, 0.12f }, { 32, 0.08f } };
    for (const Octave& octave : octaves)
    {
        const int cells = size / octave.cell;
        std::vector<float> lattice(cells * cells);
        for (float& v : lattice)
            v = next();
        for (int y = 0; y < size; ++y)
            for (int x = 0; x < size; ++x)
            {
                const float fx = float(x) / octave.cell, fy = float(y) / octave.cell;
                const int x0 = int(fx) % cells, y0 = int(fy) % cells;
                const int x1 = (x0 + 1) % cells, y1 = (y0 + 1) % cells;
                float tx = fx - std::floor(fx), ty = fy - std::floor(fy);
                tx = tx * tx * (3 - 2 * tx);
                ty = ty * ty * (3 - 2 * ty);
                const float a = lattice[y0 * cells + x0], b = lattice[y0 * cells + x1];
                const float c = lattice[y1 * cells + x0], d = lattice[y1 * cells + x1];
                sum[y * size + x] += octave.weight * ((a + (b - a) * tx) + ((c + (d - c) * tx) - (a + (b - a) * tx)) * ty);
            }
    }
    double mean = 0, square = 0;
    for (float v : sum) { mean += v; square += double(v) * v; }
    mean /= sum.size();
    const double deviation = std::sqrt(square / sum.size() - mean * mean);
    std::vector<x86::reg8> texels(sum.size());
    for (std::size_t i = 0; i < sum.size(); ++i)
    {
        const double v = 0.5 + (sum[i] - mean) / deviation * 0.17;  // about +-0.5 at three deviations
        texels[i] = x86::reg8(std::lround(std::min(1.0, std::max(0.0, v)) * 255.0));
    }
    return texels;
}

void ThrashRenderer::initGl()
{
    loadGlFunctions();
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LEQUAL);
    glEnable(GL_BLEND);
    glGenVertexArrays(1, &m_vertexArray);
    glBindVertexArray(m_vertexArray);
    glGenBuffers(1, &m_vertexBuffer);
    glBindBuffer(GL_ARRAY_BUFFER, m_vertexBuffer);
    glGenVertexArrays(1, &m_modelVertexArray);
    glGenBuffers(1, &m_modelInstanceBuffer);
    glBindVertexArray(m_modelVertexArray);
    for (GLuint attr = 0; attr < 8; ++attr)
    {
        glEnableVertexAttribArray(attr);
        glVertexAttribDivisor(attr, attr >= 3 ? 1u : 0u);
    }
    glBindVertexArray(m_vertexArray);
    /* Port: the textures filtered as a GPU of now would.  The game hands every
     * texture over as one level -- the track, the cars, the sky, all of them --
     * so the Voodoo's own "nearest mipmap" had nothing to choose from and
     * everything far away was sampled from the full-size picture: the road's
     * markings broke into blocks towards the horizon and shimmered as the car
     * moved.  So the levels below are made here (upload, glGenerateMipmap), the
     * sampler blends between two of them (trilinear), and anisotropic
     * filtering keeps the road sharp where it is seen at a grazing angle --
     * NFS_ANISOTROPY, 8 by default, at most what the GPU offers; 1 for none.
     * NFS_TEXTURE_FILTER=0 is the Voodoo's way again.  Draws with a chroma key
     * filter by hand from the game's own levels only (the shader's u_levels),
     * so a cut-out edge never picks up a level made here. */
    const char* filter = SDL_getenv("NFS_TEXTURE_FILTER");
    m_makeMipmaps = !(filter && SDL_strcmp(filter, "0") == 0);
    float anisotropy = 1.0f;
    if (m_makeMipmaps)
    {
        const char* wanted = SDL_getenv("NFS_ANISOTROPY");
        anisotropy = wanted && *wanted ? float(SDL_atof(wanted)) : 8.0f;
        GLfloat most = 0.0f;
        while (glGetError() != GL_NO_ERROR) {}
        glGetFloatv(kMaxTextureMaxAnisotropy, &most);
        if (glGetError() != GL_NO_ERROR || most < 1.0f)
            most = 1.0f;
        anisotropy = SDL_max(1.0f, SDL_min(anisotropy, most));
        SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] textures: levels made for them, trilinear, %gx anisotropic (the GPU's most %g)",
                    double(anisotropy), double(most));
    }
    glGenSamplers(4, m_samplers);
    for (int i = 0; i < 4; ++i)
    {
        glSamplerParameteri(m_samplers[i], GL_TEXTURE_MIN_FILTER,
                            m_makeMipmaps ? GL_LINEAR_MIPMAP_LINEAR : GL_LINEAR_MIPMAP_NEAREST);
        glSamplerParameteri(m_samplers[i], GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glSamplerParameteri(m_samplers[i], GL_TEXTURE_WRAP_S, (i & 1) ? GL_REPEAT : GL_CLAMP_TO_EDGE);
        glSamplerParameteri(m_samplers[i], GL_TEXTURE_WRAP_T, (i & 2) ? GL_REPEAT : GL_CLAMP_TO_EDGE);
        if (anisotropy > 1.0f)
            glSamplerParameterf(m_samplers[i], kTextureMaxAnisotropy, anisotropy);
    }

    glGenRenderbuffers(1, &m_depthBuffer);
    glBindRenderbuffer(GL_RENDERBUFFER, m_depthBuffer);
    glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT16, m_renderer->m_width, m_renderer->m_height);
    glGenFramebuffers(1, &m_framebuffer);
    glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, m_depthBuffer);
    GLenum drawBuffers[1] = { GL_COLOR_ATTACHMENT0 };
    glDrawBuffers(1, drawBuffers);
    GLint depthBits = 0;
    glGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                          GL_FRAMEBUFFER_ATTACHMENT_DEPTH_SIZE, &depthBits);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    compileShaders(depthBits, (const char*)glGetString(GL_RENDERER));

    /* Port: grain on the road and the ground (NFS_ROAD_DETAIL, how much
     * lighter and darker it makes them: 0.35 by default, 0 for none).  The
     * track's textures are 1998's, a few texels to a stretch of road, and up
     * close the road was a smooth blur; a fine noise over them in their own
     * coordinates, eight to a texture, gives it a surface again.  Its mipmaps
     * average it to grey, so it fades by itself with distance and costs a
     * texture read where it is drawn. */
    const char* detail = SDL_getenv("NFS_ROAD_DETAIL");
    m_detailStrength = detail && *detail ? float(SDL_atof(detail)) : 0.35f;
    m_detailStrength = SDL_max(0.0f, SDL_min(m_detailStrength, 1.0f));
    if (m_detailStrength > 0.0f)
    {
        const std::vector<x86::reg8> grain = grainTexels();
        glGenTextures(1, &m_detailTexture);
        glBindTexture(GL_TEXTURE_2D, m_detailTexture);
        glTexStorage2D(GL_TEXTURE_2D, 9, GL_R8, 256, 256);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 256, 256, GL_RED, GL_UNSIGNED_BYTE, grain.data());
        glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
        glGenerateMipmap(GL_TEXTURE_2D);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT);
        glBindTexture(GL_TEXTURE_2D, 0);
        SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] grain on the road and the ground: %.2f", double(m_detailStrength));
    }
    /* Port: the rest of the world's grain (NFS_OBJECT_DETAIL, 0.3 by default,
     * 0 for none) -- the same noise as the road's, finer and fainter, on the
     * walls, buildings, grass and rocks, whose 64 x 64 pictures are stretched
     * as thin as the road's -- and the textures seen larger than they are
     * drawn bicubic (NFS_TEXTURE_SHARP, on; 0 for the GPU's bilinear). */
    const char* objects = SDL_getenv("NFS_OBJECT_DETAIL");
    m_surfaceStrength = objects && *objects ? float(SDL_atof(objects)) : 0.3f;
    m_surfaceStrength = m_detailTexture ? SDL_max(0.0f, SDL_min(m_surfaceStrength, 1.0f)) : 0.0f;
    /* And the cars' paint (NFS_CAR_SHINE, 1 by default, 0 for the game's own
     * reflection): see u_carShine in the shader. */
    const char* shine = SDL_getenv("NFS_CAR_SHINE");
    m_carShine = shine && *shine ? float(SDL_atof(shine)) : 1.0f;
    m_carShine = SDL_max(0.0f, SDL_min(m_carShine, 1.0f));
    /* The cars' paint (NFS_PAINT): gloss, the game's lacquer (the default),
     * chrome, matte or iridescent, for every car; see u_paint. */
    if (const char* paint = SDL_getenv("NFS_PAINT"))
    {
        if (SDL_strcasecmp(paint, "chrome") == 0)
            m_paint = 1;
        else if (SDL_strcasecmp(paint, "matte") == 0)
            m_paint = 2;
        else if (SDL_strcasecmp(paint, "iridescent") == 0)
            m_paint = 3;
        else if (SDL_strcasecmp(paint, "candy") == 0)
            m_paint = 4;
        else if (SDL_strcasecmp(paint, "pearl") == 0)
            m_paint = 5;
    }
    m_paintWanted = m_paint;
    /* The menus at the window's size, but at most so many lines (NFS_MENU_SMOOTH:
     * on is 1200, or a number; 0 or off for the game's 480).  On an Intel UHD the
     * car screen's frame took 12 ms at 1600 x 1200 and 23 at 2304 x 1728, of the
     * 25 there are at 40 frames a second (2026-12-26). */
    const char* menus = SDL_getenv("NFS_MENU_SMOOTH");
    const int menuLines = menus && *menus ? SDL_atoi(menus) : 1;
    const bool menusOff = menus && (SDL_strcasecmp(menus, "off") == 0 || SDL_strcmp(menus, "0") == 0);
    m_menuLines = menusOff ? 0 : menuLines >= 480 ? menuLines : 1200;
    const char* sharp = SDL_getenv("NFS_TEXTURE_SHARP");
    m_sharpen = !(sharp && SDL_strcmp(sharp, "0") == 0);
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                "[GFX] the world's grain %.2f; magnified textures %s; the cars' shine %.2f; their paint %s",
                double(m_surfaceStrength), m_sharpen ? "bicubic" : "bilinear", double(m_carShine),
                m_paint == 1 ? "chrome" : m_paint == 2 ? "matte" : m_paint == 3 ? "iridescent" : m_paint == 4 ? "candy" : m_paint == 5 ? "pearl" : "gloss");
    glUseProgram(m_program);
    glUniform1i(m_locations.detailTexture, 1);
    glUniform1f(m_locations.surface, 0.0f);
    glUniform1i(m_locations.sharpen, 0);
    glUniform1f(m_locations.carShine, 0.0f);
    glUniform1i(m_locations.paint, m_paint);
    glUniform1i(m_locations.paintPass, 0);
    glUniform1i(m_locations.vinyl, 0);
    glUniform1i(m_locations.vinylSymmetry, m_vinylSymmetry ? 1 : 0);
    glUniform3f(m_locations.vinylColor, m_vinylColor[0], m_vinylColor[1], m_vinylColor[2]);
    glUniform1i(m_locations.paintMask, 5);
    glUniform1i(m_locations.vinylAtlas, 6);
    glUniform1i(m_locations.vinylData, 7);
    glUniform1i(m_locations.vinylLayerCount, 0);
    glUniform1f(m_locations.haze, 0.0f);
    glUniform1i(m_locations.sky, 3);
    glUniform1f(m_locations.headlight, 0.0f);
    glUniform1f(m_locations.retro, 0.0f);
    glUniform1f(m_locations.glass, 0.0f);
    glUniform1f(m_locations.water, 0.0f);
    glUniform1i(m_locations.waterKind, water::None);
    glUniform1i(m_locations.waterFloor, 0);
    glUniform1i(m_locations.waterBed, water::kBedUnit);
    glUniform1i(m_locations.waterFlow, water::kFlowUnit);
    glUniform1f(m_locations.detailScale, 8.0f);
    glUniform1f(m_locations.detail, 0.0f);
    glUniform1i(m_locations.reflection, 2);
    glUniform1f(m_locations.wet, 0.0f);
    glUseProgram(0);
    {
        const x86::reg8 dummy[2] = { 0, 204 };
        glGenTextures(1, &m_dummyPaintMask);
        glBindTexture(GL_TEXTURE_2D, m_dummyPaintMask);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RG8, 1, 1, 0, GL_RG, GL_UNSIGNED_BYTE, dummy);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glBindTexture(GL_TEXTURE_2D, 0);
    }
    initPost();
}

static GLuint compileShader(GLenum type, const std::string& defines, const char* body)
{
    const GLchar* sources[3] = { g_preamble, defines.c_str(), body };
    const GLuint shader = glCreateShader(type);
    glShaderSource(shader, 3, sources, nullptr);
    glCompileShader(shader);
    GLint status = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &status);
    if (!status)
    {
        GLchar log[2048];
        GLsizei length = 0;
        glGetShaderInfoLog(shader, sizeof log, &length, log);
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] native THRASH shader: %s", log);
    }
    return shader;
}

void ThrashRenderer::compileShaders(int depthBits, const char* renderer)
{
    m_depth16 = needsDepthSteps(depthBits, renderer);
    const char* depth16 = SDL_getenv("NFS_DEPTH16");
    if (depth16 && SDL_strcmp(depth16, "0") == 0)
        m_depth16 = false;
    else if (depth16 && SDL_strcmp(depth16, "1") == 0)
        m_depth16 = true;
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] depth in %s (%d bits, %s)",
                m_depth16 ? "the Voodoo's 16-bit steps" : "the GPU's own precision", depthBits,
                renderer ? renderer : "?");

    const GLuint vertex = compileShader(GL_VERTEX_SHADER, "", g_vertexShader);
    const GLuint fragment = compileShader(GL_FRAGMENT_SHADER, m_depth16 ? "#define NFS_DEPTH16 1\n" : "",
                                          g_fragmentShader);
    m_program = glCreateProgram();
    glAttachShader(m_program, vertex);
    glAttachShader(m_program, fragment);
    glLinkProgram(m_program);
    GLint status = 0;
    glGetProgramiv(m_program, GL_LINK_STATUS, &status);
    if (!status)
    {
        GLchar log[2048];
        GLsizei length = 0;
        glGetProgramInfoLog(m_program, sizeof log, &length, log);
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] native THRASH program: %s", log);
    }
    glDeleteShader(vertex);
    glDeleteShader(fragment);

    m_locations.position = glGetAttribLocation(m_program, "g_position");
    m_locations.color = glGetAttribLocation(m_program, "g_color");
    m_locations.texCoord = glGetAttribLocation(m_program, "g_texCoord");
    m_locations.combine = glGetAttribLocation(m_program, "g_combine");
    m_locations.carPos = glGetAttribLocation(m_program, "g_carPos");
    // The leaves' depth (g_leafFragmentShader): the same corners, at the same places.
    {
        const GLuint leafVertex = compileShader(GL_VERTEX_SHADER, "", g_leafVertexShader);
        const GLuint leafFragment = compileShader(GL_FRAGMENT_SHADER, "", g_leafFragmentShader);
        m_leafProgram = glCreateProgram();
        glAttachShader(m_leafProgram, leafVertex);
        glAttachShader(m_leafProgram, leafFragment);
        if (m_locations.position >= 0)
            glBindAttribLocation(m_leafProgram, GLuint(m_locations.position), "g_position");
        if (m_locations.texCoord >= 0)
            glBindAttribLocation(m_leafProgram, GLuint(m_locations.texCoord), "g_texCoord");
        glLinkProgram(m_leafProgram);
        GLint linked = 0;
        glGetProgramiv(m_leafProgram, GL_LINK_STATUS, &linked);
        glDeleteShader(leafVertex);
        glDeleteShader(leafFragment);
        if (!linked)
        {
            GLchar log[2048];
            GLsizei length = 0;
            glGetProgramInfoLog(m_leafProgram, sizeof log, &length, log);
            SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] the leaves' depth program: %s", log);
            glDeleteProgram(m_leafProgram);
            m_leafProgram = 0;
        }
        else
        {
            m_leafTransform = glGetUniformLocation(m_leafProgram, "u_transform");
            m_leafProjScale = glGetUniformLocation(m_leafProgram, "u_projScale");
            m_leafProjCentre = glGetUniformLocation(m_leafProgram, "u_projCentre");
            m_leafLevel = glGetUniformLocation(m_leafProgram, "u_level");
            m_leafLiftAt = glGetUniformLocation(m_leafProgram, "u_lift");
            glUseProgram(m_leafProgram);
            glUniform1i(glGetUniformLocation(m_leafProgram, "u_texture"), 0);
        }
    }
    m_locations.transform = glGetUniformLocation(m_program, "u_transform");
    m_locations.fogW = glGetUniformLocation(m_program, "u_fogW");
    m_locations.fogTable = glGetUniformLocation(m_program, "u_fogTable");
    m_locations.fogColor = glGetUniformLocation(m_program, "u_fogColor");
    m_locations.alphaRef = glGetUniformLocation(m_program, "u_alphaRef");
    m_locations.depthCut = glGetUniformLocation(m_program, "u_depthCut");
    m_locations.chromaKey = glGetUniformLocation(m_program, "u_chromaKey");
    m_locations.chromaKeyColor = glGetUniformLocation(m_program, "u_chromaKeyBytes");
    m_locations.format = glGetUniformLocation(m_program, "u_format");
    m_locations.gamma = glGetUniformLocation(m_program, "u_gamma");
    m_locations.wrap = glGetUniformLocation(m_program, "u_wrap");
    m_locations.levels = glGetUniformLocation(m_program, "u_levels");
    m_locations.texture = glGetUniformLocation(m_program, "u_texture");
    m_locations.detail = glGetUniformLocation(m_program, "u_detail");
    m_locations.detailTexture = glGetUniformLocation(m_program, "u_detailTexture");
    m_locations.detailScale = glGetUniformLocation(m_program, "u_detailScale");
    m_locations.wet = glGetUniformLocation(m_program, "u_wet");
    m_locations.reflection = glGetUniformLocation(m_program, "u_reflection");
    m_locations.screen = glGetUniformLocation(m_program, "u_screen");
    m_locations.surface = glGetUniformLocation(m_program, "u_surface");
    m_locations.sharpen = glGetUniformLocation(m_program, "u_sharpen");
    m_locations.flat = glGetUniformLocation(m_program, "u_flat");
    m_locations.carShine = glGetUniformLocation(m_program, "u_carShine");
    m_locations.paint = glGetUniformLocation(m_program, "u_paint");
    m_locations.paintPass = glGetUniformLocation(m_program, "u_paintPass");
    m_locations.vinyl = glGetUniformLocation(m_program, "u_vinyl");
    m_locations.vinylSymmetry = glGetUniformLocation(m_program, "u_vinylSymmetry");
    m_locations.vinylColor = glGetUniformLocation(m_program, "u_vinylColor");
    m_locations.paintMask = glGetUniformLocation(m_program, "u_paintMask");
    m_locations.vinylAtlas = glGetUniformLocation(m_program, "u_vinylAtlas");
    m_locations.vinylData = glGetUniformLocation(m_program, "u_vinylData");
    m_locations.vinylLayerCount = glGetUniformLocation(m_program, "u_vinylLayerCount");
    if (const char* vt = SDL_getenv("NFS_VINYLS_TRACE"); vt && *vt && SDL_strcmp(vt, "0") != 0)
        SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                    "[VINYL] shader locs carPos=%d vinyl=%d vinylColor=%d paintMask=%d atlas=%d layerCount=%d data=%d",
                    m_locations.carPos, m_locations.vinyl, m_locations.vinylColor, m_locations.paintMask,
                    m_locations.vinylAtlas, m_locations.vinylLayerCount, m_locations.vinylData);
    m_locations.nightLift = glGetUniformLocation(m_program, "u_nightLift");
    m_locations.haze = glGetUniformLocation(m_program, "u_haze");
    m_locations.headlight = glGetUniformLocation(m_program, "u_headlight");
    m_locations.headOrigin = glGetUniformLocation(m_program, "u_headOrigin");
    m_locations.headDir = glGetUniformLocation(m_program, "u_headDir");
    m_locations.headUp = glGetUniformLocation(m_program, "u_headUp");
    m_locations.retro = glGetUniformLocation(m_program, "u_retro");
    m_locations.glass = glGetUniformLocation(m_program, "u_glass");
    m_locations.water = glGetUniformLocation(m_program, "u_water");
    m_locations.waterKind = glGetUniformLocation(m_program, "u_waterKind");
    m_locations.waterFloor = glGetUniformLocation(m_program, "u_waterFloor");
    m_locations.waterEye = glGetUniformLocation(m_program, "u_waterEye");
    m_locations.mistCount = glGetUniformLocation(m_program, "u_mistCount");
    m_locations.mists = glGetUniformLocation(m_program, "u_mists");
    m_locations.mistTurns = glGetUniformLocation(m_program, "u_mistTurns");
    m_locations.waterAxes[0] = glGetUniformLocation(m_program, "u_waterAxes[0]");
    m_locations.waterAxes[1] = glGetUniformLocation(m_program, "u_waterAxes[1]");
    m_locations.waterAxes[2] = glGetUniformLocation(m_program, "u_waterAxes[2]");
    m_locations.wakeCount = glGetUniformLocation(m_program, "u_wakeCount");
    m_locations.wakeBox = glGetUniformLocation(m_program, "u_wakeBox");
    m_locations.wakes = glGetUniformLocation(m_program, "u_wakes");
    m_locations.waterBed = glGetUniformLocation(m_program, "u_waterBed");
    m_locations.waterFlow = glGetUniformLocation(m_program, "u_waterFlow");
    m_locations.waterTime = glGetUniformLocation(m_program, "u_waterTime");
    m_locations.waterSun = glGetUniformLocation(m_program, "u_waterSun");
    m_locations.mirrored = glGetUniformLocation(m_program, "u_mirrored");
    m_locations.projection = glGetUniformLocation(m_program, "u_projScale");
    m_locations.projCentre = glGetUniformLocation(m_program, "u_projCentre");
    m_locations.level = glGetUniformLocation(m_program, "u_level");
    m_locations.heightFog = glGetUniformLocation(m_program, "u_heightFog");
    m_locations.sky = glGetUniformLocation(m_program, "u_sky");
    m_locations.leafMask = glGetUniformLocation(m_program, "u_leafMask");
    m_locations.leafMaskOn = glGetUniformLocation(m_program, "u_leafMaskOn");
    glUseProgram(m_program);
    glUniform1i(m_locations.texture, 0);
    glUniform1i(m_locations.leafMask, 4);
    glUniform1i(m_locations.leafMaskOn, 0);
    float w[64];
    fogW(w);
    glUniform1fv(m_locations.fogW, 64, w);
    glUseProgram(0);
    compileModelShaders(false);
    compileModelShaders(true);
    initBackdropProgram();
    linkSeaProgram(compileShader(GL_VERTEX_SHADER, "", seaVertexShader()), compileShader(GL_FRAGMENT_SHADER, "", seaFragmentShader()));
}

// A frame with water: the last one is kept for it a while.
void ThrashRenderer::noteWaterDrawn()
{
    m_waterDrawn = water::kKeepFrames;
}

void ThrashRenderer::initBackdropProgram()
{
    if (m_backdropProgram)
        return;
    const GLuint vertex = compileShader(GL_VERTEX_SHADER, "", g_backdropVertexShader);
    const GLuint fragment = compileShader(GL_FRAGMENT_SHADER, "", g_backdropFragmentShader);
    m_backdropProgram = glCreateProgram();
    glAttachShader(m_backdropProgram, vertex);
    glAttachShader(m_backdropProgram, fragment);
    glLinkProgram(m_backdropProgram);
    GLint status = 0;
    glGetProgramiv(m_backdropProgram, GL_LINK_STATUS, &status);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    if (!status)
    {
        GLchar log[2048];
        GLsizei length = 0;
        glGetProgramInfoLog(m_backdropProgram, sizeof log, &length, log);
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] backdrop program: %s", log);
        glDeleteProgram(m_backdropProgram);
        m_backdropProgram = 0;
        return;
    }
    glGenVertexArrays(1, &m_backdropArray);
    m_backdropLoc.frameSize = glGetUniformLocation(m_backdropProgram, "u_frameSize");
    m_backdropLoc.viewProj = glGetUniformLocation(m_backdropProgram, "u_viewProj");
    m_backdropLoc.camRow0 = glGetUniformLocation(m_backdropProgram, "u_camRow0");
    m_backdropLoc.camRow1 = glGetUniformLocation(m_backdropProgram, "u_camRow1");
    m_backdropLoc.camRow2 = glGetUniformLocation(m_backdropProgram, "u_camRow2");
    m_backdropLoc.camMove = glGetUniformLocation(m_backdropProgram, "u_camMove");
    m_backdropLoc.trackCenter = glGetUniformLocation(m_backdropProgram, "u_trackCenter");
    m_backdropLoc.trackRadius = glGetUniformLocation(m_backdropProgram, "u_trackRadius");
    m_backdropLoc.hrzRadius = glGetUniformLocation(m_backdropProgram, "u_hrzRadius");
    m_backdropLoc.hrzTop = glGetUniformLocation(m_backdropProgram, "u_hrzTop");
    m_backdropLoc.hrzBottom = glGetUniformLocation(m_backdropProgram, "u_hrzBottom");
    m_backdropLoc.hrzRotTurn = glGetUniformLocation(m_backdropProgram, "u_hrzRotTurn");
    m_backdropLoc.layerRadii = glGetUniformLocation(m_backdropProgram, "u_layerRadii");
    m_backdropLoc.layerHaze = glGetUniformLocation(m_backdropProgram, "u_layerHaze");
    m_backdropLoc.layerVertOffset = glGetUniformLocation(m_backdropProgram, "u_layerVertOffset");
    m_backdropLoc.layerCount = glGetUniformLocation(m_backdropProgram, "u_layerCount");
    m_backdropLoc.lightDir = glGetUniformLocation(m_backdropProgram, "u_lightDir");
    m_backdropLoc.sunColor = glGetUniformLocation(m_backdropProgram, "u_sunColor");
    m_backdropLoc.ambientColor = glGetUniformLocation(m_backdropProgram, "u_ambientColor");
    m_backdropLoc.horizonSun = glGetUniformLocation(m_backdropProgram, "u_horizonSun");
    m_backdropLoc.horizonSide = glGetUniformLocation(m_backdropProgram, "u_horizonSide");
    m_backdropLoc.horizonOpp = glGetUniformLocation(m_backdropProgram, "u_horizonOpp");
    m_backdropLoc.earthColor = glGetUniformLocation(m_backdropProgram, "u_earthColor");
    m_backdropLoc.rimColor = glGetUniformLocation(m_backdropProgram, "u_rimColor");
    m_backdropLoc.rimStrength = glGetUniformLocation(m_backdropProgram, "u_rimStrength");
    m_backdropLoc.fogDensity = glGetUniformLocation(m_backdropProgram, "u_fogDensity");
    m_backdropLoc.emissiveStrength = glGetUniformLocation(m_backdropProgram, "u_emissiveStrength");
    m_backdropLoc.emissiveWeight = glGetUniformLocation(m_backdropProgram, "u_emissiveWeight");
    m_backdropLoc.layerColor[0] = glGetUniformLocation(m_backdropProgram, "u_layerColor0");
    m_backdropLoc.layerColor[1] = glGetUniformLocation(m_backdropProgram, "u_layerColor1");
    m_backdropLoc.layerColor[2] = glGetUniformLocation(m_backdropProgram, "u_layerColor2");
    m_backdropLoc.layerNormal[0] = glGetUniformLocation(m_backdropProgram, "u_layerNormal0");
    m_backdropLoc.layerNormal[1] = glGetUniformLocation(m_backdropProgram, "u_layerNormal1");
    m_backdropLoc.layerNormal[2] = glGetUniformLocation(m_backdropProgram, "u_layerNormal2");
    m_backdropLoc.emissive[0] = glGetUniformLocation(m_backdropProgram, "u_emissive0");
    m_backdropLoc.emissive[1] = glGetUniformLocation(m_backdropProgram, "u_emissive1");
    m_backdropLoc.emissive[2] = glGetUniformLocation(m_backdropProgram, "u_emissive2");
    glUseProgram(m_backdropProgram);
    glUniform1i(m_backdropLoc.layerColor[0], 0);
    glUniform1i(m_backdropLoc.layerColor[1], 1);
    glUniform1i(m_backdropLoc.layerColor[2], 2);
    glUniform1i(m_backdropLoc.layerNormal[0], 3);
    glUniform1i(m_backdropLoc.layerNormal[1], 4);
    glUniform1i(m_backdropLoc.layerNormal[2], 5);
    glUniform1i(m_backdropLoc.emissive[0], 6);
    glUniform1i(m_backdropLoc.emissive[1], 7);
    glUniform1i(m_backdropLoc.emissive[2], 8);
    glUseProgram(0);
}

void ThrashRenderer::releaseBackdropResources()
{
    for (int k = 0; k < 3; ++k)
    {
        if (m_backdropColorTex[k])
        {
            glDeleteTextures(1, &m_backdropColorTex[k]);
            m_backdropColorTex[k] = 0;
        }
        if (m_backdropNormalTex[k])
        {
            glDeleteTextures(1, &m_backdropNormalTex[k]);
            m_backdropNormalTex[k] = 0;
        }
        if (m_backdropEmissiveTex[k])
        {
            glDeleteTextures(1, &m_backdropEmissiveTex[k]);
            m_backdropEmissiveTex[k] = 0;
        }
        m_backdropHasEmissive[k] = false;
    }
    m_backdropTrackId = -1;
    m_backdropLayerCount = 0;
    m_backdropLoadFailed = false;
    if (m_backdropArray)
    {
        glDeleteVertexArrays(1, &m_backdropArray);
        m_backdropArray = 0;
    }
    if (m_backdropProgram)
    {
        glDeleteProgram(m_backdropProgram);
        m_backdropProgram = 0;
    }
}

static unsigned int uploadBackdropPng(const std::string& path, bool required)
{
    SDL_Surface* loaded = SDL_LoadPNG(path.c_str());
    if (!loaded)
    {
        if (required)
            SDL_LogWarn(SDL_LOG_CATEGORY_RENDER, "[GFX] backdrop missing %s: %s", path.c_str(), SDL_GetError());
        return 0;
    }
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
    SDL_DestroySurface(loaded);
    if (!rgba)
        return 0;
    std::vector<x86::reg8> pixels(std::size_t(rgba->w) * std::size_t(rgba->h) * 4);
    for (int y = 0; y < rgba->h; ++y)
        std::memcpy(pixels.data() + std::size_t(y) * std::size_t(rgba->w) * 4,
                    static_cast<const x86::reg8*>(rgba->pixels) + std::size_t(y) * std::size_t(rgba->pitch),
                    std::size_t(rgba->w) * 4);
    const int w = rgba->w;
    const int h = rgba->h;
    SDL_DestroySurface(rgba);
    unsigned int tex = 0;
    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data());
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    glGenerateMipmap(GL_TEXTURE_2D);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    float maxAniso = 1.0f;
    glGetFloatv(kMaxTextureMaxAnisotropy, &maxAniso);
    if (maxAniso > 1.0f)
        glTexParameterf(GL_TEXTURE_2D, kTextureMaxAnisotropy, std::min(maxAniso, 8.0f));
    glBindTexture(GL_TEXTURE_2D, 0);
    return tex;
}

void ThrashRenderer::ensureBackdropTextures(int trackId)
{
    if (m_backdropTrackId == trackId && !m_backdropLoadFailed)
        return;
    if (m_backdropTrackId == trackId && m_backdropLoadFailed)
        return;
    for (int k = 0; k < 3; ++k)
    {
        if (m_backdropColorTex[k])
        {
            glDeleteTextures(1, &m_backdropColorTex[k]);
            m_backdropColorTex[k] = 0;
        }
        if (m_backdropNormalTex[k])
        {
            glDeleteTextures(1, &m_backdropNormalTex[k]);
            m_backdropNormalTex[k] = 0;
        }
        if (m_backdropEmissiveTex[k])
        {
            glDeleteTextures(1, &m_backdropEmissiveTex[k]);
            m_backdropEmissiveTex[k] = 0;
        }
        m_backdropHasEmissive[k] = false;
    }
    m_backdropTrackId = trackId;
    m_backdropLayerCount = 0;
    m_backdropLoadFailed = false;
    const char* base = SDL_GetBasePath();
    if (!base)
    {
        m_backdropLoadFailed = true;
        return;
    }
    char prefix[64];
    SDL_snprintf(prefix, sizeof prefix, "assets/backdrops/trk%03d_", trackId);
    const std::string stem = std::string(base) + prefix;
    for (int k = 0; k < 3; ++k)
    {
        m_backdropColorTex[k] = uploadBackdropPng(stem + "layer" + std::to_string(k) + ".png", k == 0);
        m_backdropNormalTex[k] = uploadBackdropPng(stem + "layer" + std::to_string(k) + "_nrm.png", k == 0);
        if (!m_backdropColorTex[k] || !m_backdropNormalTex[k])
        {
            if (m_backdropColorTex[k]) { glDeleteTextures(1, &m_backdropColorTex[k]); m_backdropColorTex[k] = 0; }
            if (m_backdropNormalTex[k]) { glDeleteTextures(1, &m_backdropNormalTex[k]); m_backdropNormalTex[k] = 0; }
            break;
        }
        m_backdropLayerCount = k + 1;
    }
    if (m_backdropLayerCount == 0)
    {
        m_backdropLoadFailed = true;
        return;
    }
    const unsigned int sharedEm = uploadBackdropPng(stem + "emissive.png", false);
    bool anyEm = sharedEm != 0;
    for (int k = 0; k < 3; ++k)
    {
        const unsigned int layerEm = uploadBackdropPng(stem + "layer" + std::to_string(k) + "_em.png", false);
        if (layerEm)
        {
            m_backdropEmissiveTex[k] = layerEm;
            m_backdropHasEmissive[k] = true;
            anyEm = true;
        }
        else if (sharedEm)
        {
            m_backdropEmissiveTex[k] = sharedEm;
            m_backdropHasEmissive[k] = true;
        }
    }
    // Wait: avoid double-delete when sharedEm is reused; only load sharedEm per slot when missing!
    if (sharedEm)
    {
        bool usedShared = false;
        for (int k = 0; k < 3; ++k)
            if (m_backdropEmissiveTex[k] == sharedEm)
            {
                if (usedShared)
                    m_backdropEmissiveTex[k] = uploadBackdropPng(stem + "emissive.png", false);
                else
                    usedShared = true;
            }
        if (!usedShared)
            glDeleteTextures(1, &sharedEm);
    }
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] backdrop loaded for trk%03d (layers=%d, emissive=%s)",
                trackId, m_backdropLayerCount, anyEm ? "yes" : "no");
}

void ThrashRenderer::drawBackdrop(const BackdropPass& pass)
{
    flush();
    BackdropPass copy = pass;
    copy.afterBatch = x86::reg32(m_batches.size());
    copy.clipMinX = m_clipMinX;
    copy.clipMinY = m_clipMinY;
    copy.clipMaxX = m_clipMaxX;
    copy.clipMaxY = m_clipMaxY;
    m_backdropPasses.push_back(copy);
}

void ThrashRenderer::drawOverlayInFrame(std::shared_ptr<const Overlay> overlay, int layer)
{
    if (!overlay || layer < 0 || layer >= OverlayLayerCount)
        return;
    flush();
    InFrameOverlay here;
    here.afterBatch = x86::reg32(m_batches.size());
    here.layer = layer;
    here.overlay = std::move(overlay);
    m_inFrameOverlays.push_back(std::move(here));
}

void ThrashRenderer::drawBackdropPass(const ThrashDraw& draw, const BackdropPass& pass, int targetW, int targetH,
                                      float sx, float sy)
{
    if (!m_backdropProgram || !m_backdropArray || pass.trackId < 0)
        return;
    if (pass.proj[0] == 0.0f || pass.proj[1] == 0.0f)
        return;
    ensureBackdropTextures(pass.trackId);
    if (m_backdropLoadFailed)
        return;
    if (!m_sceneDrawn)
        m_skyDrawn = true;

    glUseProgram(m_backdropProgram);
    glBindVertexArray(m_backdropArray);
    glUniform2f(m_backdropLoc.frameSize, float(draw.width), float(draw.height));
    glUniform4f(m_backdropLoc.viewProj, pass.proj[0], pass.proj[1], pass.proj[2], pass.proj[3]);
    glUniform3f(m_backdropLoc.camRow0, pass.matrix[0], pass.matrix[1], pass.matrix[2]);
    glUniform3f(m_backdropLoc.camRow1, pass.matrix[3], pass.matrix[4], pass.matrix[5]);
    glUniform3f(m_backdropLoc.camRow2, pass.matrix[6], pass.matrix[7], pass.matrix[8]);
    glUniform3f(m_backdropLoc.camMove, pass.move[0], pass.move[1], pass.move[2]);
    glUniform3f(m_backdropLoc.trackCenter, pass.trackCenter[0], pass.trackCenter[1], pass.trackCenter[2]);
    glUniform1f(m_backdropLoc.trackRadius, pass.trackRadius);
    glUniform1f(m_backdropLoc.hrzRadius, pass.hrzRadius);
    glUniform1f(m_backdropLoc.hrzTop, pass.hrzTop);
    glUniform1f(m_backdropLoc.hrzBottom, pass.hrzBottom);
    glUniform1f(m_backdropLoc.hrzRotTurn, pass.hrzRotTurn);
    glUniform1fv(m_backdropLoc.layerRadii, 3, pass.layerRadii);
    glUniform1fv(m_backdropLoc.layerHaze, 3, pass.layerHaze);
    glUniform1fv(m_backdropLoc.layerVertOffset, 3, pass.layerVertOffset);
    glUniform1i(m_backdropLoc.layerCount, m_backdropLayerCount);
    glUniform3f(m_backdropLoc.lightDir, pass.lightDir[0], pass.lightDir[1], pass.lightDir[2]);
    glUniform3f(m_backdropLoc.sunColor, pass.sunColor[0], pass.sunColor[1], pass.sunColor[2]);
    glUniform3f(m_backdropLoc.ambientColor, pass.ambientColor[0], pass.ambientColor[1], pass.ambientColor[2]);
    glUniform3f(m_backdropLoc.horizonSun, pass.horizonSun[0], pass.horizonSun[1], pass.horizonSun[2]);
    glUniform3f(m_backdropLoc.horizonSide, pass.horizonSide[0], pass.horizonSide[1], pass.horizonSide[2]);
    glUniform3f(m_backdropLoc.horizonOpp, pass.horizonOpp[0], pass.horizonOpp[1], pass.horizonOpp[2]);
    glUniform3f(m_backdropLoc.earthColor, pass.earthColor[0], pass.earthColor[1], pass.earthColor[2]);
    glUniform3f(m_backdropLoc.rimColor, pass.rimColor[0], pass.rimColor[1], pass.rimColor[2]);
    glUniform1f(m_backdropLoc.rimStrength, pass.rimStrength);
    glUniform1f(m_backdropLoc.fogDensity, pass.fogDensity);
    glUniform1f(m_backdropLoc.emissiveStrength, pass.emissiveStrength);
    const float emW[3] = {
        (m_backdropHasEmissive[0] && (pass.emissiveLayerMask & 1)) ? 1.0f : 0.0f,
        (m_backdropHasEmissive[1] && (pass.emissiveLayerMask & 2)) ? 1.0f : 0.0f,
        (m_backdropHasEmissive[2] && (pass.emissiveLayerMask & 4)) ? 1.0f : 0.0f,
    };
    glUniform1fv(m_backdropLoc.emissiveWeight, 3, emW);

    for (int k = 0; k < 3; ++k)
    {
        glActiveTexture(GL_TEXTURE0 + k);
        glBindSampler(GLuint(k), 0);
        glBindTexture(GL_TEXTURE_2D, m_backdropColorTex[k]);
        glActiveTexture(GL_TEXTURE3 + k);
        glBindSampler(GLuint(3 + k), 0);
        glBindTexture(GL_TEXTURE_2D, m_backdropNormalTex[k]);
        glActiveTexture(GL_TEXTURE6 + k);
        glBindSampler(GLuint(6 + k), 0);
        glBindTexture(GL_TEXTURE_2D, m_backdropHasEmissive[k] ? m_backdropEmissiveTex[k] : 0);
    }

    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    glDisable(GL_CULL_FACE);
    glEnable(GL_BLEND);
    glBlendFuncSeparate(GL_ONE, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    if (pass.clipMaxX > pass.clipMinX && pass.clipMaxY > pass.clipMinY)
    {
        glEnable(GL_SCISSOR_TEST);
        const int x0 = int(std::floor(float(pass.clipMinX) * sx));
        const int y0 = int(std::floor(float(pass.clipMinY) * sy));
        const int x1 = int(std::ceil(float(pass.clipMaxX) * sx));
        const int y1 = int(std::ceil(float(pass.clipMaxY) * sy));
        glScissor(x0, y0, x1 - x0, y1 - y0);
    }
    else
    {
        glDisable(GL_SCISSOR_TEST);
    }
    glDrawArrays(GL_TRIANGLES, 0, 3);
    // If a fogged cloud batch captured u_sky before the backdrop drew, refresh it now.
    if (!m_hudBegun && m_skyTaken && m_haze > 0.0f)
        takeSky(targetW, targetH);

    // Restore texture units expected by m_program.
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, m_detailTexture);
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D, m_reflectionValid && m_reflectionW == targetW && m_reflectionH == targetH ? m_reflection : 0);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, m_sky);
    glActiveTexture(GL_TEXTURE4);
    glBindTexture(GL_TEXTURE_2D, m_leafMaskHasData && m_leafMaskW == targetW && m_leafMaskH == targetH ? m_leafMask : 0);
    glActiveTexture(GL_TEXTURE5);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE6);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE7);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE8);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    glBindVertexArray(m_vertexArray);
    glUseProgram(m_program);
}

void ThrashRenderer::compileModelShaders(bool opaque)
{
    const GLuint vertex = compileShader(GL_VERTEX_SHADER, "", g_modelVertexShader);
    const GLuint fragment = compileShader(GL_FRAGMENT_SHADER, std::string(m_depth16 ? "#define NFS_DEPTH16 1\n" : "")
                                          + (opaque ? "#define NFS_OPAQUE 1\n" : ""), g_modelFragmentShader);
    unsigned int& program = opaque ? m_modelProgramOpaque : m_modelProgram;
    ModelLocations& at = opaque ? m_modelLocationsOpaque : m_modelLocations;
    program = glCreateProgram();
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    glLinkProgram(program);
    GLint status = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &status);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    if (!status)
    {
        GLchar log[2048];
        GLsizei length = 0;
        glGetProgramInfoLog(program, sizeof log, &length, log);
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] instanced model program: %s", log);
        glDeleteProgram(program);
        program = 0;
        return;
    }
    at.frameSize = glGetUniformLocation(program, "u_frameSize");
    at.viewProj = glGetUniformLocation(program, "u_viewProj");
    at.fogW = glGetUniformLocation(program, "u_fogW");
    at.fogTable = glGetUniformLocation(program, "u_fogTable");
    at.fogColor = glGetUniformLocation(program, "u_fogColor");
    at.fogged = glGetUniformLocation(program, "u_fogged");
    at.alphaRef = glGetUniformLocation(program, "u_alphaRef");
    at.gamma = glGetUniformLocation(program, "u_gamma");
    at.screen = glGetUniformLocation(program, "u_screen");
    at.texture = glGetUniformLocation(program, "u_texture");
    at.detailTexture = glGetUniformLocation(program, "u_detailTexture");
    at.surface = glGetUniformLocation(program, "u_surface");
    at.sky = glGetUniformLocation(program, "u_sky");
    at.haze = glGetUniformLocation(program, "u_haze");
    at.headlight = glGetUniformLocation(program, "u_headlight");
    at.headOrigin = glGetUniformLocation(program, "u_headOrigin");
    at.headDir = glGetUniformLocation(program, "u_headDir");
    at.headUp = glGetUniformLocation(program, "u_headUp");
    at.projScale = glGetUniformLocation(program, "u_projScale");
    at.projCentre = glGetUniformLocation(program, "u_projCentre");
    at.level = glGetUniformLocation(program, "u_level");
    at.heightFog = glGetUniformLocation(program, "u_heightFog");
    at.nightLift = glGetUniformLocation(program, "u_nightLift");
    at.land = glGetUniformLocation(program, "u_land");
    at.glow = glGetUniformLocation(program, "u_glow");
    at.flow = glGetUniformLocation(program, "u_flow");
    at.ground = glGetUniformLocation(program, "u_ground");
    at.mistCount = glGetUniformLocation(program, "u_mistCount");
    at.mists = glGetUniformLocation(program, "u_mists");
    at.mistTurns = glGetUniformLocation(program, "u_mistTurns");
    at.eye = glGetUniformLocation(program, "u_eye");
    at.axes[0] = glGetUniformLocation(program, "u_axes[0]");
    at.axes[1] = glGetUniformLocation(program, "u_axes[1]");
    at.axes[2] = glGetUniformLocation(program, "u_axes[2]");
    glUseProgram(program);
    glUniform1i(at.texture, 0);
    glUniform1i(at.detailTexture, 1);
    glUniform1i(at.sky, 3);
    glUniform1i(at.ground, 2);
    float w[64];
    fogW(w);
    glUniform1fv(at.fogW, 64, w);
    glUseProgram(0);
}

void ThrashRenderer::clear(x86::reg32 color)
{
    const x86::reg32 clipMinX = m_clipMinX, clipMinY = m_clipMinY, clipMaxX = m_clipMaxX, clipMaxY = m_clipMaxY;
    glthread::post(m_renderer, [this, color, clipMinX, clipMinY, clipMaxX, clipMaxY]() {
        clearFrame(color, clipMinX, clipMinY, clipMaxX, clipMaxY);
    });
}

/* Only the clip window is cleared, as on the Voodoo: the rear-view mirror is
 * drawn by clearing its rectangle and drawing the view behind into it. */
void ThrashRenderer::clearFrame(x86::reg32 color, x86::reg32 clipMinX, x86::reg32 clipMinY,
                                x86::reg32 clipMaxX, x86::reg32 clipMaxY)
{
    glDepthMask(true);
    glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
    if (clipMaxX > clipMinX && clipMaxY > clipMinY)
    {
        glEnable(GL_SCISSOR_TEST);
        glScissor(clipMinX, clipMinY, clipMaxX - clipMinX, clipMaxY - clipMinY);
    }
    else
    {
        glDisable(GL_SCISSOR_TEST);
    }
    glClearColor(float(color >> 16 & 0xff) / 255.0f, float(color >> 8 & 0xff) / 255.0f,
                 float(color & 0xff) / 255.0f, 0.0f);
    glClearDepth(1.0);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    /* The scaled world's target (NFS_RENDER_SCALE) cleared with the frame
     * until the HUD begins -- its clip window in its own pixels -- so the
     * world drawn into it starts as the frame's does. */
    if (m_sceneFramebuffer && !m_hudBegun)
    {
        glBindFramebuffer(GL_FRAMEBUFFER, m_sceneFramebuffer);
        if (clipMaxX > clipMinX && clipMaxY > clipMinY)
        {
            const float sx = float(m_sceneW) / float(SDL_max(m_renderer->m_width, 1));
            const float sy = float(m_sceneH) / float(SDL_max(m_renderer->m_height, 1));
            const int x0 = int(std::floor(float(clipMinX) * sx)), y0 = int(std::floor(float(clipMinY) * sy));
            const int x1 = int(std::ceil(float(clipMaxX) * sx)), y1 = int(std::ceil(float(clipMaxY) * sy));
            glScissor(x0, y0, x1 - x0, y1 - y0);
        }
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    }
    // The menus' own target likewise, while their picture is in it.
    if (m_menuPicture)
    {
        glBindFramebuffer(GL_FRAMEBUFFER, m_menuFramebuffer);
        if (clipMaxX > clipMinX && clipMaxY > clipMinY)
        {
            const float sx = float(m_menuW) / float(SDL_max(m_renderer->m_width, 1));
            const float sy = float(m_menuH) / float(SDL_max(m_renderer->m_height, 1));
            const int x0 = int(std::floor(float(clipMinX) * sx)), y0 = int(std::floor(float(clipMinY) * sy));
            const int x1 = int(std::ceil(float(clipMaxX) * sx)), y1 = int(std::ceil(float(clipMaxY) * sy));
            glScissor(x0, y0, x1 - x0, y1 - y0);
        }
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    }
    glDisable(GL_SCISSOR_TEST);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    if (!m_hudBegun && !(clipMaxX > clipMinX && clipMaxY > clipMinY))
        m_leafMaskHasData = false;
}

bool traceFrameInteresting = false;
x86::reg32 traceFrameNumber = 0;

/* NFS_CAR_SHADOW, beside the other switches (below). */
static bool carShadowSetting();

/* NFS_TEXTURE_DUMP: the pictures of the sprites drawn over the view, saved
 * where the trace is -- <dir>/tex-<index>.bmp, and each line appended to
 * <dir>/trace.txt, so that a run says which picture is the one covering the
 * view: the alpha laid over a mid grey, so a black picture with a shape in its
 * alpha shows the shape.  Nothing without the switch. */
static const char* dumpDirectory()
{
    static const char* directory = SDL_getenv("NFS_TEXTURE_DUMP");
    return directory && *directory ? directory : nullptr;
}

void appendTraceLine(const char* tag, const char* text)
{
    const char* directory = dumpDirectory();
    if (!directory)
        return;
    char path[512];
    SDL_snprintf(path, sizeof path, "%s/trace.txt", directory);
    if (SDL_IOStream* io = SDL_IOFromFile(path, "ab"))
    {
        char line[400];
        const int length = SDL_snprintf(line, sizeof line, "[%s] %s\n", tag, text);
        SDL_WriteIO(io, line, size_t(SDL_max(length, 0)));
        SDL_CloseIO(io);
    }
}

/* One texture, as a BMP: its RGB over mid grey by its alpha, upside down and
 * bottom up as a BMP has it. */
void dumpTexture(x86::reg32 index, GLuint name)
{
    const char* directory = dumpDirectory();
    if (!directory || !name)
        return;
    static std::vector<x86::reg32> done;
    if (std::find(done.begin(), done.end(), index) != done.end())
        return;
    GLint wide = 0, high = 0;
    glBindTexture(GL_TEXTURE_2D, name);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, &wide);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, &high);
    if (wide <= 0 || high <= 0 || wide > 1024 || high > 1024)
        return;
    done.push_back(index);
    SDL_Log("[SPRITE-QUAD] tex %08x is %dx%d: dumped to %s", unsigned(index), int(wide), int(high), directory);
    std::vector<unsigned char> texels(size_t(wide) * size_t(high) * 4);
    glGetTexImage(GL_TEXTURE_2D, 0, GL_RGBA, GL_UNSIGNED_BYTE, texels.data());
    const size_t rowLen = size_t(wide) * 3, padded = (rowLen + 3) & ~size_t(3);
    std::vector<unsigned char> rows(padded * size_t(high));
    for (int y = 0; y < high; ++y)
    {
        const unsigned char* from = &texels[size_t(y) * size_t(wide) * 4];
        unsigned char* to = &rows[size_t(high - 1 - y) * padded];
        for (int x = 0; x < wide; ++x)
        {
            const float a = from[x * 4 + 3] / 255.0f;
            for (int c = 0; c < 3; ++c)
                to[x * 3 + c] = static_cast<unsigned char>(SDL_min(255.0f, from[x * 4 + c] * a + 128.0f * (1.0f - a)));
        }
    }
    char path[512];
    SDL_snprintf(path, sizeof path, "%s/tex-%08x.bmp", directory, unsigned(index));
    if (SDL_IOStream* io = SDL_IOFromFile(path, "wb"))
    {
        Uint8 header[54] = {0};
        header[0] = 'B'; header[1] = 'M';
        const Uint32 dataSize = Uint32(padded * size_t(high)), fileSize = 54 + dataSize, offset = 54, dibSize = 40;
        const Sint32 w32 = wide, h32 = high;
        const Uint16 planes = 1, bpp = 24;
        SDL_memcpy(header + 2, &fileSize, 4);
        SDL_memcpy(header + 10, &offset, 4);
        SDL_memcpy(header + 14, &dibSize, 4);
        SDL_memcpy(header + 18, &w32, 4);
        SDL_memcpy(header + 22, &h32, 4);
        SDL_memcpy(header + 26, &planes, 2);
        SDL_memcpy(header + 28, &bpp, 2);
        SDL_memcpy(header + 34, &dataSize, 4);
        SDL_WriteIO(io, header, sizeof header);
        SDL_WriteIO(io, rows.data(), rows.size());
        SDL_CloseIO(io);
    }
}

/* NFS_FRAME_DUMP=<folder>: a run of race frames as they go out, each at half
 * size as frame-NNNNN.bmp, for finding a frame that differs from the ones
 * round it.  From the bound framebuffer. */
static void dumpFrame(const char* directory, int number, int width, int height)
{
    const int wide = width / 2, high = height / 2;
    std::vector<unsigned char> full(size_t(width) * size_t(height) * 4);
    glPixelStorei(GL_PACK_ALIGNMENT, 4);
    glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, full.data());
    const size_t rowLen = size_t(wide) * 3, padded = (rowLen + 3) & ~size_t(3);
    std::vector<unsigned char> rows(padded * size_t(high));
    for (int y = 0; y < high; ++y)
        for (int x = 0; x < wide; ++x)
            for (int c = 0; c < 3; ++c)
            {
                int sum = 0;
                for (int dy = 0; dy < 2; ++dy)
                    for (int dx = 0; dx < 2; ++dx)
                        sum += full[(size_t(y * 2 + dy) * size_t(width) + size_t(x * 2 + dx)) * 4 + size_t(c)];
                // The picture is upside down in its texture (the blit turns it over),
                // and a BMP's rows go up from the bottom: row y is written from the
                // top.  Its texels are BGR.
                rows[size_t(high - 1 - y) * padded + size_t(x) * 3 + size_t(2 - c)] = (unsigned char)(sum / 4);
            }
    char path[512];
    SDL_snprintf(path, sizeof path, "%s/frame-%05d.bmp", directory, number);
    if (SDL_IOStream* io = SDL_IOFromFile(path, "wb"))
    {
        Uint8 header[54] = {0};
        header[0] = 'B'; header[1] = 'M';
        const Uint32 dataSize = Uint32(padded * size_t(high)), fileSize = 54 + dataSize, offset = 54, dibSize = 40;
        const Sint32 w32 = wide, h32 = high;
        const Uint16 planes = 1, bpp = 24;
        SDL_memcpy(header + 2, &fileSize, 4);
        SDL_memcpy(header + 10, &offset, 4);
        SDL_memcpy(header + 14, &dibSize, 4);
        SDL_memcpy(header + 18, &w32, 4);
        SDL_memcpy(header + 22, &h32, 4);
        SDL_memcpy(header + 26, &planes, 2);
        SDL_memcpy(header + 28, &bpp, 2);
        SDL_memcpy(header + 34, &dataSize, 4);
        SDL_WriteIO(io, header, sizeof header);
        SDL_WriteIO(io, rows.data(), rows.size());
        SDL_CloseIO(io);
    }
}

void ThrashRenderer::render(x86::reg32 buffer)
{
    m_renderer->m_currentBuffer = buffer;
}

void ThrashRenderer::flush()
{
    GlideCounters& counters = GlideRenderer::counters();
    if (m_vertexCount == (m_batches.empty() ? 0 : m_batches.back().end))
    {
        ++counters.emptyCalls;
        return;
    }
    ++counters.drawCalls;
    Batch batch;
    batch.end = m_vertexCount;
    batch.texture = m_texture;
    batch.levels = m_textureLevels;
    batch.format = m_textureFormat;
    batch.wrapS = m_wrapS;
    batch.wrapT = m_wrapT;
    batch.zTest = m_zTest;
    batch.zTestAlways = m_depthAlways;
    batch.zBuffer = m_zBuffer;
    batch.alphaBlend = m_alphaBlend;
    batch.cull = m_cull;
    batch.chromaKey = m_chromaKey;
    batch.chromaKeyColor = m_chromaKeyColor;
    batch.alphaRef = m_alphaTestRef;
    batch.cullMode = m_cullMode;
    batch.clipMinX = m_clipMinX;
    batch.clipMinY = m_clipMinY;
    batch.clipMaxX = m_clipMaxX;
    batch.clipMaxY = m_clipMaxY;
    batch.gamma = m_gamma;
    batch.fogTable = m_fogTableIndex;
    /* The grain goes on the solid, tiled surfaces of the world -- the road, the
     * ground, the walls: written to depth, not cut out, and wrapped, as the
     * track's textures are and the sky's and the HUD's are not -- and not a
     * car's body, whose textures wrap as well (setCarSurface).
     * (Blending says nothing: the game leaves it on for nearly everything.)  The shader adds that the draw is fogged, which the 2D
     * screens never are. */
    batch.detail = !m_carSurface && m_zTest && m_zBuffer && !m_chromaKey && (m_wrapS || m_wrapT);
    /* The rest of the world -- what is depth tested, the car bodies and the
     * ground's own grain apart: the track's walls, buildings, trees, fences,
     * the grass and the rocks.  The HUD and the menus are never depth tested.
     * Not what is added onto the picture (alphaBlend off is GL_ONE, additive
     * here): the headlights' pool, the glows -- light, not a surface, and a
     * grain over it came out as a white noise lying on the road at night. */
    batch.surface = !batch.detail && !m_carSurface && m_zTest && !m_chromaKey && m_alphaBlend;
    batch.sharpen = m_zTest && !m_chromaKey;
    batch.flat = !m_raceView && m_menuLines > 0 && !m_carSurface && m_depthAlways && !m_zBuffer && m_alphaBlend
                 && !m_chromaKey && !m_wrapS && !m_wrapT;
    if (batch.flat)
        markFlat(m_batches.empty() ? 0 : m_batches.back().end, batch.end);
    // The car's reflection: the pass added (alphaBlend off) over its body.
    batch.carShine = m_carSurface && !m_alphaBlend;
    // The player's headlights on the world: the road and its walls (most of
    // the track, `detail`) and everything else in it; not the cars, not light.
    batch.headlit = !m_carSurface && m_zTest && !m_chromaKey && m_alphaBlend;
    // A road sign shines back under them (recogniseSign), cut out by a chroma key or not.
    batch.sign = m_textureSign && !m_carSurface && m_zTest && m_retroStrength > 0.0f;
    // A window's glass shines by the angle it is seen at (u_glass).
    batch.glass = m_textureGlass && !m_carSurface && m_zTest && m_glassStrength > 0.0f;
    // (The walls under the sea are cards added to it, black where they end: drawPending lays them over it instead.)
    batch.water = !m_carSurface && m_zTest && (m_alphaBlend || m_textureWater == water::Submerged) && m_waterStrength > 0.0f
                      ? m_textureWater : water::None;
    if (batch.water == water::Lake || batch.water == water::Stream || batch.water >= water::SandStream)
        m_waterDrawn = water::kKeepFrames;
    // A road picture with leaves: its leaves' depth over the lines drawn after it.
    batch.leaves = m_textureLeaves && !m_carSurface && m_zTest && m_zBuffer && m_leafLift > 0.0f;
    /* The cars, and what the race adds over the world from gamedata/render --
     * smoke, dust, spray, sparks: 8888 and 4444 pictures where the track's are
     * 1555 and 565 -- are not things that stand in the sun's way. */
    batch.car = m_carSurface || (!m_textureShadow && (m_textureFormat == TF_ARGB_8888 || m_textureFormat == TF_ARGB_4444));
    batch.carBody = m_carSurface;
    batch.paint = m_carSurface ? m_carPaint : -1;
    batch.vinyl = (m_vinylsEnabled && m_carSurface) ? (m_carVinyl > 0 ? m_carVinyl : m_vinylPattern) : 0;
    batch.vinylSymmetry = m_vinylSymmetry;
    batch.vinylCustomColor = m_vinylCustomColor;
    batch.vinylColor[0] = m_vinylColor[0];
    batch.vinylColor[1] = m_vinylColor[1];
    batch.vinylColor[2] = m_vinylColor[2];
    if (m_vinylsEnabled && m_carSurface && m_vinylLayerCount > 0)
    {
        if (m_vinylLayerSetDirty || m_vinylLayerSets.empty())
        {
            m_vinylLayerSets.push_back(m_vinylLayers);
            m_vinylLayerSetDirty = false;
        }
        batch.vinylLayerSet = int(m_vinylLayerSets.size()) - 1;
        batch.vinylLayerCount = m_vinylLayerCount;
    }
    else
    {
        batch.vinylLayerSet = -1;
        batch.vinylLayerCount = 0;
    }
    batch.hasPaintMask = m_textureHasPaintMask;
    batch.bodyLuma = m_textureBodyLuma;
    batch.decal = m_textureShadow;
    batch.light = m_textureLight;
    batch.wetLight = m_textureWetStreak;
    batch.pool = m_texturePool;
    batch.skid = m_textureSkid;
    batch.skipDraw = (batch.decal && !carShadowSetting()) || (m_textureWetStreak && !m_wetLightsLit);
    /* A 3D model's triangles (thrashmodels.cpp): a cut-out of the world that
     * stands in the sun's way -- its picture is RGBA, which would mark it as
     * the cars' and the effects' (casting no shadow) -- lit by the headlights,
     * not magnified bicubic (its leaves' edges would ring). */
    if (m_drawingModel)
    {
        batch.car = batch.carBody = batch.carShine = false;
        batch.paint = -1;
        batch.vinyl = 0;
        batch.vinylLayerSet = -1;
        batch.vinylLayerCount = 0;
        batch.hasPaintMask = false;
        batch.decal = batch.light = batch.wetLight = batch.pool = batch.skid = batch.sign = batch.glass
            = batch.skipDraw = false;
        batch.water = water::None;
        batch.leaves = false;
        batch.detail = false;
        batch.sharpen = false;
        batch.headlit = true;
    }
    m_batches.push_back(batch);
    /* The batch's own screen box, for the trace: which of a frame's draws a
     * thing on the screen is. */
    const x86::reg32 from = m_batches.size() >= 2 ? m_batches[m_batches.size() - 2].end : 0;
    float boxMinX = 0.0f, boxMinY = 0.0f, boxMaxX = 0.0f, boxMaxY = 0.0f;
    if (batch.end > from)
    {
        boxMinX = m_vertices[from].x;
        boxMaxX = boxMinX;
        boxMinY = m_vertices[from].y;
        boxMaxY = boxMinY;
        for (x86::reg32 i = from + 1; i < batch.end; ++i)
        {
            boxMinX = std::min(boxMinX, m_vertices[i].x);
            boxMaxX = std::max(boxMaxX, m_vertices[i].x);
            boxMinY = std::min(boxMinY, m_vertices[i].y);
            boxMaxY = std::max(boxMaxY, m_vertices[i].y);
        }
    }
    /* NFS_SPRITE_TRACE=1: each kind of batch once -- the texture the game gave
     * it, its format and levels, whether it is cut out and by what, what it is
     * blended by, and whether it writes depth: for telling a sprite that is cut
     * out from one that is not. */
    if (static const bool traced = SDL_getenv("NFS_SPRITE_TRACE") != nullptr; traced)
    {
        static std::vector<std::string> seen;
        char line[320];
        SDL_snprintf(line, sizeof line,
                     "frame %u tex %08x levels %u fmt %d keyed %d key %08x ref %.2f blend %d depth %d/%d cull %d "
                     "clip %d,%d-%d,%d verts %d box %.0f,%.0f-%.0f,%.0f car %d decal %d light %d detail %d",
                     unsigned(traceFrameNumber), unsigned(m_texture), unsigned(m_textureLevels), batch.format, int(batch.chromaKey),
                     unsigned(batch.chromaKeyColor), batch.alphaRef, int(batch.alphaBlend), int(batch.zTest),
                     int(batch.zBuffer), int(batch.cull), int(batch.clipMinX), int(batch.clipMinY),
                     int(batch.clipMaxX), int(batch.clipMaxY), int(batch.end - from), double(boxMinX),
                     double(boxMinY), double(boxMaxX), double(boxMaxY), int(batch.car), int(batch.decal),
                     int(batch.light), int(batch.detail));
        bool known = false;
        for (const std::string& was : seen)
            known = known || was == line;
        /* Every kind of batch, however many there are: a race has hundreds,
         * and the one that is wrong is not among the first forty. */
        if (!known && seen.size() < 4000)
        {
            seen.push_back(line);
            SDL_Log("[SPRITE] %s", line);
            appendTraceLine("SPRITE", line);
        }
        /* A quad or two that covers a quarter of the view and more: what a
         * sprite drawn over the view is -- a drop on the lens, a cloud, a
         * shadow gone wrong -- and never a piece of the track.  Logged apart
         * and with its first corner's z and 1/w, which tell it apart: a
         * screen-space sprite hung on the overlay list (the drops on the view,
         * sub_4cb750) has z 0 and 1/w 0x3f7fff00. */
        const x86::reg32 start = from;
        const int corners = int(batch.end - from);
        if (corners > 0 && corners <= 12)
        {
            const float minX = boxMinX, maxX = boxMaxX, minY = boxMinY, maxY = boxMaxY;
            const float wide = float(batch.clipMaxX - batch.clipMinX), high = float(batch.clipMaxY - batch.clipMinY);
            /* Big, or a 565/1555 picture cut out by nothing, blended: a sprite
             * with no alpha of its own to hide its square with. */
            const bool noAlphaSprite = batch.format != 0 && batch.format != 3 && !batch.chromaKey
                                       && batch.alphaBlend && corners <= 24;
            /* A quad that is turned, inside a batch as well as a batch of its
             * own: the game draws a sprite with the same texture and state as
             * the surface round it, so a turned square hides in a batch of the
             * road's and the batch's own box says nothing of it.  Every six
             * vertices are a quad; one wide enough to see and neither of whose
             * edges runs level is logged with its own box, and its picture
             * dumped. */
            bool turnedQuad = false;
            for (x86::reg32 i = from; i + 2 < batch.end; i += 3)
            {
                float qMinX = m_vertices[i].x, qMaxX = qMinX, qMinY = m_vertices[i].y, qMaxY = qMinY;
                for (int c = 1; c < 3; ++c)
                {
                    qMinX = std::min(qMinX, m_vertices[i + x86::reg32(c)].x);
                    qMaxX = std::max(qMaxX, m_vertices[i + x86::reg32(c)].x);
                    qMinY = std::min(qMinY, m_vertices[i + x86::reg32(c)].y);
                    qMaxY = std::max(qMaxY, m_vertices[i + x86::reg32(c)].y);
                }
                const float qw = qMaxX - qMinX, qh = qMaxY - qMinY;
                if (qw < 0.12f * wide || qh < 0.12f * high)
                    continue;
                /* Squarish -- a sprite, not a strip of the road -- and with an
                 * edge that runs at an angle: a turned square. */
                const float aspect = qw > qh ? qw / SDL_max(qh, 1.0f) : qh / SDL_max(qw, 1.0f);
                if (aspect > 1.8f)
                    continue;
                bool slanted = false;
                for (int c = 0; c < 3; ++c)
                {
                    const x86::reg32 a = i + x86::reg32(c), b = i + x86::reg32((c + 1) % 3);
                    const float dx = m_vertices[b].x - m_vertices[a].x, dy = m_vertices[b].y - m_vertices[a].y;
                    const float level = std::min(std::fabs(dx), std::fabs(dy));
                    const float slope = std::max(std::fabs(dx), std::fabs(dy));
                    slanted = slanted || (slope > 0.0f && level > 0.25f * slope);
                }
                if (!slanted)
                    continue;
                turnedQuad = true;
                static std::vector<std::string> seenTurns;
                char turn[300];
                SDL_snprintf(turn, sizeof turn,
                             "tex %08x fmt %d keyed %d blend %d depth %d/%d quad %.0f,%.0f-%.0f,%.0f "
                             "(%.0fx%.0f) z %.4g car %d decal %d light %d detail %d",
                             unsigned(batch.texture), batch.format, int(batch.chromaKey), int(batch.alphaBlend),
                             int(batch.zTest), int(batch.zBuffer), double(qMinX), double(qMinY), double(qMaxX),
                             double(qMaxY), double(qw), double(qh), double(m_vertices[i].z), int(batch.car),
                             int(batch.decal), int(batch.light), int(batch.detail));
                if (seenTurns.size() < 400 && std::find(seenTurns.begin(), seenTurns.end(), std::string(turn)) == seenTurns.end())
                {
                    seenTurns.push_back(turn);
                    SDL_Log("[SPRITE-TURN] %s", turn);
                    appendTraceLine("TURN", turn);
                    if (batch.textureMean <= 0.35f && qw > 0.18f * wide && qh > 0.18f * high)
                        traceFrameInteresting = true;
                }
            }
            if (turnedQuad)
                m_batches.back().suspicious = true;
            if ((maxX - minX > 0.15f * wide && maxY - minY > 0.15f * high) || noAlphaSprite)
            {
                m_batches.back().suspicious = true;
                static std::vector<x86::reg32> big;
                if (big.size() < 4000 && std::find(big.begin(), big.end(), batch.texture) == big.end())
                {
                    big.push_back(batch.texture);
                    char quad[300];
                    SDL_snprintf(quad, sizeof quad,
                                 "tex %08x fmt %d keyed %d key %08x ref %.2f blend %d depth %d/%d verts %d "
                                 "box %.0f,%.0f-%.0f,%.0f z %.4g oow %08x car %d decal %d light %d detail %d",
                                 unsigned(batch.texture), batch.format, int(batch.chromaKey), unsigned(batch.chromaKeyColor),
                                 double(batch.alphaRef), int(batch.alphaBlend), int(batch.zTest), int(batch.zBuffer), corners,
                                 double(minX), double(minY), double(maxX), double(maxY),
                                 double(m_vertices[start].z), unsigned(m_vertices[start].oow), int(batch.car),
                                 int(batch.decal), int(batch.light), int(batch.detail));
                    SDL_Log("[SPRITE-QUAD] %s", quad);
                    appendTraceLine("QUAD", quad);
                    /* Only a *dark* picture is worth a frame of its own: the
                     * sky is big and turned too. */
                    if (batch.textureMean <= 0.35f)
                        traceFrameInteresting = true;
                }
            }
        }
    }
}

void ThrashRenderer::setMirrorParticles(std::vector<EffectParticle>&& particles)
{
    flush();
    m_mirrorParticles = std::make_shared<const std::vector<EffectParticle>>(std::move(particles));
    m_mirrorFrom = m_batches.size();
}

/* Where in the frame the mirror's particles go: after the last draw of its
 * world, which is what writes depth in the rectangle the mirror is cut to. */
void ThrashRenderer::placeMirrorParticles(ThrashDraw& draw)
{
    if (!m_mirrorParticles)
        return;
    const std::vector<Batch>& batches = draw.batches;
    const Batch* world = nullptr;
    for (std::size_t k = m_mirrorFrom; k < batches.size(); ++k)
    {
        const Batch& b = batches[k];
        if (b.skipDraw || !b.zBuffer || b.clipMaxX <= b.clipMinX || b.clipMaxY <= b.clipMinY)
            continue;
        if (!world)
            world = &b;
        if (b.clipMinX == world->clipMinX && b.clipMinY == world->clipMinY && b.clipMaxX == world->clipMaxX
            && b.clipMaxY == world->clipMaxY)
            draw.mirrorAfter = k;
    }
    if (world && !m_mirrorParticles->empty())
        draw.mirrorParticles = m_mirrorParticles;
    std::copy(m_mirrorRange, m_mirrorRange + 2, draw.mirrorRange);
    m_mirrorParticles.reset();
}

void ThrashRenderer::renderPending()
{
    if (!m_vertexCount && m_modelInstances.empty() && m_backdropPasses.empty() && m_seaPasses.empty())
        return;
    flush();
    flushModels();
    std::shared_ptr<ThrashDraw> draw = std::make_shared<ThrashDraw>();
    draw->vertices = m_vertices;
    draw->vertexCount = m_vertexCount;
    draw->batches.swap(m_batches);
    draw->backdropPasses.swap(m_backdropPasses);
    draw->seaPasses.swap(m_seaPasses);
    std::copy(std::begin(m_waterView), std::end(m_waterView), draw->waterView);
    draw->mistCount = m_mistCount;
    std::copy(&m_mists[0][0], &m_mists[0][0] + kMists * 8, &draw->mists[0][0]);
    draw->wakeCount = m_wakeCount;
    std::copy(&m_wakes[0][0], &m_wakes[0][0] + kWakes * 8, &draw->wakes[0][0]);
    draw->inFrameOverlays.swap(m_inFrameOverlays);
    m_inFrameOverlays.clear();
    draw->modelInstances.swap(m_modelInstances);
    draw->modelGroups.swap(m_modelGroups);
    draw->vinylLayerSets.swap(m_vinylLayerSets);
    m_vinylLayerSets.clear();
    m_vinylLayerSetDirty = true;
    m_modelGroupStart = 0;
    draw->fogTables = m_fogTables;
    std::copy(m_fogColor, m_fogColor + 3, draw->fogColor);
    draw->alphaTestRef = m_alphaTestRef;
    draw->wetness = m_detailTexture ? m_wetness : 0.0f;
    draw->water = m_waterDrawn > 0;
    std::copy(m_grade, m_grade + 5, draw->grade);
    std::copy(m_head, m_head + 14, draw->head);
    std::copy(m_sun, m_sun + 12, draw->sun);
    std::copy(m_glareTint, m_glareTint + 3, draw->glareTint);
    draw->nightLiftScale = m_nightLiftScale;
    std::copy(m_camera, m_camera + 13, draw->camera);
    std::copy(m_level, m_level + 4, draw->level);
    draw->depthRange[0] = m_depthRange[0];
    draw->depthRange[1] = m_depthRange[1];
    std::copy(m_lightning, m_lightning + 7, draw->lightning);
    std::copy(m_emp, m_emp + 2, draw->emp);
    draw->race = m_raceView;
    draw->renderScale = m_scaleBroken.load(std::memory_order_relaxed) ? 1.0f : (m_scaleAuto ? m_scale : m_renderScale);
    draw->speed = m_speed;
    draw->night = m_night;
    draw->nitro = m_nitro;
    draw->particles = m_particles;
    placeMirrorParticles(*draw);
    draw->chromaKeyColor = m_chromaKeyColor;
    draw->width = m_renderer->m_width;
    draw->height = m_renderer->m_height;
    frametrace::addCount(frametrace::CountBatches, draw->batches.size());
    frametrace::addCount(frametrace::CountVertices, draw->vertexCount);
    m_vertices = takeVertices();
    glthread::post(m_renderer, [this, draw]() {
        const Uint64 start = SDL_GetTicksNS();
        drawPending(*draw);
        /* The world drawn in parts (a picture changed half way): this part's windows are lit with
         * the last one's, once the HUD begins (runGlows). */
        if (!m_hudBegun && std::any_of(draw->modelInstances.begin(), draw->modelInstances.end(), [](const QueuedModelInstance& i) { return i.glow; }))
            m_glowsLeft.push_back(draw);
        giveVertices(draw->vertices);
        glthread::noteSlow("drawPending", SDL_GetTicksNS() - start, draw->batches.size(), draw->vertexCount);
    });
    m_vertexCount = 0;
    m_fogTables.front() = m_fogTables[m_fogTableIndex];
    m_fogTables.resize(1);
    m_fogTableIndex = 0;
    ++m_renderStamp;
}

/* The picture so far into m_reflection: one copy on the GPU, from the
 * framebuffer drawPending has bound. */
void ThrashRenderer::takeReflection(int width, int height)
{
    if (!m_reflection || m_reflectionW != width || m_reflectionH != height)
        return;
    // From the world's target: the scaled one (NFS_RENDER_SCALE), or the frame.
    glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
    if (!m_sceneScaled)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
    const GLboolean scissor = glIsEnabled(GL_SCISSOR_TEST);
    glDisable(GL_SCISSOR_TEST);
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D, m_reflection);
    glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, width, height);
    glActiveTexture(GL_TEXTURE0);
    if (scissor)
        glEnable(GL_SCISSOR_TEST);
    m_reflectionValid = true;
    m_reflectionTaken = true;
}

/* Port: the whole picture, before its HUD (initGl's NFS_BLOOM, NFS_GRADE and
 * NFS_AA; each on by default, =0 for off).  As the world is drawn and the HUD
 * begins -- the moment the wet road's reflection is taken -- the picture is
 * copied (m_postCopy) and drawn back over itself through one pass:
 *
 * - anti-aliased: FXAA as Timothy Lottes first published it, five reads a
 *   pixel and a blur along the edge it finds, only where the edge is;
 * - with a glow: what is brighter than most of the picture -- headlights,
 *   lamps, the sun -- near white, not the sky's blue -- is kept at half size (m_bright, a bright
 *   pass), spread down that texture's levels and added back from five of
 *   them, wide and faint over narrow and strong;
 * - graded: a contrast about the middle grey, a saturation and a tint, the
 *   track's own (glide2x::colourGrade, from nfs3hp_main.cpp);
 * - shadowed: what stands by the road casts on what lies behind it, away from
 *   the sun, worked out from the depth buffer (sunShadow, below).
 *
 * The HUD then draws over it as it always did, and the menus are never
 * touched: they have no world to come before a HUD. */
static const char g_postVertexShader[] =
"out vec2 v_uv;"
"void main()"
"{"
"    vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));"
"    v_uv = p;"
"    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);"
"}";

/* The composite's: what is one for the whole picture -- the eye's gain (exposureGain) and how much of the sun is seen
 * (glareSeen's sixteen reads) -- worked out at the triangle's corners, not at each pixel again. */
static const char g_compositeVertexShader[] =
"out vec2 v_uv;"
"flat out vec2 v_once;"
"uniform sampler2D u_depth;"
"uniform sampler2D u_adapt;"
"uniform vec4 u_exposure;"
"uniform float u_stops;"
"uniform float u_glare;"
"uniform vec2 u_glareAt;"
"uniform vec2 u_size;"
"void main()"
"{"
"    vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));"
"    v_uv = p;"
"    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);"
"    v_once = vec2(1.0, 0.0);"
"    if (u_exposure.x > 0.0) {"
"        vec4 a = textureLod(u_adapt, vec2(0.5), 0.0);"
"        float stops = ((a.b + a.a / 255.0) - (a.r + a.g / 255.0)) * u_stops;"
"        float d = sign(stops) * max(abs(stops) - u_exposure.y, 0.0) * u_exposure.x;"
"        v_once.x = exp2(clamp(d, -u_exposure.w, u_exposure.z));"
"    }"
"    if (u_glare > 0.0)"
"        for (int i = 0; i < 16; ++i) {"
"            float a = float(i) * 2.39996;"
"            float r = (0.2 + 0.8 * fract(float(i) * 0.618)) * 0.025 * u_size.y;"
"            vec2 at = clamp(u_glareAt + vec2(cos(a), sin(a)) * r, vec2(1.0), u_size - 1.0);"
"            v_once.y += step(0.996, textureLod(u_depth, at / u_size, 0.0).r) / 16.0;"
"        }"
"}";

static const char g_brightShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_source;"
"uniform sampler2D u_sky;"
"uniform bool u_hasSky;"
/* What glows is what stands brighter than the sky behind it (the haze's
 * u_sky, blurred): a lamp, a headlight, a tail light at night, the sun's
 * disc -- not a pale sky at the horizon by day, which is bright only because
 * it is the sky.  With no sky taken, near white alone. */
"void main()"
"{"
"    vec3 c = texture(u_source, v_uv).rgb;"
"    float peak = max(c.r, max(c.g, c.b));"
"    float floorLevel = 0.9;"
"    if (u_hasSky) {"
"        vec3 sky = textureLod(u_sky, v_uv, 4.5).rgb;"
"        floorLevel = max(max(sky.r, max(sky.g, sky.b)) + 0.08, 0.55);"
"    }"
"    o_color = vec4(c * smoothstep(floorLevel, floorLevel + 0.2, peak), 1.0);"
"}";

/* Auto-exposure (NFS_EXPOSURE): the picture brightened as it goes dark and
 * dimmed as it goes bright, as an eye or a camera does, so a tunnel's mouth
 * or a dark stretch is not a black hole for as long as the car is in it.
 *
 * The meter (g_meterShader): the picture, before its glow and grade, into a
 * 64x64 texture (m_meter), each texel the log brightness of sixteen of its
 * pixels -- in exposure::kStops stops below white, 0 to 1 -- weighted towards
 * the middle of the view (centre-weighted, as a camera meters), the weight
 * beside it so that the texture's levels down to one texel are the weighted
 * mean: the scene's brightness, as a geometric mean, so one bright lamp or a
 * patch of sky does not outweigh the rest.
 *
 * The adaptation (g_adaptShader): one texel (m_adapt, two of them in turn, the
 * last frame's read as this one's is written) keeps two brightnesses, each in
 * two bytes of 8 bits: the eye's -- following the scene within a second, faster
 * to the light than to the dark -- and the track's usual one, following it over
 * many seconds, slowly into the dark and faster out of it, so that a long
 * tunnel does not become the usual.  No reading back to the CPU: the composite
 * reads the texel itself.
 *
 * The composite then brightens or dims the picture by how far the eye's is
 * from the usual, in stops, less a dead zone (so a track's own light and shade
 * are left as they are), times NFS_EXPOSURE, within kMostUp and kMostDown. */
static const char g_meterShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_source;"
"uniform float u_stops;"
"uniform vec2 u_texel;"   // a quarter of a meter texel, in the picture's uv
"float stopsOf(vec3 c) { return clamp((log2(max(dot(c, vec3(0.299, 0.587, 0.114)), 1e-4)) + u_stops) / u_stops, 0.0, 1.0); }"
"void main()"
"{"
"    float t = 0.25 * (stopsOf(texture(u_source, v_uv + vec2(-u_texel.x, -u_texel.y)).rgb)"
"                    + stopsOf(texture(u_source, v_uv + vec2( u_texel.x, -u_texel.y)).rgb)"
"                    + stopsOf(texture(u_source, v_uv + vec2(-u_texel.x,  u_texel.y)).rgb)"
"                    + stopsOf(texture(u_source, v_uv + vec2( u_texel.x,  u_texel.y)).rgb));"
"    vec2 d = (v_uv - 0.5) * vec2(1.6, 2.0);"
"    float w = 0.25 + 0.75 * exp(-dot(d, d) * 2.0);"
"    o_color = vec4(t * w, w, 0.0, 1.0);"
"}";

static const char g_adaptShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_meter;"
"uniform sampler2D u_last;"
"uniform float u_meterLevel;"
"uniform vec4 u_rate;"   // the eye to the dark, to the light; the usual to the dark, to the light (1: at once)
"float unpack(vec2 c) { return c.x + c.y / 255.0; }"
"vec2 pack(float t) { float s = clamp(t, 0.0, 1.0) * 255.0; return vec2(floor(s) / 255.0, fract(s)); }"
"void main()"
"{"
"    vec4 m = textureLod(u_meter, vec2(0.5), u_meterLevel);"
"    float now = m.r / max(m.g, 1e-4);"
"    vec4 last = texture(u_last, vec2(0.5));"
"    float eye = unpack(last.rg), usual = unpack(last.ba);"
"    eye += (now - eye) * (now < eye ? u_rate.x : u_rate.y);"
"    usual += (now - usual) * (now < usual ? u_rate.z : u_rate.w);"
"    o_color = vec4(pack(eye), pack(usual));"
"}";

/* Whether the sky is overhead (skyOpen): of a grid over the top of the picture
 * (the picture's own rows from the top, before the HUD), the share where the
 * depth buffer is the sky's or as far (over 250 m, as the glare has it).  In a
 * tunnel, or under a bridge, that is all roof.  One texel kept from frame to
 * frame (two in turn), eased towards it; the particles read it to leave the
 * rain and snow out where nothing falls (drawParticles).  The composited snow
 * on the glass, though, is let go of slowly: its share is eased towards the
 * sky's here too, but over seconds, so a tunnel takes the flakes off the
 * windscreen as it would, not the instant the roof begins. */
static const char g_skyOpenShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_depth;"
"uniform sampler2D u_last;"
"uniform float u_rate;"
"uniform vec2 u_band;"   // from, to: the top of the picture, in its rows (0 the top)
"uniform float u_raining;"   // 1 while it rains (the road wet), else 0
"uniform vec3 u_lensRate;"   // the lens wetting, drying (a frame's share); the sky share it takes to wet
"uniform vec2 u_openFade;"   // from, to: no weather below the first share of sky, all of it from the second
"uniform vec2 u_snowRate;"   // the snow on the glass coming, going (a frame's share)
"float unpack(vec2 c) { return c.x + c.y / 255.0; }"
"vec2 pack(float t) { float s = clamp(t, 0.0, 1.0) * 255.0; return vec2(floor(s) / 255.0, fract(s)); }"
"void main()"
"{"
"    float open = 0.0;"
"    for (int j = 0; j < 6; ++j)"
"        for (int i = 0; i < 12; ++i) {"
"            vec2 at = vec2((float(i) + 0.5) / 12.0, mix(u_band.x, u_band.y, (float(j) + 0.5) / 6.0));"
"            open += step(0.996, texture(u_depth, at).r);"
"        }"
"    open /= 72.0;"
"    vec4 last = texture(u_last, vec2(0.5));"
/* And how wet the lens is (the windscreen's drops, the composite): wetting in
 * the rain under an open sky, drying under a roof or out of the rain, in two
 * bytes so a slow drying does not stall. */
"    float lens = unpack(last.ba);"
"    float wetting = u_raining * step(u_lensRate.z, open);"
"    lens += (wetting - lens) * (wetting > lens ? u_lensRate.x : u_lensRate.y);"
/* And how much of the weather lies on the glass (the composite's snow): all of
 * it under an open sky, easing away where the sky is shut out. */
"    float snowy = smoothstep(u_openFade.x, u_openFade.y, open);"
"    float snow = last.g;"
"    snow += (snowy - snow) * (snowy > snow ? u_snowRate.x : u_snowRate.y);"
"    o_color = vec4(mix(last.r, open, u_rate), snow, pack(lens));"
"}";

/* The soft particles' half-size layer (drawParticles), premultiplied, laid
 * over the picture. */
/* AMD FidelityFX Super Resolution 1's upscaling (EASU, edge-adaptive spatial
 * upsampling; FSR 1.0, MIT licence, AMD), for the scaled world's picture on
 * its way up to the frame (NFS_FSR): for each of the frame's pixels the twelve
 * texels round it in the smaller picture, their luma's slope at the four
 * nearest giving the edge's direction and how sharp it is; the twelve weighed
 * by a windowed lobe stretched along that edge (sharper across it, longer
 * along it) and the result held within the four nearest texels' range, so it
 * never rings.  Its sharpening half (RCAS) is the window's CAS (renderer.cpp,
 * NFS_SHARPEN), after it at the frame's size.  The alpha (the cars' mask) is
 * the bilinear one. */
static const char g_easuShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_source;"
"uniform vec2 u_inSize;"
"uniform vec2 u_outSize;"
"vec3 easuLoad(vec2 p)"
"{"
"    ivec2 q = clamp(ivec2(p), ivec2(0), ivec2(u_inSize) - 1);"
"    return texelFetch(u_source, q, 0).rgb;"
"}"
"float easuLuma(vec3 c) { return c.b * 0.5 + (c.r * 0.5 + c.g); }"
/* One of the four nearest texels' share of the edge: its luma and the four
 * round it (a above, b left, c itself, d right, e below), weighed by how near. */
"void easuSet(inout vec2 dir, inout float len, float w, float a, float b, float c, float d, float e)"
"{"
"    float dirX = d - b;"
"    float lenX = clamp(abs(dirX) / max(max(abs(d - c), abs(c - b)), 1e-5), 0.0, 1.0);"
"    dir.x += dirX * w;"
"    len += lenX * lenX * w;"
"    float dirY = e - a;"
"    float lenY = clamp(abs(dirY) / max(max(abs(e - c), abs(c - a)), 1e-5), 0.0, 1.0);"
"    dir.y += dirY * w;"
"    len += lenY * lenY * w;"
"}"
/* A texel's weight: the lobe (lob) under a window, along the edge and across. */
"void easuTap(inout vec3 sum, inout float weight, vec2 off, vec2 dir, vec2 len2, float lob, float clp, vec3 c)"
"{"
"    vec2 v = vec2(dot(off, dir), dot(off, vec2(-dir.y, dir.x))) * len2;"
"    float d2 = min(dot(v, v), clp);"
"    float wB = 0.4 * d2 - 1.0;"
"    float wA = lob * d2 - 1.0;"
"    wB *= wB;"
"    wA *= wA;"
"    wB = 1.5625 * wB - 0.5625;"
"    float w = wB * wA;"
"    weight += w;"
"    sum += w * c;"
"}"
"void main()"
"{"
"    vec2 scale = u_inSize / u_outSize;"
"    vec2 pp = (floor(gl_FragCoord.xy) + 0.5) * scale - 0.5;"
"    vec2 fp = floor(pp);"
"    pp -= fp;"
/*     b c
 *   e f g h
 *   i j k l
 *     n o     f the texel at fp */
"    vec3 f = easuLoad(fp), g = easuLoad(fp + vec2(1.0, 0.0)), j = easuLoad(fp + vec2(0.0, 1.0)), k = easuLoad(fp + vec2(1.0, 1.0));"
"    vec3 lo4 = min(min(f, g), min(j, k));"
"    vec3 hi4 = max(max(f, g), max(j, k));"
"\n#ifdef NFS_LEAN\n"
/* What comes out lies between the four nearest: where those are the same but for two steps of 255, they mixed is as good. */
"    vec3 apart = hi4 - lo4;"
"    if (max(apart.r, max(apart.g, apart.b)) < 2.5 / 255.0) {"
"        o_color = vec4(mix(mix(f, g, pp.x), mix(j, k, pp.x), pp.y), 1.0);"
"        return;"
"    }"
"\n#endif\n"
"    vec3 b = easuLoad(fp + vec2(0.0, -1.0)), c = easuLoad(fp + vec2(1.0, -1.0));"
"    vec3 e = easuLoad(fp + vec2(-1.0, 0.0)), h = easuLoad(fp + vec2(2.0, 0.0));"
"    vec3 i = easuLoad(fp + vec2(-1.0, 1.0)), l = easuLoad(fp + vec2(2.0, 1.0));"
"    vec3 n = easuLoad(fp + vec2(0.0, 2.0)), o = easuLoad(fp + vec2(1.0, 2.0));"
"    float bL = easuLuma(b), cL = easuLuma(c), eL = easuLuma(e), fL = easuLuma(f), gL = easuLuma(g), hL = easuLuma(h);"
"    float iL = easuLuma(i), jL = easuLuma(j), kL = easuLuma(k), lL = easuLuma(l), nL = easuLuma(n), oL = easuLuma(o);"
"    vec2 dir = vec2(0.0);"
"    float len = 0.0;"
"    easuSet(dir, len, (1.0 - pp.x) * (1.0 - pp.y), bL, eL, fL, gL, jL);"
"    easuSet(dir, len, pp.x * (1.0 - pp.y), cL, fL, gL, hL, kL);"
"    easuSet(dir, len, (1.0 - pp.x) * pp.y, fL, iL, jL, kL, nL);"
"    easuSet(dir, len, pp.x * pp.y, gL, jL, kL, lL, oL);"
"    float dirR = dot(dir, dir);"
"    bool level = dirR < 1.0 / 32768.0;"
"    dir = level ? vec2(1.0, 0.0) : dir * inversesqrt(dirR);"
"    len = len * 0.5;"
"    len *= len;"
"    float stretch = dot(dir, dir) / max(abs(dir.x), abs(dir.y));"
"    vec2 len2 = vec2(1.0 + (stretch - 1.0) * len, 1.0 - 0.5 * len);"
"    float lob = 0.5 - 0.29 * len;"
"    float clp = 1.0 / lob;"
"    vec3 sum = vec3(0.0);"
"    float weight = 0.0;"
"    easuTap(sum, weight, vec2(0.0, -1.0) - pp, dir, len2, lob, clp, b);"
"    easuTap(sum, weight, vec2(1.0, -1.0) - pp, dir, len2, lob, clp, c);"
"    easuTap(sum, weight, vec2(-1.0, 1.0) - pp, dir, len2, lob, clp, i);"
"    easuTap(sum, weight, vec2(0.0, 1.0) - pp, dir, len2, lob, clp, j);"
"    easuTap(sum, weight, vec2(0.0, 0.0) - pp, dir, len2, lob, clp, f);"
"    easuTap(sum, weight, vec2(-1.0, 0.0) - pp, dir, len2, lob, clp, e);"
"    easuTap(sum, weight, vec2(1.0, 1.0) - pp, dir, len2, lob, clp, k);"
"    easuTap(sum, weight, vec2(2.0, 1.0) - pp, dir, len2, lob, clp, l);"
"    easuTap(sum, weight, vec2(2.0, 0.0) - pp, dir, len2, lob, clp, h);"
"    easuTap(sum, weight, vec2(1.0, 0.0) - pp, dir, len2, lob, clp, g);"
"    easuTap(sum, weight, vec2(1.0, 2.0) - pp, dir, len2, lob, clp, o);"
"    easuTap(sum, weight, vec2(0.0, 2.0) - pp, dir, len2, lob, clp, n);"
"    vec3 up = abs(weight) > 1e-5 ? sum / weight : f;"
"    o_color = vec4(min(hi4, max(lo4, up)), texture(u_source, v_uv).a);"
"}";

static const char g_softLayerShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_layer;"
"void main()"
"{"
"    o_color = texture(u_layer, v_uv);"
"}";

#define NFS_SUN_SHADOW_GLSL \
/* The shadows of what stands by the road (initPost, NFS_OBJECT_SHADOWS): from \
 * each pixel's place in the view -- the depth buffer holds 1 - 1/z (as the \
 * game's vertices give THRASH their depth), so z comes back as 1 / (1 - d); \
 * the screen through the projection -- \
 * a ray towards the sun, its steps growing, each brought back to the screen; \
 * where the picture there is nearer than the ray by more than a hair and less \
 * than a thing's thickness, something stands between this pixel and the sun. \
 * Soft: the nearer the blocking step, the darker, and faded towards the edges \
 * of the screen, where what casts may lie beyond it. */ \
"float viewZ(vec2 uv) { return 1.0 / max(1.0 - texture(u_depth, uv).r, 1e-5); }" \
/* How level the ground at uv is, 0 for none (the sky, a car, what stands), and \
 * where it is in the view. */ \
"float shadowLevel(vec2 uv, out vec3 p)" \
"{" \
"    p = vec3(0.0);" \
"    float d = texture(u_depth, uv).r;" \
"    if (d >= 0.9999 || texture(u_source, uv).a < 0.5) return 0.0;" \
"    float z = 1.0 / max(1.0 - d, 1e-5);" \
"    if (z < 1.0) return 0.0;" \
"    p = vec3((uv * u_size - u_centre) * z / u_scale, z);" \
/* Cast onto what lies level -- the road, the verges, the ground -- not onto \
 * what stands: a fence's own rails, a wall, shaded by themselves, only went \
 * grey.  Level from the depth of the pixels beside it. */ \
"    vec2 px = 1.0 / u_size;" \
"    float zx = viewZ(uv + vec2(px.x, 0.0)), zy = viewZ(uv + vec2(0.0, px.y));" \
"    vec3 ax = vec3(((uv + vec2(px.x, 0.0)) * u_size - u_centre) * zx / u_scale, zx) - p;" \
"    vec3 ay = vec3(((uv + vec2(0.0, px.y)) * u_size - u_centre) * zy / u_scale, zy) - p;" \
"    vec3 n = cross(ax, ay);" \
"    if (dot(n, n) <= 0.0) return 0.0;" \
"    float level = smoothstep(0.55, 0.8, abs(dot(normalize(n), u_up)));" \
"    return level;" \
"}" \
/* The rays towards the sun from p: how much of the sun is cut off, 0 to 1. */ \
"float shadowMarch(vec3 p)" \
"{" \
"    if (p.z >= 130.0) return 0.0;" \
"    float shade = 0.0;" \
"    float jitter = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));" \
"    for (int k = 0; k < 2; ++k) {" \
"        float shift = fract(jitter + float(k) * 0.5);" \
"        float before = 1.0;" \
"        for (int i = 1; i <= 9; ++i) {" \
"            float s = float(i) - shift;" \
"            float t = 0.2 * s * s;" \
"            vec3 q = p + u_sun * t;" \
"            if (q.z < 0.5) break;" \
"            vec2 at = (q.xy * u_scale / q.z + u_centre) / u_size;" \
"            if (at.x < 0.0 || at.y < 0.0 || at.x > 1.0 || at.y > 1.0) break;" \
"            float dThere = texture(u_depth, at).r;" \
"            if (dThere >= 0.9999) { before = 1.0; continue; }" \
"            float there = 1.0 / max(1.0 - dThere, 1e-5);" \
"            float gap = q.z - there;" \
"            float step2 = 3.0e-5 * there * there;" \
"            bool candDirect = gap > 0.05 + 0.02 * t + step2 && gap < 0.6 + 0.1 * t;" \
"            bool candThrough = before < -0.02 && gap > step2 && gap < 4.0 + 0.5 * t;" \
"            if (candDirect || candThrough) {" \
"                vec3 o = vec3((at * u_size - u_centre) * there / u_scale, there);" \
"                if (dot(o - p, u_up) > 0.25 + 0.02 * t) {" \
"                    if (texture(u_source, at).a < 0.5) { before = 1.0; continue; }" \
"                    shade += 1.0 - s / 11.0;" \
"                    break;" \
"                }" \
"            }" \
"            before = gap;" \
"        }" \
"    }" \
"    return shade * 0.5 * smoothstep(130.0, 95.0, p.z);" \
"}" \
"float shadowEdge(vec2 uv)" \
"{" \
"    vec2 edge = min(uv, 1.0 - uv);" \
"    return smoothstep(0.0, 0.06, min(edge.x, edge.y));" \
"}" \
"float sunShadow(vec2 uv)" \
"{" \
"    vec3 p;" \
"    float level = shadowLevel(uv, p);" \
"    if (level <= 0.0) return 0.0;" \
"    return shadowMarch(p) * level * shadowEdge(uv);" \
"}" \
/* The sun on a car's paint (NFS_CAR_SUN): a car's pixel (0 in the picture's \
 * alpha), its place in the view from the depth and its surface's way from the \
 * depth two pixels round it -- on each side the nearer, so an edge against \
 * what is behind does not tilt it -- turned to face the eye.  Lit by how \
 * squarely it faces the sun, and a broad lobe round the sun's reflection \
 * towards the eye, smeared rather than a point; none where the sun's rays \
 * (shadowMarch, the shadows' own) meet something first -- the car itself is \
 * never in the way of them. */ \
"vec3 viewPoint(vec2 uv)" \
"{" \
"    float z = viewZ(uv);" \
"    return vec3((uv * u_size - u_centre) * z / u_scale, z);" \
"}" \
"float carSheen(vec2 uv)" \
"{" \
"    float d = texture(u_depth, uv).r;" \
"    if (d >= 0.9999 || texture(u_source, uv).a >= 0.5) return 0.0;" \
"    vec3 p = viewPoint(uv);" \
"    if (p.z < 1.0) return 0.0;" \
"    vec2 px = 2.0 / u_size;" \
"    vec3 r = viewPoint(uv + vec2(px.x, 0.0)), l = viewPoint(uv - vec2(px.x, 0.0));" \
"    vec3 a = viewPoint(uv + vec2(0.0, px.y)), b = viewPoint(uv - vec2(0.0, px.y));" \
"    vec3 dx = abs(r.z - p.z) < abs(p.z - l.z) ? r - p : p - l;" \
"    vec3 dy = abs(a.z - p.z) < abs(p.z - b.z) ? a - p : p - b;" \
"    vec3 n = cross(dx, dy);" \
"    if (dot(n, n) <= 1e-12) return 0.0;" \
"    n = normalize(n);" \
"    vec3 v = normalize(-p);" \
"    if (dot(n, v) < 0.0) n = -n;" \
"    float lit = dot(n, u_sun);" \
"    if (lit <= 0.0) return 0.0;" \
"    float lobe = pow(max(dot(n, normalize(u_sun + v)), 0.0), 10.0);" \
"    float sheen = (0.3 * lit + 0.7 * lobe) * lit;" \
"    return sheen * (1.0 - shadowMarch(p));" \
"}" \

static const char g_lensRainShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_skyOpen;"
"uniform vec2 u_size;"
"uniform vec4 u_lens;"
"const float LENS_SLIDE = 0.09;"
"const float LENS_SLIDE_MOST = 0.7;"
"const int LENS_HISTORY = 128;"
"const float LENS_HISTORY_RATE = 16.0;"
"const int LENS_TRAIL = 4;"
"uniform float u_lensDrift[LENS_HISTORY];"
"float unpack2(vec2 c) { return c.x + c.y / 255.0; }"
"float lensHash(vec2 p) {"
"    vec3 p3 = fract(vec3(p.xyx) * 0.1031);"
"    p3 += dot(p3, p3.yzx + 33.33);"
"    return fract((p3.x + p3.y) * p3.z);"
"}"
"float g_lensShade = 1.06;"
"void lensDrop(vec2 px, vec2 c, float r, float aspect, float big, float fade, inout vec2 pull, inout float best)"
"{"
"    vec2 d = px - c;"
"    vec2 e = vec2(d.x / aspect, d.y);"
"    float body = 1.0 - dot(e, e) / (r * r);"
"    if (body <= 0.0) return;"
"    float show = smoothstep(0.0, 0.25, body) * fade;"
"    if (show <= best) return;"
"    best = show;"
"    float gather = mix(1.6, 2.8, clamp(r / big, 0.0, 1.0));"
"    pull = -d * (1.0 + gather);"
"    g_lensShade = 1.06;"
"}"
"float lensDriftAgo(float s)"
"{"
"    float f = clamp(s * LENS_HISTORY_RATE, 0.0, float(LENS_HISTORY - 1));"
"    int i = int(floor(f));"
"    int j = min(i + 1, LENS_HISTORY - 1);"
"    return mix(u_lensDrift[i], u_lensDrift[j], f - float(i));"
"}"
"vec2 lensTravel(float f, float side, float age, float alive, float rate, float sway, float cell, float drift0)"
"{"
"    float a = age * f;"
"    float drift = (lensDriftAgo(alive * (1.0 - f)) - drift0) * sway;"
"    return vec2(side * u_lens.z * 0.22 * a * a + drift, rate * alive * f) * cell;"
"}"
"void lensTrail(vec2 px, vec2 p[LENS_TRAIL + 1], float tip, float fade, inout vec2 pull, inout float best)"
"{"
"    for (int i = 0; i < LENS_TRAIL; ++i) {"
"        vec2 a = p[i], ab = p[i + 1] - a;"
"        float l2 = dot(ab, ab);"
"        float h = l2 > 0.0 ? clamp(dot(px - a, ab) / l2, 0.0, 1.0) : 0.0;"
"        vec2 d = px - (a + ab * h);"
"        float s = (float(i) + h) / float(LENS_TRAIL);"
"        float w = tip * mix(0.22, 0.6, s);"
"        float body = 1.0 - dot(d, d) / (w * w);"
"        if (body <= 0.0) continue;"
"        float show = smoothstep(0.0, 0.15, body) * fade * mix(0.55, 1.0, s);"
"        if (show <= best) continue;"
"        best = show;"
"        pull = -d * 5.0;"
"        g_lensShade = mix(0.7, 1.18, smoothstep(0.0, 0.7, body));"
"    }"
"}"
"void lensCell(vec2 px, vec2 id, float cell, float seed, float wet, float cluster, inout vec2 pull, inout float best)"
"{"
"    float h = lensHash(id + seed);"
"    float here = clamp((wet * u_lens.x * 0.6 - h) * 6.0, 0.0, 1.0);"
"    if (here <= 0.0) return;"
"    float period = mix(3.0, 6.0, lensHash(id + seed + 1.3));"
"    float tt = (u_lens.y + h * 37.0) / period;"
"    float cycle = floor(tt), t = fract(tt);"
"    float life = 0.9;"
"    if (t > life) return;"
"    float age = t / life;"
"    float alive = t * period;"
"    float big = cell * (cluster > 0.5 ? 0.08 : 0.24);"
"    float r = big * mix(0.55, 1.0, lensHash(id + cycle * 1.7 + seed));"
"    vec2 c = (id + vec2(lensHash(id + cycle * 0.37 + seed), lensHash(id + cycle * 0.71 + seed + 2.1))) * cell;"
"    float most = LENS_SLIDE_MOST * cell;"
"    float maxReach = (cluster > 0.5 ? 3.1 * r : r) + most + 1.0;"
"    vec2 dc = px - c;"
"    if (dot(dc, dc) > maxReach * maxReach) return;"
"    float side = c.x < u_size.x * 0.5 ? -1.0 : 1.0;"
"    float rate = u_lens.w * LENS_SLIDE * mix(0.7, 1.3, lensHash(id + cycle * 2.3 + seed)) * (1.0 - 0.5 * u_lens.z);"
"    float sway = mix(0.7, 1.3, lensHash(id + cycle * 5.9 + seed));"
"    float drift0 = lensDriftAgo(alive);"
"    vec2 travel = lensTravel(1.0, side, age, alive, rate, sway, cell, drift0);"
"    float gone = length(travel);"
"    if (gone > most) travel *= most / gone;"
"    float reach = (cluster > 0.5 ? 3.1 * r : r) + gone + 1.0;"
"    if (dot(dc, dc) > reach * reach) return;"
"    float fade = here * smoothstep(0.0, 0.04, t) * (1.0 - smoothstep(0.7, 1.0, age))"
"               * (1.0 - smoothstep(0.75 * most, most, gone));"
"    lensDrop(px, c + travel, r, mix(0.8, 1.0, lensHash(id + cycle * 3.7 + seed)), big, fade, pull, best);"
"    if (gone > 0.5 * r) {"
"        vec2 lo = min(c, c + travel) - (r + 0.35 * gone);"
"        vec2 hi = max(c, c + travel) + (r + 0.35 * gone);"
"        if (px.x >= lo.x && px.x <= hi.x && px.y >= lo.y && px.y <= hi.y) {"
"            vec2 p[LENS_TRAIL + 1];"
"            for (int k = 0; k <= LENS_TRAIL; ++k) {"
"                vec2 at = lensTravel(float(k) / float(LENS_TRAIL), side, age, alive, rate, sway, cell, drift0);"
"                float l = length(at);"
"                p[k] = c + (l > most ? at * (most / l) : at);"
"            }"
"            lensTrail(px, p, r, fade * smoothstep(0.5 * r, r, gone), pull, best);"
"        }"
"    }"
"    if (cluster < 0.5) return;"
"    vec2 dcc = px - (c + travel * 0.45);"
"    float cReach = 3.1 * r + 0.55 * gone;"
"    if (dot(dcc, dcc) > cReach * cReach) return;"
"    for (int k = 0; k < 5; ++k) {"
"        float n = float(k) + cycle * 7.0;"
"        if (lensHash(id + seed + n * 0.53) > 0.75) continue;"
"        float a = lensHash(id + seed + n * 3.1) * 6.2832;"
"        float apart = mix(1.35, 2.5, lensHash(id + seed + n * 1.7));"
"        float rs = r * mix(0.18, 0.42, lensHash(id + seed + n * 5.3));"
"        float lag = mix(0.25, 0.65, lensHash(id + seed + n * 2.9));"
"        lensDrop(px, c + vec2(cos(a), sin(a)) * apart * r + travel * lag, rs,"
"                 mix(0.8, 1.0, lensHash(id + seed + n * 4.1)), big, fade, pull, best);"
"    }"
"}"
"void main()"
"{"
"    float wet = unpack2(texture(u_skyOpen, vec2(0.5)).ba);"
"    if (wet <= 0.01) { o_color = vec4(0.5, 0.5, 0.0, 0.56); return; }"
"    vec2 px = v_uv * u_size;"
"    vec2 pull = vec2(0.0);"
"    float best = 0.0;"
"    float coarse = u_size.y / 2.7, fine = u_size.y / 10.0;"
"    vec2 a = floor(px / coarse) - 1.0, b = floor(px / fine) - 1.0;"
"    for (int j = 0; j < 3; ++j)"
"        for (int i = 0; i < 3; ++i) {"
"            lensCell(px, a + vec2(float(i), float(j)), coarse, 0.0, wet, 1.0, pull, best);"
"            lensCell(px, b + vec2(float(i), float(j)), fine, 17.3, wet, 0.0, pull, best);"
"        }"
"    if (best <= 0.0) { o_color = vec4(0.5, 0.5, 0.0, 0.56); return; }"
"    vec2 pullUv = pull / u_size;"
"    o_color = vec4(clamp(0.5 + pullUv * 2.0, 0.0, 1.0), clamp(best, 0.0, 1.0), clamp(g_lensShade - 0.5, 0.0, 1.0));"
"}";

static const char g_lightPostShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_light;"
"uniform sampler2D u_source;"
"uniform sampler2D u_bright;"
"uniform vec2 u_size;"
"uniform vec2 u_centre;"
"uniform float u_halo;"
"uniform float u_flare;"
"uniform float u_trailOn;"
"uniform float u_bloom;"
"void main()"
"{"
"    vec3 add = vec3(0.0);"
"    if (u_halo > 0.0) {"
"        vec3 halo = textureLod(u_light, v_uv, 2.0).rgb * 0.45 + textureLod(u_light, v_uv, 3.5).rgb * 0.35"
"                  + textureLod(u_light, v_uv, 5.0).rgb * 0.30;"
"        add += halo * u_halo;"
"        if (u_flare > 0.0) {"
"            vec3 flare = vec3(0.0);"
"            for (int i = 1; i <= 6; ++i) {"
"                float o = float(i) * 6.5 / u_size.x;"
"                float w = exp(-float(i) * 0.42);"
"                flare += (textureLod(u_light, v_uv + vec2(o, 0.0), 2.0).rgb"
"                        + textureLod(u_light, v_uv - vec2(o, 0.0), 2.0).rgb) * w;"
"            }"
"            add += flare * 0.21 * u_flare;"
"        }"
"    }"
"    if (u_trailOn > 0.0 && texture(u_source, v_uv).a >= 0.5) {"
"        vec2 away = v_uv * u_size - u_centre;"
"        vec3 trail = vec3(0.0);"
"        for (int i = 1; i <= 10; ++i) {"
"            float t = float(i) / 10.0;"
"            vec2 at = (u_centre + away / (1.0 + u_trailOn * t)) / u_size;"
"            trail = max(trail, textureLod(u_light, at, 1.5).rgb * (1.0 - smoothstep(0.8, 1.0, t)));"
"        }"
"        add += max(trail * 1.6 - textureLod(u_light, v_uv, 0.0).rgb, 0.0);"
"    }"
"    if (u_bloom > 0.0) {"
"        vec3 glow = textureLod(u_bright, v_uv, 1.0).rgb * 0.30 + textureLod(u_bright, v_uv, 2.0).rgb * 0.25"
"                  + textureLod(u_bright, v_uv, 3.0).rgb * 0.20 + textureLod(u_bright, v_uv, 4.0).rgb * 0.15"
"                  + textureLod(u_bright, v_uv, 5.0).rgb * 0.10;"
"        add += glow * u_bloom;"
"    }"
"    o_color = vec4(clamp(add * 0.5, 0.0, 1.0), 1.0);"
"}";

static const char g_compositeShader[] =
"in vec2 v_uv;"
"\n#ifdef NFS_LEAN\n"
"flat in vec2 v_once;"           // the exposure's gain, how much of the sun is seen: the whole picture's, worked out at its corners
"\n#endif\n"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_source;"
"uniform sampler2D u_bright;"
"uniform vec2 u_pixel;"
"uniform float u_bloom;"
"uniform vec3 u_grade;"      // saturation, contrast, on
"uniform vec3 u_tint;"
"uniform bool u_aa;"
"uniform bool u_smaa;"
"uniform sampler2D u_smaaResult;"
"uniform sampler2D u_depth;"
"uniform float u_shadow;"
"uniform sampler2D u_shadowMask;"
"uniform bool u_shadowHalf;"
"uniform float u_ao;"           /* NFS_SSAO: the ambient occlusion's strength, 0 for none */
"uniform sampler2D u_aoBlurred;"  /* and it, blurred, at half size (g_aoBlurShader) */
"uniform float u_carSun;"       /* NFS_CAR_SUN times the weather's, 0 for none: u_shadowMask's g */
"uniform vec3 u_sun;"
"uniform vec2 u_scale;"
"uniform vec2 u_centre;"
"uniform vec3 u_up;"
"uniform vec2 u_size;"
"uniform float u_blur;"
"uniform int u_blurPass;"        // 1: this draw is the blur's own, at half size (blurHalf), into u_blurred
"uniform float u_blurHalf;"      // 1: the blur is read from u_blurred, not worked out here
"uniform sampler2D u_blurred;"   // the half-size blur: rgb times how much, a how much
"float g_blurTook = 0.0;"        // motionBlur's: how much it smeared the pixel, 0 to 1
"uniform vec3 u_camR0;"   // R's rows: a point in this view was at p.x R0 + p.y R1 + p.z R2 + u_camT a tick ago
"uniform vec3 u_camR1;"
"uniform vec3 u_camR2;"
"uniform vec3 u_camT;"
"uniform float u_camOn;"
"uniform float u_fringe;"   // NFS_BLUR_FRINGE, 0 for none
"uniform float u_nightLift;"   // NFS_NIGHT_LIGHT at night, else 0
"uniform float u_blurDebug;"   // NFS_BLUR_TRACE=2: what the blur did, in colours
"uniform float u_flare;"   // NFS_LIGHT_FLARE: the lamps' sideways streak
"uniform float u_blurDepth;"   // NFS_BLUR_MODE: 1 the streak by depth and distance from the middle, 0 the two triangles
"uniform float u_blurRadius;"   // where the blurred triangles' tips are: 1 at the edges' middles, 0 at the picture's
"uniform sampler2D u_light;"
"uniform float u_halo;"
"uniform float u_trailOn;"
"uniform float u_glare;"
"uniform vec2 u_glareAt;"
"uniform vec3 u_glareTint;"
"uniform sampler2D u_adapt;"
"uniform vec4 u_exposure;"   // strength, dead zone, most up, most down (stops)
"uniform sampler2D u_skyOpen;"   // r: the sky overhead, g: the snow still on the glass, b, a: how wet the lens is
"uniform vec4 u_lens;"           // amount (0 for none), seconds, speed share (0 to 1), slide (NFS_LENS_RAIN_SLIDE)
"uniform sampler2D u_snowSprites;"
"uniform vec4 u_snow;"           // amount (0 to 1, eased), seconds, the speed's (1 to 2.5 times, eased), unused
"uniform sampler2D u_lensMap;"
"uniform float u_lensOn;"
"uniform sampler2D u_lightPost;"
"uniform float u_lightPostOn;"
"uniform float u_stops;"
"uniform vec3 u_lightning;"   // NFS_LIGHTNING: the flash, the bolt's brightness (0 for none), its seed
"uniform vec2 u_emp;"         // NFS_EMP: the flash (0 for none), the seed of the bands it tears
"uniform vec4 u_boltLine;"    // the bolt's top x, y and foot x, y, the picture's pixels (as u_glareAt)
"float luma(vec3 c) { return dot(c, vec3(0.299, 0.587, 0.114)); }"
"float lensHash(vec2 p) {"
"    vec3 p3 = fract(vec3(p.xyx) * 0.1031);"
"    p3 += dot(p3, p3.yzx + 33.33);"
"    return fract((p3.x + p3.y) * p3.z);"
"}"
/* Snow on the glass: pixel-art clumps of wet snow (assets/snowflakes,
 * u_snowSprites; tools/generate_snowflakes.py) in cells of a field
 * over the view, falling down it -- each column a little faster or slower than
 * the next.  Each cell's flake lives SNOW_LIFE seconds, melting down through
 * the atlas's shrink stages from SNOW_SHRINK_FROM, and the cell then rests a
 * while before a new one -- its own sprite, size, place and mirroring -- lands
 * there.  Big flakes and small ones are different sprites.  Read texel by texel
 * at a whole number of screen pixels each, so they stay pixel art.  How many
 * cells have one is how much snow lies on the glass (the sky texel's g, let go
 * of slowly under a roof) by the weather's share (u_snow.x) and the speed's
 * (u_snow.z), both eased on the CPU; a flake whose cell drops out of that share
 * fades rather than blinking.  None bends the picture as the drops do. */
"vec3 snowOnScreen(vec2 uv, vec3 color)"
"{"
"    if (u_snow.x <= 0.0) return color;"
"    float onGlass = texture(u_skyOpen, vec2(0.5)).g;"   /* how much of it is still on the glass, let go of slowly under a roof */
"    float amount = u_snow.x * onGlass;"
"    if (amount <= 0.002) return color;"
"    vec2 px = vec2(uv.x, 1.0 - uv.y) * u_size;"   /* px.y grows up the view */
"    float cell = clamp(u_size.y / 9.0, 56.0, 120.0);"
"    float unit = u_size.y / SNOW_BASE_HEIGHT;"
"    float maxHalf = 0.5 * SNOW_TILE * max(1.0, floor(unit * 2.0 + 0.5)) + 2.0;"
"    float column = floor(px.x / cell);"
"    float seen = min(mix(0.07, 0.30, amount) * u_snow.z, 0.95);"
"    float t = u_snow.y;"
"    vec3 result = color;"
"    for (int i = -1; i <= 1; ++i) {"
"        float x = column + float(i);"
"        if (abs(px.x - (x + 0.5) * cell) > 0.25 * cell + maxHalf) continue;"
"        float fall = -t * cell / 6.0 * mix(0.8, 1.2, lensHash(vec2(x, 87.3)));"
"        float row = floor((px.y - fall) / cell);"
"        for (int j = -1; j <= 1; ++j) {"
"            vec2 home = vec2(x, row + float(j));"
"            float period = SNOW_LIFE + mix(SNOW_REST_LEAST, SNOW_REST_MOST, lensHash(home + 3.1));"
"            float clock = t + lensHash(home + 5.3) * period;"
"            float life = floor(clock / period);"
"            float age = clock - life * period;"
"            if (age >= SNOW_LIFE) continue;"
"            vec2 id = home + vec2(life * 0.137, life * 0.311);"   /* each life its own flake */
"            float seed = lensHash(id + vec2(23.7, 71.9));"
"            if (seed > seen) continue;"
"            vec2 baseCenter = (home + vec2(mix(0.30, 0.70, lensHash(id + 4.7)),"
"                                           mix(0.30, 0.70, lensHash(id + 9.7)))) * cell"
"                              + vec2(0.0, fall);"
"            if (abs(px.y - baseCenter.y) > maxHalf || abs(px.x - baseCenter.x) > maxHalf + cell * 0.035) continue;"
"            float sway = sin(t * 0.7 + seed * 6.2832) * cell * 0.035;"
"            vec2 center = baseCenter + vec2(sway, 0.0);"
"            bool big = lensHash(id + 18.1) < SNOW_BIG_SHARE;"
"            float size = lensHash(id + 61.7);"
"            float scale = max(1.0, floor(unit * (big ? mix(1.5, 2.0, size) : mix(1.0, 1.5, size)) + 0.5));"
"            vec2 texel = floor((px - (floor(center) - SNOW_TILE * 0.5 * scale)) / scale);"
"            if (any(lessThan(texel, vec2(0.0))) || any(greaterThanEqual(texel, vec2(SNOW_TILE)))) continue;"
"            if (lensHash(id + 27.3) < 0.5) texel.x = SNOW_TILE - 1.0 - texel.x;"   /* mirrored or not; never turned, which would break the pixels */
"            float sprite = floor(lensHash(id + 41.9) * (big ? SNOW_BIG : SNOW_SMALL)) + (big ? 0.0 : SNOW_BIG);"
"            float stage = min(floor(clamp((age - SNOW_SHRINK_FROM) / (SNOW_LIFE - SNOW_SHRINK_FROM), 0.0, 1.0)"
"                                    * SNOW_STAGES), SNOW_STAGES - 1.0);"
"            vec4 flake = texelFetch(u_snowSprites, ivec2(int(sprite * SNOW_TILE + texel.x),"
"                                    int(stage * SNOW_TILE + SNOW_TILE - 1.0 - texel.y)), 0);"
"            if (flake.a <= 0.0) continue;"
"            float edgeFade = smoothstep(0.0, cell * 0.5, center.y)"
"                           * (1.0 - smoothstep(u_size.y - cell * 0.5, u_size.y, center.y));"
"            float landing = clamp(age / SNOW_LANDING, 0.0, 1.0) * clamp((SNOW_LIFE - age) / SNOW_GOING, 0.0, 1.0);"
"            float share = clamp((seen - seed) / SNOW_SHARE_FADE, 0.0, 1.0);"
"            float weight = edgeFade * landing * share * mix(0.6, 0.9, lensHash(id + 53.1));"
"            result = result * (1.0 - flake.a * weight) + flake.rgb * weight;"
"        }"
"    }"
"    return result;"
"}"
/* Auto-exposure (above): the eye's brightness against the usual, in stops. */
"float exposureGain()"
"{"
"\n#ifdef NFS_LEAN\n"
"    return v_once.x;"
"\n#endif\n"
"    vec4 a = texture(u_adapt, vec2(0.5));"
"    float stops = ((a.b + a.a / 255.0) - (a.r + a.g / 255.0)) * u_stops;"
"    float d = sign(stops) * max(abs(stops) - u_exposure.y, 0.0) * u_exposure.x;"
"    return exp2(clamp(d, -u_exposure.w, u_exposure.z));"
"}"
NFS_SUN_SHADOW_GLSL
/* The same at half size (NFS_SHADOW_HALF): the rays marched for a quarter of the
 * pixels into u_shadowMask (g_shadowMaskShader) and read back filtered; what is
 * level, the sky and the cars still tested pixel by pixel, so the shadows keep
 * off the walls and the cars as sharply as before. */
/* The ambient occlusion (NFS_SSAO: worked out at half size in
 * g_shadowMaskShader, blurred in g_aoBlurShader): from the four half-size texels round the pixel,
 * each as near as bilinear and as like in depth -- its depth taken where it
 * was worked out -- so it does not bleed over an edge onto what is far
 * behind or in front. */
"float aoUp(vec2 uv, float srcAlpha)"
"{"
"    if (srcAlpha < 0.5) return 0.0;"
"\n#ifdef NFS_LEAN\n"
"    if (textureLod(u_aoBlurred, uv, 0.0).r <= 0.0) return 0.0;"   /* the same four texels at once: nothing in any */
"\n#endif\n"
"    float d = texture(u_depth, uv).r;"
"    if (d >= 0.9999) return 0.0;"
"    float z = 1.0 / max(1.0 - d, 1e-5);"
"    if (z > 46.0) return 0.0;"
"    ivec2 halfSize = textureSize(u_aoBlurred, 0);"
"    vec2 h = uv * vec2(halfSize) - 0.5;"
"    vec2 base = floor(h);"
"    vec2 f = h - base;"
"    float sum = 0.0, weight = 0.0;"
"    for (int j = 0; j < 2; ++j)"
"        for (int i = 0; i < 2; ++i) {"
"            ivec2 t = clamp(ivec2(base) + ivec2(i, j), ivec2(0), halfSize - 1);"
"            float zt = viewZ((vec2(t) * 2.0 + 0.5) / u_size);"
"            float near = max(1.0 - abs(zt - z) / (0.05 * z + 0.1), 0.0);"
"            float w = ((i == 0 ? 1.0 - f.x : f.x) * (j == 0 ? 1.0 - f.y : f.y) + 1e-4) * near;"
"            sum += texelFetch(u_aoBlurred, t, 0).r * w;"
"            weight += w;"
"        }"
"    return weight > 1e-5 ? sum / weight : 0.0;"
"}"
"float sunShadowHalf(vec2 uv, float srcAlpha)"
"{"
"    if (srcAlpha < 0.5) return 0.0;"
"    float mask = texture(u_shadowMask, uv + 0.5 / u_size).r;"
"    if (mask <= 0.002) return 0.0;"
"    vec3 p;"
"    float level = shadowLevel(uv, p);"
"    if (level <= 0.0) return 0.0;"
"    return mask * level * shadowEdge(uv);"
"}"
/* Speed you can feel, 2 (initPost, NFS_MOTION_BLUR): the world streaking out
 * from the middle at speed, as a star field does.  What is blurred is the left
 * and the right of the four triangles the picture's two diagonals cut it into
 * -- growing with the speed: each a triangle of the same shape, its tip moving
 * in from the middle of its edge (u_blurRadius, 1 there at 80 km/h and under,
 * nothing blurred) to the picture's middle at 250 km/h and over (the whole
 * triangle; none of it at night).  The top and bottom triangles -- the sky
 * ahead, the road under the car -- are never streaked.  (Two side bands came
 * before, and an ellipse before them.)  A pixel in a triangle is smeared along
 * the line from the middle through it, back towards the middle -- the further
 * past the triangle's edge, the faster (u_blur, the speed's share times
 * NFS_MOTION_BLUR times 2) and the nearer it is (as a star near the eye crosses
 * the screen fastest: 20 m / its distance, between 0.3 and 1.6) the longer, to
 * at most 4% of the view's height at the triangle's edge, growing with the square
 * of how far across the triangle the pixel is to 12% at the picture's edge.
 * The triangles are stretched outwards too, more the further out: a pixel's
 * streak starts back towards the middle by up to 3.5% of the height (warp,
 * the same square, by the speed), so what is near the triangle's edge is pulled
 * out across it -- a warp at no cost, the samples merely start further in.
 * Eight samples, their start jittered pixel by pixel so a long streak does not
 * show as copies.
 * Left sharp, and never taken into a smear: the cars (0 in the picture's
 * alpha) and what the wheels throw off the ground -- grains, grass blades,
 * chips of ice (0.6 in it, drawParticles' kSharpAlpha: anything under
 * BLUR_SHARP; smeared at speed they were all but gone, 2026-12-14); the lamps (where the light layer is lit, while it is drawn: u_halo
 * or u_trailOn; each sample tested too, or a tail light at night bled grainy
 * red streaks into the road beside it) and the sky -- so the sun, and its glare, added
 * after, stay sharp. */
"const float BLUR_SHARP = 0.9;"   /* the picture's alpha under this: a car (0) or a thrown particle (0.6), never smeared */
"const float LAMP_LIT = 0.04;"   /* the light layer's brightest channel over this: a lamp's pixel */
/* The blur by depth has no edge anywhere: everything that ends it fades. */
"const float BLUR_CALM = 0.6;"            /* how far from the middle (1: the picture's edge) the streaks have grown to their whole length */
"const vec2 BLUR_FAR = vec2(120.0, 400.0);"   /* metres: the streaks shorten from the first to nothing at the second */
"const vec2 BLUR_FADE_PX = vec2(1.0, 3.0);"   /* pixels of streak: sharp at the first and under, all blur from the second */
"bool lampAt(vec2 uv)"
"{"
"    vec3 l = textureLod(u_light, uv, 0.0).rgb;"
"    return max(l.r, max(l.g, l.b)) > LAMP_LIT;"
"}"
"vec3 motionBlur(vec2 uv, vec3 c)"
"{"
"    bool debug = u_blurDebug > 0.0;"
"    if (debug && u_blur <= 0.0) return mix(c, vec3(1.0, 0.0, 1.0), 0.35);"   /* magenta: no blur sent */
"    vec2 fromMiddle = (uv - 0.5) * 2.0;"
"    float over = abs(fromMiddle.x) - abs(fromMiddle.y) - u_blurRadius;"
"    float calm = 1.0;"
"    if (u_blurDepth > 0.5) {"
/* By depth (NFS_BLUR_MODE=depth, the default): no triangles; how far a pixel
 * is from the middle decides how long its streak is, and how near it is
 * (below) how much more. No clear patch in the middle: the streaks grow
 * smoothly from nothing there (calm), so no edge between sharp and blurred
 * shows. (A clear patch, shrinking with the speed, showed as an ellipse: the
 * streaks began at its edge at more than half their length.) */
"        float out01 = length(fromMiddle);"
"        calm = smoothstep(0.0, BLUR_CALM, out01);"
"        over = min(out01 / 1.2, 1.0) * (1.0 - u_blurRadius);"
"        if (u_blurRadius > 0.999) over = 0.0;"
"    }"
"    if (over <= 0.0) return debug ? c * 0.5 : c;"                            /* dark: left sharp */
"    if (texture(u_source, uv).a < BLUR_SHARP) return debug ? vec3(1.0, 0.0, 0.0) : c;"   /* red: a car, or a thrown particle */
"    float d = texture(u_depth, uv).r;"
"    if (d >= 0.9999) return debug ? vec3(0.0, 0.3, 1.0) : c;"                  /* blue: the sky */
"    bool lamps = u_halo > 0.0 || u_trailOn > 0.0;"
"    if (lamps && lampAt(uv)) return debug ? vec3(1.0, 1.0, 0.0) : c;"   /* yellow: a lamp */
"    float z = 1.0 / max(1.0 - d, 1e-5);"
"    float near = clamp(20.0 / max(z, 1.0), 0.3, 1.6);"
"    if (u_blurDepth > 0.5) {"   /* the near more, the far none */
"        calm *= 1.0 - smoothstep(BLUR_FAR.x, BLUR_FAR.y, z);"
"        if (calm <= 0.0) return debug ? c * 0.5 : c;"
"        near = clamp(24.0 / max(z, 1.0), 0.1, 2.0) * calm;"
"    }"
"    float side = clamp(over / max(1.0 - u_blurRadius, 0.05), 0.0, 1.0);"
"    float aggr = side * side;"
"    float most = (0.04 + 0.08 * aggr) * u_size.y;"
"    float len = min(over * u_blur * near * 0.18 * (0.6 + 1.4 * aggr) * u_size.y, most);"
"    if (u_blurDepth < 0.5 && len < 1.0) return debug ? c * 0.5 : c;"
"    vec2 dir = normalize(fromMiddle * u_size);"
"    vec2 warp = dir * (aggr * min(u_blur, 4.0) * 0.25 * 0.035 * u_size.y);"
"    vec2 trail = dir * len;"
/* Where the camera's motion is known, the streak follows how this pixel
 * actually moved over the last tick: its place in the view from the depth
 * (as the sun's shadows find it), where that was in the last tick's view, and
 * the two through the projection.  So the road streaks along itself, what
 * stands close beside it streaks hard, what is far hardly at all -- and in a
 * turn the whole picture is smeared sideways with it. */
"    if (u_camOn > 0.5) {"
"        vec3 p = vec3((uv * u_size - u_centre) * z / u_scale, z);"
"        vec3 q = p.x * u_camR0 + p.y * u_camR1 + p.z * u_camR2 + u_camT;"
"        if (q.z > 0.5) {"
"            vec2 was = q.xy * u_scale / q.z + u_centre;"
"            vec2 moved = uv * u_size - was;"
"            vec2 streak = moved * (0.35 * u_blur * calm) * (0.6 + 1.4 * aggr);"
"            float l = length(streak);"
"            trail = l > most ? streak * (most / l) : streak;"
"        }"
"    }"
/* A streak of a pixel or so is as good as sharp: left out, its samples saved.
 * Past that the blur comes in over the next pixels of length, and the warp
 * with it, so where it starts does not show. */
"    float longPx = length(trail);"
"    float took = smoothstep(BLUR_FADE_PX.x, BLUR_FADE_PX.y, longPx);"
"    if (took <= 0.0) return debug ? c * 0.5 : c;"
"    if (debug) return mix(c, vec3(0.0, 1.0, 0.0), took * (0.25 + 0.75 * longPx / (0.12 * u_size.y)));"   /* green: blurred, by how long */
"    warp *= took;"
"    float jitter = fract(sin(dot(uv * u_size, vec2(12.9898, 78.233))) * 43758.5453);"
/* A faint lens fringe (NFS_BLUR_FRINGE): the same samples weighed apart by
 * colour along the streak -- red more at its head, blue more at its tail -- so
 * each channel's streak sits a little behind the other's, more the further
 * out and the faster; no sample more. */
"    float fringe = u_fringe * aggr * min(u_blur, 4.0) * 0.25;"
"    vec3 sum = vec3(0.0);"
"    vec3 n = vec3(0.0);"
"    int many = 8;"
"\n#ifdef NFS_LEAN\n"
"    many = clamp(int(longPx * 0.5) + 3, 3, 8);"   /* a short streak: two pixels a sample at most, each read being two of them wide */
"\n#endif\n"
"    for (int i = 0; i < many; ++i) {"
"        float t = (float(i) + jitter) / float(many);"
"        vec2 at = uv - (warp + trail * t) / u_size;"
"        vec4 s = texture(u_source, at);"
"        if (s.a < BLUR_SHARP) continue;"
"        if (lamps && lampAt(at)) continue;"   /* a lamp is never smeared into the road beside it */
"        float w = 1.0 - 0.6 * t;"
"        float lean = fringe * (0.5 - t) * 2.0;"
"        vec3 wc = w * vec3(1.0 + lean, 1.0, 1.0 - lean);"
"        sum += s.rgb * wc;"
"        n += wc;"
"    }"
"    if (n.g <= 0.0) return c;"
"    g_blurTook = took;"
"    vec3 smeared = sum / max(n, vec3(1e-4));"
"    return u_blurPass == 1 ? smeared : mix(c, smeared, took);"   /* at half size the composite does the mixing */
"}"
"vec3 fxaa(vec2 uv)"
"{"
"    vec3 nw = texture(u_source, uv + vec2(-1.0, -1.0) * u_pixel).rgb;"
"    vec3 ne = texture(u_source, uv + vec2( 1.0, -1.0) * u_pixel).rgb;"
"    vec3 sw = texture(u_source, uv + vec2(-1.0,  1.0) * u_pixel).rgb;"
"    vec3 se = texture(u_source, uv + vec2( 1.0,  1.0) * u_pixel).rgb;"
"    vec3 m  = texture(u_source, uv).rgb;"
"    float lnw = luma(nw), lne = luma(ne), lsw = luma(sw), lse = luma(se), lm = luma(m);"
"    float lo = min(lm, min(min(lnw, lne), min(lsw, lse)));"
"    float hi = max(lm, max(max(lnw, lne), max(lsw, lse)));"
"    if (hi - lo < max(0.0312, hi * 0.125)) return m;"
"    vec2 dir = vec2(-((lnw + lne) - (lsw + lse)), (lnw + lsw) - (lne + lse));"
"    float reduce = max((lnw + lne + lsw + lse) * 0.03125, 1.0 / 128.0);"
"    float scale = 1.0 / (min(abs(dir.x), abs(dir.y)) + reduce);"
"    dir = clamp(dir * scale, vec2(-8.0), vec2(8.0)) * u_pixel;"
"    vec3 a = 0.5 * (texture(u_source, uv + dir * (1.0 / 3.0 - 0.5)).rgb"
"                  + texture(u_source, uv + dir * (2.0 / 3.0 - 0.5)).rgb);"
"    vec3 b = a * 0.5 + 0.25 * (texture(u_source, uv - dir * 0.5).rgb + texture(u_source, uv + dir * 0.5).rgb);"
"    float lb = luma(b);"
"    return (lb < lo || lb > hi) ? a : b;"
"}"
/* The sun's glare (initPost, NFS_SUN_GLARE): by day and with no weather, the
 * sun where the light the cars are lit by comes from (u_glareAt, in the
 * picture's pixels; u_glare already less the further it is off the screen).
 * How much of it is seen: of sixteen points round it, those where the depth
 * buffer is the sky's or as far (over 250 m: the sky is drawn with a depth of
 * its own) -- behind trees, hills and buildings it dims, and
 * flickers through gaps.  Then a small hot core, a warm haze round it, a few
 * faint ghosts of the lens along the line from it through the middle of the
 * picture, and the blacks raised a little. */
"float glareSeen()"
"{"
"\n#ifdef NFS_LEAN\n"
"    return v_once.y;"
"\n#endif\n"
"    float seen = 0.0, n = 0.0;"
"    for (int i = 0; i < 16; ++i) {"
"        float a = float(i) * 2.39996;"
"        float r = (0.2 + 0.8 * fract(float(i) * 0.618)) * 0.025 * u_size.y;"
"        vec2 p = clamp(u_glareAt + vec2(cos(a), sin(a)) * r, vec2(1.0), u_size - 1.0);"
"        seen += step(0.996, texture(u_depth, p / u_size).r);"
"        n += 1.0;"
"    }"
"    return seen / n;"
"}"
"vec3 glare(vec3 c)"
"{"
"    float g = u_glare * glareSeen();"
"    if (g <= 0.0) return c;"
"    vec2 px = v_uv * u_size;"
"    vec2 d = (px - u_glareAt) / u_size.y;"
"    float r = length(d);"
"    vec3 warm = u_glareTint;"
"    float haze = 1.0 * exp(-r * r / 0.0012) + 0.35 * exp(-r / 0.09) + 0.12 * exp(-r / 0.4);"
"    vec3 add = warm * haze;"
"    vec2 mid = u_size * 0.5;"
"    const float along[4] = float[4](-0.35, -0.7, -1.1, 0.5);"
"    const float size[4] = float[4](0.022, 0.06, 0.035, 0.014);"
"    const vec3 hue[4] = vec3[4](vec3(0.55, 0.75, 1.0), vec3(0.6, 1.0, 0.75), vec3(1.0, 0.7, 0.45), vec3(0.85, 0.8, 1.0));"
"    for (int k = 0; k < 4; ++k) {"
"        vec2 at = mid + (u_glareAt - mid) * along[k];"
"        float rad = size[k] * u_size.y;"
"        float e = length(px - at) / rad;"
"        float disc = (1.0 - smoothstep(0.75, 1.0, e)) * (0.6 + 0.4 * smoothstep(0.3, 0.95, e));"
"        add += hue[k] * disc * 0.08;"
"    }"
"    c += add * g;"
"    return c + (1.0 - c) * 0.05 * g;"
"}"
/* Lightning in night rain (NFS_LIGHTNING, native_lightning.cpp).  The flash:
 * the world lit by it -- the darks lifted towards their square root, a cool
 * light, kept short of white -- and the sky (the depth's far plane, as
 * g_skyOpenShader takes it) lit more, most of all round the bolt.  The bolt:
 * a zigzag from u_boltLine's top to its foot -- three octaves of straight
 * lines between hashed points, each finer and smaller, so it breaks as a real
 * one does -- and up to three branches off its upper part, thinner and fading
 * to nothing at their ends: a white core and a violet glow round it, on the
 * sky's pixels alone, so what stands against the sky stands in front of it. */
"float boltHash(float n) { return fract(sin(n * 91.345 + u_lightning.z * 17.17) * 43758.5453); }"
"float zigzag(float x, float salt)"
"{"
"    float i = floor(x);"
"    return mix(boltHash(i + salt), boltHash(i + 1.0 + salt), x - i) * 2.0 - 1.0;"
"}"
"float boltPath(float s, float salt)"
"{"
"    return 0.07 * zigzag(s * 5.0, salt) + 0.035 * zigzag(s * 13.0, salt + 31.0) + 0.013 * zigzag(s * 37.0, salt + 57.0);"
"}"
/* How far px is from the stroke a to b, in pixels, its zigzag's slope taken
 * out so a steep piece is as thick as the rest; along: 0 at a, 1 at b. */
"float boltStroke(vec2 px, vec2 a, vec2 b, float salt, out float along)"
"{"
"    vec2 d = b - a;"
"    float len = max(length(d), 1.0);"
"    vec2 u = d / len;"
"    vec2 r = px - a;"
"    along = dot(r, u) / len;"
"    float s = clamp(along, 0.0, 1.0);"
"    float e = 0.002;"
"    float slope = (boltPath(s + e, salt) - boltPath(s - e, salt)) / (2.0 * e);"
"    float off = (dot(r, vec2(-u.y, u.x)) - boltPath(s, salt) * len) / sqrt(1.0 + slope * slope);"
"    return length(vec2(off, (along - s) * len));"
"}"
"vec3 lightningFlash(vec3 c)"
"{"
"    float f = u_lightning.x;"
"    vec3 cool = vec3(0.78, 0.84, 1.0);"
"    c = mix(c, sqrt(max(c, vec3(0.0))) * cool, clamp(f * 0.6, 0.0, 0.8));"
"    return c + cool * f * 0.03;"
"}"
/* The EMP's pulse (native_emp.cpp): a blue vignette -- the picture's edges
 * lit blue, strongest in its corners and nothing at its middle, over what is
 * there rather than darkening it -- as strong as u_emp.x, which native_emp.cpp
 * pulses twice as it hits. */
"vec3 empFlash(vec2 uv, vec3 c)"
"{"
"    float f = u_emp.x;"
"    vec2 d = (uv - 0.5) * vec2(u_size.x / max(u_size.y, 1.0), 1.0);"
"    float edge = smoothstep(0.28, 0.95, length(d));"
"    vec3 blue = vec3(0.18, 0.5, 1.0);"
"    c = mix(c, max(c, blue), edge * f * 0.8);"
"    return c + blue * edge * edge * f * 0.45;"
"}"
"vec3 lightningSky(vec2 uv, vec3 c)"
"{"
"    if (texture(u_depth, uv).r < 0.996) return c;"
"    vec2 px = uv * u_size;"
"    float h = u_size.y;"
"    vec2 top = u_boltLine.xy, foot = u_boltLine.zw;"
"    vec3 cool = vec3(0.72, 0.78, 1.0);"
"    float along;"
"    float d = boltStroke(px, top, foot, 0.0, along);"
/* The clouds lit: some all over, more round the bolt. */
"    c += cool * u_lightning.x * (0.1 + 0.45 * exp(-d / (0.25 * h)));"
"    if (u_lightning.y <= 0.0) return c;"
"    float len = max(length(foot - top), 1.0);"
"    if (d > 0.5 * len + 0.05 * h) return c;"   /* far from it and its branches: nothing more */
"    float w = h * 0.0017 * (1.0 - 0.4 * clamp(along, 0.0, 1.0));"
"    float core = 1.0 - smoothstep(w * 0.5, w * 1.6, d);"
"    float glow = exp(-d / (h * 0.012));"
"    vec2 u = (foot - top) / len;"
"    vec2 n = vec2(-u.y, u.x);"
"    for (int k = 0; k < 3; ++k) {"
"        float fk = float(k) * 7.0;"
"        if (boltHash(fk + 3.0) > 0.8) continue;"
"        float s0 = mix(0.12, 0.6, boltHash(fk + 1.0));"
"        vec2 at = top + u * s0 * len + n * boltPath(s0, 0.0) * len;"
"        float turn = (boltHash(fk + 2.0) > 0.5 ? 1.0 : -1.0) * mix(0.35, 0.8, boltHash(fk + 4.0));"
"        vec2 way = vec2(u.x * cos(turn) - u.y * sin(turn), u.x * sin(turn) + u.y * cos(turn));"
"        float reach = len * mix(0.18, 0.38, boltHash(fk + 5.0));"
"        float ba;"
"        float bd = boltStroke(px, at, at + way * reach, 11.0 + fk * 2.0, ba);"
"        float fade = 1.0 - clamp(ba, 0.0, 1.0);"
"        core = max(core, (1.0 - smoothstep(w * 0.3, w * 1.1, bd)) * fade * 0.8);"
"        glow += exp(-bd / (h * 0.008)) * fade * 0.4;"
"    }"
"    return c + (vec3(0.94, 0.92, 1.0) * core * 1.3 + vec3(0.55, 0.58, 1.0) * glow * 0.35) * u_lightning.y;"
"}"
"void main()"
"{"
/* The blur's own draw (blurHalf): each pixel of the half-size target, at the
 * corner of four of the picture's, so the one read of u_source is their
 * average; what the blur made of it, times how much it smeared, and how much. */
"    if (u_blurPass == 1) {"
"        vec3 b = motionBlur(v_uv, texture(u_source, v_uv).rgb);"
"        o_color = vec4(b * g_blurTook, g_blurTook);"
"        return;"
"    }"
"    vec4 src = texture(u_source, v_uv);"
"    vec3 c = u_smaa ? texture(u_smaaResult, v_uv).rgb : u_aa ? fxaa(v_uv) : src.rgb;"
"    if (u_blurHalf > 0.5) {"
"        if (src.a >= BLUR_SHARP) {"   /* a car's pixel, or a thrown particle's, stays sharp */
"            vec4 b = texture(u_blurred, v_uv);"
"            c = c * (1.0 - b.a) + b.rgb;"
"        }"
"    } else if (u_blur > 0.0 || u_blurDebug > 0.0)"
"        c = motionBlur(v_uv, c);"
"    if (u_lensOn > 0.5) {"
"        vec4 lm = texture(u_lensMap, v_uv);"
"        if (lm.b > 0.004) {"
"            vec2 seen = clamp(v_uv + (lm.rg - 0.5) * 0.5, vec2(0.0), vec2(1.0));"
"            c = mix(c, texture(u_source, seen).rgb * (lm.a + 0.5), lm.b);"
"        }"
"    }"
"    if (u_ao > 0.0)"
"        c *= 1.0 - u_ao * aoUp(v_uv, src.a);"
"    if (u_shadow > 0.0)"
"        c *= 1.0 - u_shadow * (u_shadowHalf ? sunShadowHalf(v_uv, src.a) : sunShadow(v_uv));"
/* The sun's sheen on the cars' paint (carSheen, at half size in u_shadowMask's
 * g): a warm light, half its own colour and half the paint's, so a tyre takes
 * little of it; on a car's own pixels only, so none spills round it. */
"    if (u_carSun > 0.0 && src.a < 0.5) {"
"        float sheen = texture(u_shadowMask, v_uv + 0.5 / u_size).g;"
"        c += vec3(1.0, 0.94, 0.82) * (0.5 + 0.5 * c) * sheen * u_carSun;"
"    }"
"    if (u_glare > 0.0)"
"        c = glare(c);"
"    if (u_exposure.x > 0.0)"
"        c *= exposureGain();"
/* Night (NFS_NIGHT_LIGHT): the game's night tracks are lit by little but the
 * headlights, and away from them all but black.  A lift of the darks -- a
 * gamma of 1 / (1 + u_nightLift) -- that raises them far more than the lights
 * (0.1 comes to 0.24 at the default 0.6, 0.5 to 0.65, white stays white), the
 * part it adds a little cool, as moonlight.  Before the lamps' halos, trails
 * and glow are added, so those are not lifted with it. */
"    if (u_nightLift > 0.0) {"
"        vec3 lifted = pow(max(c, vec3(0.0)), vec3(1.0 / (1.0 + u_nightLift)));"
"        c += (lifted - c) * vec3(0.92, 0.97, 1.08);"
"    }"
"    if (u_lightning.x > 0.0)"
"        c = lightningFlash(c);"
"    if (u_emp.x > 0.0)"
"        c = empFlash(v_uv, c);"
/* The lamps (initPost): a soft halo round each, from the light layer's
 * smaller levels -- wide and faint over narrow -- and, at speed, their
 * trails: what the lamps nearer the middle of the view than this pixel, on the
 * same line from it, lay down behind them -- the world's light left on the
 * road behind a car going as fast as the camera, as bright at its far end as
 * at the lamp and only tapered over the last fifth of its length --
 * of it what is not a lamp itself. */
"    if (u_lightPostOn > 0.5)"
"        c += texture(u_lightPost, v_uv).rgb * 2.0;"
"    if (u_lightPostOn <= 0.5 && u_bloom > 0.0) {"
"        vec3 glow = textureLod(u_bright, v_uv, 1.0).rgb * 0.30 + textureLod(u_bright, v_uv, 2.0).rgb * 0.25"
"                  + textureLod(u_bright, v_uv, 3.0).rgb * 0.20 + textureLod(u_bright, v_uv, 4.0).rgb * 0.15"
"                  + textureLod(u_bright, v_uv, 5.0).rgb * 0.10;"
"        c += glow * u_bloom;"
"    }"
"    if (u_lightning.x > 0.0 || u_lightning.y > 0.0)"
"        c = lightningSky(v_uv, c);"
"    if (u_grade.z > 0.0) {"
"        c = (c - 0.5) * u_grade.y + 0.5;"
"        c = mix(vec3(luma(c)), c, u_grade.x) * u_tint;"
"    }"
"    c = snowOnScreen(v_uv, c);"
"    vec3 cPos = max(c, vec3(0.0));"
"    float peak = max(cPos.r, max(cPos.g, cPos.b));"
"    if (peak > 0.90) {"
"        float over = peak - 0.90;"
"        float compressed = 0.90 + 0.092 * (over / (over + 0.092));"
"        cPos *= compressed / peak;"
"    }"
"    o_color = vec4(clamp(cPos, 0.0, 0.992), 1.0);"
"}";

/* The object shadows' rays, at half size (NFS_SHADOW_HALF): sunShadow's march
 * (NFS_SUN_SHADOW_GLSL) for each pixel of a layer half the picture's size each
 * way -- a quarter of the pixels, the march being nearly all of the shadows'
 * cost (10 to 15 ms a frame of a 1080p race on an Intel UHD, 2026-11-21).  The
 * composite reads it back filtered and does the rest pixel by pixel
 * (sunShadowHalf). */
static const char g_shadowMaskShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_source;"
"uniform sampler2D u_depth;"
"uniform vec3 u_sun;"
"uniform vec2 u_scale;"
"uniform vec2 u_centre;"
"uniform vec3 u_up;"
"uniform vec2 u_size;"
"uniform float u_wantShadow;"   /* 1: the ground's shadows (r) */
"uniform float u_wantSheen;"    /* 1: the cars' sheen (g) */
"uniform float u_wantAo;"       /* 1: the ambient occlusion (b) */
NFS_SUN_SHADOW_GLSL
/* Ambient occlusion (NFS_SSAO): how much of the sky round a pixel what stands
 * near it hides -- dark where things meet: the foot of a wall or a fence, under
 * and round a car, the corners of buildings, a planter on the road.  From the
 * depth: the pixel's place in the view and its normal (from the neighbour on
 * the side with the smaller step, so an edge does not bend it), then
 * AO_SAMPLES points on a spiral out to AO_RADIUS metres round it on the screen,
 * each turned by the pixel's place in a 4x4 tile; each point in front of the pixel's
 * surface occludes by how squarely it stands over it (the cosine, less
 * AO_COS_BIAS so a flat road's depth steps do not), and less the further it is.
 * The 16-bit depth's steps grow with the square of the distance, so it fades
 * from AO_FADE to AO_FAR metres; none on the sky or on a car's own pixels (its
 * paint is lit its own way), though a car occludes what is round it. */
"const float AO_RADIUS = 1.2;"        /* m round the pixel */
"const int AO_SAMPLES = 8;"
"const float AO_COS_BIAS = 0.10;"
"const float AO_MOST_PIXELS = 90.0;"  /* the reach on the screen at most, full-size pixels */
"const float AO_FADE = 25.0;"
"const float AO_FAR = 45.0;"
"const float AO_GAIN = 5.0;"
/* Each pixel's spiral turned by its place in a 4x4 tile (a Bayer order), so
 * the 4x4 blur after it (g_aoBlurShader) takes in every turn once and the
 * pattern is gone, where a pixel's own noise left a grain no small blur hid. */
"const float AO_TURNS[16] = float[16](0.0, 8.0, 2.0, 10.0, 12.0, 4.0, 14.0, 6.0, 3.0, 11.0, 1.0, 9.0, 15.0, 7.0, 13.0, 5.0);"
"vec3 viewAt(vec2 uv) { float z = viewZ(uv); return vec3((uv * u_size - u_centre) * z / u_scale, z); }"
"float ambientOcclusionAt(vec2 uv, vec3 p, vec3 n, float z)"
"{"
"    vec2 reach = min(AO_RADIUS * u_scale / z, vec2(AO_MOST_PIXELS)) / u_size;"
"    ivec2 cell = ivec2(gl_FragCoord.xy) & 3;"
"    float turn = 6.2831853 * (AO_TURNS[cell.y * 4 + cell.x] + 0.5) / 16.0;"
"    float step2 = 3.0e-5 * z * z;"
"    float occ = 0.0;"
"    for (int i = 0; i < AO_SAMPLES; ++i) {"
"        float t = (float(i) + 0.5) / float(AO_SAMPLES);"
"        float a = turn + float(i) * 2.39996323;"
"        vec2 at = uv + vec2(cos(a), sin(a)) * reach * t;"
"        if (at.x < 0.0 || at.y < 0.0 || at.x > 1.0 || at.y > 1.0) continue;"
"        float da = texture(u_depth, at).r;"
"        if (da >= 0.9999) continue;"
"        float za = 1.0 / max(1.0 - da, 1e-5);"
"        vec3 v = vec3((at * u_size - u_centre) * za / u_scale, za) - p;"
"        float vv = dot(v, v);"
"        float vn = dot(v, n);"
"        if (vn <= 2.0 * step2) continue;"
"        float falloff = max(1.0 - vv / (AO_RADIUS * AO_RADIUS), 0.0);"
"        occ += max(vn * inversesqrt(vv) - AO_COS_BIAS, 0.0) * falloff;"
"    }"
"    return clamp(occ * AO_GAIN / float(AO_SAMPLES), 0.0, 1.0) * (1.0 - smoothstep(AO_FADE, AO_FAR, z));"
"}"
"void main()"
"{"
"    vec2 uv = (floor(gl_FragCoord.xy) * 2.0 + 0.5) / u_size;"
"    float d = texture(u_depth, uv).r;"
"    if (d >= 0.9999) { o_color = vec4(0.0, 0.0, 0.0, 1.0); return; }"
"    float srcA = texture(u_source, uv).a;"
"    if (srcA < 0.5) {"
"        float sheen = u_wantSheen > 0.5 ? carSheen(uv) : 0.0;"
"        o_color = vec4(0.0, sheen, 0.0, 1.0);"
"        return;"
"    }"
"    float z = 1.0 / max(1.0 - d, 1e-5);"
"    bool doShadow = u_wantShadow > 0.5 && z >= 1.0 && z < 130.0;"
"    bool doAo = u_wantAo > 0.5 && z >= 1.0 && z < AO_FAR;"
"    if (!doShadow && !doAo) { o_color = vec4(0.0, 0.0, 0.0, 1.0); return; }"
"    vec3 p = vec3((uv * u_size - u_centre) * z / u_scale, z);"
"    vec2 px = 1.0 / u_size;"
"    vec3 xr = viewAt(uv + vec2(px.x, 0.0)) - p, xl = p - viewAt(uv - vec2(px.x, 0.0));"
"    vec3 yu = viewAt(uv + vec2(0.0, px.y)) - p, yd = p - viewAt(uv - vec2(0.0, px.y));"
"    vec3 n = cross(abs(xr.z) < abs(xl.z) ? xr : xl, abs(yu.z) < abs(yd.z) ? yu : yd);"
"    if (dot(n, n) <= 0.0) { o_color = vec4(0.0, 0.0, 0.0, 1.0); return; }"
"    n = normalize(n);"
"    if (dot(n, p) > 0.0) n = -n;"
"    float shade = 0.0;"
"    if (doShadow) {"
"        float level = smoothstep(0.55, 0.8, abs(dot(n, u_up)));"
"        if (level > 0.0)"
"            shade = shadowMarch(p);"
"    }"
"    float ao = doAo ? ambientOcclusionAt(uv, p, n, z) : 0.0;"
"    o_color = vec4(shade, 0.0, ao, 1.0);"
"}";

/* The ambient occlusion blurred (NFS_SSAO): a 4x4 box over the half-size
 * mask's b (its tile of turns, g_shadowMaskShader), each texel weighed by how
 * like in depth it is to this one -- its depth where it was worked out -- so
 * the corner's dark does not cross onto what is far behind or in front. */
static const char g_aoBlurShader[] =
"in vec2 v_uv;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_mask;"
"uniform sampler2D u_depth;"
"uniform vec2 u_size;"   /* the world's, full size */
"float zAt(ivec2 t, out bool sky)"
"{"
"    float d = texture(u_depth, (vec2(t) * 2.0 + 0.5) / u_size).r;"
"    sky = d >= 0.9999;"
"    return 1.0 / max(1.0 - d, 1e-5);"
"}"
"void main()"
"{"
"    ivec2 here = ivec2(gl_FragCoord.xy);"
"    ivec2 most = textureSize(u_mask, 0) - 1;"
"    bool sky;"
"    float z = zAt(here, sky);"
"    if (sky || z > 46.0) { o_color = vec4(0.0); return; }"
"    float sum = 0.0, weight = 0.0;"
"    for (int j = -1; j <= 1; ++j)"
"        for (int i = -1; i <= 1; ++i) {"
"            ivec2 t = clamp(here + ivec2(i, j), ivec2(0), most);"
"            bool away;"
"            float zt = zAt(t, away);"
"            float w = away ? 0.0 : max(1.0 - abs(zt - z) / (0.05 * z + 0.1), 0.0);"
"            sum += texelFetch(u_mask, t, 0).b * w;"
"            weight += w;"
"        }"
"    o_color = vec4(weight > 1e-5 ? sum / weight : 0.0, 0.0, 0.0, 1.0);"
"}";

/* The port's own particles (drawParticles; native_particles.cpp makes them):
 * dust and grit thrown up from the wheels and sparks, each a quad, its shape
 * worked out here from its seed rather than a picture.  The quad's corners come
 * from the game thread in the picture's pixels; v_uv is -1 to 1 across it. */
static const char g_particleVertexShader[] =
"layout (location=0) in vec2 a_position;"
"layout (location=1) in vec2 a_uv;"
"layout (location=2) in vec4 a_color;"
"layout (location=3) in vec2 a_from;"
"layout (location=4) in vec4 a_params;"   /* depth, seed, type, turn */
"out vec2 v_uv;"
"out vec4 v_color;"
"out vec2 v_from;"
"flat out vec4 v_params;"
"uniform vec2 u_size;"
"void main()"
"{"
"    v_uv = a_uv;"
"    v_color = a_color;"
"    v_from = a_from;"
"    v_params = a_params;"
"    gl_Position = vec4(a_position / u_size * 2.0 - 1.0, 0.0, 1.0);"
"}";

/* The shapes a particle's quad can be (EffectParticle::Type), for the shader
 * below to tell apart by name: its numbers are the enum's, read here rather
 * than written out again. */
static std::string particleTypeNames()
{
    const std::pair<const char*, EffectParticle::Type> types[] = {
        { "kGrain", EffectParticle::Grain },     { "kPuff", EffectParticle::Puff },
        { "kSpark", EffectParticle::Spark },     { "kBlade", EffectParticle::Blade },
        { "kSpike", EffectParticle::Spike },     { "kStreak", EffectParticle::Streak },
        { "kFlame", EffectParticle::Flame },     { "kGlow", EffectParticle::Glow },
        { "kSmoke", EffectParticle::Smoke },     { "kDroplet", EffectParticle::Droplet },
        { "kFlake", EffectParticle::Flake },
        { "kFrost", EffectParticle::Frost },     { "kLeaf", EffectParticle::Leaf },
        { "kShard", EffectParticle::Shard },
    };
    std::string names;
    for (const auto& type : types)
        names += std::string("const int ") + type.first + " = " + std::to_string(int(type.second)) + ";\n";
    return names;
}

/* The nitro's jet in the shader below. */
namespace jet
{
constexpr float kShare = 0.2f;     // of its light each of the flames piled up in it gives
constexpr float kAspect = 3.46f;   // its length over its flames' radius: 2 kNitroLength / kNitroRadius (native_particles.cpp)
}  // namespace jet

static std::string jetConstants()
{
    return "const float JET_SHARE = " + std::to_string(jet::kShare) + ";\n"
           + "const float JET_ASPECT = " + std::to_string(jet::kAspect) + ";\n";
}

/* A grain: a clump with a ragged edge -- its outline a few waves round it,
 * turned by its seed -- lit a little from above.  A puff: a cloud of fine
 * dust, soft and uneven, faded where it meets what is behind it so it never
 * shows a hard line against the ground.  Both are the colour of the ground they
 * were thrown from (round v_from, the picture there -- the world's pixels
 * only, a car's being 0 in the alpha, and the car that threw them standing
 * over the very spot; or every pixel there, where too few are the world's),
 * a grain darker and a puff paler.  A spark: a streak from where it was to
 * where it is, white hot at its head.  Each is hidden behind what stands in
 * front of it, from the depth buffer (1 - 1/z). */
static const char g_particleShader[] =
"in vec2 v_uv;"
"in vec4 v_color;"
"in vec2 v_from;"
"flat in vec4 v_params;"
"layout (location=0) out vec4 o_color;"
"uniform sampler2D u_source;"
"uniform sampler2D u_depth;"
"uniform vec2 u_size;"
"uniform sampler2D u_open;"   /* how much sky is overhead (g_skyOpenShader), 0 to 1 */
"uniform vec2 u_invTarget;"   /* 1 / target size, mapping gl_FragCoord.xy to [0, 1] UV */
"uniform vec2 u_depthRange;"  /* main view depth mapping: (far, span) */
"uniform vec2 u_openFade;"    /* from, to: none of the weather below the first, all of it from the second */
"uniform sampler2D u_leaves;"  /* the leaves' sprites (loadLeafAtlas): leaves::kColumns by leaves::kRows */
"float overhead() { return smoothstep(u_openFade.x, u_openFade.y, texture(u_open, vec2(0.5)).r); }"
/* Value noise, its lattice's values a table (u_noise, 256 by 256, made once:
 * makeNoise) rather than worked out with sin() at each of four corners: the
 * smoothstep put in the coordinates, so the texture's own bilinear filter
 * gives the same smooth noise with one read (2026-11-18: three of these a
 * pixel of every puff, and the rain's spray piles puffs up). */
"uniform sampler2D u_noise;"
"float noise(vec2 p)"
"{"
"    vec2 i = floor(p), f = fract(p);"
"    vec2 u = f * f * (3.0 - 2.0 * f);"
"    return texture(u_noise, (i + u + 0.5) / 256.0).r;"
"}"
/* How much of a quad is inside its circle: 1 well inside, 0 at its rim and
 * beyond (as the world shader's). */
"float inside(vec2 uv)"
"{"
"    return 1.0 - smoothstep(0.75, 1.0, length(uv));"
"}"
"vec3 ground(vec3 otherwise)"
"{"
"    if (v_from.x < 0.0) return otherwise;"
"    vec3 sum = vec3(0.0), all = vec3(0.0);"
"    float n = 0.0;"
"    for (int i = 0; i < 12; ++i) {"
"        float a = float(i) * 2.39996;"
"        float d = (i < 6 ? 0.05 : 0.1) * u_size.y;"
"        vec4 s = texture(u_source, (v_from + vec2(cos(a), sin(a)) * d) / u_size);"
"        float w = step(0.5, s.a);"
"        sum += s.rgb * w;"
"        all += s.rgb;"
"        n += w;"
"    }"
/* The world's pixels where there are enough of them; else every one (a
 * ground of 32-bit textures is 0 in the alpha too, like a car). */
"    return n >= 3.0 ? sum / n : all / 12.0;"
"}"
"void main()"
"{"
"    float z = v_params.x, seed = v_params.y;"
"    int type = int(v_params.z + 0.5);"
/* The round ones -- grains, puffs, flames, glows, smoke, flakes, brake glows --
 * have nothing in their quad's corners: gone before anything is read. */
"    float r = length(v_uv);"
"    if (r >= 1.0 && (type <= kPuff || (type >= kFlame && type != kDroplet))) discard;"
"    vec2 depthUv = gl_FragCoord.xy * u_invTarget;"
"    float behind = texture(u_depth, depthUv).r;"
"    float zBehind = u_depthRange.y / max(u_depthRange.x - behind, 1e-5);"
"    float room = zBehind - z;"
"    if (type != kGlow && room < (type == kSpike ? -0.4 : -0.05)) discard;"
"    if (type == kStreak) {"   /* a piece of an air trail: thin, even, soft at its sides */
"        o_color = vec4(v_color.rgb, exp(-v_uv.y * v_uv.y * 4.0) * v_color.a);"
"        return;"
"    }"
/* A raindrop: a short dash, soft at its sides and at both ends, so it has
 * no corner and no square to it however large it comes to be. */
"    if (type == kDroplet) {"
"        float a = exp(-v_uv.y * v_uv.y * 4.0) * (1.0 - smoothstep(0.45, 1.0, abs(v_uv.x)));"
"        o_color = vec4(v_color.rgb, a * v_color.a * overhead());"
"        return;"
"    }"
/* An exhaust flame: a ball of burning gas, ragged and flickering by its
 * seed, the car's flame colour at its edge and much lighter -- near white -- in
 * its core (v_color.rgb is the car's colour, v_params.y its own flicker).  It is
 * added to what is behind it, so the core reads as light rather than paint. */
"    if (type == kFlame && v_params.w > 0.5) {"
/* The nitro's jet (native_particles.cpp, throwJet).  Its flames pile up some
 * eight deep, so each gives a small share (JET_SHARE) of a wide range of heat
 * and the pile runs through all of it: the car's colour deepened at the rim,
 * the colour itself, a lighter one, near white only at the pipe's heart.  They
 * all read the one noise, scrolled back along the jet, so its licks add up
 * instead of averaging out.  v_from is the way back along the jet on the
 * picture, as long as the jet lies across the view (0: seen end on);
 * v_params.w is 1 plus how far down the jet this flame is, 0 to 1; seed is how
 * far the noise has run.  Two reads of the noise, where a plain flame's is
 * three. */
"        float lie = length(v_from);"
"        vec2 back = lie > 1e-3 ? v_from / lie : vec2(0.0, 1.0);"
"        float along = dot(v_uv, back), across = dot(v_uv, vec2(-back.y, back.x));"
"        float down = v_params.w - 1.0;"
"        vec2 q = vec2(across * 2.6 + 9.0, (along + down * JET_ASPECT * lie) * 1.1 - seed);"
"        float n = noise(q) * 0.62 + noise(q * vec2(2.3, 2.0) + 31.0) * 0.38;"
/* Drawn out on the side its neighbour is on, so the row of them is one jet
 * and not a string of beads. */
"        float drawn = along * (0.5 - down) > 0.0 ? 1.0 - 0.6 * lie : 1.0;"
"        float rr = length(vec2(across, along * drawn)) * (0.60 + 0.66 * n);"
"        float body = max(1.0 - rr * rr, 0.0) * inside(v_uv);"
"        if (body <= 0.004) discard;"
"        float place = clamp(down + along * lie / JET_ASPECT, 0.0, 1.0);"
"        float heat = body * (1.25 - 0.6 * place) * (1.3 - 0.6 * n);"
"        vec3 c = v_color.rgb;"
"        vec3 light = mix(sqrt(c), vec3(1.0), 0.12);"
"        float h2 = heat * heat;"
"        vec3 glow = c * c * heat * 1.1 + c * h2 * 0.9 + light * h2 * heat * 0.55 + vec3(1.0, 0.97, 0.92) * h2 * h2 * h2 * 0.35;"
"        o_color = vec4(glow, JET_SHARE * v_color.a);"
"        return;"
"    }"
"    if (type == kFlame) {"
"        vec2 q = v_uv * 1.8 + vec2(seed * 13.7, seed * 27.1);"
"        float n = noise(q) * 0.55 + noise(q * 2.3) * 0.3 + noise(q * 4.7) * 0.15;"
"        float rr = length(v_uv) * (0.72 + 0.5 * n);"
"        float a = (1.0 - smoothstep(0.35, 1.0, rr)) * inside(v_uv);"
"        if (a <= 0.002) discard;"
"        a *= v_color.a;"
"        float core = 1.0 - smoothstep(0.0, 0.85, rr);"
"        vec3 c = mix(v_color.rgb, vec3(1.0, 0.96, 0.86), core * core * 0.85 + 0.1);"
"        o_color = vec4(c * (0.9 + 0.6 * core), a * (0.8 + 0.2 * core));"
"        return;"
"    }"
/* The light a flame throws: a soft pool of it on the road under the pipe,
 * its colour the flame's, squared away to nothing at its edge, squashed
 * lengthwise -- a disc on the ground seen from behind.  Additive, like the
 * flame it comes from. */
"    if (type == kGlow) {"
"        float srcA = texture(u_source, depthUv).a;"
"        if (srcA < 0.5) {"
"            if (room < -0.05) discard;"
"        } else {"
"            float slope = 0.0;"
"            if (v_uv.y > 0.0 && v_params.w > 0.0) {"
"                float cBehind = texture(u_depth, clamp(v_from, 0.0, 1.0)).r;"
"                float cZ = u_depthRange.y / max(u_depthRange.x - cBehind, 1e-5);"
"                if (cZ >= z - 0.25)"
"                    slope = v_uv.y * v_params.w;"
"            }"
"            if (room < -(0.05 + slope)) discard;"
"        }"
"        float rr = length(vec2(v_uv.x, v_uv.y * 2.6));"
"        float a = max(1.0 - rr, 0.0);"
"        a *= a;"
"        a *= v_color.a;"
"        if (a <= 0.002) discard;"
"        o_color = vec4(v_color.rgb * (0.75 + 0.5 * a), a);"
"        return;"
"    }"
/* A snowflake: a small soft speck, ragged by its seed -- soft at the ends
 * of its quad along x as well as at its sides, so that the streak its quad is
 * stretched into at speed (drawParticles) is a flake's dash and not a turned
 * box; standing still the quad is square and the flake the speck it was.
 * Blended over the picture, not added to it. */
"    if (type == kFlake) {"
/* Never under 1, so both axes are at their rim where the quad is: nothing of
 * the flake reaches its edge, however its noise came out. */
"        float ragged = 1.0 + 0.4 * noise(v_uv * 3.0 + vec2(seed * 19.0, seed * 7.0));"
"        float along = 1.0 - smoothstep(0.3, 1.0, abs(v_uv.x) * ragged);"
"        float across = 1.0 - smoothstep(0.3, 1.0, abs(v_uv.y) * ragged);"
"        float a = along * across;"
"        if (a <= 0.002) discard;"
"        o_color = vec4(v_color.rgb, a * v_color.a * clamp(room / 0.1 + 0.5, 0.0, 1.0) * overhead());"
"        return;"
"    }"
/* A fallen leaf on the wind: one of the atlas's eight (by its seed), turned
 * in the picture as it spins (v_params.w) and squeezed across as it tumbles
 * (v_from.x, the cosine of its tumble: edge on at 0, its back towards the
 * camera below it -- mirrored and in shade).  The atlas holds no colour: its
 * red is the light on the leaf, its green where it browns first, its blue the
 * stem and the midrib (tools/generate_leaves.py); the colour is the leaf's own
 * (v_color, green to brown), browned by how dry it is (v_from.y).  Blended. */
"    if (type == kLeaf) {"
"        float c = cos(v_params.w), s = sin(v_params.w);"
"        vec2 q = vec2(c * v_uv.x - s * v_uv.y, s * v_uv.x + c * v_uv.y);"
"        float flip = v_from.x;"
"        q.x /= sign(flip + 1e-4) * max(abs(flip), 0.1);"
"        if (abs(q.x) >= 1.0) discard;"
"        int kind = min(int(seed * float(LEAF_KINDS)), LEAF_KINDS - 1);"
"        vec2 tile = vec2(float(kind % LEAF_COLUMNS), float(kind / LEAF_COLUMNS));"
"        vec2 at = (tile + q * vec2(0.5, -0.5) + 0.5) / vec2(float(LEAF_COLUMNS), float(LEAF_KINDS / LEAF_COLUMNS));"
"        vec4 t = texture(u_leaves, at);"
"        if (t.a < 0.03) discard;"
"        vec3 m = t.rgb / t.a;"
"        vec3 dry = vec3(0.42, 0.27, 0.14);"
"        vec3 col = mix(v_color.rgb, dry, clamp(m.g * (0.35 + v_from.y), 0.0, 1.0));"
"        col = mix(col, dry * 0.8, m.b * 0.7);"
"        col *= (0.35 + 0.85 * m.r) * (flip < 0.0 ? 0.75 : 1.0);"
"        o_color = vec4(col, t.a * v_color.a * clamp(room / 0.1 + 0.5, 0.0, 1.0));"
"        return;"
"    }"
/* Tyre smoke: a dark cloud off a wheel spinning or locked, ragged by its
 * own noise, its top catching the sky and its heart almost black, neither of
 * them the ground's colour.  Blended over the picture, not added to it. */
"    if (type == kSmoke) {"
"        vec2 q = v_uv * 1.7 + vec2(seed * 21.3, seed * 37.7);"
"        float n = noise(q) * 0.55 + noise(q * 2.2) * 0.3 + noise(q * 4.6) * 0.15;"
"        float rr = length(v_uv) * (0.72 + 0.45 * n);"
"        float a = (1.0 - smoothstep(0.25, 1.0, rr)) * inside(v_uv);"
"        if (a <= 0.002) discard;"
"        a *= a * v_color.a;"
"        float up = clamp(v_uv.y * 0.6 + 0.5, 0.0, 1.0);"
"        vec3 c = v_color.rgb * (0.7 + 0.7 * up) + vec3(0.045) * up;"
"        o_color = vec4(c, a * clamp(room / 0.3 + 0.25, 0.0, 1.0));"
"        return;"
"    }"
/* A piece of a smashed sign: a flat plank or splinter, broken across its ends,
 * the grain along it, turning over as it flies (v_params.w its turn). */
"    if (type == kShard) {"
"        vec2 d = vec2(cos(v_params.w), sin(v_params.w));"
"        vec2 q = vec2(dot(v_uv, d), dot(v_uv, vec2(-d.y, d.x)));"
"        float over = cos(v_params.w * 1.3 + seed * 19.0);"
"        float w = mix(0.10, 0.42, fract(seed * 7.31)) * (0.22 + 0.78 * abs(over));"
"        float end = 0.70 + 0.24 * noise(vec2(q.y / w * 2.6 + seed * 31.0, sign(q.x) * 5.0 + seed * 17.0));"
"        float a = (1.0 - smoothstep(end - 0.05, end, abs(q.x))) * (1.0 - smoothstep(w - 0.05, w, abs(q.y)));"
"        if (a <= 0.0) discard;"
"        float grain = noise(vec2(q.x * 2.0 + seed * 11.0, q.y / w * 5.0 + seed * 23.0));"
"        vec3 c = v_color.rgb * (0.72 + 0.5 * grain) * (over < 0.0 ? 0.72 : 1.08);"
"        c *= 1.0 - 0.35 * smoothstep(w * 0.7, w, abs(q.y));"
"        o_color = vec4(c, a * v_color.a * clamp(room / 0.1 + 0.5, 0.0, 1.0));"
"        return;"
"    }"
/* A chip of ice off a tyre on snow: a little faceted solid, three to six flat
 * sides, each its own shade and its own reach, brightest along the edges where
 * it catches the light, tumbling by its seed (v_params.w is its turn).  White,
 * cyan or light grey from the particle's colour; blended over the picture. */
"    if (type == kFrost) {"
"        float ang = atan(v_uv.y, v_uv.x) + v_params.w;"
"        int facets = 3 + int(seed * 3.99);"
"        float sector = 6.283185 / float(facets);"
"        float side = mod(ang, sector) - sector * 0.5;"
"        float facet = floor(ang / sector);"
"        float circum = 0.55 + 0.30 * fract(sin(seed * 97.0 + facet * 13.7) * 43758.55);"
"        float radius = circum * cos(sector * 0.5) / max(cos(side), 1e-3);"
"        float r = length(v_uv);"
"        if (r > radius) discard;"
"        float rim = smoothstep(0.72, 1.0, r / radius);"
"        float shade = 0.72 + 0.28 * fract(sin(seed * 41.0 + facet * 7.3) * 24634.6);"
"        vec3 c = mix(v_color.rgb, vec3(1.0), 0.2 + 0.5 * rim) * (0.85 + 0.3 * shade);"
"        o_color = vec4(c, v_color.a * (0.55 + 0.45 * rim));"
"        return;"
"    }"
"    if (type == kSpark) {"
"        float across = exp(-v_uv.y * v_uv.y * 5.0);"
"        float along = clamp(v_uv.x * 0.5 + 0.5, 0.0, 1.0);"
"        float a = across * mix(0.15, 1.0, along * along) * v_color.a;"
"        vec3 hot = mix(v_color.rgb, vec3(1.0, 0.97, 0.85), across * along * along * 0.6);"
"        o_color = vec4(hot, a);"
"        return;"
"    }"
"    if (type == kSpike) {"
/* A spike of a spike strip: a steel point (up the screen is -y) on a dark
 * rubber belt, lit from above. */
"        float up = -v_uv.y;"
"        float belt = 1.0 - smoothstep(0.0, 0.1, abs(up + 0.8) - 0.12);"
"        float halfWidth = (0.7 - up) * 0.32;"
"        float spike = step(up, 0.7) * step(-0.75, up) * (1.0 - smoothstep(halfWidth * 0.75, halfWidth, abs(v_uv.x)));"
"        float a = max(belt, spike);"
"        if (a <= 0.0) discard;"
"        vec3 steel = vec3(0.62, 0.64, 0.68) * (0.75 + 0.45 * (1.0 - abs(v_uv.x) / max(halfWidth, 1e-3)) * (0.6 + 0.4 * up));"
"        vec3 c = spike > belt ? steel : vec3(0.06, 0.06, 0.07);"
"        o_color = vec4(c * v_color.rgb, a * v_color.a);"
"        return;"
"    }"
"    float angle = atan(v_uv.y, v_uv.x) + seed * 6.2832;"
"    if (type == kGrain || type == kBlade) {"
"        vec3 g = ground(v_color.rgb);"
/* What comes off grass is blades: long and thin, tapering, a little bent,
 * lying as they tumble (v_params.w), a greener and brighter shade of the
 * ground -- where the ground is green; off snow or earth, grains. */
"        if (type == kBlade && g.g > g.r * 1.02 && g.g > g.b * 0.9) {"
"            vec2 d = vec2(cos(v_params.w), sin(v_params.w));"
"            vec2 q = vec2(dot(v_uv, d), dot(v_uv, vec2(-d.y, d.x)));"
"            q.y -= (seed - 0.5) * 0.5 * q.x * q.x;"
"            float w = 0.27 * (1.0 - 0.7 * q.x * q.x);"
"            float a = (1.0 - smoothstep(0.8, 1.0, abs(q.x))) * (1.0 - smoothstep(w * 0.5, w, abs(q.y)));"
"            if (a <= 0.0) discard;"
"            vec3 hue = g / max(max(g.r, g.g), max(g.b, 1e-3));"
"            vec3 c = mix(hue, hue * vec3(0.8, 1.0, 0.55), 0.5) * max(g.g, 0.3) * 1.35"
"                   * (0.8 + 0.4 * fract(seed * 5.71)) * (0.9 + 0.2 * q.y / max(w, 1e-3));"
"            o_color = vec4(c, a * v_color.a * clamp(room / 0.1 + 0.5, 0.0, 1.0));"
"            return;"
"        }"
"        vec2 h = v_uv * 2.0;"
"        r = length(h);"
"        angle = atan(h.y, h.x) + seed * 6.2832;"
"        float edge = 0.72 + 0.1 * sin(angle * 2.0 + seed * 11.0) + 0.06 * sin(angle * 3.0 + seed * 23.0)"
"                   + 0.04 * noise(vec2(angle * 1.5, seed * 40.0));"
"        float a = 1.0 - smoothstep(edge - 0.3, edge, r);"
"        if (a <= 0.0) discard;"
"        float lit = 0.92 + 0.16 * clamp(h.y * 0.7 - r * 0.2, -1.0, 1.0);"
"        vec3 c = g * (0.8 + 0.22 * fract(seed * 7.13)) * lit;"
"        o_color = vec4(c, a * v_color.a * clamp(room / 0.1 + 0.5, 0.0, 1.0));"
"        return;"
"    }"
"    vec2 q = v_uv * 1.6 + vec2(seed * 17.0, seed * 31.0);"
"    float n = noise(q) * 0.55 + noise(q * 2.1) * 0.3 + noise(q * 4.3) * 0.15;"
/* Ragged by its noise inside the circle, nothing at its edge: the noise alone
 * left some of the quad's edge showing, a square round a near puff.
 * particles::puffReach trims the quad by this formula: change both. */
"    float a = (1.0 - smoothstep(0.15, 1.0, r + (n - 0.5) * 0.7)) * (0.55 + 0.45 * n) * (1.0 - smoothstep(0.6, 1.0, r));"
"    if (a <= 0.0) discard;"
"    vec3 g = ground(v_color.rgb);"
"    float l = dot(g, vec3(0.299, 0.587, 0.114));"
"    vec3 c = mix(g, vec3(l), 0.35) * 1.12 + 0.04;"
"    o_color = vec4(c, a * v_color.a * clamp(room / 0.3 + 0.2, 0.0, 1.0));"
"}";

static GLuint postProgram(GLuint (*compile)(GLenum, const std::string&, const char*), const char* fragmentBody,
                          const std::string& defines = std::string(), const char* vertexBody = g_postVertexShader)
{
    const GLuint vertex = compile(GL_VERTEX_SHADER, "", vertexBody);
    const GLuint fragment = compile(GL_FRAGMENT_SHADER, defines, fragmentBody);
    const GLuint program = glCreateProgram();
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    glLinkProgram(program);
    GLint status = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &status);
    if (!status)
    {
        GLchar log[2048];
        GLsizei length = 0;
        glGetProgramInfoLog(program, sizeof log, &length, log);
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] whole-picture pass: %s", log);
    }
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    return program;
}

/* The alpha under which a blended batch's fragment writes no depth (u_depthCut). */
constexpr float kDepthCutCar = 0.08f;
/* The sun's sheen on the cars (carSheen): at NFS_CAR_SUN 1 a fully lit spot
 * adds this much light, and so much of it in the rain and at night. */
constexpr float kCarSunScale = 0.35f;
constexpr float kCarSunWet = 0.5f;
constexpr float kCarSunNight = 0.25f;
constexpr float kDepthCutWorld = 0.5f;

/* A car's shadow (soften, SoftenedPicture::Shadow): a superellipse of this
 * power -- the cube root below matches it -- dark to this share of the way out,
 * this dark at its heart. */
constexpr float kShadowRound = 3.0f;
constexpr float kShadowSolid = 0.6f;
constexpr float kShadowDarkness = 0.9f;

/* NFS_CAR_SHADOW: 0 or off leaves the cars' shadows off the road (a car's
 * shadow is a decal the port has recognised, batch.decal). */
static bool carShadowSetting()
{
    static const bool on = [] {
        const char* value = SDL_getenv("NFS_CAR_SHADOW");
        return !(value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0));
    }();
    return on;
}

static float lightGlowSetting();
static float lightTrailSetting();
static float lightSetting(const char* name, float otherwise);
static float lightFlareSetting()
{
    static const float setting = lightSetting("NFS_LIGHT_FLARE", 1.0f);
    return setting;
}

/* NFS_BLUR_MODE: `depth` (default), the motion blur by how near a pixel is and
 * how far from the middle; `triangles`, the left and right of the four
 * triangles the diagonals cut the picture into, as before. */
static bool blurByDepth()
{
    static const bool depth = [] {
        const char* value = SDL_getenv("NFS_BLUR_MODE");
        return !(value && SDL_strcasecmp(value, "triangles") == 0);
    }();
    return depth;
}
static float smoothStep(float edge0, float edge1, float x);

/* NFS_PERF_TRACE: where the GL thread's time goes, a race frame at a time --
 * the world (to the whole-picture pass), the particles, the rest of the pass --
 * each ended by a glFinish, so it is the GPU's time too.  Only when asked: the
 * glFinishes stall the pipeline. */
static bool perfTraced()
{
    static const bool on = SDL_getenv("NFS_PERF_TRACE") != nullptr;
    return on;
}
/* NFS_PERF_TRACE=2: each of the costly effects left out in turn, two seconds
 * each, and the frames timed without it -- what each one costs on this GPU,
 * from one race.  The picture changes as it goes; for finding costs only. */
enum PerfLeftOut
{
    kPerfNone, kPerfHaze, kPerfSharpen, kPerfGrain, kPerfWet, kPerfHeadlights, kPerfShadows, kPerfBlur,
    kPerfAa, kPerfBloom, kPerfHalo, kPerfTrails, kPerfLens, kPerfExposure, kPerfAo, kPerfCount
};
static const char* const kPerfNames[kPerfCount] = { "nothing", "haze", "bicubic textures", "grain", "wet road",
                                                     "headlights on objects", "object shadows", "motion blur", "FXAA",
                                                     "glow", "lamps' halo", "light trails", "lens rain",
                                                     "auto-exposure", "ambient occlusion" };
static int s_perfLeftOut = kPerfNone;   // this frame's
static bool perfCycling()
{
    static const bool on = [] {
        const char* text = SDL_getenv("NFS_PERF_TRACE");
        return text && SDL_strcmp(text, "2") == 0;
    }();
    return on;
}
static bool without(int effect) { return s_perfLeftOut == effect; }

struct GpuCost
{
    Uint64 frameStart = 0, mark = 0;
    double world = 0.0, particles = 0.0, post = 0.0;
    unsigned frames = 0;
    Uint64 said = 0;
};
static GpuCost s_gpu;

/* NFS_PERF_TRACE: the textures the game uploaded this frame, how big, and the
 * game thread's time in them (setTextureData), for a slow frame's line. */
static unsigned s_uploads = 0;
static double s_uploadKB = 0.0, s_uploadMs = 0.0;

static double gpuLap()
{
    glFinish();
    const Uint64 now = SDL_GetTicksNS();
    const double ms = double(now - s_gpu.mark) * 1e-6;
    s_gpu.mark = now;
    return ms;
}

/* NFS_WET_TRACE: what the frames of a wet race were drawn as.  Asked when
 * first needed, after nfs3hp.ini is in the environment. */
static bool wetTraced()
{
    static const bool on = SDL_getenv("NFS_WET_TRACE") != nullptr || SDL_getenv("NFS_FRAME_DUMP") != nullptr;
    return on;
}

/* The weather under a roof (g_skyOpenShader): the band of the picture looked
 * at for sky, from the top; under what share of sky none falls, and from what
 * share all of it; how fast it follows. */
namespace overhead
{
constexpr float kBandFrom = 0.03f, kBandTo = 0.43f;   // of the picture's height, from the top
constexpr float kNone = 0.03f, kAll = 0.12f;          // share of the band that is sky
constexpr float kSeconds = 0.25f;                     // its ease
constexpr float kRestartAfter = 0.5f;                 // s without a race picture: from what is seen
}  // namespace overhead

/* Rain on the lens (the composite's lensDrops): how fast the lens wets in the
 * rain under an open sky and dries out of it, and how much sky it takes. */
namespace lens
{
constexpr float kAmount = 1.0f;         // NFS_LENS_RAIN: how many drops, against the shader's own
constexpr float kSlide = 1.0f;          // NFS_LENS_RAIN_SLIDE: how fast they run down, against the shader's LENS_SLIDE
/* The turns push the drops across the view, as the water on a windscreen is
 * thrown out of a bend: the picture's own sideways flow -- how far the middle
 * of the view moves across it in a second (the camera's motion, R's third
 * row's x times the projection's scale, over a frame's time), in heights of
 * the view -- times kTurnCells cells of a drop's grid per second, times the
 * speed's share (none standing still, all of it from 30 m/s), times
 * NFS_LENS_RAIN_TURN.  So turning right the drops go left, and the other way. */
constexpr float kTurn = 1.0f;           // NFS_LENS_RAIN_TURN
constexpr float kTurnCells = 0.12f;     // cells a second for a flow of a view's height a second
constexpr int kHistory = 128;           // the shader's LENS_HISTORY: the push recorded, kHistoryRate a second
constexpr float kHistoryRate = 16.0f;   // the shader's LENS_HISTORY_RATE
constexpr float kFrameEase = 0.1f;      // the frame's time, eased, the camera's motion is over
constexpr float kWetSeconds = 1.5f;     // to wet, under an open sky in the rain
constexpr float kDrySeconds = 5.0f;     // to dry, under a roof or out of the rain
constexpr float kSkyToWet = 0.06f;      // the share of sky overhead it takes
}  // namespace lens

/* Snow on the windscreen (the composite's snowOnScreen): how much more of it
 * there is as the view comes on, and how long it takes to go. */
namespace snow
{
constexpr float kMostSpeed = 300.0f / 3.6f;   // m/s: as fast as it comes down hardest, and no more
constexpr float kMost = 2.5f;                 // times the weather's own snow, at that speed
constexpr float kComeSeconds = 0.2f;          // to cover the glass, out in the open in the snow
constexpr float kGoSeconds = 2.5f;            // to leave it, under a roof (a tunnel, a bridge)
constexpr float kEaseSeconds = 1.0f;          // the weather's and the speed's share, eased: no flake blinks on a frame's change
constexpr double kClockWrap = 3600.0;         // seconds: the field's clock starts again after an hour
// Each flake (the composite's snowOnScreen; the atlas is tools/generate_snowflakes.py's):
constexpr float kLife = 6.0f;                 // seconds on the glass
constexpr float kShrinkFrom = 4.0f;           // seconds: melting down through the stages from here
constexpr float kRestLeast = 0.5f;            // seconds a cell rests before the next lands, at least
constexpr float kRestMost = 4.0f;             // and at most
constexpr float kLanding = 0.12f;             // seconds to come on as it lands
constexpr float kGoing = 0.15f;               // and to go at the end
constexpr float kShareFade = 0.03f;           // of the share: a cell dropping out of it fades over this much
constexpr float kBigShare = 0.4f;             // of the flakes, the big ones
constexpr float kBaseHeight = 720.0f;         // a picture this high draws a sprite's pixel at 1 or 2 of its own
// The atlas's layout, as the generator writes it.
constexpr int kTile = 32;                     // pixels a sprite
constexpr int kStages = 6;                    // shrink stages, a row each
constexpr int kBig = 9, kSmall = 9;           // sprites, a column each: the big first
}  // namespace snow

/* The snow's tunables as the composite shader's constants. */
static std::string snowShaderConstants()
{
    const std::pair<const char*, float> values[] = {
        { "SNOW_LIFE", snow::kLife },           { "SNOW_SHRINK_FROM", snow::kShrinkFrom },
        { "SNOW_REST_LEAST", snow::kRestLeast }, { "SNOW_REST_MOST", snow::kRestMost },
        { "SNOW_LANDING", snow::kLanding },     { "SNOW_GOING", snow::kGoing },
        { "SNOW_SHARE_FADE", snow::kShareFade }, { "SNOW_BIG_SHARE", snow::kBigShare },
        { "SNOW_BASE_HEIGHT", snow::kBaseHeight }, { "SNOW_TILE", float(snow::kTile) },
        { "SNOW_STAGES", float(snow::kStages) }, { "SNOW_BIG", float(snow::kBig) },
        { "SNOW_SMALL", float(snow::kSmall) },
    };
    std::string text;
    char line[96];
    for (const auto& value : values)
    {
        SDL_snprintf(line, sizeof line, "const float %s = %.6f;\n", value.first, double(value.second));
        text += line;
    }
    return text;
}

/* Auto-exposure's tunables (g_meterShader, g_adaptShader, the composite). */
namespace exposure
{
constexpr float kStrength = 0.7f;        // NFS_EXPOSURE: of each stop past the dead zone, how much is made up
constexpr float kStops = 10.0f;          // the meter's range: 2^-10 to white
constexpr int kMeterSize = 64;           // texels a side; its levels down to one
constexpr int kMeterLevels = 7;
constexpr float kDeadZone = 0.35f;       // stops either side of the usual left alone
constexpr float kMostUp = 1.0f;          // stops brighter at most
constexpr float kMostDown = 0.5f;        // stops darker at most
constexpr float kEyeToDark = 0.8f;       // seconds: the eye opening in the dark
constexpr float kEyeToLight = 0.3f;      // and closing in the light, faster
constexpr float kUsualToDark = 60.0f;    // seconds: the track's usual brightness, slowly into the dark
constexpr float kUsualToLight = 8.0f;    // and back out of it
constexpr float kRestartAfter = 0.5f;    // seconds without a race's picture: start again from the scene
constexpr float kLongestStep = 0.1f;     // seconds: a frame's step, at most
}  // namespace exposure

// The texture unit the composite reads the half-size motion blur from (u_blurred).
constexpr GLint kBlurHalfUnit = 9;
// The ambient occlusion's (NFS_SSAO): the mask into its blur, the blurred into the composite.
// SMAA's edges use it only inside its own passes and bind it again each frame.
constexpr GLint kAoUnit = 12;
constexpr GLint kLightPostUnit = 13;
constexpr GLint kLensMapUnit = 14;

static float onOff(const char* name, float otherwise)
{
    const char* value = SDL_getenv(name);
    if (!value || !*value)
        return otherwise;
    if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
        return 0.0f;
    if (SDL_strcasecmp(value, "on") == 0)
        return otherwise;
    const float parsed = float(SDL_atof(value));
    return parsed > 0.0f ? SDL_min(parsed, 2.0f) : otherwise;
}

#if !defined(__ANDROID__)
static unsigned int loadSnowflakeAtlas()
{
    const char* basePath = SDL_GetBasePath();
    if (!basePath)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] snow sprites: cannot find the executable directory: %s",
                     SDL_GetError());
        return 0;
    }
    const std::string path = std::string(basePath) + "assets/snowflakes/snowflake-atlas.png";
    SDL_Surface* loaded = SDL_LoadPNG(path.c_str());
    if (!loaded)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] snow sprites: cannot load %s: %s", path.c_str(), SDL_GetError());
        return 0;
    }
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
    SDL_DestroySurface(loaded);
    if (!rgba)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] snow sprites: cannot convert %s: %s", path.c_str(), SDL_GetError());
        return 0;
    }
    constexpr int side = 768;
    if (rgba->w != side || rgba->h != side)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] snow sprites: %s is %dx%d, expected %dx%d", path.c_str(),
                     rgba->w, rgba->h, side, side);
        SDL_DestroySurface(rgba);
        return 0;
    }
    std::vector<x86::reg8> pixels(std::size_t(side) * side * 4);
    for (int y = 0; y < side; ++y)
        std::memcpy(pixels.data() + std::size_t(y) * side * 4,
                    static_cast<const x86::reg8*>(rgba->pixels) + std::size_t(y) * rgba->pitch, side * 4);
    SDL_DestroySurface(rgba);
    for (std::size_t i = 0; i < pixels.size(); i += 4)
        for (std::size_t channel = 0; channel < 3; ++channel)
            pixels[i + channel] = x86::reg8((unsigned(pixels[i + channel]) * pixels[i + 3] + 127) / 255);

    unsigned int texture = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, side, side, 0, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data());
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    // Pixel art: read texel by texel (snowOnScreen's texelFetch), never filtered.
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glBindTexture(GL_TEXTURE_2D, 0);
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] snow sprites: loaded %s", path.c_str());
    return texture;
}
#endif

/* The flying leaves' sprites (native_particles.cpp's windLeaves; the shader's
 * kLeaf): tools/generate_leaves.py's atlas, kColumns by kRows tiles of kTile
 * texels, read filtered -- a leaf is drawn from a few pixels to a hundred --
 * with its smaller levels, its colour premultiplied so the edges blend clean. */
namespace leaves
{
constexpr int kTile = 128;
constexpr int kColumns = 4, kRows = 2;   // tools/generate_leaves.py's COLUMNS, ROWS
constexpr int kUnit = 11;                // the texture unit drawParticles binds them to
}  // namespace leaves

static std::string leafConstants()
{
    return "const int LEAF_COLUMNS = " + std::to_string(leaves::kColumns) + ";\nconst int LEAF_KINDS = "
           + std::to_string(leaves::kColumns * leaves::kRows) + ";\n";
}

#if !defined(__ANDROID__)
static unsigned int loadLeafAtlas()
{
    const char* basePath = SDL_GetBasePath();
    if (!basePath)
        return 0;
    const std::string path = std::string(basePath) + "assets/leaves/leaf-atlas.png";
    SDL_Surface* loaded = SDL_LoadPNG(path.c_str());
    if (!loaded)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] leaf sprites: cannot load %s: %s (no flying leaves)", path.c_str(),
                     SDL_GetError());
        return 0;
    }
    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
    SDL_DestroySurface(loaded);
    if (!rgba)
        return 0;
    const int w = leaves::kColumns * leaves::kTile, h = leaves::kRows * leaves::kTile;
    if (rgba->w != w || rgba->h != h)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] leaf sprites: %s is %dx%d, expected %dx%d", path.c_str(), rgba->w,
                     rgba->h, w, h);
        SDL_DestroySurface(rgba);
        return 0;
    }
    std::vector<x86::reg8> pixels(std::size_t(w) * h * 4);
    for (int y = 0; y < h; ++y)
        std::memcpy(pixels.data() + std::size_t(y) * w * 4,
                    static_cast<const x86::reg8*>(rgba->pixels) + std::size_t(y) * rgba->pitch, std::size_t(w) * 4);
    SDL_DestroySurface(rgba);
    for (std::size_t i = 0; i < pixels.size(); i += 4)
        for (std::size_t channel = 0; channel < 3; ++channel)
            pixels[i + channel] = x86::reg8((unsigned(pixels[i + channel]) * pixels[i + 3] + 127) / 255);
    unsigned int texture = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data());
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    // Down to 8 texels a leaf, no further: below that the tiles' levels run into each other.
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, 4);
    glGenerateMipmap(GL_TEXTURE_2D);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glBindTexture(GL_TEXTURE_2D, 0);
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] leaf sprites: loaded %s", path.c_str());
    return texture;
}
#endif

/* Port: the road signs shine back under the player's headlights at night
 * (NFS_SIGN_REFLECT, kReflect; 0 or off for none, up to kReflectMost), as the
 * sheeting of a real one does.  The game has no list of its signs, so they are
 * known by their texels as they are uploaded (recogniseSign): the warning
 * signs -- the curves' arrows, the chevrons, SLOW, the clearances, the hazard
 * stripes -- are all a saturated yellow with a black symbol or border, which
 * nothing else on the tracks is but fire, which is orange too.  A picture is a
 * sign when it is opaque (kOpaque of it), at least kLeastSize texels a side,
 * kYellow of it that yellow, kBlack of it black and at most kFire of it orange.
 * The white signs (the speed limits) look too much like the buildings'
 * windows to be told apart this way; NFS_SIGNS_ADD takes the hashes of more
 * pictures, NFS_SIGNS_NOT of pictures to leave out (comma-separated, as
 * NFS_SIGN_TRACE logs them: each sign found, and at 2 each white-and-black
 * picture that might be one).  The shader's part is u_retro. */
namespace signs
{
constexpr float kReflect = 3.0f;          // NFS_SIGN_REFLECT: times the headlights' own light on objects
constexpr float kReflectMost = 10.0f;
constexpr x86::reg32 kLeastSize = 16;     // texels a side
constexpr float kOpaque = 0.9f;           // the share of its texels at half alpha or more
constexpr float kYellow = 0.35f, kBlack = 0.10f, kFire = 0.15f;   // shares of the opaque texels
// The colours, 0 to 255: black under kDark; yellow and orange as tools/export_textures.py's PNGs measured them.
constexpr int kDark = 70;
constexpr int kYellowRed = 150, kYellowGreen = 110, kYellowBlue = 100, kYellowRedOverBlue = 90, kYellowGreenOverBlue = 60;
constexpr int kFireRed = 150, kFireGreen = 160, kFireRedOverGreen = 45;
// NFS_SIGN_TRACE 2's white-and-black pictures: white over kWhite, grey within kWhiteSpread.
constexpr int kWhite = 170, kWhiteSpread = 45, kColourful = 60;
constexpr float kMaybeWhite = 0.4f, kMaybeBlack = 0.08f, kMaybeColourful = 0.08f;
}  // namespace signs

void ThrashRenderer::initPost()
{
    // Each on unless set to 0 (or "off"); a number for how much, where it has one.
    m_haze = SDL_min(onOff("NFS_HAZE", 0.8f), 1.0f);
    m_sharpenAmount = SDL_min(onOff("NFS_SHARPEN", 0.5f), 1.0f);
    /* NFS_RENDER_SCALE (kDefaultRenderScale; 1, 0 or off for the whole size):
     * the race's world -- the track, the cars, the particles and the
     * whole-picture pass over them -- drawn at this share of the frame's width
     * and height (kLeastRenderScale to 1) and scaled up to it by the pass; the
     * HUD, the mirror, the port's overlay and the menus stay at the frame's own
     * size.  85% with FSR upscaling by default (2026-12-20): improves FPS across
     * light and heavy tracks while keeping the HUD and mirror at full size. */
    {
        constexpr float kLeastRenderScale = 0.5f;
        constexpr float kDefaultRenderScale = 0.85f;
        const char* text = SDL_getenv("NFS_RENDER_SCALE");
        float wanted = kDefaultRenderScale;
        if (text && *text && SDL_strcasecmp(text, "on") != 0)
            wanted = SDL_strcasecmp(text, "off") == 0 || SDL_strcmp(text, "0") == 0 ? 1.0f : float(SDL_atof(text));
        if (!(wanted >= kLeastRenderScale && wanted <= 1.0f))
            wanted = kDefaultRenderScale;
        m_renderScale = wanted < 1.0f ? wanted : 1.0f;
        m_scale = m_renderScale;
        m_scaleAuto = m_renderScale < 1.0f && onOff("NFS_RENDER_SCALE_AUTO", 0.0f) > 0.0f;
        if (m_renderScale < 1.0f)
            SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] the race's world drawn at %.0f%% of the frame each way%s, "
                        "the HUD at its full size", double(m_renderScale * 100.0f),
                        m_scaleAuto ? " at most, less while the frames run late (NFS_RENDER_SCALE_AUTO)" : "");
    }
    m_heightFog = SDL_min(onOff("NFS_HEIGHT_FOG", 0.7f), 1.0f);
    {
        const char* value = SDL_getenv("NFS_HEIGHT_FOG_SCALE");
        const float scale = value && *value ? float(SDL_atof(value)) : 0.0f;
        if (scale >= 5.0f && scale <= 1000.0f)
            m_heightFogScale = scale;
    }
    m_headStrength = onOff("NFS_HEADLIGHT_OBJECTS", 1.6f);
    m_retroStrength = SDL_min(onOff("NFS_SIGN_REFLECT", signs::kReflect), signs::kReflectMost);
    m_glassStrength = SDL_min(onOff("NFS_GLASS", 1.0f), 2.0f);
    m_waterStrength = SDL_min(onOff("NFS_WATER", 1.0f), 1.0f);
    m_leafLift = onOff("NFS_LANES_UNDER_LEAVES", 0.05f);
    m_motionBlur = onOff("NFS_MOTION_BLUR", 2.0f);
    m_blurTrace = SDL_getenv("NFS_BLUR_TRACE") != nullptr;
    m_blurHalfOn = onOff("NFS_BLUR_HALF", 0.0f) > 0.0f;   // off again by default (2026-12-12): the whole size looks better
    m_postSmallOn = onOff("NFS_POST_SMALL", 1.0f) > 0.0f;
    m_postDirect = onOff("NFS_POST_DIRECT", 1.0f) > 0.0f;
    // NFS_SSAO (0.6; up to 1.5, 0 or off for none): the ambient occlusion's strength (g_shadowMaskShader).
    m_ao = SDL_min(onOff("NFS_SSAO", 0.6f), 1.5f);
    /* NFS_FSR (on; 0 or off for the bilinear blit): the scaled world's picture
     * (NFS_RENDER_SCALE under 1) taken up to the frame by FSR 1's upscaling
     * (g_easuShader), its whole-picture pass at the world's size for it (as
     * NFS_POST_SMALL).  At the whole size there is nothing to take up. */
    m_fsrOn = onOff("NFS_FSR", 1.0f) > 0.0f;
    m_blurBench = SDL_getenv("NFS_BLUR_BENCH") && onOff("NFS_BLUR_BENCH", 1.0f) > 0.0f;
    {
        // NFS_BLUR_FRINGE: the lens fringe in the blur, 0.6 by default, 0 or off for none, up to 1.
        const char* value = SDL_getenv("NFS_BLUR_FRINGE");
        float parsed = 0.6f;
        if (value && *value && SDL_strcasecmp(value, "on") != 0)
            parsed = (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0) ? 0.0f : float(SDL_atof(value));
        m_blurFringe = parsed >= 0.0f && parsed <= 1.0f ? parsed : 0.6f;
    }
    {
        // NFS_NIGHT_LIGHT: how much the darks are lifted at night, 0.6 by default, 0 or off for none, up to 2.
        const char* value = SDL_getenv("NFS_NIGHT_LIGHT");
        float parsed = 0.6f;
        if (value && *value && SDL_strcasecmp(value, "on") != 0)
            parsed = (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0) ? 0.0f : float(SDL_atof(value));
        m_nightLift = parsed >= 0.0f && parsed <= 2.0f ? parsed : 0.6f;
    }
    m_blurDebug = m_blurTrace && SDL_atoi(SDL_getenv("NFS_BLUR_TRACE")) >= 2;
    m_lightGlow = lightGlowSetting();
    m_lightTrails = lightTrailSetting();
    m_bloom = onOff("NFS_BLOOM", 0.9f);
    m_gradeOn = onOff("NFS_GRADE", 1.0f) > 0.0f;
    {
        /* NFS_AA: smaa, fxaa, or 0/off for none.  On (or unset): SMAA, but FXAA on
         * Android, where SMAA's three passes cost a phone more of its frame. */
        const char* value = SDL_getenv("NFS_AA");
        enum { kNone, kFxaa, kSmaa } mode = kSmaa;
#if defined(__ANDROID__)
        mode = kFxaa;
#endif
        if (value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0))
            mode = kNone;
        else if (value && SDL_strcasecmp(value, "fxaa") == 0)
            mode = kFxaa;
        else if (value && SDL_strcasecmp(value, "smaa") == 0)
            mode = kSmaa;
        m_antialias = mode == kFxaa;
        m_smaa = mode == kSmaa;
    }
    m_exposure = SDL_min(onOff("NFS_EXPOSURE", exposure::kStrength), 1.0f);
    m_lensRain = onOff("NFS_LENS_RAIN", lens::kAmount);
    m_lensSlide = onOff("NFS_LENS_RAIN_SLIDE", lens::kSlide);
    m_lensTurn = onOff("NFS_LENS_RAIN_TURN", lens::kTurn);
#if !defined(__ANDROID__)
    m_snowAtlas = loadSnowflakeAtlas();
    m_leafAtlas = loadLeafAtlas();
#endif
    m_exposureTrace = SDL_getenv("NFS_EXPOSURE_TRACE") != nullptr;
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] auto-exposure %.2f", double(m_exposure));
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                "[GFX] haze %.2f; glow %.2f; colour grade %s; anti-aliasing %s; headlights on objects %.2f; motion blur %.2f",
                double(m_haze), double(m_bloom), m_gradeOn ? "on" : "off", m_smaa ? "SMAA" : m_antialias ? "FXAA" : "off", double(m_headStrength),
                double(m_motionBlur));
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] the lamps' glow %.2f, their trails %.2f", double(m_lightGlow),
                double(m_lightTrails));
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] sharpening %.2f; height fog %.2f over %.0f m",
                double(m_sharpenAmount), double(m_heightFog), double(m_heightFogScale));
    {
        m_brightProgram = postProgram(compileShader, g_brightShader);
        {
            // The port's particles (drawParticles): NFS_PARTICLES=0 leaves the game's.
            const char* particles = SDL_getenv("NFS_PARTICLES");
            m_particlesOn = !(particles && (SDL_strcmp(particles, "0") == 0 || SDL_strcasecmp(particles, "off") == 0));
            const GLuint vertex = compileShader(GL_VERTEX_SHADER, "", g_particleVertexShader);
            const GLuint fragment = compileShader(GL_FRAGMENT_SHADER, particleTypeNames() + jetConstants() + leafConstants(), g_particleShader);
            m_particleProgram = glCreateProgram();
            glAttachShader(m_particleProgram, vertex);
            glAttachShader(m_particleProgram, fragment);
            glLinkProgram(m_particleProgram);
            GLint linked = 0;
            glGetProgramiv(m_particleProgram, GL_LINK_STATUS, &linked);
            if (!linked)
            {
                SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] particles: their shader did not link");
                m_particlesOn = false;
            }
            glDeleteShader(vertex);
            glDeleteShader(fragment);
            glGenVertexArrays(1, &m_particleArray);
            glGenBuffers(1, &m_particleBuffer);
        }
        m_compositeProgram = postProgram(compileShader, g_compositeShader, snowShaderConstants() + leanDefine(),
                                         leanSetting() ? g_compositeVertexShader : g_postVertexShader);
        if (m_fsrOn)
        {
            m_easuProgram = postProgram(compileShader, g_easuShader, leanDefine());
            GLint linked = 0;
            glGetProgramiv(m_easuProgram, GL_LINK_STATUS, &linked);
            if (!linked)
            {
                SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] FSR's upscaling did not link: the bilinear blit");
                glDeleteProgram(m_easuProgram);
                m_easuProgram = 0;
            }
            else
            {
                m_easuSource = glGetUniformLocation(m_easuProgram, "u_source");
                m_easuInSize = glGetUniformLocation(m_easuProgram, "u_inSize");
                m_easuOutSize = glGetUniformLocation(m_easuProgram, "u_outSize");
            }
        }
        if (m_smaa)
            initSmaa();
        m_brightSource = glGetUniformLocation(m_brightProgram, "u_source");
        m_compositeSource = glGetUniformLocation(m_compositeProgram, "u_source");
        m_compositeBright = glGetUniformLocation(m_compositeProgram, "u_bright");
        m_compositePixel = glGetUniformLocation(m_compositeProgram, "u_pixel");
        m_compositeBloom = glGetUniformLocation(m_compositeProgram, "u_bloom");
        m_compositeGrade = glGetUniformLocation(m_compositeProgram, "u_grade");
        m_compositeTint = glGetUniformLocation(m_compositeProgram, "u_tint");
        m_compositeAa = glGetUniformLocation(m_compositeProgram, "u_aa");
        m_compositeDepth = glGetUniformLocation(m_compositeProgram, "u_depth");
        m_compositeShadow = glGetUniformLocation(m_compositeProgram, "u_shadow");
        m_compositeSun = glGetUniformLocation(m_compositeProgram, "u_sun");
        m_compositeScale = glGetUniformLocation(m_compositeProgram, "u_scale");
        m_compositeCentre = glGetUniformLocation(m_compositeProgram, "u_centre");
        m_compositeUp = glGetUniformLocation(m_compositeProgram, "u_up");
        m_compositeSize = glGetUniformLocation(m_compositeProgram, "u_size");
        m_compositeBlur = glGetUniformLocation(m_compositeProgram, "u_blur");
        m_compositeBlurRadius = glGetUniformLocation(m_compositeProgram, "u_blurRadius");
        m_compositeBlurDepth = glGetUniformLocation(m_compositeProgram, "u_blurDepth");
        m_compositeFlare = glGetUniformLocation(m_compositeProgram, "u_flare");
        m_compositeBlurDebug = glGetUniformLocation(m_compositeProgram, "u_blurDebug");
        m_compositeNightLift = glGetUniformLocation(m_compositeProgram, "u_nightLift");
        m_compositeFringe = glGetUniformLocation(m_compositeProgram, "u_fringe");
        m_compositeCamR[0] = glGetUniformLocation(m_compositeProgram, "u_camR0");
        m_compositeCamR[1] = glGetUniformLocation(m_compositeProgram, "u_camR1");
        m_compositeCamR[2] = glGetUniformLocation(m_compositeProgram, "u_camR2");
        m_compositeCamT = glGetUniformLocation(m_compositeProgram, "u_camT");
        m_compositeCamOn = glGetUniformLocation(m_compositeProgram, "u_camOn");
        m_compositeLight = glGetUniformLocation(m_compositeProgram, "u_light");
        m_compositeHalo = glGetUniformLocation(m_compositeProgram, "u_halo");
        m_compositeTrailOn = glGetUniformLocation(m_compositeProgram, "u_trailOn");
        m_compositeGlare = glGetUniformLocation(m_compositeProgram, "u_glare");
        m_compositeGlareAt = glGetUniformLocation(m_compositeProgram, "u_glareAt");
        m_compositeGlareTint = glGetUniformLocation(m_compositeProgram, "u_glareTint");
        m_compositeAdapt = glGetUniformLocation(m_compositeProgram, "u_adapt");
        m_compositeExposure = glGetUniformLocation(m_compositeProgram, "u_exposure");
        m_compositeSnow = glGetUniformLocation(m_compositeProgram, "u_snow");
        m_compositeSnowSprites = glGetUniformLocation(m_compositeProgram, "u_snowSprites");
        m_compositeLensMap = glGetUniformLocation(m_compositeProgram, "u_lensMap");
        m_compositeLensOn = glGetUniformLocation(m_compositeProgram, "u_lensOn");
        m_compositeLightPost = glGetUniformLocation(m_compositeProgram, "u_lightPost");
        m_compositeLightPostOn = glGetUniformLocation(m_compositeProgram, "u_lightPostOn");
        glUseProgram(m_compositeProgram);
        glUniform1f(glGetUniformLocation(m_compositeProgram, "u_stops"), exposure::kStops);
        glUniform4f(m_compositeExposure, 0.0f, 0.0f, 0.0f, 0.0f);
        glUseProgram(0);
        m_lensProgram = postProgram(compileShader, g_lensRainShader);
        m_lightPostProgram = postProgram(compileShader, g_lightPostShader);
        m_skyOpenProgram = postProgram(compileShader, g_skyOpenShader);
        m_softLayerProgram = postProgram(compileShader, g_softLayerShader);
        m_shadowHalf = onOff("NFS_SHADOW_HALF", 1.0f) > 0.0f;
        {
            // NFS_CAR_SUN: the sun's sheen on the cars, 1 by default, 0 or off for none, up to 3.
            const char* value = SDL_getenv("NFS_CAR_SUN");
            float parsed = 1.0f;
            if (value && *value && SDL_strcasecmp(value, "on") != 0)
                parsed = (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0) ? 0.0f : float(SDL_atof(value));
            m_carSun = parsed >= 0.0f && parsed <= 3.0f ? parsed : 1.0f;
        }
        SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] the sun on the cars %.2f", double(m_carSun));
        if (m_shadowHalf || m_carSun > 0.0f || m_ao > 0.0f)
            m_shadowProgram = postProgram(compileShader, g_shadowMaskShader);
        if (m_ao > 0.0f)
            m_aoBlurProgram = postProgram(compileShader, g_aoBlurShader);
        SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] ambient occlusion %.2f", double(m_ao));
        m_softHalf = onOff("NFS_PARTICLES_HALF", 1.0f) > 0.0f;
        if (m_exposure > 0.0f)
        {
            m_meterProgram = postProgram(compileShader, g_meterShader);
            m_adaptProgram = postProgram(compileShader, g_adaptShader);
        }
        glGenFramebuffers(1, &m_lightFramebuffer);
        glGenFramebuffers(1, &m_depthFramebuffer);
        glGenVertexArrays(1, &m_postArray);
        glGenFramebuffers(1, &m_postFramebuffer);
    }
}

/* SMAA (NFS_AA=smaa; the default but on Android): Jimenez, Echevarria, Sousa
 * and Gutierrez's subpixel morphological anti-aliasing, version 2.8 at its
 * High preset, from its own shader source (third_party/smaa, MIT).  Three
 * passes over the picture as the composite reads it (m_postCopy, unit 0),
 * before it: the edges found by luma (m_smaaEdges, RG8, cleared first, as the
 * pass leaves a pixel with no edge alone); the weights each edge's pixels blend
 * with their neighbours by, looked up in its two tables -- the area of each
 * pattern of crossing edges (AreaTex, 160 x 560 RG8, filtered) and how far a
 * search may jump (SearchTex, 64 x 16 R8, not filtered), both uploaded as they
 * are, their own first row first, as the shader reads them; then the picture
 * blended by them (m_smaaResult), which the composite reads in place of FXAA.
 * The motion blur, the lens's drops and the rest still read the picture
 * itself.  Should a pass not compile or link, FXAA instead. */
namespace smaa
{
constexpr GLint kSourceUnit = 0, kResultUnit = 11, kEdgesUnit = 12, kAreaUnit = 13, kSearchUnit = 14, kWeightsUnit = 15;
const char kCommon[] =
    "#define SMAA_GLSL_3 1\n"
    "#define SMAA_PRESET_HIGH 1\n"
    "uniform vec4 u_rtMetrics;\n"
    "#define SMAA_RT_METRICS u_rtMetrics\n";
const char kVertexOnly[] = "#define SMAA_INCLUDE_PS 0\n";
const char kFragmentOnly[] = "#define SMAA_INCLUDE_VS 0\n";
#define SMAA_TRIANGLE \
    "vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2)); v_uv = p; gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);"
const char kEdgeVertex[] =
    "out vec2 v_uv;\nout vec4 v_offset[3];\n"
    "void main() { " SMAA_TRIANGLE " SMAAEdgeDetectionVS(v_uv, v_offset); }\n";
const char kEdgeFragment[] =
    "in vec2 v_uv;\nin vec4 v_offset[3];\nuniform sampler2D u_color;\nlayout(location = 0) out vec4 o_color;\n"
    "void main() { o_color = vec4(SMAALumaEdgeDetectionPS(v_uv, v_offset, u_color), 0.0, 0.0); }\n";
const char kWeightVertex[] =
    "out vec2 v_uv;\nout vec2 v_pixel;\nout vec4 v_offset[3];\n"
    "void main() { " SMAA_TRIANGLE " SMAABlendingWeightCalculationVS(v_uv, v_pixel, v_offset); }\n";
const char kWeightFragment[] =
    "in vec2 v_uv;\nin vec2 v_pixel;\nin vec4 v_offset[3];\n"
    "uniform sampler2D u_edges;\nuniform sampler2D u_area;\nuniform sampler2D u_search;\n"
    "layout(location = 0) out vec4 o_color;\n"
    "void main() { o_color = SMAABlendingWeightCalculationPS(v_uv, v_pixel, v_offset, u_edges, u_area, u_search, vec4(0.0)); }\n";
const char kBlendVertex[] =
    "out vec2 v_uv;\nout vec4 v_offset;\n"
    "void main() { " SMAA_TRIANGLE " SMAANeighborhoodBlendingVS(v_uv, v_offset); }\n";
const char kBlendFragment[] =
    "in vec2 v_uv;\nin vec4 v_offset;\nuniform sampler2D u_color;\nuniform sampler2D u_blend;\n"
    "layout(location = 0) out vec4 o_color;\n"
    "void main() { o_color = SMAANeighborhoodBlendingPS(v_uv, v_offset, u_color, u_blend); }\n";
#undef SMAA_TRIANGLE

/* One stage: the preamble, SMAA's settings, its source, then the pass's own. */
GLuint compile(GLenum type, const char* body)
{
    std::vector<const GLchar*> sources = { g_preamble, kCommon, type == GL_VERTEX_SHADER ? kVertexOnly : kFragmentOnly };
    for (const char* piece : g_smaaSource)
        sources.push_back(piece);
    sources.push_back("\n");
    sources.push_back(body);
    const GLuint shader = glCreateShader(type);
    glShaderSource(shader, GLsizei(sources.size()), sources.data(), nullptr);
    glCompileShader(shader);
    GLint status = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &status);
    if (!status)
    {
        GLchar log[2048];
        GLsizei length = 0;
        glGetShaderInfoLog(shader, sizeof log, &length, log);
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] SMAA shader: %s", log);
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

/* A pass's program, or 0. */
GLuint program(const char* vertexBody, const char* fragmentBody)
{
    const GLuint vertex = compile(GL_VERTEX_SHADER, vertexBody);
    const GLuint fragment = compile(GL_FRAGMENT_SHADER, fragmentBody);
    GLuint linked = 0;
    if (vertex && fragment)
    {
        linked = glCreateProgram();
        glAttachShader(linked, vertex);
        glAttachShader(linked, fragment);
        glLinkProgram(linked);
        GLint status = 0;
        glGetProgramiv(linked, GL_LINK_STATUS, &status);
        if (!status)
        {
            GLchar log[2048];
            GLsizei length = 0;
            glGetProgramInfoLog(linked, sizeof log, &length, log);
            SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] SMAA pass: %s", log);
            glDeleteProgram(linked);
            linked = 0;
        }
    }
    if (vertex)
        glDeleteShader(vertex);
    if (fragment)
        glDeleteShader(fragment);
    return linked;
}

/* A texture for SMAA: one level, clamped, filtered or not. */
GLuint texture(GLenum format, int width, int height, bool filtered)
{
    GLuint made = 0;
    glGenTextures(1, &made);
    glBindTexture(GL_TEXTURE_2D, made);
    glTexStorage2D(GL_TEXTURE_2D, 1, format, width, height);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, filtered ? GL_LINEAR : GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, filtered ? GL_LINEAR : GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    return made;
}
}  // namespace smaa

/* SMAA's three programs and its two tables, once (initPost).  FXAA instead
 * should any of them fail. */
void ThrashRenderer::initSmaa()
{
    m_smaaEdgeProgram = smaa::program(smaa::kEdgeVertex, smaa::kEdgeFragment);
    m_smaaWeightProgram = smaa::program(smaa::kWeightVertex, smaa::kWeightFragment);
    m_smaaBlendProgram = smaa::program(smaa::kBlendVertex, smaa::kBlendFragment);
    if (!m_smaaEdgeProgram || !m_smaaWeightProgram || !m_smaaBlendProgram)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] SMAA could not be made: FXAA instead");
        m_smaa = false;
        m_antialias = true;
        return;
    }
    GLint alignment = 4;
    glGetIntegerv(GL_UNPACK_ALIGNMENT, &alignment);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    m_smaaArea = smaa::texture(GL_RG8, AREATEX_WIDTH, AREATEX_HEIGHT, true);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, AREATEX_WIDTH, AREATEX_HEIGHT, GL_RG, GL_UNSIGNED_BYTE, areaTexBytes);
    m_smaaSearch = smaa::texture(GL_R8, SEARCHTEX_WIDTH, SEARCHTEX_HEIGHT, false);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, SEARCHTEX_WIDTH, SEARCHTEX_HEIGHT, GL_RED, GL_UNSIGNED_BYTE, searchTexBytes);
    glPixelStorei(GL_UNPACK_ALIGNMENT, alignment);
    glBindTexture(GL_TEXTURE_2D, 0);
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] SMAA ready (High)");
}

/* The three passes, the picture on unit 0 (postProcess), the result left on
 * smaa::kResultUnit for the composite and unit 0 as it was. */
void ThrashRenderer::runSmaa(unsigned int picture, int width, int height)
{
    if (m_smaaW != width || m_smaaH != height)
    {
        for (unsigned int* made : { &m_smaaEdges, &m_smaaWeights, &m_smaaResult })
            if (*made)
            {
                glDeleteTextures(1, made);
                *made = 0;
            }
        m_smaaEdges = smaa::texture(GL_RG8, width, height, true);
        m_smaaWeights = smaa::texture(GL_RGBA8, width, height, true);
        m_smaaResult = smaa::texture(GL_RGBA8, width, height, true);
        m_smaaW = width;
        m_smaaH = height;
    }
    GLfloat clear[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
    glGetFloatv(GL_COLOR_CLEAR_VALUE, clear);
    glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
    const float metrics[4] = { 1.0f / float(width), 1.0f / float(height), float(width), float(height) };
    for (GLuint unit : { 11u, 12u, 13u, 14u, 15u })
        glBindSampler(unit, 0);
    glBindFramebuffer(GL_FRAMEBUFFER, m_postFramebuffer);
    glViewport(0, 0, width, height);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, picture);
    // The edges.
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_smaaEdges, 0);
    glClear(GL_COLOR_BUFFER_BIT);
    glUseProgram(m_smaaEdgeProgram);
    glUniform4f(glGetUniformLocation(m_smaaEdgeProgram, "u_rtMetrics"), metrics[0], metrics[1], metrics[2], metrics[3]);
    glUniform1i(glGetUniformLocation(m_smaaEdgeProgram, "u_color"), smaa::kSourceUnit);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    // The weights.
    glActiveTexture(GL_TEXTURE0 + smaa::kEdgesUnit);
    glBindTexture(GL_TEXTURE_2D, m_smaaEdges);
    glActiveTexture(GL_TEXTURE0 + smaa::kAreaUnit);
    glBindTexture(GL_TEXTURE_2D, m_smaaArea);
    glActiveTexture(GL_TEXTURE0 + smaa::kSearchUnit);
    glBindTexture(GL_TEXTURE_2D, m_smaaSearch);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_smaaWeights, 0);
    glClear(GL_COLOR_BUFFER_BIT);
    glUseProgram(m_smaaWeightProgram);
    glUniform4f(glGetUniformLocation(m_smaaWeightProgram, "u_rtMetrics"), metrics[0], metrics[1], metrics[2], metrics[3]);
    glUniform1i(glGetUniformLocation(m_smaaWeightProgram, "u_edges"), smaa::kEdgesUnit);
    glUniform1i(glGetUniformLocation(m_smaaWeightProgram, "u_area"), smaa::kAreaUnit);
    glUniform1i(glGetUniformLocation(m_smaaWeightProgram, "u_search"), smaa::kSearchUnit);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    // The picture blended by them.
    glActiveTexture(GL_TEXTURE0 + smaa::kWeightsUnit);
    glBindTexture(GL_TEXTURE_2D, m_smaaWeights);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_smaaResult, 0);
    glUseProgram(m_smaaBlendProgram);
    glUniform4f(glGetUniformLocation(m_smaaBlendProgram, "u_rtMetrics"), metrics[0], metrics[1], metrics[2], metrics[3]);
    glUniform1i(glGetUniformLocation(m_smaaBlendProgram, "u_color"), smaa::kSourceUnit);
    glUniform1i(glGetUniformLocation(m_smaaBlendProgram, "u_blend"), smaa::kWeightsUnit);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glActiveTexture(GL_TEXTURE0 + smaa::kResultUnit);
    glBindTexture(GL_TEXTURE_2D, m_smaaResult);
    glActiveTexture(GL_TEXTURE0);
    glClearColor(clear[0], clear[1], clear[2], clear[3]);
}

static int levelsFor(int width, int height)
{
    int levels = 1;
    for (int size = SDL_max(width, height); size > 1; size >>= 1)
        ++levels;
    return levels;
}

/* The sky as the frame drew it, before the world: into m_sky with its levels,
 * for the haze.  From the framebuffer drawPending has bound. */
void ThrashRenderer::takeSky(int width, int height)
{
    m_skyTaken = true;
    if (!m_sky || m_skyW != width || m_skyH != height)
    {
        if (m_sky)
            glDeleteTextures(1, &m_sky);
        glGenTextures(1, &m_sky);
        glBindTexture(GL_TEXTURE_2D, m_sky);
        glTexStorage2D(GL_TEXTURE_2D, levelsFor(width, height), GL_RGBA8, width, height);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        m_skyW = width;
        m_skyH = height;
    }
    const GLboolean scissor = glIsEnabled(GL_SCISSOR_TEST);
    glDisable(GL_SCISSOR_TEST);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, m_sky);
    glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, width, height);
    glGenerateMipmap(GL_TEXTURE_2D);
    glActiveTexture(GL_TEXTURE0);
    if (scissor)
        glEnable(GL_SCISSOR_TEST);
    m_skyValid = true;
}

/* The world's picture through FXAA, the glow and the grade, back into the
 * framebuffer, before the HUD.  drawPending sets its own state again after. */
/* The lamps' layer (full size, with levels for the halo and the trails,
 * initPost), made with the post's textures, empty. */
void ThrashRenderer::allocateLightLayer(int width, int height)
{
    if (!m_lightFramebuffer || (m_lightGlow <= 0.0f && m_lightTrails <= 0.0f))
        return;
    if (m_lightLayer)
        glDeleteTextures(1, &m_lightLayer);
    auto make = [&](unsigned int& texture, int levels) {
        glGenTextures(1, &texture);
        glBindTexture(GL_TEXTURE_2D, texture);
        glTexStorage2D(GL_TEXTURE_2D, levels, GL_RGBA8, width, height);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, levels > 1 ? GL_LINEAR_MIPMAP_LINEAR : GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    };
    make(m_lightLayer, levelsFor(width, height));
    glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
    glBindFramebuffer(GL_FRAMEBUFFER, m_lightFramebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_lightLayer, 0);
    const unsigned int depthBuffer = m_sceneScaled ? m_sceneDepth : m_depthBuffer;
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depthBuffer);
    m_lightDepth = depthBuffer;
    glClear(GL_COLOR_BUFFER_BIT);
    glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
}

/* The port's particles over the world (g_particleShader): a quad each, two
 * triangles, the grains and puffs blended over the picture back to front and
 * the sparks added on last, none writing the picture's alpha (what is a car
 * and what is not, for the passes after) but what the wheels throw off the
 * ground, which marks it kSharpAlpha for the motion blur to leave alone. */
namespace particles
{
// The picture's alpha where a grain, a blade or a chip of ice is: under the
// composite's BLUR_SHARP (0.9), so it is never smeared, and over 0.5, so the
// passes that look for a car (the shadows, the sun on the paint) do not take it for one.
constexpr float kSharpAlpha = 0.6f;

/* Round the mirror's rectangle its half-size layer is drawn this many of its
 * own pixels further, for the filter to read at the edges, and the depth is
 * copied far enough out to draw them against. */
constexpr int kSoftBorder = 1;
constexpr int kDepthBorder = 2 * kSoftBorder + 2;

/* A puff (the rain's spray, dust) is drawn only as far out as it shows
 * (puffReach): beyond that it covers under half a step of the picture's 8
 * bits, which the blend rounds to no change at all.  The oldest puffs, all but
 * faded, are the biggest, and were most of the spray's pixels for nothing. */
constexpr float kLeastShown = 0.45f / 255.0f;
constexpr int kReachSteps = 256;    // radii worked out, from the middle to the rim
constexpr int kNoiseSteps = 64;     // the noise's values tried at each, 0 to 1

/* NFS_PUFF_TRIM: 0 or off draws every puff's whole quad, to compare. */
static bool puffTrimSetting()
{
    static const bool on = [] {
        const char* value = SDL_getenv("NFS_PUFF_TRIM");
        return !(value && (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0));
    }();
    return on;
}

/* How far out a puff of this alpha shows, as a share of its size; 0 for not at
 * all.  The most g_particleShader's puff can cover at each radius, whatever its
 * noise there, is the formula at the end of its main(): keep the two the same. */
static float puffReach(float alpha)
{
    static const std::vector<float> most = [] {
        std::vector<float> cover(kReachSteps + 1);
        for (int i = 0; i <= kReachSteps; ++i)
        {
            const float r = float(i) / float(kReachSteps);
            for (int k = 0; k <= kNoiseSteps; ++k)
            {
                const float n = float(k) / float(kNoiseSteps);
                cover[std::size_t(i)] = SDL_max(cover[std::size_t(i)],
                                                (1.0f - smoothStep(0.15f, 1.0f, r + (n - 0.5f) * 0.7f))
                                                    * (0.55f + 0.45f * n) * (1.0f - smoothStep(0.6f, 1.0f, r)));
            }
        }
        return cover;   // never rising outwards
    }();
    const auto end = std::partition_point(most.begin(), most.end(),
                                          [alpha](float cover) { return cover * alpha > kLeastShown; });
    return SDL_min(float(end - most.begin()) / float(kReachSteps), 1.0f);
}
}  // namespace particles
/* The particles' noise (g_particleShader's u_noise): 256 by 256 values, the
 * same each run, wrapping, filtered. */
static unsigned int makeNoise()
{
    std::vector<unsigned char> values(256 * 256);
    std::uint32_t state = 0x9e3779b9u;
    for (unsigned char& v : values)
    {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        v = (unsigned char)(state >> 24);
    }
    unsigned int texture = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexStorage2D(GL_TEXTURE_2D, 1, GL_R8, 256, 256);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 256, 256, GL_RED, GL_UNSIGNED_BYTE, values.data());
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT);
    return texture;
}

/* The rear-view mirror's particles, over its world and under the rest of the
 * HUD.  The mirror is drawn after the main view's whole-picture pass, at the
 * frame's own size, so they read a copy of the picture and of the depth of
 * their own, taken of its rectangle alone.  Leaves the state for its caller to
 * set again. */
void ThrashRenderer::drawMirrorParticles(const ThrashDraw& draw)
{
    if (!m_particlesOn || !m_particleProgram || (m_sceneScaled && !m_postDone))
        return;
    const int width = int(draw.width), height = int(draw.height);
    const Batch& world = draw.batches[draw.mirrorAfter];
    const int x0 = SDL_clamp(int(world.clipMinX), 0, width), x1 = SDL_clamp(int(world.clipMaxX), 0, width);
    const int y0 = SDL_clamp(int(world.clipMinY), 0, height), y1 = SDL_clamp(int(world.clipMaxY), 0, height);
    if (x1 <= x0 || y1 <= y0)
        return;
    glBindSampler(0, 0);
    glActiveTexture(GL_TEXTURE0);
    if (!m_mirrorCopy || m_mirrorW != width || m_mirrorH != height)
    {
        for (unsigned int* texture : { &m_mirrorCopy, &m_mirrorDepth })
        {
            const bool depth = texture == &m_mirrorDepth;
            if (*texture)
                glDeleteTextures(1, texture);
            glGenTextures(1, texture);
            glBindTexture(GL_TEXTURE_2D, *texture);
            glTexStorage2D(GL_TEXTURE_2D, 1, depth ? GL_DEPTH_COMPONENT16 : GL_RGBA8, width, height);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        }
        if (!m_mirrorFramebuffer)
            glGenFramebuffers(1, &m_mirrorFramebuffer);
        glBindFramebuffer(GL_FRAMEBUFFER, m_mirrorFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, m_mirrorDepth, 0);
        m_mirrorW = width;
        m_mirrorH = height;
    }
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_CULL_FACE);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, m_framebuffer);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, m_mirrorFramebuffer);
    const int dx0 = SDL_max(x0 - particles::kDepthBorder, 0), dx1 = SDL_min(x1 + particles::kDepthBorder, width);
    const int dy0 = SDL_max(y0 - particles::kDepthBorder, 0), dy1 = SDL_min(y1 + particles::kDepthBorder, height);
    glBlitFramebuffer(dx0, dy0, dx1, dy1, dx0, dy0, dx1, dy1, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
    glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
    glBindTexture(GL_TEXTURE_2D, m_mirrorCopy);
    glCopyTexSubImage2D(GL_TEXTURE_2D, 0, x0, y0, x0, y0, x1 - x0, y1 - y0);
    glEnable(GL_SCISSOR_TEST);
    glScissor(x0, y0, x1 - x0, y1 - y0);
    const int area[4] = { x0, y0, x1, y1 };
    drawParticles(draw, { *draw.mirrorParticles, m_mirrorCopy, m_mirrorDepth, draw.mirrorRange, m_framebuffer,
                          m_mirrorSoft, area, false }, width, height);
    glDisable(GL_SCISSOR_TEST);
}

void ThrashRenderer::drawParticles(const ThrashDraw& draw, const ParticlePass& pass, int width, int height)
{
    struct Corner
    {
        float x, y, u, v, r, g, b, a, fx, fy, depth, seed, type, turn;
    };
    const std::vector<EffectParticle>& list = pass.list;
    /* Four runs, in this order: the soft ones (spray's mist, smoke) blended in
     * the half-size layer; the rest of the blended ones; what the wheels throw
     * off the ground (grains, grass blades, chips of ice), blended too and
     * marking the picture's alpha kSharpAlpha, so the motion blur leaves them
     * sharp (BLUR_SHARP in the composite) -- smeared at speed they were all but
     * gone; the added ones. */
    std::vector<Corner> soft, corners, sharp, added;
    soft.reserve(list.size() * 6);
    corners.reserve(list.size() * 6);
    sharp.reserve(list.size() * 6);
    added.reserve(list.size() * 6);
    const bool trim = particles::puffTrimSetting();
    for (const EffectParticle& p : list)
    {
        if (p.type == EffectParticle::Leaf && !m_leafAtlas)
            continue;   // no sprites (Android, or the atlas missing): no leaves
        /* A spark, a streak, a drop and a flake are quads stretched from where
         * they were to where they are -- white hot at its head, a drop and a
         * flake soft at both ends; a flame is a quad like a puff's, but added
         * to what is behind it rather than blended over it -- light, not paint. */
        const bool stretch = p.type == EffectParticle::Spark || p.type == EffectParticle::Streak
                             || p.type == EffectParticle::Droplet || p.type == EffectParticle::Flake;
        const bool additive = (stretch && p.type != EffectParticle::Flake)
                              || p.type == EffectParticle::Flame || p.type == EffectParticle::Glow;
        float ax, ay, bx, by;   // the quad's two axes, half its length and width
        if (stretch)
        {
            float dx = p.x - p.tx, dy = p.y - p.ty;
            float length = std::sqrt(dx * dx + dy * dy);
            if (length < 1e-3f)
            {
                dx = 1.0f;
                dy = 0.0f;
                length = 1.0f;
            }
            const float half = 0.5f * length + p.size;
            ax = dx / length * half;
            ay = dy / length * half;
            bx = -dy / length * p.size;
            by = dx / length * p.size;
        }
        else
        {
            ax = p.size;
            ay = 0.0f;
            bx = 0.0f;
            /* A smoke cloud's height is its own, over its width (p.turn): the
             * drifting one is taller than it is wide. */
            by = p.size * (p.type == EffectParticle::Smoke ? p.turn : 1.0f);
        }
        float reach = 1.0f;   // the share of the quad drawn, its middle
        if (p.type == EffectParticle::Puff && trim)
        {
            reach = particles::puffReach(p.a);
            if (reach <= 0.0f)
                continue;
        }
        const bool cloud = !additive && m_softHalf
                           && (p.type == EffectParticle::Puff || p.type == EffectParticle::Smoke);
        // A leaf a wheel threw up has 2 over its dryness (native_particles.cpp, leavesFromWheels).
        const bool kickedLeaf = p.type == EffectParticle::Leaf && p.ty >= 2.0f;
        const bool thrown = pass.marked && !additive && (p.type == EffectParticle::Grain || p.type == EffectParticle::Blade
                                          || p.type == EffectParticle::Frost || p.type == EffectParticle::Shard
                                          || kickedLeaf);
        std::vector<Corner>& into = additive ? added : cloud ? soft : thrown ? sharp : corners;
        const float cx = stretch ? 0.5f * (p.x + p.tx) : p.x;
        const float cy = stretch ? 0.5f * (p.y + p.ty) : p.y;
        const float fromX = stretch ? -1.0f : (p.type == EffectParticle::Glow ? p.x / float(SDL_max(int(draw.width), 1)) : p.tx);
        const float fromY = p.type == EffectParticle::Glow ? p.y / float(SDL_max(int(draw.height), 1)) : (kickedLeaf ? p.ty - 2.0f : p.ty);
        auto corner = [&](float s, float t) {
            into.push_back({ cx + ax * s + bx * t, cy + ay * s + by * t, s, t, p.r, p.g, p.b, p.a, fromX,
                             fromY,
                                p.depth, p.seed, p.type, p.turn });
        };
        corner(-reach, -reach); corner(reach, -reach); corner(reach, reach);
        corner(-reach, -reach); corner(reach, reach); corner(-reach, reach);
    }
    const std::size_t softCount = soft.size(), blendedCount = corners.size(), sharpCount = sharp.size();
    const std::size_t addedCount = added.size();
    soft.insert(soft.end(), corners.begin(), corners.end());
    soft.insert(soft.end(), sharp.begin(), sharp.end());
    soft.insert(soft.end(), added.begin(), added.end());
    const std::vector<Corner>& all = soft;
    glBindVertexArray(m_particleArray);
    glBindBuffer(GL_ARRAY_BUFFER, m_particleBuffer);
    glBufferData(GL_ARRAY_BUFFER, GLsizeiptr(all.size() * sizeof(Corner)), all.data(), GL_STREAM_DRAW);
    const GLsizei stride = sizeof(Corner);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, stride, (const void*)offsetof(Corner, x));
    glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, stride, (const void*)offsetof(Corner, u));
    glVertexAttribPointer(2, 4, GL_FLOAT, GL_FALSE, stride, (const void*)offsetof(Corner, r));
    glVertexAttribPointer(3, 2, GL_FLOAT, GL_FALSE, stride, (const void*)offsetof(Corner, fx));
    glVertexAttribPointer(4, 4, GL_FLOAT, GL_FALSE, stride, (const void*)offsetof(Corner, depth));
    for (GLuint k = 0; k < 5; ++k)
        glEnableVertexAttribArray(k);
    glUseProgram(m_particleProgram);
    glUniform1i(glGetUniformLocation(m_particleProgram, "u_source"), 0);
    glUniform1i(glGetUniformLocation(m_particleProgram, "u_depth"), 2);
    // Their places are in the frame's pixels; `width` and `height` are the world's target's (NFS_RENDER_SCALE).
    glUniform2f(glGetUniformLocation(m_particleProgram, "u_size"), float(draw.width), float(draw.height));
    glUniform2f(glGetUniformLocation(m_particleProgram, "u_depthRange"), pass.range[0], pass.range[1]);
    glUniform1i(glGetUniformLocation(m_particleProgram, "u_open"), 7);
    if (!m_particleNoise)
        m_particleNoise = makeNoise();
    glUniform1i(glGetUniformLocation(m_particleProgram, "u_noise"), 8);
    glActiveTexture(GL_TEXTURE8);
    glBindTexture(GL_TEXTURE_2D, m_particleNoise);
    glUniform1i(glGetUniformLocation(m_particleProgram, "u_leaves"), leaves::kUnit);
    glActiveTexture(GL_TEXTURE0 + leaves::kUnit);
    glBindTexture(GL_TEXTURE_2D, m_leafAtlas);
    glActiveTexture(GL_TEXTURE7);
    if (m_skyOpen[0])
    {
        glBindTexture(GL_TEXTURE_2D, m_skyOpen[m_skyIndex]);
        glUniform2f(glGetUniformLocation(m_particleProgram, "u_openFade"), overhead::kNone, overhead::kAll);
    }
    else
    {
        // No sky looked for (its shader failed): the weather as it is, all of it.
        glBindTexture(GL_TEXTURE_2D, pass.source);
        glUniform2f(glGetUniformLocation(m_particleProgram, "u_openFade"), -2.0f, -1.0f);
    }
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D, pass.depth);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, pass.source);
    glEnable(GL_BLEND);
    /* The soft ones at half the size -- a quarter of the pixels, and the
     * rain's spray piles big ones up near the lens -- into a layer cleared to
     * nothing: its colour premultiplied, its alpha what they cover; then the
     * layer laid over the picture, filtered (2026-11-18). */
    if (softCount && m_softLayerProgram)
    {
        const int halfW = SDL_max(width / 2, 1), halfH = SDL_max(height / 2, 1);
        SoftLayer& layer = pass.soft;
        if (!layer.texture || layer.width != halfW || layer.height != halfH)
        {
            if (layer.texture)
                glDeleteTextures(1, &layer.texture);
            glGenTextures(1, &layer.texture);
            glBindTexture(GL_TEXTURE_2D, layer.texture);
            glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, halfW, halfH);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
            glBindTexture(GL_TEXTURE_2D, pass.source);
            if (!layer.framebuffer)
                glGenFramebuffers(1, &layer.framebuffer);
            layer.width = halfW;
            layer.height = halfH;
        }
        glBindFramebuffer(GL_FRAMEBUFFER, layer.framebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, layer.texture, 0);
        glViewport(0, 0, halfW, halfH);
        if (pass.area)
        {
            // The scissor is on (drawMirrorParticles): the same rectangle here, outward.
            const int left = SDL_max(pass.area[0] / 2 - particles::kSoftBorder, 0);
            const int top = SDL_max(pass.area[1] / 2 - particles::kSoftBorder, 0);
            glScissor(left, top, SDL_min((pass.area[2] + 1) / 2 + particles::kSoftBorder, halfW) - left,
                      SDL_min((pass.area[3] + 1) / 2 + particles::kSoftBorder, halfH) - top);
        }
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
        glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
        glClear(GL_COLOR_BUFFER_BIT);
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        glUniform2f(glGetUniformLocation(m_particleProgram, "u_invTarget"), 1.0f / float(halfW), 1.0f / float(halfH));
        glDrawArrays(GL_TRIANGLES, 0, GLsizei(softCount));
        glBindFramebuffer(GL_FRAMEBUFFER, pass.target);
        if (pass.area)
            glScissor(pass.area[0], pass.area[1], pass.area[2] - pass.area[0], pass.area[3] - pass.area[1]);
        glViewport(0, 0, width, height);
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_FALSE);
        glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        glUseProgram(m_softLayerProgram);
        glUniform1i(glGetUniformLocation(m_softLayerProgram, "u_layer"), 9);
        glActiveTexture(GL_TEXTURE9);
        glBindTexture(GL_TEXTURE_2D, layer.texture);
        glActiveTexture(GL_TEXTURE0);
        glBindVertexArray(m_postArray);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glBindVertexArray(m_particleArray);
        glUseProgram(m_particleProgram);
    }
    glUniform2f(glGetUniformLocation(m_particleProgram, "u_invTarget"), 1.0f / float(SDL_max(width, 1)), 1.0f / float(SDL_max(height, 1)));
    glViewport(0, 0, width, height);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_FALSE);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    if (!m_softLayerProgram && softCount)
        glDrawArrays(GL_TRIANGLES, 0, GLsizei(softCount));   // no layer to draw them in: as before
    if (blendedCount)
        glDrawArrays(GL_TRIANGLES, GLsizei(softCount), GLsizei(blendedCount));
    if (sharpCount)
    {
        // Their alpha towards kSharpAlpha by how much of them shows: the blur's mark.
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
        glBlendColor(0.0f, 0.0f, 0.0f, particles::kSharpAlpha);
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_CONSTANT_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
        glDrawArrays(GL_TRIANGLES, GLsizei(softCount + blendedCount), GLsizei(sharpCount));
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_FALSE);
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    }
    if (addedCount)
    {
        glBlendFunc(GL_SRC_ALPHA, GL_ONE);
        glDrawArrays(GL_TRIANGLES, GLsizei(softCount + blendedCount + sharpCount), GLsizei(addedCount));
    }
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDisable(GL_BLEND);
}

/* How much sky is overhead this frame (g_skyOpenShader), from the depth copied
 * into m_postDepth, into m_skyOpen[m_skyIndex] from the last frame's.  The
 * picture's framebuffer is bound again after. */
void ThrashRenderer::meterSkyOpen(bool raining)
{
    if (!m_skyOpenProgram)
        return;
    if (!m_skyOpen[0])
        for (unsigned int& texture : m_skyOpen)
        {
            glGenTextures(1, &texture);
            glBindTexture(GL_TEXTURE_2D, texture);
            glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, 1, 1);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        }
    const Uint64 now = SDL_GetTicksNS();
    const float since = m_skyOpenNs ? float(double(now - m_skyOpenNs) * 1e-9) : 1e9f;
    m_skyOpenNs = now;
    const bool restart = since > overhead::kRestartAfter;
    const float rate = restart ? 1.0f : 1.0f - std::exp(-since / overhead::kSeconds);
    const float wetting = restart ? 1.0f : 1.0f - std::exp(-since / lens::kWetSeconds);
    const float drying = restart ? 1.0f : 1.0f - std::exp(-since / lens::kDrySeconds);
    /* The snow on the glass comes as fast as the sky shows and goes slowly. */
    const float covering = restart ? 1.0f : 1.0f - std::exp(-since / snow::kComeSeconds);
    const float leaving = restart ? 1.0f : 1.0f - std::exp(-since / snow::kGoSeconds);
    glActiveTexture(GL_TEXTURE6);
    glBindTexture(GL_TEXTURE_2D, m_skyOpen[m_skyIndex]);
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D, m_postDepth);
    m_skyIndex ^= 1;
    glBindFramebuffer(GL_FRAMEBUFFER, m_postFramebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_skyOpen[m_skyIndex], 0);
    glViewport(0, 0, 1, 1);
    glUseProgram(m_skyOpenProgram);
    glUniform1i(glGetUniformLocation(m_skyOpenProgram, "u_depth"), 2);
    glUniform1i(glGetUniformLocation(m_skyOpenProgram, "u_last"), 6);
    glUniform1f(glGetUniformLocation(m_skyOpenProgram, "u_rate"), rate);
    glUniform2f(glGetUniformLocation(m_skyOpenProgram, "u_band"), overhead::kBandFrom, overhead::kBandTo);
    glUniform1f(glGetUniformLocation(m_skyOpenProgram, "u_raining"), raining && m_lensRain > 0.0f ? 1.0f : 0.0f);
    glUniform3f(glGetUniformLocation(m_skyOpenProgram, "u_lensRate"), wetting, drying, lens::kSkyToWet);
    glUniform2f(glGetUniformLocation(m_skyOpenProgram, "u_openFade"), overhead::kNone, overhead::kAll);
    glUniform2f(glGetUniformLocation(m_skyOpenProgram, "u_snowRate"), covering, leaving);
    glBindVertexArray(m_postArray);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glActiveTexture(GL_TEXTURE0);
    glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
}

/* Auto-exposure's meter and adaptation (g_meterShader, g_adaptShader): the
 * picture in m_postCopy (on unit 0) metered, and this frame's eye and usual
 * brightness written to m_adapt[m_adaptIndex] from the last frame's.  The
 * picture's framebuffer is bound again after.  False where they cannot be. */
bool ThrashRenderer::meterExposure()
{
    if (!m_meterProgram || !m_adaptProgram)
        return false;
    auto make = [](unsigned int& texture, int size, int levels) {
        glGenTextures(1, &texture);
        glBindTexture(GL_TEXTURE_2D, texture);
        glTexStorage2D(GL_TEXTURE_2D, levels, GL_RGBA8, size, size);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, levels > 1 ? GL_LINEAR_MIPMAP_LINEAR : GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, levels > 1 ? GL_LINEAR : GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    };
    if (!m_meter)
    {
        make(m_meter, exposure::kMeterSize, exposure::kMeterLevels);
        make(m_adapt[0], 1, 1);
        make(m_adapt[1], 1, 1);
    }
    /* The step since the last race picture; after a while without one -- the
     * menus, a new race, a pause -- the eye and the usual both start from what
     * is seen now. */
    const Uint64 now = SDL_GetTicksNS();
    const float since = m_adaptNs ? float(double(now - m_adaptNs) * 1e-9) : 1e9f;
    m_adaptNs = now;
    const bool restart = since > exposure::kRestartAfter;
    const float dt = SDL_min(since, exposure::kLongestStep);
    auto rate = [&](float seconds) { return restart ? 1.0f : 1.0f - std::exp(-dt / seconds); };

    glBindFramebuffer(GL_FRAMEBUFFER, m_postFramebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_meter, 0);
    glViewport(0, 0, exposure::kMeterSize, exposure::kMeterSize);
    glUseProgram(m_meterProgram);
    glUniform1i(glGetUniformLocation(m_meterProgram, "u_source"), 0);
    glUniform1f(glGetUniformLocation(m_meterProgram, "u_stops"), exposure::kStops);
    glUniform2f(glGetUniformLocation(m_meterProgram, "u_texel"), 0.25f / float(exposure::kMeterSize),
                0.25f / float(exposure::kMeterSize));
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glActiveTexture(GL_TEXTURE5);
    glBindTexture(GL_TEXTURE_2D, m_meter);
    glGenerateMipmap(GL_TEXTURE_2D);
    glActiveTexture(GL_TEXTURE6);
    glBindTexture(GL_TEXTURE_2D, m_adapt[m_adaptIndex]);
    m_adaptIndex ^= 1;
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_adapt[m_adaptIndex], 0);
    glViewport(0, 0, 1, 1);
    glUseProgram(m_adaptProgram);
    glUniform1i(glGetUniformLocation(m_adaptProgram, "u_meter"), 5);
    glUniform1i(glGetUniformLocation(m_adaptProgram, "u_last"), 6);
    glUniform1f(glGetUniformLocation(m_adaptProgram, "u_meterLevel"), float(exposure::kMeterLevels - 1));
    glUniform4f(glGetUniformLocation(m_adaptProgram, "u_rate"), rate(exposure::kEyeToDark), rate(exposure::kEyeToLight),
                rate(exposure::kUsualToDark), rate(exposure::kUsualToLight));
    glDrawArrays(GL_TRIANGLES, 0, 3);
    /* NFS_EXPOSURE_TRACE: once a second, what the eye and the usual are and
     * what that makes of the picture -- read back, so only when asked. */
    if (m_exposureTrace && now - m_exposureSaidNs > 1000000000ull)
    {
        m_exposureSaidNs = now;
        unsigned char texel[4] = {};
        glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, texel);
        auto stops = [](unsigned char hi, unsigned char lo) {
            return (float(hi) / 255.0f + float(lo) / 255.0f / 255.0f) * exposure::kStops - exposure::kStops;
        };
        const float eye = stops(texel[0], texel[1]), usual = stops(texel[2], texel[3]);
        const float off = usual - eye;
        const float d = (off < 0.0f ? -1.0f : 1.0f) * SDL_max(SDL_fabsf(off) - exposure::kDeadZone, 0.0f) * m_exposure;
        SDL_Log("[EXPOSURE] scene %.2f stops, usual %.2f, picture %+.2f stops", double(eye), double(usual),
                double(SDL_clamp(d, -exposure::kMostDown, exposure::kMostUp)));
    }
    glActiveTexture(GL_TEXTURE0);
    glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
    return true;
}

/* The scaled world's target (NFS_RENDER_SCALE): a colour texture as the
 * frame's (RGBA8, its alpha the cars' mask as in the frame) and a depth buffer
 * of the frame's own precision, 16 bits -- what postProcess blits into its
 * depth texture.  Made again when the size changes; if it cannot be made the
 * scale is let go for the rest of the run, said once. */
bool ThrashRenderer::sceneFor(int width, int height)
{
    if (m_sceneFramebuffer && m_sceneW == width && m_sceneH == height)
        return true;
    if (m_sceneFramebuffer)
        glDeleteFramebuffers(1, &m_sceneFramebuffer);
    if (m_sceneColor)
        glDeleteTextures(1, &m_sceneColor);
    if (m_sceneDepth)
        glDeleteRenderbuffers(1, &m_sceneDepth);
    m_sceneFramebuffer = m_sceneColor = m_sceneDepth = 0;
    m_leafMaskDepth = 0;
    m_lightDepth = 0;
    glGenTextures(1, &m_sceneColor);
    glBindTexture(GL_TEXTURE_2D, m_sceneColor);
    glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, width, height);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glGenRenderbuffers(1, &m_sceneDepth);
    glBindRenderbuffer(GL_RENDERBUFFER, m_sceneDepth);
    glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT16, width, height);
    glGenFramebuffers(1, &m_sceneFramebuffer);
    glBindFramebuffer(GL_FRAMEBUFFER, m_sceneFramebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_sceneColor, 0);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, m_sceneDepth);
    const GLenum drawBuffers[1] = { GL_COLOR_ATTACHMENT0 };
    glDrawBuffers(1, drawBuffers);
    const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    if (status == GL_FRAMEBUFFER_COMPLETE)
    {
        // Cleared once as it is made: the frame's clear came before it was there.
        glDisable(GL_SCISSOR_TEST);
        glDepthMask(GL_TRUE);
        glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
        glClearDepth(1.0);
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    }
    glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
    if (status != GL_FRAMEBUFFER_COMPLETE)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] the scaled world's target %dx%d is not complete (0x%x): "
                     "drawn at full size", width, height, unsigned(status));
        glDeleteFramebuffers(1, &m_sceneFramebuffer);
        glDeleteTextures(1, &m_sceneColor);
        glDeleteRenderbuffers(1, &m_sceneDepth);
        m_sceneFramebuffer = m_sceneColor = m_sceneDepth = 0;
        m_renderScale = 1.0f;
        m_scaleBroken.store(true, std::memory_order_relaxed);
        return false;
    }
    m_sceneW = width;
    m_sceneH = height;
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] the race's world drawn at %dx%d", width, height);
    return true;
}

bool ThrashRenderer::ensureLeafMask(int width, int height, unsigned int depthBuffer)
{
    if (m_leafMaskBroken)
        return false;
    if (m_leafMask && m_leafMaskFbo && m_leafMaskW == width && m_leafMaskH == height
        && m_leafMaskDepth == depthBuffer)
        return true;
    if (!m_leafMask || m_leafMaskW != width || m_leafMaskH != height)
    {
        if (m_leafMask)
            glDeleteTextures(1, &m_leafMask);
        glGenTextures(1, &m_leafMask);
        glBindTexture(GL_TEXTURE_2D, m_leafMask);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RG8, width, height);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        m_leafMaskHasData = false;
    }
    if (!m_leafMaskFbo)
        glGenFramebuffers(1, &m_leafMaskFbo);
    glBindFramebuffer(GL_FRAMEBUFFER, m_leafMaskFbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_leafMask, 0);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depthBuffer);
    const GLenum drawBuffers[1] = { GL_COLOR_ATTACHMENT0 };
    glDrawBuffers(1, drawBuffers);
    const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
    if (status != GL_FRAMEBUFFER_COMPLETE)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] the leaves' mask %dx%d is not complete (0x%x): disabled",
                     width, height, unsigned(status));
        if (m_leafMask)
            glDeleteTextures(1, &m_leafMask);
        if (m_leafMaskFbo)
            glDeleteFramebuffers(1, &m_leafMaskFbo);
        m_leafMask = m_leafMaskFbo = m_leafMaskDepth = 0;
        m_leafMaskW = m_leafMaskH = 0;
        m_leafMaskHasData = false;
        m_leafMaskBroken = true;
        return false;
    }
    m_leafMaskW = width;
    m_leafMaskH = height;
    m_leafMaskDepth = depthBuffer;
    return true;
}

/* The menus drawn at the window's own size, or near it (NFS_MENU_SMOOTH).  The game draws
 * them, their turning car and track map too, as a picture of 640 x 480, which
 * was stretched over the window: on 3072 x 1728 each of its pixels a block of
 * 3.6, every slanted edge a stair.  Its vertices are places on that picture
 * with their fractions, so they are drawn as they are into a target up to the size
 * of the window's picture, four samples a pixel (an edge's own smoothing: the
 * lettering is not touched, as SMAA smeared it).  False: not made, the menus as
 * the game draws them from then on. */
bool ThrashRenderer::menuFor(int width, int height)
{
    // The window's size as it was last shown; until then the game's own way.
    const int windowW = m_renderer->m_lastWindowW, windowH = m_renderer->m_lastWindowH;
    if (windowW <= 0 || windowH <= 0)
        return false;
    const float fits = SDL_min(float(windowW) / float(SDL_max(width, 1)), float(windowH) / float(SDL_max(height, 1)));
    const float scale = SDL_max(1.0f, SDL_min(fits, float(m_menuLines) / float(SDL_max(height, 1))));
    const int w = int(std::lround(float(width) * scale)), h = int(std::lround(float(height) * scale));
    if (m_menuFramebuffer && m_menuW == w && m_menuH == h)
        return true;
    if (!m_menuFramebuffer)
    {
        glGenFramebuffers(1, &m_menuFramebuffer);
        glGenFramebuffers(1, &m_menuResolve);
        glGenRenderbuffers(1, &m_menuColor);
        glGenRenderbuffers(1, &m_menuDepth);
    }
    if (m_menuTexture)
        glDeleteTextures(1, &m_menuTexture);
    glGenTextures(1, &m_menuTexture);
    glBindTexture(GL_TEXTURE_2D, m_menuTexture);
    glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, w, h);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    GLint most = 0;
    glGetIntegerv(GL_MAX_SAMPLES, &most);
    const GLsizei samples = GLsizei(SDL_min(most, 4));
    glBindRenderbuffer(GL_RENDERBUFFER, m_menuColor);
    glRenderbufferStorageMultisample(GL_RENDERBUFFER, samples, GL_RGBA8, w, h);
    glBindRenderbuffer(GL_RENDERBUFFER, m_menuDepth);
    glRenderbufferStorageMultisample(GL_RENDERBUFFER, samples, GL_DEPTH_COMPONENT16, w, h);
    glBindFramebuffer(GL_FRAMEBUFFER, m_menuResolve);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_menuTexture, 0);
    const GLenum resolve = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    glBindFramebuffer(GL_FRAMEBUFFER, m_menuFramebuffer);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, m_menuColor);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, m_menuDepth);
    const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    if (status != GL_FRAMEBUFFER_COMPLETE || resolve != GL_FRAMEBUFFER_COMPLETE)
    {
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] the menus' target %dx%d is not complete (0x%x, 0x%x): drawn at %dx%d",
                     w, h, unsigned(status), unsigned(resolve), width, height);
        m_menuBroken = true;
        return false;
    }
    // Cleared as it is made: the frame's clear came before it was there.
    glDisable(GL_SCISSOR_TEST);
    glDepthMask(GL_TRUE);
    glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
    glClearDepth(1.0);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    m_menuW = w;
    m_menuH = h;
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] the menus drawn at %dx%d, %d samples", w, h, int(samples));
    return true;
}

/* A menu's flat pieces, two triangles each or a fan of more where one is cut
 * off by the screen's edge: the piece of its picture each shows, into its
 * corners' carPos (nothing flat has a place on a car), for u_flat. */
void ThrashRenderer::markFlat(x86::reg32 first, x86::reg32 end)
{
    auto same = [](const ThrashVertex& a, const ThrashVertex& b) {
        return a.x == b.x && a.y == b.y && a.u == b.u && a.v == b.v;
    };
    for (x86::reg32 from = first; from + 3 <= end;)
    {
        x86::reg32 to = from + 3;
        for (; to + 3 <= end; to += 3)
        {
            // The next triangle is of the same piece while it shares two corners with the one before.
            int shared = 0;
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j)
                    shared += same(m_vertices[to + i], m_vertices[to - 3 + j]);
            if (shared < 2)
                break;
        }
        float box[4] = { 1e9f, 1e9f, -1e9f, -1e9f };
        for (x86::reg32 i = from; i < to; ++i)
        {
            const ThrashVertex& v = m_vertices[i];
            const float w = v.oow > 0.0f ? 1.0f / (v.oow * 256.0f) : 0.0f;
            box[0] = SDL_min(box[0], v.u * w);
            box[1] = SDL_min(box[1], v.v * w);
            box[2] = SDL_max(box[2], v.u * w);
            box[3] = SDL_max(box[3], v.v * w);
        }
        std::int16_t packed[4];
        for (int i = 0; i < 4; ++i)
            packed[i] = std::int16_t(std::lround(std::clamp(box[i], 0.0f, 1.0f) * 32767.0f));
        for (x86::reg32 i = from; i < to; ++i)
            std::memcpy(m_vertices[i].carPos, packed, sizeof packed);
        from = to;
    }
}

/* A frame whose world went into the scaled target and never reached its
 * whole-picture pass (which scales it up): blitted up to the frame as it is,
 * so it is never left out. */
void ThrashRenderer::sceneUp(int width, int height)
{
    glBindFramebuffer(GL_READ_FRAMEBUFFER, m_sceneFramebuffer);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, m_framebuffer);
    glFramebufferTexture2D(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
    glDisable(GL_SCISSOR_TEST);
    glBlitFramebuffer(0, 0, m_sceneW, m_sceneH, 0, 0, width, height, GL_COLOR_BUFFER_BIT, GL_LINEAR);
    glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
}

void ThrashRenderer::postProcess(const ThrashDraw& draw)
{
    m_postDone = true;
    gputimer::mark("world");
    const bool timed = perfTraced() && s_gpu.frameStart != 0;
    if (timed)
        s_gpu.world += gpuLap();
    if (!m_compositeProgram)
        return;
    /* Its size is the world's: the scaled target's (NFS_RENDER_SCALE) or the
     * frame's; what it is given in the frame's pixels -- the projection's
     * scale and centre (sun 4 to 7), the bolt's line -- is put in the world's,
     * and only the composite at the end is drawn at the frame's size: the
     * world scaled up to it. */
    const int frameW = int(draw.width), frameH = int(draw.height);
    const int width = m_sceneScaled ? m_sceneW : frameW, height = m_sceneScaled ? m_sceneH : frameH;
    const float sx = float(width) / float(SDL_max(frameW, 1)), sy = float(height) / float(SDL_max(frameH, 1));
    float sun[12];
    std::copy(draw.sun, draw.sun + 12, sun);
    sun[4] *= sx;
    sun[5] *= sy;
    sun[6] *= sx;
    sun[7] *= sy;
    const float bolt[4] = { draw.lightning[3] * sx, draw.lightning[4] * sy, draw.lightning[5] * sx,
                            draw.lightning[6] * sy };
    const int halfW = SDL_max(width / 2, 1), halfH = SDL_max(height / 2, 1);
    if (!m_postCopy || m_postW != width || m_postH != height)
    {
        if (m_postCopy)
            glDeleteTextures(1, &m_postCopy);
        if (m_bright)
            glDeleteTextures(1, &m_bright);
        glGenTextures(1, &m_postCopy);
        glBindTexture(GL_TEXTURE_2D, m_postCopy);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, width, height);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        if (m_postDepth)
            glDeleteTextures(1, &m_postDepth);
        glGenTextures(1, &m_postDepth);
        glBindTexture(GL_TEXTURE_2D, m_postDepth);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_DEPTH_COMPONENT16, width, height);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glBindFramebuffer(GL_FRAMEBUFFER, m_depthFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, m_postDepth, 0);
        glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
        glGenTextures(1, &m_bright);
        glBindTexture(GL_TEXTURE_2D, m_bright);
        glTexStorage2D(GL_TEXTURE_2D, levelsFor(halfW, halfH), GL_RGBA8, halfW, halfH);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        if (m_shadowMask)
            glDeleteTextures(1, &m_shadowMask);
        glGenTextures(1, &m_shadowMask);
        glBindTexture(GL_TEXTURE_2D, m_shadowMask);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, halfW, halfH);   // r the ground's shadows, g the cars' sheen, b the AO
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        if (m_aoBlurred)
            glDeleteTextures(1, &m_aoBlurred);
        glGenTextures(1, &m_aoBlurred);   // NFS_SSAO: the AO blurred (g_aoBlurShader)
        glBindTexture(GL_TEXTURE_2D, m_aoBlurred);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, halfW, halfH);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        if (m_lensMap)
            glDeleteTextures(1, &m_lensMap);
        glGenTextures(1, &m_lensMap);     // half-res lens rain refraction map (g_lensRainShader)
        glBindTexture(GL_TEXTURE_2D, m_lensMap);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, halfW, halfH);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        if (m_lightPost)
            glDeleteTextures(1, &m_lightPost);
        glGenTextures(1, &m_lightPost);   // half-res lamp halo/flare/trails (g_lightPostShader)
        glBindTexture(GL_TEXTURE_2D, m_lightPost);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, halfW, halfH);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        m_postW = width;
        m_postH = height;
        allocateLightLayer(width, height);
    }
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_BLEND);
    glDisable(GL_CULL_FACE);
    glDepthMask(GL_FALSE);
    glBindSampler(0, 0);
    glBindSampler(1, 0);
    glActiveTexture(GL_TEXTURE0);
    const bool particles = m_particlesOn && draw.particles && !draw.particles->empty();
    /* On a wet road with the world scaled, the picture is read from the
     * world's own target and not copied: nothing below draws into that target
     * once the particles are in it.  The particles cannot read what they are
     * drawn into; they read the reflection, this frame's world copied a moment
     * ago (takeReflection).  On a dry road there is none, and they need the
     * copy (NFS_POST_DIRECT). */
    const bool direct = m_postDirect && m_sceneScaled && m_reflectionTaken && m_reflectionW == width
                        && m_reflectionH == height;
    const unsigned int picture = direct ? m_sceneColor : m_postCopy;
    if (direct)
        glBindTexture(GL_TEXTURE_2D, picture);
    else if (!particles)
    {
        glBindTexture(GL_TEXTURE_2D, m_postCopy);
        glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, width, height);
    }
    const bool shadows = sun[0] > 0.0f;
    /* The motion blur (motionBlur): the speed's share from 80 km/h to 250,
     * smoothstepped and held from there -- how much (twice NFS_MOTION_BLUR at
     * the whole: four times what it first was, 2026-11-19) and how far the
     * blurred triangles have grown (NFS_BLUR_MODE=triangles).  At night too. */
    const float ramp = SDL_max(0.0f, SDL_min(1.0f, (draw.speed - 80.0f / 3.6f) / (170.0f / 3.6f)));
    /* NFS_BLUR_BENCH: the blur whole whatever the speed, its streaks straight
     * out from the middle (the camera's motion left out) -- for
     * tools/bench_fps.sh, whose own car stands on the grid and would see none. */
    const float blurShare = m_blurBench ? 1.0f : ramp * ramp * (3.0f - 2.0f * ramp);
    const float blur = 2.0f * m_motionBlur * blurShare * (1.0f + draw.nitro);
    float snowAmount = 0.0f;
    if (particles && m_snowAtlas)
    {
        std::size_t snowflakes = 0;
        for (const EffectParticle& particle : *draw.particles)
            snowflakes += particle.type == EffectParticle::Flake;
        snowAmount = SDL_min(1.0f, float(snowflakes) / 24.0f);
    }
    /* Eased: how many flakes are alive changes every frame, and the speed
     * wavers, and a flake whose cell sat at the edge of that share blinked on
     * and off with it. */
    {
        const Uint64 now = SDL_GetTicksNS();
        const float since = m_snowEasedNs ? float(double(now - m_snowEasedNs) * 1e-9) : 1e9f;
        m_snowEasedNs = now;
        const float ease = since > 1.0f ? 1.0f : 1.0f - std::exp(-since / snow::kEaseSeconds);
        const float speedShare = SDL_clamp(draw.speed / snow::kMostSpeed, 0.0f, 1.0f);
        m_snowAmount += (snowAmount - m_snowAmount) * ease;
        m_snowSpeed += (speedShare - m_snowSpeed) * ease;
        snowAmount = m_snowAtlas && m_snowAmount > 0.002f ? m_snowAmount : 0.0f;
    }
    /* The sun's glare: where the sun is on the screen, and how strong it is
     * there -- faded out as it goes off the screen, none behind. */
    float glareAmount = 0.0f, glareX = 0.0f, glareY = 0.0f;
    if (sun[11] > 0.0f && sun[3] > 0.05f && sun[4] != 0.0f && sun[5] != 0.0f)
    {
        glareX = sun[1] * sun[4] / sun[3] + sun[6];
        glareY = sun[2] * sun[5] / sun[3] + sun[7];
        const float out = SDL_max(SDL_max(-glareX, glareX - float(width)), SDL_max(-glareY, glareY - float(height)));
        glareAmount = sun[11] * (1.0f - smoothStep(0.0f, 0.3f, SDL_max(out, 0.0f) / float(height)));
    }
    /* The sun's sheen on the cars (NFS_CAR_SUN, carSheen): a race's, with a sun
     * to come from (none under a roof: noteSun sends none there) -- a little
     * of it in the rain and less at night. */
    const float sunLength = std::sqrt(sun[1] * sun[1] + sun[2] * sun[2] + sun[3] * sun[3]);
    const float carSun = draw.race && m_carSun > 0.0f && sunLength > 0.5f && sun[4] != 0.0f && sun[5] != 0.0f
                             ? kCarSunScale * m_carSun * (draw.night ? kCarSunNight : 1.0f)
                                   * (draw.wetness > 0.0f ? kCarSunWet : 1.0f)
                             : 0.0f;
    /* The lightning (native_lightning.cpp): its flash, and the sky's light and
     * the bolt, which want the depth to know the sky by. */
    const bool lightning = draw.race && (draw.lightning[0] > 0.0f || draw.lightning[1] > 0.0f);
    const bool needDepth = shadows || blur > 0.0f || particles || glareAmount > 0.0f || carSun > 0.0f || lightning;
    if (needDepth)
    {
        // The world's depth, for its shadows and its blur: a copy, as the buffer stays bound.
        glBindFramebuffer(GL_READ_FRAMEBUFFER, worldFramebuffer());
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, m_depthFramebuffer);
        glBlitFramebuffer(0, 0, width, height, 0, 0, width, height, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
        glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
    }
    if (particles)
    {
        // How much sky is overhead, for the rain and snow; then the particles
        // over the world, then the picture taken again with them in it.
        meterSkyOpen(draw.wetness > 0.0f);
        if (timed)
            s_gpu.post += gpuLap();
        drawParticles(draw, { *draw.particles, direct ? m_reflection : m_postCopy, m_postDepth, draw.depthRange,
                              worldFramebuffer(), m_soft, nullptr, true }, width, height);
        if (timed)
            s_gpu.particles += gpuLap();
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, picture);
        if (!direct)
            glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, width, height);
    }
    gputimer::mark("particles");
    glBindVertexArray(m_postArray);
    /* The lamps (NFS_LIGHT_GLOW, NFS_LIGHT_TRAILS): the layer they were drawn
     * to again this frame (drawPending) given its smaller levels, for the
     * halo and the trails -- these as long as NFS_LIGHT_TRAILS, coming in from
     * 10 m/s and whole from 35. */
    const bool lights = m_lightLayer && (m_lightGlow > 0.0f || m_lightTrails > 0.0f);
    const float trails = lights ? 0.15f * m_lightTrails * smoothStep(10.0f, 35.0f, draw.speed) : 0.0f;
    if (lights)
    {
        glActiveTexture(GL_TEXTURE4);
        glBindTexture(GL_TEXTURE_2D, m_lightLayer);
        glGenerateMipmap(GL_TEXTURE_2D);
        glActiveTexture(GL_TEXTURE0);
    }
    gputimer::mark("lamp layer");
    const bool exposed = m_exposure > 0.0f && !without(kPerfExposure) && meterExposure();
    gputimer::mark("exposure");
    if (m_bloom > 0.0f && !without(kPerfBloom))
    {
        glBindFramebuffer(GL_FRAMEBUFFER, m_postFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_bright, 0);
        glViewport(0, 0, halfW, halfH);
        glUseProgram(m_brightProgram);
        glUniform1i(m_brightSource, 0);
        glUniform1i(glGetUniformLocation(m_brightProgram, "u_sky"), 3);
        glUniform1i(glGetUniformLocation(m_brightProgram, "u_hasSky"), m_skyTaken && m_skyW == width && m_skyH == height ? 1 : 0);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, m_bright);
        glGenerateMipmap(GL_TEXTURE_2D);
        glActiveTexture(GL_TEXTURE0);
    }
    gputimer::mark("glow");
    /* The object shadows' rays at half size (g_shadowMaskShader), from the
     * picture as the composite reads it (unit 0, after the particles) and the
     * world's depth. */
    const bool shadowsHalf = shadows && !without(kPerfShadows) && m_shadowHalf && m_shadowProgram && m_shadowMask;
    const bool sheenOn = carSun > 0.0f && m_shadowProgram && m_shadowMask;
    const bool aoOn = m_ao > 0.0f && !without(kPerfAo) && m_shadowProgram && m_shadowMask && m_aoBlurProgram
                      && m_aoBlurred;   // NFS_SSAO
    if (shadowsHalf || sheenOn || aoOn)
    {
        glBindFramebuffer(GL_FRAMEBUFFER, m_postFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_shadowMask, 0);
        glViewport(0, 0, halfW, halfH);
        glUseProgram(m_shadowProgram);
        glUniform1i(glGetUniformLocation(m_shadowProgram, "u_source"), 0);
        glUniform1i(glGetUniformLocation(m_shadowProgram, "u_depth"), 2);
        glUniform3f(glGetUniformLocation(m_shadowProgram, "u_sun"), sun[1], sun[2], sun[3]);
        glUniform2f(glGetUniformLocation(m_shadowProgram, "u_scale"), sun[4], sun[5]);
        glUniform2f(glGetUniformLocation(m_shadowProgram, "u_centre"), sun[6], sun[7]);
        glUniform3f(glGetUniformLocation(m_shadowProgram, "u_up"), sun[8], sun[9], sun[10]);
        glUniform2f(glGetUniformLocation(m_shadowProgram, "u_size"), float(width), float(height));
        glUniform1f(glGetUniformLocation(m_shadowProgram, "u_wantShadow"), shadowsHalf ? 1.0f : 0.0f);
        glUniform1f(glGetUniformLocation(m_shadowProgram, "u_wantSheen"), sheenOn ? 1.0f : 0.0f);
        glUniform1f(glGetUniformLocation(m_shadowProgram, "u_wantAo"), aoOn ? 1.0f : 0.0f);
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, m_postDepth);
        glActiveTexture(GL_TEXTURE0);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    }
    if (aoOn && m_aoBlurProgram && m_aoBlurred)
    {
        // The ambient occlusion blurred (g_aoBlurShader), from the mask's b.
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_aoBlurred, 0);
        glUseProgram(m_aoBlurProgram);
        glUniform1i(glGetUniformLocation(m_aoBlurProgram, "u_mask"), kAoUnit);
        glUniform1i(glGetUniformLocation(m_aoBlurProgram, "u_depth"), 2);
        glUniform2f(glGetUniformLocation(m_aoBlurProgram, "u_size"), float(width), float(height));
        glActiveTexture(GL_TEXTURE0 + kAoUnit);
        glBindTexture(GL_TEXTURE_2D, m_shadowMask);
        glActiveTexture(GL_TEXTURE0);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    }
    gputimer::mark("shadow rays");
    const bool smaaOn = m_smaa && !without(kPerfAa);
    if (smaaOn)
        runSmaa(picture, width, height);
    gputimer::mark("SMAA");
    /* The composite: at the frame's size, the world (scaled or not) drawn over
     * the whole of it -- or, with the world scaled (NFS_RENDER_SCALE) and
     * NFS_POST_SMALL on, at the world's own size into m_postSmall and blitted up
     * to the frame after.  Everything it reads is at the world's size, so
     * working it out once a screen pixel only spread the same values over more
     * pixels; on an Intel UHD it was the frame's dearest part, 40 to 50 ms at
     * 1080p (2026-12-11, NFS_PERF_TRACE=2).  The sharpening at the present
     * (NFS_SHARPEN) is still at the frame's size, after the blit. */
    const bool fsr = m_fsrOn && m_easuProgram != 0;   // NFS_FSR: up by FSR's upscaling, from the world's size
    const bool postSmall = (m_postSmallOn || fsr) && m_sceneScaled && (width != frameW || height != frameH);
    if (postSmall && (!m_postSmall || m_postSmallW != width || m_postSmallH != height))
    {
        if (m_postSmall)
            glDeleteTextures(1, &m_postSmall);
        if (!m_postSmallFramebuffer)
            glGenFramebuffers(1, &m_postSmallFramebuffer);
        glGenTextures(1, &m_postSmall);
        glBindTexture(GL_TEXTURE_2D, m_postSmall);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, width, height);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glBindFramebuffer(GL_FRAMEBUFFER, m_postSmallFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_postSmall, 0);
        m_postSmallW = width;
        m_postSmallH = height;
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, picture);
    }
    auto compositeTarget = [&]() {
        if (postSmall)
        {
            glBindFramebuffer(GL_FRAMEBUFFER, m_postSmallFramebuffer);
            glViewport(0, 0, width, height);
            return;
        }
        glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
        glViewport(0, 0, frameW, frameH);
    };
    compositeTarget();
    glUseProgram(m_compositeProgram);
    glUniform1i(glGetUniformLocation(m_compositeProgram, "u_smaa"), smaaOn ? 1 : 0);
    glUniform1i(glGetUniformLocation(m_compositeProgram, "u_smaaResult"), smaa::kResultUnit);
    glUniform1i(glGetUniformLocation(m_compositeProgram, "u_shadowHalf"), shadowsHalf ? 1 : 0);
    glUniform1f(glGetUniformLocation(m_compositeProgram, "u_carSun"), sheenOn ? carSun : 0.0f);
    glUniform1f(glGetUniformLocation(m_compositeProgram, "u_ao"), aoOn ? m_ao : 0.0f);
    if (aoOn)
    {
        glUniform1i(glGetUniformLocation(m_compositeProgram, "u_aoBlurred"), kAoUnit);
        glActiveTexture(GL_TEXTURE0 + kAoUnit);
        glBindTexture(GL_TEXTURE_2D, m_aoBlurred);
        glActiveTexture(GL_TEXTURE0);
    }
    if (shadowsHalf || sheenOn || aoOn)
    {
        glUniform1i(glGetUniformLocation(m_compositeProgram, "u_shadowMask"), 10);
        glActiveTexture(GL_TEXTURE10);
        glBindTexture(GL_TEXTURE_2D, m_shadowMask);
        glActiveTexture(GL_TEXTURE0);
    }
    glUniform1i(m_compositeSource, 0);
    glUniform1i(m_compositeBright, 1);
    glUniform2f(m_compositePixel, 1.0f / float(width), 1.0f / float(height));
    glUniform1f(m_compositeBloom, without(kPerfBloom) ? 0.0f : m_bloom);
    glUniform3f(m_compositeGrade, draw.grade[3], draw.grade[4], m_gradeOn ? 1.0f : 0.0f);
    glUniform3f(m_compositeTint, draw.grade[0], draw.grade[1], draw.grade[2]);
    glUniform1i(m_compositeAa, m_antialias && !without(kPerfAa) ? 1 : 0);
    glUniform1f(m_compositeShadow, shadows && !without(kPerfShadows) ? sun[0] : 0.0f);
    glUniform1f(m_compositeBlur, without(kPerfBlur) ? 0.0f : blur);
    glUniform1f(m_compositeBlurRadius, 1.0f - blurShare);
    glUniform1f(m_compositeBlurDepth, blurByDepth() ? 1.0f : 0.0f);
    glUniform1f(m_compositeFlare, lightFlareSetting());
    glUniform2f(m_compositeSize, float(width), float(height));   // the blur's
    glUniform1f(m_compositeBlurDebug, m_blurDebug ? 1.0f : 0.0f);
    const float activeNightLift = draw.night ? m_nightLift * draw.nightLiftScale : 0.0f;
    glUniform1f(m_compositeNightLift, activeNightLift);
    glUniform1f(m_compositeFringe, m_blurFringe);
    for (int row = 0; row < 3; ++row)   // R row by row
        glUniform3f(m_compositeCamR[row], draw.camera[row * 3], draw.camera[row * 3 + 1], draw.camera[row * 3 + 2]);
    glUniform3f(m_compositeCamT, draw.camera[9], draw.camera[10], draw.camera[11]);
    glUniform1f(m_compositeCamOn, !m_blurBench && draw.camera[12] > 0.5f && sun[4] != 0.0f && sun[5] != 0.0f ? 1.0f : 0.0f);
    if (m_blurTrace)
    {
        static Uint64 s_lastNs = 0;
        const Uint64 now = SDL_GetTicksNS();
        if (now - s_lastNs > 1000000000)
        {
            s_lastNs = now;
            SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                        "[BLUR] %.0f km/h: strength %.2f (nitro %.2f), the triangles' tips at %.2f of the half width",
                        double(draw.speed * 3.6f), double(blur), double(draw.nitro), double(1.0f - blurShare));
        }
    }
    if (needDepth)
    {
        glUniform1i(m_compositeDepth, 2);
        glUniform3f(m_compositeSun, sun[1], sun[2], sun[3]);
        glUniform2f(m_compositeScale, sun[4], sun[5]);
        glUniform2f(m_compositeCentre, sun[6], sun[7]);
        glUniform3f(m_compositeUp, sun[8], sun[9], sun[10]);
        glUniform2f(m_compositeSize, float(width), float(height));
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, m_postDepth);
        glActiveTexture(GL_TEXTURE0);
    }
    if (m_bloom > 0.0f)
    {
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, m_bright);
        glActiveTexture(GL_TEXTURE0);
    }
    glUniform1f(m_compositeHalo, lights && !without(kPerfHalo) ? m_lightGlow * 0.8f : 0.0f);
    glUniform1f(m_compositeTrailOn, without(kPerfTrails) ? 0.0f : trails);
    glUniform1f(m_compositeGlare, glareAmount);
    glUniform2f(m_compositeGlareAt, glareX, glareY);
    if (m_compositeGlareTint >= 0)
        glUniform3f(m_compositeGlareTint, draw.glareTint[0], draw.glareTint[1], draw.glareTint[2]);
    const bool lensRain = m_lensRain > 0.0f && particles && m_skyOpen[0] && !without(kPerfLens);
    const bool snowOnLens = snowAmount > 0.0f && m_skyOpen[0];
    if (lensRain || snowOnLens)
    {
        glUniform1i(glGetUniformLocation(m_compositeProgram, "u_skyOpen"), 6);
        glActiveTexture(GL_TEXTURE6);
        glBindTexture(GL_TEXTURE_2D, m_skyOpen[m_skyIndex]);
        glActiveTexture(GL_TEXTURE0);
    }
    float lensSeconds = 0.0f, lensSpeedShare = 0.0f;
    float lensAgo[lens::kHistory];
    if (lensRain)
    {
        const double seconds = double(SDL_GetTicksNS() % (1000ull * SDL_NS_PER_SECOND)) * 1e-9;
        lensSeconds = float(seconds);
        lensSpeedShare = smoothStep(8.0f, 30.0f, draw.speed);
        // The turns' push on the drops (lens::kTurn), recorded for the drops to read what they took since they landed.
        const Uint64 now = SDL_GetTicksNS();
        const float dt = m_lensLastNs ? SDL_min(float(double(now - m_lensLastNs) * 1e-9), 0.25f) : 0.0f;
        m_lensLastNs = now;
        if (dt > 0.0f)
            m_lensFrameSeconds += (dt - m_lensFrameSeconds) * lens::kFrameEase;
        const bool camera = draw.camera[12] > 0.5f && sun[4] != 0.0f && height > 0;
        const float flow = camera ? -draw.camera[6] * sun[4] / float(height) / SDL_max(m_lensFrameSeconds, 1.0f / 240.0f)
                                  : 0.0f;
        m_lensDrift += lens::kTurnCells * m_lensTurn * SDL_clamp(flow, -4.0f, 4.0f) * lensSpeedShare * dt;
        const Uint64 step = Uint64(double(SDL_NS_PER_SECOND) / lens::kHistoryRate);
        if (!m_lensHistoryNs || now - m_lensHistoryNs > step * lens::kHistory)
        {
            for (float& x : m_lensHistory)
                x = m_lensDrift;
            m_lensHistoryNs = now;
        }
        while (now - m_lensHistoryNs >= step)
        {
            m_lensHistoryHead = (m_lensHistoryHead + 1) % lens::kHistory;
            m_lensHistory[m_lensHistoryHead] = m_lensDrift;
            m_lensHistoryNs += step;
        }
        for (int i = 0; i < lens::kHistory; ++i)
            lensAgo[i] = m_lensHistory[(m_lensHistoryHead - i + lens::kHistory) % lens::kHistory] - m_lensDrift;
        glUniform2f(m_compositeSize, float(width), float(height));
    }
    if (snowOnLens)
    {
        glUniform1i(m_compositeSnowSprites, 7);
        glActiveTexture(GL_TEXTURE7);
        glBindTexture(GL_TEXTURE_2D, m_snowAtlas);
        glActiveTexture(GL_TEXTURE0);
        const double seconds = std::fmod(double(SDL_GetTicksNS()) * 1e-9, snow::kClockWrap);
        /* As much again as the weather has, up to kMost times it by the speed
         * below kMostSpeed, and no more after. */
        glUniform4f(m_compositeSnow, snowAmount, float(seconds), 1.0f + (snow::kMost - 1.0f) * m_snowSpeed, 0.0f);
        glUniform2f(m_compositeSize, float(width), float(height));
    }
    else
        glUniform4f(m_compositeSnow, 0.0f, 0.0f, 0.0f, 0.0f);
    if (exposed)
    {
        glUniform1i(m_compositeAdapt, 5);
        glActiveTexture(GL_TEXTURE5);
        glBindTexture(GL_TEXTURE_2D, m_adapt[m_adaptIndex]);
        glActiveTexture(GL_TEXTURE0);
        glUniform4f(m_compositeExposure, m_exposure, exposure::kDeadZone, exposure::kMostUp, exposure::kMostDown);
    }
    else
        glUniform4f(m_compositeExposure, 0.0f, 0.0f, 0.0f, 0.0f);
    if (glareAmount > 0.0f)
        glUniform2f(m_compositeSize, float(width), float(height));
    glUniform3f(glGetUniformLocation(m_compositeProgram, "u_lightning"), lightning ? draw.lightning[0] : 0.0f,
                lightning ? draw.lightning[1] : 0.0f, draw.lightning[2]);
    /* The EMP's flash (native_emp.cpp); u_size, which its scan lines want, is
     * otherwise set only with the sun's glare. */
    const float empFlash = draw.race ? draw.emp[0] : 0.0f;
    glUniform2f(glGetUniformLocation(m_compositeProgram, "u_emp"), empFlash, draw.emp[1]);
    if (empFlash > 0.0f)
        glUniform2f(m_compositeSize, float(width), float(height));
    if (lightning)
        glUniform4f(glGetUniformLocation(m_compositeProgram, "u_boltLine"), bolt[0], bolt[1],
                    bolt[2], bolt[3]);
    if (lights)
    {
        glUniform1i(m_compositeLight, 4);
        glActiveTexture(GL_TEXTURE4);
        glBindTexture(GL_TEXTURE_2D, m_lightLayer);
        glActiveTexture(GL_TEXTURE0);
        // The middle of the view the trails run from: the projection's, or the picture's.
        const bool centred = sun[6] != 0.0f || sun[7] != 0.0f;
        glUniform2f(m_compositeCentre, centred ? sun[6] : 0.5f * float(width),
                    centred ? sun[7] : 0.5f * float(height));
        glUniform2f(m_compositeSize, float(width), float(height));
    }
    /* The motion blur at half the world's size (NFS_BLUR_HALF, on; 0 for the
     * whole size): its eight reads a pixel were the composite's dearest part,
     * at the frame's size even with NFS_RENDER_SCALE, and on an Intel UHD the
     * blur alone cost about a third of the frame (2026-12-11).  What it smears
     * is soft anyway; the composite reads it back, scaled up, and leaves the
     * cars' own pixels sharp at full size. */
    const bool blurHalf = m_blurHalfOn && blur > 0.0f && !without(kPerfBlur) && !m_blurDebug;
    glUniform1f(glGetUniformLocation(m_compositeProgram, "u_blurHalf"), blurHalf ? 1.0f : 0.0f);
    if (blurHalf)
    {
        if (!m_blurHalf || m_blurHalfW != halfW || m_blurHalfH != halfH)
        {
            if (m_blurHalf)
                glDeleteTextures(1, &m_blurHalf);
            glGenTextures(1, &m_blurHalf);
            glBindTexture(GL_TEXTURE_2D, m_blurHalf);
            glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, halfW, halfH);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
            m_blurHalfW = halfW;
            m_blurHalfH = halfH;
        }
        glBindFramebuffer(GL_FRAMEBUFFER, m_postFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_blurHalf, 0);
        glViewport(0, 0, halfW, halfH);
        glUniform1i(glGetUniformLocation(m_compositeProgram, "u_blurPass"), 1);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glUniform1i(glGetUniformLocation(m_compositeProgram, "u_blurPass"), 0);
        compositeTarget();
        glUniform1i(glGetUniformLocation(m_compositeProgram, "u_blurred"), kBlurHalfUnit);
        glActiveTexture(GL_TEXTURE0 + kBlurHalfUnit);
        glBindTexture(GL_TEXTURE_2D, m_blurHalf);
        glActiveTexture(GL_TEXTURE0);
    }
    gputimer::mark("blur");
    const bool lensPassOn = lensRain && m_lensProgram && m_lensMap;
    const float haloVal = lights && !without(kPerfHalo) ? m_lightGlow * 0.8f : 0.0f;
    const float trailVal = without(kPerfTrails) ? 0.0f : trails;
    const float bloomVal = !without(kPerfBloom) ? m_bloom : 0.0f;
    const bool lightPostOn = (haloVal > 0.0f || trailVal > 0.0f || bloomVal > 0.0f) && m_lightPostProgram && m_lightPost;
    if (lensPassOn)
    {
        glBindFramebuffer(GL_FRAMEBUFFER, m_postFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_lensMap, 0);
        glViewport(0, 0, halfW, halfH);
        glUseProgram(m_lensProgram);
        glUniform1i(glGetUniformLocation(m_lensProgram, "u_skyOpen"), 6);
        glUniform2f(glGetUniformLocation(m_lensProgram, "u_size"), float(width), float(height));
        glUniform4f(glGetUniformLocation(m_lensProgram, "u_lens"), m_lensRain, lensSeconds, lensSpeedShare, m_lensSlide);
        glUniform1fv(glGetUniformLocation(m_lensProgram, "u_lensDrift"), lens::kHistory, lensAgo);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    }
    if (lightPostOn)
    {
        const bool centred = sun[6] != 0.0f || sun[7] != 0.0f;
        glBindFramebuffer(GL_FRAMEBUFFER, m_postFramebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_lightPost, 0);
        glViewport(0, 0, halfW, halfH);
        glUseProgram(m_lightPostProgram);
        glUniform1i(glGetUniformLocation(m_lightPostProgram, "u_light"), 4);
        glUniform1i(glGetUniformLocation(m_lightPostProgram, "u_source"), 0);
        glUniform1i(glGetUniformLocation(m_lightPostProgram, "u_bright"), 1);
        glUniform2f(glGetUniformLocation(m_lightPostProgram, "u_size"), float(width), float(height));
        glUniform2f(glGetUniformLocation(m_lightPostProgram, "u_centre"), centred ? sun[6] : 0.5f * float(width),
                    centred ? sun[7] : 0.5f * float(height));
        glUniform1f(glGetUniformLocation(m_lightPostProgram, "u_halo"), haloVal);
        glUniform1f(glGetUniformLocation(m_lightPostProgram, "u_flare"), lightFlareSetting());
        glUniform1f(glGetUniformLocation(m_lightPostProgram, "u_trailOn"), trailVal);
        glUniform1f(glGetUniformLocation(m_lightPostProgram, "u_bloom"), bloomVal);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    }
    gputimer::mark("lamps' halos");
    if (lensPassOn || lightPostOn)
    {
        compositeTarget();
        glUseProgram(m_compositeProgram);
    }
    glUniform1f(m_compositeLensOn, lensPassOn ? 1.0f : 0.0f);
    if (lensPassOn)
    {
        glUniform1i(m_compositeLensMap, kLensMapUnit);
        glActiveTexture(GL_TEXTURE0 + kLensMapUnit);
        glBindTexture(GL_TEXTURE_2D, m_lensMap);
        glActiveTexture(GL_TEXTURE0);
    }
    glUniform1f(m_compositeLightPostOn, lightPostOn ? 1.0f : 0.0f);
    if (lightPostOn)
    {
        glUniform1i(m_compositeLightPost, kLightPostUnit);
        glActiveTexture(GL_TEXTURE0 + kLightPostUnit);
        glBindTexture(GL_TEXTURE_2D, m_lightPost);
        glActiveTexture(GL_TEXTURE0);
    }
    glDrawArrays(GL_TRIANGLES, 0, 3);
    gputimer::mark("composite");
    if (postSmall && fsr)
    {
        // Up to the frame by FSR's upscaling (NFS_FSR, g_easuShader).
        glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
        glViewport(0, 0, frameW, frameH);
        glUseProgram(m_easuProgram);
        glUniform1i(m_easuSource, 0);
        glUniform2f(m_easuInSize, float(width), float(height));
        glUniform2f(m_easuOutSize, float(frameW), float(frameH));
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, m_postSmall);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glUseProgram(m_compositeProgram);
    }
    else if (postSmall)
    {
        // Up to the frame, filtered.
        glBindFramebuffer(GL_READ_FRAMEBUFFER, m_postSmallFramebuffer);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, m_framebuffer);
        glFramebufferTexture2D(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
        glBlitFramebuffer(0, 0, width, height, 0, 0, frameW, frameH, GL_COLOR_BUFFER_BIT, GL_LINEAR);
        glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
        glViewport(0, 0, frameW, frameH);
    }
    gputimer::mark("upscale");
    if (lights)
    {
        // The layer emptied for the next frame's lamps.
        glBindFramebuffer(GL_FRAMEBUFFER, m_lightFramebuffer);
        const unsigned int depthBuffer = m_sceneScaled ? m_sceneDepth : m_depthBuffer;
        if (m_lightDepth != depthBuffer)
        {
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depthBuffer);
            m_lightDepth = depthBuffer;
        }
        glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
        glClear(GL_COLOR_BUFFER_BIT);
        glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
    }

    if (timed && perfCycling())
    {
        s_gpu.post += gpuLap();
        s_gpu.frameStart = 0;
        /* Per effect left out: a frame's times summed while it is out, the first
         * few after a change let go (their pipeline still the last one's). */
        static int s_current = -1, s_skip = 0;
        static double s_world = 0.0, s_particles = 0.0, s_post = 0.0;
        static unsigned s_frames = 0;
        if (s_perfLeftOut != s_current)
        {
            if (s_current >= 0 && s_frames > 0)
                SDL_Log("[PERF] without %-22s the world %5.2f ms, particles %5.2f, the rest of the pass %5.2f "
                        "(%u frames, wet %d)",
                        kPerfNames[s_current], s_world / s_frames, s_particles / s_frames, s_post / s_frames, s_frames,
                        int(draw.wetness > 0.0f));
            s_current = s_perfLeftOut;
            s_skip = 3;
            s_world = s_particles = s_post = 0.0;
            s_frames = 0;
        }
        if (s_skip > 0)
            --s_skip;
        else
        {
            s_world += s_gpu.world;
            s_particles += s_gpu.particles;
            s_post += s_gpu.post;
            ++s_frames;
        }
        s_gpu.world = s_gpu.particles = s_gpu.post = 0.0;
    }
    else if (timed)
    {
        s_gpu.post += gpuLap();
        s_gpu.frameStart = 0;
        ++s_gpu.frames;
        const Uint64 now = SDL_GetTicksNS();
        if (s_gpu.frames >= 30 && now - s_gpu.said >= SDL_NS_PER_SECOND)
        {
            const double n = double(s_gpu.frames);
            SDL_Log("[PERF] GPU a frame: the world %.2f ms (wet %d), particles %.2f, the rest of the pass %.2f",
                    s_gpu.world / n, int(draw.wetness > 0.0f), s_gpu.particles / n, s_gpu.post / n);
            const Uint64 said = now;
            s_gpu = GpuCost{};
            s_gpu.said = said;
        }
    }
    if (direct)
    {
        // Not left bound: the next frame's world is drawn into it.
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, 0);
    }
    // Back to the world's state; the batch loop sets the rest as it goes.
    glUseProgram(m_program);
    glBindVertexArray(m_vertexArray);
    glEnable(GL_BLEND);
    if (m_detailTexture)
    {
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, m_detailTexture);
    }
    if (m_reflection)
    {
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, m_reflection);
    }
    glActiveTexture(GL_TEXTURE0);
}

void ThrashRenderer::drawPending(const ThrashDraw& draw)
{
    if (!m_gpuFrameBegun)
    {
        gputimer::mark("waiting");   // from the last swap: the GPU idle, and the uploads
        m_gpuFrameBegun = true;
    }
    if (perfTraced() && !m_sceneDrawn && s_gpu.frameStart == 0)
    {
        glFinish();
        s_gpu.frameStart = s_gpu.mark = SDL_GetTicksNS();
        if (perfCycling())
            s_perfLeftOut = int((s_gpu.frameStart / (2 * SDL_NS_PER_SECOND)) % kPerfCount);
    }
    /* A race only: a menu's turning car is 3D too, and the pass after it ran
     * the glow and FXAA over the menu's lettering, ghosting it. */
    const bool post = draw.race && m_compositeProgram
                      && (m_bloom > 0.0f || m_gradeOn || m_antialias || draw.sun[0] > 0.0f || draw.sun[11] > 0.0f || m_motionBlur > 0.0f
                          || m_lightGlow > 0.0f || m_lightTrails > 0.0f || (draw.night && m_nightLift * draw.nightLiftScale > 0.0f));
    /* NFS_RENDER_SCALE: until the HUD begins -- the moment of the whole-picture
     * pass, which scales it up -- a race's world is drawn into a target of its
     * own, the scale's share of the frame's size each way.  The vertices stay
     * in the frame's pixels (the projection below is the frame's), the
     * viewport takes them to the smaller target; what the shaders read in
     * pixels of where they draw -- gl_FragCoord against u_screen, the
     * headlights' and the height fog's projection, the clip rectangles -- is
     * put in the target's (sx, sy).  Only with a pass to scale it up. */
    if (!m_hudBegun && !m_postDone && post && draw.renderScale < 1.0f)
        m_sceneScaled = sceneFor(SDL_max(1, int(std::lround(float(draw.width) * draw.renderScale))),
                                 SDL_max(1, int(std::lround(float(draw.height) * draw.renderScale))));
    bool scaled = m_sceneScaled && !m_postDone;
    m_menuPicture = !draw.race && m_menuLines > 0 && !m_menuBroken && menuFor(int(draw.width), int(draw.height));
    int targetW = m_menuPicture ? m_menuW : scaled ? m_sceneW : int(draw.width);
    int targetH = m_menuPicture ? m_menuH : scaled ? m_sceneH : int(draw.height);
    float sx = float(targetW) / float(SDL_max(int(draw.width), 1)), sy = float(targetH) / float(SDL_max(int(draw.height), 1));
    auto bindTarget = [&]() {
        if (m_menuPicture)
            glBindFramebuffer(GL_FRAMEBUFFER, m_menuFramebuffer);
        else if (scaled)
            glBindFramebuffer(GL_FRAMEBUFFER, m_sceneFramebuffer);
        else
        {
            glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
        }
        glViewport(0, 0, targetW, targetH);
    };
    bindTarget();
    glBindVertexArray(m_vertexArray);
    glUseProgram(m_program);
    // glOrtho(0, w, 0, h, 0, -65536), as GlideRenderer builds it.
    const float w = float(draw.width), h = float(draw.height);
    const float matrix[16] = {
        2.0f / w, 0.0f,     0.0f,            0.0f,
        0.0f,     2.0f / h, 0.0f,            0.0f,
        0.0f,     0.0f,     2.0f / 65536.0f, 0.0f,
        -1.0f,    -1.0f,    -1.0f,           1.0f,
    };
    glUniformMatrix4fv(m_locations.transform, 1, GL_FALSE, matrix);
    glActiveTexture(GL_TEXTURE0);
    glBindBuffer(GL_ARRAY_BUFFER, m_vertexBuffer);
    if (draw.vertexCount > 0)
        glBufferData(GL_ARRAY_BUFFER, sizeof(ThrashVertex) * draw.vertexCount, draw.vertices, GL_STREAM_DRAW);
    glVertexAttribPointer(m_locations.position, 3, GL_FLOAT, GL_FALSE, sizeof(ThrashVertex),
                          (const void*)offsetof(ThrashVertex, x));
    glEnableVertexAttribArray(m_locations.position);
    glVertexAttribPointer(m_locations.color, 4, GL_UNSIGNED_BYTE, GL_TRUE, sizeof(ThrashVertex),
                          (const void*)offsetof(ThrashVertex, color));
    glEnableVertexAttribArray(m_locations.color);
    glVertexAttribPointer(m_locations.texCoord, 3, GL_FLOAT, GL_FALSE, sizeof(ThrashVertex),
                          (const void*)offsetof(ThrashVertex, u));
    glEnableVertexAttribArray(m_locations.texCoord);
    glVertexAttribPointer(m_locations.combine, 4, GL_UNSIGNED_BYTE, GL_FALSE, sizeof(ThrashVertex),
                          (const void*)offsetof(ThrashVertex, combine));
    glEnableVertexAttribArray(m_locations.combine);
    if (m_locations.carPos >= 0)
    {
        glVertexAttribPointer(m_locations.carPos, 4, GL_SHORT, GL_TRUE, sizeof(ThrashVertex),
                              (const void*)offsetof(ThrashVertex, carPos));
        glEnableVertexAttribArray(m_locations.carPos);
    }
    glUniform3f(m_locations.fogColor, draw.fogColor[0], draw.fogColor[1], draw.fogColor[2]);
    glUniform1f(m_locations.alphaRef, draw.alphaTestRef);
    glUniform3i(m_locations.chromaKeyColor, GLint(draw.chromaKeyColor >> 16 & 0xff),
                GLint(draw.chromaKeyColor >> 8 & 0xff), GLint(draw.chromaKeyColor & 0xff));

    x86::reg32 first = 0;
    int fogTable = -1;
    const Batch* previous = nullptr;
    bool scissor = false;
    int vinylSet = -1;
    int vinylSymSet = -1;
    int vinylLayerCountSet = -1;
    int vinylLayerSetBound = -1;
    unsigned int maskBound = 0;
    bool vinylAtlasBound = false;
    auto ensureVinylAtlas = [&]() -> unsigned int {
        if (!m_vinylAtlasTried)
        {
            m_vinylAtlasTried = true;
            const char* basePath = SDL_GetBasePath();
            if (basePath)
            {
                const std::string path = std::string(basePath) + "assets/vinyls/vinyl-atlas.png";
                SDL_Surface* loaded = SDL_LoadPNG(path.c_str());
                if (loaded)
                {
                    SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_RGBA32);
                    SDL_DestroySurface(loaded);
                    if (rgba)
                    {
                        std::vector<x86::reg8> pixels(std::size_t(rgba->w) * rgba->h * 4);
                        for (int y = 0; y < rgba->h; ++y)
                            std::memcpy(pixels.data() + std::size_t(y) * rgba->w * 4,
                                        static_cast<const x86::reg8*>(rgba->pixels) + std::size_t(y) * rgba->pitch,
                                        std::size_t(rgba->w) * 4);
                        glGenTextures(1, &m_vinylAtlas);
                        glBindTexture(GL_TEXTURE_2D, m_vinylAtlas);
                        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, rgba->w, rgba->h, 0, GL_RGBA, GL_UNSIGNED_BYTE,
                                     pixels.data());
                        glGenerateMipmap(GL_TEXTURE_2D);
                        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
                        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
                        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
                        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
                        glBindTexture(GL_TEXTURE_2D, 0);
                        SDL_LogInfo(SDL_LOG_CATEGORY_RENDER, "[VINYL] Loaded decal atlas %s (%dx%d)",
                                    path.c_str(), rgba->w, rgba->h);
                        SDL_DestroySurface(rgba);
                    }
                }
                else
                {
                    SDL_LogWarn(SDL_LOG_CATEGORY_RENDER, "[VINYL] Decal atlas not found at %s: %s",
                                path.c_str(), SDL_GetError());
                }
            }
        }
        return m_vinylAtlas;
    };
    auto ensureVinylDataTex = [&]() -> unsigned int {
        if (!m_vinylDataTex)
        {
            glGenTextures(1, &m_vinylDataTex);
            glBindTexture(GL_TEXTURE_2D, m_vinylDataTex);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA32F, kVinylDataTexWidth, 5, 0, GL_RGBA, GL_FLOAT, nullptr);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
            glBindTexture(GL_TEXTURE_2D, 0);
        }
        return m_vinylDataTex;
    };
    glActiveTexture(GL_TEXTURE5);
    glBindTexture(GL_TEXTURE_2D, m_dummyPaintMask);
    glBindSampler(5, 0);
    glActiveTexture(GL_TEXTURE6);
    glBindTexture(GL_TEXTURE_2D, m_dummyPaintMask);
    glBindSampler(6, 0);
    glActiveTexture(GL_TEXTURE7);
    glBindTexture(GL_TEXTURE_2D, m_dummyPaintMask);
    glBindSampler(7, 0);
    glActiveTexture(GL_TEXTURE0);
    if (m_detailTexture)
    {
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, m_detailTexture);
        glActiveTexture(GL_TEXTURE0);
    }
    glUniform2f(m_locations.screen, float(targetW), float(targetH));
    // The haze's sky: this frame's once taken (takeSky), until then none.
    /* The player's headlights, this frame's (setHeadlights): as strong as
     * NFS_HEADLIGHT_OBJECTS, and only where it is dark -- by the fog's colour,
     * the light of the hour -- so a rainy afternoon's dipped lamps add next to
     * nothing. */
    float headlight = 0.0f;
    if (!m_hudBegun && draw.head[0] > 0.0f && m_headStrength > 0.0f && draw.head[7] != 0.0f && draw.head[8] != 0.0f)
    {
        const float sky = 0.299f * draw.fogColor[0] + 0.587f * draw.fogColor[1] + 0.114f * draw.fogColor[2];
        const float dark = 1.0f - SDL_min(1.0f, sky / 0.45f);
        headlight = m_headStrength * dark * dark;
        glUniform3f(m_locations.headOrigin, draw.head[1], draw.head[2], draw.head[3]);
        glUniform3f(m_locations.headDir, draw.head[4], draw.head[5], draw.head[6]);
        glUniform3f(m_locations.headUp, draw.head[11], draw.head[12], draw.head[13]);
        glUniform2f(m_locations.projection, draw.head[7] * sx, draw.head[8] * sy);
        glUniform2f(m_locations.projCentre, draw.head[9] * sx, draw.head[10] * sy);
    }
    // The cars' paint as last chosen (setPaint).
    if (const int paint = m_paintWanted.load(); paint != m_paint)
    {
        m_paint = paint;
        glUniform1i(m_locations.paint, m_paint);
    }
    /* The height fog (u_heightFog): the main view's world, with its up known
     * and its projection, never the mirror's (drawn once the HUD is begun,
     * with a camera of its own). */
    if (!m_hudBegun && draw.race && m_heightFog > 0.0f && draw.level[3] > 0.5f && draw.sun[4] != 0.0f
        && draw.sun[5] != 0.0f && !without(kPerfHaze))
    {
        glUniform3f(m_locations.level, draw.level[0], draw.level[1], draw.level[2]);
        glUniform2f(m_locations.heightFog, m_heightFog, m_heightFogScale);
        glUniform2f(m_locations.projection, draw.sun[4] * sx, draw.sun[5] * sy);
        glUniform2f(m_locations.projCentre, draw.sun[6] * sx, draw.sun[7] * sy);
    }
    else
        glUniform2f(m_locations.heightFog, 0.0f, 1.0f);
    /* The windows' glass (u_glass) needs the projection too: the main view's
     * world only, as the height fog's (set above when that is on). */
    m_glassProjected = !m_hudBegun && draw.sun[4] != 0.0f && draw.sun[5] != 0.0f
                       && (m_glassStrength > 0.0f || m_waterStrength > 0.0f);
    if (m_glassProjected && !(draw.race && m_heightFog > 0.0f && draw.level[3] > 0.5f && !without(kPerfHaze)))
    {
        glUniform2f(m_locations.projection, draw.sun[4] * sx, draw.sun[5] * sy);
        glUniform2f(m_locations.projCentre, draw.sun[6] * sx, draw.sun[7] * sy);
    }
    // A valley's mist (u_mists): the main view's, which the eye and the axes are.
    const int mists = m_glassProjected && draw.race && !m_hudBegun && !without(kPerfHaze) ? draw.mistCount : 0;
    glUniform1i(m_locations.mistCount, mists);
    if (mists > 0)
    {
        glUniform4fv(m_locations.mists, mists * 2, &draw.mists[0][0]);
        float turns[kMists][4] = {};
        for (int i = 0; i < mists; ++i)
        {
            turns[i][0] = std::cos(draw.mists[i][4]);
            turns[i][1] = std::sin(draw.mists[i][4]);
        }
        glUniform4fv(m_locations.mistTurns, mists, &turns[0][0]);
        glUniform3f(m_locations.waterEye, draw.waterView[0], draw.waterView[1], draw.waterView[2]);
        for (int k = 0; k < 3; ++k)
            glUniform3f(m_locations.waterAxes[k], draw.waterView[3 + 3 * k], draw.waterView[4 + 3 * k], draw.waterView[5 + 3 * k]);
    }
    /* Open water (u_water) needs the way up as well, the time, the sun and the last frame. */
    m_waterProjected = m_glassProjected && draw.race && draw.level[3] > 0.5f && m_waterStrength > 0.0f && m_detailTexture;
    if (m_waterProjected)
    {
        glUniform3f(m_locations.level, draw.level[0], draw.level[1], draw.level[2]);
        glUniform1f(m_locations.waterTime,
                    float(double(SDL_GetTicksNS() % (water::kClockWrap * SDL_NS_PER_SECOND)) * 1e-9));
        const float* const view = draw.waterView;
        glUniform3f(m_locations.waterEye, view[0], view[1], view[2]);
        for (int k = 0; k < 3; ++k)
            glUniform3f(m_locations.waterAxes[k], view[3 + 3 * k], view[4 + 3 * k], view[5 + 3 * k]);
        glUniform1i(m_locations.wakeCount, draw.wakeCount);
        if (draw.wakeCount > 0)
        {
            constexpr float kReach = 5.0f;   // as far as the ripples get
            float box[4] = { 1e9f, 1e9f, -1e9f, -1e9f };
            for (int i = 0; i < draw.wakeCount; ++i)
                for (int k = 0; k < 4; ++k)
                    box[k] = k < 2 ? std::min({ box[k], draw.wakes[i][k] - kReach, draw.wakes[i][k + 2] - kReach })
                                   : std::max({ box[k], draw.wakes[i][k] + kReach, draw.wakes[i][k - 2] + kReach });
            glUniform4fv(m_locations.wakeBox, 1, box);
            glUniform4fv(m_locations.wakes, draw.wakeCount * 2, &draw.wakes[0][0]);
        }
        ensureWaterTextures();
        for (const auto& [unit, texture] : { std::pair(water::kBedUnit, m_waterBed), std::pair(water::kFlowUnit, m_waterFlow) })
        {
            glActiveTexture(GLenum(GL_TEXTURE0 + unit));
            glBindTexture(GL_TEXTURE_2D, texture);
        }
        glActiveTexture(GL_TEXTURE0);
        glUniform4f(m_locations.waterSun, draw.sun[1], draw.sun[2], draw.sun[3], draw.sun[11] > 0.0f ? water::kGlint : 0.0f);
        const bool mirrored = m_reflectionValid && m_reflectionW == targetW && m_reflectionH == targetH;
        glUniform1i(m_locations.mirrored, mirrored);
        glUniform2f(m_locations.screen, float(targetW), float(targetH));
        if (mirrored)
        {
            glActiveTexture(GL_TEXTURE2);
            glBindTexture(GL_TEXTURE_2D, m_reflection);
            glActiveTexture(GL_TEXTURE0);
        }
    }
    /* The leaves' mask (batch.leaves): the main view's world only, its up and
     * its projection known. */
    const bool leafDepth = m_leafProgram && m_leafLift > 0.0f && !m_hudBegun && draw.race && draw.level[3] > 0.5f
                           && draw.sun[4] != 0.0f && draw.sun[5] != 0.0f && !m_leafMaskBroken;
    bool leafMaskSet = false;
    glUniform1i(m_locations.leafMaskOn, 0);
    if (leafDepth)
    {
        glUseProgram(m_leafProgram);
        glUniformMatrix4fv(m_leafTransform, 1, GL_FALSE, matrix);
        glUniform2f(m_leafProjScale, draw.sun[4] * sx, draw.sun[5] * sy);
        glUniform2f(m_leafProjCentre, draw.sun[6] * sx, draw.sun[7] * sy);
        glUniform3f(m_leafLevel, draw.level[0], draw.level[1], draw.level[2]);
        glUniform1f(m_leafLiftAt, m_leafLift);
        glUseProgram(m_program);
        if (m_leafMaskHasData && m_leafMask && m_leafMaskW == targetW && m_leafMaskH == targetH)
        {
            glActiveTexture(GL_TEXTURE4);
            glBindTexture(GL_TEXTURE_2D, m_leafMask);
            glActiveTexture(GL_TEXTURE0);
        }
    }
    float hazeSet = -1.0f;  // what u_haze holds now (per batch, below)
    glUniform1f(m_locations.haze, 0.0f);
    float liftSet = 0.0f;   // and u_nightLift: the mirror's world at night only
    glUniform1f(m_locations.nightLift, 0.0f);
    if (m_sky)
    {
        glActiveTexture(GL_TEXTURE3);
        glBindTexture(GL_TEXTURE_2D, m_sky);
        glActiveTexture(GL_TEXTURE0);
    }
    const float haze = draw.race ? m_haze : 0.0f;
    const bool wet = draw.wetness > 0.0f && m_reflectionValid && m_reflectionW == targetW
                     && m_reflectionH == targetH;
    glUniform1f(m_locations.wet, wet && !without(kPerfWet) ? draw.wetness : 0.0f);
    /* NFS_WET_TRACE: a wet frame drawn dry, and why. */
    const bool traced = wetTraced();
    if (traced)
    {
        ++m_traceDraws;
        m_traceWet = m_traceWet || wet;
        m_traceWetness = SDL_max(m_traceWetness, draw.wetness);
    }
    if (traced && draw.wetness > 0.0f && !wet)
        SDL_Log("[WET] a wet frame drawn dry: reflection %s, %dx%d against %ux%u",
                m_reflectionValid ? "kept" : "none", m_reflectionW, m_reflectionH, unsigned(draw.width),
                unsigned(draw.height));
    if (wet)
    {
        glUniform2f(m_locations.screen, float(targetW), float(targetH));
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, m_reflection);
        glActiveTexture(GL_TEXTURE0);
    }
    std::size_t nextModelGroup = 0;
    std::size_t nextBackdropPass = 0;
    auto runBackdropPasses = [&](x86::reg32 atBatch) {
        while (nextBackdropPass < draw.backdropPasses.size() && draw.backdropPasses[nextBackdropPass].afterBatch == atBatch)
        {
            const BackdropPass& pass = draw.backdropPasses[nextBackdropPass++];
            drawBackdropPass(draw, pass, targetW, targetH, sx, sy);
            previous = nullptr;
            scissor = false;
            fogTable = -1;
            leafMaskSet = false;
            hazeSet = -1.0f;
            liftSet = 0.0f;
            vinylAtlasBound = false;
            vinylLayerCountSet = -1;
            vinylLayerSetBound = -1;
            maskBound = 0;
        }
    };
    std::size_t nextSeaPass = 0;
    const float waterTime = float(double(SDL_GetTicksNS() % (water::kClockWrap * SDL_NS_PER_SECOND)) * 1e-9);
    auto runSeaPasses = [&](x86::reg32 atBatch) {
        while (nextSeaPass < draw.seaPasses.size() && draw.seaPasses[nextSeaPass].afterBatch == atBatch)
        {
            drawSeaPass(draw.seaPasses[nextSeaPass++], float(draw.width), float(draw.height), targetW, targetH, sx, sy, waterTime);
            previous = nullptr;   // every state set again
            scissor = false;
        }
    };
    /* The windows' light (props.txt's "glow"), over the world the groups before it stand in. */
    auto runGlows = [&]() {
        const auto lit = [](const QueuedModelInstance& i) { return i.glow; };
        bool any = false;
        const auto run = [&](const ThrashDraw& part, std::size_t groups) {
            for (std::size_t k = 0; k < groups; ++k)
            {
                const ModelDrawGroup& group = part.modelGroups[k];
                const auto from = part.modelInstances.begin() + std::ptrdiff_t(group.instanceOffset);
                if (std::none_of(from, from + std::ptrdiff_t(group.instanceCount), lit))
                    continue;
                drawModelGroup(part, group, targetW, targetH, sx, sy, 0.0f, haze, true);
                any = true;
            }
        };
        for (const std::shared_ptr<ThrashDraw>& part : m_glowsLeft)
            run(*part, part->modelGroups.size());
        run(draw, nextModelGroup);
        if (!any)
            return;
        previous = nullptr;
        scissor = false;
        fogTable = -1;
        leafMaskSet = false;
        hazeSet = -1.0f;
        liftSet = 0.0f;
        vinylAtlasBound = false;
        vinylLayerCountSet = -1;
        vinylLayerSetBound = -1;
        maskBound = 0;
    };
    auto runModelGroups = [&](x86::reg32 atBatch) {
        while (nextModelGroup < draw.modelGroups.size() && draw.modelGroups[nextModelGroup].afterBatch == atBatch)
        {
            const ModelDrawGroup& group = draw.modelGroups[nextModelGroup++];
            if (group.instanceCount > 30)
                gputimer::mark(m_hudBegun ? "HUD" : "world");
            drawModelGroup(draw, group, targetW, targetH, sx, sy, headlight, haze);
            if (group.instanceCount > 30)
                gputimer::mark(m_hudBegun ? "mirror's things" : "the track's things");
            previous = nullptr;
            scissor = false;
            fogTable = -1;
            leafMaskSet = false;
            hazeSet = -1.0f;
            liftSet = 0.0f;
            vinylAtlasBound = false;
            vinylLayerCountSet = -1;
            vinylLayerSetBound = -1;
            maskBound = 0;
        }
    };
    std::size_t nextInFrameOverlay = 0;
    auto runInFrameOverlays = [&](x86::reg32 atBatch) {
        while (nextInFrameOverlay < draw.inFrameOverlays.size()
               && draw.inFrameOverlays[nextInFrameOverlay].afterBatch <= atBatch)
        {
            const InFrameOverlay& here = draw.inFrameOverlays[nextInFrameOverlay++];
            std::array<std::shared_ptr<const Overlay>, OverlayLayerCount> one;
            one[std::size_t(here.layer)] = here.overlay;
            glDisable(GL_SCISSOR_TEST);
            drawOverlays(one, m_menuPicture ? m_menuW : int(draw.width), m_menuPicture ? m_menuH : int(draw.height));
            bindTarget();
            previous = nullptr;   // every state set again by the next batch
            scissor = false;
            fogTable = -1;
        }
    };
    /* The mirror's particles, once its world is drawn; every state is set again
     * for what follows, as after the whole-picture pass. */
    bool mirrorToCome = draw.mirrorParticles != nullptr;
    auto runMirrorParticles = [&]() {
        mirrorToCome = false;
        drawMirrorParticles(draw);
        glUseProgram(m_program);
        glBindVertexArray(m_vertexArray);
        glBindBuffer(GL_ARRAY_BUFFER, m_vertexBuffer);
        glEnable(GL_BLEND);
        bindTarget();
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, m_reflection);
        glActiveTexture(GL_TEXTURE7);
        glBindTexture(GL_TEXTURE_2D, m_dummyPaintMask);
        glActiveTexture(GL_TEXTURE0);
        previous = nullptr;
        scissor = false;
        fogTable = -1;
        vinylSet = -1;
        vinylSymSet = -1;
        vinylLayerCountSet = -1;
        vinylLayerSetBound = -1;
        vinylAtlasBound = false;
        maskBound = 0;
    };
    runBackdropPasses(0);
    runSeaPasses(0);
    runModelGroups(0);
    runInFrameOverlays(0);
    static const bool s_vinylTrace = []() {
        const char* env = SDL_getenv("NFS_VINYLS_TRACE");
        return env && *env && SDL_strcmp(env, "0") != 0;
    }();
    static int s_vinylFrame = 0;
    static int s_vinylCarBody = 0, s_vinylCarBase = 0, s_vinylWithMask = 0, s_vinylActive = 0, s_vinylGlTex = 0;
    for (std::size_t bi = 0; bi < draw.batches.size(); ++bi)
    {
        const Batch& batch = draw.batches[bi];
        /* Its vertices passed over too: left in, the next batch drew them as
         * its own, by its state -- a skipped shadow as whatever came after it
         * (with NFS_CAR_SHADOW=0), a wet road's light by day as dark strips
         * (2026-11-17). */
        if (batch.skipDraw)
        {
            first = batch.end;
            continue;
        }
        /* The world drawn, the HUD to come: its first draw is unfogged and
         * writes no depth, after the world's fogged ones.  That is the picture the
         * next frame's wet road reflects, without the HUD in it.  Or a draw
         * that neither tests nor writes depth: in the rain the game left its
         * fog on into the HUD now and then, no draw after the world was
         * unfogged, and that frame had no whole-picture pass -- its rain, spray,
         * glow and grade gone for the frame, the "weather flicker" (2026-11-17,
         * NFS_WET_TRACE). */
        /* And (the port's haze) the sky as it stands before the world's first
         * draw; and (its whole-picture effects) the world, once, as the HUD
         * begins. */
        if (wet || draw.wetness > 0.0f || haze > 0.0f || post || headlight > 0.0f)
        {
            const ThrashVertex& corner = draw.vertices[first];
            /* Not a light on a wet road: the game lays the tail lights' red
             * strips after the road unfogged and writing no depth, as the HUD
             * draws -- taken for its start, the whole-picture pass (exposure,
             * glow, grade) came between a car's two strips, and the strip
             * after it was the darker half of the streak (2026-11-18). */
            const bool flat = (corner.combine[3] == 0 || !batch.zTest) && !batch.zBuffer && !batch.wetLight;
            if (traced && m_sceneDrawn && m_traceKinds.size() < 4000)
            {
                // F flat, f fogged without depth, t tested without depth writes, W world; a run once
                const char kind = flat ? (m_roadDrawn ? 'F' : 'e') : !batch.zBuffer ? (batch.zTest ? 't' : 'f') : 'W';
                if (m_traceKinds.empty() || m_traceKinds.back() != kind)
                    m_traceKinds.push_back(kind);
            }
            /* The haze's sky: what was drawn flat before the world.  A frame that
             * drew none -- the game leaves the sky out under a ridge or in a
             * tunnel -- had only the cleared picture to take, and the haze round
             * the car went from the sky's colour to a dark blue for as long as
             * it was under (Lost Canyons, 2026-11-21).  It keeps the last sky
             * taken instead. */
            if (flat && !m_sceneDrawn)
                m_skyDrawn = true;
            if (!flat)
            {
                if (!m_sceneDrawn && !m_skyTaken && haze > 0.0f)
                {
                    const bool keep = !m_skyDrawn && m_skyValid && m_skyW == targetW
                                      && m_skyH == targetH;
                    static const bool s_traced = SDL_getenv("NFS_HAZE_TRACE") != nullptr;
                    static bool s_kept = false;
                    if (s_traced && keep != s_kept)
                        SDL_Log("[HAZE] %s", keep ? "no sky drawn this frame: the last one kept" : "the sky drawn again");
                    s_kept = keep;
                    if (keep)
                        m_skyTaken = true;
                    else
                        takeSky(targetW, targetH);
                }
                m_sceneDrawn = true;
                m_roadDrawn = m_roadDrawn || batch.detail;
            }
            /* Not before the road: in the rain the game draws something flat
             * after the sky and before the road, for frames on end -- taken for
             * the HUD's start, the reflection was the sky alone and the
             * whole-picture pass came before the road, which was then drawn
             * over the rain's spray and glow: the road dry for those frames
             * (2026-11-17, NFS_FRAME_DUMP).  A frame with no road at all keeps
             * its reflection from the end of the frame. */
            else if (m_sceneDrawn && m_roadDrawn)
            {
                // The HUD has begun; what follows (the mirror's own view among it) is
                // not lit by the lamps of this one.
                if (!m_hudBegun)
                {
                    runGlows();
                    m_hudBegun = true;
                    headlight = 0.0f;
                    glUniform1f(m_locations.headlight, 0.0f);
                }
                if (!m_reflectionTaken && (wet || draw.wetness > 0.0f || draw.water))
                    takeReflection(targetW, targetH);
                if (post && !m_postDone)
                {
                    postProcess(draw);
                    // NFS_WORLD_DUMP=<folder>: the 40th race frame without its HUD, as NFS_FRAME_DUMP's
                    // (frame-00000.bmp, half size), for a track's loading screen.
                    static const char* worldTo = SDL_getenv("NFS_WORLD_DUMP");
                    static int worldFrames = 0;
                    if (worldTo && ++worldFrames == 40)
                        dumpFrame(worldTo, 0, int(draw.width), int(draw.height));
                    previous = nullptr;   // every state set again below
                    scissor = false;
                    fogTable = -1;
                    vinylSet = -1;
                    vinylSymSet = -1;
                    vinylLayerCountSet = -1;
                    vinylLayerSetBound = -1;
                    vinylAtlasBound = false;
                    maskBound = 0;
                    glActiveTexture(GL_TEXTURE5);
                    glBindTexture(GL_TEXTURE_2D, m_dummyPaintMask);
                    glBindSampler(5, 0);
                    glActiveTexture(GL_TEXTURE0);
                    glUniform1i(m_locations.leafMaskOn, 0);
                    leafMaskSet = false;
                    // The HUD and the mirror at the frame's own size (NFS_RENDER_SCALE).
                    if (scaled)
                    {
                        scaled = false;
                        targetW = int(draw.width);
                        targetH = int(draw.height);
                        sx = sy = 1.0f;
                        bindTarget();
                        glUniform2f(m_locations.screen, float(targetW), float(targetH));
                    }
                }
            }
        }
        /* The haze on what is blended over the picture, not on what is added
         * to it (alphaBlend off): a fogged additive layer -- the haze's own
         * sky added onto the sky -- only brightened it. */
        {
            const float hazeHere = m_skyTaken && m_skyW == targetW && m_skyH == targetH
                                   && batch.alphaBlend && !without(kPerfHaze) ? haze : 0.0f;
            if (hazeHere != hazeSet)
            {
                glUniform1f(m_locations.haze, hazeHere);
                hazeSet = hazeHere;
            }
        }
        /* The rear-view mirror's world -- what writes depth once the HUD has
         * begun -- lifted at night as the main view is (the composite's u_nightLift). */
        {
            const float liftHere = draw.night && m_hudBegun && batch.zBuffer ? m_nightLift * draw.nightLiftScale : 0.0f;
            if (liftHere != liftSet)
            {
                glUniform1f(m_locations.nightLift, liftHere);
                liftSet = liftHere;
            }
        }
        if (m_detailTexture && (!previous || batch.detail != previous->detail))
            glUniform1f(m_locations.detail, batch.detail && !without(kPerfGrain) ? m_detailStrength : 0.0f);
        if (m_detailTexture && (!previous || batch.surface != previous->surface))
            glUniform1f(m_locations.surface, batch.surface && !without(kPerfGrain) ? m_surfaceStrength : 0.0f);
        if (!previous || batch.headlit != previous->headlit || batch.sign != previous->sign)
            glUniform1f(m_locations.headlight,
                        (batch.headlit || batch.sign) && !without(kPerfHeadlights) ? headlight : 0.0f);
        if (!previous || batch.sign != previous->sign)
            glUniform1f(m_locations.retro, batch.sign && !without(kPerfHeadlights) ? m_retroStrength : 0.0f);
        if (!previous || batch.glass != previous->glass)
            glUniform1f(m_locations.glass, batch.glass && m_glassProjected ? m_glassStrength : 0.0f);
        if (!previous || batch.water != previous->water)
        {
            // The mirror's view is another one: it keeps the pictures.
            const bool shown = batch.water && m_waterProjected && (batch.water == water::Lake || !m_hudBegun);
            glUniform1f(m_locations.water, shown ? m_waterStrength : 0.0f);
            glUniform1i(m_locations.waterKind, batch.water >= water::SandStream ? int(water::Stream) : batch.water);
            glUniform1i(m_locations.waterFloor, batch.water == water::SandStream ? 1 : batch.water == water::ClearStream ? 2 : 0);
        }
        if (!previous || batch.carShine != previous->carShine)
            glUniform1f(m_locations.carShine, batch.carShine ? m_carShine : 0.0f);
        /* The paint of this batch's car (setCarPaint): its own in a race, an
         * opponent's drawn for it, else the one chosen (m_paint). */
        const int paint = batch.paint >= 0 ? batch.paint : m_paint;
        const int paintBefore = previous ? (previous->paint >= 0 ? previous->paint : m_paint) : -2;
        if (paint != paintBefore)
            glUniform1i(m_locations.paint, paint);
        if (!previous || batch.carBody != previous->carBody || batch.alphaBlend != previous->alphaBlend)
            glUniform1i(m_locations.paintPass, !batch.carBody ? 0 : batch.alphaBlend ? 1 : 2);
        const int layerCount = (m_vinylsEnabled && batch.carBody && batch.alphaBlend && batch.hasPaintMask
                                && batch.vinylLayerSet >= 0 && batch.vinylLayerCount > 0
                                && std::size_t(batch.vinylLayerSet) < draw.vinylLayerSets.size())
                                   ? std::min(batch.vinylLayerCount, int(draw.vinylLayerSets[std::size_t(batch.vinylLayerSet)].size()))
                                   : 0;
        const int vinyl = (m_vinylsEnabled && batch.carBody && batch.alphaBlend && batch.hasPaintMask
                           && layerCount == 0 && batch.vinyl > 0) ? batch.vinyl : 0;
        if (s_vinylTrace)
        {
            if (batch.carBody) ++s_vinylCarBody;
            if (batch.carBody && batch.alphaBlend) ++s_vinylCarBase;
            if (batch.carBody && batch.hasPaintMask) ++s_vinylWithMask;
            if (vinyl > 0 || layerCount > 0) ++s_vinylActive;
            if ((vinyl > 0 || layerCount > 0) && batch.texture < m_glPaintMasks.size() && m_glPaintMasks[batch.texture])
                ++s_vinylGlTex;
        }
        if (!previous || layerCount != vinylLayerCountSet)
        {
            glUniform1i(m_locations.vinylLayerCount, layerCount);
            vinylLayerCountSet = layerCount;
        }
        if (layerCount > 0)
        {
            if (!vinylAtlasBound)
            {
                const unsigned int atlasTex = ensureVinylAtlas();
                const unsigned int dataTex = ensureVinylDataTex();
                glActiveTexture(GL_TEXTURE6);
                glBindTexture(GL_TEXTURE_2D, atlasTex ? atlasTex : m_dummyPaintMask);
                glBindSampler(6, 0);
                glActiveTexture(GL_TEXTURE7);
                glBindTexture(GL_TEXTURE_2D, dataTex);
                glBindSampler(7, 0);
                glActiveTexture(GL_TEXTURE0);
                vinylAtlasBound = true;
            }
            if (batch.vinylLayerSet != vinylLayerSetBound)
            {
                const auto& layers = draw.vinylLayerSets[std::size_t(batch.vinylLayerSet)];
                const int uploadCount = std::min(layerCount, kVinylDataTexWidth);
                std::vector<float> rows(std::size_t(uploadCount) * 4 * 5);
                float* rowA = rows.data();
                float* rowB = rowA + std::size_t(uploadCount) * 4;
                float* rowC = rowB + std::size_t(uploadCount) * 4;
                float* rowD = rowC + std::size_t(uploadCount) * 4;
                float* rowE = rowD + std::size_t(uploadCount) * 4;
                for (int li = 0; li < uploadCount; ++li)
                {
                    const auto& l = layers[std::size_t(li)];
                    rowA[li * 4 + 0] = l.pos[0];
                    rowA[li * 4 + 1] = l.pos[1];
                    rowA[li * 4 + 2] = l.pos[2];
                    rowA[li * 4 + 3] = l.scale;
                    rowB[li * 4 + 0] = l.normal[0];
                    rowB[li * 4 + 1] = l.normal[1];
                    rowB[li * 4 + 2] = l.normal[2];
                    rowB[li * 4 + 3] = l.angle;
                    rowC[li * 4 + 0] = l.uvRect[0];
                    rowC[li * 4 + 1] = l.uvRect[1];
                    rowC[li * 4 + 2] = l.uvRect[2];
                    rowC[li * 4 + 3] = l.uvRect[3];
                    rowD[li * 4 + 0] = l.color[0];
                    rowD[li * 4 + 1] = l.color[1];
                    rowD[li * 4 + 2] = l.color[2];
                    rowD[li * 4 + 3] = l.tintable ? 1.0f : 0.0f;
                    rowE[li * 4 + 0] = l.aspect;
                    rowE[li * 4 + 1] = l.strip ? 1.0f : 0.0f;
                    rowE[li * 4 + 2] = l.symmetry ? 1.0f : 0.0f;
                    rowE[li * 4 + 3] = float((l.mirrorX ? 1 : 0) | (l.flipY ? 2 : 0));
                }
                glActiveTexture(GL_TEXTURE7);
                glBindTexture(GL_TEXTURE_2D, ensureVinylDataTex());
                glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, uploadCount, 5, GL_RGBA, GL_FLOAT, rows.data());
                glActiveTexture(GL_TEXTURE0);
                vinylLayerSetBound = batch.vinylLayerSet;
            }
            const unsigned int wantedMask = (batch.texture < m_glPaintMasks.size() && m_glPaintMasks[batch.texture])
                                                ? m_glPaintMasks[batch.texture] : m_dummyPaintMask;
            if (!previous || wantedMask != maskBound || batch.wrapS != previous->wrapS || batch.wrapT != previous->wrapT)
            {
                glActiveTexture(GL_TEXTURE5);
                glBindTexture(GL_TEXTURE_2D, wantedMask);
                if (wantedMask == m_dummyPaintMask)
                    glBindSampler(5, 0);
                else
                    glBindSampler(5, m_samplers[(batch.wrapS ? 1 : 0) + (batch.wrapT ? 2 : 0)]);
                glActiveTexture(GL_TEXTURE0);
                maskBound = wantedMask;
            }
        }
        if (!previous || vinyl != vinylSet)
        {
            glUniform1i(m_locations.vinyl, vinyl);
            vinylSet = vinyl;
        }
        if (vinyl > 0)
        {
            const int sym = batch.vinylSymmetry ? 1 : 0;
            if (!previous || sym != vinylSymSet)
            {
                glUniform1i(m_locations.vinylSymmetry, sym);
                vinylSymSet = sym;
            }
            if (batch.vinylCustomColor)
                glUniform3f(m_locations.vinylColor, batch.vinylColor[0], batch.vinylColor[1], batch.vinylColor[2]);
            else if (batch.bodyLuma > 0.50f)
                glUniform3f(m_locations.vinylColor, 0.10f, 0.10f, 0.12f);
            else
                glUniform3f(m_locations.vinylColor, 0.94f, 0.94f, 0.92f);
            const unsigned int wantedMask = (batch.texture < m_glPaintMasks.size() && m_glPaintMasks[batch.texture])
                                                ? m_glPaintMasks[batch.texture] : m_dummyPaintMask;
            if (!previous || wantedMask != maskBound || batch.wrapS != previous->wrapS || batch.wrapT != previous->wrapT)
            {
                glActiveTexture(GL_TEXTURE5);
                glBindTexture(GL_TEXTURE_2D, wantedMask);
                if (wantedMask == m_dummyPaintMask)
                    glBindSampler(5, 0);
                else
                    glBindSampler(5, m_samplers[(batch.wrapS ? 1 : 0) + (batch.wrapT ? 2 : 0)]);
                glActiveTexture(GL_TEXTURE0);
                maskBound = wantedMask;
            }
        }
        if (!previous || batch.sharpen != previous->sharpen)
            glUniform1i(m_locations.sharpen, batch.sharpen && m_sharpen && !without(kPerfSharpen) ? 1 : 0);
        if (batch.fogTable != fogTable)
        {
            fogTable = batch.fogTable;
            glUniform1fv(m_locations.fogTable, 64, draw.fogTables[fogTable].data());
        }
        if (!previous || batch.texture != previous->texture)
        {
            glBindTexture(GL_TEXTURE_2D, batch.texture < m_glTextures.size() ? m_glTextures[batch.texture] : 0);
            if (batch.suspicious)
                dumpTexture(batch.texture, batch.texture < m_glTextures.size() ? m_glTextures[batch.texture] : 0);
            glUniform1f(m_locations.levels, float(batch.levels));
            glUniform1i(m_locations.format, batch.format);
        }
        if (!previous || batch.wrapS != previous->wrapS || batch.wrapT != previous->wrapT)
        {
            glBindSampler(0, m_samplers[(batch.wrapS ? 1 : 0) + (batch.wrapT ? 2 : 0)]);
            glUniform2f(m_locations.wrap, batch.wrapS ? 1.f : 0.f, batch.wrapT ? 1.f : 0.f);
        }
        if (!previous || batch.zTest != previous->zTest)
        {
            if (batch.zTest)
                glEnable(GL_DEPTH_TEST);
            else
                glDisable(GL_DEPTH_TEST);
        }
        // GR_CMP_ALWAYS keeps the test, and the write, on (the rear-view mirror).
        if (batch.zTest && (!previous || !previous->zTest || batch.zTestAlways != previous->zTestAlways))
            glDepthFunc(batch.zTestAlways ? GL_ALWAYS : GL_LEQUAL);
        /* A car's shadow lies on the road and leaves its depth as the road's:
         * written a little above it, its edge stood up as a step, and the
         * shadows of what stands by the road caught on it in a rim. */
        /* Nor a lamp's glow: light, not a thing, and (below) cut by nothing.
         * Nor a light on a wet road (wetLight), the same in all three. */
        const bool lit = batch.light || batch.wetLight || batch.pool;
        const bool litBefore = previous && (previous->light || previous->wetLight || previous->pool);
        if (!previous || batch.zBuffer != previous->zBuffer || batch.decal != previous->decal || lit != litBefore)
            glDepthMask(batch.zBuffer && !batch.decal && !lit ? GL_TRUE : GL_FALSE);
        /* A car's pixels leave 0 in the picture's alpha, everything else adds
         * its own to what is there: the shadows of what stands by the road are
         * not cast by the cars, which have their own (postProcess) -- and a
         * car's soft shadow, drawn over the road, keeps the road's 1 under it
         * (written as its own faint alpha it was taken for a car, and its rim
         * stood out light inside the shadow of a wall). */
        /* Nor does a lamp's glow touch it: its texture is 8888 or 4444, so its
         * batch counts as a car's, and since it is no longer cut (below) its
         * whole square -- and every square of a tail light's trail -- marked the
         * road under it as car: left out of the motion blur and the shadows, a
         * sharp piece of the car's own shadow stood in each, two broken shadows
         * behind the rear wheels (2026-11-17).  Light leaves the picture's alpha
         * as it was.  So does a light on a wet road: the tail lights' 4444 red
         * strips, written as a car's, marked the road under them as car --
         * left out of the haze and the shadows, darker solid patches round
         * the red, at night with the weather on (2026-11-18). */
        /* Only a car's own surface (setCarSurface) is a car here, not every
         * 8888 or 4444 picture: something drawn over the whole view in one of
         * those after the world (seen on an overcast track, 2026-11-19) left 0
         * in the alpha everywhere, and the motion blur, taking all of it for
         * car, blurred nothing.  The smoke, dust and sparks the game draws in
         * them add their alpha as the world does. */
        if (!previous || batch.alphaBlend != previous->alphaBlend || batch.carBody != previous->carBody
            || batch.decal != previous->decal || lit != litBefore || paint != paintBefore || batch.water != previous->water)
        {
            const GLenum alphaSource = batch.carBody || batch.decal || lit ? GL_ZERO : GL_ONE;
            const GLenum alphaKept = batch.carBody && !lit ? GL_ZERO : GL_ONE;
            /* Chrome's, candy's and pearl's reflection (NFS_PAINT, u_paint): the body times the
             * shader's factor, rgb + 1 - a, rather than light added. */
            if ((paint == 1 || paint == 4 || paint == 5) && batch.carBody && !batch.alphaBlend && !lit)
                glBlendFuncSeparate(GL_DST_COLOR, GL_ONE_MINUS_SRC_ALPHA, alphaSource, alphaKept);
            else if (batch.alphaBlend || (batch.water == water::Submerged && m_waterProjected && !m_hudBegun))
                glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, alphaSource, alphaKept);
            else
                glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, alphaSource, alphaKept);
        }
        /* What a blended batch writes into the depth buffer: only where it
         * shows.  For the world's (not the cars') that is where it is half
         * opaque or more: a faint square of the world's -- a sprite of the
         * game's next to nothing in its picture or its vertices' alpha -- left
         * its whole square in the depth buffer, nearer than what is behind it,
         * and the port's spray and weather behind it were cut away in its
         * shape: the turned boxes in the rain and snow (2026-11-17, found by
         * drawing the particles with no depth test, and then with this cut for
         * the world's batches alone).  A car's keeps the low cut, its glass
         * being faint and still the car's.  The cut discards what is under
         * it, so a lamp's glow has none and writes no depth (above): the
         * softened glow is 8888, the world's by its format, and all but its
         * middle was cut away -- the tail and brake lights unlit by day
         * (2026-11-17). */
        if (!previous || batch.alphaBlend != previous->alphaBlend || batch.zBuffer != previous->zBuffer
            || batch.decal != previous->decal || batch.car != previous->car || lit != litBefore)
            glUniform1f(m_locations.depthCut, batch.zBuffer && !batch.decal && !lit
                                                  ? (batch.car ? kDepthCutCar : kDepthCutWorld) : 0.0f);
        if (!previous || batch.flat != previous->flat)
            glUniform1i(m_locations.flat, batch.flat && m_menuPicture ? 1 : 0);
        if (!previous || batch.chromaKey != previous->chromaKey)
            glUniform1i(m_locations.chromaKey, batch.chromaKey ? 1 : 0);
        if (!previous || batch.chromaKeyColor != previous->chromaKeyColor)
            glUniform3i(m_locations.chromaKeyColor, GLint(batch.chromaKeyColor >> 16 & 0xff),
                        GLint(batch.chromaKeyColor >> 8 & 0xff), GLint(batch.chromaKeyColor & 0xff));
        if (!previous || batch.alphaRef != previous->alphaRef)
            glUniform1f(m_locations.alphaRef, batch.alphaRef);
        if (!previous || batch.gamma != previous->gamma)
            glUniform1f(m_locations.gamma, batch.gamma);
        if (!previous || batch.cull != previous->cull)
        {
            if (batch.cull)
            {
                glEnable(GL_CULL_FACE);
                glCullFace(GL_BACK);
            }
            else
            {
                glDisable(GL_CULL_FACE);
            }
        }
        if (batch.cull && (!previous || !previous->cull || batch.cullMode != previous->cullMode))
            glFrontFace(batch.cullMode == 2 ? GL_CW : GL_CCW);
        // No Y flip: the game's y is GL's here; the blit turns the picture over.
        const bool clipped = batch.clipMaxX > batch.clipMinX && batch.clipMaxY > batch.clipMinY;
        if (!previous || clipped != scissor)
        {
            if (clipped)
                glEnable(GL_SCISSOR_TEST);
            else
                glDisable(GL_SCISSOR_TEST);
        }
        if (clipped && (!previous || !scissor || batch.clipMinX != previous->clipMinX
                        || batch.clipMinY != previous->clipMinY || batch.clipMaxX != previous->clipMaxX
                        || batch.clipMaxY != previous->clipMaxY))
        {
            // In the target's pixels (sx, sy: 1 but for a scaled world), outward.
            const int x0 = int(std::floor(float(batch.clipMinX) * sx)), y0 = int(std::floor(float(batch.clipMinY) * sy));
            const int x1 = int(std::ceil(float(batch.clipMaxX) * sx)), y1 = int(std::ceil(float(batch.clipMaxY) * sy));
            glScissor(x0, y0, x1 - x0, y1 - y0);
        }
        scissor = clipped;
        previous = &batch;
        /* Only non-light, non-decal, non-car alpha-blended world geometry (the
         * road's lane lines) tests against m_leafMask so headlights (glw2), wet
         * streaks, car shadows, tyre marks and SSAO are never occluded by leaves. */
        const bool testLeafMask = leafDepth && !m_hudBegun && m_leafMaskHasData && m_leafMask
                                  && m_leafMaskW == targetW && m_leafMaskH == targetH
                                  && batch.zTest && !batch.zTestAlways
                                  && batch.alphaBlend && !batch.leaves
                                  && !batch.decal && !batch.light && !batch.wetLight
                                  && !batch.pool && !batch.skid && !batch.car && !batch.carBody;
        if (testLeafMask != leafMaskSet)
        {
            glUniform1i(m_locations.leafMaskOn, testLeafMask ? 1 : 0);
            leafMaskSet = testLeafMask;
        }
        glDrawArrays(GL_TRIANGLES, GLint(first), GLsizei(batch.end - first));
        /* A road picture with leaves: its leaves' lifted 16-bit depth written
         * into the offscreen GL_RG8 mask (m_leafMask) against the road's depth
         * buffer read-only, leaving the shared depth buffer untouched. */
        if (leafDepth && !m_hudBegun && batch.leaves && batch.zTest && !batch.zTestAlways && !batch.skipDraw
            && ensureLeafMask(targetW, targetH, scaled ? m_sceneDepth : m_depthBuffer))
        {
            GLboolean mask[4];
            glGetBooleanv(GL_COLOR_WRITEMASK, mask);
            // Unbind unit 4 while rendering into m_leafMaskFbo to avoid feedback loops.
            glActiveTexture(GL_TEXTURE4);
            glBindTexture(GL_TEXTURE_2D, 0);
            glActiveTexture(GL_TEXTURE0);
            glBindFramebuffer(GL_FRAMEBUFFER, m_leafMaskFbo);
            if (!m_leafMaskHasData)
            {
                if (scissor)
                    glDisable(GL_SCISSOR_TEST);
                glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
                glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
                glClear(GL_COLOR_BUFFER_BIT);
                if (scissor)
                    glEnable(GL_SCISSOR_TEST);
                m_leafMaskHasData = true;
            }
            glUseProgram(m_leafProgram);
            glDisable(GL_BLEND);
            glColorMask(GL_TRUE, GL_TRUE, GL_FALSE, GL_FALSE);
            glDepthMask(GL_FALSE);
            glDrawArrays(GL_TRIANGLES, GLint(first), GLsizei(batch.end - first));
            glEnable(GL_BLEND);
            glColorMask(mask[0], mask[1], mask[2], mask[3]);
            glDepthMask(batch.zBuffer && !batch.decal && !lit ? GL_TRUE : GL_FALSE);
            glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
            glUseProgram(m_program);
            glActiveTexture(GL_TEXTURE4);
            glBindTexture(GL_TEXTURE_2D, m_leafMask);
            glActiveTexture(GL_TEXTURE0);
        }
        /* A lamp's glow, drawn again onto the lamps' layer (allocateLightLayer)
         * -- behind what stands before it, by the same depth -- for the halo
         * and the trails postProcess makes of it. */
        if (batch.light && post && !m_postDone && m_lightLayer && m_postW == targetW && m_postH == targetH)
        {
            glBindFramebuffer(GL_FRAMEBUFFER, m_lightFramebuffer);
            const unsigned int depthBuffer = scaled ? m_sceneDepth : m_depthBuffer;
            if (m_lightDepth != depthBuffer)
            {
                glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depthBuffer);
                m_lightDepth = depthBuffer;
            }
            glDrawArrays(GL_TRIANGLES, GLint(first), GLsizei(batch.end - first));
            glBindFramebuffer(GL_FRAMEBUFFER, worldFramebuffer());
        }
        first = batch.end;
        runBackdropPasses(x86::reg32(bi + 1));
        runSeaPasses(x86::reg32(bi + 1));
        runModelGroups(x86::reg32(bi + 1));
        runInFrameOverlays(x86::reg32(bi + 1));
        if (mirrorToCome && bi >= draw.mirrorAfter)
            runMirrorParticles();
    }
    runInFrameOverlays(x86::reg32(draw.batches.size()));
    glActiveTexture(GL_TEXTURE4);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    glBindSampler(0, 0);
    if (s_vinylTrace && ++s_vinylFrame == 120)
        SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                    "[VINYL] frame=120 totals carBody=%d carBase=%d withMask=%d active=%d glTex=%d",
                    s_vinylCarBody, s_vinylCarBase, s_vinylWithMask, s_vinylActive, s_vinylGlTex);
}

void ThrashRenderer::drawModelGroup(const ThrashDraw& draw, const ModelDrawGroup& group, int targetW, int targetH,
                                    float sx, float sy, float headlight, float haze, bool glow)
{
    if (!m_modelProgram || group.instanceCount == 0)
        return;
    // Its lights are left for when the world is drawn, and drawn alone then.
    m_glModelSortScratch.clear();
    for (std::size_t k = 0; k < std::size_t(group.instanceCount); ++k)
        if (const QueuedModelInstance& inst = draw.modelInstances[std::size_t(group.instanceOffset) + k]; inst.glow == glow)
            m_glModelSortScratch.push_back(inst);
    if (m_glModelSortScratch.empty())
        return;
    // Capture sky for haze if a 3D model is the very first world geometry drawn in this frame.
    if (!m_sceneDrawn && !m_skyTaken && haze > 0.0f && group.fogged)
    {
        const bool keep = !m_skyDrawn && m_skyValid && m_skyW == targetW && m_skyH == targetH;
        if (keep)
            m_skyTaken = true;
        else
            takeSky(targetW, targetH);
    }
    if (group.fogged)
        m_sceneDrawn = true;

    glBindVertexArray(m_modelVertexArray);

    // One of the two programs taken up, with the group's own state.
    const auto take = [&](unsigned int program, const ModelLocations& at) {
        glUseProgram(program);
        glUniform2f(at.frameSize, float(draw.width), float(draw.height));
        glUniform4f(at.viewProj, group.scaleX, group.scaleY, group.centreX, group.centreY);
        glUniform3f(at.fogColor, draw.fogColor[0], draw.fogColor[1], draw.fogColor[2]);
        glUniform1i(at.fogged, group.fogged ? 1 : 0);
        if (group.fogTable >= 0 && std::size_t(group.fogTable) < draw.fogTables.size())
            glUniform1fv(at.fogTable, 64, draw.fogTables[std::size_t(group.fogTable)].data());
        glUniform1f(at.alphaRef, 0.5f);
        glUniform1f(at.gamma, group.gamma);
        glUniform2f(at.screen, float(targetW), float(targetH));
        glUniform1f(at.surface, m_detailTexture && !without(kPerfGrain) ? m_surfaceStrength : 0.0f);
        const float hazeHere = m_skyTaken && m_skyW == targetW && m_skyH == targetH && !without(kPerfHaze) ? haze : 0.0f;
        glUniform1f(at.haze, hazeHere);
        const float headHere = !without(kPerfHeadlights) ? headlight : 0.0f;
        glUniform1f(at.headlight, headHere);
        if (headHere > 0.0f)
        {
            glUniform3f(at.headOrigin, draw.head[1], draw.head[2], draw.head[3]);
            glUniform3f(at.headDir, draw.head[4], draw.head[5], draw.head[6]);
            glUniform3f(at.headUp, draw.head[11], draw.head[12], draw.head[13]);
            glUniform2f(at.projScale, draw.head[7] * sx, draw.head[8] * sy);
            glUniform2f(at.projCentre, draw.head[9] * sx, draw.head[10] * sy);
        }
        if (!m_hudBegun && draw.race && m_heightFog > 0.0f && draw.level[3] > 0.5f && draw.sun[4] != 0.0f
            && draw.sun[5] != 0.0f && !without(kPerfHaze))
        {
            glUniform3f(at.level, draw.level[0], draw.level[1], draw.level[2]);
            glUniform2f(at.heightFog, m_heightFog, m_heightFogScale);
            glUniform2f(at.projScale, draw.sun[4] * sx, draw.sun[5] * sy);
            glUniform2f(at.projCentre, draw.sun[6] * sx, draw.sun[7] * sy);
        }
        else
        {
            glUniform2f(at.heightFog, 0.0f, 1.0f);
        }
        const int mists = draw.race && !m_hudBegun && !without(kPerfHaze) ? draw.mistCount : 0;
        glUniform1i(at.mistCount, mists);
        if (mists > 0)
        {
            glUniform4fv(at.mists, mists * 2, &draw.mists[0][0]);
            float turns[kMists][4] = {};
            for (int i = 0; i < mists; ++i)
            {
                turns[i][0] = std::cos(draw.mists[i][4]);
                turns[i][1] = std::sin(draw.mists[i][4]);
            }
            glUniform4fv(at.mistTurns, mists, &turns[0][0]);
            glUniform3f(at.eye, draw.waterView[0], draw.waterView[1], draw.waterView[2]);
            for (int k = 0; k < 3; ++k)
                glUniform3f(at.axes[k], draw.waterView[3 + 3 * k], draw.waterView[4 + 3 * k], draw.waterView[5 + 3 * k]);
        }
        glUniform1i(at.land, 0);
        glUniform1i(at.glow, glow ? 1 : 0);
        glUniform1f(at.flow, -1.0f);
        glUniform1f(at.nightLift, draw.night && m_hudBegun ? m_nightLift * draw.nightLiftScale : 0.0f);
    };
    const bool twoPrograms = leanSetting() && m_modelProgramOpaque && !glow;
    const ModelLocations* now = nullptr;
    const auto programFor = [&](bool opaque) {
        const ModelLocations* want = opaque && twoPrograms ? &m_modelLocationsOpaque : &m_modelLocations;
        if (now == want)
            return false;
        now = want;
        take(want == &m_modelLocations ? m_modelProgram : m_modelProgramOpaque, *want);
        want == &m_modelLocations ? glEnable(GL_BLEND) : glDisable(GL_BLEND);
        return true;
    };
    bool lastLand = false, lastFlow = false;

    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LEQUAL);
    glDepthMask(GL_TRUE);
    glDisable(GL_CULL_FACE);
    glEnable(GL_BLEND);
    glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE);
    if (glow)
    {
        glDepthMask(GL_FALSE);
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ZERO, GL_ONE);
        glEnable(GL_POLYGON_OFFSET_FILL);
        glPolygonOffset(-1.0f, -4.0f);
    }
    glActiveTexture(GL_TEXTURE0);
    glBindSampler(0, m_samplers[0]);
    if (group.clipMaxX > group.clipMinX && group.clipMaxY > group.clipMinY)
    {
        glEnable(GL_SCISSOR_TEST);
        const int x0 = int(std::floor(float(group.clipMinX) * sx)), y0 = int(std::floor(float(group.clipMinY) * sy));
        const int x1 = int(std::ceil(float(group.clipMaxX) * sx)), y1 = int(std::ceil(float(group.clipMaxY) * sy));
        glScissor(x0, y0, x1 - x0, y1 - y0);
    }
    else
    {
        glDisable(GL_SCISSOR_TEST);
    }

    const std::size_t cnt = m_glModelSortScratch.size();
    // What is opaque first and the nearest of it first, so that what it hides is not shaded: a city is walls behind walls.
    m_glModelNearest.assign(m_glModelMeshes.size(), 1e9f);
    for (const QueuedModelInstance& inst : m_glModelSortScratch)
        if (inst.model >= 0 && std::size_t(inst.model) < m_glModelNearest.size())
            m_glModelNearest[std::size_t(inst.model)] = std::min(m_glModelNearest[std::size_t(inst.model)], inst.nearest);
    const auto nearest = [this](const QueuedModelInstance& inst) {
        return inst.model >= 0 && std::size_t(inst.model) < m_glModelNearest.size() ? m_glModelNearest[std::size_t(inst.model)] : 1e9f;
    };
    std::sort(m_glModelSortScratch.begin(), m_glModelSortScratch.end(),
              [&nearest](const QueuedModelInstance& a, const QueuedModelInstance& b) {
                  // A track's land last and the nearest first: it is behind the rest, and dear to shade.
                  if (a.land != b.land) return b.land;
                  if (a.land && a.gpu.foot[2] != b.gpu.foot[2]) return a.gpu.foot[2] < b.gpu.foot[2];
                  if (a.cutout != b.cutout) return b.cutout;
                  if (!a.cutout && !a.glow && a.model != b.model && nearest(a) != nearest(b)) return nearest(a) < nearest(b);
                  if (a.model != b.model) return a.model < b.model;
                  if (a.texture != b.texture) return a.texture < b.texture;
                  if (a.near != b.near) return a.near < b.near;
                  return a.thin < b.thin;
              });
    m_glModelInstScratch.resize(cnt);
    for (std::size_t i = 0; i < cnt; ++i)
        m_glModelInstScratch[i] = m_glModelSortScratch[i].gpu;

    glBindBuffer(GL_ARRAY_BUFFER, m_modelInstanceBuffer);
    glBufferData(GL_ARRAY_BUFFER, GLsizeiptr(cnt * sizeof(GpuModelInstance)), m_glModelInstScratch.data(),
                 GL_STREAM_DRAW);

    int lastModel = -1;
    bool usedSecond = false;
    x86::reg32 lastTex = 0xffffffffu;
    std::size_t i = 0;
    while (i < cnt)
    {
        const QueuedModelInstance& first = m_glModelSortScratch[i];
        std::size_t j = i + 1;
        while (j < cnt
               && m_glModelSortScratch[j].model == first.model
               && m_glModelSortScratch[j].texture == first.texture
               && m_glModelSortScratch[j].near == first.near && m_glModelSortScratch[j].thin == first.thin)
            ++j;
        if (first.model >= 0 && std::size_t(first.model) < m_glModelMeshes.size())
        {
            const GpuModelMesh& mesh = m_glModelMeshes[std::size_t(first.model)];
            const int idxFrom = first.thin ? mesh.thinEnds[first.thin - 1] : 0;
            const int idxCount = first.thin ? mesh.thinEnds[first.thin] - idxFrom : first.near ? mesh.totalIndices : mesh.farIndices;
            if (mesh.vbo && mesh.ebo && idxCount > 0)
            {
                if (first.model != lastModel)
                {
                    lastModel = first.model;
                    glBindBuffer(GL_ARRAY_BUFFER, mesh.vbo);
                    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 6 * sizeof(float), (const void*)0);
                    glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 6 * sizeof(float), (const void*)(3 * sizeof(float)));
                    glVertexAttribPointer(2, 1, GL_FLOAT, GL_FALSE, 6 * sizeof(float), (const void*)(5 * sizeof(float)));
                    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, mesh.ebo);
                }
                if (programFor(!first.cutout && !first.glow))
                    lastLand = false;
                if (first.land != lastLand)
                {
                    lastLand = first.land;
                    glUniform1i(now->land, lastLand ? 1 : 0);
                    glBindSampler(0, m_samplers[lastLand ? 3 : 0]);   // a land's pictures run on
                }
                // Falling water (a track's fountain): seen through, not added, and its picture runs on.
                if (const bool flow = first.flow >= 0.0f; flow || lastFlow)
                {
                    lastFlow = flow;
                    glUniform1i(now->glow, flow ? 0 : 1);
                    glUniform1f(now->flow, first.flow);
                    glUniform1f(now->alphaRef, flow ? 0.02f : 0.5f);
                    glBindSampler(0, m_samplers[flow ? 3 : 0]);
                    glBlendFuncSeparate(GL_SRC_ALPHA, flow ? GL_ONE_MINUS_SRC_ALPHA : GL_ONE, GL_ZERO, GL_ONE);
                }
                if (first.land)
                {
                    glActiveTexture(GL_TEXTURE2);
                    glBindSampler(2, m_samplers[3]);
                    glBindTexture(GL_TEXTURE_2D, first.second < m_glTextures.size() ? m_glTextures[first.second] : 0);
                    glActiveTexture(GL_TEXTURE0);
                    usedSecond = true;
                }
                if (first.texture != lastTex)
                {
                    lastTex = first.texture;
                    glBindTexture(GL_TEXTURE_2D, first.texture < m_glTextures.size() ? m_glTextures[first.texture] : 0);
                }
                const std::uintptr_t base = std::uintptr_t(i) * sizeof(GpuModelInstance);
                glBindBuffer(GL_ARRAY_BUFFER, m_modelInstanceBuffer);
                glVertexAttribPointer(3, 4, GL_FLOAT, GL_FALSE, sizeof(GpuModelInstance),
                                      (const void*)(base + offsetof(GpuModelInstance, foot)));
                glVertexAttribPointer(4, 4, GL_FLOAT, GL_FALSE, sizeof(GpuModelInstance),
                                      (const void*)(base + offsetof(GpuModelInstance, axisX)));
                glVertexAttribPointer(5, 3, GL_FLOAT, GL_FALSE, sizeof(GpuModelInstance),
                                      (const void*)(base + offsetof(GpuModelInstance, axisY)));
                glVertexAttribPointer(6, 4, GL_FLOAT, GL_FALSE, sizeof(GpuModelInstance),
                                      (const void*)(base + offsetof(GpuModelInstance, axisZ)));
                glVertexAttribPointer(7, 4, GL_UNSIGNED_BYTE, GL_TRUE, sizeof(GpuModelInstance),
                                      (const void*)(base + offsetof(GpuModelInstance, color)));
                glDrawElementsInstanced(GL_TRIANGLES, idxCount, GL_UNSIGNED_INT,
                                        reinterpret_cast<const void*>(std::uintptr_t(idxFrom) * sizeof(std::uint32_t)), GLsizei(j - i));
            }
        }
        i = j;
    }
    if (usedSecond)                      // unit 2 is the world's reflection
    {
        glActiveTexture(GL_TEXTURE2);
        glBindSampler(2, 0);
        glBindTexture(GL_TEXTURE_2D, m_reflectionValid && m_reflectionW == targetW && m_reflectionH == targetH ? m_reflection : 0);
        glActiveTexture(GL_TEXTURE0);
    }
    glEnable(GL_BLEND);
    if (lastLand || lastFlow || cnt)
        glBindSampler(0, m_samplers[0]);
    if (glow)
    {
        glDisable(GL_POLYGON_OFFSET_FILL);
        glPolygonOffset(0.0f, 0.0f);
    }

    glBindVertexArray(m_vertexArray);
    glUseProgram(m_program);
}

/* The port's overlay (lib/overlay.h), over a race's finished frame, HUD and
 * all: quads in the picture's pixels, each a panel worked out here, a
 * character of the HUD's font or a layer's icon, tinted by its colour (the
 * slipstream's is white by day and green at night).  The panel: the HUD's navy,
 * darker to its foot, its corners rounded, a yellow line round it and a glow
 * fading out from that (u_panel: half its width and height, the corners'
 * radius and the glow's reach, HUD units; u_unit: pixels a unit).  The
 * pictures are premultiplied, and so is what comes out. */
static const char g_overlayVertexShader[] =
"layout (location=0) in vec2 a_position;"
"layout (location=1) in vec2 a_uv;"
"layout (location=2) in vec4 a_color;"
"layout (location=3) in float a_kind;"
"out vec2 v_uv;"
"out vec4 v_color;"
"flat out int v_kind;"
"uniform vec2 u_size;"
"uniform float u_down;"
"void main()"
"{"
"    v_uv = a_uv;"
"    v_color = a_color;"
"    v_kind = int(a_kind + 0.5);"
"    gl_Position = vec4((a_position / u_size * 2.0 - 1.0) * vec2(1.0, u_down), 0.0, 1.0);"
"}";

static const char g_overlayShader[] =
"in vec2 v_uv;"
"in vec4 v_color;"
"flat in int v_kind;"
"uniform sampler2D u_font;"
"uniform sampler2D u_icon;"
"uniform sampler2D u_map;"
"uniform vec4 u_panel;"
"uniform vec3 u_glow;"
"uniform float u_unit;"
"out vec4 o_color;"
"void main()"
"{"
"    if (v_kind == 1)"
"    {"
"        vec4 t = texture(u_font, v_uv);"
"        o_color = vec4(t.rgb * v_color.rgb, t.a) * v_color.a;"
"        return;"
"    }"
"    if (v_kind == 2)"
"    {"
"        o_color = texture(u_icon, v_uv) * vec4(v_color.rgb, v_color.a);"
"        return;"
"    }"
"    if (v_kind == 3)"
"    {"
"        vec4 t = texture(u_map, v_uv);"
"        vec3 shade = t.a > 0.0 ? t.rgb / t.a : vec3(0.0);"
"        vec3 lit = mix(v_color.rgb * 2.0 * shade, mix(v_color.rgb, vec3(1.0), 2.0 * shade - 1.0),"
"                       step(0.5, shade));"
"        o_color = vec4(clamp(lit, 0.0, 1.0) * t.a, t.a) * v_color.a;"
"        return;"
"    }"
"    if (v_kind == 4)"
"    {"
"        float w = fwidth(v_uv.x);"
"        float edge = w > 0.0 ? clamp((1.0 - abs(v_uv.x)) / w, 0.0, 1.0) : 1.0;"
"        float a = v_color.a * edge;"
"        o_color = vec4(v_color.rgb * a, a);"
"        return;"
"    }"
"    vec2 q = abs(v_uv) - (u_panel.xy - u_panel.z);"
"    float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - u_panel.z;"
"    float down = clamp(v_uv.y / (2.0 * u_panel.y) + 0.5, 0.0, 1.0);"
"    vec3 fill = v_color.rgb * mix(1.0, 0.45, down);"
"    float fillA = clamp(0.5 - d * u_unit, 0.0, 1.0) * 0.78;"
"    float line = clamp(1.0 - (abs(d + 0.45) - 0.45) * u_unit, 0.0, 1.0);"
"    float glow = d > -0.5 ? exp(-max(d, 0.0) / (u_panel.w * 0.45)) * 0.55 : 0.0;"
"    float edge = clamp(line * 0.95 + glow, 0.0, 1.0);"
"    o_color = (vec4(fill * fillA, fillA) * (1.0 - edge) + vec4(u_glow * edge, edge)) * v_color.a;"
"}";

static unsigned int overlayTexture(int width, int height, const std::vector<std::uint8_t>& texels)
{
    if (width <= 0 || height <= 0 || texels.size() < std::size_t(width) * std::size_t(height) * 4)
        return 0;   // a layer without this picture
    GLuint texture = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    int levels = 1;
    for (int size = SDL_max(width, height); size > 1; size >>= 1)
        ++levels;
    glTexStorage2D(GL_TEXTURE_2D, levels, GL_RGBA8, width, height);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, texels.data());
    glGenerateMipmap(GL_TEXTURE_2D);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    return texture;
}

/* Into the framebuffer as the frame left it (its picture bound), each layer in
 * turn; every state touched put back as it was, once for them all, the next
 * frame's drawing assuming its own. */
void ThrashRenderer::drawOverlays(const std::array<std::shared_ptr<const Overlay>, OverlayLayerCount>& overlays,
                                  int width, int height, const int* window)
{
    constexpr GLint kFontUnit = 9, kIconUnit = 10, kMapUnit = 11;   // clear of every unit the frame uses
    auto drawable = [](const std::shared_ptr<const Overlay>& o) {
        return o && o->art && !(o->quads.empty() && o->vertices.empty());
    };
    bool any = false;
    for (const auto& o : overlays)
        any = any || drawable(o);
    if (m_overlayFailed || !any || width <= 0 || height <= 0)
        return;
    if (!m_overlayProgram)
    {
        const GLuint vertex = compileShader(GL_VERTEX_SHADER, "", g_overlayVertexShader);
        const GLuint fragment = compileShader(GL_FRAGMENT_SHADER, "", g_overlayShader);
        m_overlayProgram = glCreateProgram();
        glAttachShader(m_overlayProgram, vertex);
        glAttachShader(m_overlayProgram, fragment);
        glLinkProgram(m_overlayProgram);
        glDeleteShader(vertex);
        glDeleteShader(fragment);
        GLint linked = 0;
        glGetProgramiv(m_overlayProgram, GL_LINK_STATUS, &linked);
        if (!linked)
        {
            SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] overlay: its shader did not link; none drawn");
            m_overlayFailed = true;
            return;
        }
        glGenVertexArrays(1, &m_overlayArray);
        glGenBuffers(1, &m_overlayBuffer);
        // its uniforms, looked up once; the samplers' units are fixed
        m_overlaySize = glGetUniformLocation(m_overlayProgram, "u_size");
        m_overlayPanel = glGetUniformLocation(m_overlayProgram, "u_panel");
        m_overlayGlow = glGetUniformLocation(m_overlayProgram, "u_glow");
        m_overlayUnit = glGetUniformLocation(m_overlayProgram, "u_unit");
        m_overlayDown = glGetUniformLocation(m_overlayProgram, "u_down");
        GLint was = 0;
        glGetIntegerv(GL_CURRENT_PROGRAM, &was);
        glUseProgram(m_overlayProgram);
        glUniform1i(glGetUniformLocation(m_overlayProgram, "u_font"), kFontUnit);
        glUniform1i(glGetUniformLocation(m_overlayProgram, "u_icon"), kIconUnit);
        glUniform1i(glGetUniformLocation(m_overlayProgram, "u_map"), kMapUnit);
        glUseProgram(GLuint(was));
        const GLsizei stride = 9 * sizeof(float);
        GLint arrayWas = 0, bufferWas = 0;
        glGetIntegerv(GL_VERTEX_ARRAY_BINDING, &arrayWas);
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &bufferWas);
        glBindVertexArray(m_overlayArray);
        glBindBuffer(GL_ARRAY_BUFFER, m_overlayBuffer);
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, stride, (const void*)0);
        glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, stride, (const void*)(2 * sizeof(float)));
        glVertexAttribPointer(2, 4, GL_FLOAT, GL_FALSE, stride, (const void*)(4 * sizeof(float)));
        glVertexAttribPointer(3, 1, GL_FLOAT, GL_FALSE, stride, (const void*)(8 * sizeof(float)));
        for (GLuint k = 0; k < 4; ++k)
            glEnableVertexAttribArray(k);
        glBindBuffer(GL_ARRAY_BUFFER, GLuint(bufferWas));
        glBindVertexArray(GLuint(arrayWas));
    }
    GLint activeTexture = 0, program = 0, array = 0, buffer = 0, fontWas = 0, iconWas = 0, mapWas = 0;
    glGetIntegerv(GL_ACTIVE_TEXTURE, &activeTexture);
    glGetIntegerv(GL_CURRENT_PROGRAM, &program);
    glGetIntegerv(GL_VERTEX_ARRAY_BINDING, &array);
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &buffer);
    glActiveTexture(GL_TEXTURE0 + kFontUnit);
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &fontWas);
    glActiveTexture(GL_TEXTURE0 + kIconUnit);
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &iconWas);
    glActiveTexture(GL_TEXTURE0 + kMapUnit);
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &mapWas);
    GLboolean mask[4] = { GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE };
    glGetBooleanv(GL_COLOR_WRITEMASK, mask);
    GLint blendSrc = 0, blendDst = 0, blendSrcA = 0, blendDstA = 0;
    glGetIntegerv(GL_BLEND_SRC_RGB, &blendSrc);
    glGetIntegerv(GL_BLEND_DST_RGB, &blendDst);
    glGetIntegerv(GL_BLEND_SRC_ALPHA, &blendSrcA);
    glGetIntegerv(GL_BLEND_DST_ALPHA, &blendDstA);
    const GLboolean depth = glIsEnabled(GL_DEPTH_TEST), cull = glIsEnabled(GL_CULL_FACE),
                    blend = glIsEnabled(GL_BLEND), scissor = glIsEnabled(GL_SCISSOR_TEST);

    if (window)
    {
        // On the window, its corner at window[0], window[1]: y goes up there.
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glViewport(window[0], window[1], width, height);
    }
    else
    {
        glBindFramebuffer(GL_FRAMEBUFFER, m_menuPicture ? m_menuFramebuffer : m_framebuffer);
        if (!m_menuPicture)
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
        glViewport(0, 0, width, height);
    }
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_CULL_FACE);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_FALSE);   // the picture's alpha is the frame's own
    glUseProgram(m_overlayProgram);
    const float unit = float(height) / kOverlayUnits;
    glUniform2f(m_overlaySize, float(width), float(height));
    glUniform1f(m_overlayUnit, unit);
    glUniform1f(m_overlayDown, window ? -1.0f : 1.0f);
    glBindVertexArray(m_overlayArray);
    glBindBuffer(GL_ARRAY_BUFFER, m_overlayBuffer);

    for (std::size_t layer = 0; layer < overlays.size(); ++layer)
    {
        if (!drawable(overlays[layer]))
            continue;
        const Overlay& overlay = *overlays[layer];
        const OverlayArt* art = overlay.art.get();
        OverlayTextures& textures = m_overlayTextures[layer];
        if (textures.uploaded != art)
        {
            for (unsigned int* texture : { &textures.font, &textures.icon, &textures.map })
                if (*texture)
                {
                    glDeleteTextures(1, texture);
                    *texture = 0;
                }
            textures.font = overlayTexture(art->fontW, art->fontH, art->font);
            textures.icon = overlayTexture(art->iconW, art->iconH, art->icon);
            textures.map = overlayTexture(art->mapW, art->mapH, art->map);
            textures.uploaded = art;
        }
        glActiveTexture(GL_TEXTURE0 + kFontUnit);
        glBindTexture(GL_TEXTURE_2D, textures.font);
        glActiveTexture(GL_TEXTURE0 + kIconUnit);
        glBindTexture(GL_TEXTURE_2D, textures.icon);
        glActiveTexture(GL_TEXTURE0 + kMapUnit);
        glBindTexture(GL_TEXTURE_2D, textures.map);
        glUniform4f(m_overlayPanel, overlay.panelHalfW, overlay.panelHalfH, overlay.panelRadius,
                    SDL_max(overlay.panelGlow, 0.01f));
        glUniform3f(m_overlayGlow, overlay.glowR, overlay.glowG, overlay.glowB);

        // Six corners a quad, then the triangles: position (pixels), uv, colour, kind.
        std::vector<float>& corners = m_overlayCorners;
        corners.clear();
        corners.reserve((overlay.quads.size() * 6 + overlay.vertices.size()) * 9);
        for (const OverlayQuad& q : overlay.quads)
        {
            const float xs[2] = { q.x0 * unit, q.x1 * unit }, ys[2] = { q.y0 * unit, q.y1 * unit };
            const float us[2] = { q.u0, q.u1 }, vs[2] = { q.v0, q.v1 };
            static const int order[6][2] = { { 0, 0 }, { 1, 0 }, { 1, 1 }, { 0, 0 }, { 1, 1 }, { 0, 1 } };
            for (const auto& c : order)
            {
                const float corner[9] = { xs[c[0]], ys[c[1]], us[c[0]], vs[c[1]], q.r, q.g, q.b, q.a, float(q.kind) };
                corners.insert(corners.end(), corner, corner + 9);
            }
        }
        const std::size_t quadCorners = corners.size() / 9;
        for (const OverlayVertex& v : overlay.vertices)
        {
            const float corner[9] = { v.x * unit, v.y * unit, v.u, v.v, v.r, v.g, v.b, v.a, float(v.kind) };
            corners.insert(corners.end(), corner, corner + 9);
        }
        glBufferData(GL_ARRAY_BUFFER, GLsizeiptr(corners.size() * sizeof(float)), corners.data(), GL_STREAM_DRAW);
        glDisable(GL_SCISSOR_TEST);
        if (quadCorners)
            glDrawArrays(GL_TRIANGLES, 0, GLsizei(quadCorners));
        // The free-form triangles, batch by batch, each cut to its rectangle.
        std::size_t first = 0;
        auto drawVertices = [&](std::size_t end, const float* clip) {
            end = SDL_min(end, overlay.vertices.size());
            if (end <= first)
                return;
            if (clip && clip[2] > clip[0] && clip[3] > clip[1])
            {
                const GLint x0 = GLint(SDL_floorf(clip[0] * unit)), y0 = GLint(SDL_floorf(clip[1] * unit));
                const GLint x1 = GLint(SDL_ceilf(clip[2] * unit)), y1 = GLint(SDL_ceilf(clip[3] * unit));
                glEnable(GL_SCISSOR_TEST);
                glScissor(x0, y0, SDL_max(x1 - x0, 0), SDL_max(y1 - y0, 0));
            }
            else
                glDisable(GL_SCISSOR_TEST);
            glDrawArrays(GL_TRIANGLES, GLint(quadCorners + first), GLsizei(end - first));
            first = end;
        };
        for (const OverlayBatch& batch : overlay.batches)
            drawVertices(batch.end, batch.clip);
        drawVertices(overlay.vertices.size(), nullptr);
    }

    glColorMask(mask[0], mask[1], mask[2], mask[3]);
    glBlendFuncSeparate(GLenum(blendSrc), GLenum(blendDst), GLenum(blendSrcA), GLenum(blendDstA));
    (blend ? glEnable : glDisable)(GL_BLEND);
    (depth ? glEnable : glDisable)(GL_DEPTH_TEST);
    (cull ? glEnable : glDisable)(GL_CULL_FACE);
    (scissor ? glEnable : glDisable)(GL_SCISSOR_TEST);
    glBindBuffer(GL_ARRAY_BUFFER, GLuint(buffer));
    glBindVertexArray(GLuint(array));
    glUseProgram(GLuint(program));
    glActiveTexture(GL_TEXTURE0 + kMapUnit);
    glBindTexture(GL_TEXTURE_2D, GLuint(mapWas));
    glActiveTexture(GL_TEXTURE0 + kIconUnit);
    glBindTexture(GL_TEXTURE_2D, GLuint(iconWas));
    glActiveTexture(GL_TEXTURE0 + kFontUnit);
    glBindTexture(GL_TEXTURE_2D, GLuint(fontWas));
    glActiveTexture(GLenum(activeTexture));
}

/* NFS_RENDER_SCALE_AUTO (off; with NFS_RENDER_SCALE under 1): the world's scale moved with how the frames
 * keep their time, so a heavy stretch of track is drawn a little softer rather
 * than slower.  On an Intel UHD held at its power limit (a steady ~775 MHz,
 * 2026-12-12) the frames of one race swung from 19 to 31 a second with what
 * was in view -- the batches from 270 to over 1000 a frame -- the GPU's clock
 * never moving; the world's pixels being most of its work, the scale is what
 * evens it out.  Every kScaleCheckNs, on the game thread, from the recent
 * frames (Renderer::paceStats): the machine's own time for a frame -- the
 * frames' time but their waits for the clock -- over the cap's period,
 * kScaleStep down; a fair share under it and hardly waiting for the GPU (room
 * to spare), kScaleStep up, no more often than
 * kScaleUpEveryNs and not for kScaleHoldNs after a step down.  Up as readily
 * as down, it climbed while the GPU was all but full and fell back, a sawtooth
 * every 8 s with a second at 19 (2026-12-12).  From kLeastRenderScale
 * to NFS_RENDER_SCALE. */
void ThrashRenderer::adaptScale()
{
    /* NFS_RENDER_SCALE_LEAST (0.5, down to 0.3): the least it goes to; and
     * NFS_RENDER_SCALE_TARGET (1.0, from 0.6): the share of the cap's period
     * the machine's own time for a frame may take before it goes down -- under
     * 1, room kept for a heavier frame than the mean, which held for 100 ms
     * and more is a jump no smoothing hides (2026-12-12). */
    static const float kLeast = [] {
        const char* text = SDL_getenv("NFS_RENDER_SCALE_LEAST");
        const float value = text && *text ? float(SDL_atof(text)) : 0.5f;
        return value >= 0.3f && value <= 1.0f ? value : 0.5f;
    }();
    static const double kTarget = [] {
        const char* text = SDL_getenv("NFS_RENDER_SCALE_TARGET");
        const double value = text && *text ? SDL_atof(text) : 1.0;
        return value >= 0.6 && value <= 1.2 ? value : 1.0;
    }();
    constexpr float kScaleStep = 0.05f;
    constexpr Uint64 kScaleCheckNs = SDL_NS_PER_SECOND / 2;
    constexpr Uint64 kScaleHoldNs = 5 * SDL_NS_PER_SECOND;
    constexpr Uint64 kScaleUpEveryNs = 3 * SDL_NS_PER_SECOND;   // up slowly, down at once
    constexpr double kLateShare = 1.04;           // of the period: late
    constexpr double kGpuWaitMs = 3.0;            // waiting for the GPU at least this: the GPU's the limit
    constexpr double kSpareShare = 0.15;          // of the period waiting for the clock: room to spare
    constexpr double kNoCapPeriodMs = 1000.0 / 30.0;
    if (!m_scaleAuto || !m_raceView || m_renderer->unpaced() || m_scaleBroken.load(std::memory_order_relaxed))
        return;
    const Uint64 now = SDL_GetTicksNS();
    if (now < m_scaleCheckNs)
        return;
    m_scaleCheckNs = now + kScaleCheckNs;
    const Renderer::PaceStats stats = m_renderer->paceStats();
    if (stats.frameMs <= 0.0 || stats.busyMs <= 0.0)
        return;
    const double period = stats.periodMs > 0.0 ? stats.periodMs : kNoCapPeriodMs;
    float scale = m_scale;
    if (stats.busyMs > period * kTarget * kLateShare)
    {
        scale = SDL_max(kLeast, m_scale - kScaleStep);
        // The hold only from a step taken: at the least already, a late
        // second held it there for good (2026-12-12).
        if (scale < m_scale)
            m_scaleUpFromNs = now + kScaleHoldNs;
    }
    else if (stats.busyMs < period * kTarget * (1.0 - kSpareShare) && stats.presentMs < kGpuWaitMs
             && now >= m_scaleUpFromNs)
    {
        scale = SDL_min(m_renderScale, m_scale + kScaleStep);
        m_scaleUpFromNs = now + kScaleUpEveryNs;
    }
    if (std::fabs(scale - m_scale) < 1e-4f)
        return;
    m_scale = scale;
    // Next look once the frames drawn at it are what the stats say.
    m_scaleCheckNs = now + 2 * kScaleCheckNs;
    SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] the world at %.0f%% (frames %.1f ms, the machine's own %.1f, "
                "waiting for the GPU %.1f)", double(scale * 100.0f), stats.frameMs, stats.busyMs, stats.presentMs);
}

void ThrashRenderer::swap()
{
    modelFrameDone();
    /* NFS_PERF_TRACE: a frame slower than kSlowFrameMs on the game thread, said
     * at once with what the game uploaded in it. */
    if (perfTraced())
    {
        constexpr double kSlowFrameMs = 35.0;
        static Uint64 s_last = 0;
        const Uint64 now = SDL_GetTicksNS();
        const double ms = s_last ? double(now - s_last) * 1e-6 : 0.0;
        s_last = now;
        if (ms > kSlowFrameMs)
            SDL_Log("[PERF] slow frame: %.1f ms on the game thread (%.1f of it waiting for the GL thread's last "
                    "present); %u textures uploaded in it, %.0f KB, %.2f ms",
                    ms, double(m_renderer->m_presentNs) * 1e-6, s_uploads, s_uploadKB, s_uploadMs);
        s_uploads = 0;
        s_uploadKB = s_uploadMs = 0.0;
    }
    m_renderer->ensureFramePacing();
    /* While a race loads (Renderer::setUnpaced), its loading picture is
     * flipped again and again as the files come in: at most one of those
     * frames in 50 ms is drawn and shown, the rest let go -- each one shown
     * waited for the screen's refresh, and the loading with it. */
    // NFS_DRAW_EVERY, ms, for tests on a machine with no GPU: only a frame in so long is drawn all the time.
    static const Uint64 s_drawEvery = [] {
        const char* text = SDL_getenv("NFS_DRAW_EVERY");
        return text ? Uint64(SDL_max(0, SDL_atoi(text))) : Uint64(0);
    }();
    if (m_renderer->unpaced() || s_drawEvery)
    {
        const Uint64 now = SDL_GetTicksNS();
        /* But not the frame with the picture itself (300 tiles; the others are the bar's few
         * corners over it): drawn twice, 50 ms not between, it was let go and the screen stayed
         * black behind the bar (2026-12-25). */
        constexpr std::size_t kPictureCorners = 600;
        const bool picture = m_renderer->unpaced() && std::size_t(m_vertexCount) >= kPictureCorners;
        if (!picture && m_lastShownNs && now - m_lastShownNs < (s_drawEvery ? s_drawEvery : 50) * SDL_NS_PER_MS)
        {
            if (m_vertexCount || !m_modelInstances.empty())
            {
                flush();
                m_batches.clear();
                m_modelInstances.clear();
                m_modelGroups.clear();
                m_inFrameOverlays.clear();
                m_vinylLayerSets.clear();
                m_vinylLayerSetDirty = true;
                m_modelGroupStart = 0;
                m_vertexCount = 0;
                m_fogTables.front() = m_fogTables[m_fogTableIndex];
                m_fogTables.resize(1);
                m_fogTableIndex = 0;
                ++m_renderStamp;
            }
            return;
        }
        m_lastShownNs = now;
    }
    else
        m_lastShownNs = 0;
    adaptScale();
    renderPending();
    GlideCounters& counters = GlideRenderer::counters();
    ++counters.frames;
    counters.depth16Frames += m_depth16;
    m_renderer->paceFrame();
    // Kept for the wet road's reflection, and for a while after open water was last drawn.
    const bool keepFrame = (m_wetness > 0.0f || m_waterDrawn > 0) && m_detailTexture;
    if (m_waterDrawn > 0)
        --m_waterDrawn;
    const int frameW = int(m_renderer->m_width), frameH = int(m_renderer->m_height);
    // The port's overlay, over a race's frame alone (setOverlay) but for the menu layer; a one-frame layer is spent.
    std::array<std::shared_ptr<const Overlay>, OverlayLayerCount> overlays;
    for (std::size_t k = 0; k < overlays.size(); ++k)
    {
        if (m_raceView || k == OverlayMenu || k == OverlayCareer)
            overlays[k] = m_overlays[k];
        if (m_overlayOneFrame[k])
            m_overlays[k].reset();
    }
    // The career's screens go on the window, at its own size: a menu's picture is 640 x 480.
    std::shared_ptr<const Overlay> onWindow;
    if (!m_raceView)
        onWindow.swap(overlays[OverlayCareer]);
    glthread::post(m_renderer, [this, keepFrame, frameW, frameH, overlays, onWindow]() {
        if (onWindow)
            m_renderer->m_overWindow = [this, onWindow](int x, int y, int w, int h) {
                std::array<std::shared_ptr<const Overlay>, OverlayLayerCount> one;
                one[OverlayCareer] = onWindow;
                const int window[2] = { x, y };
                drawOverlays(one, w, h, window);
            };
        /* The texture the next frame's wet road reflects (only while the road
         * is wet); drawPending fills it as the HUD begins. */
        // The world's size this frame: the scaled target's (NFS_RENDER_SCALE) or the frame's.
        const int worldW = m_sceneScaled ? m_sceneW : frameW, worldH = m_sceneScaled ? m_sceneH : frameH;
        if (keepFrame)
        {
            if (!m_reflection || m_reflectionW != worldW || m_reflectionH != worldH)
            {
                if (m_reflection)
                    glDeleteTextures(1, &m_reflection);
                glGenTextures(1, &m_reflection);
                glBindTexture(GL_TEXTURE_2D, m_reflection);
                glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, worldW, worldH);
                glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
                glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
                glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
                glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
                m_reflectionW = worldW;
                m_reflectionH = worldH;
            }
            // A frame that never reached its HUD (a menu) keeps it whole.
            if (!m_reflectionTaken)
            {
                if (wetTraced() && m_sceneDrawn)
                    SDL_Log("[WET] a race frame with no HUD seen%s (%d draws; after the scene: %s): its reflection "
                            "taken at the end, HUD and all",
                            m_roadDrawn ? "" : " (no road drawn)", m_traceDraws, m_traceKinds.c_str());
                takeReflection(worldW, worldH);
            }
        }
        else
        {
            m_reflectionValid = false;
        }
        /* A scaled world that never reached its whole-picture pass, which
         * scales it up: blitted up as it is (NFS_RENDER_SCALE). */
        if (m_sceneScaled && !m_postDone)
            sceneUp(frameW, frameH);
        // Over the HUD, after the reflection was taken of the frame without it.
        gputimer::mark("HUD");
        if (m_sceneDrawn || overlays[OverlayMenu])
            drawOverlays(overlays, m_menuPicture ? m_menuW : frameW, m_menuPicture ? m_menuH : frameH);
        gputimer::mark("overlays");
        if (m_menuPicture)
        {
            glDisable(GL_SCISSOR_TEST);
            glBindFramebuffer(GL_READ_FRAMEBUFFER, m_menuFramebuffer);
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, m_menuResolve);
            glBlitFramebuffer(0, 0, m_menuW, m_menuH, 0, 0, m_menuW, m_menuH, GL_COLOR_BUFFER_BIT, GL_NEAREST);
            m_renderer->m_shownTexture = m_menuTexture;
            gputimer::mark("menu");
        }
        m_gpuFrameBegun = false;
        /* NFS_FRAME_DUMP: NFS_FRAME_DUMP_COUNT race frames in a row (90, three
         * seconds) from the NFS_FRAME_DUMP_AT'th (600: past the countdown, the
         * car on its way), each with a line of how it was drawn.  A race's
         * frame: one with a whole-picture pass, or a wet road (the menus'
         * turning car has neither). */
        static const char* dumpTo = SDL_getenv("NFS_FRAME_DUMP");
        static const int dumpAt = SDL_getenv("NFS_FRAME_DUMP_AT") ? SDL_atoi(SDL_getenv("NFS_FRAME_DUMP_AT")) : 600;
        static const int dumpCount =
            SDL_getenv("NFS_FRAME_DUMP_COUNT") ? SDL_atoi(SDL_getenv("NFS_FRAME_DUMP_COUNT")) : 90;
        static int raceFrames = 0, dumped = 0;
        if (dumpTo && (SDL_getenv("NFS_FRAME_DUMP_ALL") != nullptr || (m_sceneDrawn && (m_postDone || m_traceWetness > 0.0f)))
            && dumped < dumpCount && ++raceFrames >= dumpAt)
        {
            glBindFramebuffer(GL_FRAMEBUFFER, m_framebuffer);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, m_renderer->m_texture, 0);
            dumpFrame(dumpTo, dumped, frameW, frameH);
            SDL_Log("[FRAME] %05d: %d draws, wetness %.2f, wet %d, reflection taken at the HUD %d, post %d, "
                    "after the scene: %s",
                    dumped, m_traceDraws, double(m_traceWetness), int(m_traceWet), int(m_reflectionTaken && m_hudBegun),
                    int(m_postDone), m_traceKinds.c_str());
            ++dumped;
        }
        // The race's picture sharpened on its way to the window (NFS_SHARPEN), a menu's not.
        m_renderer->m_sharpen = m_postDone ? m_sharpenAmount : 0.0f;
        m_traceWet = false;
        m_traceWetness = 0.0f;
        m_reflectionTaken = false;
        m_roadDrawn = false;
        s_gpu.frameStart = 0;   // NFS_PERF_TRACE: a frame with no pass times nothing
        m_traceKinds.clear();
        m_glowsLeft.clear();
        m_traceDraws = 0;
        m_sceneDrawn = false;
        m_skyTaken = false;
        m_skyDrawn = false;
        m_postDone = false;
        m_hudBegun = false;
        m_sceneScaled = false;
        m_leafMaskHasData = false;
        glDisable(GL_SCISSOR_TEST);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glUseProgram(0);
        glBindTexture(GL_TEXTURE_2D, m_renderer->m_texture);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    });
    m_renderer->present();
    m_vertexCount = 0;
}

/* The picture is still whole in the renderer's texture until the next frame is
 * drawn; the overlay goes on the window alone, so none of it stays there. */
void ThrashRenderer::presentHeld(std::shared_ptr<const Overlay> overlay, int layer)
{
    if (layer < 0 || layer >= OverlayLayerCount)
        return;
    glthread::post(m_renderer, [this, overlay, layer]() {
        glDisable(GL_SCISSOR_TEST);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        m_renderer->m_sharpen = m_sharpenAmount;   // as a race's frame has it (swap)
        m_renderer->m_overWindow = [this, overlay, layer](int x, int y, int w, int h) {
            std::array<std::shared_ptr<const Overlay>, OverlayLayerCount> one;
            one[std::size_t(layer)] = overlay;
            const int window[2] = { x, y };
            drawOverlays(one, w, h, window);
        };
    });
    m_renderer->present();
}

/* No atlas to run out of: GL memory is the only limit. */
void ThrashRenderer::atlasFreeSpace(x86::reg32& texels, x86::reg32& wholeTiles, x86::reg32& total) const
{
    total = 4096 * 4096;
    texels = total;
    wholeTiles = 256;
}

/* What a texture takes of the Voodoo's texture memory: GlideRenderer's value,
 * so THRASH_talloc lays its addresses out as before -- each address is the
 * key of one texture here. */
x86::reg32 ThrashRenderer::getTextureMemSize(x86::reg32, x86::reg32, TextureFormat)
{
    return sizeof(void*);
}

void ThrashRenderer::setZWrite(bool enable)
{
    if (enable != m_zBuffer)
    {
        flush();
        if (!enable)
            flushModels();
        m_zBuffer = enable;
    }
}

void ThrashRenderer::setZTest(bool enable)
{
    if (enable != m_zTest)
    {
        flush();
        if (!enable)
            flushModels();
        m_zTest = enable;
    }
}

void ThrashRenderer::setDepthAlways(bool always)
{
    if (always != m_depthAlways)
    {
        flush();
        if (always)
            flushModels();
        m_depthAlways = always;
    }
}

void ThrashRenderer::setAlphaBlendDst(AlphaBlend method)
{
    if (m_alphaBlend != (method == AB_1mSrcAlpha))
    {
        flush();
        if (method != AB_1mSrcAlpha)
            flushModels();
        m_alphaBlend = method == AB_1mSrcAlpha;
    }
}

// The target holds eight bits a channel: nothing to dither.
void ThrashRenderer::setDither(bool)
{
}

void ThrashRenderer::setCullMode(x86::reg32 mode)
{
    const bool enable = mode != 0;
    if (enable != m_cull || mode != m_cullMode)
    {
        flush();
        m_cull = enable;
        m_cullMode = mode;
    }
}

void ThrashRenderer::setChromakeyMode(bool enable)
{
    if (enable != m_chromaKey)
    {
        flush();
        m_chromaKey = enable;
    }
}

void ThrashRenderer::setCarSurface(bool car)
{
    if (car != m_carSurface)
    {
        flush();
        m_carSurface = car;
    }
}

void ThrashRenderer::setCarPaint(int paint)
{
    if (paint != m_carPaint)
    {
        flush();
        m_carPaint = paint;
    }
}

void ThrashRenderer::setCarVinyl(int pattern)
{
    if (pattern != m_carVinyl)
    {
        flush();
        m_carVinyl = pattern;
    }
}

void ThrashRenderer::setVinylStyle(int pattern, float r, float g, float b, bool customColor, bool symmetry)
{
    if (!m_vinylsEnabled)
        return;
    if (pattern != m_vinylPattern || symmetry != m_vinylSymmetry || customColor != m_vinylCustomColor
        || m_vinylColor[0] != r || m_vinylColor[1] != g || m_vinylColor[2] != b)
    {
        flush();
        m_vinylPattern = pattern;
        m_vinylSymmetry = symmetry;
        m_vinylCustomColor = customColor;
        m_vinylColor[0] = r;
        m_vinylColor[1] = g;
        m_vinylColor[2] = b;
    }
}

void ThrashRenderer::setVinylLayers(const ThrashVinylLayer* layers, int count)
{
    if (!m_vinylsEnabled)
        return;
    const int n = std::clamp(count, 0, kMaxThrashVinylLayers + 1);
    bool changed = (n != m_vinylLayerCount);
    if (!changed && n > 0 && std::memcmp(m_vinylLayers.data(), layers, std::size_t(n) * sizeof(ThrashVinylLayer)) != 0)
        changed = true;
    if (changed)
    {
        flush();
        m_vinylLayerCount = n;
        m_vinylLayers.resize(std::size_t(n));
        if (n > 0)
            std::memcpy(m_vinylLayers.data(), layers, std::size_t(n) * sizeof(ThrashVinylLayer));
        m_vinylLayerSetDirty = true;
    }
}

void ThrashRenderer::setPendingPaintMask(x86::reg32 tmuAddress, x86::reg32 size, std::vector<x86::reg8>&& rg)
{
    if (!m_vinylsEnabled || size == 0 || rg.size() != std::size_t(size) * size * 2)
        return;
    m_pendingMaskAddress = tmuAddress;
    m_pendingMaskSize = size;
    m_pendingMaskRG = std::move(rg);
}

void ThrashRenderer::setPendingSkin(x86::reg32 tmuAddress, x86::reg32 side, std::vector<x86::reg8>&& rgba)
{
    if (side == 0 || rgba.size() != std::size_t(side) * side * 4)
        return;
    m_pendingSkinAddress = tmuAddress;
    m_pendingSkinSide = side;
    m_pendingSkinRGBA = std::move(rgba);
}

/* Each batch is drawn with one sampler: a change ends the batch. */
void ThrashRenderer::setTexClampMode(bool wrapS, bool wrapT)
{
    if (wrapS != m_wrapS || wrapT != m_wrapT)
    {
        flush();
        m_wrapS = wrapS;
        m_wrapT = wrapT;
    }
}

void ThrashRenderer::setChromakeyValue(x86::reg32 color)
{
    /* Each of the game's pictures is cut out by its own colour -- the weather's
     * drops by their green, a cut-out's by black -- and the triangles already
     * queued were to be cut by the one in force as they came: a change ends the
     * batch. */
    if (color != m_chromaKeyColor)
    {
        flush();
        m_chromaKeyColor = color;
        /* NFS_CHROMA_TRACE: each colour the game's pictures are cut out by, once
         * -- the weather's drops are 565 with a green key round them, so more
         * than one is in use in a frame. */
        static const bool traced = SDL_getenv("NFS_CHROMA_TRACE") != nullptr;
        static x86::reg32 seen[8] = {};
        static int count = 0;
        if (traced)
        {
            bool known = false;
            for (int k = 0; k < count; ++k)
                known = known || seen[k] == color;
            if (!known && count < 8)
            {
                seen[count++] = color;
                SDL_Log("[CHROMA] keyed out: 0x%08x (%u,%u,%u)", color, color >> 16 & 0xff, color >> 8 & 0xff,
                        color & 0xff);
            }
        }
    }
}

void ThrashRenderer::setClipWindow(x86::reg32 minX, x86::reg32 minY, x86::reg32 maxX, x86::reg32 maxY)
{
    if (minX != m_clipMinX || minY != m_clipMinY || maxX != m_clipMaxX || maxY != m_clipMaxY)
    {
        flush();
        flushModels();
        m_clipMinX = minX;
        m_clipMinY = minY;
        m_clipMaxX = maxX;
        m_clipMaxY = maxY;
    }
}

void ThrashRenderer::setGamma(float correction)
{
    if (correction != m_gamma)
    {
        flush();
        flushModels();
        m_gamma = correction;
    }
}

void ThrashRenderer::setColorFactor(float colorFactor)
{
    m_colorFactor = colorFactor;
}

void ThrashRenderer::setAlphaFactor(float alphaFactor)
{
    m_alphaFactor = alphaFactor;
}

// Read as each triangle is taken (see GlideRenderer::setFogMode).
void ThrashRenderer::setFogMode(x86::reg32 mode)
{
    if (m_modelGroupStart < m_modelInstances.size() && (mode & 0x3) != 0x2)
    {
        flush();
        flushModels();
    }
    m_fogMode = mode;
}

void ThrashRenderer::setFogColor(x86::reg32 color)
{
    const float r = float((color >> 16) & 0xff) / 255.f;
    const float g = float((color >> 8) & 0xff) / 255.f;
    const float b = float(color & 0xff) / 255.f;
    if (r != m_fogColor[0] || g != m_fogColor[1] || b != m_fogColor[2])
    {
        flush();
        flushModels();
        m_fogColor[0] = r;
        m_fogColor[1] = g;
        m_fogColor[2] = b;
    }
}

// A repeat of the table in force changes nothing (see GlideRenderer::setFogTable).
void ThrashRenderer::setFogTable(const x86::reg8* table)
{
    if (m_fogTableValid && std::memcmp(table, m_fogTableRaw, sizeof m_fogTableRaw) == 0)
        return;
    ++GlideRenderer::counters().fogTables;
    flush();
    flushModels();
    std::memcpy(m_fogTableRaw, table, sizeof m_fogTableRaw);
    m_fogTableValid = true;
    std::array<float, 64> factors;
    for (int i = 0; i < 64; ++i)
        factors[i] = float(table[i]) / 255.f;
    m_fogTables.push_back(factors);
    m_fogTableIndex = int(m_fogTables.size()) - 1;
}

void ThrashRenderer::setAlphaTestRef(x86::reg32 value)
{
    const float ref = float(value & 0xff) / 255.f;
    if (ref != m_alphaTestRef)
    {
        flush();
        m_alphaTestRef = ref;
    }
}

/* The texture downloaded to this address, or the one-texel one downloaded to 0
 * when the window opened, for an address nothing was downloaded to. */
void ThrashRenderer::setTexture(x86::reg32, x86::reg32 address)
{
    auto found = m_textures.find(address);
    if (found == m_textures.end())
        found = m_textures.find(0);
    if (found == m_textures.end())
        return;
    m_textureSkid = found->second.skid;
    if (found->second.index != m_texture)
    {
        flush();
        m_texture = found->second.index;
        m_textureLevels = found->second.levels;
        m_textureFormat = found->second.format;
        m_textureShadow = found->second.shadow;
        m_textureLight = found->second.light;
        m_textureWetStreak = found->second.wetStreak;
        m_texturePool = found->second.pool;
        m_textureSign = found->second.sign;
        m_textureGlass = found->second.glass;
        m_textureWater = found->second.water;
        m_textureLeaves = found->second.leaves;
        m_textureHasPaintMask = found->second.hasPaintMask;
        m_textureBodyLuma = found->second.bodyLuma;
    }
    m_textureModel = found->second.model;
    found->second.useStamp = m_renderStamp;
}

/* The game's texels as they are, every level it supplies: 565 and 4444 in
 * formats of their own (4444 with its channels put right by the texture's
 * swizzle), 8888 as bytes swizzled from B, G, R, A, and only 1555 turned
 * round a bit into OpenGL's 5551.  GlideRenderer widened every one of them to
 * RGBA8 on the CPU first.  The GL thread gives the texture storage of that
 * size, levels and format, or keeps what it had when they are the same. */
/* Port: three of the game's effect pictures (gamedata/render/pc/sfx.fsh),
 * made softer as they are uploaded.  Found by their texels, as the full-colour
 * 32-bit pictures arrive (a 16-bit one, NFS_TEXTURES32=0, is left as it is):
 *
 * - "glw2", the headlights' pool the projected headlights lay on the road:
 *   bright to within a few texels of its square's edge, so the lit road ended
 *   in a hard-edged box.  It now fades to nothing towards the edges, its reach
 *   down the road unchanged.
 * - "glw4", the lights' streak on a wet road: the same, at its sides.
 * - "shad", a car's shadow: opaque to three texels of its edge.  Its alpha now
 *   falls off over the outer third of each side, round at the corners.
 * - "glw0" and "glw3", the glow of a lamp -- head and tail lights, the
 *   street's lamps: a star of hard spikes round a white dot.  Now (NFS_LIGHT_GLOW)
 *   a soft round glow, a bright core in a wide falloff with a trace of the
 *   spikes left in it, its light in a hot core and a slow falloff.  And the
 *   textures are marked, for the light layer (initPost).
 *
 * Texels as setTextureData holds an 8888 one: B, G, R, A. */
enum class SoftenedPicture { None, Pool, Streak, Shadow, Glow };

static std::uint32_t texelHash(const x86::reg8* data, std::size_t bytes)
{
    std::uint32_t hash = 0x811c9dc5u;
    for (std::size_t i = 0; i < bytes; ++i)
        hash = (hash ^ data[i]) * 0x01000193u;
    return hash;
}

/* NFS_LIGHT_GLOW: the lamps' glow made soft and given a halo, how much of it
 * (1 by default; 0 or off for the game's star); NFS_LIGHT_TRAILS: how long the
 * lamps' trails at speed (1 by default; 0 or off for none). */
static float lightSetting(const char* name, float otherwise)
{
    const char* value = SDL_getenv(name);
    if (!value || !*value || SDL_strcasecmp(value, "on") == 0)
        return otherwise;
    if (SDL_strcmp(value, "0") == 0 || SDL_strcasecmp(value, "off") == 0)
        return 0.0f;
    const float parsed = float(SDL_atof(value));
    return parsed > 0.0f ? SDL_min(parsed, 3.0f) : otherwise;
}

static float lightGlowSetting()
{
    static const float setting = lightSetting("NFS_LIGHT_GLOW", 1.0f);
    return setting;
}

static float lightTrailSetting()
{
    static const float setting = lightSetting("NFS_LIGHT_TRAILS", 1.0f);
    return setting;
}

// NFS_SOFT_EFFECTS=0 leaves the three as the game has them.
static bool softenEffects()
{
    static const bool on = [] {
        const char* value = SDL_getenv("NFS_SOFT_EFFECTS");
        return !(value && SDL_strcmp(value, "0") == 0);
    }();
    return on;
}

// The game's 4444 light on a wet road (the upload's own texels).
constexpr x86::reg32 kWetLightSize = 64;
constexpr std::uint32_t kWetLightHash = 0xc4bb8dc1u;

static SoftenedPicture recognise(const std::vector<x86::reg8>& texels, x86::reg32 size)
{
    if (size == 128 && texelHash(texels.data(), 128 * 128 * 4) == 0x617d2d72u)
        return SoftenedPicture::Pool;
    if (size == 64 && texelHash(texels.data(), 64 * 64 * 4) == 0xa072609fu)
        return SoftenedPicture::Streak;
    if (size == 32 && texelHash(texels.data(), 32 * 32 * 4) == 0x3da5cb05u)
        return SoftenedPicture::Shadow;
    if ((size == 64 && texelHash(texels.data(), 64 * 64 * 4) == 0xfe572da0u)
        || (size == 32 && texelHash(texels.data(), 32 * 32 * 4) == 0xe0a827c2u))
        return SoftenedPicture::Glow;
    return SoftenedPicture::None;
}

static float smoothStep(float edge0, float edge1, float x)
{
    const float t = std::min(1.0f, std::max(0.0f, (x - edge0) / (edge1 - edge0)));
    return t * t * (3.0f - 2.0f * t);
}

/* A lamp's glow made round: grey, its alpha the same as its grey (as the
 * game's is), so that what it adds is the square of a texel.  That, the light
 * it adds, is a hot core in a wide, slow falloff, gone before the circle's
 * edge -- the texel its square root -- with `spikes` of the original's star
 * left in.  Every level the game supplied is made again from the first. */
static void softenGlow(std::vector<x86::reg8>& texels, x86::reg32 size, x86::reg32 levels, float spikes)
{
    for (x86::reg32 y = 0; y < size; ++y)
        for (x86::reg32 x = 0; x < size; ++x)
        {
            x86::reg8* t = &texels[(std::size_t(y) * size + x) * 4];
            const float px = (float(x) + 0.5f) / float(size) * 2.0f - 1.0f;
            const float py = (float(y) + 0.5f) / float(size) * 2.0f - 1.0f;
            const float r = std::sqrt(px * px + py * py);
            const float light = (0.5f * std::exp(-(r / 0.10f) * (r / 0.10f)) + 0.5f * std::exp(-std::pow(r / 0.38f, 1.2f)))
                                * (1.0f - smoothStep(0.55f, 1.0f, r));
            const float soft = std::sqrt(std::min(1.0f, 1.25f * light)) * 255.0f;
            for (int c = 0; c < 4; ++c)
                t[c] = x86::reg8(std::lround(std::min(255.0f, soft * (1.0f - spikes) + float(t[c]) * spikes)));
        }
    // The smaller levels, each the average of four of the one above.
    std::size_t from = 0;
    for (x86::reg32 at = size, level = 1; level < levels && at > 1; at >>= 1, ++level)
    {
        const std::size_t to = from + std::size_t(at) * at * 4;
        const x86::reg32 half = at / 2;
        for (x86::reg32 y = 0; y < half; ++y)
            for (x86::reg32 x = 0; x < half; ++x)
                for (int c = 0; c < 4; ++c)
                {
                    auto texel = [&](x86::reg32 tx, x86::reg32 ty) {
                        return int(texels[from + (std::size_t(ty) * at + tx) * 4 + c]);
                    };
                    const int sum = texel(2 * x, 2 * y) + texel(2 * x + 1, 2 * y) + texel(2 * x, 2 * y + 1)
                                    + texel(2 * x + 1, 2 * y + 1);
                    texels[to + (std::size_t(y) * half + x) * 4 + c] = x86::reg8((sum + 2) / 4);
                }
        from = to;
    }
}

/* Each smaller level the game supplied, again from the first: the average of
 * four of the one above (the GPU draws a picture seen small from these). */
static void rebuildLevels(std::vector<x86::reg8>& texels, x86::reg32 size, x86::reg32 levels)
{
    std::size_t from = 0;
    for (x86::reg32 at = size, level = 1; level < levels && at > 1; at >>= 1, ++level)
    {
        const std::size_t to = from + std::size_t(at) * at * 4;
        const x86::reg32 half = at / 2;
        if (to + std::size_t(half) * half * 4 > texels.size())
            return;
        for (x86::reg32 y = 0; y < half; ++y)
            for (x86::reg32 x = 0; x < half; ++x)
                for (int c = 0; c < 4; ++c)
                {
                    auto texel = [&](x86::reg32 tx, x86::reg32 ty) {
                        return int(texels[from + (std::size_t(ty) * at + tx) * 4 + c]);
                    };
                    const int sum = texel(2 * x, 2 * y) + texel(2 * x + 1, 2 * y) + texel(2 * x, 2 * y + 1)
                                    + texel(2 * x + 1, 2 * y + 1);
                    texels[to + (std::size_t(y) * half + x) * 4 + c] = x86::reg8((sum + 2) / 4);
                }
        from = to;
    }
}

/* The headlights' pool (glw2) is the two lamps' hot spots in a wide glow:
 * laid on the road they were two narrow, brighter beams inside the pool.
 * Blurred (three passes of a box kPoolBlur texels wide each way, as near a
 * Gaussian as needed) the pool keeps its shape and its brightness overall and
 * loses the beams; the edge fade follows. */
constexpr int kPoolBlur = 13;

static void blurPool(std::vector<x86::reg8>& texels, x86::reg32 size)
{
    const int n = int(size);
    std::vector<float> a(std::size_t(n) * n * 4), b(a.size());
    for (std::size_t i = 0; i < a.size(); ++i)
        a[i] = float(texels[i]);
    auto pass = [&](const std::vector<float>& from, std::vector<float>& to, bool across) {
        const int r = kPoolBlur / 2;
        for (int y = 0; y < n; ++y)
            for (int x = 0; x < n; ++x)
                for (int c = 0; c < 4; ++c)
                {
                    float sum = 0.0f;
                    for (int k = -r; k <= r; ++k)
                    {
                        const int sx = across ? std::clamp(x + k, 0, n - 1) : x;
                        const int sy = across ? y : std::clamp(y + k, 0, n - 1);
                        sum += from[(std::size_t(sy) * n + sx) * 4 + c];
                    }
                    to[(std::size_t(y) * n + x) * 4 + c] = sum / float(2 * r + 1);
                }
    };
    for (int round = 0; round < 3; ++round)
    {
        pass(a, b, true);
        pass(b, a, false);
    }
    for (std::size_t i = 0; i < a.size(); ++i)
        texels[i] = x86::reg8(std::lround(std::min(255.0f, a[i])));
}

static void soften(std::vector<x86::reg8>& texels, x86::reg32 size, x86::reg32 levels, SoftenedPicture picture)
{
    if (picture == SoftenedPicture::Glow)
    {
        softenGlow(texels, size, levels, 0.12f);
        return;
    }
    if (picture == SoftenedPicture::Pool)
        blurPool(texels, size);
    for (x86::reg32 y = 0; y < size; ++y)
        for (x86::reg32 x = 0; x < size; ++x)
        {
            // -1 to 1 across the picture, at the texels' centres.
            const float px = (float(x) + 0.5f) / float(size) * 2.0f - 1.0f;
            const float py = (float(y) + 0.5f) / float(size) * 2.0f - 1.0f;
            x86::reg8* t = &texels[(std::size_t(y) * size + x) * 4];
            if (picture == SoftenedPicture::Shadow)
            {
                /* A car's shadow: a soft **ellipse** in the middle of the
                 * picture, gone before the square's edge.  It was a rounded
                 * square until 2026-11-17 -- the picture is opaque to within
                 * three texels of its edge, and a squircle of it, however soft
                 * the rim, is still a square on the road: a turned, dark,
                 * translucent square the size of a car, which on a bright road
                 * reads as a rectangle of opaque paint rather than a shadow
                 * (TODOs.md).  The corners of the picture are cut away by the
                 * radius, so no angle of the quad can show one. */
                /* 2026-11-17 again: an ellipse gone by 0.55 of the radius left
                 * the cars all but without shadows -- the car stands over the
                 * whole of what was dark, and only its faint rim showed beside
                 * it.  So a rounder rectangle (a superellipse, kShadowRound),
                 * dark out to kShadowSolid of the way and gone at the edge's
                 * middle, its corners still cut away. */
                const float r = std::cbrt(std::pow(std::fabs(px), kShadowRound) + std::pow(std::fabs(py), kShadowRound));
                const float alpha = 1.0f - smoothStep(kShadowSolid, 1.0f, r);
                t[3] = x86::reg8(std::lround(255.0f * kShadowDarkness * alpha));
                continue;
            }
            // The pool and the streak: dimmed to nothing at the edge, the
            // pool across its sides and far end, the streak at its sides.
            const float across = std::fabs(px);
            const float along = picture == SoftenedPicture::Pool ? std::fabs(py) : 0.0f;
            const float fade = (1.0f - smoothStep(0.55f, 0.98f, across)) * (1.0f - smoothStep(0.6f, 0.98f, along));
            for (int c = 0; c < 4; ++c)
                t[c] = x86::reg8(std::lround(float(t[c]) * fade));
        }
    if (picture == SoftenedPicture::Pool)
        rebuildLevels(texels, size, levels);
}

static void decodeTexel(const x86::reg8* p, TextureFormat format, float (&out)[4]);   // below

/* Hashes from an NFS_SIGNS_ADD or NFS_SIGNS_NOT: hexadecimal, comma-separated. */
static std::vector<std::uint32_t> signHashes(const char* name)
{
    std::vector<std::uint32_t> hashes;
    const char* text = SDL_getenv(name);
    while (text && *text)
    {
        char* end = nullptr;
        const unsigned long value = SDL_strtoul(text, &end, 16);
        if (end == text)
            ++text;
        else
        {
            hashes.push_back(std::uint32_t(value));
            text = end;
        }
    }
    return hashes;
}

/* Whether a picture is a road sign (the signs namespace above), by its top
 * level's texels as upload() keeps them. */
static bool recogniseSign(const std::vector<x86::reg8>& texels, x86::reg32 size, TextureFormat format)
{
    static const std::vector<std::uint32_t> s_add = signHashes("NFS_SIGNS_ADD");
    static const std::vector<std::uint32_t> s_not = signHashes("NFS_SIGNS_NOT");
    static const int s_trace = [] {
        const char* text = SDL_getenv("NFS_SIGN_TRACE");
        return text && *text ? SDL_max(1, SDL_atoi(text)) : 0;
    }();
    if (size < signs::kLeastSize)
        return false;
    const x86::reg32 texelBytes = format == TF_ARGB_8888 ? 4 : 2;
    const std::size_t count = std::size_t(size) * size;
    if (texels.size() < count * texelBytes)
        return false;
    std::size_t opaque = 0, yellow = 0, black = 0, fire = 0, white = 0, colourful = 0;
    for (std::size_t i = 0; i < count; ++i)
    {
        float t[4];
        decodeTexel(&texels[i * texelBytes], format, t);
        if (t[3] < 0.5f)
            continue;
        ++opaque;
        const int r = int(t[0] * 255.0f + 0.5f), g = int(t[1] * 255.0f + 0.5f), b = int(t[2] * 255.0f + 0.5f);
        const int most = SDL_max(r, SDL_max(g, b)), least = SDL_min(r, SDL_min(g, b));
        if (most < signs::kDark)
        {
            ++black;
            continue;
        }
        if (least > signs::kWhite && most - least < signs::kWhiteSpread)
        {
            ++white;
            continue;
        }
        colourful += most - least > signs::kColourful ? 1 : 0;
        yellow += r > signs::kYellowRed && g > signs::kYellowGreen && b < signs::kYellowBlue
                  && r - b > signs::kYellowRedOverBlue && g - b > signs::kYellowGreenOverBlue;
        fire += r > signs::kFireRed && g < signs::kFireGreen && r - g > signs::kFireRedOverGreen;
    }
    if (float(opaque) < signs::kOpaque * float(count))
        return false;
    const float n = float(opaque);
    const std::uint32_t hash = texelHash(texels.data(), count * texelBytes);
    const bool listedNot = std::find(s_not.begin(), s_not.end(), hash) != s_not.end();
    const bool listedAdd = std::find(s_add.begin(), s_add.end(), hash) != s_add.end();
    const bool yellowSign = float(yellow) >= signs::kYellow * n && float(black) >= signs::kBlack * n
                            && float(fire) <= signs::kFire * n;
    const bool sign = !listedNot && (yellowSign || listedAdd);
    if (s_trace && (sign || listedNot))
        SDL_Log("[SIGN] %08x, %ux%u (format %d): %s%s", unsigned(hash), unsigned(size), unsigned(size), int(format),
                sign ? "a sign" : "left out (NFS_SIGNS_NOT)", listedAdd ? " (NFS_SIGNS_ADD)" : "");
    else if (s_trace >= 2 && float(white) >= signs::kMaybeWhite * n && float(black) >= signs::kMaybeBlack * n
             && float(colourful) <= signs::kMaybeColourful * n)
        SDL_Log("[SIGN] %08x, %ux%u (format %d): white and black, maybe a sign (NFS_SIGNS_ADD to make it one)",
                unsigned(hash), unsigned(size), unsigned(size), int(format));
    return sign;
}

/* Texture packs (NFS_TEXTURE_PACK, NFS_TEXTURE_PACK_DUMP): a picture of the
 * game's put in place of one it uploads.
 *
 * Each of the game's pictures is known by its size and a hash of its full-size
 * level as the game hands it over (FNV-1a over its texels, texelHash), written
 * <side>_<hash>.png -- "64_1a2b3c4d.png".  NFS_TEXTURE_PACK_DUMP=DIR writes
 * every picture the game uploads there under that name, once (a PNG, RGBA);
 * NFS_TEXTURE_PACK=DIR (by default gamedata/texturepack/, where
 * tools/texture_pack.py writes, `off`
 * for none) holds the pictures to use in their place: a square PNG of any
 * power of two up to kMostSide, which is uploaded as it is -- RGBA, every
 * level made by the GPU -- in place of the game's, so a 64 x 64 road can be a
 * 1024 x 1024 one.  The game's texture coordinates run over the whole picture
 * whatever its size (the shader's uv is the game's over 256), so nothing else
 * changes.  The game's own picture is still what the port's recognisers look
 * at (signs, shadows, lamps).  tools/texture_pack.py makes a pack. */
namespace texturepack
{
constexpr int kMostSide = 4096;

/* The game's own water (NFS_WATER), and which kind of it each picture is. */
struct WaterPicture
{
    const char* name;
    int kind;
};
constexpr WaterPicture kWaterPictures[] = {
    // Hometown's and Country Woods' creek, Redrock Ridge's and Lost Canyons' river, Rocky Pass's: four pictures each
    { "64_46b7b2e2.png", water::Stream }, { "64_d05f617c.png", water::Stream }, { "64_65813ef5.png", water::Stream },
    { "64_0683c6d7.png", water::Stream }, { "32_f22462e9.png", water::Stream }, { "32_29a34699.png", water::Stream },
    { "32_63bf2555.png", water::Stream }, { "32_3e2b8c9d.png", water::Stream }, { "32_c723559f.png", water::Stream },
    { "32_938cc7b4.png", water::Stream }, { "32_be019e51.png", water::Stream }, { "32_cf234eac.png", water::Stream },
    { "32_f623cb0a.png", water::Stream }, { "32_5dda32ad.png", water::Stream }, { "32_121edd81.png", water::Stream },
    { "32_519297b7.png", water::Stream }, { "64_dead20a9.png", water::Stream }, { "64_2a8b4ccd.png", water::Stream },
    { "64_ce75e4bd.png", water::Stream }, { "64_f5e1298e.png", water::Stream },
    // Raceway #4's, a river's picture with a bit changed (tools/build_mexican_track.py's WATERS): over sand, over the road
    { "64_4bd14100.png", water::SandStream }, { "64_c79f0417.png", water::ClearStream },
    // Atlantica's and Aquatica's waterfalls, six pictures each
    { "64_444a903b.png", water::Fall }, { "64_28b35e57.png", water::Fall }, { "64_c76b3b08.png", water::Fall },
    { "64_d89ae75d.png", water::Fall }, { "64_847e9c06.png", water::Fall }, { "64_9c3992b7.png", water::Fall },
    { "64_fd943ad9.png", water::Fall }, { "64_7c80a4d6.png", water::Fall }, { "64_4c7b389d.png", water::Fall },
    { "64_83299c23.png", water::Fall }, { "64_c0f296da.png", water::Fall }, { "64_94ae4e59.png", water::Fall },
    // Redrock Ridge's, down the canyon's wall: the sheet and the spray over it
    { "32_5ed4e215.png", water::TallFall }, { "32_33881e94.png", water::TallFall }, { "32_0e9ffb29.png", water::TallFall },
    { "32_9df58535.png", water::TallFall }, { "32_b689ed12.png", water::TallFall }, { "32_a75c22d8.png", water::TallFall },
    { "32_afe08a46.png", water::TallFall }, { "32_29912695.png", water::TallFall },
    // Raceway #3's, one picture from side to side (tools/build_desert_track.py's FALL_NAME)
    { "64_c850361a.png", water::WholeFall },
    // Atlantica's and Aquatica's walls going down into the sea
    { "32_9bee5905.png", water::Submerged }, { "64_f6016145.png", water::Submerged },
};

struct Picture
{
    int side = 0;
    std::vector<unsigned char> rgba;
};

struct Pack
{
    bool read = false;
    std::string folder, dump;
    std::unordered_set<std::string> names;                       // the pack's files, in lower case
    std::unordered_map<std::string, std::shared_ptr<Picture>> loaded;
    std::unordered_set<std::string> dumped;
    std::unordered_set<std::string> glass;                       // glass.txt: the pictures whose panes shine (u_glass)
    std::unordered_set<std::string> leaves;                      // leaves.txt: the road's pictures with fallen leaves
    std::unordered_map<std::string, int> water;                  // water.txt: lakes, and the game's own (kWaterPictures): their water::Kind
};

/* A list of the pack's (glass.txt, leaves.txt): one picture's name a line. */
void readNames(const std::string& path, std::unordered_set<std::string>& into)
{
    std::size_t length = 0;
    void* text = SDL_LoadFile(path.c_str(), &length);
    if (!text)
        return;
    std::string line;
    const char* at = static_cast<const char*>(text);
    for (std::size_t i = 0; i <= length; ++i)
    {
        const char ch = i < length ? at[i] : '\n';
        if (ch == '\n' || ch == '\r')
        {
            if (!line.empty())
                into.insert(line);
            line.clear();
        }
        else if (ch != ' ' && ch != '\t')
            line += char(SDL_tolower((unsigned char)ch));
    }
    SDL_free(text);
}

Pack& pack()
{
    static Pack p;
    if (p.read)
        return p;
    p.read = true;
    const char* folder = SDL_getenv("NFS_TEXTURE_PACK");
    if (!folder || !*folder)
        p.folder = win32::File::dataDirectory() + "gamedata/texturepack/";   // where tools/texture_pack.py writes
    else if (SDL_strcmp(folder, "0") != 0 && SDL_strcasecmp(folder, "off") != 0)
        p.folder = std::string(folder) + (folder[SDL_strlen(folder) - 1] == '/' ? "" : "/");
    if (const char* dump = SDL_getenv("NFS_TEXTURE_PACK_DUMP"))
        if (*dump)
        {
            p.dump = std::string(dump) + (dump[SDL_strlen(dump) - 1] == '/' ? "" : "/");
            SDL_CreateDirectory(p.dump.c_str());
        }
    if (!p.folder.empty())
    {
        int count = 0;
        char** files = SDL_GlobDirectory(p.folder.c_str(), "*.png", SDL_GLOB_CASEINSENSITIVE, &count);
        for (int i = 0; files && i < count; ++i)
        {
            std::string name = files[i];
            for (char& c : name)
                c = char(SDL_tolower((unsigned char)c));
            p.names.insert(name);
        }
        SDL_free(files);
        if (count > 0)
            SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[TEXPACK] %d pictures in %s", count, p.folder.c_str());
        // glass.txt: one picture's name a line, its glass shining by the angle (u_glass).
        std::size_t length = 0;
        if (void* text = SDL_LoadFile((p.folder + "glass.txt").c_str(), &length))
        {
            std::string line;
            const char* at = static_cast<const char*>(text);
            for (std::size_t i = 0; i <= length; ++i)
            {
                const char ch = i < length ? at[i] : '\n';
                if (ch == '\n' || ch == '\r')
                {
                    if (!line.empty())
                        p.glass.insert(line);
                    line.clear();
                }
                else if (ch != ' ' && ch != '\t')
                    line += char(SDL_tolower((unsigned char)ch));
            }
            SDL_free(text);
            SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[TEXPACK] %zu of them glass", p.glass.size());
        }
        // leaves.txt: the road's pictures with fallen leaves, whose leaves go over the lines.
        readNames(p.folder + "leaves.txt", p.leaves);
        if (!p.leaves.empty())
            SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[TEXPACK] %zu of them with leaves", p.leaves.size());
        // water.txt: open water (tools/build_canyon_track.py writes its own there).
        std::unordered_set<std::string> lakes;
        readNames(p.folder + "water.txt", lakes);
        for (const std::string& name : lakes)
            p.water[name] = water::Lake;
    }
    for (const WaterPicture& picture : kWaterPictures)
        p.water[picture.name] = picture.kind;
    return p;
}

std::string nameOf(x86::reg32 side, std::uint32_t hash)
{
    char name[32];
    SDL_snprintf(name, sizeof name, "%u_%08x.png", unsigned(side), unsigned(hash));
    return name;
}

/* The full-size level as RGBA, from the game's own format. */
std::vector<unsigned char> rgbaOf(const x86::reg8* data, x86::reg32 side, TextureFormat format)
{
    std::vector<unsigned char> out(std::size_t(side) * side * 4);
    for (std::size_t i = 0; i < std::size_t(side) * side; ++i)
    {
        unsigned char* o = &out[i * 4];
        if (format == TF_ARGB_8888)
        {
            o[0] = data[i * 4 + 2]; o[1] = data[i * 4 + 1]; o[2] = data[i * 4]; o[3] = data[i * 4 + 3];
            continue;
        }
        const unsigned v = unsigned(data[i * 2]) | unsigned(data[i * 2 + 1]) << 8;
        if (format == TF_RGB_565)
        {
            o[0] = (unsigned char)((v >> 11 & 31) * 255 / 31); o[1] = (unsigned char)((v >> 5 & 63) * 255 / 63);
            o[2] = (unsigned char)((v & 31) * 255 / 31); o[3] = 255;
        }
        else if (format == TF_ARGB_1555)
        {
            o[0] = (unsigned char)((v >> 10 & 31) * 255 / 31); o[1] = (unsigned char)((v >> 5 & 31) * 255 / 31);
            o[2] = (unsigned char)((v & 31) * 255 / 31); o[3] = (v & 0x8000) ? 255 : 0;
        }
        else
        {
            o[0] = (unsigned char)((v >> 8 & 15) * 17); o[1] = (unsigned char)((v >> 4 & 15) * 17);
            o[2] = (unsigned char)((v & 15) * 17); o[3] = (unsigned char)((v >> 12 & 15) * 17);
        }
    }
    return out;
}

void dump(Pack& p, const x86::reg8* data, x86::reg32 side, TextureFormat format, const std::string& name)
{
    if (p.dump.empty() || !p.dumped.insert(name).second)
        return;
    std::vector<unsigned char> rgba = rgbaOf(data, side, format);
    SDL_Surface* surface = SDL_CreateSurfaceFrom(int(side), int(side), SDL_PIXELFORMAT_ABGR8888, rgba.data(), int(side) * 4);
    if (!surface)
        return;
    const std::string path = p.dump + name;
    if (!SDL_SavePNG(surface, path.c_str()))
        SDL_Log("[TEXPACK] cannot write %s: %s", path.c_str(), SDL_GetError());
    SDL_DestroySurface(surface);
}

/* The pack's picture for this name, loaded once; null for none (or one that
 * is not a square power of two up to kMostSide). */
std::shared_ptr<Picture> find(Pack& p, const std::string& name)
{
    if (p.folder.empty() || !p.names.count(name))
        return nullptr;
    auto at = p.loaded.find(name);
    if (at != p.loaded.end())
        return at->second;
    std::shared_ptr<Picture> picture;
    const std::string path = p.folder + name;
    if (SDL_Surface* loaded = SDL_LoadPNG(path.c_str()))
    {
        SDL_Surface* rgba = SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_ABGR8888);
        SDL_DestroySurface(loaded);
        const int side = rgba ? rgba->w : 0;
        if (rgba && rgba->w == rgba->h && side >= 1 && side <= kMostSide && (side & (side - 1)) == 0)
        {
            picture = std::make_shared<Picture>();
            picture->side = side;
            picture->rgba.resize(std::size_t(side) * side * 4);
            for (int y = 0; y < side; ++y)
                std::memcpy(&picture->rgba[std::size_t(y) * side * 4],
                            static_cast<const unsigned char*>(rgba->pixels) + std::size_t(y) * rgba->pitch,
                            std::size_t(side) * 4);
        }
        else
            SDL_Log("[TEXPACK] %s is not a square power of two up to %d: left out", path.c_str(), kMostSide);
        if (rgba)
            SDL_DestroySurface(rgba);
    }
    else
        SDL_Log("[TEXPACK] cannot read %s: %s", path.c_str(), SDL_GetError());
    p.loaded[name] = picture;
    return picture;
}
}  // namespace texturepack

void ThrashRenderer::replaceTextureRGBA(x86::reg32 tmuAddress, int side, const std::vector<x86::reg8>& rgba)
{
    if (side <= 0 || rgba.size() != std::size_t(side) * std::size_t(side) * 4)
        return;
    auto found = m_textures.find(tmuAddress);
    if (found == m_textures.end())
        return;
    Texture& texture = found->second;
    if (texture.useStamp == m_renderStamp && m_vertexCount)
        renderPending();
    texture.size = 0;   // so any future game upload to this TMU slot allocates cleanly
    texture.format = 0; // straight RGBA8, no chroma key
    if (texture.index == m_texture)
        m_textureFormat = 0;
    const x86::reg32 index = texture.index;
    auto pixels = std::make_shared<std::vector<x86::reg8>>(rgba);
    glthread::post(m_renderer, [this, index, side, pixels]() {
        if (index >= m_glTextures.size())
            m_glTextures.resize(index + 1, 0);
        GLuint& name = m_glTextures[index];
        if (name)
            glDeleteTextures(1, &name);
        glGenTextures(1, &name);
        glBindTexture(GL_TEXTURE_2D, name);
        GLsizei levels = 1;
        for (int at = side; at > 1; at >>= 1)
            ++levels;
        glTexStorage2D(GL_TEXTURE_2D, levels, GL_RGBA8, side, side);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, side, side, GL_RGBA, GL_UNSIGNED_BYTE, pixels->data());
        glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
        glGenerateMipmap(GL_TEXTURE_2D);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    });
}

void ThrashRenderer::setTextureData(x86::reg32 tmu, x86::reg32 address, const void* data, x86::reg32 largeMipmap,
                                    x86::reg32 smallMipmap, TextureFormat format)
{
    if (!perfTraced())
    {
        uploadTexture(tmu, address, data, largeMipmap, smallMipmap, format);
        return;
    }
    const Uint64 began = SDL_GetTicksNS();
    uploadTexture(tmu, address, data, largeMipmap, smallMipmap, format);
    ++s_uploads;
    const double side = double(256 >> largeMipmap);
    s_uploadKB += side * side * (format == TF_ARGB_8888 ? 4.0 : 2.0) / 1024.0;
    s_uploadMs += double(SDL_GetTicksNS() - began) * 1e-6;
}

void ThrashRenderer::uploadPaintMask(x86::reg32 index, x86::reg32 size, bool hasPaintMask,
                                     const std::vector<x86::reg8>& maskRG)
{
    if (hasPaintMask)
    {
        if (index >= m_glPaintMasks.size())
            m_glPaintMasks.resize(index + 1, 0);
        GLuint& mask = m_glPaintMasks[index];
        if (!mask)
            glGenTextures(1, &mask);
        glBindTexture(GL_TEXTURE_2D, mask);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RG8, GLsizei(size), GLsizei(size), 0, GL_RG, GL_UNSIGNED_BYTE,
                     maskRG.data());
        glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
        glGenerateMipmap(GL_TEXTURE_2D);
        if (const char* vt = SDL_getenv("NFS_VINYLS_TRACE"); vt && *vt && SDL_strcmp(vt, "0") != 0)
        {
            const GLenum err = glGetError();
            if (err != GL_NO_ERROR)
                SDL_LogError(SDL_LOG_CATEGORY_APPLICATION,
                             "[VINYL] GL error 0x%x uploading paintMask index=%u size=%u",
                             unsigned(err), index, size);
        }
        glBindTexture(GL_TEXTURE_2D, 0);
    }
    else if (index < m_glPaintMasks.size() && m_glPaintMasks[index])
    {
        glDeleteTextures(1, &m_glPaintMasks[index]);
        m_glPaintMasks[index] = 0;
    }
}

void ThrashRenderer::uploadTexture(x86::reg32, x86::reg32 address, const void* data, x86::reg32 largeMipmap,
                                   x86::reg32 smallMipmap, TextureFormat format)
{
    const x86::reg32 size = 256 >> largeMipmap;
    const x86::reg32 smallest = 256 >> smallMipmap;
    // A texture pack's picture in its place (texturepack, above), known by the game's own.
    texturepack::Pack& pack = texturepack::pack();
    std::shared_ptr<texturepack::Picture> packed;
    bool glass = false;
    bool leaves = false;
    int water = water::None;
    int model = -1;
    {
        const std::string name = texturepack::nameOf(
            size, texelHash(static_cast<const x86::reg8*>(data),
                            std::size_t(size) * size * (format == TF_ARGB_8888 ? 4 : 2)));
        if (!pack.folder.empty() || !pack.dump.empty())
        {
            texturepack::dump(pack, static_cast<const x86::reg8*>(data), size, format, name);
            packed = texturepack::find(pack, name);
            glass = packed && pack.glass.count(name) > 0;
            leaves = pack.leaves.count(name) > 0;
        }
        if (const auto found = pack.water.find(name); found != pack.water.end())
            water = found->second;
        // A tree drawn as a 3D model instead (thrashmodels.cpp): its picture is never seen.
        model = modelFor(name);
    }
    // A car's texture in HD (native_car_skins.cpp), painted already: over any pack's.
    if (m_pendingSkinSide != 0 && m_pendingSkinAddress == address)
    {
        packed = std::make_shared<texturepack::Picture>();
        packed->side = int(m_pendingSkinSide);
        packed->rgba = std::move(m_pendingSkinRGBA);
        glass = leaves = false;
        water = water::None;
        model = -1;
        m_pendingSkinSide = 0;
        m_pendingSkinRGBA.clear();
    }
    /* The lamps' glow comes in 16 bits too (4444, the race's own copy of
     * gamedata/render/pc's pictures): widened to 32 here, so that its softened
     * falloff (softenGlow) has the steps it needs. */
    std::vector<x86::reg8> widened;
    const bool glow16 = format == TF_ARGB_4444 && largeMipmap == smallMipmap && (size == 32 || size == 64)
                        && softenEffects() && lightGlowSetting() > 0.0f
                        && texelHash(static_cast<const x86::reg8*>(data), std::size_t(size) * size * 2)
                               == (size == 32 ? 0xedcd8669u : 0x0ddae155u);
    if (glow16)
    {
        const x86::reg8* from = static_cast<const x86::reg8*>(data);
        widened.resize(std::size_t(size) * size * 4);
        for (std::size_t i = 0; i < std::size_t(size) * size; ++i)
        {
            const unsigned texel = unsigned(from[i * 2]) | unsigned(from[i * 2 + 1]) << 8;
            widened[i * 4 + 0] = x86::reg8((texel & 15) * 17);         // B
            widened[i * 4 + 1] = x86::reg8((texel >> 4 & 15) * 17);    // G
            widened[i * 4 + 2] = x86::reg8((texel >> 8 & 15) * 17);    // R
            widened[i * 4 + 3] = x86::reg8((texel >> 12 & 15) * 17);   // A
        }
        data = widened.data();
        format = TF_ARGB_8888;
    }
    const x86::reg32 texelBytes = format == TF_ARGB_8888 ? 4 : 2;
    x86::reg32 levels = 0;
    std::size_t texels = 0;
    for (x86::reg32 at = size; at >= smallest && at; at >>= 1, ++levels)
        texels += std::size_t(at) * at;
    if (!levels)
        return;

    auto found = m_textures.find(address);
    if (found == m_textures.end())
    {
        Texture texture = { m_nextTexture++, 0, 0, 0, 0, false, false };
        found = m_textures.emplace(address, texture).first;
    }
    Texture& texture = found->second;
    texture.skid = skidPicture(data, size, format);
    /* Triangles queued with this texture are drawn before it changes: they
     * were the old picture's on the Voodoo, rasterised as they came. */
    if (texture.useStamp == m_renderStamp && m_vertexCount)
        renderPending();
    // The chroma key's comparison (keyed() in the shader) by format.
    const int kind = format == TF_RGB_565 ? 1 : format == TF_ARGB_1555 ? 2 : format == TF_ARGB_4444 ? 3 : 0;
    const bool fresh = texture.size != size || texture.levels != levels || texture.format != kind;
    texture.size = size;
    texture.levels = levels;
    texture.format = kind;
    if (texture.index == m_texture)
    {
        m_textureLevels = levels;
        m_textureFormat = kind;
    }

    std::vector<x86::reg8> copied(static_cast<const x86::reg8*>(data),
                                  static_cast<const x86::reg8*>(data) + texels * texelBytes);
    texture.shadow = false;
    texture.light = false;
    texture.wetStreak = false;
    texture.pool = false;
    if (format == TF_ARGB_8888)
    {
        const SoftenedPicture picture = glow16 ? SoftenedPicture::Glow : recognise(copied, size);
        texture.light = picture == SoftenedPicture::Glow;
        texture.wetStreak = picture == SoftenedPicture::Streak;
        texture.pool = picture == SoftenedPicture::Pool;
        texture.shadow = picture == SoftenedPicture::Shadow;
        if (softenEffects() && picture != SoftenedPicture::None
            && (picture != SoftenedPicture::Glow || lightGlowSetting() > 0.0f))
        {
            soften(copied, size, levels, picture);
            static bool said[5] = {};
            if (!said[int(picture)])
            {
                said[int(picture)] = true;
                SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION, "[GFX] softened the game's %s",
                            picture == SoftenedPicture::Pool ? "headlights' pool"
                            : picture == SoftenedPicture::Streak ? "lights' streak on a wet road"
                            : picture == SoftenedPicture::Glow ? "lamps' glow" : "car shadow");
            }
        }
    }
    /* The game's other picture of a light on a wet road: a 4444 one, drawn
     * added (red under a tail light) and blended (dark under the body) in long
     * strips from each car down to the bottom of the view -- the red and dark
     * smears behind every car in the rain by day (2026-11-17).  Known as glw4
     * is, so native_thrash.cpp leaves it out by day as well. */
    if (format == TF_ARGB_4444 && size == kWetLightSize
        && texelHash(copied.data(), std::size_t(size) * size * texelBytes) == kWetLightHash)
        texture.wetStreak = true;
    // Companion RG8 paint mask for car vinyl projection (NFS_VINYLS), captured in sub_49cd00.
    // Must run BEFORE TF_ARGB_1555 is rotated to RGB5551 below.
    bool hasPaintMask = false;
    float bodyLuma = 0.5f;
    std::vector<x86::reg8> maskRG;
    if (m_vinylsEnabled && m_pendingMaskSize == size && m_pendingMaskAddress == address
        && m_pendingMaskRG.size() == std::size_t(size) * size * 2)
    {
        if (const char* vt = SDL_getenv("NFS_VINYLS_TRACE"); vt && *vt && SDL_strcmp(vt, "0") != 0)
        {
            static int s_matched = 0;
            if (s_matched < 8)
                SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                            "[VINYL] uploadTexture MATCH #%d addr=0x%x size=%u fmt=%d",
                            s_matched, address, size, int(format));
            ++s_matched;
        }
        maskRG = std::move(m_pendingMaskRG);
        m_pendingMaskAddress = 0;
        m_pendingMaskSize = 0;
        m_pendingMaskRG.clear();
        hasPaintMask = true;
        double sum = 0.0;
        std::size_t count = 0;
        const std::size_t n = std::size_t(size) * size;
        for (std::size_t i = 0; i < n; ++i)
        {
            if (maskRG[i * 2] < 128)
                continue;
            float r = 0.0f, g = 0.0f, b = 0.0f;
            if (format == TF_ARGB_8888)
            {
                const x86::reg8* p = &copied[i * 4];
                r = p[2] / 255.0f; g = p[1] / 255.0f; b = p[0] / 255.0f;
            }
            else if (format == TF_ARGB_1555)
            {
                const unsigned v = unsigned(copied[i * 2]) | unsigned(copied[i * 2 + 1]) << 8;
                r = ((v >> 10) & 31) / 31.0f; g = ((v >> 5) & 31) / 31.0f; b = (v & 31) / 31.0f;
            }
            else if (format == TF_ARGB_4444)
            {
                const unsigned v = unsigned(copied[i * 2]) | unsigned(copied[i * 2 + 1]) << 8;
                r = ((v >> 8) & 15) / 15.0f; g = ((v >> 4) & 15) / 15.0f; b = (v & 15) / 15.0f;
            }
            else // TF_RGB_565
            {
                const unsigned v = unsigned(copied[i * 2]) | unsigned(copied[i * 2 + 1]) << 8;
                r = ((v >> 11) & 31) / 31.0f; g = ((v >> 5) & 63) / 63.0f; b = (v & 31) / 31.0f;
            }
            sum += double(0.299f * r + 0.587f * g + 0.114f * b);
            ++count;
        }
        bodyLuma = count > 0 ? float(sum / double(count)) : 0.5f;
    }
    else if (m_vinylsEnabled && m_pendingMaskAddress != 0)
    {
        if (const char* vt = SDL_getenv("NFS_VINYLS_TRACE"); vt && *vt && SDL_strcmp(vt, "0") != 0)
        {
            static int s_miss = 0;
            if (s_miss < 8)
                SDL_LogInfo(SDL_LOG_CATEGORY_APPLICATION,
                            "[VINYL] uploadTexture MISMATCH #%d addr=0x%x(want 0x%x) size=%u(want %u) rg=%zu fmt=%d",
                            s_miss, address, m_pendingMaskAddress, size, m_pendingMaskSize, m_pendingMaskRG.size(),
                            int(format));
            ++s_miss;
        }
    }
    if (texture.index == m_texture)
    {
        m_textureShadow = texture.shadow;
        m_textureLight = texture.light;
        m_textureWetStreak = texture.wetStreak;
        m_texturePool = texture.pool;
    }
    if (format == TF_ARGB_1555)
    {
        // A1 R5 G5 B5 to R5 G5 B5 A1: the alpha bit from the top to the bottom.
        for (std::size_t i = 0; i < texels; ++i)
        {
            const x86::reg16 p = x86::reg16(copied[i * 2] | copied[i * 2 + 1] << 8);
            const x86::reg16 q = x86::reg16(p << 1 | p >> 15);
            copied[i * 2] = x86::reg8(q);
            copied[i * 2 + 1] = x86::reg8(q >> 8);
        }
    }
    // A road sign (recogniseSign): the texels as upload() keeps them, 1555 turned round.
    texture.sign = recogniseSign(copied, size, format);
    texture.glass = glass;
    texture.water = water;
    texture.leaves = leaves;
    texture.model = model;
    texture.hasPaintMask = hasPaintMask;
    texture.bodyLuma = bodyLuma;
    if (texture.index == m_texture)
    {
        m_textureSign = texture.sign;
        m_textureGlass = texture.glass;
        m_textureWater = texture.water;
        m_textureLeaves = texture.leaves;
        m_textureModel = texture.model;
        m_textureHasPaintMask = texture.hasPaintMask;
        m_textureBodyLuma = texture.bodyLuma;
    }
    const x86::reg32 index = texture.index;
    if (packed)
    {
        // The pack's picture: RGBA at its own size, every level the GPU's; always a new GL texture.
        texture.size = 0;   // so the game's own, uploaded again later, makes a new one too
        glthread::post(m_renderer, [this, index, packed, size, hasPaintMask, maskRG = std::move(maskRG)]() {
            if (index >= m_glTextures.size())
                m_glTextures.resize(index + 1, 0);
            GLuint& name = m_glTextures[index];
            if (name)
                glDeleteTextures(1, &name);
            glGenTextures(1, &name);
            glBindTexture(GL_TEXTURE_2D, name);
            GLsizei levels = 1;
            for (int at = packed->side; at > 1; at >>= 1)
                ++levels;
            glTexStorage2D(GL_TEXTURE_2D, levels, GL_RGBA8, packed->side, packed->side);
            glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
            glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, packed->side, packed->side, GL_RGBA, GL_UNSIGNED_BYTE,
                            packed->rgba.data());
            glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
            glGenerateMipmap(GL_TEXTURE_2D);
            uploadPaintMask(index, size, hasPaintMask, maskRG);   // a car's vinyls
        });
        return;
    }
    glthread::post(m_renderer, [this, index, size, levels, format, fresh, copied = std::move(copied),
                                hasPaintMask, maskRG = std::move(maskRG)]() mutable {
        if (fresh && index < m_glTextures.size() && m_glTextures[index])
        {
            glDeleteTextures(1, &m_glTextures[index]);
            m_glTextures[index] = 0;
        }
        upload(index, size, levels, format, copied);
        uploadPaintMask(index, size, hasPaintMask, maskRG);
    });
}

/* The level below one of a texture's, for a texture with alpha: each texel the
 * four above it, their colours weighed by how opaque they are.  A plain average
 * (glGenerateMipmap) takes the colour of the see-through texels too, which the
 * game's art leaves black: a cut-out's smaller levels came out with a dark
 * fringe, and the smoke and sparks with dark specks where their edges passed
 * the alpha test.  Texels as upload() keeps them: 5551 (1555 turned round),
 * 4444 as A R G B, 8888 as B G R A. */
static void decodeTexel(const x86::reg8* p, TextureFormat format, float (&out)[4])
{
    if (format == TF_ARGB_8888)
    {
        out[0] = p[2] / 255.f; out[1] = p[1] / 255.f; out[2] = p[0] / 255.f; out[3] = p[3] / 255.f;
        return;
    }
    const unsigned v = unsigned(p[0] | p[1] << 8);
    if (format == TF_ARGB_1555)
    {
        out[0] = ((v >> 11) & 31) / 31.f; out[1] = ((v >> 6) & 31) / 31.f;
        out[2] = ((v >> 1) & 31) / 31.f; out[3] = float(v & 1);
    }
    else
    {
        out[3] = ((v >> 12) & 15) / 15.f; out[0] = ((v >> 8) & 15) / 15.f;
        out[1] = ((v >> 4) & 15) / 15.f; out[2] = (v & 15) / 15.f;
    }
}

static void encodeTexel(x86::reg8* p, TextureFormat format, const float (&in)[4])
{
    auto q = [](float f, float most) { return unsigned(SDL_clamp(f, 0.f, 1.f) * most + 0.5f); };
    if (format == TF_ARGB_8888)
    {
        p[2] = x86::reg8(q(in[0], 255)); p[1] = x86::reg8(q(in[1], 255));
        p[0] = x86::reg8(q(in[2], 255)); p[3] = x86::reg8(q(in[3], 255));
        return;
    }
    unsigned v;
    if (format == TF_ARGB_1555)
        v = q(in[0], 31) << 11 | q(in[1], 31) << 6 | q(in[2], 31) << 1 | (in[3] >= 0.5f ? 1u : 0u);
    else
        v = q(in[3], 15) << 12 | q(in[0], 15) << 8 | q(in[1], 15) << 4 | q(in[2], 15);
    p[0] = x86::reg8(v);
    p[1] = x86::reg8(v >> 8);
}

/* Appends to `texels` (level 0 of a size x size texture) every level below it. */
static void appendAlphaLevels(std::vector<x86::reg8>& texels, x86::reg32 size, TextureFormat format,
                              x86::reg32 texelBytes)
{
    std::size_t above = 0;
    for (x86::reg32 at = size; at > 1; at >>= 1)
    {
        const x86::reg32 below = at >> 1;
        const std::size_t start = texels.size();
        texels.resize(start + std::size_t(below) * below * texelBytes);
        for (x86::reg32 y = 0; y < below; ++y)
            for (x86::reg32 x = 0; x < below; ++x)
            {
                float sum[4] = { 0, 0, 0, 0 }, plain[3] = { 0, 0, 0 };
                for (x86::reg32 k = 0; k < 4; ++k)
                {
                    float t[4];
                    const std::size_t i = std::size_t(2 * y + (k >> 1)) * at + 2 * x + (k & 1);
                    decodeTexel(&texels[above + i * texelBytes], format, t);
                    for (int c = 0; c < 3; ++c)
                    {
                        sum[c] += t[c] * t[3];
                        plain[c] += t[c];
                    }
                    sum[3] += t[3];
                }
                float out[4];
                for (int c = 0; c < 3; ++c)
                    out[c] = sum[3] > 0.f ? sum[c] / sum[3] : plain[c] / 4.f;
                out[3] = sum[3] / 4.f;
                encodeTexel(&texels[start + (std::size_t(y) * below + x) * texelBytes], format, out);
            }
        above = start;
    }
}

void ThrashRenderer::upload(x86::reg32 index, x86::reg32 size, x86::reg32 levels, TextureFormat format,
                            std::vector<x86::reg8>& texels)
{
    GLenum internal = GL_RGBA8, layout = GL_RGBA, type = GL_UNSIGNED_BYTE;
    x86::reg32 texelBytes = 2;
    switch (format)
    {
    case TF_RGB_565:
        internal = GL_RGB565;
        layout = GL_RGB;
        type = GL_UNSIGNED_SHORT_5_6_5;
        break;
    case TF_ARGB_1555:
        internal = GL_RGB5_A1;
        type = GL_UNSIGNED_SHORT_5_5_5_1;
        break;
    case TF_ARGB_4444:
        internal = GL_RGBA4;
        type = GL_UNSIGNED_SHORT_4_4_4_4;
        break;
    default:
        texelBytes = 4;
        break;
    }
    if (index >= m_glTextures.size())
        m_glTextures.resize(index + 1, 0);
    // The levels the game left out, made below (see initGl).
    x86::reg32 storedLevels = levels;
    if (m_makeMipmaps && levels == 1)
        for (x86::reg32 at = size; at > 1; at >>= 1)
            ++storedLevels;
    GLuint& name = m_glTextures[index];
    if (!name)
    {
        glGenTextures(1, &name);
        glBindTexture(GL_TEXTURE_2D, name);
        glTexStorage2D(GL_TEXTURE_2D, GLsizei(storedLevels), internal, GLsizei(size), GLsizei(size));
        if (format == TF_ARGB_4444)
        {
            // OpenGL reads A R G B as R G B A: each channel from the next one along.
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_R, GL_GREEN);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_G, GL_BLUE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_B, GL_ALPHA);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_A, GL_RED);
        }
        else if (format == TF_ARGB_8888)
        {
            // B, G, R, A in memory: red and blue change places.
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_R, GL_BLUE);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_SWIZZLE_B, GL_RED);
        }
    }
    else
    {
        glBindTexture(GL_TEXTURE_2D, name);
    }
    // Opaque 565 through the GPU; anything with alpha weighed here.
    x86::reg32 sent = levels;
    if (storedLevels > levels && format != TF_RGB_565)
    {
        appendAlphaLevels(texels, size, format, texelBytes);
        sent = storedLevels;
    }
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    const x86::reg8* level = texels.data();
    for (x86::reg32 at = size, lod = 0; lod < sent; ++lod, at >>= 1)
    {
        glTexSubImage2D(GL_TEXTURE_2D, GLint(lod), 0, 0, GLsizei(at), GLsizei(at), layout, type, level);
        level += std::size_t(at) * at * texelBytes;
    }
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    if (storedLevels > sent)
        glGenerateMipmap(GL_TEXTURE_2D);
}

/* THRASH_treset: every texture but the window's one-texel one given up --
 * after what is queued is drawn, which may still use them. */
void ThrashRenderer::resetTextures()
{
    renderPending();
    std::vector<x86::reg32> released;
    for (auto it = m_textures.begin(); it != m_textures.end();)
    {
        if (it->first == 0)
        {
            ++it;
            continue;
        }
        released.push_back(it->second.index);
        it = m_textures.erase(it);
    }
    glthread::post(m_renderer, [this, released]() {
        for (const x86::reg32 index : released)
        {
            if (index < m_glTextures.size() && m_glTextures[index])
            {
                glDeleteTextures(1, &m_glTextures[index]);
                m_glTextures[index] = 0;
            }
            if (index < m_glPaintMasks.size() && m_glPaintMasks[index])
            {
                glDeleteTextures(1, &m_glPaintMasks[index]);
                m_glPaintMasks[index] = 0;
            }
        }
    });
}

/* Far wrapped texture coordinates brought back by whole repeats, as
 * GlideRenderer does (texCoordRebase there; NFS_TEXCOORD_REBASE=0 too). */
static bool rebaseOn()
{
    static const bool on = []() {
        const char* value = SDL_getenv("NFS_TEXCOORD_REBASE");
        return !value || SDL_strcmp(value, "0") != 0;
    }();
    return on;
}

static void rebase(float coord[3], const float oow[3])
{
    const float limit = 1024.f;
    if (!(std::fabs(coord[0]) > limit * oow[0] || std::fabs(coord[1]) > limit * oow[1]
          || std::fabs(coord[2]) > limit * oow[2]))
        return;
    if (!(oow[0] > 0.f && oow[1] > 0.f && oow[2] > 0.f))
        return;
    const double lowest = std::min(std::min(double(coord[0]) / oow[0], double(coord[1]) / oow[1]),
                                   double(coord[2]) / oow[2]);
    const double shift = std::floor(lowest / 256.0) * 256.0;
    for (int i = 0; i < 3; ++i)
        coord[i] = float(double(coord[i]) - shift * double(oow[i]));
}

void ThrashRenderer::drawTriangle(const GrVertex* a, const GrVertex* b, const GrVertex* c)
{
    auto corner = [](const GrVertex* in) {
        return Corner{ in->x, in->y, in->ooz, in->oow, in->tmuvtx[0].sow, in->tmuvtx[0].tow,
                       x86::reg32(x86::reg8(in->r)) | x86::reg32(x86::reg8(in->g)) << 8
                       | x86::reg32(x86::reg8(in->b)) << 16 | x86::reg32(x86::reg8(in->a)) << 24 };
    };
    drawCorners(corner(a), corner(b), corner(c));
}

/* The native THRASH driver's triangles come here without a GrVertex between
 * the game's vertices and this buffer (glide2x::direct::thrashRenderer). */
void ThrashRenderer::drawCorners(const Corner& a, const Corner& b, const Corner& c)
{
    ThrashVertex* out = reserveTriangle();
    const Corner* const corners[3] = { &a, &b, &c };
    for (int i = 0; i < 3; ++i)
    {
        const Corner* in = corners[i];
        out[i].x = in->x;
        out[i].y = in->y;
        out[i].z = in->ooz;
        out[i].color = in->color;
        out[i].u = in->sow;
        out[i].v = in->tow;
        out[i].oow = in->oow;
        out[i].combine[2] = 0;
        std::memset(out[i].carPos, 0, sizeof out[i].carPos);
    }
    finishTriangle(out);
}

void ThrashRenderer::finishTriangle(ThrashVertex* out)
{
    const bool fogged = (m_fogMode & 0x3) == 0x2;
    /* A view's first triangle of the world: its known field patches and the
     * world's objects first (thrashmodels.cpp), the triangle kept aside while
     * they are added. */
    if (fogged && m_models && !m_drawingModel && modelsPending())
    {
        ThrashVertex kept[3] = { out[0], out[1], out[2] };
        drawWorldExtras();
        out = reserveTriangle();
        out[0] = kept[0];
        out[1] = kept[1];
        out[2] = kept[2];
    }
    // A piece of one of the game's flat trees: its 3D model drawn there instead (thrashmodels.cpp).
    if (m_textureModel >= 0 && !m_drawingModel && drawModelFin(out))
        return;
    const x86::reg8 combine[4] = { x86::reg8(m_colorFactor != 0.f && !m_textureSkid),
                                   x86::reg8(m_alphaFactor != 0.f), 0, x86::reg8(fogged) };
    if ((m_wrapS || m_wrapT) && rebaseOn())
    {
        const float oow[3] = { out[0].oow, out[1].oow, out[2].oow };
        if (m_wrapS)
        {
            float sow[3] = { out[0].u, out[1].u, out[2].u };
            rebase(sow, oow);
            for (int i = 0; i < 3; ++i)
                out[i].u = sow[i];
        }
        if (m_wrapT)
        {
            float tow[3] = { out[0].v, out[1].v, out[2].v };
            rebase(tow, oow);
            for (int i = 0; i < 3; ++i)
                out[i].v = tow[i];
        }
    }
    for (int i = 0; i < 3; ++i)
    {
        const x86::reg8 facing = out[i].combine[2];  // the car's paint (thrashBatchVertex); 0 for the rest
        std::memcpy(out[i].combine, combine, sizeof combine);
        out[i].combine[2] = facing;
    }
    m_vertexCount += 3;
    GlideCounters& counters = GlideRenderer::counters();
    ++counters.triangles;
    if (fogged)
        ++counters.fogged;
}

}
