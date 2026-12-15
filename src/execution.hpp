#pragma once
#include <array>
#include <cstdint>

namespace span {
struct Session { uint64_t incarnation; uint32_t epoch; };
struct Texture { Session owner; uint32_t id; };
struct Ticket { Texture texture; uint64_t generation; };
struct Frame {
    std::array<uint8_t, 64*64*4> rgba;
    uint32_t pitch;
};

enum class Profile { Hardware, Software };
enum class Color { Green, Red, ReadOnly };
enum Status : int {
    Ok=0, Init=10, Missing=11, Device=12, Interop=13, Identity=14, Software=15,
    Unsupported=16, Context=20, Decode=21, Allocation=22, Staging=23, Query=24,
    Event=25, Deadline=26, Withheld=27, Lost=28, Mapping=29, Layout=30,
    Busy=40, StaleSession, Unknown, Released, Sequence, Limit, Invalid, StaleGeneration,
    NoSubmission, Failed, Cleanup
};

// One exclusive Neptune runtime per process. Output arguments are published only on success.
// Create IDs start at 1 per session and advance on successful allocation only.
// expected_generation starts at zero. Each accepted submission consumes one generation.
Status open(Profile profile, const char* uuid, Session& out);
Status create(Session session, uint32_t next_id, uint64_t width, uint64_t height, Texture& out);
Status submit(Texture texture, uint64_t expected_generation, Color color, Ticket& out);
// Fixed 64x64 packed RGBA8 and three little-endian float2 vertices.
Status upload_draw(Texture texture, uint64_t expected_generation, bool draw,
                   const uint8_t* vertices, const uint8_t* rgba, Ticket& out);
Status read(Ticket ticket, Frame& out);
Status cancel(Ticket ticket);
Status release(Texture texture);
Status close(Session session);
}
