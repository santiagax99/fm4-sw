// Converts a Vulkan pipeline storage file (.vk.xpso) written by an MSVC build (FM4's shipped
// list, config/shaders/) to the layout of a GCC/Clang build (the Switch port).
//
// PipelineDescription (shiftglue-sdk/include/rex/graphics/vulkan/pipeline_cache.h) is a packed
// struct of bit-fields. MSVC starts a new 32-bit unit when a bit-field does not fit in the
// current one; GCC packs them across units. The fields are the same, the bytes are not, so the
// runtime on Switch read every shipped record as corrupted (60-byte vs 58-byte descriptions).
//
// Build on an x86 host (ms_struct is an x86 attribute):
//   g++ -std=c++20 -O1 -I<shiftglue-sdk>/thirdparty/xxHash -o xpso-ms-to-gcc tools/xpso-ms-to-gcc.cpp
// Usage: xpso-ms-to-gcc <in.xpso> <out.xpso>
// Keep the field list in step with PipelineDescription (its kVersion is in the file header).
#define XXH_INLINE_ALL
#include <xxhash.h>

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

#define FIELDS(ATTR)                                                                  \
  struct ATTR RenderTarget {                                                          \
    uint32_t src_color_blend_factor : 4;                                              \
    uint32_t dst_color_blend_factor : 4;                                              \
    uint32_t color_blend_op : 3;                                                      \
    uint32_t src_alpha_blend_factor : 4;                                              \
    uint32_t dst_alpha_blend_factor : 4;                                              \
    uint32_t alpha_blend_op : 3;                                                      \
    uint32_t color_write_mask : 4;                                                    \
  };                                                                                  \
  struct ATTR Description {                                                           \
    uint64_t vertex_shader_hash;                                                      \
    uint64_t vertex_shader_modification;                                              \
    uint64_t pixel_shader_hash;                                                       \
    uint64_t pixel_shader_modification;                                               \
    uint32_t render_pass_key; /* a union over a 32-bit key: same in both layouts */   \
    uint32_t geometry_shader : 2;                                                     \
    uint32_t primitive_topology : 3;                                                  \
    uint32_t primitive_restart : 1;                                                   \
    uint32_t tessellation_mode : 2;                                                   \
    uint32_t depth_clamp_enable : 1;                                                  \
    uint32_t polygon_mode : 2;                                                        \
    uint32_t cull_front : 1;                                                          \
    uint32_t cull_back : 1;                                                           \
    uint32_t front_face_clockwise : 1;                                                \
    uint32_t rasterizer_discard : 1;                                                  \
    uint32_t depth_write_enable : 1;                                                  \
    uint32_t depth_compare_op : 3;                                                    \
    uint32_t stencil_test_enable : 1;                                                 \
    uint32_t stencil_front_fail_op : 3;                                               \
    uint32_t stencil_front_pass_op : 3;                                               \
    uint32_t stencil_front_depth_fail_op : 3;                                         \
    uint32_t stencil_front_compare_op : 3;                                            \
    uint32_t stencil_back_fail_op : 3;                                                \
    uint32_t stencil_back_pass_op : 3;                                                \
    uint32_t stencil_back_depth_fail_op : 3;                                          \
    uint32_t stencil_back_compare_op : 3;                                             \
    uint32_t sample_rate_shading : 1;                                                 \
    uint32_t inspection_view : 2;                                                     \
    RenderTarget render_targets[4];                                                   \
  };

#pragma pack(push, 1)
namespace ms {
FIELDS(__attribute__((ms_struct)))
}
namespace gcc {
FIELDS(__attribute__((gcc_struct)))
}
#pragma pack(pop)

#define COPY(f) out.f = in.f;

static gcc::Description Convert(const ms::Description& in) {
  gcc::Description out;
  std::memset(&out, 0, sizeof(out));  // padding is hashed: keep it zero
  COPY(vertex_shader_hash) COPY(vertex_shader_modification) COPY(pixel_shader_hash)
  COPY(pixel_shader_modification) COPY(render_pass_key) COPY(geometry_shader)
  COPY(primitive_topology) COPY(primitive_restart) COPY(tessellation_mode)
  COPY(depth_clamp_enable) COPY(polygon_mode) COPY(cull_front) COPY(cull_back)
  COPY(front_face_clockwise) COPY(rasterizer_discard) COPY(depth_write_enable)
  COPY(depth_compare_op) COPY(stencil_test_enable) COPY(stencil_front_fail_op)
  COPY(stencil_front_pass_op) COPY(stencil_front_depth_fail_op) COPY(stencil_front_compare_op)
  COPY(stencil_back_fail_op) COPY(stencil_back_pass_op) COPY(stencil_back_depth_fail_op)
  COPY(stencil_back_compare_op) COPY(sample_rate_shading) COPY(inspection_view)
  for (int i = 0; i < 4; ++i) {
    COPY(render_targets[i].src_color_blend_factor) COPY(render_targets[i].dst_color_blend_factor)
    COPY(render_targets[i].color_blend_op) COPY(render_targets[i].src_alpha_blend_factor)
    COPY(render_targets[i].dst_alpha_blend_factor) COPY(render_targets[i].alpha_blend_op)
    COPY(render_targets[i].color_write_mask)
  }
  return out;
}

int main(int argc, char** argv) {
  if (argc != 3) {
    std::fprintf(stderr, "usage: %s <in.xpso> <out.xpso>\n", argv[0]);
    return 2;
  }
  std::printf("description size: msvc %zu, gcc %zu\n", sizeof(ms::Description),
              sizeof(gcc::Description));
  FILE* in = std::fopen(argv[1], "rb");
  if (!in) return 1;
  std::vector<uint8_t> data;
  for (int c; (c = std::fgetc(in)) != EOF;) data.push_back(uint8_t(c));
  std::fclose(in);
  constexpr size_t kHeader = 12;  // magic, API magic, version
  const size_t record = 8 + sizeof(ms::Description);
  if (data.size() < kHeader || (data.size() - kHeader) % record) {
    std::fprintf(stderr, "size %zu is not a header plus %zu-byte records\n", data.size(), record);
    return 1;
  }
  FILE* out = std::fopen(argv[2], "wb");
  if (!out) return 1;
  std::fwrite(data.data(), 1, kHeader, out);
  size_t count = 0;
  for (size_t at = kHeader; at < data.size(); at += record) {
    uint64_t hash;
    ms::Description description;
    std::memcpy(&hash, &data[at], 8);
    std::memcpy(&description, &data[at + 8], sizeof(description));
    if (XXH3_64bits(&description, sizeof(description)) != hash) {
      std::fprintf(stderr, "record %zu: hash mismatch in the MSVC layout\n", count);
      return 1;
    }
    const gcc::Description converted = Convert(description);
    const uint64_t new_hash = XXH3_64bits(&converted, sizeof(converted));
    std::fwrite(&new_hash, 8, 1, out);
    std::fwrite(&converted, sizeof(converted), 1, out);
    ++count;
  }
  std::fclose(out);
  std::printf("converted %zu records\n", count);
  return 0;
}
