#!/bin/bash
# Build the G6 solver image (heavy slot) and record its ID next to the patches:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-solvers heavy 3 30 600 gates/g6/solvers/build.log \
#     bash gates/g6/solvers/build.sh
set -euo pipefail
cd "$(dirname "$0")"
BASE=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
[[ $(docker image inspect opentsense:g93a --format "{{.Id}}") == "$BASE" ]] || { echo "opentsense:g93a is not $BASE"; exit 2; }
TAG=open3d-thermal/g6-solvers:1
docker build --network none -t "$TAG" . > build.out 2>&1 || { tail -40 build.out; exit 1; }
docker image inspect "$TAG" --format '{{.Id}}' | tee image.id
sha256sum Dockerfile build.sh *.patch > inputs.sha256
