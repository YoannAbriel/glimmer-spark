# Glimmer Spark · Experimental profiles

[One hour of tuning and local model compatibility](TUNING.md) · [Functional tests](QUALITY.md)

This experiment speeds up a single stream of code generation on the NVIDIA GB10. Models stay in `/srv/models`. The lab runs independently of the existing chat service. This repository contains neither model weights nor the third-party engine.

[Temperature-zero comparison](QUALITY.md) · [Compare responses side by side](results/comparison.html) · [Spark benchmarks](RESULTS.md) · [Raw measurements](results/)

The DFlash-2 draft model proposes several continuations. Glimmer Turbo lets the target model verify multiple branches in one forward pass. Only one path survives. Incorrect predictions waste the work spent checking the other branches.

![Simplified example of checking several possible continuations after return in a single pass.](docs/speculation.svg)

Our policy in `budget.hpp` adjusts the tree width during generation. It estimates the marginal benefit of adding eight candidates from the probability of reaching the next candidate and the decline in that probability over four positions. It compares this benefit with the probability mass already covered, weighted by the relative cost of the next increase in width. The three cost estimates are tunable assumptions and can vary across workloads on the GB10.

The policy decides whether to grow the tree before sampling the next candidate. It leaves the target distribution and the engine's verification rule unchanged. Numerical differences and different random draws can still affect the output.

When `SPARK_TREE_COST` is unset, Glimmer Turbo's original thresholds apply. Set `SPARK_TRACE=1` to record actual tree widths and count tensor conversions. These trace entries omit generated text and token IDs.

## Run a single-request profile from a Mac

```bash
cd ~/work/glimmer-spark
./spark.sh code
```

Point another terminal or an OpenAI-compatible editor at `http://127.0.0.1:18042/v1` and use the model name `glimmer`. The lab server handles one text request at a time. Its 65,536-token context covers both input and output. On the test machine, the existing 32-slot service with vision runs separately on port 8040.

The tunnel listens on the loopback interface. No API key is configured. Press Ctrl+C in the launcher terminal to stop its temporary unit. The maximum runtime is four hours.

The local `.lab/target` file holds the Spark's SSH destination and is ignored by Git. In a fresh clone, set `SPARK_SSH` to your SSH host alias. The launcher expects a compiled engine in `~/glimmer-runtime/spark-lab` on the Spark. It exits on SSH failure without prompting for credentials.

The examples below use English. Recorded benchmark prompts retain their original language.

```bash
curl -fsS http://127.0.0.1:18042/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"glimmer","messages":[{"role":"user","content":"Write a Python binary search function and its tests."}],"temperature":0,"reasoning_effort":"low","max_tokens":1024}'
```

Use `code` for file edits. With no argument, the launcher defaults to the earlier `spark` profile. To compare profiles, restart with `./spark.sh reference`, `./spark.sh turbo`, or `./spark.sh spark`. All use the same Uncensored target model. For automatic routing across multiple slots, see [auto mode](README.md).

The optional `./spark.sh code6` profile uses six warps per block for small quantized matrix multiplications. If you built the engine with `build.sh`, run these two additional build steps on the Spark.

```bash
python3 build_pilot.py
python3 build_tiles.py --warps 6
```

For simple code you can test, `./spark.sh direct` starts the experimental direct-answer mode. It requires `build_pilot.py`. Use plain text without tool calls. Tests exposed arithmetic and JSON formatting errors. For general use, prefer `code6`.

## Edit a local file

Start `./spark.sh code` from the repository on your Mac. In another terminal, change to the root of the project you want to edit. The following commands produce a diff for review and check whether it applies. They leave the file untouched and never execute the generated code.

```bash
python3 ~/work/glimmer-spark/edit.py path/to/file.py "Also handle an empty list" > proposal.diff
git apply --check proposal.diff
```

The client sends the selected file to the lab server through the tunnel. Choose a UTF-8 text file under the current directory with LF line endings and a final newline. The model must return the complete file in a single fenced code block. The client rejects truncated answers, invalid Python syntax, and files that change while the request is in progress. Review the diff and run the project's tests. Syntax validation and `git apply --check` alone cannot establish behavioral correctness.

To ask several questions about the same Python file, keep the server running and use `--reuse`. The client puts the shared prompt prefix before the question. It still sends the entire file to the Spark and reports how many tokens the server reused. Use this option only in a private session. File changes, intervening requests, and server sleep can reduce the benefit. The option also works for edits.

```bash
python3 edit.py --reuse --ask-json bench.py "What are the port and the context size, in that order?"
python3 edit.py --reuse --ask-json bench.py "List the tasks in the confirm suite in order."
python3 edit.py --reuse validate.py "Only replace depth > 20 with depth > 32" > proposal.diff
```

### How the code profile works

- The engine looks for a match of at least 12 consecutive tokens in the input. It can propose up to 127 tokens following that match in one step, without sampling from the draft model.
- Glimmer evaluates all positions together and selects tokens in order. At the first mismatch, it discards the rest of the block. After accepting a long run, the engine makes one attempt to resume at the corresponding offset in the source file. This helps when one word replaces another. If no usable match remains, the adaptive tree takes over.
- `copy.hpp` limits proposals to the space available in the context, the remaining output budget, and the reserved batch. Positions beyond 64 use the engine's general mask calculation. Each request starts with a fresh cursor.
- `build_tiles.py` recompiles one CUDA file using the isolated engine's Ninja commands. A second local library reduces the block size from 32 rows to 16 for selected Q4_K down projections with an inner dimension of 19,968. Rounding differences can change the generated text. The weights remain unchanged. The `spark` profile keeps the original kernels.
- Throughput on nearly unchanged files depends on how much text the engine can reuse. Expect smaller gains on extensive rewrites, short answers, and design tasks. Include prompt processing time in your measurements.

## Reproduce the benchmarks on the Spark

The examples use `~/glimmer-runtime/spark-lab` as the working directory. Adjust it to your clone. Run commands on the Spark as detached user jobs, with only one benchmark running at a time.

The test system used a GB10 running ARM64 Linux, CUDA 13 with nvcc, GCC, Ninja, CMake, Git, Python 3.11 or later, curl, and Ubuntu system utilities. The build targets the detected compute capability, `sm_121` on the GB10. It also builds the CUDA variant in `.lab/tiles`. The script `build.sh` pins both upstream revisions. Local patches apply only to `.lab/engine`.

```bash
cd ~/glimmer-runtime/spark-lab
systemd-run --user --collect --unit=spark-build --working-directory="$PWD" bash install.sh
journalctl --user -u spark-build -f
```

After the build finishes, run one operation at a time. Wait for each detached job to finish before starting the next. You can also run the CPU-only logic tests on a Mac with `bash test.sh` if the Linux build directory is absent.

```bash
systemd-run --user --collect --unit=spark-test --working-directory="$PWD" bash test.sh
systemd-run --user --collect --unit=spark-work --working-directory="$PWD" python3 -u bench.py --tag measurements --suite work --kernels loop --cost 0.01,0.10,0.10 spark code
systemd-run --user --collect --unit=spark-compare --working-directory="$PWD" python3 -u bench.py --suite screen --tag trial reference t8 t16 turbo spark
systemd-run --user --collect --unit=spark-long --working-directory="$PWD" python3 -u bench.py --tag longrun --suite long --kernels loop --cost 0.01,0.10,0.10 code spark
python3 report.py .lab/trial.jsonl
```

Place the target model at `fast.gguf` and Meta's draft model at `draft-int4.gguf` under `/srv/models/gguf/muse-glimmer`. Set `GLIMMER_MODELS` to use another directory. The `reference` profile uses `../build/bin/llama-server` or the path specified by `GLIMMER_BASE`. The `--official` option requires `trials/spark-lab-control.gguf`. The optional `fetch-control.sh` script downloads this 15.69 GB control model and verifies its SHA-256 checksum before installing it. The build script downloads no weights.

Each benchmark tag names a JSONL file. Use a new tag for every run. Timed generation tasks have a fixed output length that includes reasoning tokens. The benchmark records elapsed time, server-reported decoding speed, a hash of the visible answer, and tree widths. Raw engine logs stay in `.lab`.

Correctness tests let the model stop naturally. A restricted interpreter evaluates the two small generated functions and rejects unknown operations. The benchmark never runs arbitrary generated code.

## Benchmark profiles and options

- `reference` uses the Spark's baseline engine with seven linear proposals and the same INT4 draft model as the candidate profiles. All profiles use one text-only slot, so the baseline reproduces only part of the regular service.
- `chain` and `deep` use the modified engine with chains of seven and 15 proposals, respectively.
- `t8`, `t16`, and `t24` fix the number of positions verified, including the root.
- `turbo` uses Glimmer Turbo's tree growth settings. You can select the CUDA kernel profile and cache precision independently.
- `spark` enables our adaptive policy. The option `--cost 0.01,0.10,0.10` sets the growth thresholds at 8, 16, and 24 positions.
- `--kernels safe` disables the experimental SMALLOPS, DRAFTOPT, and LOOPOPT groups. `--kernels loop` keeps the loop optimizations enabled. Other modes are for diagnostics and can produce incoherent text. The interactive launcher omits them.
- `--pack` enables compact conversion on the integrated CUDA GPU and forces memory-mapped loading so the engine can inspect the blocks. Conversion requires uniform quantization scales and backend support for the tensor. This experimental option defaults to off. Use `--kv q8_0` to change cache precision from the current `f16` setting.

Load checks use the user systemd instance, journalctl, available memory, and nvidia-smi. A benchmark stops if the main service starts generating during the test. A manually launched lab server stays active if you use the chat service concurrently. It enters sleep mode after three minutes of inactivity.

## Provenance

See the [third-party notices](THIRD_PARTY_NOTICES.md) for both MIT-licensed dependencies. [Glimmer Turbo](https://github.com/NevermindNilas/glimmer-turbo/tree/3e5dfe8808c09177b22c5d15e392531f2af3c576) provides the draft tree, sampling, and CUDA kernels. [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/e922afc6eaafefa3aafe1ef5a806643171b46841) provides the inference engine. The local changes cover tree width selection, context reuse, CUDA block geometry, integrated GPU detection, instrumentation, and tests. Credit for the upstream implementations belongs to their respective authors. Published RTX 3090 measurements do not transfer directly to the GB10.
