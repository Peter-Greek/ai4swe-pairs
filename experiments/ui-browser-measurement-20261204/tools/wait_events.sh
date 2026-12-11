#!/bin/sh
# Wait up to $1 seconds for a key collection-log event; print new events, attempt counts and the time.
cd "$(dirname "$0")/.." || exit 1
start=$(wc -l < collection-log.jsonl); end=$(( $(date +%s) + ${1:-540} ))
pat='"event": "(window_end|driver_end|claude_usage_limit|soft_pause_claude|stop_file_written|opus_admission_failed|resource_wait|codex_quota_error|window_start)"'
until [ "$(date +%s)" -ge "$end" ] || tail -n +$((start+1)) collection-log.jsonl | grep -qE "$pat"; do sleep 20; done
tail -n +$((start+1)) collection-log.jsonl | cut -c1-240
for d in runs/w*/; do [ -d "$d/batch/attempts" ] && echo "$d $(ls "$d/batch/attempts" | wc -l) attempts"; done
date -u
