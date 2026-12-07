#!/usr/bin/env bash
# From Ubuntu WSL, compile only the functional journal plugin in a disposable CPU container.
set -euo pipefail
if [[ $# != 1 ]]; then
  printf 'Usage: bash tests/build-functional-ledger.sh /path/to/new/libfunctional-ledger.so\n' >&2
  exit 2
fi
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
output=$(realpath -m -- "$1")
test -d "$(dirname -- "$output")"
test ! -e "$output"
sdk=$(mktemp -d /tmp/task136-sdk.XXXXXXXX)
cleanup() {
  if [[ "$sdk" == /tmp/task136-sdk.* && -d "$sdk" ]]; then rm -r -- "$sdk"; fi
}
trap cleanup EXIT
cd -- "$sdk"
gcc_version=13.3.0-6ubuntu2~24.04.1
apt-get download "g++-13-x86-64-linux-gnu=$gcc_version" "gcc-13-x86-64-linux-gnu=$gcc_version" \
  "cpp-13-x86-64-linux-gnu=$gcc_version" binutils-x86-64-linux-gnu binutils-common \
  libbinutils libctf0 libctf-nobfd0 libgprofng0 libsframe1 libmpc3 libmpfr6 libisl23 libjansson4
for package in ./*.deb; do dpkg-deb -x "$package" .; done
ln -s x86_64-linux-gnu-ld usr/bin/ld
ln -s x86_64-linux-gnu-as usr/bin/as
docker run --rm --pull=never --network none --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$sdk,target=/sdk" \
  --mount "type=bind,source=$root,target=/workspace,readonly" -w /sdk uav-avoidance-dev:task1 bash -c '
    set -euo pipefail
    export LD_LIBRARY_PATH=/sdk/usr/lib/x86_64-linux-gnu
    /sdk/usr/bin/x86_64-linux-gnu-g++-13 -B/sdk/usr/bin/ -B/sdk/usr/lib/gcc/x86_64-linux-gnu/13/ \
      -B/usr/lib/gcc/x86_64-linux-gnu/13/ -isystem /usr/include/c++/13 \
      -isystem /usr/include/x86_64-linux-gnu/c++/13 -std=c++17 -O2 -shared -fPIC \
      /workspace/src/uav_avoidance/gazebo/functional_ledger.cc \
      $(pkg-config --cflags --libs gz-sim8 gz-plugin2) -o libfunctional-ledger.so
    ldd libfunctional-ledger.so
  '
# Do not overwrite an output created after the first path check.
( set -o noclobber; cat libfunctional-ledger.so > "$output" )
sha256sum -- "$output"
