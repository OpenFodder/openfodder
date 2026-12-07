include(FetchContent)

# Clone GGPO directly via git during configure so the source is
# immediately available for add_library (avoids FetchContent subbuild
# issues with CMake 4.x and GGPO's outdated CMakeLists.txt).
set(GGPO_SOURCE_DIR "${CMAKE_CURRENT_BINARY_DIR}/ggpo-src")
find_package(Git REQUIRED)

# Use .git presence as the reliable "fully cloned" marker.
# If it's missing (never cloned or partial), wipe and re-clone.
if(NOT EXISTS "${GGPO_SOURCE_DIR}/.git")
    file(REMOVE_RECURSE "${GGPO_SOURCE_DIR}")
    message(STATUS "[GGPO] Cloning pond3r/ggpo...")
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" clone --depth 1
                "https://github.com/pond3r/ggpo.git"
                "${GGPO_SOURCE_DIR}"
        RESULT_VARIABLE _ggpo_result
        ERROR_VARIABLE  _ggpo_error
    )
    if(_ggpo_result)
        message(FATAL_ERROR "Failed to clone GGPO (${_ggpo_result}): ${_ggpo_error}")
    endif()
endif()

# Ignore line-ending differences in patches from Windows worktrees.
if(NOT WIN32)
    set(GGPO_LINUX_PATCH "${CMAKE_CURRENT_LIST_DIR}/ggpo-linux-compat.patch")
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -C "${GGPO_SOURCE_DIR}" apply --ignore-space-change --check "${GGPO_LINUX_PATCH}"
        RESULT_VARIABLE _ggpo_patch_check
        ERROR_VARIABLE _ggpo_patch_error
    )
    if(_ggpo_patch_check EQUAL 0)
        message(STATUS "[GGPO] Applying Linux compatibility patch...")
        execute_process(
            COMMAND "${GIT_EXECUTABLE}" -C "${GGPO_SOURCE_DIR}" apply --ignore-space-change "${GGPO_LINUX_PATCH}"
            RESULT_VARIABLE _ggpo_patch_result
            ERROR_VARIABLE _ggpo_patch_apply_error
        )
        if(_ggpo_patch_result)
            message(FATAL_ERROR "Failed to apply --ignore-space-change GGPO Linux compatibility patch: ${_ggpo_patch_apply_error}")
        endif()
    else()
        execute_process(
            COMMAND "${GIT_EXECUTABLE}" -C "${GGPO_SOURCE_DIR}" apply --ignore-space-change --reverse --check "${GGPO_LINUX_PATCH}"
            RESULT_VARIABLE _ggpo_patch_reverse_check
            ERROR_QUIET
        )
        if(NOT _ggpo_patch_reverse_check EQUAL 0)
            file(READ "${GGPO_SOURCE_DIR}/src/include/ggponet.h" _ggpo_net_header)
            file(READ "${GGPO_SOURCE_DIR}/src/lib/ggpo/platform_linux.h" _ggpo_linux_header)
            if(_ggpo_net_header MATCHES "__cdecl" AND
               _ggpo_linux_header MATCHES "WSAGetLastError" AND
               _ggpo_linux_header MATCHES "CreateDirectoryA")
                message(STATUS "[GGPO] Linux compatibility patch appears to be already applied.")
            else()
                message(FATAL_ERROR "GGPO Linux compatibility patch no longer applies: ${_ggpo_patch_error}")
            endif()
        endif()
    endif()
endif()

# OFHUB/2 wrap/unwrap hooks on the upstream Udp class. Unconditional:
# the hooks are platform-agnostic (typedefs + three pointer members +
# one accessor) and stay dormant until openfodder calls
# Udp::InstallOfhubHooks at runtime. The data-plane wiring lives in
# Source/Network/HubFrame.{cpp,hpp}.
set(GGPO_OFHUB2_PATCH "${CMAKE_CURRENT_LIST_DIR}/ggpo-ofhub2-hooks.patch")
execute_process(
    COMMAND "${GIT_EXECUTABLE}" -C "${GGPO_SOURCE_DIR}" apply --ignore-space-change --check "${GGPO_OFHUB2_PATCH}"
    RESULT_VARIABLE _ggpo_ofhub2_check
    ERROR_VARIABLE  _ggpo_ofhub2_error
)
if(_ggpo_ofhub2_check EQUAL 0)
    message(STATUS "[GGPO] Applying OFHUB/2 wrap/unwrap hooks patch...")
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -C "${GGPO_SOURCE_DIR}" apply --ignore-space-change "${GGPO_OFHUB2_PATCH}"
        RESULT_VARIABLE _ggpo_ofhub2_result
        ERROR_VARIABLE  _ggpo_ofhub2_apply_error
    )
    if(_ggpo_ofhub2_result)
        message(FATAL_ERROR "Failed to apply --ignore-space-change GGPO OFHUB/2 hooks patch: ${_ggpo_ofhub2_apply_error}")
    endif()
else()
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -C "${GGPO_SOURCE_DIR}" apply --ignore-space-change --reverse --check "${GGPO_OFHUB2_PATCH}"
        RESULT_VARIABLE _ggpo_ofhub2_reverse_check
        ERROR_QUIET
    )
    if(NOT _ggpo_ofhub2_reverse_check EQUAL 0)
        file(READ "${GGPO_SOURCE_DIR}/src/lib/ggpo/network/udp.h" _ggpo_udp_header)
        if(_ggpo_udp_header MATCHES "OfhubWrapFn")
            message(STATUS "[GGPO] OFHUB/2 hooks patch appears to be already applied.")
        else()
            message(FATAL_ERROR "GGPO OFHUB/2 hooks patch no longer applies: ${_ggpo_ofhub2_error}")
        endif()
    endif()
endif()

# Auto-discover all GGPO .cpp files (robust to repo layout changes).
set(GGPO_SRC_DIR "${GGPO_SOURCE_DIR}/src/lib/ggpo")
file(GLOB_RECURSE GGPO_SOURCES "${GGPO_SRC_DIR}/*.cpp")
if(WIN32)
    list(FILTER GGPO_SOURCES EXCLUDE REGEX "platform_linux\\.cpp$")
else()
    list(FILTER GGPO_SOURCES EXCLUDE REGEX "platform_windows\\.cpp$")
endif()
if(NOT GGPO_SOURCES)
    message(FATAL_ERROR
        "No GGPO source files found under ${GGPO_SRC_DIR}.\n"
        "Delete ${GGPO_SOURCE_DIR} and reconfigure to force a fresh clone.")
endif()

add_library(ggpo_static STATIC ${GGPO_SOURCES})
target_include_directories(ggpo_static
    PUBLIC  "${GGPO_SOURCE_DIR}/src/include"
    PRIVATE "${GGPO_SRC_DIR}"
)
if(WIN32)
    target_link_libraries(ggpo_static PUBLIC ws2_32 winmm)
endif()
if(MSVC)
    # Suppress warnings in GGPO that we don't own
    target_compile_options(ggpo_static PRIVATE /W0)
endif()

target_compile_definitions(openfodder PRIVATE OPENFODDER_ENABLE_NETWORK)
target_link_libraries(openfodder PRIVATE ggpo_static)
target_include_directories(openfodder PRIVATE "${GGPO_SOURCE_DIR}/src/include")

# libsodium â€” primitives for the OFHUB/2 hub client:
#   * HMAC-SHA256       stateless cookie + per-session data-plane MAC
#   * Ed25519 verify    bearer JWT signature check (we only verify; the
#                       hub holds the signing key and mints tokens)
#   * randombytes_buf   nonce + device-code generation
# Pulled via robinlinden/libsodium-cmake (the wrapper around upstream
# jedisct1/libsodium that adds CMake support). Pinned by SHA so a future
# upstream HEAD movement cannot silently change crypto behaviour. See
# the matching pin in openfodder-hub/CMakeLists.txt â€” keep them in sync.
set(SODIUM_DISABLE_TESTS ON CACHE BOOL "" FORCE)
set(SODIUM_MINIMAL OFF CACHE BOOL "" FORCE)
FetchContent_Declare(Sodium
    GIT_REPOSITORY https://github.com/robinlinden/libsodium-cmake.git
    GIT_TAG cfebfd3da486d5a86c644c8b47067e5411c7599c
    GIT_SHALLOW FALSE)
FetchContent_MakeAvailable(Sodium)
target_link_libraries(openfodder PRIVATE sodium)
target_compile_definitions(openfodder PRIVATE OPENFODDER_HAVE_SODIUM)
