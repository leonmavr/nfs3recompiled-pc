#include "native_car_rev.h"
#include <SDL3/SDL.h>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <utility>
#include <vector>

/* Port: a car's engine revved as it is chosen on a car screen's list
 * (NFS_CAR_REV).
 *
 * The sound is the car's own, the one it races with: car.bnk in its car.viv,
 * patch 0 the engine on the throttle and 1 off it, both loops
 * (tools/engine_sound.py makes the added cars' and says how the game plays
 * them).  One blip of the throttle is played through them here as sub_4117a0
 * and sub_417390 would play it in a race: the throttle crossfades the two and
 * the revs bend both.  It is made whole, at the mixer's rate, as the car is
 * chosen, and the sound thread only adds it to the block.
 *
 * NFS_CAR_REV: 1, up to 2 for louder; 0/off for none.  The Audio screen's
 * Engine volume is over it. */
namespace nfs3hp
{

int gameSoundRate();   // native_sound.cpp

namespace
{

namespace rev
{
// The game's: how it bends and crossfades an engine's loops.
constexpr float kBendMax = 100.0f;           // sub_4117a0's most
constexpr float kBendCentre = 64.0f, kBendSpan = 64.0f;
constexpr float kLeastVolume = 0.29f;        // at bend 0, of the volume at kBendMax
constexpr int kDefaultRoot = 60;             // a patch without the tag
constexpr int kDefaultRate = 22050;
constexpr float kFullVolume = 127.0f;        // the Audio screen's most

// The blip, in seconds and in bend (idle to the redline is about 13 to 95 in any car).
constexpr float kIdleBend = 13.0f, kTopBend = 90.0f;
constexpr float kPress = 0.12f;              // the throttle opens
constexpr float kRise = 0.50f;               // from idle to the top
constexpr float kHold = 0.12f;               // held there
constexpr float kFall = 0.42f;               // the revs' fall, by e
constexpr float kLength = 2.3f;
constexpr float kPedal = 0.05f;              // the throttle's own ease
constexpr float kFadeIn = 0.02f, kFadeOut = 0.60f;

// The port's.
constexpr float kPeak = 11000.0f;            // the rev's loudest sample (the mixer's units; the nitro's ignition is 11000)
constexpr float kCut = 0.03f;                // s for a rev cut off by the next to die away
constexpr float kSettingDefault = 1.0f, kSettingMost = 2.0f;

// The bank's tags (tools/engine_sound.py, read_bank).
constexpr unsigned kLayer = 0xfe, kData = 0xfd, kSkip = 0xfc, kEnd = 0xff;
constexpr unsigned kTagRoot = 0x07, kTagRange = 0x0a, kTagChannels = 0x82, kTagCodec = 0x83, kTagRate = 0x84,
                   kTagFrames = 0x85, kTagLoop = 0x86, kTagLoopEnd = 0x87, kTagOffset = 0x88;

float setting()
{
    static const float s = []() {
        const char* v = SDL_getenv("NFS_CAR_REV");
        if (!v || !*v || !SDL_strcasecmp(v, "on"))
            return kSettingDefault;
        if (!SDL_strcasecmp(v, "off"))
            return 0.0f;
        return SDL_clamp(float(SDL_atof(v)), 0.0f, kSettingMost);
    }();
    return s;
}
}  // namespace rev

using Bytes = std::vector<std::uint8_t>;

std::uint32_t little(const Bytes& b, std::size_t at, std::size_t size)
{
    std::uint32_t v = 0;
    for (std::size_t i = size; i-- > 0;)
        v = v << 8 | b[at + i];
    return v;
}

std::uint32_t big(const Bytes& b, std::size_t at, std::size_t size)
{
    std::uint32_t v = 0;
    for (std::size_t i = 0; i < size; ++i)
        v = v << 8 | b[at + i];
    return v;
}

/* `wanted` out of a BIGF archive; empty when it is not there. */
Bytes entryOf(const std::string& archive, const char* wanted)
{
    std::size_t size = 0;
    void* data = SDL_LoadFile(archive.c_str(), &size);
    if (!data)
        return Bytes();
    const Bytes all(static_cast<const std::uint8_t*>(data), static_cast<const std::uint8_t*>(data) + size);
    SDL_free(data);
    if (size < 16 || std::memcmp(all.data(), "BIGF", 4) != 0)
        return Bytes();
    const std::uint32_t count = big(all, 8, 4);
    std::size_t at = 16;
    for (std::uint32_t i = 0; i < count && at + 8 < size; ++i)
    {
        const std::size_t offset = big(all, at, 4), length = big(all, at + 4, 4);
        at += 8;
        std::string name;
        while (at < size && all[at] != 0)
            name += char(all[at++]);
        ++at;
        if (SDL_strcasecmp(name.c_str(), wanted) == 0 && offset <= size && length <= size - offset)
            return Bytes(all.begin() + std::ptrdiff_t(offset), all.begin() + std::ptrdiff_t(offset + length));
    }
    return Bytes();
}

/* A recording of a patch, which may have more than one at a time. */
struct Layer
{
    int root = rev::kDefaultRoot, range = 0, rate = rev::kDefaultRate;
    std::size_t channels = 1, frames = 0, loop = 0, loopEnd = 0;
    std::vector<float> samples;
};

/* The loops of patch `index`; none when it is missing or not plain 16-bit. */
std::vector<Layer> patchOf(const Bytes& b, std::size_t index)
{
    std::vector<Layer> layers;
    if (b.size() < 20 || std::memcmp(b.data(), "BNKl", 4) != 0 || index >= little(b, 6, 2))
        return layers;
    const std::size_t place = (little(b, 4, 2) >= 4 ? 20 : 12) + 4 * index;
    if (place + 4 > b.size())
        return layers;
    const std::size_t offset = little(b, place, 4);
    std::size_t at = place + offset;
    if (offset == 0 || at + 8 > b.size() || b[at] != 'P' || b[at + 1] != 'T')
        return layers;
    at += b[at + 3] & 2 ? 8 : 4;
    Layer layer;
    std::size_t data = 0;
    bool looped = false, plain = true;
    while (at < b.size())
    {
        const unsigned tag = b[at++];
        if (tag == rev::kLayer || tag == rev::kEnd)
        {
            const std::size_t count = layer.frames * layer.channels;
            // The game's own Diablo names a loop's end one frame past its last.
            layer.loopEnd = SDL_min(layer.loopEnd, layer.frames);
            if (plain && looped && count != 0 && data < b.size() && count <= (b.size() - data) / 2
                && layer.loop < layer.loopEnd)
            {
                layer.samples.resize(count);
                for (std::size_t i = 0; i < count; ++i)
                    layer.samples[i] = float(std::int16_t(little(b, data + 2 * i, 2)));
                layers.push_back(layer);
            }
            if (tag == rev::kEnd)
                break;
            layer = Layer();
            data = 0;
            looped = false;
            plain = true;
            continue;
        }
        if (tag == rev::kData || tag == rev::kSkip)
            continue;
        if (at >= b.size())
            break;
        const std::size_t size = b[at++];
        if (size > b.size() - at)
            break;
        const std::uint32_t value = big(b, at, size);
        at += size;
        switch (tag)
        {
        case rev::kTagRoot: layer.root = int(value); break;
        case rev::kTagRange: layer.range = int(value); break;
        case rev::kTagRate: layer.rate = int(value); break;
        case rev::kTagChannels: layer.channels = value == 2 ? 2 : 1; plain = plain && value <= 2; break;
        case rev::kTagCodec: plain = plain && value == 0; break;
        case rev::kTagFrames: layer.frames = value; break;
        case rev::kTagLoop: layer.loop = value; looped = true; break;
        case rev::kTagLoopEnd: layer.loopEnd = std::size_t(value) + 1; break;   // the last frame of it
        case rev::kTagOffset: data = value; break;
        default: break;
        }
    }
    return layers;
}

/* The revs, as the bend, `t` seconds into the blip. */
float bendAt(float t)
{
    using namespace rev;
    const float top = kPress + kRise + kHold;
    if (t < kPress)
        return kIdleBend;
    if (t < kPress + kRise)
    {
        const float x = (t - kPress) / kRise;
        return kIdleBend + (kTopBend - kIdleBend) * x * x * (3.0f - 2.0f * x);
    }
    if (t < top)
        return kTopBend;
    return kIdleBend + (kTopBend - kIdleBend) * std::exp(-(t - top) / kFall);
}

/* The game's crossfade (0x552a38), 0 to 1. */
float crossfade(float share)
{
    return std::log10(1.0f + 9.0f * share);
}

/* The blip through one patch's loops, added to `out` (stereo); `on` the patch
 * heard with the throttle open. */
void play(const std::vector<Layer>& layers, bool on, int rate, std::vector<float>& out)
{
    using namespace rev;
    for (const Layer& l : layers)
    {
        const double loopLength = double(l.loopEnd - l.loop);
        const std::size_t right = l.channels - 1;
        double place = 0.0;
        float throttle = 0.0f;
        const float ease = 1.0f - std::exp(-1.0f / (float(rate) * kPedal));
        for (std::size_t k = 0; k < out.size() / 2; ++k)
        {
            const float t = float(k) / float(rate);
            throttle += ((t >= kPress && t < kPress + kRise + kHold ? 1.0f : 0.0f) - throttle) * ease;
            const float bend = bendAt(t);
            const float gain = crossfade(on ? throttle : 1.0f - throttle)
                               * (kLeastVolume + (1.0f - kLeastVolume) * bend / kBendMax);
            const std::size_t now = std::size_t(place);
            const float part = float(place - double(now));
            const std::size_t next = now + 1 < l.loopEnd ? now + 1 : l.loop;
            const float* a = &l.samples[now * l.channels];
            const float* b = &l.samples[next * l.channels];
            out[2 * k] += gain * (a[0] + (b[0] - a[0]) * part);
            out[2 * k + 1] += gain * (a[right] + (b[right] - a[right]) * part);
            const double semitones = double(kDefaultRoot - l.root) + double((bend - kBendCentre) * float(l.range) / kBendSpan);
            place += double(l.rate) / double(rate) * std::pow(2.0, semitones / 12.0);
            while (place >= double(l.loopEnd))
                place -= loopLength;
        }
    }
}

using Rev = std::vector<float>;   // stereo, in the mixer's units

std::shared_ptr<const Rev> makeRev(const std::string& archive, int rate)
{
    using namespace rev;
    const Bytes bank = entryOf(archive, "car.bnk");
    const std::vector<Layer> on = patchOf(bank, 0), off = patchOf(bank, 1);
    if (on.empty())
        return nullptr;
    auto made = std::make_shared<Rev>(2 * std::size_t(kLength * float(rate)));
    play(on, true, rate, *made);
    play(off.empty() ? on : off, false, rate, *made);
    const std::size_t frames = made->size() / 2;
    float peak = 0.0f;
    for (std::size_t k = 0; k < frames; ++k)
    {
        const float t = float(k) / float(rate);
        const float fade = SDL_min(1.0f, SDL_min(t / kFadeIn, (kLength - t) / kFadeOut));
        for (std::size_t side = 0; side < 2; ++side)
        {
            float& v = (*made)[2 * k + side];
            v *= fade;
            peak = SDL_max(peak, SDL_fabsf(v));
        }
    }
    if (!(peak > 0.0f))
        return nullptr;
    // Every car's as loud as the next, whatever its bank's level.
    for (float& v : *made)
        v *= kPeak / peak;
    return made;
}

std::string s_folder;

std::mutex s_lock;                          // the rev waiting, between the two threads
std::shared_ptr<const Rev> s_waiting;
float s_waitingGain = 0.0f;

// The sound thread's own.
struct Voice
{
    std::shared_ptr<const Rev> rev;
    std::size_t at = 0;
    float gain = 0.0f;
};
Voice s_now, s_cut;                         // the one sounding, and the one it cut off
float s_cutLeft = 0.0f;                     // of the cut one's level, 1 to 0

}  // namespace

void setCarRevFolder(const std::string& folder)
{
    s_folder = folder;
    if (!s_folder.empty() && s_folder.back() != '/')
        s_folder += '/';
}

void revCar(const std::string& body, int volume)
{
    const float gain = rev::setting() * SDL_clamp(float(volume) / rev::kFullVolume, 0.0f, 1.0f);
    if (gain <= 0.0f || body.empty() || s_folder.empty())
        return;
    const std::shared_ptr<const Rev> made =
        makeRev(s_folder + "gamedata/carmodel/" + body + "/car.viv", SDL_max(gameSoundRate(), 8000));
    if (!made)
    {
        SDL_Log("[CARS] no engine loop in %s's car.bnk: no rev", body.c_str());
        return;
    }
    const std::lock_guard<std::mutex> guard(s_lock);
    s_waiting = made;
    s_waitingGain = gain;
}

bool carRevMix(float* out, int frames)
{
    {
        const std::lock_guard<std::mutex> guard(s_lock);
        if (s_waiting)
        {
            s_cut = s_now;
            s_cutLeft = 1.0f;
            s_now = Voice{ std::move(s_waiting), 0, s_waitingGain };
            s_waiting = nullptr;
        }
    }
    if (!s_now.rev && !s_cut.rev)
        return false;
    const float step = 1.0f / (rev::kCut * float(SDL_max(gameSoundRate(), 8000)));
    for (int k = 0; k < frames; ++k)
    {
        float left = 0.0f, right = 0.0f;
        const auto add = [&](Voice& v, float level) {
            if (!v.rev)
                return;
            if (level <= 0.0f || v.at + 1 >= v.rev->size())
            {
                v = Voice();
                return;
            }
            left += (*v.rev)[v.at] * v.gain * level;
            right += (*v.rev)[v.at + 1] * v.gain * level;
            v.at += 2;
        };
        add(s_now, 1.0f);
        add(s_cut, s_cutLeft);
        s_cutLeft -= step;
        out[2 * k] = left;
        out[2 * k + 1] = right;
    }
    return true;
}

}  // namespace nfs3hp
