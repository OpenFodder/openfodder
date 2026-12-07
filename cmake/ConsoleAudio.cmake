include(FetchContent)

# Scope the source build's GME options to this dependency.
function(openfodder_add_gme)
    if(TARGET gme::gme)
        return()
    endif()

    if(VCPKG_TOOLCHAIN AND VCPKG_MANIFEST_MODE)
        # The vcpkg port installs headers and libraries without a CMake package.
        set(_gme_prefix "${VCPKG_INSTALLED_DIR}/${VCPKG_TARGET_TRIPLET}")
        find_path(OPENFODDER_GME_INCLUDE_DIR NAMES gme/gme.h
            PATHS "${_gme_prefix}/include" NO_DEFAULT_PATH REQUIRED)
        find_library(OPENFODDER_GME_LIBRARY_RELEASE NAMES gme
            PATHS "${_gme_prefix}/lib" NO_DEFAULT_PATH REQUIRED)
        find_library(OPENFODDER_GME_LIBRARY_DEBUG NAMES gme
            PATHS "${_gme_prefix}/debug/lib" NO_DEFAULT_PATH)
        find_package(ZLIB REQUIRED)

        add_library(gme::gme UNKNOWN IMPORTED GLOBAL)
        set_target_properties(gme::gme PROPERTIES
            IMPORTED_LOCATION "${OPENFODDER_GME_LIBRARY_RELEASE}"
            INTERFACE_INCLUDE_DIRECTORIES "${OPENFODDER_GME_INCLUDE_DIR}"
            INTERFACE_LINK_LIBRARIES ZLIB::ZLIB)
        if(OPENFODDER_GME_LIBRARY_DEBUG)
            set_property(TARGET gme::gme PROPERTY
                IMPORTED_LOCATION_DEBUG "${OPENFODDER_GME_LIBRARY_DEBUG}")
        endif()
    else()
        # OpenFodder uses the SNES SPC and Genesis VGM decoders.
        set(CMAKE_POLICY_DEFAULT_CMP0077 NEW)
        set(GME_BUILD_STATIC ON)
        set(GME_BUILD_SHARED OFF)
        set(GME_BUILD_TESTING OFF)
        set(GME_BUILD_EXAMPLES OFF)
        set(GME_ZLIB OFF)
        set(USE_GME_SPC ON)
        set(USE_GME_VGM ON)
        foreach(_format IN ITEMS AY GBS GYM HES KSS NSF NSFE SAP)
            set(USE_GME_${_format} OFF)
        endforeach()
        FetchContent_Declare(OpenFodderGME
            GIT_REPOSITORY https://github.com/libsdl-org/game-music-emu.git
            GIT_TAG 8ebb4f65096fdf980b39be2283699d523ddc09af)
        FetchContent_MakeAvailable(OpenFodderGME)
    endif()
endfunction()

openfodder_add_gme()

FetchContent_Declare(OpenFodderZ80
    GIT_REPOSITORY https://github.com/superzazu/z80.git
    GIT_TAG d64fe10a2274e5e40019b1086bf7d8990cbc5f23)
FetchContent_MakeAvailable(OpenFodderZ80)
add_library(openfodder_z80 STATIC "${openfodderz80_SOURCE_DIR}/z80.c")
target_include_directories(openfodder_z80 PUBLIC "${openfodderz80_SOURCE_DIR}")

target_link_libraries(openfodder PRIVATE gme::gme openfodder_z80)
target_compile_definitions(openfodder PRIVATE OPENFODDER_HAVE_GME)
