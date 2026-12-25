#include "career_core.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <sstream>

namespace nfs3hp
{
namespace career
{

namespace
{

const char* const kKindNames[] = { "circuit", "sprint", "checkpoint", "lastcar", "drag", "pursuit", "cop",
                                   "line",    "band",   "look",       "wreck",   "duel", "escape" };
constexpr int kKindCount = int(sizeof kKindNames / sizeof *kKindNames);
const char* const kSubs[] = { "C", "CC", "B", "BB", "A", "AA", "AAA" };

std::string trim(const std::string& text)
{
    const std::size_t first = text.find_first_not_of(" \t\r\n");
    if (first == std::string::npos)
        return std::string();
    return text.substr(first, text.find_last_not_of(" \t\r\n") - first + 1);
}

std::vector<std::string> split(const std::string& text, char by)
{
    std::vector<std::string> out;
    std::string part;
    std::istringstream in(text);
    while (std::getline(in, part, by))
        out.push_back(trim(part));
    return out;
}

std::vector<std::string> words(const std::string& text)
{
    std::vector<std::string> out;
    std::istringstream in(text);
    for (std::string word; in >> word;)
        out.push_back(word);
    return out;
}

/* `[kind name]` sections of `key = value` lines, comments from `#` at a line's start. */
struct Section
{
    std::string kind, name;
    std::vector<std::pair<std::string, std::string>> values;

    std::string get(const char* key, const char* otherwise = "") const
    {
        for (const auto& value : values)
            if (value.first == key)
                return value.second;
        return otherwise;
    }
    float number(const char* key, float otherwise = 0.0f) const
    {
        const std::string text = get(key);
        return text.empty() ? otherwise : float(std::atof(text.c_str()));
    }
    int whole(const char* key, int otherwise = 0) const { return int(std::lround(number(key, float(otherwise)))); }
};

std::vector<Section> sections(const std::string& text)
{
    std::vector<Section> out;
    std::istringstream in(text);
    for (std::string line; std::getline(in, line);)
    {
        line = trim(line);
        if (line.empty() || line[0] == '#')
            continue;
        if (line[0] == '[' && line.back() == ']')
        {
            const std::string head = trim(line.substr(1, line.size() - 2));
            const std::size_t space = head.find(' ');
            out.push_back({ head.substr(0, space), space == std::string::npos ? "" : trim(head.substr(space + 1)), {} });
            continue;
        }
        const std::size_t equals = line.find('=');
        if (equals != std::string::npos && !out.empty())
            out.back().values.emplace_back(trim(line.substr(0, equals)), trim(line.substr(equals + 1)));
    }
    return out;
}

int roundTo(float amount, int step)
{
    return int(std::lround(amount / float(step))) * step;
}

constexpr int kMoneyStep = 50;   // prices and prizes worked out are rounded to this

}  // namespace

const char* kindName(Kind kind)
{
    return kKindNames[int(kind)];
}

bool isTest(Kind kind)
{
    return kind == Kind::Line || kind == Kind::Band || kind == Kind::Look || kind == Kind::Wreck;
}

bool isStory(Kind kind)
{
    return isTest(kind) || kind == Kind::Duel || kind == Kind::Escape;
}

int subIndex(const std::string& sub)
{
    for (int k = 0; k < int(sizeof kSubs / sizeof *kSubs); ++k)
        if (sub == kSubs[k])
            return k;
    return -1;
}

std::string money(int amount)
{
    std::string digits = std::to_string(std::abs(amount));
    for (int at = int(digits.size()) - 3; at > 0; at -= 3)
        digits.insert(std::size_t(at), ",");
    return (amount < 0 ? "-$" : "$") + digits;
}

const Car* Data::car(const std::string& folder) const
{
    for (const Car& one : cars)
        if (one.folder == folder)
            return &one;
    return nullptr;
}

const Track* Data::track(const std::string& name) const
{
    for (const Track& one : tracks)
        if (one.name == name)
            return &one;
    return nullptr;
}

const Event* Data::event(const std::string& id) const
{
    for (const Event& one : events)
        if (one.id == id)
            return &one;
    return nullptr;
}

std::string readData(const std::string& cars, const std::string& events, const std::string& story, Data& out)
{
    out = Data();
    std::istringstream in(cars);
    for (std::string line; std::getline(in, line);)
    {
        line = trim(line);
        if (line.empty() || line[0] == '#')
            continue;
        const std::vector<std::string> part = split(line, '|');
        if (part.size() < 6)
            return "cars.txt: a line without its six parts: " + line;
        Car car;
        car.folder = part[0];
        car.name = part[1];
        car.sub = part[2];
        car.price = std::atoi(part[3].c_str());
        car.use = part[4];
        const std::vector<std::string> stats = words(part[5]);
        for (std::size_t k = 0; k < 3 && k < stats.size(); ++k)
            car.stat[k] = float(std::atof(stats[k].c_str()));
        car.drag = part.size() > 6 ? float(std::atof(part[6].c_str())) : 0.0f;
        if (car.drag <= 0.0f)
            return "cars.txt: " + car.folder + " has no time for 400 m";
        if (subIndex(car.sub) < 0 || car.price <= 0)
            return "cars.txt: " + car.folder + " has no class or price";
        out.cars.push_back(car);
    }
    for (const Section& s : sections(events))
    {
        if (s.kind == "track")
        {
            out.tracks.push_back({ s.name, s.get("folder"), s.number("length") });
            continue;
        }
        if (s.kind != "event")
            continue;
        Event e;
        e.id = s.name;
        const std::string type = s.get("type");
        int kind = 0;
        while (kind < kKindCount && type != kKindNames[kind])
            ++kind;
        if (kind == kKindCount)
            return "events.txt: " + e.id + " has no type " + type;
        e.kind = Kind(kind);
        e.chapter = s.whole("chapter");
        e.title = s.get("title");
        e.track = s.get("track");
        e.start = s.number("start");
        e.length = s.number("length");
        e.laps = s.whole("laps");
        e.hour = s.whole("hour", 12);
        e.wet = s.whole("wet") != 0;
        e.backward = s.whole("backward") != 0;
        e.mirror = s.whole("mirror") != 0;
        e.traffic = s.whole("traffic") != 0;
        e.opponents = s.whole("opponents", e.kind == Kind::Drag ? 1 : e.kind == Kind::Checkpoint ? 0 : 7);
        e.police = s.whole("police");
        e.sub = s.get("class", "AAA");
        e.rivals = s.get("rivals", e.sub.c_str());
        e.skill = s.number("skill", 0.5f);
        e.prize = s.whole("prize");
        e.fee = s.whole("fee");
        e.limit = s.number("limit");
        e.band = s.number("band");
        e.gates = s.whole("gates");
        for (const std::string& one : words(s.get("splits")))
            e.splits.push_back(float(std::atof(one.c_str())));
        if ((e.kind == Kind::Checkpoint || e.kind == Kind::LastCar) && e.gates < 1)
            return "events.txt: " + e.id + " has no gates";
        if (e.kind == Kind::Checkpoint && int(e.splits.size()) != e.gates)
            return "events.txt: " + e.id + " needs a time in splits for each gate";
        if (e.length <= 0.0f)
            return "events.txt: " + e.id + " has no length";
        e.arrests = s.whole("arrests");
        e.wrecks = s.whole("wrecks");
        e.rival = s.get("rival");
        e.driver = s.get("driver");
        e.archetype = s.get("archetype");
        e.prizeCar = s.get("prize_car");
        e.needs = s.get("if");
        e.replaces = s.get("replaces");
        if (!out.track(e.track))
            return "events.txt: " + e.id + " is on a track not listed: " + e.track;
        if (e.length <= 0.0f || subIndex(e.sub) < 0 || subIndex(e.rivals) < 0)
            return "events.txt: " + e.id + " has no length or class";
        if (!e.rival.empty() && !out.car(e.rival))
            return "events.txt: " + e.id + " has a rival car not listed: " + e.rival;
        if (!e.prizeCar.empty() && !out.car(e.prizeCar))
            return "events.txt: " + e.id + " has a prize car not listed: " + e.prizeCar;
        out.events.push_back(e);
    }
    for (const Section& s : sections(story))
    {
        if (s.kind == "chapter")
        {
            const int number = std::atoi(s.name.c_str());
            if (number < 1 || number > rule::kChapters)
                return "story.txt: no chapter " + s.name;
            Chapter& c = out.chapters[std::size_t(number - 1)];
            c.title = s.get("title");
            c.place = s.get("place");
            c.start = words(s.get("shop"));
            c.middle = words(s.get("middle"));
            c.bonus = s.get("bonus");
            if (!c.bonus.empty() && !out.car(c.bonus))
                return "story.txt: chapter " + s.name + " gives a car not listed: " + c.bonus;
            continue;
        }
        if (s.kind != "slide")
            continue;
        Slide slide;
        slide.id = s.name;
        slide.when = s.get("when");
        slide.needs = s.get("if");
        slide.art = s.get("art");
        slide.speaker = s.get("speaker");
        slide.caption = s.get("caption");
        for (const auto& value : s.values)
        {
            if (value.first == "text")
                slide.lines.push_back(value.second);
            if (value.first != "choice")
                continue;
            // text | flag | cash | suspicion
            const std::vector<std::string> part = split(value.second, '|');
            Choice choice;
            choice.text = part[0];
            choice.flag = part.size() > 1 ? part[1] : "";
            choice.cash = part.size() > 2 ? std::atoi(part[2].c_str()) : 0;
            choice.suspicion = part.size() > 3 ? float(std::atof(part[3].c_str())) : 0.0f;
            slide.choices.push_back(choice);
        }
        if (slide.when != "begin" && slide.when.rfind("chapter", 0) != 0)
        {
            const std::size_t colon = slide.when.find(':');
            if (colon == std::string::npos || !out.event(slide.when.substr(colon + 1)))
                return "story.txt: " + slide.id + " waits for something unknown: " + slide.when;
        }
        out.slides.push_back(slide);
    }
    if (out.cars.empty() || out.events.empty() || !out.car(kLoaner))
        return "the career's files are empty";
    for (int c = 1; c <= rule::kChapters; ++c)
    {
        int tests = 0, bosses = 0, free = 0;
        for (const Event& e : out.events)
            if (e.chapter == c)
            {
                tests += isTest(e.kind);
                bosses += e.kind == Kind::Duel;
                free += !isStory(e.kind) && e.replaces.empty();
            }
        if (tests != 1 || bosses < 1 || free < rule::kEventsForTest)
            return "events.txt: chapter " + std::to_string(c) + " needs three events, one test and a boss";
    }
    return std::string();
}

bool Tuning::stock() const
{
    if (level[0] || level[1] || level[2])
        return false;
    if (!gearbox)
        return true;
    return final == 0 && std::all_of(gear.begin(), gear.end(), [](int g) { return g == 0; });
}

float tunedStat(const Car& car, const Tuning& tuning, int stat)
{
    const int level = std::clamp(tuning.level[std::size_t(stat)], 0, rule::kLevels);
    const float gain = stat == 0 ? kTorqueGain[level] : stat == 1 ? kTopGain[level] : kGripGain[level] * 1.5f;
    // The bars are shares of the best car: a low one still shows its gain.
    return std::min(1.0f, car.stat[stat] * (1.0f + gain) + gain * 0.10f);
}

/* ---------------------------------------------------------------------------
 * The save
 * ------------------------------------------------------------------------- */

namespace
{
constexpr const char* kSaveHead = "nfs3-career 1";

std::string joined(const std::set<std::string>& set)
{
    std::string out;
    for (const std::string& one : set)
        out += (out.empty() ? "" : " ") + one;
    return out;
}

/* So that a save cut short or damaged is not taken for a whole one. */
unsigned checksum(const std::string& text)
{
    unsigned h = 2166136261u;
    for (unsigned char c : text)
        h = (h ^ c) * 16777619u;
    return h;
}
}  // namespace

std::string writeSave(const Save& s)
{
    std::ostringstream out;
    out << kSaveHead << "\nstarted = " << s.started << "\ncash = " << s.cash << "\nchapter = " << s.chapter
        << "\nsuspicion = " << s.suspicion << "\ncurrent = " << s.current << "\npending = " << s.pending
        << "\nraces = " << s.races << "\nwins = " << s.wins << "\nflags = " << joined(s.flags)
        << "\nseen = " << joined(s.seen) << "\n";
    for (const auto& one : s.best)
        out << "event = " << one.first << " " << one.second << "\n";
    for (const auto& one : s.cars)
    {
        const Owned& o = one.second;
        out << "car = " << one.first << " " << o.paid << " " << o.impounded;
        for (int level : o.tuning.level)
            out << " " << level;
        out << " " << o.tuning.gearbox << " " << o.tuning.final;
        for (int gear : o.tuning.gear)
            out << " " << gear;
        out << " " << o.shields << " " << o.nitro << "\n";
    }
    const std::string body = out.str();
    return body + "end = " + std::to_string(checksum(body)) + "\n";
}

bool readSave(const std::string& text, Save& out)
{
    const std::size_t end = text.rfind("end = ");
    if (text.rfind(kSaveHead, 0) != 0 || end == std::string::npos
        || std::strtoul(text.c_str() + end + 6, nullptr, 10) != checksum(text.substr(0, end)))
        return false;
    Save s;
    std::istringstream in(text.substr(0, end));
    for (std::string line; std::getline(in, line);)
    {
        const std::size_t equals = line.find(" = ");
        const std::string key = line.substr(0, equals == std::string::npos ? line.size() : equals);
        const std::string value = equals == std::string::npos ? "" : trim(line.substr(equals + 3));
        if (key == "started") s.started = value == "1";
        else if (key == "cash") s.cash = std::max(0, std::atoi(value.c_str()));
        else if (key == "chapter") s.chapter = std::clamp(std::atoi(value.c_str()), 1, rule::kChapters);
        else if (key == "suspicion") s.suspicion = std::clamp(float(std::atof(value.c_str())), 0.0f, rule::kExposedAt);
        else if (key == "current") s.current = value;
        else if (key == "pending") s.pending = value;
        else if (key == "races") s.races = std::atoi(value.c_str());
        else if (key == "wins") s.wins = std::atoi(value.c_str());
        else if (key == "flags" || key == "seen")
        {
            for (const std::string& word : words(value))
                (key == "flags" ? s.flags : s.seen).insert(word);
        }
        else if (key == "event")
        {
            const std::vector<std::string> part = words(value);
            if (part.size() == 2)
                s.best[part[0]] = std::atoi(part[1].c_str());
        }
        else if (key == "car")
        {
            std::istringstream car(value);
            std::string folder;
            Owned o;
            car >> folder >> o.paid >> o.impounded;
            for (int& level : o.tuning.level)
            {
                car >> level;
                level = std::clamp(level, 0, rule::kLevels);
            }
            car >> o.tuning.gearbox >> o.tuning.final;
            o.tuning.final = std::clamp(o.tuning.final, -kGearSteps, kGearSteps);
            for (int& gear : o.tuning.gear)
            {
                car >> gear;
                gear = std::clamp(gear, -kGearSteps, kGearSteps);
            }
            if (!car.fail() && !folder.empty())
            {
                if (car >> o.shields)             // a save from before them has none
                    o.shields = std::clamp(o.shields, 0, rule::kMostShields);
                else
                    o.shields = 0;
                if (!(car >> o.nitro))
                    o.nitro = false;
                s.cars[folder] = o;
            }
        }
    }
    out = s;
    return true;
}

/* ---------------------------------------------------------------------------
 * What is open
 * ------------------------------------------------------------------------- */

void Career::begin()
{
    save = Save();
    save.started = true;
    if (allOpen)
        save.cash = 5000000;
}

bool Career::needsMet(const std::string& needs) const
{
    for (const std::string& word : words(needs))
    {
        const bool without = word[0] == '!';
        if (flag(without ? word.substr(1) : word) == without)
            return false;
    }
    return true;
}

std::vector<const Event*> Career::chapterEvents(int chapter) const
{
    std::vector<const Event*> out;
    for (const Event& e : m_data.events)
        if (e.chapter == chapter && !isStory(e.kind) && e.replaces.empty())
        {
            const Event* shown = &e;
            // One the story puts in its place, while what that takes is so.
            for (const Event& other : m_data.events)
                if (other.replaces == e.id && needsMet(other.needs))
                    shown = &other;
            out.push_back(shown);
        }
    return out;
}

const Event* Career::chapterTest(int chapter) const
{
    for (const Event& e : m_data.events)
        if (e.chapter == chapter && isTest(e.kind))
            return &e;
    return nullptr;
}

std::vector<const Event*> Career::chapterBosses(int chapter) const
{
    std::vector<const Event*> out;
    for (const Event& e : m_data.events)
        if (e.chapter == chapter && (e.kind == Kind::Duel || e.kind == Kind::Escape))
            out.push_back(&e);
    return out;
}

int Career::completed(int chapter) const
{
    int count = 0;
    for (const Event& e : m_data.events)
        if (e.chapter == chapter && !isStory(e.kind) && e.replaces.empty())
        {
            bool one = done(e.id);
            for (const Event& other : m_data.events)
                one = one || (other.replaces == e.id && done(other.id));
            count += one;
        }
    return count;
}

std::string Career::closedBecause(const Event& e) const
{
    if (e.id == "recovery")
    {
        for (const auto& car : save.cars)
            if (car.second.impounded)
                return std::string();
        return "None of your cars is in the yard";
    }
    if (allOpen)
        return std::string();
    if (e.chapter > save.chapter)
        return "Beat the boss of chapter " + std::to_string(e.chapter - 1);
    if (!needsMet(e.needs))
        return "Not open to you";
    if (!isStory(e.kind))
        return std::string();
    const int left = rule::kEventsForTest - completed(e.chapter);
    if (left > 0)
        return "Complete " + std::to_string(left) + (left == 1 ? " more event" : " more events");
    if (isTest(e.kind))
        return std::string();
    if (const Event* test = chapterTest(e.chapter); test && !done(test->id))
        return "First: " + test->title;
    for (const Event* boss : chapterBosses(e.chapter))
    {
        if (boss == &e)
            break;
        if (!done(boss->id))
            return "First: " + boss->title;
    }
    return std::string();
}

bool Career::open(const Event& event) const
{
    return closedBecause(event).empty();
}

bool Career::letsIn(const Event& event, const Car& car) const
{
    if (event.kind == Kind::Cop)
        return true;   // the car is Nolan's
    if (!event.rival.empty() && car.folder == event.rival)
        return false;  // both would drive the one tuned file (native_career_race.cpp)
    // The recovery race is there for whoever has lost everything else: the basic car always gets in.
    return subIndex(car.sub) <= subIndex(event.sub) || (event.id == "recovery" && car.folder == kLoaner);
}

bool Career::finishedAll() const
{
    const std::vector<const Event*> last = chapterBosses(rule::kChapters);
    return !last.empty() && done(last.back()->id);
}

/* ---------------------------------------------------------------------------
 * Cars and money
 * ------------------------------------------------------------------------- */

bool Career::unlocked(const Car& car) const
{
    if (car.use != "shop")
        return false;
    if (allOpen)
        return true;
    auto in = [&](const std::vector<std::string>& list) {
        return std::any_of(list.begin(), list.end(),
                           [&](const std::string& one) { return one == car.sub || one == car.folder; });
    };
    for (int c = 1; c <= save.chapter; ++c)
    {
        const Chapter& chapter = m_data.chapters[std::size_t(c - 1)];
        if (in(chapter.start) || (completed(c) >= rule::kEventsForMiddle && in(chapter.middle)))
            return true;
    }
    return false;
}

std::vector<const Car*> Career::shop() const
{
    std::vector<const Car*> out;
    for (const Car& car : m_data.cars)
        if (unlocked(car))
            out.push_back(&car);
    std::stable_sort(out.begin(), out.end(), [](const Car* a, const Car* b) { return a->price < b->price; });
    return out;
}

std::string Career::cheapestShopCar() const
{
    const std::vector<const Car*> cars = shop();
    return cars.empty() ? std::string() : cars.front()->folder;
}

bool Career::giveCar(const std::string& folder, Reward& reward)
{
    const Car* car = m_data.car(folder);
    if (!car)
        return false;
    if (!owns(folder))
    {
        save.cars[folder] = Owned();
        reward.car = folder;
        return true;
    }
    // Bought already: its worth instead, and out of the yard if it was there.
    save.cars[folder].impounded = false;
    const int worth = roundTo(float(car->price) * rule::kResale, kMoneyStep);
    save.cash += worth;
    reward.bonus += worth;
    reward.notes.push_back("You have the " + car->name + " already  +" + money(worth));
    return false;
}

bool Career::buy(const std::string& folder)
{
    const Car* car = m_data.car(folder);
    if (!car || !unlocked(*car) || owns(folder) || save.cash < car->price)
        return false;
    save.cash -= car->price;
    Owned owned;
    owned.paid = car->price;
    save.cars[folder] = owned;
    save.current = folder;
    return true;
}

int Career::resale(const std::string& folder) const
{
    const Car* car = m_data.car(folder);
    const auto it = save.cars.find(folder);
    if (!car || it == save.cars.end() || folder == kLoaner)
        return 0;
    // One won is worth its price too; its parts are in `paid`.
    const float worth = std::max(float(it->second.paid), float(car->price));
    return roundTo((worth + float(it->second.shields * shieldPrice(folder))) * rule::kResale, kMoneyStep);
}

bool Career::sell(const std::string& folder)
{
    const auto it = save.cars.find(folder);
    const Car* car = m_data.car(folder);
    if (it == save.cars.end() || !car || it->second.impounded || folder == kLoaner || car->use == "prize"
        || folder == "diab")
        return false;
    save.cash += resale(folder);
    save.cars.erase(it);
    if (save.current == folder)
        save.current.clear();
    ensureCar();
    return true;
}

int Career::upgradePrice(const std::string& folder, int part) const
{
    const Car* car = m_data.car(folder);
    const auto it = save.cars.find(folder);
    if (!car || it == save.cars.end())
        return 0;
    const int level = it->second.tuning.level[std::size_t(part)];
    return level >= rule::kLevels ? 0 : roundTo(float(car->price) * rule::kLevelShare[part][level], kMoneyStep);
}

bool Career::upgrade(const std::string& folder, int part)
{
    const int price = upgradePrice(folder, part);
    if (price <= 0 || price > save.cash || save.cars[folder].impounded)
        return false;
    Owned& owned = save.cars[folder];
    if (owned.paid == 0)
        owned.paid = m_data.car(folder)->price;   // one won: its parts are added to its worth
    save.cash -= price;
    owned.paid += price;
    ++owned.tuning.level[std::size_t(part)];
    return true;
}

int Career::gearboxPrice(const std::string& folder) const
{
    const Car* car = m_data.car(folder);
    const auto it = save.cars.find(folder);
    return !car || it == save.cars.end() || it->second.tuning.gearbox
               ? 0 : roundTo(float(car->price) * rule::kGearboxShare, kMoneyStep);
}

bool Career::buyGearbox(const std::string& folder)
{
    const int price = gearboxPrice(folder);
    if (price <= 0 || price > save.cash || save.cars[folder].impounded)
        return false;
    Owned& owned = save.cars[folder];
    if (owned.paid == 0)
        owned.paid = m_data.car(folder)->price;
    save.cash -= price;
    owned.paid += price;
    owned.tuning.gearbox = true;
    return true;
}

int Career::nitroPrice(const std::string& folder) const
{
    const Car* car = m_data.car(folder);
    const auto it = save.cars.find(folder);
    const int sub = car ? subIndex(car->sub) : -1;
    return sub < 0 || it == save.cars.end() || it->second.nitro ? 0 : rule::kNitroPrice[sub];
}

bool Career::buyNitro(const std::string& folder)
{
    const int price = nitroPrice(folder);
    if (price <= 0 || price > save.cash || save.cars[folder].impounded)
        return false;
    Owned& owned = save.cars[folder];
    if (owned.paid == 0)
        owned.paid = m_data.car(folder)->price;
    save.cash -= price;
    owned.paid += price;
    owned.nitro = true;
    return true;
}

int Career::shieldPrice(const std::string& folder) const
{
    const Car* car = m_data.car(folder);
    const int sub = car ? subIndex(car->sub) : -1;
    return sub < 0 ? 0 : rule::kShieldPrice[sub];
}

bool Career::buyShield(const std::string& folder)
{
    const int price = shieldPrice(folder);
    const auto it = save.cars.find(folder);
    if (price <= 0 || price > save.cash || it == save.cars.end() || it->second.impounded
        || it->second.shields >= rule::kMostShields)
        return false;
    save.cash -= price;
    ++it->second.shields;
    return true;
}

bool Career::useShield()
{
    const auto it = save.cars.find(save.current);
    if (it == save.cars.end() || it->second.shields <= 0)
        return false;
    --it->second.shields;
    return true;
}

int Career::releasePrice(const std::string& folder) const
{
    const Car* car = m_data.car(folder);
    return car && owns(folder) && save.cars.at(folder).impounded
               ? roundTo(float(car->price) * rule::kImpoundShare, kMoneyStep) : 0;
}

bool Career::release(const std::string& folder, bool paid)
{
    const int price = releasePrice(folder);
    if (price <= 0 || (paid && price > save.cash))
        return false;
    if (paid)
        save.cash -= price;
    save.cars[folder].impounded = false;
    save.current = folder;
    return true;
}

void Career::ensureCar()
{
    const auto now = save.cars.find(save.current);
    if (now != save.cars.end() && !now->second.impounded)
        return;
    save.current.clear();
    int best = -1;
    for (const auto& one : save.cars)
    {
        const Car* car = m_data.car(one.first);
        if (car && !one.second.impounded && car->price > best && one.first != "diab")
        {
            best = car->price;
            save.current = one.first;
        }
    }
    // Nothing left to drive, and no money for the cheapest: the basic car.
    if (save.current.empty())
    {
        const Car* cheapest = m_data.car(cheapestShopCar());
        const bool impounded = std::any_of(save.cars.begin(), save.cars.end(),
                                           [](const auto& one) { return one.second.impounded; });
        if (impounded || !cheapest || save.cash < cheapest->price)
        {
            save.cars[kLoaner] = Owned();
            save.current = kLoaner;
        }
    }
}

/* ---------------------------------------------------------------------------
 * Races
 * ------------------------------------------------------------------------- */

int Career::fee(const Event& event) const
{
    // Always something to enter: with too little money the fee is let go.
    return event.fee <= save.cash ? event.fee : 0;
}

int Career::enter(const Event& event)
{
    const int paid = fee(event);
    m_feeLetGo = paid < event.fee;
    save.cash -= paid;
    save.pending = event.id;
    ++save.races;
    return paid;
}

void Career::addSuspicion(float by)
{
    if (by > 0.0f && flag("danny_friend"))
        by *= rule::kFriendShare;
    save.suspicion = std::clamp(save.suspicion + by, 0.0f, rule::kExposedAt);
}

void Career::impoundCurrent(Reward& reward)
{
    reward.exposed = true;
    const auto it = save.cars.find(save.current);
    if (it == save.cars.end() || save.current == kLoaner)
        return;   // the basic car is not worth towing
    it->second.impounded = true;
    reward.impounded = save.current;
    if (!owns(kLoaner))
        save.cars[kLoaner] = Owned();   // let into every race, the one for the car taken too
    ensureCar();
}

void Career::openChapter(Reward& reward)
{
    if (save.chapter >= rule::kChapters)
        return;
    const std::vector<const Event*> bosses = chapterBosses(save.chapter);
    if (std::all_of(bosses.begin(), bosses.end(), [&](const Event* e) { return done(e->id); }))
    {
        ++save.chapter;
        reward.notes.push_back("Chapter " + std::to_string(save.chapter) + " is open: "
                               + m_data.chapters[std::size_t(save.chapter - 1)].title);
    }
}

Reward Career::settle(const Event& event, const Outcome& outcome)
{
    Reward reward;
    save.pending.clear();
    save.suspicion = 0.0f;   // forgotten after every race
    const bool won = outcome.finished && outcome.place == 1 && !outcome.arrested && !outcome.timedOut;
    switch (event.kind)
    {
    case Kind::Circuit:
    case Kind::Sprint:
    case Kind::LastCar:
        reward.completed = outcome.finished && outcome.place <= rule::kPodium;
        break;
    case Kind::Checkpoint:
        reward.completed = outcome.finished && !outcome.timedOut;
        break;
    case Kind::Pursuit:
        // With a grid of rivals a place on the podium; against one, it is him or you.
        reward.completed = outcome.finished && !outcome.arrested
                           && outcome.place <= (event.opponents > 1 ? rule::kPodium : 1);
        break;
    case Kind::Cop:
        reward.completed = outcome.arrests >= event.arrests && !outcome.timedOut;
        break;
    case Kind::Line:
    case Kind::Band:
        reward.completed = outcome.finished && outcome.place <= (event.kind == Kind::Band ? 1 : rule::kPodium)
                           && outcome.exposure < 1.0f;
        break;
    case Kind::Look:
        reward.completed = outcome.finished && outcome.exposure < 1.0f;
        break;
    case Kind::Wreck:
        reward.completed = won && outcome.wrecked >= event.wrecks;
        break;
    case Kind::Drag:
    case Kind::Duel:
        reward.completed = won;
        break;
    case Kind::Escape:
        reward.completed = outcome.finished && !outcome.arrested && !outcome.timedOut;
        break;
    }
    if (event.id == "recovery")
        reward.completed = won;
    const bool before = done(event.id);
    reward.first = reward.completed && !before;
    const bool middleBefore = event.chapter > 0 && completed(event.chapter) >= rule::kEventsForMiddle;
    const int place = std::clamp(outcome.place, 1, 8);

    // Money: a place pays in a full grid, the rest pay only when completed; an arrest pays nothing.
    float share = 0.0f;
    const bool placePays = event.kind == Kind::Circuit || event.kind == Kind::Sprint || event.kind == Kind::LastCar
                           || (event.kind == Kind::Pursuit && event.opponents > 1);
    if (outcome.finished && !outcome.arrested && !outcome.timedOut && placePays && event.id != "recovery")
        share = rule::kPlaceShare[place - 1];
    else if (reward.completed)
        share = 1.0f;
    if (m_feeLetGo && !reward.completed)
        share = 0.0f;   // entered for nothing: it pays when it is won, not for being there
    m_feeLetGo = false;
    if (before)
        share *= rule::kReplayShare;
    reward.prize = roundTo(float(event.prize) * share, kMoneyStep);
    if (reward.prize > 0)
    {
        auto extra = [&](float part, const std::string& note) {
            const int amount = roundTo(float(event.prize) * part, 10);
            if (amount <= 0)
                return;
            reward.bonus += amount;
            reward.notes.push_back(note + "  +" + money(amount));
        };
        if (const int misses = std::min(outcome.nearMisses, rule::kNearMissesPaid); misses > 0)
            extra(rule::kNearMissShare * float(misses), std::to_string(misses) + (misses == 1 ? " near miss" : " near misses"));
        if (outcome.perfectStart)
            extra(rule::kPerfectStartShare, "Perfect start");
        if (outcome.clean)
            extra(rule::kCleanShare, "Clean run");
        if (outcome.perfectShifts > 0)
            extra(rule::kDragShiftShare * float(outcome.perfectShifts), std::to_string(outcome.perfectShifts) + " perfect shifts");
    }
    save.cash += reward.prize + reward.bonus;
    if (won)
        ++save.wins;

    if (reward.completed && event.id == "recovery")
    {
        for (auto& one : save.cars)
            if (one.second.impounded)
            {
                reward.car = one.first;
                break;
            }
        if (!reward.car.empty())
            release(reward.car, false);
        return reward;   // it can be raced again another time: not marked as completed
    }
    if (reward.completed)
    {
        int& best = save.best[event.id];
        best = best == 0 ? place : std::min(best, place);
        if (reward.first && !event.prizeCar.empty())
        {
            giveCar(event.prizeCar, reward);
            save.current = event.prizeCar;
        }
    }
    if (event.chapter > 0 && event.chapter <= rule::kChapters)
    {
        const Chapter& chapter = m_data.chapters[std::size_t(event.chapter - 1)];
        if (reward.first && !middleBefore && completed(event.chapter) >= rule::kEventsForMiddle && !chapter.middle.empty())
            reward.notes.push_back("New cars in the shop");
        if (reward.first && !isStory(event.kind))
        {
            const int count = completed(event.chapter);
            if (count == rule::kEventsForTest)
                reward.notes.push_back("A new event is open: " + chapterTest(event.chapter)->title);
            const std::string bonusFlag = "bonus" + std::to_string(event.chapter);
            if (count == int(chapterEvents(event.chapter).size()) && !chapter.bonus.empty() && !flag(bonusFlag))
            {
                save.flags.insert(bonusFlag);
                reward.notes.push_back("Every event completed: a car is yours");
                giveCar(chapter.bonus, reward);
            }
        }
    }
    // A test's bar filled: they know the player.
    if (isTest(event.kind) && outcome.exposure >= 1.0f)
        impoundCurrent(reward);
    // The recorder left in the Diablo: found and destroyed if Grizzly wins the second race first.
    if (event.id == "c3_boss2" && flag("recorder_left"))
    {
        save.flags.erase("recorder_left");
        save.flags.insert(reward.completed ? "recorder" : "recorder_gone");
        reward.notes.push_back(reward.completed ? "The recorder was still in the glove compartment"
                                                : "Grizzly has found the recorder");
    }
    if (event.id == "c3_boss2" && reward.first)
    {
        const std::string won = reward.car;
        giveCar("diab", reward);
        reward.car = won;
        reward.notes.push_back("The Diablo SV is yours again");
    }
    openChapter(reward);
    ensureCar();
    return reward;
}

Reward Career::abandon(const Event& event)
{
    Outcome left;
    left.place = 8;
    return settle(event, left);
}

/* ---------------------------------------------------------------------------
 * The story
 * ------------------------------------------------------------------------- */

const Slide* Career::nextSlide() const
{
    for (const Slide& slide : m_data.slides)
    {
        if (save.seen.count(slide.id) || !needsMet(slide.needs))
            continue;
        bool due = false;
        if (slide.when == "begin")
            due = save.started;
        else if (slide.when.rfind("chapter:", 0) == 0)
            due = false;
        else if (slide.when.rfind("won:", 0) == 0)
            due = done(slide.when.substr(4));
        else if (slide.when.rfind("open:", 0) == 0)
        {
            const Event* event = m_data.event(slide.when.substr(5));
            due = event && open(*event) && !done(event->id);
        }
        if (due)
            return &slide;
    }
    return nullptr;
}

void Career::sawSlide(const Slide& slide, int choice)
{
    save.seen.insert(slide.id);
    if (choice < 0 || choice >= int(slide.choices.size()))
        return;
    const Choice& made = slide.choices[std::size_t(choice)];
    if (!made.flag.empty())
        save.flags.insert(made.flag);
    save.cash += made.cash;
    if (made.suspicion != 0.0f)
        addSuspicion(made.suspicion);
    if (save.suspicion >= rule::kExposedAt)
        save.suspicion = rule::kExposedAt - 1.0f;   // a word alone does not cost a car
}

}  // namespace career
}  // namespace nfs3hp
