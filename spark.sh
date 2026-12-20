#!/usr/bin/env bash
# shellcheck disable=SC2029
# Mac: temporary forwarding to a separate text-only engine. Ctrl-C stops it.
set -euo pipefail
cd "$(dirname "$0")"
if [[ -r .lab/target && -z ${SPARK_SSH:-} ]]; then read -r SPARK_SSH < .lab/target; fi
target=${SPARK_SSH:?Set SPARK_SSH to your SSH host}
[[ $target != -* && $target != *" "* ]] || exit 2
profile=${1:-spark}
case "$profile" in auto|code|code6|direct|spark|turbo|t8|t16|reference) ;; *) echo "Unknown profile" >&2; exit 2;; esac
if [[ $profile == direct ]]; then
    echo "Experimental direct answers. Plain text only, no tool calls. Check calculations." >&2
fi
umask 077
mkdir -p "$HOME/.ssh/cm"
mux="$HOME/.ssh/cm/spark-llm-%C"
ssh_opts=(-o ControlPath="$mux" -o ControlMaster=auto -o ControlPersist=15m -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8)
forward=127.0.0.1:18042:127.0.0.1:18042
unit="glimmer-lab-$$-$RANDOM"
ssh "${ssh_opts[@]}" "$target" 'test -f "$HOME/glimmer-runtime/spark-lab/serve.py"'
ssh -S "$mux" -O forward -L "$forward" "$target"
# Called through the EXIT trap. Profile is allowlisted above, the unit uses the PID.
# shellcheck disable=SC2317,SC2329
cleanup(){
    ssh "${ssh_opts[@]}" "$target" "systemctl --user stop $unit.service" >/dev/null 2>&1 || :
    ssh -S "$mux" -O cancel -L "$forward" "$target" >/dev/null 2>&1 || :
}
trap cleanup EXIT
trap 'exit 130' INT TERM
if [[ $profile == auto ]]; then
    command_line='bash glimmer.sh --alias glimmer'
else
    command_line="python3 serve.py $profile --kernels loop --cost 0.01,0.10,0.10"
fi
ssh "${ssh_opts[@]}" "$target" "systemd-run --user --collect --unit=$unit --property=RuntimeMaxSec=14400 --property=NoNewPrivileges=yes --working-directory=\$HOME/glimmer-runtime/spark-lab $command_line"
sleep 2
for i in {1..190}; do
    if curl -q --noproxy '*' -fs --max-time 2 http://127.0.0.1:18042/health >/dev/null; then
        ssh "${ssh_opts[@]}" "$target" "systemctl --user is-active --quiet $unit.service"
        echo "Glimmer $profile  http://127.0.0.1:18042/v1   model=glimmer   Ctrl-C to stop"
        while sleep 30; do
            ssh "${ssh_opts[@]}" "$target" "systemctl --user is-active --quiet $unit.service" || exit 1
        done
    fi
    sleep 1
    if (( i % 5 == 0 )); then
        ssh "${ssh_opts[@]}" "$target" "systemctl --user is-active --quiet $unit.service" || exit 1
    fi
done
echo "Startup timed out" >&2
exit 1
