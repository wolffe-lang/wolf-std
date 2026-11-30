#!/bin/bash
# Run by record.manifest from the clean, committed library checkout.
set -eu
remote=${ALPN_REMOTE:?approved SSH wrapper required}
root=${ALPN_REMOTE_ROOT:?isolated remote lane root required}
snapshot=${ALPN_SNAPSHOT:?committed remote snapshot required}
image=${ALPN_IMAGE:?immutable container image required}
take=${ALPN_TAKE:?unique take name required}
case "$root:$snapshot:$image:$take" in *[!a-zA-Z0-9_:./-]*) exit 64;; esac
head=$(git rev-parse HEAD)
rig=${GAUNTLET_RIG_DIR:?recorder must supply the committed rig directory}
exec "$remote" bash -s -- "$root" "$snapshot" "$head" "$image" "$take" < "$rig/remote-gate.sh"
