# M0 probe: consume a ReXGlue SDK tree as a subdirectory (as a game app does), so the SDK's
# install rules, which need the host-only codegen targets, are skipped on a Switch build.
cmake_minimum_required(VERSION 3.25)
project(nx_sdk_probe C CXX ASM)

set(REXSDK_DIR "" CACHE PATH "ReXGlue SDK source tree to build for Switch")
if(NOT EXISTS "${REXSDK_DIR}/CMakeLists.txt")
    message(FATAL_ERROR "REXSDK_DIR must point at an SDK source tree")
endif()
add_subdirectory("${REXSDK_DIR}" sdk)

# Link-only check of the static NVK driver (its Rust part is built by another LLVM).
add_executable(vk_link_probe vk_link_probe.c "${REXSDK_DIR}/src/ui/switch_elf_stubs.c")
target_include_directories(vk_link_probe PRIVATE "${REXSDK_DIR}/thirdparty/vulkan-headers/include")
target_link_libraries(vk_link_probe PRIVATE rex::nvk)

# A title without game code, linked like a real one (build it explicitly: it is expected to
# report the symbols generated game code would provide).
if(PROBE_SDK_LINK)
    add_executable(sdk_link_probe sdk_link_probe.cpp)
    rexglue_configure_target(sdk_link_probe GPU_PLUGINS ${PROBE_SDK_LINK})
endif()
# rex::nvk's link directories do not reach a target outside the SDK tree; name them here.
target_link_directories(vk_link_probe PRIVATE "${REXGLUE_SWITCH_NVK_SDK}/lib"
    "${DEVKITPRO}/portlibs/switch/lib" "${DEVKITPRO}/libnx/lib")
