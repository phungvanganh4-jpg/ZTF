#!/bin/sh
# One bounded worker. Never execute an existing project script.
set -eu
set -C
case "$1" in 2|6) ccd="$1";; *) exit 2;; esac
test "$RUN" = REDACTED_LOCAL_PATH/ztf_thinpilot_20261014_7kXFFpYm
cd "$RUN"
test ! -e "ccd${ccd}_stdout.log"
test ! -e "ccd${ccd}_exit.txt"
export TMPDIR="$RUN/tmp" XDG_CONFIG_HOME="$RUN/config" XDG_CACHE_HOME="$RUN/cache"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
set +e
timeout --signal=KILL 60s prlimit --as=1073741824:1073741824 --cpu=60:60 -- python3 -B "$RUN/pilot.py" "$ccd" > "ccd${ccd}_stdout.log" 2>&1
result=$?
set -e
printf '%s\n' "$result" > "ccd${ccd}_exit.txt"
exit "$result"
