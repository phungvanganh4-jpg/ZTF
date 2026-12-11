#!/bin/bash
set -u
set -C
test "$(pwd)" = "$RUN" || exit 80
test ! -e stage_started.txt || exit 81
date +%s > stage_started.txt
for i in $(seq 0 21); do
  timeout --signal=KILL 300s prlimit --as=1073741824:1073741824 --cpu=120:120 -- python3 -B worker.py "$i" > "worker_${i}.log" 2>&1
  code=$?
  printf '%s\n' "$code" > "exit_${i}.txt"
  tail -n 1 "worker_${i}.log"
  if [ "$code" -eq 77 ]; then break; fi
done
date +%s > stage_finished.txt
printf 'SERIAL_STAGE_ENDED\n'
