# Keep the convenience Make target on the supported CMake build path.
# The dependency helpers bootstrap the default vcpkg checkout.
CMAKE ?= cmake
VCPKG_ROOT ?= $(abspath build/vcpkg-tool)
BUILD_DIR ?= build
BUILD_TYPE ?= Release

.PHONY: all clean

all:
	$(CMAKE) -S . -B $(BUILD_DIR) -DCMAKE_BUILD_TYPE=$(BUILD_TYPE) \
		-DCMAKE_TOOLCHAIN_FILE="$(VCPKG_ROOT)/scripts/buildsystems/vcpkg.cmake"
	$(CMAKE) --build $(BUILD_DIR) --config $(BUILD_TYPE)

clean:
	$(CMAKE) --build $(BUILD_DIR) --target clean --config $(BUILD_TYPE)
