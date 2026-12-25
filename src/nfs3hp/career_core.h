#ifndef NFS3HP_CAREER_CORE_H_
#define NFS3HP_CAREER_CORE_H_

#include <array>
#include <map>
#include <set>
#include <string>
#include <vector>

/* The career (Single Player > Career), its rules alone: what is open, what is
 * won, what things cost, and the save.  Nothing here knows of the game's
 * memory, so tools/career_checks builds and tests it on its own.  Its data is
 * plain text in assets/career (cars.txt, events.txt, story.txt; CAREER.md says
 * what each key is).  native_career_race.cpp runs the races,
 * native_career_menu.cpp the screens, career_tune.cpp the tuned cars. */
namespace nfs3hp
{
namespace career
{

/* Every number the rules turn on that is not in the data files. */
namespace rule
{
constexpr int kStartCash = 30000;
constexpr int kChapters = 4;
constexpr int kEventsForMiddle = 2;      // events completed that open the chapter's second class
constexpr int kEventsForTest = 3;        // and its test, then its boss
constexpr int kPodium = 3;               // the last place that completes an event with a full grid
constexpr float kResale = 0.60f;         // of what was paid for the car and its parts
constexpr float kReplayShare = 0.60f;    // of the prize, for an event completed before
constexpr float kImpoundShare = 0.25f;   // of the car's price, to get it back
constexpr int kLevels = 3;               // of each upgrade
// What each level costs, a share of the car's price: acceleration, top speed, handling.
constexpr float kLevelShare[3][kLevels] = { { 0.06f, 0.10f, 0.14f }, { 0.04f, 0.07f, 0.09f }, { 0.03f, 0.05f, 0.07f } };
constexpr float kGearboxShare = 0.10f;
// EMP shields: used up one a press, what one costs by its car's class, C to AAA.
constexpr int kShieldPrice[7] = { 500, 800, 1500, 2000, 4000, 7000, 10000 };
constexpr int kNitroPrice[7] = { 5000, 10000, 17000, 25000, 40000, 60000, 80000 };   // a bottle, for good, C to AAA
constexpr int kMostShields = 9;          // a car carries
// Prize money by place, a share of the first prize.
constexpr float kPlaceShare[8] = { 1.0f, 0.70f, 0.50f, 0.30f, 0.24f, 0.20f, 0.17f, 0.15f };
// Small money for driving well, shares of the event's first prize.
constexpr float kNearMissShare = 0.005f, kPerfectStartShare = 0.02f, kCleanShare = 0.05f;
constexpr int kNearMissesPaid = 10;
constexpr float kDragShiftShare = 0.01f;
// The suspicion bar, 0 to 100: it fills in a test, and is empty again after every race.
constexpr float kExposedAt = 100.0f;
constexpr float kFriendShare = 0.6f;     // of how fast it fills, while Danny keeps quiet for you
constexpr int kDannyCash = 8000;
}  // namespace rule

enum class Kind
{
    Circuit, Sprint, Checkpoint, LastCar, Drag, Pursuit,     // chosen freely
    Cop,                                                     // Hot Pursuit from the other side
    Line, Band, Look, Wreck,                                 // the tests: how each boss could know you
    Duel, Escape,                                            // one against one; the last run from Boyd
};
const char* kindName(Kind kind);
bool isTest(Kind kind);
/* The tests, bosses and the last run: no fee. */
bool isStory(Kind kind);

struct Car
{
    std::string folder, name, sub, use;   // use: shop, prize, police, none
    int price = 0;
    float stat[3] = {};                    // acceleration, top speed, handling: 0 to 1
    float drag = 0.0f;                     // s it needs for 400 m
};

struct Track
{
    std::string name, folder;
    float length = 0.0f;
};

struct Event
{
    std::string id, title, track, sub, rivals;   // sub: the best class let in; rivals: the class they drive
    Kind kind = Kind::Circuit;
    int chapter = 0;
    float start = 0.0f, length = 0.0f;           // m along the road; laps 0: from a point to a point
    int laps = 0, hour = 12;
    bool wet = false, backward = false, mirror = false, traffic = false;
    int opponents = 7, police = 0;
    float skill = 0.5f;
    int prize = 0, fee = 0;
    float limit = 0.0f, band = 0.0f;             // s; 0 for none
    int gates = 0, arrests = 0, wrecks = 0;
    std::vector<float> splits;                   // checkpoint: each gate's part of the limit, s
    std::string rival, driver, archetype;        // a boss's car, name and way of driving
    std::string prizeCar, needs, replaces;       // needs: a flag it takes ("!flag": without it)
};

struct Chapter
{
    std::string title, place;
    std::vector<std::string> start, middle;      // what the shop opens: classes or folders
    std::string bonus;                           // the car for completing every event
};

struct Choice
{
    std::string text, flag;
    int cash = 0;
    float suspicion = 0.0f;
};

/* A page of the story: a picture (assets/career/art), who speaks and what. */
struct Slide
{
    std::string id, when, needs, art, speaker, caption;
    std::vector<std::string> lines;
    std::vector<Choice> choices;
};

struct Data
{
    std::vector<Car> cars;
    std::vector<Track> tracks;
    std::vector<Event> events;
    std::vector<Slide> slides;
    std::array<Chapter, rule::kChapters> chapters;

    const Car* car(const std::string& folder) const;
    const Track* track(const std::string& name) const;
    const Event* event(const std::string& id) const;
};

/* The three files read; what is wrong with them, "" when nothing is. */
std::string readData(const std::string& cars, const std::string& events, const std::string& story, Data& out);

constexpr int kGears = 6;
struct Tuning
{
    std::array<int, 3> level{};                  // acceleration, top speed, handling: 0 to rule::kLevels
    bool gearbox = false;
    int final = 0;                               // -10 (acceleration) to 10 (top speed)
    std::array<int, kGears> gear{};              // -10 (short) to 10 (long) each

    bool stock() const;
};
constexpr int kGearSteps = 10;

struct Owned
{
    Tuning tuning;
    int paid = 0;                                // for it and its parts; 0 for one won
    bool impounded = false;
    bool nitro = false;                          // its own bottle; a car without one has no nitro in the career
    int shields = 0;                             // EMP shields it carries
};

struct Save
{
    bool started = false;
    int cash = rule::kStartCash;
    int chapter = 1;
    float suspicion = 0.0f;
    std::string current;                         // the car driven
    std::string pending;                         // the event a race is on for: still there at a start, it was abandoned
    std::map<std::string, Owned> cars;
    std::map<std::string, int> best;             // an event completed, and the best place
    std::set<std::string> flags, seen;           // decisions made; slides shown
    int races = 0, wins = 0;
};

std::string writeSave(const Save& save);
bool readSave(const std::string& text, Save& out);

/* What a race came to, from native_career_race.cpp. */
struct Outcome
{
    bool finished = false;        // to the end, not left
    int place = 8, field = 8;
    bool arrested = false, timedOut = false;
    int nearMisses = 0, perfectShifts = 0;
    bool perfectStart = false, clean = false;
    float seconds = 0.0f, bestLap = 0.0f;
    float exposure = 0.0f;        // 0 to 1: how much of a test gave the player away
    int wrecked = 0, arrests = 0;
};

/* And what it is worth. */
struct Reward
{
    bool completed = false, first = false, exposed = false, noMiddle = true;
    int prize = 0, bonus = 0;
    std::vector<std::string> notes;              // lines for the results
    std::string car;                             // one won
    std::string impounded;                       // or lost
};

class Career
{
public:
    explicit Career(const Data& data) : m_data(data) {}
    const Data& data() const { return m_data; }
    Save save;
    bool allOpen = false;                                         // for tests: nothing is closed (NFS_CAREER_UNLOCK)

    void begin();
    bool flag(const std::string& name) const { return save.flags.count(name) != 0; }
    bool needsMet(const std::string& needs) const;

    // What is open.
    std::vector<const Event*> chapterEvents(int chapter) const;   // the five to choose from
    const Event* chapterTest(int chapter) const;
    std::vector<const Event*> chapterBosses(int chapter) const;
    int completed(int chapter) const;
    bool done(const std::string& id) const { return save.best.count(id) != 0; }
    bool open(const Event& event) const;
    std::string closedBecause(const Event& event) const;          // "" when open
    bool letsIn(const Event& event, const Car& car) const;
    bool finishedAll() const;

    // Cars and money.
    bool unlocked(const Car& car) const;
    std::vector<const Car*> shop() const;                         // unlocked and for sale, dearest last
    bool owns(const std::string& folder) const { return save.cars.count(folder) != 0; }
    bool buy(const std::string& folder);
    int resale(const std::string& folder) const;
    bool sell(const std::string& folder);
    int upgradePrice(const std::string& folder, int part) const;  // 0 when it is at its last level
    bool upgrade(const std::string& folder, int part);
    int gearboxPrice(const std::string& folder) const;
    bool buyGearbox(const std::string& folder);
    int nitroPrice(const std::string& folder) const;              // 0 when it has a bottle
    bool buyNitro(const std::string& folder);
    /* How fast a test's suspicion bar fills, of its full rate. */
    float suspicionRate() const { return flag("danny_friend") ? rule::kFriendShare : 1.0f; }
    int shieldPrice(const std::string& folder) const;             // of one more
    bool buyShield(const std::string& folder);
    bool useShield();                                             // one of the car driven
    int releasePrice(const std::string& folder) const;
    bool release(const std::string& folder, bool paid);
    /* A car to drive whatever happens: a basic one lent when every other is gone. */
    void ensureCar();
    std::string cheapestShopCar() const;

    // Races.
    int fee(const Event& event) const;
    int enter(const Event& event);                                // what was paid
    Reward settle(const Event& event, const Outcome& outcome);
    /* Left without a result (the game closed, the race quit): a loss. */
    Reward abandon(const Event& event);
    void addSuspicion(float by);
    const Event* recoveryEvent() const { return m_data.event("recovery"); }

    // The story.
    const Slide* nextSlide() const;                               // due now and not seen yet
    void sawSlide(const Slide& slide, int choice);

private:
    bool giveCar(const std::string& folder, Reward& reward);
    bool m_feeLetGo = false;                                      // the race on was entered with no money for its fee
    void impoundCurrent(Reward& reward);
    void openChapter(Reward& reward);
    const Data& m_data;
};

int subIndex(const std::string& sub);                             // C 0 ... AAA 6, -1 for none
constexpr const char* kLoaner = "plem";                           // the basic car

/* A stat with its upgrades, 0 to 1, as the screens show it. */
float tunedStat(const Car& car, const Tuning& tuning, int stat);
/* What each level adds: career_tune.cpp puts the same into the car's own file. */
constexpr float kTorqueGain[rule::kLevels + 1] = { 0.0f, 0.06f, 0.12f, 0.20f };
constexpr float kTopGain[rule::kLevels + 1] = { 0.0f, 0.03f, 0.06f, 0.10f };
constexpr float kGripGain[rule::kLevels + 1] = { 0.0f, 0.04f, 0.08f, 0.13f };

std::string money(int amount);

}  // namespace career
}  // namespace nfs3hp

#endif
