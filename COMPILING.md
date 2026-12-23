# Open Fodder build instructions

This document describes how to build Open Fodder from source.

You can use system dependencies or the pinned vcpkg toolchain. Use a fresh
CMake build directory when switching toolchains.

Set `-DOPENFODDER_ENABLE_CONSOLES=AUTO` (the default for new builds) to
enable 3DO, SNES and Genesis / Mega Drive when CMake finds the libgme
headers and library. If either is missing, CMake continues with Amiga
(including CD32) and PC. The vcpkg manifest supplies libgme automatically.

Use `ON` to require libgme or `OFF` to skip console support, the bundled
Z80 emulator and the vcpkg libgme installation. If a previous build cached
`ON`, pass `-DOPENFODDER_ENABLE_CONSOLES=AUTO` once to switch to detection.

## Windows (Visual Studio 2022 or 2026 + CMake)

During CMake configuration, vcpkg also installs SDL3 and SDL3_mixer on Windows.
The registry and vcpkg tool are pinned to the revision in `vcpkg-configuration.json`.
The mixer retains MOD, FLAC and MP3 support through libxmp, libFLAC and mpg123;
WAV and Ogg Vorbis support are built in. Git and network access are
required on the first build; subsequent builds reuse the vcpkg binary cache.

### Option A: Use the helper script

From the repository root:

```powershell
Projects\build_vs.cmd
Projects\build_vs.cmd Win32 Release
Projects\build_vs.cmd x64 Debug
```

The helper bootstraps a project-local vcpkg checkout in `build/vcpkg-tool`,
selects the installed Visual Studio generator, and keeps separate build trees
for each architecture and configuration.

The helper places `openfodder.exe` and its runtime DLLs in `Run/`, beside the
game data. Launch the executable from there. Each build updates this shared
output directory.

### Option B: Run CMake manually

From PowerShell in the repository root (choose the generator matching your
installed Visual Studio version):

```powershell
./cmake/BootstrapVcpkg.ps1 -Root "$PWD/build/vcpkg-tool"
cmake -S . -B build/windows-x64 -G "Visual Studio 17 2022" -A x64 `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/build/vcpkg-tool/scripts/buildsystems/vcpkg.cmake" `
  -DVCPKG_TARGET_TRIPLET=x64-windows-release `
  "-DCMAKE_RUNTIME_OUTPUT_DIRECTORY=$PWD/build/windows-x64/bin"
cmake --build build/windows-x64 --config Release
```

For 32-bit builds, use a separate build directory, `-A Win32`,
`-DVCPKG_TARGET_TRIPLET=x86-windows-release`, and `-DWITH_ASM=OFF`.
Do not run a separate `vcpkg install`: CMake installs the selected manifest
features automatically. The other source-built dependencies (libcurl,
libsodium and GGPO) retain their existing build paths.

### Dependency build times

The helper and Release CI use `x64-windows-release` or `x86-windows-release`.
These triplets set `VCPKG_BUILD_TYPE=release`, avoiding a second Debug build of
dependencies. For Debug builds, the helper uses the
standard `x64-windows` / `x86-windows` triplets in separate build directories.

Keep the vcpkg binary cache: repeated builds can restore compiled libraries.
CI saves that cache immediately after dependency configuration succeeds, even
if a later engine build or test fails. Cache keys include the manifest, pinned
registry, architecture, Visual Studio version, runner image, and triplets.
Older caches can supply unchanged packages and downloads; vcpkg checks package
compatibility before reuse.
The Windows CI and release jobs share cache keys, so a release can reuse the
same dependency packages built by CI on the same branch or default branch.

### CD32 intro video

Desktop builds include the bundled PL_MPEG decoder for the optional MPEG-1/MP2
intro movie in `Run/Data/Intro.mpg`.

## Linux (Ubuntu example)

On Linux the build links against system-installed SDL3 and SDL3_mixer, so you
must install them in a way that provides CMake package config files.
From the repository root, run the same helper used by the Linux CI and release jobs.
It installs the Ubuntu build packages, bootstraps vcpkg in `build/vcpkg-tool`,
and builds the pinned SDL3 and SDL3_mixer releases.

```bash
bash Projects/install_linux_deps.sh
```

## Build and run on Linux or macOS

### System dependencies without vcpkg

Install SDL3 3.4+ and SDL3_mixer 3.2+ with their CMake package files, plus
the libcurl development files. For console support, install libgme with SPC
and VGM decoding and zlib (on Debian or Ubuntu, `libgme-dev zlib1g-dev`).
CMake searches the usual system paths. For a custom installation, pass
`-DCMAKE_PREFIX_PATH=/path/to/prefix`.

```bash
git submodule update --init --recursive
cmake -S . -B build/system -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/system
(cd Run && ./openfodder)
```

To build without libgme, use these configure and build commands instead.

```bash
cmake -S . -B build/no-consoles -G Ninja -DOPENFODDER_ENABLE_CONSOLES=OFF
cmake --build build/no-consoles
```

### Using the pinned vcpkg toolchain

On macOS, install SDL3 and SDL3_mixer with their CMake package config files.
Run `bash cmake/BootstrapVcpkg.sh "$PWD/build/vcpkg-tool"` from the repository
root to bootstrap the pinned vcpkg checkout. Once the dependencies are available,
run these commands from the repository root:

```bash
git submodule update --init --recursive
cmake -S . -B build -G Ninja \
    -DCMAKE_TOOLCHAIN_FILE="$PWD/build/vcpkg-tool/scripts/buildsystems/vcpkg.cmake"
cmake --build build
(cd Run && ./openfodder)
```

Single-config builds (such as Ninja and Unix Makefiles) put the executable in
`Run/openfodder`, beside the demo data, campaigns, and scripts. Builds in
different single-config build directories share this output path. To keep
separate executables or stage a package, set `CMAKE_RUNTIME_OUTPUT_DIRECTORY`
at configure time. For an executable in a custom output directory, launch it
with `Run/` as the working directory to use the checkout's runtime data.

## Build support files

Commit `cmake/` together with `CMakeLists.txt`, the vcpkg manifests, build helpers
and workflow changes. These files are build inputs:

- `BootstrapVcpkg.ps1` and `BootstrapVcpkg.sh` install the pinned vcpkg tool used locally and in CI.
- `triplets/` selects Release-only Windows dependency builds.
- The remaining CMake modules, version-header template and GGPO patches support
  dependency discovery, version information and networking.

Downloaded sources, installed libraries, caches and intermediate build files are
generated under the ignored build directories.

## Tests (optional)

The Windows CI test step uses the data and tests repositories and runs:

```
openfodder.exe --appveyor --unit-test-headless
```

You can reproduce this by placing `openfodder.exe` (and all its runtime DLLs) alongside
the checked-out data and tests folders.
