# Six real issues, one edit each

[Recorded metrics](../../results/verified.json) · [Issue and file list](pilot.py) · [Docker image digests](images.json) · [Other evaluations](../)

**Both profiles fixed the same five issues in both passes.** The six requests took 83.13 seconds on average with standard DFlash and 65.99 seconds with code6. That is **20.6% less waiting** on this sample, including the failed edit.

![Average request times for six Django and pytest issues. Django memoryview accounts for 12.40 seconds of the 17.15 seconds saved.](../../docs/verified.svg)

| Execution order | Profile | Time for six requests | Tokens generated | Resolved |
|---|---|---:|---:|---:|
| 1 | Standard DFlash | 82.49 s | 2,000 | 5/6 |
| 2 | code6 | 65.92 s | 1,782 | 5/6 |
| 3 | code6 | 66.05 s | 1,782 | 5/6 |
| 4 | Standard DFlash | 83.78 s | 2,000 | 5/6 |

**One issue accounts for 72% of the gain.** On Django 11133, code6 generated 219 tokens against 681 for standard DFlash. Removing this one issue leaves 62.90 s versus 58.15 s, a **7.6%** reduction. On pytest 6202, code6 decoded faster but generated 637 tokens instead of 459 and took half a second longer. Reading the six prompts cost about 33 seconds with either profile.

Each profile repeated all six visible responses exactly. Across profiles, three responses were byte-identical. On Django 10999 both changed a regular expression but left five negative-duration examples failing. Every pass preserved all 386 listed regression checks across the six issues. Checks can overlap between versions of the same project.

## What the model sees

We hand-picked three Django and three pytest issues from the **under 15 minutes** category of [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/tree/c104f840cc67f8b6eec6f759ebc8b2693d585d4a). We fixed the list and chose one source file per ticket before generation. Some issue descriptions give detailed hints, including a suggested change in pytest 6202. This small pilot measures editing with a known file. It cannot estimate a leaderboard score, autonomous issue resolution or performance on larger refactors.

Each request includes the original issue, the complete file at the base commit and the same [editing instructions](../agent.py). The model has one attempt at a unique, exact block replacement. It gets no test feedback, benchmark hint field, test diff, expected test names or reference solution. An invalid edit counts as a failure. Repeats check stability on six issues. There are 24 calls and six independent tickets.

The same Glimmer Q4 target and DFlash-2 INT4 draft ran on one DGX Spark GB10. We restarted the server and warmed it with a separate 24-token request before each pass. Standard DFlash ran first and last, with two code6 passes in between. The GPU activity guard stopped the first transition before any code6 request. We waited for the GPU to idle and resumed from the completed first pass. The runner now waits five seconds between engines and validates saved passes before skipping them.

Both profiles used one slot, 65,536 tokens of context, temperature 0, seed 12345, low reasoning effort and a 2,048-token response cap. Prompt lengths ranged from 1,598 to 12,449 tokens. The runner checks the SHA-256 of each request and requires zero reused prompt tokens. Times include prompt evaluation and generation through the local HTTP endpoint. They exclude server startup, warm-up, file selection, Docker and tests. The token count includes reasoning. Response hashes cover visible text.

## How we checked the patches

Each patch runs in a new [SWE-bench instance image](images.json) on a separate machine with Docker Desktop and x86-64 emulation. Our [wrapper](grade.py) applies the diff offline, executes the evaluation script from `swebench==4.1.0` and uses its [grading logic](https://github.com/SWE-bench/SWE-bench/blob/v4.1.0/swebench/harness/grading.py). The containers have no network or host mounts. They have a writable disposable filesystem, no added privileges, no Linux capabilities and limits on CPU, memory, processes and runtime. Treat generated edits as untrusted. Use an isolated evaluation host.

A fix must satisfy all required `FAIL_TO_PASS` checks while preserving the `PASS_TO_PASS` checks. We ran both controls for each ticket. Original code must reproduce a named failure and preserve all regression checks. The reference patch must resolve the issue. Grading or container errors stop the report. Two details matter for reproduction.

- On Django 10999, failing subtests can join two test names on a single output line. The parser misses those two names on the failing run. The control also checks the raw failure lines for the named negative-duration test. The official resolution verdict is unchanged.
- In the pytest images, the offline editable reinstall cannot download build dependencies. We verified that the preinstalled pytest imports from `/testbed/src/_pytest` in all three images. The controls exercise the changed source.

## Reproduce

From the repository root, inspect the published records with `python3 -m evaluation.verified.report`. An asterisk marks a failed edit. The report includes hashes, timings, test counts and controls. Raw prompts, source files, model responses and logs stay under the ignored `.lab/swe/` directory.

For a fresh experiment use a clean lab directory. The grading host needs Docker with Linux amd64 support, Python 3.12 and space for six images. Download the fixed dataset and images before running any generated edits.

```bash
mkdir -p .lab/swe
python3.12 -m venv .lab/swe/env
source .lab/swe/env/bin/activate
python -m pip install swebench==4.1.0 pyarrow==26.0.1
curl -fL https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/resolve/c104f840cc67f8b6eec6f759ebc8b2693d585d4a/data/test-00000-of-00001.parquet -o .lab/swe/verified.parquet
python -m evaluation.verified.prepare --pull
python -m evaluation.verified.grade
```

On the [configured Spark](../#reproduce-on-a-spark), put the grading host's `.lab/swe/inputs.json` at the same relative path. This file contains only the selected issues, sources and identifiers. Set `GLIMMER_BASE` if your unmodified reference server is outside the default path.

```bash
python3 -m evaluation.verified.pilot
```

Copy the four `.lab/swe/run-*.jsonl` files back to the grading host. Inspect the responses, then run these commands in the activated environment.

```bash
for pass in 1 2 3 4; do
  python -m evaluation.verified.score "$pass" || exit 1
done
python -m evaluation.verified.report --collect
```

The new local report is `.lab/swe/verified.json`. The published report stays unchanged.
