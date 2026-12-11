#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "$(uname -m)" in x86_64|amd64) ;; *) echo 'Run this build on x86-64 Linux.' >&2; exit 1;; esac
mkdir -p build/linux-x86_64
compiler=${CXX:-g++}
"$compiler" -std=c++03 -O3 -march=x86-64 -mtune=generic -ffp-contract=off -fno-fast-math \
    -Wall -Wextra -Iinclude -static -static-libgcc -static-libstdc++ \
    src/main_posix.cpp src/synth.cpp src/formats.cpp src/player.cpp src/demo.cpp \
    -o build/linux-x86_64/openma5 -lm -lrt
strip build/linux-x86_64/openma5
file build/linux-x86_64/openma5
readelf -l build/linux-x86_64/openma5
