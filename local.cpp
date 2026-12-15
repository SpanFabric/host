// Minimal software-profile client. Writes packed RGBA8 to a new file.
#include "src/execution.hpp"
#include <cstdio>
#include <cstring>

int main(int argc, char** argv) {
    if (argc != 4 || (strcmp(argv[2],"green") && strcmp(argv[2],"red"))) return 2;
    span::Session s{};
    auto rc = span::open(span::Profile::Software,argv[1],s);
    if (rc != span::Ok) return rc;
    span::Texture t{};
    span::Ticket ticket{};
    span::Frame frame{};
    rc = span::create(s,1,64,64,t);
    if (rc == span::Ok)
        rc = span::submit(t,0,!strcmp(argv[2],"red") ? span::Color::Red : span::Color::Green,ticket);
    if (rc == span::Ok) rc = span::read(ticket,frame);
    if (rc == span::Ok) rc = span::release(t);
    if (span::close(s) != span::Ok) return span::Cleanup;
    if (rc != span::Ok) return rc;
    FILE* out = fopen(argv[3],"wbx");
    if (!out) return 1;
    auto n = fwrite(frame.rgba.data(),1,frame.rgba.size(),out);
    return fclose(out) || n != frame.rgba.size();
}
