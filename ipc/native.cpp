// Process-local ABI only. The platform profile never serializes these addresses.
#include "../src/execution.hpp"
#include <cstring>

using namespace span;
static_assert(int(Color::Green)==0 && int(Color::Red)==1 && int(Color::ReadOnly)==2);
static_assert(Busy==40 && StaleSession==41 && Failed==49 && Cleanup==50);

extern "C" {
int sg_open(const char* uuid, uint64_t* nonce, uint32_t* epoch) {
    Session s{};
    auto rc = span::open(Profile::Software,uuid,s);
    if (rc == Ok) { *nonce=s.incarnation; *epoch=s.epoch; }
    return rc;
}
int sg_create(uint64_t n,uint32_t e,uint32_t id,uint32_t w,uint32_t h) {
    Texture t{};
    return create({n,e},id,w,h,t);
}
int sg_submit(uint64_t n,uint32_t e,uint32_t id,uint64_t g,uint8_t c,uint64_t* next) {
    Ticket t{};
    auto rc=submit({{n,e},id},g,static_cast<Color>(c),t);
    if (rc==Ok) *next=t.generation;
    return rc;
}
int sg_upload_draw(uint64_t n, uint32_t e, uint32_t id, uint64_t g,
                   uint32_t width, uint32_t height, uint32_t format, uint32_t pitch,
                   uint8_t draw, const uint8_t* vertices, const uint8_t* pixels, uint64_t* next) {
    if (width != 64 || height != 64 || format != 1 || pitch != 256 || draw > 1)
        return Invalid;
    Ticket ticket{};
    auto rc = upload_draw({{n,e},id}, g, draw != 0, vertices, pixels, ticket);
    if (rc == Ok) *next = ticket.generation;
    return rc;
}
int sg_read(uint64_t n,uint32_t e,uint32_t id,uint64_t g,uint8_t* pixels) {
    Frame f{};
    auto rc=span::read({{{n,e},id},g},f);
    if (rc==Ok) std::memcpy(pixels,f.rgba.data(),f.rgba.size());
    return rc;
}
int sg_cancel(uint64_t n,uint32_t e,uint32_t id,uint64_t g) {
    return cancel({{{n,e},id},g});
}
int sg_release(uint64_t n,uint32_t e,uint32_t id) { return release({{n,e},id}); }
int sg_close(uint64_t n,uint32_t e) { return span::close({n,e}); }
}
