# Can a local agent find the bug and fix it?

[Per-issue measurements](../../results/explore.jsonl) · [Search and editing code](agent.py) · [Try your own repository](../../#propose-a-python-fix) · [Earlier known-file experiment](../verified/)

**[Automatic routing on one server](AUTO.md)** adds 15 more evaluable tickets, including six from SymPy. It also covers the CPU preview, paired calibration and recovery from a wrong file choice.

**[Follow-up on 15 issues](TRANSFER.md)** adds a third project, two direct runs and a test-assisted repair that required zero extra model calls. The original ten runs below are unchanged.

**The same eight issues passed in all three runs.** The shortcut saved 33.60 seconds over code6 alone (19.7%) and 94.07 seconds over standard DFlash (40.7%). These figures measure agent work before tests on this sample.

![Time spent finding locations and producing edits](../../docs/agent.svg)

| Configuration | Model calls | Agent time | Grading work | Issues fixed |
|---|---:|---:|---:|---:|
| Standard DFlash | 20 | 230.89 s | 124.2 s | 8/10 |
| code6 | 20 | 170.42 s | 136.9 s | 8/10 |
| code6 with shortcut | 14 | 136.82 s | 107.5 s | 8/10 |

The shortcut removed six file-selection calls. Time spent asking the model where to look dropped from 63.73 s to 23.44 s. The rest of the agent work took 6.68 s longer. Nine of ten patches matched the ordinary code6 run byte for byte. Each run fixed five of six earlier tickets and three of the four new ones.

| New issue | Initial result | What changed |
|---|---|---|
| Django 15103 | Passed | Made the JSON script element ID optional in the filter and helper. |
| Django 12741 | Passed | Updated the SQL flush operation and its caller together. |
| Django 13512 | Passed | Adjusted Unicode JSON handling in form and model fields. |
| pytest 8399 | Failed | The unittest fixture change satisfied the new check but broke an existing setup test. |

**What the retries cost.** Replaying the two failed issues with test feedback took another 138.34 s of agent time. The agent fixed pytest 8399 by editing two files and passed all 59 required regression checks. Django 10999 still failed. On that issue, a change suggested by the reporter left negative durations wrong. Both revised edit requests reached the 2,048-token limit and the agent could not assemble a complete patch.

**Longer retry on Django 10999.** We ran a separate diagnostic trial with the same test feedback, a shorter-block instruction on truncation and a 4,096-token ceiling for the final call. This produced a complete diff in 87.39 s across three requests. Its last call used only 1,713 tokens. The patch still failed the negative-duration test and preserved only 8 of 10 regression checks. The larger budget alone cannot explain the change. The initial result stays at 8/10 and the test-assisted result stays at 9/10.

## What changed

The [previous pilot](../verified/) gave the model the file to edit. Here the input is the original issue plus a read-only snapshot of the project's Python package at the base commit. The agent has to locate the code, decide which files to change and produce a patch. It cannot run shell commands, edit the checkout, look up the upstream fix or see grader output during the initial attempt.

1. Search scans the package for words from the issue. It ranks rare identifiers, definitions, words in the title, literal snippets and path matches. Repeated hits are limited. The first request shows up to 55 matching lines.
2. The model selects up to six locations. We open 72 lines on either side and merge overlaps. A single file of up to 950 lines and under 48,000 characters is shown in full. There are 55 to 812 Python files per snapshot.
3. The model returns one or more exact replacements, each with a file path. Every block must match a unique range of whole lines in an opened file. One invalid block rejects the entire patch. Each phase allows one format retry. The grader reconstructs the trajectory from recorded model responses and checks the request and patch hashes.
4. The [offline grader](../verified/grade.py) runs each valid patch in a fresh pinned container. All required fixes and regression checks must pass. A named failure on original code and a passing reference patch are required for each issue. The original six reuse the same controls as the earlier pilot. The four new cases have independent control runs. The [environment notes](../verified/#how-we-checked-the-patches) still apply.

**Shortcut experiment.** After looking at the search rankings, we added `fast`. If the top two hits point to one small file, or both show definitions of the same function in separate files, we open them directly. Otherwise we ask the model as usual. This changes the context it sees. The standalone command can also prioritize explicit, unambiguous module.function names. That option was added after the benchmark and evaluated separately in the follow-up. We evaluated this rule on the same ten tickets used to design it.

**Separate repair experiment.** After grading code6, we retried each failure from the original snapshot. This time the agent also got its rejected patch and up to 1,900 characters of [filtered failure output](feedback.py). That can reveal expected behavior. These attempts are excluded from the initial results.

## Scope and timing

We retained all six earlier tickets. We added four cases with short upstream diffs that touch two Python implementation files. Selection used file counts, diff lengths and issue descriptions. The agent received no upstream filenames from the solution, patch, hints field or hidden tests. Some original issues name a file or suggest a change. Different correct solutions may touch different files. The package snapshot excludes tests and migrations directories and includes only supported Python paths. This is a selected subset of [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/tree/c104f840cc67f8b6eec6f759ebc8b2693d585d4a). It cannot establish a leaderboard score or predict performance across other projects.

One pass per configuration, in order of code6, reference, code6 retries, then fast. We ran a separate adaptive retry after these passes. The same GB10, Q4 target, INT4 draft and [generation settings](../#reproduce-on-a-spark) were used throughout, including temperature zero, seed 12345 and a 2,048-token limit per call except for the adaptive experiment. The request to choose locations was identical across initial trials when that step ran. The resulting excerpts and edits may differ. The speed differences include variation in answer length.

Agent time goes from in-memory source search through patch assembly, including all model calls and any format retries. It excludes loading the snapshot, server startup, warm-up and grading. Test time includes container startup and the harness script on a separate Mac running Linux amd64 containers. Grading overlapped inference and other grading jobs. Summed test durations describe work per patch and cannot be added to agent totals to obtain elapsed batch time.

## Reproduce the runs

Run `python3 -m evaluation.explore.report` to check the published records without Docker, a GPU or model weights. Asterisks indicate failed attempts. To regenerate the experiment, start from a fresh lab directory. Use the [pinned dataset and Python environment](../verified/#reproduce) on the Docker grading host. Skip the single-file generation commands. The grading host requires Linux amd64 container support and disk space for ten images.

```bash
python -m evaluation.explore.prepare --pull
python -m evaluation.explore.score controls
```

Copy only `.lab/explore/*.json.gz` to the same directory on the configured Spark. Each compressed snapshot contains package sources, the original issue and identifiers. The [new images](extra.json) and [original six](../verified/images.json) are pinned by digest. Use an idle lab with the reference binary available.

```bash
python3 -m evaluation.explore.run code6
sleep 7
python3 -m evaluation.explore.run reference
```

Copy the new `.code6.json` and `.reference.json` files back to the grading host. Inspect predictions before grading. Treat generated code as untrusted. On the isolated grading machine run the following.

```bash
python -m evaluation.explore.score code6
python -m evaluation.explore.score reference
```

Copy only the resulting `.feedback` files to the Spark, retaining its original snapshots and predictions. Run the additional experiments on the Spark.

```bash
python3 -m evaluation.explore.run retry
sleep 7
python3 -m evaluation.explore.run fast
```

Copy the `.retry.json` and `.fast.json` predictions back to the grader. Run the remaining checks.

```bash
python -m evaluation.explore.score retry
python -m evaluation.explore.score fast
```

For the adaptive diagnostic experiment, keep the Spark's retry responses and run `python3 -m evaluation.explore.run extended`. Only retries that ran out of tokens without a valid patch qualify. Copy any `.extended.json` files back. On the grader run the following.

```bash
python -m evaluation.explore.score extended
python -m evaluation.explore.report --collect
```

The new records go to `.lab/explore/explore.jsonl`. The published report contains identifiers, paths, hashes, timings and scores. Raw prompts, diffs, diagnostics and logs stay local.
