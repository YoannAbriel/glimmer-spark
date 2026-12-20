# How much speed survives a change of project?

[Published measurements](../../results/transfer.json) · [Original ten issues](README.md) · [Check the numbers](study.py)

**Direct finished in 94.49 seconds on 15 issues. Fast took 342.53 seconds.** Each solved ten issues, with nine in common. Direct fixed Sphinx 7889 but missed a second file on Django 13512. On pytest 8399 it returned only comments. Review and test the results before using them.

![Agent time by project and issue outcomes](../../docs/transfer.svg)

| Agent | Original ten | New Sphinx five | Total solved | Calls | Output tokens | Agent time | Grading work |
|---|---:|---:|---:|---:|---:|---:|---:|
| code6 | 8 | 2 | 10/15 | 31 | 14,611 | 376.47 s | 156.96 s |
| fast | 8 | 2 | 10/15 | 25 | 13,548 | 342.53 s | 123.50 s |
| direct | 7 | 3 | 10/15 | 24 | 3,162 | 94.49 s | 144.37 s |

**Repeatability.** A second direct run took 94.29 s across 24 calls. All 15 patch hashes matched the first run, including the five failed patches. Independent grading again passed the same ten issues and took 181.32 s of test work.

**What changes?** Fast uses code6 with a shortcut for choosing files. Direct keeps that shortcut but uses the experimental [direct server profile](../../TUNING.md). It starts the answer in the final channel, uses a plain-text parser and uses the code profile's CUDA settings. We matched initial request bodies between fast and direct. The rendered prompts and subsequent file choices can differ. Most of the savings come from shorter answers. The timings measure complete agent work. Raw decoding speed is a separate metric.

All runs used the same GB10, Q4 target, INT4 draft, temperature zero and seed 12345. We reused the ten archived fast and code6 runs. We tested direct after inspecting the original results and the new Sphinx failures. Even excluding issue 7454, fast took 226.14 s and direct took 88.21 s. The sample is small, the runs were sequential, and these are selected issues from three Python projects. [Timing definitions](README.md#scope-and-timing) exclude startup and grading from agent time. Grading was performed on a separate host with overlapping jobs.

**What if we tried fast after every failed direct attempt?** Replaying the recorded outcomes would give 11/15 with 283.53 s of agent work and 182.52 s of grading work. That simulation assumes access to the required tests. It excludes profile switching and scheduling. The proposal command uses one profile per run.

## Five new Sphinx issues

We selected the five lowest numeric issue IDs in the Sphinx subset labeled `<15 min fix` in [SWE-bench Verified](../verified/#reproduce) before running inference. The selection used metadata and did not filter on reference changes. Each [pinned image](sphinx.json) failed the required new checks on original code and passed them with its reference patch. The agent saw only the issue text and the Python package snapshot.

| Sphinx issue | code6 | fast | direct | What happened |
|---|---:|---:|---:|---|
| 7440 | 37.86 s | 37.76 s | 6.22 s | All passed |
| 7454 | 116.61 s | 116.39 s | 6.28 s | All failed. Two 2,048-token answers ran out of space in each code6 run. |
| 7462 | 24.93 s | 24.89 s | 7.37 s | All missed both empty-tuple cases |
| 7889 | 6.37 s | 6.37 s | 5.89 s | Only direct returned a valid edit and passed |
| 7910 | 20.28 s | 20.30 s | 7.93 s | All passed |
| **Total** | **206.05 s** | **205.71 s** | **33.69 s** | **2/5, 2/5, 3/5** |

**The shortcut never fired.** It skipped six location requests in the original ten. Here code6 and fast both made eleven calls and generated 8,124 tokens. Direct made ten calls and generated 1,120 tokens. Issue 7454 alone accounts for 110.11 s of the 172.03 s difference between fast and direct.

**A separate location experiment.** After seeing the failures we tried opening unambiguous Python traceback frames and qualified symbols mentioned in the issue. Two issues had such references. In a single code6 request each, 7462 passed one of two required fixes and 7889 passed all checks. We count 7462 as a failure. The 24.41 s total for these two attempts is excluded from the table. The local proposal command also accepts a short introduction before a single known location. The benchmark keeps its original strict parser.

## Can we fix a regression without another model call?

The first code6 patch for pytest 8399 passed the new check but broke one existing test. It removed setup logic and renamed a fixture. We dropped each edit in turn and ran the same isolated checks on both variants.

| Candidate | New check | Regression checks | Additional work |
|---|---:|---:|---:|
| Original patch | 1/1 | 58/59 | Already graded |
| Keep only the rename | 1/1 | 59/59 | 8.00 s grading |
| Keep only the deletion | 0/1 | 58/59 | 8.27 s grading |
| Previous model retry with feedback | 1/1 | 59/59 | 39.81 s agent + 4.96 s grading |

Testing **both** reduced patches took 16.27 s and zero model requests. The order happened to put the passing candidate first. This result uses test feedback. Only one of the original two failures had multiple hunks. Django 10999 offered no independent second hunk.

To try it, save a patch from [the proposal command](../../#propose-a-python-fix) and choose a new output directory.

```bash
python3 -m evaluation.explore.reduce proposal.patch --out candidates
```

The command produces one patch per omitted hunk for two to four hunks, including changes across files. It adjusts line numbers and leaves the checkout untouched. A hunk is a contiguous region of a diff. Two regions may still depend on each other. Review each candidate and run your own tests in isolation.

We also tried summarizing the failures and retrying once with the original source near the rejected edits. Both code6 requests exhausted the 1,536-token limit (80.17 s combined). Direct took 9.81 s and produced two patches. Neither passed. These diagnostics use test output and are separate from initial attempts.

## Reproduce

Run `python3 -m evaluation.explore.study` from the project root to check the published summaries on CPU. Rebuilding results from scratch also requires the [original ten runs and grader setup](README.md#reproduce-the-runs). Keep the original code6 predictions and feedback on both hosts. Use a clean lab directory for new outputs.

On the isolated grading host prepare five more images and verify the controls.

```bash
python -m evaluation.explore.prepare --sphinx --pull
python -m evaluation.explore.score controls --sphinx
```

Copy only the new `.lab/explore/sphinx*.json.gz` snapshots to the Spark. Run one command at a time on an idle lab server. Allow the server to shut down between runs.

```bash
python3 -m evaluation.explore.run compact
sleep 7
python3 -m evaluation.explore.run fast --sphinx
sleep 7
python3 -m evaluation.explore.run code6 --sphinx
sleep 7
python3 -m evaluation.explore.run compact-direct
sleep 7
python3 -m evaluation.explore.run direct --sphinx
sleep 7
python3 -m evaluation.explore.run guided --sphinx
sleep 7
python3 -m evaluation.explore.run direct
sleep 7
python3 -m evaluation.explore.run direct-repeat --sphinx
sleep 7
python3 -m evaluation.explore.run direct-repeat
```

Return only the new prediction JSON files to the grading host. Review generated patches before grading and keep untrusted code isolated. The reduction experiment requires the same initial code6 failures and diffs as the published ten-issue run.

```bash
for mode in fast code6 direct direct-repeat guided; do
  python -m evaluation.explore.score "$mode" --sphinx
done
for mode in compact compact-direct direct direct-repeat; do
  python -m evaluation.explore.score "$mode"
done
python -m evaluation.explore.study --test-reductions
python -m evaluation.explore.study --collect
```

Collection replays the agent from local responses, checks the original requests and graded patch hashes, and writes `.lab/explore/transfer.json`. The public records exclude source, patches, prompts and test logs.
