#!/usr/bin/env bash
# Build a soak image from a clean export of one commit (default HEAD).
#
#   tools/soak/build-image.sh NAME [COMMIT]
#
# The image is the repository's own deployment/docker/Dockerfile, target
# ai-sim, with a wheel built from `git archive COMMIT` -- never from the
# working tree, so uncommitted edits cannot slip into a soak. It is tagged
# localhost/edumatcher-ai-sim:<version>-NAME and labelled with the commit
# (edumatcher.git), which run.sh writes into the run's status file.
set -Eeuo pipefail

name=${1:?usage: build-image.sh NAME [COMMIT]}
commit=$(git rev-parse --verify "${2:-HEAD}^{commit}")
repo=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

git -C "$repo" archive "$commit" | tar -x -C "$work"
(cd "$work" && poetry build --format wheel >/dev/null)
wheel=$(ls "$work"/dist/*.whl)
version=$(basename "$wheel" | cut -d- -f2)
image=localhost/edumatcher-ai-sim:$version-$name

ctx=$work/context
mkdir -p "$ctx/.wheel"
cp "$repo/deployment/docker/Dockerfile" "$repo/deployment/docker/entrypoint.sh" "$ctx/"
cp "$wheel" "$ctx/.wheel/"
podman build --target ai-sim --label "edumatcher.git=$commit" -t "$image" "$ctx"
printf '%s %s\n' "$image" "$commit"
