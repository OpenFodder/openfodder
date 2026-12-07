#!/usr/bin/env bash
set -euo pipefail

sudo apt-get update --allow-releaseinfo-change
sudo apt-get install -y \
    cmake ninja-build build-essential git pkg-config curl zip unzip \
    libasound2-dev libpulse-dev libudev-dev libx11-dev libxext-dev \
    libxrandr-dev libxcursor-dev libxi-dev libxss-dev libxtst-dev \
    libwayland-dev libxkbcommon-dev libdrm-dev libgbm-dev \
    libegl1-mesa-dev libgl1-mesa-dev \
    libflac-dev libogg-dev libvorbis-dev libmpg123-dev libopusfile-dev \
    libxmp-dev libcurl4-openssl-dev

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
bash "$project_root/cmake/BootstrapVcpkg.sh" "$project_root/build/vcpkg-tool"

build_dir="$(mktemp -d)"
trap 'rm -rf -- "$build_dir"' EXIT

git clone --depth 1 --branch release-3.4.10 https://github.com/libsdl-org/SDL.git "$build_dir/SDL"
cmake -S "$build_dir/SDL" -B "$build_dir/SDL/build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr/local
cmake --build "$build_dir/SDL/build" --parallel
sudo cmake --install "$build_dir/SDL/build"

git clone --depth 1 --branch release-3.2.4 https://github.com/libsdl-org/SDL_mixer.git "$build_dir/SDL_mixer"
cmake -S "$build_dir/SDL_mixer" -B "$build_dir/SDL_mixer/build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr/local \
    -DSDLMIXER_VENDORED=OFF -DSDLMIXER_MOD_XMP=ON \
    -DSDLMIXER_MOD_XMP_LITE=OFF -DSDLMIXER_MOD_XMP_SHARED=OFF
cmake --build "$build_dir/SDL_mixer/build" --parallel
sudo cmake --install "$build_dir/SDL_mixer/build"
