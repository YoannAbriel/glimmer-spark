# ![Glimmer Spark · Faster local code generation on NVIDIA DGX Spark](docs/glimmer.svg)

**Glimmer Spark helps your local AI write code faster.** Run it on an NVIDIA DGX Spark and connect your editor and coding agents to the same server. When you edit a file, it can reuse unchanged code instead of generating it all over again.

[Get started](QUICKSTART.md) · [Try the offline demo](#try-it-without-a-gpu) · [Agent benchmarks](evaluation/explore/HOLDOUT.md) · [Other benchmarks](evaluation/) · [How it works](docs/)

## How much time does it save?

On [12 fresh Python issues](evaluation/explore/HOLDOUT.md), **direct fixed 7 in 103 seconds**, including startup and tests. Automatic routing fixed the same seven in 221 seconds. Always using reasoning fixed eight in 419 seconds. It caught two bugs direct missed and missed one direct fixed.

One ticket already passed part of its baseline. With that ticket removed, the scores are **6/11, 6/11 and 7/11** respectively. These are single runs on a small sample. The earlier routing gain did not carry over.

**Follow-up with developer tests.** We gave the agent a small reproduction script for each of those same issues. The [automatic retry loop](evaluation/explore/LOOP.md) solved **9/12** (8/11 strict). Seven passed immediately and two needed reasoning. The batch took 379 s including those checks. Separate grading took another 89 s. The scripts were written after the earlier results were known.

![Time from launch to the last test result](docs/holdout.svg)

<details>
<summary>Earlier routing experiments and their limitations</summary>

On [15 issues across four Python projects](evaluation/explore/AUTO.md), the agent solved **10/15 in 135.60 s** with automatic routing at a four-file threshold. Always using `fast` solved the same ten in 359.21 s. Always using `direct` took 98.25 s and solved nine. These are single runs before grading, with three other tickets excluded because the reference solutions failed locally.

In a separate follow-up, we let the agent reopen a file named in a rejected edit. That version solved **11/15 in 133.96 s**. We added the rule after seeing these failures. [See the test costs and two end-to-end runs](evaluation/explore/AUTO.md#does-keeping-one-server-warm-actually-help).

![How routing affects time and the number of issues solved](docs/auto.svg)

</details>

<details>
<summary>Earlier results on the 15 issues used to tune routing</summary>

On [15 Django, pytest and Sphinx issues](evaluation/explore/TRANSFER.md), the experimental `direct` profile proposed patches in **94.49 s** versus **342.53 s** with `fast`. Each fixed **10/15**, with nine fixes in common. A repeat of `direct` took **94.29 s** and produced all 15 patches byte for byte. Most of the time saving came from shorter answers. These times exclude grading and server startup.

![Time to propose patches and the issues each profile solved](docs/transfer.svg)

</details>

<details>
<summary>Why we added the file selection shortcut</summary>

On [ten real Django and pytest issues](evaluation/explore/), our local agent found the code and proposed patches in **136.82 s with the shortcut** versus **230.89 s with standard DFlash**. Both solved the same eight issues. Three successful patches each changed two files. Times exclude tests. This was one run per configuration on a selected sample.

![Time for ten edits, from 20 model calls to 14](docs/agent.svg)

</details>

<details>
<summary>Earlier prompt, maintenance and known-file experiments</summary>

![Standard DFlash vs code6 on a GB10. The 24 prompts took 201.03 s vs 141.39 s, with 21 of 23 automated tasks correct for both. Six agent tasks took 114.65 s vs 55.24 s, with five vs six solved.](docs/evaluation.svg)

In the [24-prompt benchmark](evaluation/), both profiles failed the same two SQL tasks. For the [six maintenance tickets](evaluation/#six-repository-changes), the agent chose a file, edited it and ran regression tests. One retry accounts for most of the timing difference. These are single runs on this repository.

On [six Django and pytest issues from SWE-bench Verified](evaluation/verified/), both profiles fixed the same **5 of 6** twice. With the source file supplied, average request time for all six fell from **83.13 s to 65.99 s**. One shorter response accounted for 72% of the gain. These times exclude testing.

</details>

### Same Python code. 20 seconds sooner.

In an [earlier comparison](QUALITY.md), we asked Glimmer to write a function that finds gaps in a calendar. The model alone took **23.78 s**. Standard DFlash took **4.64 s**. Glimmer Spark’s `code` profile took **3.51 s**. All three returned the exact same Python function and passed all 501 checks.

<details>
<summary>See the exact code and second run</summary>

```python
def free_slots(busy, start, end, duration):
    if duration <= 0:
        raise ValueError("duration must be positive")
    if end <= start:
        return []
    intervals = []
    for pair in busy:
        a, b = pair
        if b <= a:
            continue
        if b <= start or a >= end:
            continue
        intervals.append((a if a > start else start, b if b < end else end))
    intervals.sort()
    result = []
    cur = start
    for a, b in intervals:
        if a > cur:
            if a - cur >= duration:
                result.append((cur, a))
        if b > cur:
            cur = b
    if cur < end and end - cur >= duration:
        result.append((cur, end))
    return result
```

On the second run, the model alone took 23.70 s, standard DFlash took 4.69 s and the `code` profile took 3.48 s. All three returned the same code again. [Recorded responses](results/quality.jsonl) · [Checks](results/scores.jsonl)

</details>

Across [all six tasks](QUALITY.md) on a warmed-up GB10 at temperature zero, `code` cut total response time by **24% compared with standard DFlash** and 79.3% compared with the model alone. Two of six answers matched exactly across all three profiles.

## Install on the Spark

The tested platform is Linux ARM64 with a GB10 and CUDA 13. Other NVIDIA GPUs are experimental. Use a directory without spaces. You need Python 3.11 or later with venv and pip, the CUDA compiler nvcc, a C++17 compiler, CMake, Ninja, Git, curl, sha256sum, flock, ss, journalctl and nvidia-smi.

Run these commands from the project root as a regular user.

```bash
./install.sh --check
./install.sh
```

The first command checks the tools and GPU offline. The [patch guide](docs/patches.md) explains how the build checks the pinned source files. The second creates a Python environment under `.lab`, fetches pinned versions of llama.cpp and Glimmer Turbo, verifies the patch, builds the engines and runs the Python tests. It requires internet access. The project neither bundles nor downloads model weights. On a multi-GPU system, set `CUDA_VISIBLE_DEVICES` to a single numeric index before installation and launch.

## Start a model

**Local GGUF file.** Replace the path with a text model supported by the pinned llama.cpp version.

```bash
./glimmer.sh --model /path/to/model.gguf --check
./glimmer.sh --model /path/to/model.gguf
```

**Glimmer with DFlash-2.** Place the weights or symbolic links in the same directory. Name the Q4 target `fast.gguf` or the Q6 target `current.gguf`, and the matching draft model `draft-int4.gguf`. Check that the pair is compatible before launch. The preflight check identifies the model family and aliases. It cannot verify where the weights came from.

```bash
export GLIMMER_MODELS=/path/to/glimmer
./glimmer.sh --check
./glimmer.sh
# To switch to Q6, stop the server first, then run
./glimmer.sh --model "$GLIMMER_MODELS/current.gguf"
```

The default Glimmer directory is `/srv/models/gguf/muse-glimmer`. Use `--check` to see the launch plan without loading the model. For a Mac client, see [Connect from a Mac](#connect-from-a-mac).

## Send a request

Open a second terminal and call the text Chat Completions API. The `X-Glimmer-Route` response header identifies the selected engine.

```bash
curl -q --noproxy '*' -i http://127.0.0.1:18042/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"auto","messages":[{"role":"user","content":"Write a Python function that checks whether a year is a leap year."}],"temperature":0,"max_tokens":1024}'
```

- `GET /health` lists engines and active requests. `GET /v1/models` advertises the local alias, configurable with `--alias`. The name `auto` is always accepted.
- `POST /v1/chat/completions` accepts one text completion per request and supports streaming with `stream: true`. The router forwards tool and format options to the engine. Model support varies. The server never executes tools.
- When all slots are busy, the router returns HTTP 429 with `Retry-After: 1`. The client must retry. Each JSON body is limited to 4 MiB and each engine call to 15 minutes.
- Use the service on a trusted machine only. It has no authentication. Keep ports 18042–18044 on loopback and private. Engine logs may contain private text. Stop the server with Ctrl+C.

## Propose a Python fix

Give the experimental agent a local Git repository and an issue description. It searches Python sources, reads relevant sections and writes one patch for review. It can change multiple files. The CLI leaves your checkout untouched and never runs project code.

**Have a test that reproduces the bug?** [Enable automatic test and retry](evaluation/explore/LOOP.md) with the optional `checked` chat profile. It runs your Python check in an offline Docker container. It returns a passing patch for review or retries once with reasoning on the same engine. Neither attempt writes to your checkout.

**Prefer chat?** [Start the optional repair adapter](evaluation/explore/CHAT.md) for one trusted repository. Ask `glimmer-repair` for a diff. If it fails your tests, try `glimmer-repair-reason` on the same engine with the default profile. The adapter runs separately from ordinary chat.

**Preview the decision on CPU.** Run from the Glimmer Spark directory with the project set to a trusted local Git checkout.

```bash
python3 -m evaluation.explore.propose /path/to/project --auto --preview \
  --issue "Make order_total() include shipping in both the store and the cart."
```

**Generate a patch.** Replace `--preview` with `--out proposal.patch`. The default `--auto` setting chooses reasoning when the same named symbol is defined in at least two files among the top ten hits. Otherwise it starts with a direct answer. Try `--min-files 4` for the calibrated setting. If the first direct answer fails validation, the agent can switch to reasoning without reloading the model.

Run from Glimmer Spark with the Q4 target and INT4 draft installed. This starts its own server (code6 by default), so the lab and port 18042 must be free.

```bash
python3 -m evaluation.explore.propose /path/to/project --auto --min-files 4 \
  --issue "Make order_total() include shipping in both the store and the cart." \
  --out proposal.patch
git -C /path/to/project apply --check "$PWD/proposal.patch"
```

The agent reads committed UTF-8 Python files from `HEAD` into memory. It ignores symlinks, uncommitted work and paths with spaces. Use a trusted repository and review every change. A clean apply check only verifies that the patch fits. Use `--issue -` to read a description from stdin. Omit both `--fast` and `--auto` to have the model choose locations on every issue. Each step gets one retry for invalid output. Only a truncated answer raises the retry budget from 2,048 to 4,096 tokens. [How we tested it](evaluation/explore/)

With `--fast` or `--auto`, the agent first checks for unambiguous Python traceback locations or qualified names in your issue. Use `--fast --direct` to force the experimental plain-text profile. It can miss related files. The command warns when only apparent comments or blank lines change. The local command allows extra recovery for formatting and truncation, so its behavior can differ from [the benchmark](evaluation/explore/TRANSFER.md).

**Process several independent issues with one model load.** Save one JSON object per line in `issues.jsonl`.

```jsonl
{"issue":"Trim whitespace on both ends in strings.clean()."}
{"issue":"Make order_total() sum the line items in both implementations."}
```

```bash
python3 -m evaluation.explore.propose /path/to/project --auto \
  --batch issues.jsonl --out proposals
```

On three small edits, one batch took 9.29 s versus 20.59 s for separate launches. All patch hashes matched. The batch uses one immutable revision. Each issue starts from that revision, with no edits from earlier proposals. The new directory contains numbered patches and a `report.jsonl` with routes, calls, revision, token counts and timing. A missing patch leaves a gap in the numbering. The command finishes the remaining issues and exits with an error if any produced no patch. [Measurements and calibration](evaluation/explore/AUTO.md)

If a patch fixes the bug but breaks another test, try removing one change at a time without calling the model. This works on proposals with two to four hunks. It writes separate candidates for review and runs no code from the target project.

```bash
python3 -m evaluation.explore.reduce proposal.patch --out candidates
```

## Try it without a GPU

Download the [offline simulator](docs/explorer.html) and open it in your browser. Under **Throughput**, compare the time to generate 1,000 tokens alone and in a group. Under **Routing**, add two requests, then click a number to free a slot. The simulator illustrates the routing rules and runs without a model.

[Illustrated guide](docs/) · [Four-page PDF](docs/guide.pdf)

## How routing works

Your editor and agents use one Chat Completions endpoint. With Glimmer and DFlash-2 on GB10, the target model can check multiple candidate tokens in a single pass. Other compatible llama.cpp models can reuse passages from the prompt.

![With four slots available, code6 takes the first request and batch takes the next three. A fifth request gets HTTP 429 if all slots are still in use.](docs/route.svg)

| Request | Preferred engine |
|---|---|
| Recognized Glimmer pair on GB10 | `code6` verifies a tree of candidates and reuses matching passages. |
| Additional Glimmer requests while code6 is busy | `batch` groups requests and uses linear DFlash-2. |
| Other model or missing pair, recognized edit | `lookup` proposes text from the prompt using native ngram-simple. |
| Other model, free text, tools or JSON | `plain` takes priority when a second engine is available. |

For generic models, the [router](docs/routing.md) looks for an English or French editing instruction outside the code and at least 32 characters of recognizable source. Set the optional JSON field `glimmer_intent` to `edit` or `generate` to clarify the task. Tools and structured output take precedence. Check `X-Glimmer-Reason` for the decision. If the preferred engine is busy, the other can take over. These fixed rules cannot guarantee the fastest route for every request. The chat gateway excludes the experimental `direct` profile because it failed calculation and JSON tests.

**Memory and concurrency.** By default the GB10 starts with four slots if available memory is at least twice the model file size plus 36 GiB. Otherwise it starts with one. Other GPUs default to one slot. By default, two or more slots start two processes, each with its own weights and cache. Use [`--single-engine`](docs/memory.md) to share one copy across slots. This keeps `batch` or `plain` and gives up the dedicated `code6` or `lookup` slot. The memory check then counts one model file plus the same reserve. On our [four-slot test](docs/memory.md), the single engine reduced the observed memory footprint by about 19 GiB. The memory estimate is approximate. Start with `--slots 1` for large models. The default context is 16,384 tokens per slot, subject to the model’s limit.

```bash
./glimmer.sh --slots 1 --ctx 65536
./glimmer.sh --slots 4 --ctx 8192 --single-engine
./glimmer.sh --slots 32 --ctx 4096
```

Choose one of these Glimmer configurations at a time. On GB10 the launcher also checks memory, GPU activity and the user service `glimmer.service` at startup. It leaves that service unchanged and does not suspend tasks after launch.

## Connect from a Mac

Install the project in `~/glimmer-runtime/spark-lab` on the Spark. From a local copy on your Mac, run `SPARK_SSH=my-spark ./spark.sh auto` with an existing SSH alias. The launcher uses a temporary systemd user service and a local tunnel. If the private file `.lab/target` exists, run `./spark.sh auto`. Auto mode uses the default model directory on the Spark and exposes the alias `glimmer`. See the [lab guide](LAB.md) for other profiles.

Run the client from the root of the project you want to edit. It produces a diff for review without applying or executing the result. The `--reuse` option helps with repeated requests on the same file. The client still sends the whole file each time.

```bash
python3 /path/to/glimmer-spark/edit.py --model auto --reuse src/module.py "Handle empty input" > proposal.diff
git apply --check proposal.diff
```

## Earlier benchmarks

![Six tasks on a GB10 at temperature zero took 352.21 s with the model alone, 95.86 s with standard DFlash and 72.88 s with the code profile.](docs/baseline.svg)

The [six-task comparison](QUALITY.md) measures three profiles one request at a time. It includes the wait for complete responses and excludes initial model loading. Compilation and integration time need separate measurements.

A [separate tuning run](TUNING.md) compared `code` with `code6`. The decode rate improved by 17.9%, while total time fell by 2.8%. The [illustrated guide](docs/) explains why and shows how to interpret throughput with 32 agents.

## Validation and license

The [validation report](VALIDATION.md) covers concurrency tests, single-request measurements and known limits. The [contributing guide](CONTRIBUTING.md) describes CPU-only tests. To check the compiled engine on the Spark as well, stop the server and run `bash test.sh`.

Original contributions use the [MIT license](LICENSE). [Dependencies and model weights](THIRD_PARTY_NOTICES.md) retain their own terms.
