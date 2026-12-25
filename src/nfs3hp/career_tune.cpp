#include "career_tune.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

namespace nfs3hp
{
namespace career
{

namespace
{

/* carp.txt's fields, by the numbers in their labels (TECHNICAL.md, "Seeing and
 * tuning a car's performance"). */
enum Field
{
    kRpmPerSpeed = 7, kRpmPerSpeedAuto = 76,      // rpm a m/s: reverse, neutral, first...
    kRatios = 8, kRatiosAuto = 77,
    kTorque = 10,                                 // 41 points, one every 256 rpm
    kFinal = 11, kFinalAuto = 79,
    kRedline = 13, kTopSpeed = 14, kTopCap = 15,
    kBrakes = 18, kTurnIn = 28, kGrip = 30,
    kAiFirst = 67, kAiLast = 74,                  // the AI's acceleration, m/s2 at each m/s, in sections
};
constexpr int kFirstForward = 2;                  // the gears' lists begin with reverse and neutral
constexpr double kRpmStep = 256.0;
constexpr double kUpperFrom = 0.65;               // of the redline: where "top speed" adds its torque
constexpr double kUpperGain = 1.2;                // times kTopGain, all of it at the redline
constexpr double kReach = 1.03;                   // the last gear runs out this far past the top speed
constexpr double kBrakeShare = 1.2, kTurnShare = 0.8;   // of kGripGain
constexpr int kDecimals = 6;

struct Line
{
    std::size_t begin = 0, end = 0;               // the values' line
    bool found = false;
};

Line valuesOf(const std::string& carp, int number)
{
    const std::string label = "(" + std::to_string(number) + ")";
    std::size_t at = 0;
    while (at < carp.size())
    {
        std::size_t end = carp.find('\n', at);
        if (end == std::string::npos)
            end = carp.size();
        std::size_t last = end;
        while (last > at && (carp[last - 1] == '\r' || carp[last - 1] == ' '))
            --last;
        if (last - at >= label.size() && carp.compare(last - label.size(), label.size(), label) == 0 && end < carp.size())
        {
            Line line;
            line.begin = end + 1;
            line.end = carp.find('\n', line.begin);
            if (line.end == std::string::npos)
                line.end = carp.size();
            while (line.end > line.begin && carp[line.end - 1] == '\r')
                --line.end;
            line.found = true;
            return line;
        }
        at = end + 1;
    }
    return Line();
}

/* The line's numbers changed one by one, everything else on it as it was. */
template <typename Change>
void change(std::string& carp, int number, Change&& by)
{
    const Line line = valuesOf(carp, number);
    if (!line.found)
        return;
    const std::string old = carp.substr(line.begin, line.end - line.begin);
    std::string made;
    int index = 0;
    std::size_t at = 0;
    while (at < old.size())
    {
        const std::size_t comma = std::min(old.find(',', at), old.size());
        const std::string word = old.substr(at, comma - at);
        char* end = nullptr;
        const double value = std::strtod(word.c_str(), &end);
        if (end != word.c_str())
        {
            char text[48];
            std::snprintf(text, sizeof text, "%.*f", kDecimals, by(index, value));
            made += text;
            ++index;
        }
        else
            made += word;
        if (comma < old.size())
            made += ',';
        at = comma + 1;
    }
    carp.replace(line.begin, line.end - line.begin, made);
}

unsigned be32(const unsigned char* p)
{
    return unsigned(p[0]) << 24 | unsigned(p[1]) << 16 | unsigned(p[2]) << 8 | unsigned(p[3]);
}

void putBe32(unsigned char* p, unsigned value)
{
    p[0] = static_cast<unsigned char>(value >> 24);
    p[1] = static_cast<unsigned char>(value >> 16);
    p[2] = static_cast<unsigned char>(value >> 8);
    p[3] = static_cast<unsigned char>(value);
}

struct Entry
{
    std::size_t at = 0;                           // its record in the archive's list
    unsigned offset = 0, size = 0;
    std::string name;
};

std::vector<Entry> entries(const std::vector<unsigned char>& data)
{
    std::vector<Entry> out;
    if (data.size() < 16 || std::memcmp(data.data(), "BIGF", 4) != 0)
        return out;
    const unsigned count = be32(&data[8]);
    std::size_t at = 16;
    for (unsigned k = 0; k < count && at + 9 <= data.size(); ++k)
    {
        Entry entry;
        entry.at = at;
        entry.offset = be32(&data[at]);
        entry.size = be32(&data[at + 4]);
        std::size_t end = at + 8;
        while (end < data.size() && data[end])
            ++end;
        if (end >= data.size() || entry.offset > data.size() || entry.size > data.size() - entry.offset)
            return {};
        entry.name.assign(reinterpret_cast<const char*>(&data[at + 8]), end - at - 8);
        at = end + 1;
        out.push_back(entry);
    }
    return out;
}

bool isCarp(std::string name)
{
    std::transform(name.begin(), name.end(), name.begin(), [](unsigned char c) { return char(std::tolower(c)); });
    return name == "carp.txt";
}

}  // namespace

std::vector<double> carpField(const std::string& carp, int number)
{
    std::vector<double> out;
    const Line line = valuesOf(carp, number);
    if (!line.found)
        return out;
    const std::string text = carp.substr(line.begin, line.end - line.begin);
    for (std::size_t at = 0; at < text.size();)
    {
        const std::size_t comma = std::min(text.find(',', at), text.size());
        char* end = nullptr;
        const std::string word = text.substr(at, comma - at);
        const double value = std::strtod(word.c_str(), &end);
        if (end != word.c_str())
            out.push_back(value);
        at = comma + 1;
    }
    return out;
}

std::vector<double> gearSpeeds(const std::string& carp)
{
    std::vector<double> out;
    const std::vector<double> redline = carpField(carp, kRedline), rpm = carpField(carp, kRpmPerSpeed);
    if (redline.empty())
        return out;
    for (std::size_t k = kFirstForward; k < rpm.size(); ++k)
        if (rpm[k] > 0.0)
            out.push_back(redline[0] / rpm[k]);
    return out;
}

std::string tunedCarp(const std::string& original, const Tuning& tuning)
{
    if (tuning.stock())
        return original;
    std::string carp = original;
    auto level = [&](int part) { return std::clamp(tuning.level[std::size_t(part)], 0, rule::kLevels); };
    const double torque = 1.0 + kTorqueGain[level(0)], top = 1.0 + kTopGain[level(1)], grip = kGripGain[level(2)];
    const std::vector<double> redlineField = carpField(carp, kRedline), topField = carpField(carp, kTopSpeed);
    const double redline = redlineField.empty() ? 0.0 : redlineField[0];

    // The engine: all of its curve, and more of it near the redline for the top speed.
    if (redline > 0.0 && (level(0) || level(1)))
        change(carp, kTorque, [&](int index, double value) {
            const double at = double(index) * kRpmStep / redline;
            const double upper = std::clamp((at - kUpperFrom) / (1.0 - kUpperFrom), 0.0, 1.0);
            return value * torque * (1.0 + kTopGain[level(1)] * kUpperGain * upper);
        });
    if (level(1))
        for (int field : { int(kTopSpeed), int(kTopCap) })
            change(carp, field, [&](int, double value) { return value * top; });

    // The gears: the gearbox's own settings, then the last gear long enough for the top speed.
    auto gearFactor = [&](int index) {
        if (!tuning.gearbox || index < kFirstForward)
            return 1.0;
        const int gear = index - kFirstForward;
        return gear < kGears ? 1.0 - kGearStep * tuning.gear[std::size_t(gear)] : 1.0;
    };
    const double final = tuning.gearbox ? 1.0 - kFinalStep * tuning.final : 1.0;
    const double goal = topField.empty() ? 0.0 : topField[0] * top;
    double last = 1.0;                             // the last gear's extra length, 1 for none
    {
        const std::vector<double> rpm = carpField(carp, kRpmPerSpeed);
        std::size_t gears = rpm.size();
        while (gears > 0 && rpm[gears - 1] <= 0.0)
            --gears;
        if (level(1) && gears > std::size_t(kFirstForward) && redline > 0.0 && goal > 0.0)
        {
            const double reaches = redline / (rpm[gears - 1] * final * gearFactor(int(gears - 1)));
            const double before = redline / rpm[gears - 1];
            // Only what the upgrade itself needs: a car geared short, or set short by hand, stays so.
            const double wanted = std::min(goal * kReach, before * top);
            if (reaches < wanted)
                last = std::max(reaches / wanted, 1.0 / top);
        }
        const int lastIndex = int(gears) - 1;
        if (tuning.gearbox || last < 1.0)
        {
            for (int field : { int(kRpmPerSpeed), int(kRpmPerSpeedAuto) })
                change(carp, field, [&](int index, double value) {
                    return index < kFirstForward ? value * final
                                                 : value * final * gearFactor(index) * (index == lastIndex ? last : 1.0);
                });
            for (int field : { int(kRatios), int(kRatiosAuto) })
                change(carp, field, [&](int index, double value) {
                    return value * gearFactor(index) * (index == lastIndex ? last : 1.0);
                });
            for (int field : { int(kFinal), int(kFinalAuto) })
                change(carp, field, [&](int, double value) { return value * final; });
        }
    }

    if (level(2))
    {
        change(carp, kGrip, [&](int, double value) { return value * (1.0 + grip); });
        change(carp, kBrakes, [&](int, double value) { return value * (1.0 + grip * kBrakeShare); });
        change(carp, kTurnIn, [&](int, double value) { return value * (1.0 + grip * kTurnShare); });
    }

    // The AI's table: up by the torque, and stretched to the new top speed.
    if (level(0) || level(1))
    {
        std::vector<double> table;
        for (int field = kAiFirst; field <= kAiLast; ++field)
            for (double value : carpField(carp, field))
                table.push_back(value);
        auto at = [&](double speed) {
            const std::size_t k = std::size_t(speed);
            if (k + 1 >= table.size())
                return table.empty() ? 0.0 : table.back();
            return table[k] + (table[k + 1] - table[k]) * (speed - double(k));
        };
        int speed = 0;
        for (int field = kAiFirst; field <= kAiLast; ++field)
            change(carp, field, [&](int, double) { return at(double(speed++) / top) * torque; });
    }
    return carp;
}

std::string carpOfArchive(const std::vector<unsigned char>& archive)
{
    for (const Entry& entry : entries(archive))
        if (isCarp(entry.name))
            return std::string(reinterpret_cast<const char*>(&archive[entry.offset]), entry.size);
    return std::string();
}

std::vector<unsigned char> tunedArchive(const std::vector<unsigned char>& archive, const Tuning& tuning)
{
    for (const Entry& entry : entries(archive))
    {
        if (!isCarp(entry.name))
            continue;
        const std::string carp = tunedCarp(
            std::string(reinterpret_cast<const char*>(&archive[entry.offset]), entry.size), tuning);
        // The new text goes at the end, so that nothing else of the archive moves; the old one stays unread.
        std::vector<unsigned char> out = archive;
        while (out.size() % 4)
            out.push_back(0);
        putBe32(&out[entry.at], unsigned(out.size()));
        putBe32(&out[entry.at + 4], unsigned(carp.size()));
        out.insert(out.end(), carp.begin(), carp.end());
        putBe32(&out[4], unsigned(out.size()));
        return out;
    }
    return {};
}

}  // namespace career
}  // namespace nfs3hp
