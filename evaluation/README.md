# Does faster decoding get code through tests sooner?

[Prompt responses](../results/task24.jsonl) · [Scores](../results/task24-scores.jsonl) · [Agent attempts and diffs](../results/maintenance.jsonl) · [Memory test](../docs/memory.md)

On December 20, 2026, we compared **standard DFlash** (`reference`) and **Glimmer Spark** (`code6`) on the same NVIDIA DGX Spark GB10. The first comparison measures how quickly a model completes 24 prompts. The second measures a small coding agent from issue to passing tests or exhaustion of its retry budget.

![Time and checks for the prompt and maintenance runs](../docs/evaluation.svg)

The [ten-issue agent experiment](explore/) tests whether the model can find the files and fix real Django and pytest issues. The [earlier six-issue pilot](verified/) supplied the target file and repeated each profile twice.

## 24 prompts

| Group | Tasks | Standard DFlash | code6 | Passed, each |
|---|---:|---:|---:|---:|
| Original suite | 6 | 94.28 s | 70.26 s | 5/5 + one review |
| Python functions | 6 | 46.21 s | 31.59 s | 6/6 |
| SQLite queries | 6 | 39.14 s | 24.38 s | 4/6 |
| JSON transformations | 6 | 21.40 s | 15.15 s | 6/6 |
| **Total** | **24** | **201.03 s** | **141.39 s** | **21/23 + one review** |

The total wait fell by **29.7%** on this pass. Median times were 5.95 s and 4.60 s per prompt. All 48 responses ended naturally. Eleven pairs matched character for character. The two profiles generated 9,873 and 10,248 tokens, including reasoning. Only visible text is archived.

- Both profiles added an unintended `state = 'done'` restriction to the latest-job and second-largest-cost queries. The [fixtures](scoring.py) include failed jobs that should change the answer. A higher generation rate did nothing to fix these errors.
- Both French reviews describe the duplicate-build race, a lock per key and retry after exceptions. Neither has an automated correctness score. Prompt time includes the review.
- Each graded task has one vote, whether it has three examples or hundreds of checks. Python solutions run against fixed inputs, SQL runs on empty and populated tables, and JSON is checked structurally. These cases cannot establish correctness on all inputs.

The [original six prompts](../quality.py) are unchanged. The [18 additional prompts](suite.py) cover intervals, merge patches, dependency ordering, concurrency, version sorting, CSV, SQL aggregation, pagination, timestamps and other transformations. The [earlier three-way benchmark](../QUALITY.md) used a different optimized profile and remains separate.

## Six repository changes

| Ticket | Standard DFlash | code6 |
|---|---:|---:|
| Trim whitespace around the GPU selector | 12.33 s | 10.31 s |
| Add unary minus to the expression evaluator | 7.79 s | 5.76 s |
| Reject duplicate keys in nested JSON | 7.54 s | 5.73 s |
| Handle blank lines and missing histograms in reports | **Failed** after 18.84 s | 12.20 s, retry |
| Compare CRLF and LF without changing line indices | 54.45 s, retry | 12.34 s |
| Ignore whitespace-only GPU inventory rows | 13.69 s | 8.90 s |
| **Total elapsed time, including failures** | **114.65 s** | **55.24 s** |
| Median per ticket | 13.01 s | 9.61 s |
| Passed on the first attempt | 4/6 | 5/6 |
| Passed within two attempts | 5/6 | 6/6 |

**One retry explains most of the gap.** Standard DFlash reached the 2,048-token limit on its first line-ending patch. That ticket accounts for 42.11 s of the 59.41 s difference. Excluding it leaves 60.20 s against 42.90 s. On the reporting ticket the reference agent skipped blank lines but still assumed every record had a histogram. The code6 agent handled both cases after the test failure.

The two runs used 14 and 13 model calls, generating 5,457 and 3,457 tokens respectively. The agent comparison measures the entire workflow including different solutions, failed attempts and test feedback. It does not isolate kernel performance.

The [agent](agent.py) works on [a frozen version of this repository](https://github.com/YoannAbriel/glimmer-spark/tree/eb93ab7db21ca8c80bc8609a848bacb11861d027). These are six project-specific maintenance requests we wrote for existing files. They exercise independent changes to single files. The agent has no shell or arbitrary filesystem access.

1. Start with the same unmodified snapshot for each issue. Verify the original regression suite succeeds and each new acceptance test fails on the original.
2. Show the agent the issue and five candidate filenames. It selects one file to read, then supplies one exact search-and-replace block. A unique full-line match is required.
3. Test the edited copy inside an offline container. Run the regression suite first, then the relevant [acceptance test](jobs.py). A failure returns feedback and allows one more attempt from the original source. The agent keeps its file selection once it has opened a file.
4. Stop at the first passing patch or after two attempts. The clock includes model calls, parser errors, patch application, sandbox startup and testing. It excludes preflight, model loading and warm-up. Failed tickets still count toward total time. The harness never applies a patch to the working tree.

**Regression coverage.** The timed sandbox discovered 24 unit tests. It ran 23 and skipped the historical archive check because only source files were present. The recorded `regression_tests` and `baseline_tests` fields count discovered tests. We replayed the twelve final patches separately with the pinned `results/quality.jsonl` and `results/scores.jsonl` included. All 24 regression tests ran without skips and all twelve ticket verdicts were unchanged. That replay is outside the timed results.

## Limits

The 24 prompts and six in-house tickets each had one warmed run per profile, with no confidence intervals. The prompt run used standard DFlash first. The agent run used code6 first. Some CPU-only scoring overlapped the start of the agent run. Other services stayed enabled and available memory varied. These timings describe this machine during these runs. They do not establish a general speedup, model equivalence, throughput with concurrent agents or success on large multi-file changes. The agent can converge on a different solution or spend time retrying. Run the tests on your own workload before choosing a profile.

## Reproduce on a Spark

Use the [installation guide](../README.md) and a full Git clone containing the pinned commit. The lab needs the Glimmer Q4 target, DFlash-2 INT4 draft, and a separate unmodified llama.cpp reference server at `../build/bin/llama-server` or `GLIMMER_BASE`. The two profiles use one slot, a 65,536-token context, temperature zero, seed 12345, low reasoning effort, a limit of 2,048 generated tokens per call and no prompt cache reuse. Each profile gets a 24-token warm-up. Run one GPU job at a time. Use new tags for repeat runs.

```bash
python3 -m evaluation.suite trial reference
python3 -m evaluation.suite trial code6
mkdir -p .lab/review
cat .lab/trial-reference.jsonl .lab/trial-code6.jsonl > .lab/review/task24.jsonl
```

Inspect the responses before grading them. The next commands run generated Python, SQLite queries and agent edits **inside disposable containers**. Use an isolated evaluation machine and set `IMAGE` to a trusted **local** Docker image with Python 3.11+ and SQLite support. We used `nvcr.io/nvidia/pytorch:26.09-py3` with Python 3.12.3 and SQLite 3.45.1. The harness records the local image ID on agent runs. It rejects declared volumes and uses an unprivileged user, no network, no bind mounts, a read-only root, a small temporary work directory, CPU and memory limits and the runc runtime. Treat generated code as untrusted even if it passes. Inspect generated diffs before reusing anything.

```bash
python3 -m evaluation.scoring .lab/review/task24.jsonl --image "$IMAGE" > .lab/review/task24-scores.jsonl
python3 -m evaluation.agent --check --image "$IMAGE"
python3 -m evaluation.agent --tag tickets --profile code6 --image "$IMAGE"
python3 -m evaluation.agent --tag tickets --profile reference --image "$IMAGE"
cat .lab/tickets-code6.jsonl .lab/tickets-reference.jsonl > .lab/review/maintenance.jsonl
python3 -m evaluation.report --results .lab/review
```

Run `python3 -m evaluation.report` to summarize the committed data offline without Docker, weights or a GPU. It checks prompt hashes, joins scores to visible responses by digest and requires both profiles to cover every task.
