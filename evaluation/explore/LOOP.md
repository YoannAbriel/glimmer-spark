# Try a quick fix, test it, retry once

[Run through chat](#try-it-on-a-spark) · [12 issue results](../../results/loop.json) · [Earlier comparison](HOLDOUT.md)

One issue, one engine, one small Python check. The agent proposes a patch, runs the check in a disposable offline container and returns the first patch that passes. A second failure returns HTTP 422 without a patch.

```mermaid
flowchart LR
  A[Quick edit] --> B{Usable diff?}
  B -->|Yes| C{Probe passes?}
  C -->|Yes| D[Return diff for review]
  B -->|No| E[Reason from original source]
  C -->|No| E
  E --> F{New diff passes probe?}
  F -->|Yes| D
  F -->|No| G[No patch]
```

## Try it on a Spark

Use the [lab installation](../../QUICKSTART.md) and a trusted local Git repository. Start with a single bug that you can reproduce using a short Python script. For example, suppose the committed `maths.py` subtracts in `add`. Put the following in a separate `check_add.py` outside the target project.

```python
from maths import add

assert add(2, 3) == 5
assert add(-1, 4) == 3
```

Use a trusted image with Bash, tar, Git, Python and the required dependencies already installed. Select a local, native-architecture image by immutable repository digest. The following example assumes a local Python Bookworm image.

```bash
export GLIMMER_REPAIR_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
image=$(docker image inspect python:3.12-bookworm --format '{{index .RepoDigests 0}}')
.lab/swenv/bin/python -m evaluation.explore.chat /path/to/project \
  --profile checked --image "$image" --probe ./check_add.py &
```

Wait for startup. Send the [chat example](CHAT.md) using the same token and model `glimmer-repair`. No second request is required. In a successful response, `repair.checks` lists the outcomes in order. For example, `["fail", "pass"]` means the first patch failed the assertion and the second passed. `empty` means no usable diff was available to test. `repair.attempts` lists the modes, `repair.calls` includes individual model requests and `repair.seconds` includes local tests. `tested` refers only to your probe. Review the patch and run the project suite before merging. Stop with `fg`, Ctrl+C and `unset GLIMMER_REPAIR_TOKEN`.

- The operator supplies the check once at startup. It must fail an assertion against HEAD before the service starts. Use a precise assertion. An unrelated failure can make an irrelevant patch look good. Restart for a different check or commit.
- The initial attempt uses direct text generation on code6, with at most one location call and one edit call. A rejected patch starts one independent reasoning attempt against the original source and issue. The model receives neither the probe nor the rejected patch, test log or solution. It can retry a malformed answer once per phase. The two attempts share a single engine.
- Optional `--reselect` changes only the retry after a missing or comment-only edit. It forces a fresh search selection and limits each of two reasoning calls to 1,024 tokens. An actual assertion failure still gets the full reasoning budget.
- The adapter copies the same committed Python files it reads into a new container for each check. Tests relying on data files, uncommitted changes, a Git working tree or external services may need a different harness. Use a plain assertion script. Imports and other exceptions, early process exits, setup failures and a 90-second timeout stop the request with an infrastructure error. The adapter does not run a test command supplied by the model or HTTP caller.
- Keep the [adapter and lab ports private](CHAT.md#limits-and-trust). Each Docker run disables networking, uses no host mounts, drops Linux capabilities and limits CPU, memory and processes. Generated Python still executes inside the container. Use a trusted image and an isolated evaluation machine. A probe is a correctness check, not a security boundary.

## What happened on the 12 tickets?

**Nine of twelve issues passed the separate SWE-bench evaluation.** Seven succeeded on the quick attempt. Both edits that failed a reproduction assertion were fixed by reasoning. Three issues had no usable first edit. None of their retries passed. The strict score was 8/11 after dropping Django 11099 from both numerator and denominator.

| Outcome | Issues | What happened |
|---|---:|---|
| Passed immediately | 7 | Three Django tickets, pytest 5631, SymPy 15809 and Sphinx 8721 and 9230 |
| Failed the check, then passed | 2 | SymPy 15345 and Sphinx 8621 |
| No usable edit, then failed the check | 1 | pytest 10081 started with a comment-only change |
| No usable edit on either attempt | 2 | pytest 5787 and SymPy 15875 |

The 12-issue batch took **378.85 s**, with 336.11 s in the agent and 31.06 s in local checks. Startup, replay, communication and shutdown account for the remaining 11.68 s. Subsequent grading took **88.99 s**. All nine returned patches passed. All four other available patches failed. The other four attempts produced no diff. The full 17 attempts used 30 model requests.

The earlier [direct-only run](HOLDOUT.md) solved seven, and the dedicated reasoning run solved eight. This loop preserved the seven quick wins and recovered the two issues only reasoning had fixed. The count matches the earlier simulation. The reproduction scripts were built after seeing the prior results, so this is evidence that the workflow works on these examples. It does not establish the expected gain on new repositories.

### Spending less on failed edits

The three issues with no usable first edit consumed 184.75 s in the main run, including 158.70 s of reasoning calls. We tried `--reselect` on those three after seeing the failures, rerunning both attempts from scratch. The [separate batch](../../results/reselect.json) took 111.12 s including startup and shutdown. None passed. Almost all the time saving came from pytest 5787, which fell from 104.54 s to 31.22 s. Pytest 10081 took 24.51 s and SymPy 15875 took 54.55 s. This was a selected subset with different startup overhead. We did not substitute these times into the full run.

### One HTTP request on the Spark

On SymPy 15345 we started the checked adapter with the original Python snapshot in Git, a native ARM64 image and the same reproduction script. A single streaming request took 30.60 s from send to response. The first edit failed, the reasoning edit passed and the returned patch matched the separately graded successful diff byte for byte. On a four-file arithmetic fixture the first edit passed in 1.49 s. Both diffs passed `git apply --check` and both working trees remained clean. These selected smoke tests exclude server startup and the initial assertion check.

## How we measured it

We reused the [same 12 issues](HOLDOUT.md), including the partially passing Django 11099 baseline. We already knew the earlier results. The [small reproduction scripts](checks/) were written for these tickets from issue descriptions and source behavior. All 12 raised an assertion on the original snapshot and all 12 passed on the reference patch. This is an engineering experiment on familiar tasks. The probes are supplied by a developer. We did not measure the time to write them.

During generation the controller sends only a pinned task ID and mode to the Spark. A single code6 engine uses the same Glimmer target, draft, temperature zero and seed as the earlier comparison. The Docker host checks the response against its own snapshot and replays each model request before trying the edit on a fresh copy of the base revision in the pinned image. A pass stops the loop. The benchmark images contain the full project. The chat adapter instead copies a Python-only Git snapshot into the operator's image.

The batch clock starts before SSH launch and ends after the last probe and server teardown. It covers generation, rejected edits, replay, transfers, and synchronous checks. It excludes preparing images, snapshots, controls, and the later evaluation. The earlier comparison overlapped two official graders with generation, so the wall times measure different workflows. We ran the official SWE-bench checks separately on all available diffs after the loop stopped, including rejected diffs. Their results never determine which patch is returned.

## Reproduce

Check the published records on CPU with `python3 -m evaluation.explore.loop_report report` and `python3 -m evaluation.explore.loop_report report --reselect`. The validator checks the decision sequence, selected patch hashes, probe hashes, cost bounds and official test counts. It cannot independently prove the model or test outputs without rerunning the experiment.

For a new run, follow the [holdout setup](HOLDOUT.md#reproduction) through snapshot transfer, use a clean `.lab/loop` directory on the grading host and run the following commands there.

```bash
python -m evaluation.explore.loop_report controls
python -m evaluation.explore.loop_bench --host spark --repo glimmer-spark
python -m evaluation.explore.loop_report grade
python -m evaluation.explore.loop_bench --host spark --repo glimmer-spark --reselect
python -m evaluation.explore.loop_report grade --reselect
```

The worker needs the corresponding unlabelled snapshots and the lab setup. Keep raw trajectories private. Local summaries are written to `.lab/loop/loop.json` and `.lab/loop/reselect.json`.
