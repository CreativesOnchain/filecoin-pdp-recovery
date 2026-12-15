#!/usr/bin/env bash
# Target only. Run once under systemd, separate from Skiff, after independent baseline review.
# The observer supplies the absolute Unix deadline from the previously verified window.
set -euo pipefail
: "${KIT:?kit root}" "${RUN:?empty trial directory with fixed.json}" "${DEADLINE:?unix seconds}"
[[ "$LAB_ROLE" == target && "$OWN_CALIBRATION_LAB" == approved ]]
[[ "$DEADLINE" =~ ^[0-9]{10}$ && -f "$RUN/fixed.json" && ! -e "$RUN/journal.jsonl" ]]
[[ ! -e "$RUN/alert.json" && ! -e "$RUN/operations.txt" ]]
left=$((DEADLINE-$(date +%s)))
((left>660 && left<8400))
umask 077
cd "$RUN"
kit() { python3 -B "$KIT/experiment.py" . "$@"; }
stack() { bash "$KIT/operator/stack.sh" "$1" "$SKIFF_HTTP_DOMAIN"; }
prior=$(docker inspect -f '{{.Id}} {{.State.Status}}' skiff)
[[ "$prior" == *" running" ]]
[[ -s "$KIT/operator/forest.yaml" ]]
stack ps >/dev/null
printf '%s pre-stop %s\n' "$(date -u +%FT%TZ)" "$prior" > operations.txt
resume() {
  trap - EXIT
  printf '%s restart-request\n' "$(date -u +%FT%TZ)" >>operations.txt
  kit restart
  stack start-target >>operations.txt
  [[ $(docker inspect -f '{{.Id}} {{.State.Status}}' skiff) == "$prior" ]]
  printf '%s running\n' "$(date -u +%FT%TZ)" >>operations.txt
}
trap resume EXIT
stack stop-target >>operations.txt
[[ $(docker inspect -f '{{.State.Status}}' skiff) == exited ]]
kit stop
printf '%s stopped\n' "$(date -u +%FT%TZ)" >>operations.txt
attempt=0
while (( $(date +%s) < DEADLINE+1200 )); do
  ((attempt+=1))
  source=chainlove
  if ((attempt%2==0)); then source=glif; fi
  printf '%s detect %s\n' "$(date -u +%FT%TZ)" "$source" >>operations.txt
  if timeout 95 python3 -B "$KIT/experiment.py" . detect --source "$source" >>operations.txt; then
    [[ -s alert.json ]]
    break
  fi
  if ((attempt==1 && $(date +%s)<DEADLINE-60)); then
    sleep "$((DEADLINE-60-$(date +%s)))"
  else
    sleep 30
  fi
done
# Always resume on the same container, including after missing or delayed evidence.
resume
