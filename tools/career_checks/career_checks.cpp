/* The career checked without the game (run.sh): its data files, its rules, a
 * whole career played by a middling driver many times over, the save, and
 * every car tuned. */
#include "career_core.h"
#include "career_tune.h"
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <random>

using namespace nfs3hp::career;

static int s_failed = 0;
#define CHECK(what, ...) \
    do { if (!(what)) { ++s_failed; std::printf("FAILED line %d: %s  ", __LINE__, #what); std::printf(__VA_ARGS__); std::printf("\n"); } } while (0)

static std::string read(const std::string& path)
{
    std::ifstream in(path, std::ios::binary);
    return std::string(std::istreambuf_iterator<char>(in), {});
}

/* A driver: how often each place, and how often a boss, a test, a drag or the police are beaten. */
struct Driver
{
    const char* name;
    double place[8];
    double win;
};

static Outcome drive(const Event& e, const Driver& d, std::mt19937& random)
{
    std::uniform_real_distribution<double> u(0.0, 1.0);
    Outcome o;
    o.finished = true;
    double at = u(random);
    o.place = 8;
    for (int k = 0; k < 8; ++k)
        if ((at -= d.place[k]) < 0.0) { o.place = k + 1; break; }
    if (e.opponents <= 1 || isStory(e.kind) || e.kind == Kind::Cop)
        o.place = u(random) < d.win ? 1 : 2;
    o.arrested = e.police > 0 && u(random) > d.win + 0.2;
    o.timedOut = e.limit > 0 && u(random) > d.win + 0.2;
    o.exposure = isTest(e.kind) ? float(u(random) * (o.place == 1 ? 0.8 : 1.2)) : 0.0f;
    o.wrecked = o.place == 1 ? 3 : 1;
    o.arrests = o.place == 1 ? 9 : 0;
    return o;
}

/* The whole career; the races it took, or -1 when it got stuck. */
static int play(const Data& data, const Driver& driver, unsigned seed, int choice, int* cash, int* parts, int* replays)
{
    std::mt19937 random(seed);
    Career c(data);
    c.begin();
    CHECK(c.save.cash == rule::kStartCash, "start");
    int races = 0;
    auto tell = [&] {
        for (int guard = 0; const Slide* s = c.nextSlide(); ++guard)
        {
            CHECK(guard < 40, "slides never end");
            c.sawSlide(*s, s->choices.empty() ? -1 : choice % int(s->choices.size()));
        }
    };
    auto spend = [&] {
        // The dearest car that leaves something, when it is a class up; then parts, cheapest first.
        const Car* now = data.car(c.save.current);
        const Car* pick = nullptr;
        for (const Car* car : c.shop())
            if (!c.owns(car->folder) && car->price < c.save.cash * 0.8 && (!now || subIndex(car->sub) > subIndex(now->sub) + 1))
                pick = car;
        if (pick) CHECK(c.buy(pick->folder), "buy %s", pick->folder.c_str());
        for (bool bought = true; bought;)
        {
            bought = false;
            int part = -1, price = 1 << 30;
            for (int k = 0; k < 3; ++k)
                if (const int p = c.upgradePrice(c.save.current, k); p > 0 && p < price) { price = p; part = k; }
            if (part >= 0 && price * 1.2 < c.save.cash)
                bought = c.upgrade(c.save.current, part);
        }
        if (const int p = c.nitroPrice(c.save.current); p > 0 && p * 1.5 < c.save.cash) CHECK(c.buyNitro(c.save.current), "nitro");
    };
    CHECK(c.buy("ae86") || c.buy("amd7"), "first car");
    for (; races < 600 && !c.finishedAll(); ++races)
    {
        tell();
        spend();
        CHECK(c.save.cash >= 0, "cash %d", c.save.cash);
        c.ensureCar();
        CHECK(c.save.cars.count(c.save.current) && !c.save.cars[c.save.current].impounded, "no car to drive");
        // A car in the yard: paid for when it is cheap, else raced for.
        std::string yard;
        for (const auto& one : c.save.cars) if (one.second.impounded) yard = one.first;
        const Event* next = nullptr;
        if (!yard.empty())
        {
            if (c.releasePrice(yard) < c.save.cash / 2) CHECK(c.release(yard, true), "release");
            else next = c.recoveryEvent();
        }
        const int chapter = c.save.chapter;
        if (!next && c.completed(chapter) < rule::kEventsForTest)
            for (const Event* e : c.chapterEvents(chapter))
                if (!c.done(e->id) && c.open(*e) && (!next || random() % 3 == 0)) next = e;
        if (!next && !c.done(c.chapterTest(chapter)->id)) next = c.chapterTest(chapter);
        if (!next)
            for (const Event* e : c.chapterBosses(chapter)) if (!c.done(e->id)) { next = e; break; }
        if (!next) break;
        CHECK(c.open(*next), "%s closed: %s", next->id.c_str(), c.closedBecause(*next).c_str());
        const Car* car = data.car(c.save.current);
        if (!c.letsIn(*next, *car))
        {
            // Too good a car: any other that gets in, or the basic one.
            for (const auto& one : c.save.cars)
                if (!one.second.impounded && c.letsIn(*next, *data.car(one.first))) c.save.current = one.first;
            if (!c.letsIn(*next, *data.car(c.save.current))) { c.save.cars[kLoaner]; c.save.current = kLoaner; }
        }
        c.enter(*next);
        // The save, there and back, in the middle of a race.
        Save back;
        CHECK(readSave(writeSave(c.save), back), "save");
        CHECK(writeSave(back) == writeSave(c.save), "save differs");
        CHECK(back.pending == next->id, "pending");
        *replays += c.done(next->id);
        c.settle(*next, drive(*next, driver, random));
    }
    tell();
    *cash = c.save.cash;
    *parts = 0;
    for (const auto& one : c.save.cars) for (int l : one.second.tuning.level) *parts += l;
    return c.finishedAll() ? races : -1;
}

int main(int argc, char** argv)
{
    const std::string root = argc > 1 ? argv[1] : ".", files = root + "/assets/career/";
    Data data;
    const std::string wrong = readData(read(files + "cars.txt"), read(files + "events.txt"), read(files + "story.txt"), data);
    CHECK(wrong.empty(), "%s", wrong.c_str());
    if (!wrong.empty()) return 1;
    std::printf("%zu cars, %zu tracks, %zu events, %zu pages\n", data.cars.size(), data.tracks.size(), data.events.size(), data.slides.size());

    for (const Event& e : data.events)
    {
        CHECK(e.length > 0 && e.start >= 0, "%s", e.id.c_str());
        CHECK(e.kind != Kind::Duel || (e.opponents == 1 && !e.rival.empty()), "%s is not one against one", e.id.c_str());
        CHECK(e.kind != Kind::Checkpoint || (e.limit > 0 && e.gates > 0), "%s", e.id.c_str());
        CHECK(e.police + e.opponents + 1 <= 13 && e.opponents <= 7, "%s: too many cars", e.id.c_str());
        CHECK(e.track != "Proving Grounds" && e.track != "Autumn Valley Speedway", "%s", e.id.c_str());
        CHECK(e.laps == 0 || std::fabs(e.length - data.track(e.track)->length * float(e.laps)) < 30, "%s: laps and length", e.id.c_str());
    }
    { // Cars and their prices rise with the class, and one of CC can be bought at the start.
        int cc = 0;
        for (const Car& car : data.cars) cc += car.use == "shop" && car.sub == "CC" && car.price <= rule::kStartCash;
        CHECK(cc >= 4, "only %d CC cars for the start money", cc);
    }
    { // A save damaged is refused.
        Save s; s.started = true; s.cars["ae86"]; std::string text = writeSave(s); Save o;
        CHECK(readSave(text, o), "save"); text[20] ^= 1; CHECK(!readSave(text, o), "damage unseen");
        CHECK(!readSave(writeSave(s).substr(0, 60), o), "cut short");
        // EMP shields: bought to the most, kept in the save, used one at a time.
        Career c(data); c.begin(); c.save.cash = 100000; c.save.cars["95gs"]; c.save.current = "95gs";
        while (c.buyShield("95gs")) {}
        CHECK(c.save.cars["95gs"].shields == rule::kMostShields && c.save.cash == 100000 - 500 * rule::kMostShields, "shields");
        CHECK(readSave(writeSave(c.save), o) && o.cars["95gs"].shields == rule::kMostShields, "shields saved");
        for (int k = 0; k < rule::kMostShields; ++k) CHECK(c.useShield(), "a shield");
        CHECK(!c.useShield(), "one too many");
        // A bottle for one car alone, kept in the save.
        const int had = c.save.cash; c.save.cars["ae86"];
        CHECK(c.buyNitro("95gs") && c.save.cash == had - 5000 && !c.buyNitro("95gs") && c.nitroPrice("ae86") == 10000, "nitro");
        CHECK(readSave(writeSave(c.save), o) && o.cars["95gs"].nitro && !o.cars["ae86"].nitro, "nitro saved");
    }
    { // Exposed: the car goes to the yard, parts and all, and comes back whole.
        Career c(data); c.begin(); c.save.cash = 200000; c.buy("ae86"); c.upgrade("ae86", 0);
        Outcome o; o.finished = true; o.place = 1; o.exposure = 1.0f;
        const Event& test = *c.chapterTest(1);
        c.enter(test); const Reward r = c.settle(test, o);
        CHECK(c.save.suspicion == 0.0f, "suspicion kept"); CHECK(r.exposed && r.impounded == "ae86" && !r.completed, "exposure");
        CHECK(c.save.current == kLoaner && c.open(*c.recoveryEvent()), "something to drive, and the way back");
        const int before = c.save.cash, price = c.releasePrice("ae86");
        CHECK(c.release("ae86", true) && c.save.cash == before - price && c.save.cars["ae86"].tuning.level[0] == 1, "release");
        CHECK(!c.open(*c.recoveryEvent()), "nothing left in the yard");
    }
    { // Too little money: the fee is let go, never a debt.
        Career c(data); c.begin(); c.save.cash = 10; const Event& e = *c.chapterEvents(1)[0];
        CHECK(c.fee(e) == 0, "fee"); c.enter(e); CHECK(c.save.cash == 10, "cash");
    }

    const Driver drivers[] = {
        { "weak", { .08, .17, .25, .20, .12, .08, .06, .04 }, 0.35 },
        { "average", { .25, .30, .20, .12, .06, .04, .02, .01 }, 0.55 },
        { "strong", { .60, .25, .10, .05, 0, 0, 0, 0 }, 0.80 },
    };
    for (const Driver& d : drivers)
    {
        constexpr int kRuns = 400;
        double races = 0, cash = 0, parts = 0, again = 0;
        for (unsigned seed = 0; seed < kRuns; ++seed)
        {
            int left = 0, level = 0, replays = 0;
            const int took = play(data, d, seed, int(seed), &left, &level, &replays);
            CHECK(took > 0, "%s driver, seed %u: stuck", d.name, seed);
            races += took; cash += left; parts += level; again += replays;
        }
        std::printf("%-8s %5.1f races to the end, %8s left, %4.1f upgrades owned, %.1f events raced again\n", d.name, races / kRuns,
                    money(int(cash / kRuns)).c_str(), parts / kRuns, again / kRuns);
    }

    int tuned = 0;
    for (const Car& car : data.cars)
    {
        const std::string bytes = read(root + "/gamedata/carmodel/" + car.folder + "/car.viv");
        if (bytes.empty()) continue;
        const std::vector<unsigned char> viv(bytes.begin(), bytes.end());
        const std::string stock = carpOfArchive(viv);
        CHECK(!stock.empty(), "%s: no carp.txt", car.folder.c_str());
        Tuning t; t.level = { 3, 3, 3 };
        const std::string full = carpOfArchive(tunedArchive(viv, t));
        auto one = [](const std::string& s, int f, std::size_t k = 0) { const auto v = carpField(s, f); return v.size() > k ? v[k] : 0.0; };
        CHECK(std::fabs(one(full, 14) / one(stock, 14) - 1.10) < 1e-3, "%s: top speed", car.folder.c_str());
        CHECK(std::fabs(one(full, 30) / one(stock, 30) - 1.13) < 1e-3, "%s: grip", car.folder.c_str());
        CHECK(one(full, 10, 12) > one(stock, 10, 12) * 1.19, "%s: torque", car.folder.c_str());
        CHECK(carpField(full, 10).size() == carpField(stock, 10).size(), "%s: torque points", car.folder.c_str());
        for (int f = 67; f <= 74; ++f) CHECK(carpField(full, f).size() == carpField(stock, f).size(), "%s: the AI's table", car.folder.c_str());
        // Every other field as it was, and the labels.
        for (int f : { 0, 2, 3, 12, 13, 24, 31, 34, 60, 66 }) CHECK(carpField(full, f) == carpField(stock, f), "%s: field %d", car.folder.c_str(), f);
        // The gearbox: ratio and rpm move together, and a gear stays shorter than the next.
        for (int end : { -kGearSteps, kGearSteps })
        {
            Tuning g; g.gearbox = true; g.final = end;
            const std::string geared = carpOfArchive(tunedArchive(viv, g));
            const double byFinal = one(geared, 11) / one(stock, 11), byRpm = one(geared, 7, 3) / one(stock, 7, 3);
            CHECK(std::fabs(byFinal - byRpm) < 1e-3, "%s: final %.4f rpm %.4f", car.folder.c_str(), byFinal, byRpm);
        }
        Tuning none; none.gearbox = true;
        CHECK(tunedCarp(stock, none) == stock, "%s: a gearbox left alone changes nothing", car.folder.c_str());
        const auto a = gearSpeeds(stock), b = gearSpeeds(full);
        if (!a.empty() && !b.empty()) CHECK(b.back() >= a.back() * 0.999, "%s: last gear", car.folder.c_str());
        ++tuned;
    }
    std::printf("%d cars tuned and read back\n", tuned);
    std::printf(s_failed ? "%d FAILED\n" : "all right\n", s_failed);
    return s_failed ? 1 : 0;
}
