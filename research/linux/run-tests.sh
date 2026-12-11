#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p build/linux-x86_64/test-runner
cat > build/linux-x86_64/test-runner/openma5.exe <<'EOF'
#!/bin/sh
exec "$(dirname "$0")/../openma5" "$@"
EOF
chmod +x build/linux-x86_64/test-runner/openma5.exe
OPENMA5_TEST_BUILD=build/linux-x86_64/test-runner python3 tests/test_integration.py > build/linux-x86_64/integration.log 2>&1
OPENMA5_TEST_BUILD=build/linux-x86_64 python3 tests/test_convert.py > build/linux-x86_64/conversion.log 2>&1
OPENMA5_PLAYBACK_EXE="$PWD/build/linux-x86_64/openma5" python3 research/station/test_playback_loop.py > build/linux-x86_64/playback.log 2>&1
