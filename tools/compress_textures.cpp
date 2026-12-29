/* The models' pictures packed for the graphics card: BC7, a quarter of the memory (src/lib/modelpicture.h has the file).
 *
 *     compress_textures [--force] <folder> ...
 *
 * Every picture of a model in the folders (assets/objects in the build, CMakeLists.txt runs it after each copy; and below):
 * a square .png from kLeast to kMost pixels wide gets a .bc7 beside it, unless it has one of the same picture.  The game
 * reads that one where the card knows BC7, and the .png anywhere else: nothing depends on it.
 *
 * Not packed: what is made of thin bright lines and soft light alone, which bands and blurs show in (kWhole). */
#include "../src/lib/modelpicture.h"
#include <SDL3/SDL.h>
#include <atomic>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <thread>
extern "C" {
#include "../third_party/bc7enc/bc7enc.h"
}

namespace
{
constexpr int kLeast = 512, kMost = 2048;
constexpr const char* kWhole[] = { "neon", "neon_lit", "lights", "blink" };

std::vector<unsigned char> readAll(const std::filesystem::path& path)
{
    std::ifstream in(path, std::ios::binary);
    return { std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>() };
}

struct Job
{
    std::filesystem::path png;
    bool packed = false;
};

/* A level packed: its blocks, the edge's pixels again past the edge. */
std::vector<unsigned char> pack(const std::vector<unsigned char>& texels, int side, const bc7enc_compress_block_params& how)
{
    std::vector<unsigned char> out(modelpicture::packedSize(side));
    const int blocks = std::max(1, (side + 3) / 4);
    for (int y = 0; y < blocks; ++y)
        for (int x = 0; x < blocks; ++x)
        {
            unsigned char block[64];
            for (int j = 0; j < 4; ++j)
                for (int i = 0; i < 4; ++i)
                    std::memcpy(block + (j * 4 + i) * 4, &texels[(std::size_t(std::min(y * 4 + j, side - 1)) * std::size_t(side) + std::size_t(std::min(x * 4 + i, side - 1))) * 4], 4);
            bc7enc_compress_block(&out[(std::size_t(y) * std::size_t(blocks) + std::size_t(x)) * 16], block, &how);
        }
    return out;
}

bool pack(Job& job, bool force)
{
    const std::vector<unsigned char> file = readAll(job.png);
    if (file.size() < 33 || std::memcmp(file.data() + 1, "PNG", 3) != 0)
        return true;
    const auto big = [&](std::size_t at) { return int(file[at]) << 24 | int(file[at + 1]) << 16 | int(file[at + 2]) << 8 | int(file[at + 3]); };
    const int side = big(16);
    if (side != big(20) || side < kLeast || side > kMost || (side & (side - 1)) != 0)
        return true;
    const std::uint64_t hash = modelpicture::fileHash(file.data(), file.size());
    std::filesystem::path to = job.png;
    to.replace_extension(".bc7");
    if (!force)
    {
        std::ifstream had(to, std::ios::binary);
        char head[modelpicture::kHead] = {};
        std::uint64_t of = 0;
        if (had.read(head, sizeof head) && std::memcmp(head, modelpicture::kMagic, 4) == 0 && (std::memcpy(&of, head + 8, 8), of == hash))
            return true;
    }
    SDL_Surface* loaded = SDL_LoadPNG_IO(SDL_IOFromConstMem(file.data(), file.size()), true);
    SDL_Surface* rgba = loaded ? SDL_ConvertSurface(loaded, SDL_PIXELFORMAT_ABGR8888) : nullptr;
    SDL_DestroySurface(loaded);
    if (!rgba)
        return false;
    std::vector<unsigned char> whole(std::size_t(side) * std::size_t(side) * 4);
    for (int y = 0; y < side; ++y)
        std::memcpy(&whole[std::size_t(y) * std::size_t(side) * 4], static_cast<const unsigned char*>(rgba->pixels) + std::ptrdiff_t(y) * rgba->pitch, std::size_t(side) * 4);
    SDL_DestroySurface(rgba);
    bc7enc_compress_block_params how;
    bc7enc_compress_block_params_init(&how);
    bc7enc_compress_block_params_init_linear_weights(&how);
    how.m_uber_level = 1;
    const std::filesystem::path part = to.string() + ".part";
    {
        std::ofstream out(part, std::ios::binary);
        const std::uint32_t wide = std::uint32_t(side) | (modelpicture::opaque(whole) ? modelpicture::kOpaque : 0u);
        out.write(modelpicture::kMagic, 4);
        out.write(reinterpret_cast<const char*>(&wide), 4);
        out.write(reinterpret_cast<const char*>(&hash), 8);
        int at = side;
        for (const std::vector<unsigned char>& level : modelpicture::pictureLevels(std::move(whole), side))
        {
            const std::vector<unsigned char> blocks = pack(level, at, how);
            out.write(reinterpret_cast<const char*>(blocks.data()), std::streamsize(blocks.size()));
            at = std::max(1, at / 2);
        }
        if (!out)
            return false;
    }
    std::filesystem::rename(part, to);
    job.packed = true;
    return true;
}
}  // namespace

int main(int count, char** words)
{
    bool force = false;
    std::vector<Job> jobs;
    for (int i = 1; i < count; ++i)
    {
        const std::string word = words[i];
        if (word == "--force")
        {
            force = true;
            continue;
        }
        std::error_code none;
        for (const auto& entry : std::filesystem::recursive_directory_iterator(word, none))
            if (entry.path().extension() == ".png" && std::none_of(std::begin(kWhole), std::end(kWhole), [&](const char* w) { return entry.path().stem() == w; }))
                jobs.push_back({ entry.path(), false });
    }
    if (jobs.empty())
    {
        std::fprintf(stderr, "compress_textures [--force] <folder> ...\n");
        return 1;
    }
    bc7enc_compress_block_init();
    std::atomic<std::size_t> next{ 0 };
    std::atomic<int> failed{ 0 };
    std::vector<std::thread> hands;
    for (unsigned k = 0; k < std::max(1u, std::thread::hardware_concurrency()); ++k)
        hands.emplace_back([&] {
            for (std::size_t i; (i = next++) < jobs.size();)
                if (!pack(jobs[i], force))
                {
                    std::fprintf(stderr, "[TEXTURES] cannot pack %s\n", jobs[i].png.string().c_str());
                    ++failed;
                }
        });
    for (std::thread& hand : hands)
        hand.join();
    const auto packed = std::count_if(jobs.begin(), jobs.end(), [](const Job& j) { return j.packed; });
    std::printf("[TEXTURES] %zu pictures, %d packed now\n", jobs.size(), int(packed));
    return failed ? 1 : 0;
}
