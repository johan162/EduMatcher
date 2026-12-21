#!/usr/bin/env bash
# One soak: start the AI-sim container, sample it, kill processes on time,
# stop it, run the forensics. See tools/soak/README.md for the protocol.
#
#   tools/soak/run.sh --root DIR --image IMAGE [--traders N] [--hours H]
#                     [--speed S] [--start ISO] [--kill 'WHEN PATTERN LABEL [long]']...
#
#   --root     run directory (created); holds status, <N>/, <N>-forensics/, CSVs.
#              On btrfs it gets copy-on-write off (chattr +C) before any file
#              is made in it
#   --image    built by build-image.sh (its edumatcher.git label is recorded)
#   --traders  AI traders (default 300)
#   --hours    wall hours before the stop (default 7)
#   --speed    EM_SPEED, sim seconds per wall second (default 24: a day an hour)
#   --start    EM_START, the sim's start time (default 2026-12-07T08:55)
#   --kill     SIGTERM the process matching PATTERN at WHEN (any `date -d`
#              time, e.g. '2026-12-14 11:05'); EM_RESTART_DEAD=1 restarts it.
#              Repeatable. Example: --kill '2026-12-14 11:05 bin/pm-engine engine'
#              With 'long' the SIGTERM waits for the container's once-a-minute
#              restart check to finish, so the process stays down ~60 s
#              (without it, 0-60 s by chance: wp22 24 s, MN28's case needs 25+)
set -Eeuo pipefail

usage() { sed -n '2,/^set /s/^# \{0,1\}//p' "$0"; exit "${1:-2}"; }

root= image= traders=300 hours=7 speed=24 start=2026-12-07T08:55
kills=()
while (( $# )); do
    case $1 in
        --root) root=$2; shift 2 ;;
        --image) image=$2; shift 2 ;;
        --traders) traders=$2; shift 2 ;;
        --hours) hours=$2; shift 2 ;;
        --speed) speed=$2; shift 2 ;;
        --start) start=$2; shift 2 ;;
        --kill)
            read -r day clock pattern label mode <<<"$2"
            [[ -n "$label" && "${mode:-short}" =~ ^(short|long)$ ]] || usage
            kills+=("$(date -d "$day $clock" +%s) $pattern $label ${mode:-short}")
            shift 2 ;;
        -h|--help) usage 0 ;;
        *) usage ;;
    esac
done
[[ -n "$root" && -n "$image" ]] || usage
tools=$(cd "$(dirname "$0")" && pwd)
seconds=$(( hours * 3600 ))
n=$traders
active=

fail() {
    local code=$?
    trap - ERR
    printf '%s FAILED exit=%s active=%s\n' "$(date -Is)" "$code" "$active" | tee -a "$root/status"
    if [[ -n "$active" ]]; then
        podman logs "$active" > "$root/$n-container.log" 2>&1 || true
        podman stop -t 90 "$active" >> "$root/status" 2>&1 || true
    fi
    exit "$code"
}
trap fail ERR

mkdir -p "$root"
# On btrfs, copy-on-write off before any file exists (files inherit it): COW
# made the recorders' SQLite checkpoints and pm-audit's fsync 2-3x slower and
# growing over the run (Release workplan §9). Recorded, since lags measured
# with and without it do not compare.
fs=$(stat -f -c %T "$root")
if [[ $fs == btrfs ]]; then
    chattr +C "$root"
fi
printf '%s storage fs=%s attrs=%s\n' "$(date -Is)" "$fs" \
    "$(lsattr -d "$root" 2>/dev/null | cut -d' ' -f1 || echo -)" | tee -a "$root/status"
printf '%s image=%s image_id=%s git=%s\n' "$(date -Is)" "$image" \
    "$(podman image inspect "$image" --format '{{.Id}}')" \
    "$(podman image inspect "$image" --format '{{index .Labels "edumatcher.git"}}')" | tee -a "$root/status"
for k in "${kills[@]}"; do
    printf '%s PLANNED KILL %s\n' "$(date -Is)" "$k" | tee -a "$root/status"
done

active="edumatcher-soak-$(basename "$root")-$n"
mkdir "$root/$n" "$root/$n-forensics"
printf '%s START N=%s\n' "$(date -Is)" "$n" | tee -a "$root/status"
podman run -d --name "$active" \
    -v "$root/$n:/data:Z" \
    -e EDUMATCHER_SIM_TRADERS="$n" \
    -e EM_SPEED="$speed" \
    -e EM_START="$start" \
    -e EDUMATCHER_GATEWAY_BIND_HOST=0.0.0.0 \
    -e EM_RESTART_DEAD=1 \
    "$image" >> "$root/status"
printf 'utc,sum_process_cpu_pct,sum_process_rss_gib,process_count\n' > "$root/$n-resources.csv"
printf 'utc,data_bytes\n' > "$root/$n-disk.csv"
python3 "$tools/thread_sampler.py" "$active" "$root/$n-threads.csv" 10 2> "$root/$n-sampler.err" &
sampler=$!
started=$SECONDS
sample=0
while (( SECONDS - started < seconds )); do
    [[ "$(podman inspect --format '{{.State.Running}}' "$active")" == true ]]
    now=$(date -u +%FT%T%z)
    podman exec "$active" ps -eo pcpu=,rss= |
        awk -v now="$now" '{cpu+=$1; rss+=$2; count++} END {if (!count) exit 1; printf "%s,%.1f,%.3f,%d\n", now,cpu,rss/1048576,count}' \
        >> "$root/$n-resources.csv" || printf '%s,NA,NA,0\n' "$now" >> "$root/$n-resources.csv"
    if (( sample % 5 == 0 )); then
        printf '%s,%s\n' "$now" "$(du -sb "$root/$n" 2>/dev/null | cut -f1 || true)" >> "$root/$n-disk.csv"
    fi
    if (( sample == 3 )); then
        podman exec "$active" pm-opctl-cli health > "$root/$n-start-health.txt" 2>&1 || true
        podman exec "$active" pm-opctl-cli list > "$root/$n-start-processes.txt" 2>&1 || true
    fi
    sample=$((sample + 1))
    now_s=$(date +%s)
    for i in "${!kills[@]}"; do
        read -r at pattern label mode check <<<"${kills[$i]}"
        if [[ -z "$check" && now_s -ge at ]]; then
            if [[ "$mode" == long ]]; then
                # The entrypoint's loop runs `pm-opctl-cli list --restart` once
                # a minute: kill just after one, so the next restarts it.
                podman exec "$active" sh -c \
                    'until pgrep -f "[o]pctl-cli list --restart" >/dev/null; do sleep 0.2; done
                     while pgrep -f "[o]pctl-cli list --restart" >/dev/null; do sleep 0.2; done' || true
            fi
            printf '%s KILL %s (SIGTERM %s, %s)\n' "$(date -Is)" "$label" "$pattern" "$mode" | tee -a "$root/status"
            podman exec "$active" pkill -TERM -f "$pattern" >> "$root/status" 2>&1 || \
                printf '%s WARN nothing matched %s\n' "$(date -Is)" "$pattern" | tee -a "$root/status"
            kills[$i]="$at $pattern $label $mode $(( $(date +%s) + 120 ))"
        elif [[ -n "$check" && "$check" != done && now_s -ge check ]]; then
            podman exec "$active" pm-opctl-cli list --no-restart > "$root/$n-after-$label-kill.txt" 2>&1 || true
            printf '%s AFTER %s kill: see %s-after-%s-kill.txt\n' "$(date -Is)" "$label" "$n" "$label" | tee -a "$root/status"
            kills[$i]="$at $pattern $label $mode done"
        fi
    done
    remaining=$((seconds - (SECONDS - started)))
    if (( remaining > 0 )); then
        if (( remaining < 60 )); then sleep "$remaining"; else sleep 60; fi
    fi
done
podman exec "$active" pm-opctl-cli health > "$root/$n-end-health.txt" 2>&1 || \
    printf '%s WARN N=%s final health check failed\n' "$(date -Is)" "$n" | tee -a "$root/status"
podman exec "$active" pm-opctl-cli list > "$root/$n-end-processes.txt" 2>&1
podman stop -t 90 "$active" >> "$root/status"
kill "$sampler" 2>/dev/null || true
podman logs "$active" > "$root/$n-container.log" 2>&1
printf '%s,%s\n' "$(date -u +%FT%T%z)" "$(du -sb "$root/$n" 2>/dev/null | cut -f1 || true)" >> "$root/$n-disk.csv"
active=
printf '%s FORENSICS N=%s\n' "$(date -Is)" "$n" | tee -a "$root/status"
forensic_exit=0
podman run --rm --network=none --entrypoint pm-sim-forensics \
    -v "$root/$n:/data:z" -v "$root/$n-forensics:/out:Z" \
    "$image" --data /data --out /out --jobs 4 --slow > "$root/$n-forensics.log" 2>&1 || forensic_exit=$?
printf '%s FORENSICS_EXIT N=%s exit=%s\n' "$(date -Is)" "$n" "$forensic_exit" | tee -a "$root/status"
[[ "$forensic_exit" -le 1 && -s "$root/$n-forensics/report.md" && -s "$root/$n-forensics/findings.json" ]]
printf '%s COMPLETE N=%s\n' "$(date -Is)" "$n" | tee -a "$root/status"
