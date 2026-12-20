# Throughput on the GB10

These measurements were taken on December 20, 2026, with one text stream on the test machine. No other model served benchmark requests. Unless explicitly marked as a Mac test, requests used the Spark's loopback interface and excluded network time between the Mac and the Spark.

The setup used an AtomicChat Uncensored Q4_K_M target model, a Meta INT4 draft model, an f16 KV cache, a 65,536-token context window, a batch size of 1,536, Flash Attention, and `low` reasoning effort.

## The code profile and block verification

On December 20, we compared two profiles using the same rebuilt engine, model weights, and cache settings. The `spark` profile retained the launcher's previous configuration. The `code` profile enabled block proposals from the context and a CUDA kernel variant. We ran each task once per profile. Elapsed times include prompt processing and exclude startup and warm-up. Throughput figures count reasoning tokens.

### Editing a supplied file

| File | Spark, tok/s | Code, tok/s | Spark elapsed | Code elapsed |
|---|---:|---:|---:|---:|
| validate.py | 198.9 | 319.5 | 5.31 s | 3.71 s |
| budget.hpp | 150.9 | 202.1 | 4.65 s | 3.70 s |
| report.py | 171.8 | 189.5 | 4.17 s | 4.06 s |
| Total | | | 14.13 s | 11.47 s |

Each task required a complete file rewrite with two or three specified literal substitutions. After removing code fences and surrounding whitespace, all six outputs matched their expected contents exactly. Both profiles also produced the same visible-text hash for each file.

Total elapsed time fell by 18.8%. Internal token counts can vary. On report.py, the `code` profile generated 595 tokens compared with 560 for `spark`, reducing the time saved. We held this third file out of the width selection process.

The target model can verify long, unchanged passages in a single batch. The previous profile already used repeated passages in its draft tree. The new profile can skip the draft model entirely during those steps. These measurements cover neither designing a fix nor compiling it. When the substitutions are known in advance, a deterministic replacement is usually sufficient.

### End-to-end test from a Mac

We used `edit.py` with the same English instruction for each profile. The task was to add unary minus to the interpreter in validate.py while preserving logical negation. We ran one request per profile with the server already loaded, starting with `code`. Timing began when the client sent the request and ended when the diff was ready, including network time.

The `code` profile took 4.14 s at 318.4 tok/s. The `spark` profile took 5.99 s at 194.9 tok/s. Both produced the same two-line diff, which passed `git apply --check`. After review, we applied it to an isolated copy and tested five expressions. The working file remained unchanged.

```bash
python3 edit.py validate.py "In expression(), implement support for unary minus (ast.USub) on the operand by applying Python's unary minus to the result of visit, next to ast.Not. Keep the existing logical negation behavior. No other edits." > proposal.diff
git apply --check proposal.diff
```

### Generating new code

| Task | Tokens | Spark, tok/s | Code, tok/s |
|---|---:|---:|---:|
| Rust circular buffer | 384 | 46.1 | 50.8 |
| Python concurrent queue | 384 | 30.4 | 30.9 |
| Python file sorting | 384 | 42.1 | 43.2 |
| TypeScript metadata | 384 | 56.7 | 59.2 |
| Rust circular buffer | 1,024 | 59.3 | 72.4 |
| Python concurrent queue | 1,024 | 39.3 | 45.5 |

For the two longer responses, we tested `code` first. Total elapsed time fell from 44.11 to 37.44 s, a reduction of 15.1%. Neither response used copied passages. A CPU test of the small control model overlapped part of the first Rust request.

Across the four 384-token tasks, the geometric mean of the throughput ratios showed a 4.7% gain. Total elapsed time fell from 38.54 to 37.04 s. Only one step reused a passage from the context, on the TypeScript task.

The profiles generated different text, even at temperature zero in some tests. GPU operation order can affect rounding and change the continuation. These results reflect both kernel performance and differences in the generated text. They establish no improvement in output quality. The timed responses stopped at their token limits and were never compiled.

Both profiles also passed the JSON check, 84 cases for `clamp`, and 801 years for `leap`. On the engine's small test model, verifying 128-position chains produced the same argmax as evaluating each position separately across 1,862 positions. The statistical test for the 16-position tree passed over 10,000 trials. These checks do not guarantee identical responses on Glimmer.

[All 20 requests](results/work.jsonl) · [Long responses](results/longer.jsonl) · [Width tuning](results/widths.jsonl) · [CUDA variants](results/cuda.jsonl)

The tuning files cover exploratory runs across several configurations. A six-token match threshold yielded 345.6 tok/s on validate.py and 184.7 tok/s on budget.hpp. In the same experiment, a twelve-token threshold yielded 319.5 and 202.6 tok/s, respectively. The selected profile uses a twelve-token threshold and 128 positions to reduce accidental matches.

The following sections report separate runs with the first version of the implementation.

## Four coding tasks

Each response stopped at 384 tokens, including reasoning. The task rows show server-reported decoding rates in tokens per second, excluding prompt processing. The final row sums the elapsed time of all four calls, including prompt processing and excluding loading and warm-up.

| Task | Baseline | Turbo tree | Adaptive tree |
|---|---:|---:|---:|
| Rust circular buffer | 37.4 | 45.5 | 46.1 |
| Python concurrent queue | 27.1 | 33.4 | 34.3 |
| Python file sorting | 35.5 | 46.0 | 42.0 |
| TypeScript metadata | 40.5 | 49.4 | 57.7 |
| Total elapsed | 46.43 s | 37.77 s | 37.01 s |

Relative to the baseline, the geometric mean of the throughput ratios showed a 24.1% gain for the Turbo tree and a 27.4% gain for the adaptive tree. The adaptive tree reduced total elapsed time by 20.3%. Its advantage over Turbo alone was modest and varied by task.

The baseline used local llama.cpp build `af0cdb0a1e502a5610e4d44cb2047d27208f8c60` with linear DFlash-2 limited to seven proposals. Both tree variants used the same modified build with LOOPOPT enabled and SMALLOPS and DRAFTOPT disabled. The Turbo profile tested the upstream tree policy tuned for this hardware. The Spark profile used coefficients of 0.01, 0.10, and 0.10. The initial settings of 0.18, 0.10, and 0.09 had reduced throughput by 2.2% across three 224-token tasks with all three optimization groups disabled.

The baseline and Turbo engines came from different revisions. Only the comparison between the two tree variants isolates the growth policy.

## Two longer tasks

We repeated the measurement procedure with 1,024 tokens per response, reversed the profile order, and used different seeds from the first run.

| Task | Baseline | Turbo tree | Adaptive tree |
|---|---:|---:|---:|
| Rust circular buffer | 49.9 | 59.6 | 59.4 |
| Python concurrent queue | 33.9 | 41.6 | 46.5 |
| Total elapsed | 51.49 s | 42.60 s | 40.07 s |

Across the two tasks, the geometric mean of the adaptive-to-baseline throughput ratios was 1.278. Total elapsed time fell by 22.2%. The 0.2 tok/s difference between the two trees on Rust is too small to distinguish them. The Python result warrants another test on different examples.

## Checks and limitations

- On a synthetic model, the engine passed statistical tests with 100,000 draws at eight positions. The initial adaptive settings passed with 30,000 draws at 16 positions. These checks alone cannot establish equivalence on the full model.
- Both final profiles passed 84 Python clamping cases and 801 leap-year cases. These results cover two generated functions, each tested with multiple inputs. Both profiles also passed the JSON array check. The Mac tunnel served a correct clamping function before we stopped the launcher. The two profiles produced identical hashes for all three tasks when generation ended naturally.
- The timed tasks produced truncated outputs. Text can diverge even at temperature zero as kernels and operation order change. Each cell represents one run after warm-up. The tests cover neither general output quality nor full-project compilation time.
- Enabling the full upstream CUDA configuration caused HTTP 500 errors with the Uncensored model. An isolated SMALLOPS test also produced an error. DRAFTOPT alone sharply reduced throughput. The launcher excludes these modes.
- Compact weight conversion affected 36 tensors in the draft model, none in the Uncensored target, and 417 in the official target. We removed the official control file after verifying its checksum. The selected profile leaves packing disabled.

## Raw measurements

```bash
python3 report.py results/paired.jsonl results/sustained.jsonl
```

The JSONL files store measurements, counters, and response hashes for synthetic requests. See `bench.py` for the prompts and seeds. The mean cycle times in `report.py` are approximate because the counter includes partial final cycles.

```bash
python3 bench.py --tag paired --suite confirm --kernels loop --cost 0.01,0.1,0.10 reference turbo spark
python3 bench.py --tag endqa --suite qa --kernels loop --cost 0.01,0.1,0.10 spark turbo
python3 bench.py --tag sustained --suite long --kernels loop --cost 0.01,0.1,0.10 spark turbo reference
```

These are the three benchmark commands used on the Spark. To repeat the runs, choose fresh output tags and use detached units as described in `LAB.md`.
