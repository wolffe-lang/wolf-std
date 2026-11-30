#!/bin/bash
# Complete gate in a caller-supplied isolated correctness container.
set -eu
root=${1:?remote lane root required}
snapshot=${2:?committed snapshot directory required}
head=${3:?full head required}
image=${4:?immutable image required}
take=${5:?take name required}
case "$root" in /*) ;; *) exit 64;; esac
case "$root" in *[!a-zA-Z0-9_./-]*) exit 64;; esac
case "$snapshot:$take" in *[!a-zA-Z0-9_:-]*) exit 64;; esac
case "$head" in *[!0-9a-f]*|'') exit 64;; esac
[ "${#head}" -eq 40 ] || exit 64
case "$image" in sha256:*) ;; *) exit 64;; esac
digest=${image#sha256:}
case "$digest" in *[!0-9a-f]*|'') exit 64;; esac
[ "${#digest}" -eq 64 ] || exit 64
cd "$root"
printf 'remote-container image=%s cpus=2 memory=4g swap=0 network=none identities=private-tmpfs init=podman\n' "$image"
exec podman run --rm --pull=never --init --name tls-alpn-complete-gate --cpus 2 --memory 4g --memory-swap 4g --network none --tmpfs /work/private:rw,size=512m,mode=0700 --workdir "/work/$snapshot" --volume "$root:/work" --env HOME=/work/home --env TMPDIR=/work/temp --env SHELL=/bin/sh --env CARGO_HOME=/work/cargo-home --env CARGO_TARGET_DIR="/work/target-$head" --env CARGO_BUILD_JOBS=2 --env CARGO_NET_OFFLINE=true --env PATH=/work/toolchain/rust/bin:/usr/bin:/bin --env WOLF_BIN=/work/toolchain/wolf/wolf-0.2.41-x86_64-unknown-linux-gnu/wolf --env LUPIN_BIN=/work/toolchain/lupin/lupin-0.1.63-x86_64-unknown-linux-gnu/lupin --env RECORD_HEAD="$head" --env RECORD_TAKE="$take" "$image" /bin/bash -c '
set -eu
ulimit -c 0
python3 -I ci/alpn/gate.py --head "$RECORD_HEAD" --log "/work/records/complete-$RECORD_HEAD-$RECORD_TAKE.log" --baseline-std /work/trunk-baseline/std --oracle-scratch /work/private/oracle
'
