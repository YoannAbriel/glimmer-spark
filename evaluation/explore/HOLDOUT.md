# What happens on fresh tickets when we include tests?

[Results and clocks](../../results/holdout.json) · [Pinned images](holdout.json) · [Earlier experiment](AUTO.md) · [Chat adapter](CHAT.md)

**Direct was fastest. Reasoning solved one more issue overall.** The two modes disagreed on three tickets. The automatic four-file rule (`reopen`) fixed exactly the same seven as direct and took more than twice as long. We would start with direct for a small fix and spend more time on reasoning when a regression test fails.

![Elapsed time from startup through the last verdict](../../docs/holdout.svg)

| Mode | Strict | All | Calls | Agent work | Docker work | Wall time |
|---|---:|---:|---:|---:|---:|---:|
| `direct` | 6/11 | 7/12 | 21 | 90.64 s | 101.25 s | **103.24 s** |
| `reopen` | 6/11 | 7/12 | 22 | 208.56 s | 89.77 s | **221.33 s** |
| `fast` | 7/11 | 8/12 | 23 | 412.67 s | 91.02 s | **419.07 s** |
| `cap512` | 6/11 | 7/12 | 23 | 128.43 s | 114.78 s | **143.11 s** |

The 512-token cap cut auto wall time by 35% with the same seven fixes on this sample. It still took 40 seconds longer than direct. On Sphinx 8621, truncating the initial edit triggered a retry and increased agent time from 12.34 s to 22.57 s. We kept the higher limit as the default.

## What the numbers mean

First we froze the [existing agent](https://github.com/YoannAbriel/glimmer-spark/tree/701227c/evaluation/explore), including its four-file threshold, recovery behavior and 2,048-token limit. We ran `reopen`, standalone `direct` and standalone `fast` in that order. `fast` skips a location call when search hits agree but still uses reasoning. The fourth run, `cap512`, is a **follow-up chosen after inspecting the first run**. It changes only the per-call token budget of `reopen`. It needs an independent test.

All runs used the same 12 package snapshots in the same order, one stream on DGX Spark GB10, Q4 target, INT4 draft, temperature 0 and seed 12345. No model received a test verdict, reference patch or solution filenames. The generator saw the public issue and Python sources from the base commit. Each profile got one run with a new lab server. The dedicated direct profile differs in template and CUDA settings from the direct calls on the shared engine.

**Wall time** starts immediately before launching SSH and stops after the generator exits and both grading workers finish. It includes server startup, warm-up, loading snapshots, failed attempts, transfer of model traces, replay, Docker tests and shutdown. The input snapshots, dataset, model files, Docker images and reference controls were prepared beforehand. An SSH connection could be reused. Agent and grading durations are sums of work on separate machines. They overlap and should not be added. The two verification lanes in the chart include transfer and replay even when there is no patch to grade. The recorded events are seconds from launch to proposal ready, worker start and worker finish. The totals cover every selected ticket. A missing patch counts as an unsolved issue with zero Docker work.

## Selection and controls

We removed all 33 previous tickets including failed controls from the pinned SWE-bench Verified dataset. Within each project we put the `<15 min fix` category first, then sorted by numeric ticket ID within each group. We took the first three and interleaved projects in the order pytest, Django, SymPy and Sphinx. Ten issues are in the shortest category. Pytest 5631 and 5787 are in the 15–60 minute and 1–4 hour groups respectively. These are small numbers from four familiar repositories. The issues are new to this evaluation, with no guarantee about model training data.

Every reference patch passed. For the strict score, all targeted tests must fail initially and all regression checks must pass. Django 11099 already passed one of its three targeted tests. The raw baseline log contains named failures for the other two even though the harness did not parse them individually. The reference passed all three and all 19 regressions. We keep this ticket in the full score and clocks and omit it from the strict score in every profile. The [older exclusions](AUTO.md#calibration-and-limitations) are separate.

## Where the time went

The automatic rule selected direct generation first on 11 issues. On pytest 10081 and 5787 rejected edits led to reasoning retries. On SymPy 15875 the first call already used reasoning. Across these three failures, calls that hit the 2,048-token limit consumed **135.91 s** of 208.56 s of agent time. No patch resulted from any of the three.

On the seven successes shared by direct and auto, every diff matched byte for byte. Replaying all 12 auto runs with the reopening rule disabled also gave identical request hashes, call flags, edits and errors. This sample gives **no evidence of a benefit from reopening**. The earlier improvement on [Django 9296](AUTO.md#calibration-and-limitations) was observed after developing the rule on that failure.

Longer reasoning did help on two other issues. On SymPy 15345 both shorter runs edited the Mathematica function table. The reasoning run added printer methods and passed the target and eight regressions. On Sphinx 8621 direct passed one of two targets. Reasoning took 79.96 s and passed both plus all 31 regressions. Its final successful answer alone used 1,527 tokens. A short cap can rule out useful answers too.

The reverse happened on Sphinx 9230. Direct solved it in 8.57 s of agent time. After 73.23 s of reasoning the edit still failed the exact source check.

**What if a test could ask for a second opinion?** Using the hidden verdicts to retry only the five direct misses with the existing reasoning runs would cover 9/12, or 8/11 strict. That combines 17 attempts, 354.33 s of agent work and 117.73 s of test work. It is an optimistic simulation with no measured wall time. A user needs independent checks to know which answers to retry. The [chat adapter](CHAT.md) exposes a manual reasoning retry on a shared engine. We subsequently ran a [live automatic retry experiment](LOOP.md) with separate developer checks. Neither mode receives hidden verdicts.

| Ticket | Direct | Auto | Reasoning | Auto 512 |
|---|---|---|---|---|
| pytest 10081 | Fail | No patch | Fail | No patch |
| Django 11066 | Pass | Pass | Pass | Pass |
| SymPy 15345 | Fail | Fail | Pass | Fail |
| Sphinx 8621 | Fail | Fail | Pass | No patch |
| pytest 5631 | Pass | Pass | Pass | Pass |
| Django 11099 (partial baseline) | Pass | Pass | Pass | Pass |
| SymPy 15809 | Pass | Pass | Pass | Pass |
| Sphinx 8721 | Pass | Pass | Pass | Pass |
| pytest 5787 | No patch | No patch | No patch | No patch |
| Django 11163 | Pass | Pass | Pass | Pass |
| SymPy 15875 | No patch | No patch | No patch | No patch |
| Sphinx 9230 | Pass | Pass | No patch | Pass |

## Reproduction

To validate the archived pairings, timing bounds, route flags and scores on CPU, run the following from the project root.

```bash
python3 -m evaluation.explore.holdout
```

For a fresh comparison use separate clean lab directories on the two hosts. On the isolated grading host set up the [pinned dataset, dependencies and offline container environment](../verified/#reproduce). Configure the [Spark lab](../../QUICKSTART.md) on a trusted SSH host. Use the same repository revision on both. Substitute the host alias and checkout path below. Only unlabelled snapshots go to the Spark.

```bash
python -m evaluation.explore.prepare --holdout --pull
python -m evaluation.explore.score controls --holdout
ssh spark 'mkdir -p glimmer-spark/.lab/explore'
scp .lab/explore/*.json.gz spark:glimmer-spark/.lab/explore/
for mode in reopen direct fast cap512
do
    python -m evaluation.explore.timed spark glimmer-spark "$mode" || exit 1
    sleep 6
done
python -m evaluation.explore.holdout --collect
```

Collection verifies the local trajectories, prompt hashes and graded diffs, then writes `.lab/explore/holdout.json`. It also feeds the recorded `reopen` answers into the four-file rule with recovery disabled. A match requires identical requests, call flags, opened files, edits and errors. This is a counterfactual replay with fixed answers. It is not a second timing measurement. The public file omits source, model text and diffs. The CPU validator checks internal consistency and cannot independently reproduce a test verdict without the private artifacts or a fresh run.
