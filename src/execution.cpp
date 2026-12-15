#include "execution.hpp"
#include "probe.hpp"
#include <sys/random.h>
#include <mutex>
// Linux x86_64. Compile against the exact DXVK Native headers used by Neptune.
#include "../dxgi/dxgi_interfaces.h"
#include <d3d11.h>
#include <dlfcn.h>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <link.h>
#include <string>
#include <thread>
#include <array>
#include <cmath>
#include <memory>
#include "upload_draw_shaders.hpp"

extern "C" int open_backend(void **, void **);
extern "C" void close_backend();
struct npt_context;
extern "C" npt_context *open_decoder(uint32_t);
extern "C" bool close_decoder(npt_context*);
extern "C" int decoder_draw(npt_context*, void*);
extern "C" int decoder_clear(npt_context*, void*, void*, int);

namespace span {
namespace {
using Clock = std::chrono::steady_clock;
using testing::Fault;
static int module(dl_phdr_info *i, size_t, void *) {
    if (*i->dlpi_name == '/') printf("module %s\n", i->dlpi_name);
    return 0;
}

static std::string hexid(const uint8_t *bytes) {
    std::string result;
    for (int i=0; i<16; i++) {
        char pair[3];
        snprintf(pair, sizeof(pair), "%02x", bytes[i]);
        result += pair;
    }
    return result;
}


struct Slot {
    uint32_t id = 0;
    uint64_t generation = 0;
    ID3D11Texture2D *image = nullptr, *stage = nullptr;
    ID3D11RenderTargetView *view = nullptr;
    ID3D11Query *event = nullptr;

    void reset() {
        // Release only caller-owned refs. Internal driver refs may survive until drain.
        unsigned count = 0;
        if (event) { event->Release(); ++count; }
        if (view) { view->Release(); ++count; }
        if (stage) { stage->Release(); ++count; }
        if (image) { image->Release(); ++count; }
        if (count) printf("released %u com %u\n",id,count);
        *this = {};
    }
};

struct Runtime {
    Session owner{};
    uint32_t last_id = 0;
    Fault fault = Fault::None;
    bool failed = false;
    bool trace_modules = false;
    ID3D11Device *dev = nullptr;
    ID3D11DeviceContext *dc = nullptr;
    IDXGIVkInteropDevice *interop = nullptr;
    npt_context *ctx = nullptr;
    std::array<Slot,2> slots{};
    Slot *pending = nullptr;
    Clock::time_point deadline{};

    Status identify(Profile profile, const char* expected) {
        if (dev->QueryInterface(__uuidof(IDXGIVkInteropDevice),
                                reinterpret_cast<void **>(&interop)) != S_OK || !interop) return Interop;
        VkInstance instance{};
        VkPhysicalDevice physical{};
        VkDevice device{};
        VkQueue queue{};
        uint32_t family{};
        interop->GetVulkanHandles(&instance, &physical, &device);
        interop->GetSubmissionQueue(&queue, &family);
        if (!instance || !physical || !device || !queue) return Interop;
        auto lookup = reinterpret_cast<PFN_vkGetInstanceProcAddr>(dlsym(RTLD_DEFAULT,"vkGetInstanceProcAddr"));
        if (!lookup) return Interop;
        auto get = reinterpret_cast<PFN_vkGetPhysicalDeviceProperties2>(
            lookup(instance, "vkGetPhysicalDeviceProperties2"));
        if (!get) return Interop;
        VkPhysicalDeviceDriverProperties driver{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES};
        VkPhysicalDeviceIDProperties id{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ID_PROPERTIES, &driver};
        VkPhysicalDeviceProperties2 props{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2, &id};
        get(physical, &props);
        auto &p = props.properties;
        std::string uuid = hexid(id.deviceUUID);
        printf("gpu %s %u %04x %04x %u %u %u %s %u %s\n", uuid.c_str(),
               p.deviceType,p.vendorID,p.deviceID,p.apiVersion,p.driverVersion,driver.driverID,
               hexid(id.driverUUID).c_str(),family,p.deviceName);
        printf("driver %s %s\n",driver.driverName,driver.driverInfo);
        if (uuid != expected || uuid == std::string(32,'0')) return Identity;
        bool cpu = p.deviceType == VK_PHYSICAL_DEVICE_TYPE_CPU ||
                   driver.driverID == VK_DRIVER_ID_MESA_LLVMPIPE;
        if (profile == Profile::Hardware && cpu) return Software;
        if (profile == Profile::Software && !cpu) return Unsupported;
        if (p.deviceType == VK_PHYSICAL_DEVICE_TYPE_OTHER) return Unsupported;
        return Ok;
    }

    Status shutdown() {
        if (trace_modules) dl_iterate_phdr(module,nullptr);
        if (dc) dc->ClearState();
        bool empty = !ctx || close_decoder(ctx);
        for (auto& slot : slots) slot.reset();
        if (interop) interop->Release();
        if (dc) dc->Release();
        ULONG live = dev ? dev->Release() : 0;
        printf("decoder_empty %d\ndevice_refs %lu\n",empty,(unsigned long)live);
        close_backend();
        *this = {};
        return empty && !live ? Ok : Cleanup;
    }
};

Runtime rt;
std::mutex serial;
uint32_t last_epoch = 0;
bool terminal = false;

bool valid(Session s) {
    return s.epoch && s.epoch == rt.owner.epoch && s.incarnation == rt.owner.incarnation;
}

Status lookup(Texture t, Slot*& result) {
    if (!valid(t.owner)) return StaleSession;
    if (!t.id || t.id > rt.last_id) return Unknown;
    for (auto& slot : rt.slots) {
        if (slot.id == t.id) {
            result = &slot;
            return Ok;
        }
    }
    return Released;
}

Status shutdown() {
    Status result = rt.shutdown();
    if (result != Ok) terminal = true;
    return result;
}

Status begin(Profile profile, const char* uuid, uint32_t seed, Session& out, Fault fault, bool trace) {
    std::lock_guard lock(serial);
    if (terminal) return Cleanup;
    if (rt.owner.epoch) return Busy;
    if (profile != Profile::Hardware && profile != Profile::Software) return Invalid;
    if (!uuid || strnlen(uuid,33)!=32 || strspn(uuid,"0123456789abcdef")!=32) return Invalid;
    if (last_epoch == UINT32_MAX) return Limit;
    if (seed && last_epoch) return Sequence;
    uint64_t nonce = 0;
    if (getrandom(&nonce,sizeof nonce,0) != sizeof nonce || !nonce) return Init;
    last_epoch = seed ? seed : last_epoch+1;
    rt.owner = {nonce,last_epoch};
    rt.fault = fault;
    rt.trace_modules = trace;
    void *dev=nullptr, *dc=nullptr;
    auto status = static_cast<Status>(open_backend(&dev,&dc));
    rt.dev = static_cast<ID3D11Device*>(dev);
    rt.dc = static_cast<ID3D11DeviceContext*>(dc);
    if (status == Ok) status = rt.identify(profile,uuid);
    if (status == Ok) {
        rt.ctx = open_decoder(last_epoch);
        if (!rt.ctx || fault == Fault::AfterContext) status = Context;
    }
    if (status != Ok) return shutdown()==Ok ? status : Cleanup;
    out = rt.owner;
    return Ok;
}

Status allocate(Slot& slot) {
    D3D11_TEXTURE2D_DESC desc{};
    desc.Width = desc.Height = 64;
    desc.ArraySize = desc.MipLevels = desc.SampleDesc.Count = 1;
    desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    desc.BindFlags = D3D11_BIND_RENDER_TARGET;
    std::array<uint32_t,4096> blue;
    blue.fill(0xffff0000u); // little endian RGBA 00 00 ff ff
    D3D11_SUBRESOURCE_DATA init{blue.data(),256,16384};
    if (rt.dev->CreateTexture2D(&desc,&init,&slot.image) != S_OK ||
        rt.dev->CreateRenderTargetView(slot.image,nullptr,&slot.view) != S_OK) return Allocation;
    if (rt.fault == Fault::AfterView) { rt.fault=Fault::None; return Allocation; }
    desc.BindFlags = 0;
    desc.Usage = D3D11_USAGE_STAGING;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    if (rt.dev->CreateTexture2D(&desc,nullptr,&slot.stage) != S_OK) return Staging;
    D3D11_QUERY_DESC query{D3D11_QUERY_EVENT,0};
    if (rt.dev->CreateQuery(&query,&slot.event) != S_OK) return Query;
    return Ok;
}

Status queue_readback(Slot& selected, Texture t, Ticket& out) {
    auto* slot = &selected;
    rt.deadline = Clock::now()+std::chrono::seconds(10);
    rt.dc->CopyResource(slot->stage,slot->image);
    rt.dc->End(slot->event);
    rt.dc->Flush();
    rt.pending = slot;
    out = {t,++slot->generation};
    printf("submitted %u\n",rt.owner.epoch);
    return Ok;
}

template<class T> struct Release {
    void operator()(T* object) const { if (object) object->Release(); }
};
template<class T> using Ref = std::unique_ptr<T, Release<T>>;

bool valid_vertices(const uint8_t* bytes) {
    if (!bytes) return false;
    for (unsigned i = 0; i < 6; ++i) {
        const auto* p = bytes + i * 4;
        const uint32_t bits = uint32_t(p[0]) | uint32_t(p[1]) << 8 |
                              uint32_t(p[2]) << 16 | uint32_t(p[3]) << 24;
        float value;
        memcpy(&value, &bits, sizeof(value));
        if (!std::isfinite(value) || std::abs(value) > 4.0f) return false;
    }
    return true;
}

Status render_uploaded(Slot& slot, bool draw, const uint8_t* vertices, const uint8_t* pixels) {
    D3D11_TEXTURE2D_DESC desc{};
    desc.Width = desc.Height = 64;
    desc.ArraySize = desc.MipLevels = desc.SampleDesc.Count = 1;
    desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    desc.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    desc.Usage = D3D11_USAGE_IMMUTABLE;
    D3D11_SUBRESOURCE_DATA init{pixels, 256, 16384};
    ID3D11Texture2D* image_ptr{};
    const auto image_hr = rt.dev->CreateTexture2D(&desc, &init, &image_ptr);
    Ref<ID3D11Texture2D> image(image_ptr);
    if (image_hr != S_OK || !image) return Allocation;
    ID3D11ShaderResourceView* srv_ptr{};
    const auto srv_hr = rt.dev->CreateShaderResourceView(image.get(), nullptr, &srv_ptr);
    Ref<ID3D11ShaderResourceView> srv(srv_ptr);
    if (srv_hr != S_OK || !srv) return Allocation;

    D3D11_BUFFER_DESC buffer_desc{};
    buffer_desc.ByteWidth = 24;
    buffer_desc.Usage = D3D11_USAGE_IMMUTABLE;
    buffer_desc.BindFlags = D3D11_BIND_VERTEX_BUFFER;
    D3D11_SUBRESOURCE_DATA vertex_data{vertices, 0, 0};
    ID3D11Buffer* buffer_ptr{};
    const auto buffer_hr = rt.dev->CreateBuffer(&buffer_desc, &vertex_data, &buffer_ptr);
    Ref<ID3D11Buffer> buffer(buffer_ptr);
    if (buffer_hr != S_OK || !buffer) return Allocation;

    ID3D11VertexShader* vs_ptr{};
    const auto vs_hr = rt.dev->CreateVertexShader(upload_vertex, sizeof(upload_vertex), nullptr, &vs_ptr);
    Ref<ID3D11VertexShader> vs(vs_ptr);
    if (vs_hr != S_OK || !vs) return Allocation;
    ID3D11PixelShader* ps_ptr{};
    const auto ps_hr = rt.dev->CreatePixelShader(upload_pixel, sizeof(upload_pixel), nullptr, &ps_ptr);
    Ref<ID3D11PixelShader> ps(ps_ptr);
    if (ps_hr != S_OK || !ps) return Allocation;
    const D3D11_INPUT_ELEMENT_DESC element{
        "POSITION", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0
    };
    ID3D11InputLayout* layout_ptr{};
    const auto layout_hr = rt.dev->CreateInputLayout(&element, 1, upload_vertex,
                                                     sizeof(upload_vertex), &layout_ptr);
    Ref<ID3D11InputLayout> layout(layout_ptr);
    if (layout_hr != S_OK || !layout) return Allocation;
    D3D11_RASTERIZER_DESC raster_desc{};
    raster_desc.FillMode = D3D11_FILL_SOLID;
    raster_desc.CullMode = D3D11_CULL_NONE;
    raster_desc.DepthClipEnable = TRUE;
    ID3D11RasterizerState* raster_ptr{};
    const auto raster_hr = rt.dev->CreateRasterizerState(&raster_desc, &raster_ptr);
    Ref<ID3D11RasterizerState> raster(raster_ptr);
    if (raster_hr != S_OK || !raster) return Allocation;

    if (!draw) {
        printf("upload_draw omitted\n");
        return Ok;
    }
    const D3D11_VIEWPORT viewport{0, 0, 64, 64, 0, 1};
    const UINT stride = 8, offset = 0;
    rt.dc->OMSetRenderTargets(1, &slot.view, nullptr);
    rt.dc->RSSetState(raster.get());
    rt.dc->RSSetViewports(1, &viewport);
    rt.dc->IASetInputLayout(layout.get());
    rt.dc->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    rt.dc->IASetVertexBuffers(0, 1, &buffer_ptr, &stride, &offset);
    rt.dc->VSSetShader(vs.get(), nullptr, 0);
    rt.dc->PSSetShader(ps.get(), nullptr, 0);
    rt.dc->PSSetShaderResources(0, 1, &srv_ptr);
    const int decoded = decoder_draw(rt.ctx, rt.dc);
    rt.dc->ClearState();
    return decoded ? Decode : Ok;
}

Status await_copy(Slot& slot, Frame* frame) {
    auto* dc = rt.dc;
    bool withheld = false;
    for (;;) {
        BOOL done = FALSE;
        HRESULT hr = dc->GetData(slot.event,&done,sizeof(done),D3D11_ASYNC_GETDATA_DONOTFLUSH);
        if (hr != S_OK && hr != S_FALSE) return Event;
        if (Clock::now() >= rt.deadline) return withheld ? Withheld : Deadline;
        if (hr == S_OK && done) {
            if (rt.fault != Fault::WithholdCompletion) break;
            if (!withheld) printf("fault withheld_completion\n");
            withheld = true;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    if (rt.dev->GetDeviceRemovedReason() != S_OK) return Lost;
    printf("completed %u\n",rt.owner.epoch);
    if (!frame) return Ok; // cancellation drains the copy, discards the result
    D3D11_MAPPED_SUBRESOURCE mapped{};
    for (;;) {
        if (Clock::now() >= rt.deadline) return Deadline;
        HRESULT hr;
        if (rt.fault == Fault::MapBusyOnce) {
            rt.fault = Fault::None;
            printf("fault map_busy_once\n");
            hr = DXGI_ERROR_WAS_STILL_DRAWING;
        } else {
            hr = dc->Map(slot.stage,0,D3D11_MAP_READ,D3D11_MAP_FLAG_DO_NOT_WAIT,&mapped);
        }
        if (hr == S_OK) break;
        printf("map_hr %08x\n",(unsigned)hr);
        if (hr != DXGI_ERROR_WAS_STILL_DRAWING) return Mapping;
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    Frame local{};
    const auto pitch = mapped.RowPitch;
    const bool layout = mapped.pData && pitch >= 256 && pitch <= 1048576;
    if (layout) {
        local.pitch = pitch;
        for (size_t y=0;y<64;y++)
            memcpy(local.rgba.data()+y*256,static_cast<const uint8_t*>(mapped.pData)+y*pitch,256);
    }
    dc->Unmap(slot.stage,0);
    if (!layout) return Layout;
    if (rt.dev->GetDeviceRemovedReason() != S_OK) return Lost;
    if (Clock::now() >= rt.deadline) return Deadline;
    *frame = local;
    return Ok;
}

Status finish(Ticket ticket, Frame* frame) {
    std::lock_guard lock(serial);
    Slot* slot;
    auto status = lookup(ticket.texture,slot);
    if (status != Ok) return status;
    if (rt.failed) return Failed;
    if (ticket.generation != slot->generation) return StaleGeneration;
    if (slot != rt.pending) return NoSubmission;
    status = await_copy(*slot,frame);
    rt.pending = nullptr;
    rt.failed = status != Ok;
    // An ambiguous GPU event cannot be retried on this runtime.
    if (status != Ok && status != Withheld) terminal = true;
    return status;
}
} // namespace

Status open(Profile profile, const char* uuid, Session& out) {
    return begin(profile,uuid,0,out,Fault::None,false);
}
Status testing::open_probe(Profile profile, const char* uuid, uint32_t epoch, Session& out, Fault fault) {
    return begin(profile,uuid,epoch,out,fault,true);
}

Status create(Session s, uint32_t id, uint64_t width, uint64_t height, Texture& out) {
    std::lock_guard lock(serial);
    if (!valid(s)) return StaleSession;
    if (rt.failed) return Failed;
    if (rt.pending) return Busy;
    if (width!=64 || height!=64 || !id) return Invalid;
    if (rt.last_id == UINT32_MAX) return Limit;
    if (id != rt.last_id+1) return Sequence;
    for (auto& slot : rt.slots) {
        if (slot.id) continue;
        auto status = allocate(slot);
        if (status != Ok) {
            slot.reset();
            if (rt.dev->GetDeviceRemovedReason() != S_OK) {
                rt.failed = terminal = true;
                return Lost;
            }
            return status;
        }
        slot.id = rt.last_id = id;
        out = {s,id};
        return Ok;
    }
    return Limit;
}

Status submit(Texture t, uint64_t expected, Color color, Ticket& out) {
    std::lock_guard lock(serial);
    Slot* slot;
    auto status = lookup(t,slot);
    if (status != Ok) return status;
    if (rt.failed) return Failed;
    if (rt.pending) return Busy;
    if (expected != slot->generation) return StaleGeneration;
    if (expected == UINT64_MAX) return Limit;
    if (color != Color::Green && color != Color::Red && color != Color::ReadOnly) return Invalid;
    if (color != Color::ReadOnly && decoder_clear(rt.ctx,rt.dc,slot->view,color==Color::Red)) {
        rt.failed = terminal = true;
        return Decode;
    }
    return queue_readback(*slot, t, out);
}

Status upload_draw(Texture t, uint64_t expected, bool draw, const uint8_t* vertices,
                   const uint8_t* pixels, Ticket& out) {
    std::lock_guard lock(serial);
    Slot* slot;
    auto status = lookup(t, slot);
    if (status != Ok) return status;
    if (rt.failed) return Failed;
    if (rt.pending) return Busy;
    if (expected != slot->generation) return StaleGeneration;
    if (expected == UINT64_MAX) return Limit;
    if (!pixels || !valid_vertices(vertices)) return Invalid;
    status = render_uploaded(*slot, draw, vertices, pixels);
    if (rt.dev->GetDeviceRemovedReason() != S_OK) status = Lost;
    if (status == Decode || status == Lost) rt.failed = terminal = true;
    if (status != Ok) return status;
    return queue_readback(*slot, t, out);
}

Status read(Ticket ticket, Frame& out) { return finish(ticket,&out); }
Status cancel(Ticket ticket) { return finish(ticket,nullptr); }

Status release(Texture t) {
    std::lock_guard lock(serial);
    Slot* slot;
    auto status = lookup(t,slot);
    if (status != Ok) return status;
    if (rt.failed) return Failed;
    if (rt.pending) return Busy;
    slot->reset();
    return Ok;
}

Status close(Session s) {
    std::lock_guard lock(serial);
    if (!valid(s)) return StaleSession;
    if (rt.pending) return Busy;
    return shutdown();
}
} // namespace span
