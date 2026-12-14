#include "../src/probe.hpp"
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <chrono>
#include <dirent.h>
#include <unistd.h>
#include <string>
#include <set>

using namespace span;
using testing::Fault;
#define CHECK(expr) do { if (!(expr)) { fprintf(stderr,"failed %d: %s\n",__LINE__,#expr); std::exit(1); } } while (0)

static std::set<std::string> fds() {
    std::set<std::string> result;
    DIR* dir = opendir("/proc/self/fd");
    CHECK(dir);
    while (auto e = readdir(dir)) {
        if (e->d_name[0]=='.' || atoi(e->d_name)==dirfd(dir)) continue;
        char path[4096];
        auto n = readlinkat(dirfd(dir),e->d_name,path,sizeof(path));
        CHECK(n>0 && n<(ssize_t)sizeof(path));
        result.insert(std::string(e->d_name)+":"+std::string(path,n));
    }
    CHECK(!closedir(dir));
    return result;
}

static void pixels(const Frame& f, int channel) {
    CHECK(f.pitch >= 256 && f.pitch <= 1048576);
    for (size_t i=0;i<f.rgba.size();i++)
        CHECK(f.rgba[i]==((int(i%4)==channel || i%4==3)?255:0));
}

int main(int argc, char** argv) {
    CHECK(argc==2);
    setbuf(stdout,nullptr);
    auto initial = fds();
    Session s{}, other{};
    Texture old{};
    Ticket stale{};
    Frame frame{};
    auto profile = Profile::Software;
    CHECK(testing::open_probe(profile,argv[1],0,s,Fault::AfterContext)==Context);
    CHECK(!s.epoch && fds()==initial);
    for (unsigned round=0; round<6; ++round) {
        if (!round) CHECK(testing::open_probe(profile,argv[1],0,s,Fault::AfterView)==Ok);
        else CHECK(open(profile,argv[1],s)==Ok);
        CHECK(s.epoch && s.epoch!=old.owner.epoch && s.incarnation);
        CHECK(open(profile,argv[1],other)==Busy);
        Session foreign=s;
        foreign.incarnation ^= 1;
        CHECK(span::close(foreign)==StaleSession);
        Texture a{}, b{}, c{};
        CHECK(create(foreign,1,64,64,c)==StaleSession);
        CHECK(create(s,0,64,64,c)==Invalid);
        for (auto bad : std::array<uint64_t,6>{0,1,63,65,UINT32_MAX,UINT64_MAX}) {
            CHECK(create(s,1,bad,64,c)==Invalid);
            CHECK(create(s,1,64,bad,c)==Invalid);
        }
        // Deterministic range stress, including narrowing aliases of 64.
        uint64_t bits = 1;
        for (int i=0;i<1024;i++) {
            bits = bits*6364136223846793005ull+1;
            CHECK(create(s,1,bits | (1ull<<63),64,c)==Invalid);
            CHECK(create(s,1,64,(bits<<32) | 0x100000040ull,c)==Invalid);
        }
        if (!round) CHECK(create(s,1,64,64,c)==Allocation && !c.id);
        CHECK(create(s,1,64,64,a)==Ok);
        CHECK(create(s,1,64,64,c)==Sequence);
        CHECK(create(s,3,64,64,c)==Sequence);
        CHECK(create(s,2,64,64,b)==Ok);
        CHECK(create(s,3,64,64,c)==Limit && !c.id);
        Ticket t{};
        CHECK(submit(old,0,Color::Red,t)==StaleSession);
        CHECK(release(old)==StaleSession);
        CHECK(submit({foreign,1},0,Color::Red,t)==StaleSession);
        CHECK(submit({s,42},0,Color::Red,t)==Unknown);
        CHECK(submit(a,0,static_cast<Color>(99),t)==Invalid);
        CHECK(submit(a,0,Color::Green,t)==Ok);
        CHECK(span::read(stale,frame)==StaleSession);
        CHECK(span::read({b,0},frame)==NoSubmission);
        CHECK(cancel({a,2})==StaleGeneration);
        CHECK(submit(a,0,Color::Red,stale)==Busy);
        CHECK(create(s,3,64,64,c)==Busy);
        Status raced=Ok;
        std::thread concurrent([&]{raced=release(a);});
        concurrent.join();
        CHECK(raced==Busy && release(b)==Busy && span::close(s)==Busy);
        CHECK(span::read(t,frame)==Ok);
        pixels(frame,1);
        CHECK(span::read(t,frame)==NoSubmission);
        CHECK(submit(a,0,Color::Red,stale)==StaleGeneration);
        CHECK(submit(b,0,Color::ReadOnly,stale)==Ok);
        CHECK(span::read(stale,frame)==Ok);
        pixels(frame,2);
        CHECK(submit(a,1,Color::Red,stale)==Ok);
        CHECK(span::read(t,frame)==StaleGeneration);
        CHECK(span::read(stale,frame)==Ok);
        pixels(frame,0);
        CHECK(release(a)==Ok && release(a)==Released);
        CHECK(create(s,1,64,64,c)==Sequence);
        CHECK(create(s,3,64,64,c)==Ok);
        CHECK(submit(a,2,Color::Green,t)==Released);
        CHECK(span::read(stale,frame)==Released);
        CHECK(submit(c,0,Color::Red,t)==Ok);
        CHECK(cancel(t)==Ok && cancel(t)==NoSubmission);
        CHECK(submit(c,1,Color::ReadOnly,t)==Ok);
        CHECK(span::read(t,frame)==Ok);
        pixels(frame,0);
        CHECK(release(c)==Ok);
        if (round%2) CHECK(release(b)==Ok); // alternate explicit and session cleanup
        old=a;
        CHECK(span::close(s)==Ok && span::close(s)==StaleSession);
        CHECK(fds()==initial);
        printf("cycle %u epoch %u clean_fds %zu\n",round,s.epoch,initial.size());
    }
    // The test fault withholds observed completion. The session is frozen,
    // the output untouched, and cleanup must still release all live objects.
    CHECK(testing::open_probe(profile,argv[1],0,s,Fault::WithholdCompletion)==Ok);
    CHECK(create(s,1,64,64,old)==Ok);
    CHECK(submit(old,0,Color::Green,stale)==Ok);
    CHECK(span::read(stale,frame)==Withheld);
    pixels(frame,0);
    CHECK(release(old)==Failed && submit(old,1,Color::Red,stale)==Failed);
    CHECK(span::close(s)==Ok && fds()==initial);
    CHECK(open(profile,argv[1],s)==Ok);
    CHECK(create(s,1,64,64,old)==Ok);
    CHECK(span::read(stale,frame)==StaleSession);
    CHECK(submit(old,0,Color::Green,stale)==Ok);
    CHECK(span::read(stale,frame)==Ok);
    pixels(frame,1);
    CHECK(span::close(s)==Ok && fds()==initial);
    // Real elapsed deadline, without a GPU hang. No readback or silent reuse.
    CHECK(open(profile,argv[1],s)==Ok);
    CHECK(create(s,1,64,64,old)==Ok);
    CHECK(submit(old,0,Color::Red,stale)==Ok);
    std::this_thread::sleep_for(std::chrono::milliseconds(10020));
    CHECK(span::read(stale,frame)==Deadline);
    pixels(frame,1);
    CHECK(span::close(s)==Ok && fds()==initial);
    CHECK(open(profile,argv[1],s)==Cleanup);
    puts("deadline expired, worker retired");
    puts("software lifecycle verified");
}
