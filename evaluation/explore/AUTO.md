# When should the agent spend more time on a fix?

[Later test on 12 fresh issues including grading](HOLDOUT.md) · [Chat adapter](CHAT.md) · [Try the CLI](../../#propose-a-python-fix) · [15 earlier issues](TRANSFER.md) · [Raw measurements](../../results/routing.jsonl) · [Check the numbers](route_report.py)

**The agent can switch modes without loading a second copy of the model.** It reads the issue and searches a snapshot of the Python package. A name defined in several files is a reason to spend more time checking which implementation to edit.

![Time spent proposing patches and number of passing issues](../../docs/auto.svg)

## What happens during a request

1. The agent looks for class and function definitions in the top ten search hits. It counts distinct files per name mentioned in the issue. It ignores double-underscore methods such as `__init__`. Ordinary words like "handle" need call syntax to count as a function.
2. With `--auto`, two or more files defining one such symbol select `fast`, the code6 reasoning profile with the file selection shortcut. Otherwise the agent starts in `direct`. Use `--min-files 4` to try the calibrated setting.
3. Both modes share a single code6 server and one target and draft pair. For a direct call, the agent renders the original request with `/apply-template`, checks the Glimmer generation prefix and starts a native `/completion` in the final answer channel. Reasoning uses the ordinary Chat Completions path. This is a local, text-only Python agent feature. The general chat gateway, streaming and tool behavior are unchanged.
4. If a direct response is truncated, malformed or appears to change only comments or whitespace, the remaining requests use reasoning. The agent checks the returned text after each call. It can retry once per phase, up to four calls in total. It never executes a generated command or applies a patch to your checkout.
5. The CLI can also use the path in one rejected edit as a hint. It opens only a known Python file from the same snapshot. For a large file, a unique source line must identify the region. The agent discards the entire rejected edit and requests a replacement against the newly opened source.

## New tickets

We selected the four lowest unused numeric IDs in each of Django, pytest and Sphinx labeled `<15 min fix` in [SWE-bench Verified](../verified/). We then added the six lowest IDs in the same category for SymPy. The selection did not use the upstream patch. The [18 images](routing.json) are pinned by digest. Fifteen tickets passed both controls. We excluded the same three from every comparison.

| Run | Issues solved | Calls | Agent | Grading | Sum of work |
|---|---:|---:|---:|---:|---:|
| Dedicated direct | 9/15 | 28 | 98.25 s | 142.21 s | 240.46 s |
| Dedicated fast | 10/15 | 29 | 359.21 s | 159.62 s | 518.84 s |
| Auto, two files | 10/15 | 28 | 173.85 s | 155.69 s | 329.53 s |
| Auto, four files | 10/15 | 28 | 135.60 s | 109.32 s | 244.92 s |

The same ten issues passed in the three higher-scoring runs. On pytest 7432, the issue names a hook defined in four files. Direct fixed the reported behavior and broke an existing test. Both auto settings chose reasoning and preserved all 77 required checks. On SymPy 12096, two definitions prompted unnecessary reasoning. Raising the threshold changed that task from 44.56 s to 4.92 s. This single issue accounts for most of the time difference between the auto runs.

**Timing.** One pass per setting on GB10 with the Q4 target, INT4 draft, temperature 0 and seed 12345. The agent clock covers source search through patch assembly, including rejected answers and retries. It excludes snapshot loading, model startup, warm-up and grading. The grading clock includes a fresh isolated Linux amd64 container on a separate Mac. Jobs overlapped. The last column sums work across both hosts. It cannot predict batch wall time. Missing patches count as failures with zero grading work. Grading times vary with machine load. We made no changes to the shared chat service.

**Why the scores differ from a simulation.** The standalone direct profile uses different CUDA settings and a dedicated plain-text template. Replaying its scores alongside fast cannot reproduce all routing effects. On the 15 earlier tickets, the two-file rule predicted 11/15. The actual automatic run solved 12/15 in 130.08 s. On pytest 8399, the first proposal changed only comments. The reasoning retry renamed the fixture and passed all 59 regression checks without test feedback.

## Calibration and limitations

The [calibration tool](calibrate.py) tries thresholds from 2 through 10. It maximizes the number of passing issues, then minimizes agent time. Fitting on the original 15 paired direct and fast runs selected four files. Only two issues in that set had different verdicts. The original two-file rule was fixed before the new runs. We chose to evaluate the four-file setting after looking at some new results, using only the older issues for fitting. The comparison is exploratory. Neither threshold estimates general coding ability.

**Separate recovery experiment.** We added the file reopening rule after inspecting failures on the new tickets. Running the four-file threshold again with this rule (`reopen`) solved **11/15 in 133.96 s** across 28 requests. Grading added 120.03 s of work. Django 9296 initially opened an admin helper. On retry it opened the paginator source and passed the required fix and 20 regressions. On SymPy 15017, opening the newly suggested source still yielded a malformed reply. Removing a sentence before its edit in a separate diagnostic replay produced a valid patch that failed the bug check and preserved all 14 regressions. The strict edit parser stays enabled.

**CLI differences.** The local `--auto` command includes file reopening, explicit location hints, tolerance for a single known location after a short introduction and a larger retry budget after truncation. The benchmark isolates each change. It uses a 2,048-token cap per call and the same initial prompt for all profiles.

The [grader](../verified/grade.py) checks the original code and reference patch in separate offline containers. The Sphinx 8595 script switches the entire working tree. For this case we perform that checkout before applying the patch and preserve named pytest results. The issue has one required fix and no required regression checks. On pytest 7205 the fast patch added an import that stopped pytest before discovery. We recorded a failure after verifying the exact added line and filename in the import traceback. Other missing results still stop grading.

| Excluded ticket | Why the reference control failed |
|---|---|
| Django 10097 | The harness ran 12,317 tests. Both original and reference runs had hundreds of errors, including database setup failures. |
| Sphinx 8269 | External link checks failed without network access. Only 2 of 5 regression checks passed. |
| Sphinx 8475 | External link checks failed without network access. Only 14 of 17 regression checks passed. |

The [per-test audit](../../results/exclusions.json) compares the missing or failing checks by name. On both Sphinx tickets the old automatic agent and the reference passed the targeted bug test and missed exactly the same three external checks as the original code. On Sphinx 8475, `fast` also missed the target and four additional regressions. On Django 10097 the original, reference and automatic runs all missed the same seven required fixes and five regressions. The full-suite errors make this ticket inconclusive. None of these diagnostics count as successes. Run `python -m evaluation.explore.audit` on the grading host with the original base, reference and candidate logs and trajectories to check the comparison.

## Does keeping one server warm actually help?

We ran three small, independent changes to a four-file Python fixture. The agent corrected an addition, updated two implementations of an order total and changed a string helper to trim both ends. The initial modes were direct, fast and direct. Each proposal was checked with `git apply --check` and its replacement lines were compared to the expected edits. All four runs produced identical patch hashes for each issue.

| Invocation order | One batch of three | Three separate commands |
|---|---:|---:|
| Batch first | 9.29 s | 20.59 s |
| Separate first | 9.21 s | 20.15 s |

These [CLI measurements](../../results/agent-cli.json) include loading the server, warm-up, generation and shutdown. They exclude the separate apply checks and pauses between commands. A batch processes independent requests sequentially using one immutable Git snapshot. This experiment measures repeated startup cost. It does not measure concurrent throughput.

**Two cold starts through grading.** We put each original package snapshot in its own Git repository on the Spark and started a fresh CLI process with `--auto --min-files 4`. A timer on the Mac started before the SSH command. The first column of times includes startup, generation, shutdown, checking patch applicability and retrieving the diff. The second includes running the isolated Docker grader immediately afterward. Snapshot preparation, image downloads and reference controls were already complete. These two selected successes check the whole workflow and are excluded from the main timing table.

| Issue | Patch received | Tests finished | Required checks passed |
|---|---:|---:|---:|
| pytest 7432 | 16.59 s | 21.41 s | 1 fix + 77 regressions |
| SymPy 12096 | 10.59 s | 15.50 s | 1 fix + 43 regressions |

## Reproduce

From the repository root, run `python3 -m evaluation.explore.route_report` on CPU to validate the published records. It checks the suite membership, controls, snapshots, initial request hashes, per-call routing decisions, verdicts and timings. The public records contain counts, hashes, paths and routing evidence. Raw patches, answer text, issue text and logs remain local.

For a new run, follow the [previous setup](TRANSFER.md#reproduce) including the original snapshots and controls. Use a separate isolated grading machine with space for 18 additional images. The new controls include a large Django suite that can take several minutes per container.

```bash
python -m evaluation.explore.prepare --routing --pull
python -m evaluation.explore.score controls --routing
```

Copy the compressed snapshots to the Spark under `.lab/explore/`. Run the following commands on an idle lab, allowing the server to stop between runs. Each suite uses one server at a time. Our initial 12 and additional six ran in separate sessions.

```bash
python3 -m evaluation.explore.run auto
sleep 7
python3 -m evaluation.explore.run auto --sphinx
for mode in direct fast auto auto4 reopen; do
  sleep 7
  python3 -m evaluation.explore.run "$mode" --routing
done
```

Review the new prediction files, transfer them to the grading host and run the checks below. Each invocation replays model responses against the recorded request bodies before testing the patches. Generation and grading skip the three failed controls.

```bash
python -m evaluation.explore.score auto
python -m evaluation.explore.score auto --sphinx
for mode in direct fast auto auto4 reopen; do
  python -m evaluation.explore.score "$mode" --routing
done
python -m evaluation.explore.route_report --collect
python -m evaluation.explore.calibrate .lab/explore/train.jsonl \
  --validation .lab/explore/validation.jsonl
```

To calibrate on your own reviewed pairs, use one JSON object per line. Each entry needs a unique `task`, the highest count of files defining one shared symbol (zero when none qualify), and the two measured outcomes. Each outcome contains a test verdict and agent seconds. Use matching snapshots and test suites. Keep training and validation tasks disjoint.

```json
{"task":"example-1","files":3,"direct":[false,4.2],"fast":[true,11.6]}
```

The tool prints a candidate setting. It never modifies the server or installs a policy automatically.
