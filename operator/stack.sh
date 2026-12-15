#!/usr/bin/env bash
# Operator wrapper. No VM provisioning, DNS changes, wallet management or deals.
set -euo pipefail
: "${CURIO_SRC:?absolute path of the separate Curio checkout}"
: "${LAB_ROLE:?target or control}"
: "${SKIFF_HTTP_DOMAIN:?owned DNS host without scheme}"
: "${SKIFF_STORAGE:?dedicated mounted piece disk}"
export FOREST_IMAGE=ghcr.io/chainsafe/forest@sha256:fd960e19821e65a003d5d1e0fdbe88dd7a3a2f76879b6ac85531caadf91ff858
export YUGABYTE_IMAGE=yugabytedb/yugabyte@sha256:c5b064da97c22faa426af468c9c7d9155a71032f9ebfe04cc024115bbe29dba6
export SKIFF_MAKE_TARGET=calibnet-skiff FOREST_CHAIN=calibnet
[[ "$CURIO_SRC" == /* && "$SKIFF_STORAGE" == /* ]]
[[ "$LAB_ROLE" == target || "$LAB_ROLE" == control ]]
[[ "$SKIFF_HTTP_DOMAIN" != localhost && "$SKIFF_HTTP_DOMAIN" =~ ^[a-z0-9.-]+$ ]]
[[ "$(git -C "$CURIO_SRC" rev-parse HEAD)" == 83dd053e58ae0d43408a00c910b31247a9e4eba8 ]]
export FULLNODE_API_INFO=""
export SKIFF_IMAGE=lab-skiff:83dd053-calibnet SKIFF_STORAGE SKIFF_HTTP_DOMAIN FOREST_IMAGE
here=$(cd "$(dirname "$0")" && pwd)
cd "$CURIO_SRC"
compose=(docker compose --env-file docker/skiff/.env -f docker/skiff/docker-compose.yaml
         -f docker/skiff/docker-compose.calibnet.yaml -f "$here/forest.yaml")
case "${1:-}" in
  check)
    mountpoint -q "$SKIFF_STORAGE"
    [[ $(df -B1 --output=avail "$SKIFF_STORAGE" | tail -1) -gt 107374182400 ]]
    "${compose[@]}" config --services
    "${compose[@]}" config --images
    ;;
  ps) "${compose[@]}" ps ;;
  build|up|stop-target|start-target|down)
    [[ "${OWN_CALIBRATION_LAB:-}" == approved ]]
    case "$1" in
      build)
        docker build --build-arg SKIFF_MAKE_TARGET=calibnet-skiff \
          --build-arg CURIO_BUILD_COMMIT=83dd053e58ae0d43408a00c910b31247a9e4eba8 \
          --file docker/skiff/Dockerfile --tag "$SKIFF_IMAGE" .
        ;;
      up)
        mountpoint -q "$SKIFF_STORAGE"
        "${compose[@]}" up --no-build --pull missing -d
        ;;
      stop-target|start-target)
        [[ "$LAB_ROLE" == target && "$2" == "$SKIFF_HTTP_DOMAIN" ]]
        [[ "$(docker inspect -f '{{.Config.Image}}' skiff)" == "$SKIFF_IMAGE" ]]
        if [[ "$1" == stop-target ]]; then
          "${compose[@]}" stop skiff
        else
          "${compose[@]}" start skiff
        fi
        docker inspect -f '{{.Id}} {{.Image}} {{.State.Status}} {{.State.StartedAt}} {{.State.FinishedAt}} {{.RestartCount}}' skiff
        ;;
      down) [[ "${2:-}" == records-exported ]] && "${compose[@]}" down ;;
    esac
    ;;
  *) echo "check | build | up | ps | stop-target HOST | start-target HOST | down records-exported" >&2; exit 2 ;;
esac
