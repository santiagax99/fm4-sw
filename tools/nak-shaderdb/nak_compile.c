// Compile one SPIR-V shader with Mesa's NVK (and so NAK) for a chosen NVIDIA chip, without a GPU:
// run under the nouveau drm-shim (LD_PRELOAD=libnouveau_noop_drm_shim.so, NOUVEAU_CHIPSET=12b for
// the Tegra X1) with NAK_DEBUG=print to get NAK's final instructions on stderr.
//
// The shader is created as a VK_EXT_shader_object shader, so it is compiled on its own (no linking
// with another stage), with the descriptor layout from reflect.py and optional specialization
// constants.
//
// Usage: nak_compile ICD.so stage(frag|vert) shader.spv layout.txt [specid=value ...]
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>

#define CHECK(x)                                                     \
  do {                                                               \
    VkResult r_ = (x);                                               \
    if (r_ != VK_SUCCESS) {                                          \
      fprintf(stderr, "%s failed: %d (line %d)\n", #x, r_, __LINE__); \
      exit(1);                                                       \
    }                                                                \
  } while (0)

static void* ReadFile(const char* path, size_t* size) {
  FILE* f = fopen(path, "rb");
  if (!f) {
    perror(path);
    exit(1);
  }
  fseek(f, 0, SEEK_END);
  *size = (size_t)ftell(f);
  fseek(f, 0, SEEK_SET);
  void* data = malloc(*size + 1);
  if (fread(data, 1, *size, f) != *size) exit(1);
  fclose(f);
  ((char*)data)[*size] = 0;
  return data;
}

int main(int argc, char** argv) {
  if (argc < 5) {
    fprintf(stderr, "usage: %s ICD.so frag|vert shader.spv layout.txt [specid=value ...]\n", argv[0]);
    return 2;
  }
  void* icd = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
  if (!icd) {
    fprintf(stderr, "%s\n", dlerror());
    return 1;
  }
  typedef VkResult (*Negotiate)(uint32_t*);
  Negotiate negotiate = (Negotiate)dlsym(icd, "vk_icdNegotiateLoaderICDInterfaceVersion");
  uint32_t icd_version = 5;
  if (negotiate) negotiate(&icd_version);
  PFN_vkGetInstanceProcAddr gipa = (PFN_vkGetInstanceProcAddr)dlsym(icd, "vk_icdGetInstanceProcAddr");
  if (!gipa) {
    fprintf(stderr, "no vk_icdGetInstanceProcAddr\n");
    return 1;
  }
#define IPROC(inst, name) PFN_##name name = (PFN_##name)gipa(inst, #name)
  IPROC(NULL, vkCreateInstance);
  VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO, NULL, "nak_compile", 1, NULL, 0,
                           VK_API_VERSION_1_3};
  VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, NULL, 0, &app, 0, NULL, 0, NULL};
  VkInstance instance;
  CHECK(vkCreateInstance(&ici, NULL, &instance));
  IPROC(instance, vkEnumeratePhysicalDevices);
  IPROC(instance, vkGetPhysicalDeviceFeatures2);
  IPROC(instance, vkGetPhysicalDeviceProperties);
  IPROC(instance, vkCreateDevice);
  IPROC(instance, vkGetDeviceProcAddr);
  uint32_t count = 1;
  VkPhysicalDevice physical;
  CHECK(vkEnumeratePhysicalDevices(instance, &count, &physical));
  VkPhysicalDeviceProperties props;
  vkGetPhysicalDeviceProperties(physical, &props);
  fprintf(stderr, "device: %s\n", props.deviceName);

  // Every feature the device has, as the port enables what it needs from them.
  VkPhysicalDeviceShaderObjectFeaturesEXT object = {
      VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_OBJECT_FEATURES_EXT};
  VkPhysicalDeviceVulkan13Features f13 = {VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES, &object};
  VkPhysicalDeviceVulkan12Features f12 = {VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES, &f13};
  VkPhysicalDeviceVulkan11Features f11 = {VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES, &f12};
  VkPhysicalDeviceFeatures2 features = {VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2, &f11};
  vkGetPhysicalDeviceFeatures2(physical, &features);
  if (!object.shaderObject) {
    fprintf(stderr, "no shaderObject\n");
    return 1;
  }
  float priority = 1.0f;
  VkDeviceQueueCreateInfo qci = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, NULL, 0, 0, 1, &priority};
  const char* extensions[] = {"VK_EXT_shader_object"};
  VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, &features, 0, 1, &qci, 0, NULL, 1,
                            extensions, NULL};
  VkDevice device;
  CHECK(vkCreateDevice(physical, &dci, NULL, &device));
#define DPROC(name) PFN_##name name = (PFN_##name)vkGetDeviceProcAddr(device, #name)
  DPROC(vkCreateDescriptorSetLayout);
  DPROC(vkCreateShadersEXT);

  const VkShaderStageFlags all = VK_SHADER_STAGE_ALL_GRAPHICS;
  VkDescriptorSetLayoutBinding bindings[8][64];
  uint32_t binding_counts[8] = {0};
  uint32_t set_count = 0, push_size = 0;
  size_t layout_size;
  char* layout = ReadFile(argv[4], &layout_size);
  for (char* line = strtok(layout, "\n"); line; line = strtok(NULL, "\n")) {
    unsigned set, binding, type, n;
    if (sscanf(line, "push %u", &push_size) == 1) continue;
    if (sscanf(line, "%u %u %u %u", &set, &binding, &type, &n) != 4 || set >= 8) continue;
    VkDescriptorSetLayoutBinding* b = &bindings[set][binding_counts[set]++];
    *b = (VkDescriptorSetLayoutBinding){binding, (VkDescriptorType)type, n, all, NULL};
    if (set + 1 > set_count) set_count = set + 1;
  }
  VkDescriptorSetLayout set_layouts[8];
  for (uint32_t s = 0; s < set_count; ++s) {
    VkDescriptorSetLayoutCreateInfo lci = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, NULL, 0,
                                           binding_counts[s], bindings[s]};
    CHECK(vkCreateDescriptorSetLayout(device, &lci, NULL, &set_layouts[s]));
  }
  VkPushConstantRange push = {all, 0, push_size};

  VkSpecializationMapEntry entries[64];
  uint32_t values[64], spec_count = 0;
  for (int a = 5; a < argc && spec_count < 64; ++a) {
    unsigned id, value;
    if (sscanf(argv[a], "%u=%u", &id, &value) == 2) {
      entries[spec_count] = (VkSpecializationMapEntry){id, 4 * spec_count, 4};
      values[spec_count++] = value;
    }
  }
  VkSpecializationInfo spec = {spec_count, entries, 4 * spec_count, values};

  size_t code_size;
  void* code = ReadFile(argv[3], &code_size);
  VkShaderStageFlagBits stage =
      strcmp(argv[2], "vert") == 0 ? VK_SHADER_STAGE_VERTEX_BIT : VK_SHADER_STAGE_FRAGMENT_BIT;
  VkShaderCreateInfoEXT sci = {VK_STRUCTURE_TYPE_SHADER_CREATE_INFO_EXT,
                               NULL,
                               0,
                               stage,
                               stage == VK_SHADER_STAGE_VERTEX_BIT ? VK_SHADER_STAGE_FRAGMENT_BIT : 0,
                               VK_SHADER_CODE_TYPE_SPIRV_EXT,
                               code_size,
                               code,
                               "main",
                               set_count,
                               set_layouts,
                               push_size ? 1 : 0,
                               &push,
                               spec_count ? &spec : NULL};
  VkShaderEXT shader;
  CHECK(vkCreateShadersEXT(device, 1, &sci, NULL, &shader));
  fprintf(stderr, "compiled %s\n", argv[3]);
  return 0;
}
