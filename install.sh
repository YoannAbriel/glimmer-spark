#!/usr/bin/env bash
# A private virtual environment, local CUDA build and tests. No weight downloads.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
if [[ "$PWD" =~ [[:space:]] ]]; then echo "Use a build path without spaces" >&2; exit 1; fi
export PATH=/usr/local/cuda/bin:$PATH
case ${1:-} in
    --check|"") ;;
    *) echo "Usage: ./install.sh [--check]" >&2; exit 2;;
esac
python3 --version
python3 -c 'import sys,venv; sys.exit("Python 3.11+ required") if sys.version_info < (3,11) else None'
missing=()
for tool in cmake git c++ ninja curl sha256sum nvidia-smi nvcc flock ss journalctl; do
    command -v "$tool" >/dev/null || missing+=("$tool")
done
if (( ${#missing[@]} )); then
    echo "Missing Linux build dependencies: ${missing[*]}" >&2
    exit 1
fi
python3 hardware.py
if [[ ${1:-} == --check ]]; then exit 0; fi
mkdir -p .lab
exec 9>>.lab/lock
flock -n 9 || { echo "Lab already running" >&2; exit 1; }
if [[ ! -x .lab/swenv/bin/python ]];then python3 -m venv .lab/swenv; fi
.lab/swenv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
bash build.sh
python3 build_pilot.py
if python3 -c 'from hardware import detect; import sys; sys.exit(0 if detect().spark else 1)';then
    python3 build_tiles.py --warps 6
fi
.lab/swenv/bin/python -m unittest discover -q
echo "Ready. Run ./glimmer.sh --help"
