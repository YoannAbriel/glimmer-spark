# ![Glimmer Spark](docs/glimmer.svg)

Run a coding model on your NVIDIA DGX Spark and connect your editor and agents to the same local server. Bring your own GGUF text model. The tested platform is Linux ARM64, GB10 and CUDA 13. Other NVIDIA GPUs are experimental.

[Full guide](README.md) · [Test results](VALIDATION.md) · [License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

![With four free slots, code6 takes the first request and batch takes the next three. A fifth gets HTTP 429 if all four are still active.](docs/route.svg)

## Build

Use a directory without spaces. You need Python 3.11+ with venv and pip, a C++17 compiler, CUDA nvcc, nvidia-smi, Git, CMake, Ninja, curl, sha256sum, flock, ss and journalctl. On a multi-GPU system, select one numeric GPU index with `CUDA_VISIBLE_DEVICES`. From the project root, run the following commands as an ordinary user.

```bash
./install.sh --check
./install.sh
./glimmer.sh --model /path/to/text.gguf
```

The installer fetches pinned engine sources and Python dependencies into `.lab`. Bring your own local model. For the specialized Glimmer path on GB10, set `GLIMMER_MODELS` to a folder containing the compatible target as `fast.gguf` and the matching DFlash-2 auxiliary as `draft-int4.gguf`. Then run `./glimmer.sh`. Use `--check` to inspect the plan before loading weights.

## Query

```bash
curl -q --noproxy '*' -i http://127.0.0.1:18042/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"auto","messages":[{"role":"user","content":"Write a Python leap-year function."}],"temperature":0,"max_tokens":1024}'
```

The gateway supports text, one completion per request and streaming. Check `/health` for active slots and `X-Glimmer-Route` for the selected engine. Glimmer prioritizes speculative trees and uses linear DFlash for concurrent work. Other GGUF models use native n-gram lookup for code edits and prefer ordinary decoding for other requests when available. The router can use the other engine when the preferred one is busy. See the [routing guide](docs/routing.md) to specify intent and interpret decision headers. At capacity it returns HTTP 429.

On GB10 the default is four slots when the memory estimate allows it, otherwise one. Multiple slots start two processes by default. Use [`--single-engine --slots 4`](docs/memory.md) to share one copy across four slots or `--slots 1` to keep the dedicated single-request engine. Default context per slot is 16,384 tokens. For a larger group try `--slots 32 --ctx 4096` with sufficient memory. Stop with Ctrl+C.

Use on a trusted machine only. The gateway and engines bind to loopback without authentication. Keep ports 18042–18044 private. The experimental direct-answer profile is excluded from auto routing because it failed calculation and JSON tests.

## Reading performance numbers

![One stream generates six tokens in six steps. Four parallel streams produce twenty-four in total, still six per stream.](docs/parallel.svg)

Aggregate throughput counts tokens from all active responses. For example, 202 tokens/s shared equally by 32 continuously active agents means about 6.31 tokens/s per agent. This calculation illustrates the difference between aggregate and individual rates. The [32-slot smoke test](VALIDATION.md) checked short answers only. For single-request measurements, see the [temperature-zero comparison](QUALITY.md) and the [tuning report](TUNING.md).

## License

The original code is free to use, modify and redistribute under the MIT license. Keep all required notices. Model weights have separate terms.
