#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p build/aarch64
compiler=${CXX_AARCH64:-aarch64-linux-gnu-g++}
"$compiler" -std=c++03 -O3 -mcpu=cortex-a53 -ffp-contract=off -fno-fast-math \
    -Wall -Wextra -Iinclude -static -static-libgcc -static-libstdc++ \
    src/main_posix.cpp src/synth.cpp src/formats.cpp src/player.cpp src/demo.cpp \
    -o build/aarch64/openma5 -lm -lrt
aarch64-linux-gnu-strip build/aarch64/openma5
file build/aarch64/openma5
aarch64-linux-gnu-readelf -l build/aarch64/openma5
