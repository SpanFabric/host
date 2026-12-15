/* Pinned internal Neptune ABI. Context and COM pointers never cross the local API.
 * The object table borrows two live pointers during one synchronous dispatch. */
#include "npt_context.h"
#include "npt_library.h"
#include "neptune-protocol/npt_protocol_defs.h"
#include <stdio.h>

struct clear_packet {
   struct npt_command_header header;
   uint64_t view;
   uint64_t count;
   float rgba[4];
};
_Static_assert(sizeof(struct clear_packet) == 56, "Unexpected Neptune wire layout");

int open_backend(void **device, void **immediate)
{
   if (!npt_renderer_init(0, NULL)) return 10;
   struct npt_d3d_library *lib = npt_renderer_get_library();
   if (!lib || !lib->pfn_D3D11CreateDevice || !lib->pfn_CreateDXGIFactory1)
      return 11;
   D3D_FEATURE_LEVEL level = D3D_FEATURE_LEVEL_11_0;
   ID3D11Device *dev = NULL;
   ID3D11DeviceContext *dc = NULL;
   HRESULT hr = lib->pfn_D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE,
      0, 0, &level, 1, 7, &dev, NULL, &dc);
   printf("create_hr %08x\n", (unsigned)hr);
   *device = dev;
   *immediate = dc;
   return hr || !dev || !dc ? 12 : 0;
}

void close_backend(void) { npt_renderer_fini(); }

struct npt_context *open_decoder(uint32_t epoch)
{
   return npt_context_create(epoch, NULL, 4, "host");
}

bool close_decoder(struct npt_context *ctx)
{
   bool empty = !ctx->object_table->entries && !ctx->resource_table->entries &&
                !ctx->pending_blob_table->entries;
   npt_context_destroy(ctx);
   return empty;
}

struct draw_packet {
   struct npt_command_header header;
   uint32_t count;
   uint32_t start;
};
_Static_assert(sizeof(struct draw_packet) == 32, "Unexpected Neptune Draw layout");

int decoder_draw(struct npt_context *ctx, void *immediate)
{
   if (ctx->object_table->entries) return 21;
   const uint64_t dc = ((uint64_t)ctx->ctx_id << 32) | 1;
   const struct draw_packet packet = {
      .header = {
         .cmd_type = NPT_CMD_TYPE(255, NPT_IFACE_ID_ID3D11DeviceContext,
                     NPT_METHOD_ID3D11DeviceContext_Draw),
         .object_id = dc, .cmd_size = sizeof(packet)
      },
      .count = 3, .start = 0
   };
   npt_context_register_object(ctx, dc, immediate, NPT_OBJECT_TYPE_ID3D11DEVICECONTEXT);
   bool ok = npt_context_lookup_object(ctx, NULL, dc, NPT_OBJECT_TYPE_ID3D11DEVICECONTEXT) == immediate &&
             npt_context_submit_cmd(ctx, &packet, sizeof(packet));
   npt_context_unregister_object(ctx, dc);
   ok = ok && !ctx->object_table->entries;
   printf("decoder_draw %d\n", ok);
   return ok ? 0 : 21;
}

int decoder_clear(struct npt_context *ctx, void *immediate, void *target, int red)
{
   const uint32_t epoch = ctx->ctx_id;
   if (ctx->object_table->entries) return 21;
   const uint64_t dc = ((uint64_t)epoch << 32) | 1;
   const uint64_t view = dc + 1;
   const struct clear_packet packet = {
      .header = {
         .cmd_type = NPT_CMD_TYPE(255, NPT_IFACE_ID_ID3D11DeviceContext,
                    NPT_METHOD_ID3D11DeviceContext_ClearRenderTargetView),
         .object_id = dc, .cmd_size = sizeof(packet)
      },
      .view = view, .count = 4,
      .rgba = {red ? 1.f : 0.f, red ? 0.f : 1.f, 0.f, 1.f}
   };
   npt_context_register_object(ctx, dc, immediate, NPT_OBJECT_TYPE_ID3D11DEVICECONTEXT);
   npt_context_register_object(ctx, view, target, NPT_OBJECT_TYPE_ID3D11RENDERTARGETVIEW);
   bool ok = npt_context_lookup_object(ctx, NULL, dc, NPT_OBJECT_TYPE_ID3D11DEVICECONTEXT) == immediate &&
             npt_context_lookup_object(ctx, NULL, view, NPT_OBJECT_TYPE_ID3D11RENDERTARGETVIEW) == target &&
             npt_context_submit_cmd(ctx, &packet, sizeof(packet));
   npt_context_unregister_object(ctx, view);
   npt_context_unregister_object(ctx, dc);
   ok = ok && ctx->object_table->entries == 0;
   printf("decoder %u %lu %lu %08x %s %d\n", epoch, dc, view, packet.header.cmd_type,
          red ? "red" : "green", ok);
   return ok ? 0 : 21;
}
