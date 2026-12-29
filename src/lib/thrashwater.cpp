/* Water beyond one quad's shader (TECHNICAL.md, "Water"): the two small
 * pictures the streams and the waterfalls are made of, and the open sea of
 * Atlantica and Aquatica, which the game has no polygons for -- one pass over
 * the sky, before the world is drawn over it.  The quads' own water is
 * g_fragmentShader's (thrashrenderer.cpp, u_water and u_waterKind). */
#include <SDL3/SDL.h>
#include <lib/glcompat.h>
#include <lib/glfuncs.h>
#include <lib/thrashrenderer.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace win32
{

namespace
{

namespace bed
{
constexpr int kSide = 256, kLevels = 9;
constexpr int kStones = 14;            // across the tile
constexpr int kCaustics = 7;           // the net of light's meshes across the tile
constexpr float kGap = 0.16f;          // the dark between two stones, of a stone's size
constexpr std::uint32_t kSeed = 0x2545f491u;
}

namespace flow
{
constexpr int kSide = 256, kLevels = 9;
constexpr std::uint32_t kSeed = 0x7f4a7c15u;
}

std::uint32_t hashOf(int x, int y, std::uint32_t seed)
{
    std::uint32_t h = seed ^ (std::uint32_t(x) * 0x8da6b343u) ^ (std::uint32_t(y) * 0xd8163841u);
    h ^= h >> 13;
    h *= 0x5bd1e995u;
    return h ^ (h >> 15);
}

float unitOf(std::uint32_t h) { return float(h & 0xffffffu) / float(0xffffff); }

/* The two nearest of a wrapped lattice of scattered points: how far, and which cell. */
struct Nearest
{
    float first, second;
    int x, y;
};

Nearest nearestPoint(float u, float v, int cells, std::uint32_t seed)
{
    const float px = u * float(cells), py = v * float(cells);
    const int cx = int(std::floor(px)), cy = int(std::floor(py));
    Nearest n{ 9.0f, 9.0f, 0, 0 };
    for (int j = -1; j <= 1; ++j)
        for (int i = -1; i <= 1; ++i)
        {
            const int wx = ((cx + i) % cells + cells) % cells, wy = ((cy + j) % cells + cells) % cells;
            const std::uint32_t h = hashOf(wx, wy, seed);
            const float dx = float(cx + i) + 0.15f + 0.7f * unitOf(h) - px;
            const float dy = float(cy + j) + 0.15f + 0.7f * unitOf(h * 0x9e3779b9u + 1u) - py;
            const float d = std::sqrt(dx * dx + dy * dy);
            if (d < n.first)
            {
                n.second = n.first;
                n.first = d;
                n.x = wx;
                n.y = wy;
            }
            else if (d < n.second)
                n.second = d;
        }
    return n;
}

/* Smooth noise on a wrapped lattice of `across` by `down` cells. */
float wrappedNoise(float u, float v, int across, int down, std::uint32_t seed)
{
    const float px = u * float(across), py = v * float(down);
    const int x0 = int(std::floor(px)), y0 = int(std::floor(py));
    float tx = px - float(x0), ty = py - float(y0);
    tx = tx * tx * (3.0f - 2.0f * tx);
    ty = ty * ty * (3.0f - 2.0f * ty);
    auto at = [&](int x, int y) {
        return unitOf(hashOf(((x % across) + across) % across, ((y % down) + down) % down, seed));
    };
    const float a = at(x0, y0) + (at(x0 + 1, y0) - at(x0, y0)) * tx;
    const float b = at(x0, y0 + 1) + (at(x0 + 1, y0 + 1) - at(x0, y0 + 1)) * tx;
    return a + (b - a) * ty;
}

x86::reg8 toByte(float v) { return x86::reg8(std::lround(std::clamp(v, 0.0f, 1.0f) * 255.0f)); }

float eased(float from, float to, float x)
{
    const float t = std::clamp((x - from) / (to - from), 0.0f, 1.0f);
    return t * t * (3.0f - 2.0f * t);
}

/* A stream's bed: rounded stones in sand (RGB), and the net of light the
 * waves throw on it (A). */
std::vector<x86::reg8> bedTexels()
{
    std::vector<x86::reg8> out(std::size_t(bed::kSide) * bed::kSide * 4);
    for (int y = 0; y < bed::kSide; ++y)
        for (int x = 0; x < bed::kSide; ++x)
        {
            const float u = (float(x) + 0.5f) / bed::kSide, v = (float(y) + 0.5f) / bed::kSide;
            const Nearest big = nearestPoint(u, v, bed::kStones, bed::kSeed);
            const Nearest small = nearestPoint(u, v, bed::kStones * 3, bed::kSeed + 7u);
            const float grain = wrappedNoise(u, v, 128, 128, bed::kSeed + 3u);
            const float mottle = wrappedNoise(u, v, 6, 6, bed::kSeed + 5u);
            auto stone = [&](const Nearest& n, std::uint32_t seed, float rgb[3]) {
                const std::uint32_t h = hashOf(n.x, n.y, seed);
                const float light = 0.34f + 0.24f * unitOf(h), warm = unitOf(h * 0x85ebca6bu + 3u);
                const float edge = eased(0.0f, 0.42f, n.second - n.first - bed::kGap);
                const float shade = light * (0.35f + 0.65f * edge) * (0.88f + 0.24f * grain);
                rgb[0] = shade * (0.92f + 0.24f * warm);
                rgb[1] = shade * (0.95f + 0.09f * warm);
                rgb[2] = shade * (0.98f - 0.20f * warm);
            };
            float a[3], b[3];
            stone(big, bed::kSeed + 11u, a);
            stone(small, bed::kSeed + 13u, b);
            // Not every place has a big stone: gravel shows where there is none.
            const bool here = unitOf(hashOf(big.x, big.y, bed::kSeed + 17u)) < 0.35f + 0.5f * mottle;
            const float cover = here ? eased(0.02f, 0.12f, big.second - big.first - bed::kGap * 0.6f) : 0.0f;
            x86::reg8* t = &out[(std::size_t(y) * bed::kSide + x) * 4];
            for (int k = 0; k < 3; ++k)
                t[k] = toByte(b[k] + (a[k] - b[k]) * cover);
            const Nearest net = nearestPoint(u, v, bed::kCaustics, bed::kSeed + 23u);
            const float line = 1.0f - eased(0.0f, 0.30f, net.second - net.first);
            t[3] = toByte(line * line);
        }
    return out;
}

/* Falling and foaming water: threads down the picture (R), foam's bubbles (G)
 * and a slow mottle (B). */
std::vector<x86::reg8> flowTexels()
{
    std::vector<x86::reg8> out(std::size_t(flow::kSide) * flow::kSide * 4);
    for (int y = 0; y < flow::kSide; ++y)
        for (int x = 0; x < flow::kSide; ++x)
        {
            const float u = (float(x) + 0.5f) / flow::kSide, v = (float(y) + 0.5f) / flow::kSide;
            const float threads = 0.40f * wrappedNoise(u, v, 24, 3, flow::kSeed) + 0.35f * wrappedNoise(u, v, 64, 5, flow::kSeed + 1u)
                                  + 0.25f * wrappedNoise(u, v, 128, 9, flow::kSeed + 2u);
            const Nearest bubbles = nearestPoint(u, v, 18, flow::kSeed + 3u), fine = nearestPoint(u, v, 40, flow::kSeed + 4u);
            const float lumps = 0.6f * wrappedNoise(u, v, 8, 8, flow::kSeed + 5u) + 0.4f * wrappedNoise(u, v, 21, 21, flow::kSeed + 6u);
            const float foam = 0.45f * eased(0.75f, 0.1f, bubbles.first) + 0.20f * eased(0.7f, 0.1f, fine.first) + 0.35f * lumps;
            x86::reg8* t = &out[(std::size_t(y) * flow::kSide + x) * 4];
            t[0] = toByte((threads - 0.5f) * 1.9f + 0.5f);
            t[1] = toByte(foam);
            t[2] = toByte(0.65f * wrappedNoise(u, v, 4, 4, flow::kSeed + 8u) + 0.35f * wrappedNoise(u, v, 11, 11, flow::kSeed + 9u));
            t[3] = 255;
        }
    return out;
}

unsigned int waterPicture(const std::vector<x86::reg8>& texels, int side, int levels)
{
    GLuint texture = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexStorage2D(GL_TEXTURE_2D, levels, GL_RGBA8, side, side);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, side, side, GL_RGBA, GL_UNSIGNED_BYTE, texels.data());
    glGenerateMipmap(GL_TEXTURE_2D);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT);
    glBindTexture(GL_TEXTURE_2D, 0);
    return texture;
}

void uniform3(int at, const float* v) { glUniform3f(at, v[0], v[1], v[2]); }

constexpr int kFlowUnit = 1, kReflectionUnit = 2;   // the sea pass's

const char kSeaVertex[] =
"out vec2 v_ndc;"
"void main()"
"{"
"    vec2 p = vec2((gl_VertexID == 1) ? 3.0 : -1.0, (gl_VertexID == 2) ? 3.0 : -1.0);"
"    v_ndc = p;"
"    gl_Position = vec4(p, 0.0, 1.0);"
"}";

/* The sea: where the pixel's ray comes down to the waterline's plane.  The
 * waves are the quads' (g_fragmentShader), in the world's metres; the
 * reflection is the last frame's, or the sky's colour the way the ray goes. */
const char kSeaFragment[] =
"in vec2 v_ndc;"
"layout (location=0) out vec4 o_color;"
"uniform vec2 u_frameSize;"
"uniform vec4 u_viewProj;"
"uniform vec3 u_camRow0;"
"uniform vec3 u_camRow1;"
"uniform vec3 u_camRow2;"
"uniform vec3 u_eye;"
"uniform float u_height;"        /* the waterline */
"uniform float u_time;"
"uniform float u_strength;"
"uniform vec3 u_lightDir;"
"uniform vec3 u_sunColor;"
"uniform vec3 u_deep;"
"uniform vec3 u_shallow;"
"uniform vec3 u_foam;"
"uniform vec3 u_zenith;"
"uniform vec3 u_horizonSun;"
"uniform vec3 u_horizonSide;"
"uniform vec3 u_horizonOpp;"
"uniform bool u_mirrored;"
"uniform sampler2D u_reflection;"
"uniform sampler2D u_flow;"
"uniform vec4 u_feet[8];"        /* the waterfalls' feet near by: x, z of the two ends */
"uniform int u_footCount;"       /* -1: nothing stands on the horizon, the haze goes on up into the sky */
"vec3 horizonAt(vec2 way)"
"{"
"    float c = dot(normalize(way + vec2(1e-5)), normalize(u_lightDir.xz + vec2(1e-5)));"
"    return c >= 0.0 ? mix(u_horizonSide, u_horizonSun, c) : mix(u_horizonSide, u_horizonOpp, -c);"
"}"
"void main()"
"{"
"    const float TAU = 6.2831853;"
"    const float kSteep = 1.0, kDeepest = 0.94, kFar = 5000.0, kFoamWide = 3.4;"
"    vec2 px = (v_ndc * 0.5 + 0.5) * u_frameSize;"
"    vec3 inView = vec3((px - u_viewProj.zw) / u_viewProj.xy, 1.0);"
"    vec3 look = normalize(vec3(dot(inView, u_camRow0), dot(inView, u_camRow1), dot(inView, u_camRow2)));"
"    if (look.y > -1e-4) {"
"        if (u_footCount >= 0 || look.y > 0.3) discard;"
"        float haze = exp(-max(look.y, 0.0) / 0.055) * smoothstep(0.3, 0.15, look.y) * u_strength;"
"        o_color = vec4(horizonAt(look.xz) * haze, haze);"
"        return;"
"    }"
"    float t = min((u_eye.y - u_height) / -look.y, kFar);"
"    vec3 P = u_eye + look * t;"
"    vec2 at = P.xz;"
"    float grainAcross = t / abs(u_viewProj.x), grain = grainAcross / max(-look.y, 0.01);"   /* metres a pixel */
"    vec4 slow = texture(u_flow, at / 90.0 + u_time * vec2(0.004, 0.003));"
"    vec2 slope = vec2(0.0);"
"    float crest = 0.0;"
/* the way, a wave's length in metres, its steepness, its pace */
"    vec4 waves[7] = vec4[7](vec4(0.83, 0.56, 23.0, 0.045), vec4(-0.47, 0.88, 13.0, 0.055), vec4(0.98, -0.20, 7.7, 0.055),"
"                            vec4(-0.72, -0.69, 4.6, 0.060), vec4(0.31, 0.95, 2.6, 0.055), vec4(0.87, -0.50, 1.45, 0.045),"
"                            vec4(-0.95, 0.31, 0.80, 0.035));"
"    for (int i = 0; i < 7; ++i) {"
"        vec4 w = waves[i];"
"        float seen = 1.0 - smoothstep(0.12, 0.45, grain / w.z);"
"        if (seen <= 0.0) continue;"
"        float phase = TAU * (dot(w.xy, at) / w.z + slow.b * 1.7) + u_time * sqrt(9.81 * TAU / w.z);"
"        slope += w.xy * (w.w * seen * cos(phase));"
"        crest += w.w * seen * sin(phase);"
"    }"
"    vec3 N = normalize(vec3(-slope.x * kSteep, 1.0, -slope.y * kSteep));"
"    float facing = clamp(-dot(look, N), 0.0, 1.0);"
"    float edge = 1.0 - facing;"
"    float fresnel = min(0.025 + 0.975 * edge * edge * edge * edge * edge, kDeepest);"
/* The waves too small to see far off still tilt the water: it is never the mirror a flat plane would be. */
"    fresnel *= mix(1.0, 0.72, smoothstep(0.2, 3.0, grain));"
"    vec3 ray = reflect(look, N);"
"    ray.y = max(ray.y, 0.015);"
"    ray = normalize(ray);"
"    vec3 skyThere = mix(horizonAt(ray.xz), u_zenith, sqrt(clamp(ray.y, 0.0, 1.0)));"
"    vec3 mirror = skyThere;"
"    if (u_mirrored) {"
"        vec3 reach = vec3(18.0, 70.0, 300.0);"
"        vec3 sum = vec3(0.0);"
"        for (int i = 0; i < 3; ++i) {"
"            vec3 d = P + ray * reach[i] - u_eye;"
"            vec3 Q = d.x * u_camRow0 + d.y * u_camRow1 + d.z * u_camRow2;"
"            vec3 seen = skyThere;"
"            if (Q.z > 0.5) {"
"                vec2 uv = (Q.xy / Q.z * u_viewProj.xy + u_viewProj.zw) / u_frameSize;"
"                vec2 in2 = smoothstep(vec2(0.0), vec2(0.06), uv) * smoothstep(vec2(0.0), vec2(0.06), 1.0 - uv);"
"                seen = mix(skyThere, textureLod(u_reflection, clamp(uv, 0.0, 1.0), 0.0).rgb, in2.x * in2.y);"
"            }"
"            sum += seen;"
"        }"
"        mirror = sum / 3.0;"
"    }"
/* Looking down into it: dark and blue, a little lighter where the light comes through a wave's top. */
"    float through = clamp(0.30 + crest * 2.2 + (slow.b - 0.5) * 0.6, 0.0, 1.0);"
"    vec3 body = mix(u_deep, u_shallow, through * (0.25 + 0.35 * facing));"
"    vec3 color = mix(body, mirror, fresnel);"
"    float glint = pow(max(dot(ray, normalize(u_lightDir)), 0.0), 260.0);"
"    color += u_sunColor * glint * 0.8;"
/* The foam a waterfall leaves at its foot, drifting out and breaking up. */
"    float nearest = 1e6;"
"    for (int i = 0; i < u_footCount; ++i) {"
"        vec2 a = u_feet[i].xy, ab = u_feet[i].zw - a;"
"        float h = clamp(dot(at - a, ab) / max(dot(ab, ab), 1e-4), 0.0, 1.0);"
"        nearest = min(nearest, distance(at, a + ab * h));"
"    }"
"    if (nearest < kFoamWide * 2.5) {"
"        float bubbles = 0.5 * texture(u_flow, at / 5.0 + u_time * vec2(0.05, -0.035)).g"
"                      + 0.5 * texture(u_flow, at / 3.1 - u_time * vec2(0.045, 0.06)).g;"
"        float out1 = nearest / kFoamWide + (slow.b - 0.5) * 0.7;"
"        float foam = smoothstep(out1 * 0.34 + 0.16, out1 * 0.34 + 0.52, bubbles) * smoothstep(2.4, 0.4, out1);"
"        color = mix(color, u_foam * (0.62 + 0.45 * bubbles), clamp(foam, 0.0, 0.88));"
"    }"
/* Far off the air takes it into the horizon, wholly where it meets the sky: no line between the two. */
"    float air = 0.75 * smoothstep(250.0, kFar, t);"
"    color = mix(color, horizonAt(look.xz), mix(1.0, air, smoothstep(0.0, 0.07, -look.y)));"
"    o_color = vec4(color, 1.0) * u_strength;"
"}";

}  // namespace

void ThrashRenderer::ensureWaterTextures()
{
    if (m_waterBed)
        return;
    m_waterBed = waterPicture(bedTexels(), bed::kSide, bed::kLevels);
    m_waterFlow = waterPicture(flowTexels(), flow::kSide, flow::kLevels);
}

void ThrashRenderer::releaseWaterResources()
{
    for (unsigned int* texture : { &m_waterBed, &m_waterFlow })
        if (*texture)
        {
            glDeleteTextures(1, texture);
            *texture = 0;
        }
    if (m_seaArray)
        glDeleteVertexArrays(1, &m_seaArray);
    if (m_seaProgram)
        glDeleteProgram(m_seaProgram);
    m_seaArray = m_seaProgram = 0;
}

void ThrashRenderer::linkSeaProgram(unsigned int vertex, unsigned int fragment)
{
    m_seaProgram = glCreateProgram();
    glAttachShader(m_seaProgram, vertex);
    glAttachShader(m_seaProgram, fragment);
    glLinkProgram(m_seaProgram);
    GLint status = 0;
    glGetProgramiv(m_seaProgram, GL_LINK_STATUS, &status);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    if (!status)
    {
        GLchar log[2048];
        GLsizei length = 0;
        glGetProgramInfoLog(m_seaProgram, sizeof log, &length, log);
        SDL_LogError(SDL_LOG_CATEGORY_RENDER, "[GFX] sea program: %s", log);
        glDeleteProgram(m_seaProgram);
        m_seaProgram = 0;
        return;
    }
    glGenVertexArrays(1, &m_seaArray);
    static const char* const names[SeaUniforms] = {
        "u_frameSize", "u_viewProj", "u_camRow0", "u_camRow1", "u_camRow2", "u_eye", "u_height", "u_time", "u_strength",
        "u_lightDir", "u_sunColor", "u_deep", "u_shallow", "u_foam", "u_zenith", "u_horizonSun", "u_horizonSide",
        "u_horizonOpp", "u_mirrored", "u_feet", "u_footCount"
    };
    for (int i = 0; i < SeaUniforms; ++i)
        m_seaAt[i] = glGetUniformLocation(m_seaProgram, names[i]);
    glUseProgram(m_seaProgram);
    glUniform1i(glGetUniformLocation(m_seaProgram, "u_flow"), kFlowUnit);
    glUniform1i(glGetUniformLocation(m_seaProgram, "u_reflection"), kReflectionUnit);
}

const char* ThrashRenderer::seaVertexShader() { return kSeaVertex; }
const char* ThrashRenderer::seaFragmentShader() { return kSeaFragment; }

/* A view's sea, queued where the game has drawn its sky (native_water.cpp). */
void ThrashRenderer::drawSea(const SeaPass& pass)
{
    if (m_waterStrength <= 0.0f)
        return;
    flush();
    SeaPass copy = pass;
    copy.afterBatch = x86::reg32(m_batches.size());
    copy.clipMinX = m_clipMinX;
    copy.clipMinY = m_clipMinY;
    copy.clipMaxX = m_clipMaxX;
    copy.clipMaxY = m_clipMaxY;
    m_seaPasses.push_back(copy);
    noteWaterDrawn();
}

void ThrashRenderer::drawSeaPass(const SeaPass& pass, float frameW, float frameH, int targetW, int targetH, float sx,
                                 float sy, float time)
{
    if (!m_seaProgram || pass.proj[0] == 0.0f || pass.proj[1] == 0.0f)
        return;
    if (!m_sceneDrawn)
        m_skyDrawn = true;
    ensureWaterTextures();
    glUseProgram(m_seaProgram);
    glBindVertexArray(m_seaArray);
    glUniform2f(m_seaAt[SeaFrameSize], frameW, frameH);
    glUniform4f(m_seaAt[SeaViewProj], pass.proj[0], pass.proj[1], pass.proj[2], pass.proj[3]);
    for (int k = 0; k < 3; ++k)
        uniform3(m_seaAt[SeaCamRow0 + k], pass.matrix + 3 * k);
    uniform3(m_seaAt[SeaEye], pass.eye);
    glUniform1f(m_seaAt[SeaHeight], pass.height);
    glUniform1f(m_seaAt[SeaTime], time);
    glUniform1f(m_seaAt[SeaStrength], m_waterStrength);
    uniform3(m_seaAt[SeaLightDir], pass.lightDir);
    uniform3(m_seaAt[SeaSunColor], pass.sunColor);
    uniform3(m_seaAt[SeaDeep], pass.deep);
    uniform3(m_seaAt[SeaShallow], pass.shallow);
    uniform3(m_seaAt[SeaFoam], pass.foam);
    uniform3(m_seaAt[SeaZenith], pass.zenith);
    uniform3(m_seaAt[SeaHorizonSun], pass.horizonSun);
    uniform3(m_seaAt[SeaHorizonSide], pass.horizonSide);
    uniform3(m_seaAt[SeaHorizonOpp], pass.horizonOpp);
    glUniform4fv(m_seaAt[SeaFeet], SeaPass::kFeet, &pass.feet[0][0]);
    glUniform1i(m_seaAt[SeaFootCount], pass.footCount);
    // The rear-view mirror's view is another one than the last frame's.
    const bool mirrored = !m_hudBegun && m_reflectionValid && m_reflectionW == targetW && m_reflectionH == targetH;
    glUniform1i(m_seaAt[SeaMirrored], mirrored);
    glActiveTexture(GL_TEXTURE0 + kFlowUnit);
    glBindTexture(GL_TEXTURE_2D, m_waterFlow);
    glActiveTexture(GL_TEXTURE0 + kReflectionUnit);
    glBindTexture(GL_TEXTURE_2D, mirrored ? m_reflection : 0);
    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    glDisable(GL_CULL_FACE);
    glEnable(GL_BLEND);
    glBlendFuncSeparate(GL_ONE, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    if (pass.clipMaxX > pass.clipMinX && pass.clipMaxY > pass.clipMinY)
    {
        glEnable(GL_SCISSOR_TEST);
        const int x0 = int(std::floor(float(pass.clipMinX) * sx)), y0 = int(std::floor(float(pass.clipMinY) * sy));
        const int x1 = int(std::ceil(float(pass.clipMaxX) * sx)), y1 = int(std::ceil(float(pass.clipMaxY) * sy));
        glScissor(x0, y0, x1 - x0, y1 - y0);
    }
    else
        glDisable(GL_SCISSOR_TEST);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    if (!m_hudBegun && m_skyTaken && m_haze > 0.0f)
        takeSky(targetW, targetH);
    // The units m_program expects.
    glActiveTexture(GL_TEXTURE0 + kFlowUnit);
    glBindTexture(GL_TEXTURE_2D, m_detailTexture);
    glActiveTexture(GL_TEXTURE0 + kReflectionUnit);
    glBindTexture(GL_TEXTURE_2D, m_reflectionValid && m_reflectionW == targetW && m_reflectionH == targetH ? m_reflection : 0);
    glActiveTexture(GL_TEXTURE0);
    glBindVertexArray(m_vertexArray);
    glUseProgram(m_program);
}

}  // namespace win32
