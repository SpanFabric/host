#include "../src/probe.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dirent.h>
#include <set>
#include <string>
#include <unistd.h>

static std::set<std::string> descriptors() {
    std::set<std::string> result;
    DIR *dir = opendir("/proc/self/fd");
    if (!dir) std::exit(60);
    while (dirent *e = readdir(dir)) {
        if (e->d_name[0] == '.' || atoi(e->d_name) == dirfd(dir)) continue;
        char buf[4096];
        ssize_t n = readlinkat(dirfd(dir), e->d_name, buf, sizeof(buf));
        if (n <= 0 || n >= (ssize_t)sizeof(buf)) std::exit(60);
        result.emplace(std::string(e->d_name) + ":" + std::string(buf, n));
    }
    closedir(dir);
    return result;
}

static int exercise(span::Session session, const std::string& test) {
    span::Texture texture{};
    auto status = span::create(session,1,64,64,texture);
    if (status != span::Ok) return status;
    span::Ticket ticket{};
    bool red = test=="red";
    auto color = test=="omit" ? span::Color::ReadOnly : red ? span::Color::Red : span::Color::Green;
    status = span::submit(texture,0,color,ticket);
    if (status != span::Ok) return status;
    span::Frame frame{};
    status = span::read(ticket,frame);
    if (status != span::Ok) return status;
    if (span::release(texture)!=span::Ok) return 61;
    unsigned bad = 0;
    const uint8_t expected[4] = {uint8_t(red?255:0),uint8_t(red?0:255),0,255};
    for (unsigned i=0;i<4096;i++) bad += memcmp(frame.rgba.data()+i*4,expected,4)!=0;
    FILE *raw = fopen("pixels.rgba","wbx");
    if (!raw) return 30;
    auto n = fwrite(frame.rgba.data(),1,frame.rgba.size(),raw);
    if (fclose(raw) || n!=frame.rgba.size()) return 30;
    printf("pixels 4096 pitch %u mismatches %u\n",frame.pitch,bad);
    return bad ? 32 : 0;
}

int main(int argc,char **argv) {
    if (argc != 5 || (strcmp(argv[4],"diagnostic") && strcmp(argv[4],"strict"))) return 2;
    const std::set<std::string> cases{"green","red","timeout","omit","missing","wrong","software","map-busy"};
    if (!cases.count(argv[1])) return 2;
    if (!argv[2][0] || strspn(argv[2],"0123456789")!=strlen(argv[2])) return 2;
    auto epoch = strtoul(argv[2],nullptr,10);
    if (!epoch || epoch > UINT32_MAX) return 2;
    setbuf(stdout,nullptr);
    auto before = descriptors();
    using span::testing::Fault;
    std::string test(argv[1]);
    auto fault = test=="map-busy" ? Fault::MapBusyOnce :
                 test=="timeout" ? Fault::WithholdCompletion : Fault::None;
    span::Session session{};
    int code = span::testing::open_probe(!strcmp(argv[4],"diagnostic") ?
        span::Profile::Software : span::Profile::Hardware,argv[3],epoch,session,fault);
    if (code==span::Ok) {
        code = exercise(session,test);
        if (span::close(session)!=span::Ok) return 61;
    }
    auto after = descriptors();
    for (auto &entry : after) if (!before.count(entry)) printf("extra_fd %s\n",entry.c_str());
    printf("teardown %zu %zu %d result %d\n",before.size(),after.size(),before==after,code);
    return before==after ? code : 61;
}
