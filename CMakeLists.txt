cmake_minimum_required(VERSION 3.18.0)

set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>DLL")

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    message(STATUS "No build type selected, default to Release.")
    set(CMAKE_BUILD_TYPE "Release")
endif()

set(OPENFODDER_ENABLE_CONSOLES AUTO CACHE STRING "Build 3DO, SNES and Genesis support (AUTO, ON, OFF)")
set_property(CACHE OPENFODDER_ENABLE_CONSOLES PROPERTY TYPE STRING)
set_property(CACHE OPENFODDER_ENABLE_CONSOLES PROPERTY STRINGS AUTO ON OFF)
string(TOUPPER "${OPENFODDER_ENABLE_CONSOLES}" _console_mode)
if(NOT _console_mode MATCHES "^(AUTO|ON|OFF)$")
    message(FATAL_ERROR "OPENFODDER_ENABLE_CONSOLES must be AUTO, ON or OFF.")
endif()

# The vcpkg toolchain resolves manifest features during project().
if(NOT _console_mode STREQUAL "OFF")
    list(APPEND VCPKG_MANIFEST_FEATURES consoles)
endif()

project(openfodder VERSION 1.5.4 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
option(OPENFODDER_ENABLE_NETWORK "Enable GGPO rollback networking for cooperative multiplayer" ON)
option(OPENFODDER_ENABLE_CAPSIMAGE "Build the native SOS SDK for IPF/CT RAW disks" ON)
option(OPENFODDER_BUILD_DISK_TESTS "Build ADF disk-set checks" OFF)
option(OPENFODDER_SETUP_DIAGNOSTICS "Enable setup-screen rendering checks" OFF)

if(MSVC)
    # Enable Hot Reload (Edit and Continue) for Debug builds.
    set(CMAKE_MSVC_DEBUG_INFORMATION_FORMAT "$<IF:$<CONFIG:Debug>,EditAndContinue,ProgramDatabase>")
    add_compile_options($<$<CONFIG:Debug>:/ZI>)
    add_link_options($<$<CONFIG:Debug>:/INCREMENTAL>)
endif()

if(EMSCRIPTEN)
    include(cmake/WebAudio.cmake)
else()
    find_package(Threads REQUIRED)
    find_package(SDL3 3.4 CONFIG REQUIRED)
    find_package(SDL3_mixer 3.2 CONFIG REQUIRED)
    if(WIN32)
        # SDL_mixer loads this decoder dynamically. Windows deployment needs its target.
        find_package(libxmp CONFIG REQUIRED)
        include(cmake/WindowsCurl.cmake)
    else()
        find_package(CURL REQUIRED)
    endif()
endif()

find_package(Git QUIET)
if(GIT_FOUND)
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" rev-parse --short HEAD
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
        OUTPUT_VARIABLE OPENFODDER_COMMIT_SHA1_SHORT
        OUTPUT_STRIP_TRAILING_WHITESPACE
        ERROR_QUIET)
endif()
if(NOT OPENFODDER_COMMIT_SHA1_SHORT)
    set(OPENFODDER_COMMIT_SHA1_SHORT "deadbeef")
endif()

configure_file(cmake/gitver.hpp.in Source/gitver.hpp @ONLY)

file(GLOB_RECURSE GAMEENGINE_HEADERS CONFIGURE_DEPENDS "Source/*.hpp" "Source/*.h")
file(GLOB_RECURSE GAMEENGINE_SOURCE CONFIGURE_DEPENDS "Source/*.cpp")

if(NOT _console_mode STREQUAL "OFF")
    include(cmake/ConsoleAudio.cmake)
endif()
if(NOT OPENFODDER_HAS_CONSOLES)
    list(FILTER GAMEENGINE_SOURCE EXCLUDE REGEX "/Platform/(3DO|Genesis|SNES)/")
    list(FILTER GAMEENGINE_HEADERS EXCLUDE REGEX "/Platform/(3DO|Genesis|SNES)/")
endif()

# The C++ glob omits miniz, which must be compiled as C.
list(APPEND GAMEENGINE_SOURCE "${CMAKE_SOURCE_DIR}/Source/Utils/miniz.c")

source_group(TREE "${CMAKE_SOURCE_DIR}/Source" FILES ${GAMEENGINE_HEADERS} ${GAMEENGINE_SOURCE})

if(EMSCRIPTEN)
    # The browser entry point schedules the shared game flow with Asyncify.
    # Exclude native setup, updating and CD32 movie playback.
    list(FILTER GAMEENGINE_SOURCE EXCLUDE REGEX "Source/(Setup/(ColdStart|SetupWizard|UpdateChecker)|VideoMPEG)[.]cpp$")
endif()

# segrax/firy â€” disk-image filesystem library (ADF/D64/FAT, soon ISO9660).
# Pulled in as a git submodule under library/firy/. The setup wizard mounts
# user-supplied disk images via firy at runtime instead of extracting them.
# Skip on Emscripten â€” the setup wizard isn't part of the web build.
if(NOT EMSCRIPTEN AND EXISTS "${CMAKE_SOURCE_DIR}/library/firy/CMakeLists.txt")
    include(cmake/Firy.cmake)
    set(OPENFODDER_HAS_FIRY TRUE)
else()
    set(OPENFODDER_HAS_FIRY FALSE)
endif()

add_executable(openfodder ${GAMEENGINE_SOURCE} ${GAMEENGINE_HEADERS})

if(OPENFODDER_ENABLE_CAPSIMAGE AND NOT EMSCRIPTEN)
    include(cmake/CapsImage.cmake)
endif()

if(OPENFODDER_HAS_FIRY)
    target_link_libraries(openfodder PRIVATE firy)
    target_compile_definitions(openfodder PRIVATE OPENFODDER_HAS_FIRY=1)
endif()

if(WIN32)
    target_sources(openfodder PRIVATE
        "${CMAKE_SOURCE_DIR}/Projects/OpenFodder.rc"
        "${CMAKE_SOURCE_DIR}/Projects/resource.h")
endif()

if(MSVC)
    if(NOT CMAKE_RUNTIME_OUTPUT_DIRECTORY)
        # Stage the executable directly in Run/, beside Data/ and
        # Scripts/. Resource discovery keys off the working directory,
        # so an exe launched from Run/<Config>/ or a build-tree bin/
        # finds no game data and falls into the cold-start download
        # prompt on first launch. Per-config properties stop
        # multi-config generators appending the configuration folder.
        foreach(_config IN ITEMS DEBUG RELEASE RELWITHDEBINFO MINSIZEREL)
            set_target_properties(openfodder PROPERTIES
                RUNTIME_OUTPUT_DIRECTORY_${_config} "${CMAKE_SOURCE_DIR}/Run")
        endforeach()
    endif()
    set_target_properties(openfodder PROPERTIES
        # CMake supplies the link dependencies. Disable MSBuild's automatic
        # linking of system-wide vcpkg libraries.
        VS_GLOBAL_VcpkgAutoLink false
        VS_DEBUGGER_WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}/Run")
    set_property(DIRECTORY PROPERTY VS_STARTUP_PROJECT openfodder)
endif()

if(UNIX AND NOT EMSCRIPTEN AND NOT CMAKE_RUNTIME_OUTPUT_DIRECTORY)
    get_property(_multi_config GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
    if(NOT _multi_config)
        # Keep local single-config builds beside the runtime data.
        set_target_properties(openfodder PROPERTIES
            RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/Run")
    endif()
endif()

target_include_directories(openfodder PRIVATE
    Source
    ${CMAKE_CURRENT_BINARY_DIR}/Source)

target_compile_definitions(openfodder PRIVATE
    UNICODE
    _UNICODE
    _USE_MATH_DEFINES)

if(OPENFODDER_ENABLE_NETWORK AND NOT EMSCRIPTEN)
    include(cmake/Network.cmake)
endif()

if(OPENFODDER_HAS_CONSOLES)
    target_link_libraries(openfodder PRIVATE gme::gme openfodder_z80)
else()
    target_compile_definitions(openfodder PRIVATE OPENFODDER_NO_CONSOLES)
endif()

if(OPENFODDER_SETUP_DIAGNOSTICS AND NOT EMSCRIPTEN)
    set_source_files_properties(Source/Setup/SetupWizard.cpp Source/Setup/SetupWizardPreview.cpp Source/GUI_Element.cpp
        Source/Network/MultiplayerMenu.cpp Source/Network/FodderMultiplayer.cpp
        PROPERTIES COMPILE_DEFINITIONS OPENFODDER_SETUP_DIAGNOSTICS=1)
endif()
if(OPENFODDER_BUILD_DISK_TESTS AND OPENFODDER_HAS_FIRY)
    enable_testing()
    add_subdirectory(Tests/DiskImages)
endif()
if(EMSCRIPTEN)
    target_compile_definitions(openfodder PRIVATE EMSCRIPTEN)
    target_link_libraries(openfodder PRIVATE SDL3::SDL3 SDL3_mixer::SDL3_mixer)
    option(OPENFODDER_WEB_DIAGNOSTICS "Enable browser integration checks" OFF)
    if(OPENFODDER_WEB_DIAGNOSTICS)
        set_source_files_properties(Source/Tools/WebDiagnostics.cpp PROPERTIES
            COMPILE_DEFINITIONS OPENFODDER_WEB_DIAGNOSTICS)
        target_link_options(openfodder PRIVATE "-sEXPORTED_RUNTIME_METHODS=UTF8ToString")
    endif()
    # C++ exceptions are used by the script engine and resource loaders.
    target_compile_options(openfodder PRIVATE "-fexceptions")
    set_target_properties(openfodder PROPERTIES
        OUTPUT_NAME "OpenFodder"
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_SOURCE_DIR}/RunE"
        SUFFIX ".html")
    target_link_options(openfodder PRIVATE
        "-fexceptions"
        "-sASYNCIFY=1"
        "-sASYNCIFY_STACK_SIZE=131072"
        "-sSTACK_SIZE=8388608"
        "-sALLOW_MEMORY_GROWTH=1"
        "-sASSERTIONS=1"
        "SHELL:--shell-file \"${CMAKE_SOURCE_DIR}/Projects/emscripten/shell.html\"")
    include(cmake/WebAssets.cmake)
else()
    target_link_libraries(openfodder PRIVATE SDL3::SDL3 SDL3_mixer::SDL3_mixer Threads::Threads)
    find_package(FluidSynth QUIET CONFIG)
    if(TARGET FluidSynth::libfluidsynth AND FluidSynth_VERSION VERSION_GREATER_EQUAL 2.4)
        get_target_property(_fluidsynth_includes FluidSynth::libfluidsynth INTERFACE_INCLUDE_DIRECTORIES)
        set_source_files_properties(Source/Platform/PC/DosCdTitle.cpp PROPERTIES
            COMPILE_DEFINITIONS OPENFODDER_DOS_CD_MIDI
            INCLUDE_DIRECTORIES "${_fluidsynth_includes}")
        target_link_libraries(openfodder PRIVATE $<LINK_ONLY:FluidSynth::libfluidsynth>)
    endif()
    if(WIN32)
        target_link_libraries(openfodder PRIVATE libcurl)
    else()
        target_link_libraries(openfodder PRIVATE CURL::libcurl)
    endif()
endif()

if(WIN32)
    # vcpkg's app-local deployment also copies linked transitive dependencies
    # automatically. libxmp uses SDL_LoadObject, so it is not
    # discoverable from the executable's import table and must be copied here.
    set(_runtime_dlls "")
    foreach(_runtime_target IN ITEMS SDL3::SDL3 SDL3_mixer::SDL3_mixer libxmp::xmp_shared FluidSynth::libfluidsynth)
        if(TARGET ${_runtime_target})
            get_target_property(_runtime_type ${_runtime_target} TYPE)
            if(_runtime_type STREQUAL "SHARED_LIBRARY")
                list(APPEND _runtime_dlls $<TARGET_FILE:${_runtime_target}>)
            endif()
        endif()
    endforeach()

    if(_runtime_dlls)
        add_custom_command(TARGET openfodder POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E copy_if_different
                ${_runtime_dlls}
                "$<TARGET_FILE_DIR:openfodder>"
            COMMENT "Copy SDL and MOD decoder runtime DLLs to output directory")
    endif()

    target_link_libraries(openfodder PRIVATE ws2_32)
endif()
