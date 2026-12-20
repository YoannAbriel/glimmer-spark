#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .lab
cd .lab
export PATH=/usr/local/cuda/bin:$PATH
arch=$(python3 ../hardware.py --arch)
base=e922afc6eaafefa3aafe1ef5a806643171b46841
turbo=3e5dfe8808c09177b22c5d15e392531f2af3c576
sha=8c469cf8338ea196b03c36d6c8f84667d71b90280475822e84ecc6e5a961db43
if [[ ! -e turbo.patch ]]; then
  curl --retry 3 -fSL "https://raw.githubusercontent.com/NevermindNilas/glimmer-turbo/$turbo/patches/glimmer-turbo.patch" -o turbo.patch.part
  echo "$sha  turbo.patch.part" | sha256sum -c -
  mv turbo.patch.part turbo.patch
fi
echo "$sha  turbo.patch" | sha256sum -c -
if [[ ! -d engine ]]; then
  stage=$(mktemp -d source.XXXXXXXX)
  trap 'rm -rf -- "$stage"' EXIT
  git -C "$stage" init -q
  git -C "$stage" fetch -q --depth 1 https://github.com/ggml-org/llama.cpp "$base"
  git -C "$stage" -c advice.detachedHead=false checkout -q "$base"
  git -C "$stage" apply --check --whitespace=nowarn ../turbo.patch
  git -C "$stage" apply --whitespace=nowarn ../turbo.patch
  echo "$sha" > "$stage/.turbo-version"
  mv "$stage" engine
  trap - EXIT
fi
test "$(git -C engine rev-parse HEAD)" = "$base"
test "$(cat engine/.turbo-version)" = "$sha"
python3 ../adapt.py --check-overlays
cmake -S engine -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES="$arch" -DCMAKE_CUDA_COMPILER="$(command -v nvcc)" -DLLAMA_BUILD_TESTS=ON -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_UI=OFF
cmake --build build -j "${JOBS:-10}" --target llama-server
python3 ../build_tiles.py
build/bin/llama-server --version
