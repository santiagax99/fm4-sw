// Link probe: proves that the static NVK driver links into a libnx executable with devkitA64.
// Not meant to run; the console test comes with a real title.
#include <stdio.h>
#include <vulkan/vulkan.h>

int main(void) {
    VkApplicationInfo app = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = VK_API_VERSION_1_3};
    VkInstanceCreateInfo info = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
    VkInstance instance = VK_NULL_HANDLE;
    VkResult result = vkCreateInstance(&info, NULL, &instance);
    printf("vkCreateInstance: %d\n", (int)result);
    if (result == VK_SUCCESS) vkDestroyInstance(instance, NULL);
    return result == VK_SUCCESS ? 0 : 1;
}
