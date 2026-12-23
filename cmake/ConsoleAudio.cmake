if(VCPKG_TOOLCHAIN)
    # The vcpkg port installs headers and libraries without a CMake package.
    set(_gme_prefix "${VCPKG_INSTALLED_DIR}/${VCPKG_TARGET_TRIPLET}")
    find_path(OPENFODDER_GME_INCLUDE_DIR NAMES gme/gme.h
        PATHS "${_gme_prefix}/include" NO_DEFAULT_PATH)
    find_library(OPENFODDER_GME_LIBRARY_RELEASE NAMES gme
        PATHS "${_gme_prefix}/lib" NO_DEFAULT_PATH)
    find_library(OPENFODDER_GME_LIBRARY_DEBUG NAMES gme
        PATHS "${_gme_prefix}/debug/lib" NO_DEFAULT_PATH)
else()
    find_path(OPENFODDER_GME_INCLUDE_DIR NAMES gme/gme.h)
    find_library(OPENFODDER_GME_LIBRARY_RELEASE NAMES gme)
endif()

if(NOT EXISTS "${OPENFODDER_GME_INCLUDE_DIR}/gme/gme.h" OR NOT EXISTS "${OPENFODDER_GME_LIBRARY_RELEASE}")
    if(_console_mode STREQUAL "ON")
        message(FATAL_ERROR "Console support requires libgme. Install its development files or use -DOPENFODDER_ENABLE_CONSOLES=AUTO.")
    endif()
    message(STATUS "libgme not found. Disabling 3DO, SNES and Genesis support.")
    return()
endif()
message(STATUS "Enabling console support with ${OPENFODDER_GME_LIBRARY_RELEASE}")
find_package(ZLIB REQUIRED)

add_library(gme::gme UNKNOWN IMPORTED)
set_target_properties(gme::gme PROPERTIES
    IMPORTED_CONFIGURATIONS RELEASE
    IMPORTED_LOCATION_RELEASE "${OPENFODDER_GME_LIBRARY_RELEASE}"
    INTERFACE_INCLUDE_DIRECTORIES "${OPENFODDER_GME_INCLUDE_DIR}"
    INTERFACE_LINK_LIBRARIES ZLIB::ZLIB)
if(OPENFODDER_GME_LIBRARY_DEBUG)
    set_property(TARGET gme::gme APPEND PROPERTY IMPORTED_CONFIGURATIONS DEBUG)
    set_property(TARGET gme::gme PROPERTY
        IMPORTED_LOCATION_DEBUG "${OPENFODDER_GME_LIBRARY_DEBUG}")
endif()

if(EMSCRIPTEN AND VCPKG_TOOLCHAIN)
    configure_file("${_gme_prefix}/share/libgme/copyright"
        "${CMAKE_BINARY_DIR}/web-licenses/libgme.txt" COPYONLY)
endif()

# https://github.com/superzazu/z80 at d64fe10a2274e5e40019b1086bf7d8990cbc5f23
set(_z80_dir "${CMAKE_CURRENT_LIST_DIR}/../library/z80")
add_library(openfodder_z80 STATIC "${_z80_dir}/z80.c")
target_include_directories(openfodder_z80 PUBLIC "${_z80_dir}")
set(OPENFODDER_HAS_CONSOLES TRUE)
