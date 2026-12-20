#!/usr/bin/env bash
# Optional control only. Read the upstream manifest as text, never source it.
set -euo pipefail
cd "$(dirname "$0")"
models=${GLIMMER_MODELS:-/srv/models/gguf/muse-glimmer}
mkdir -p "$models/trials"
out="$models/trials/spark-lab-control.gguf"
sha=ded20b3bb3e98b9872a53e6e4c59b4b2e4c77d793c9559ac5c534d415addeb91
if [[ -f $out ]]; then
    echo "$sha  $out" | sha256sum -c -
    exit
fi
commit=3e5dfe8808c09177b22c5d15e392531f2af3c576
manifest=$(curl --fail --silent --show-error "https://raw.githubusercontent.com/NevermindNilas/glimmer-turbo/$commit/versions.env")
base=$(sed -n 's/^HF_BASE=//p' <<< "$manifest")
name=$(sed -n 's/^TARGET=//p' <<< "$manifest")
[[ $base =~ ^https://huggingface\.co/meta-models/[a-zA-Z0-9._-]+/resolve/[a-f0-9]{40}$ ]]
[[ $name =~ ^[a-zA-Z0-9._-]+\.gguf$ ]]
tmp=$(mktemp "$out.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT
curl -fLS --retry 2 --max-time 900 "$base/$name" -o "$tmp"
echo "$sha  $tmp" | sha256sum -c -
mv -n "$tmp" "$out"
