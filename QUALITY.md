# Glimmer at temperature zero

[Compare answers side by side](results/comparison.html) · [Prompts](quality.py) · [Visible responses](results/quality.jsonl) · [Checks](results/scores.jsonl)

The [current evaluation](evaluation/) adds 18 prompts and six maintenance tasks to this original experiment.

## Results on the Spark

![The code profile cuts total time by 79.3% compared with the model alone and 24% compared with standard DFlash.](docs/baseline.svg)

Based on these six exercises, I would use the `code` profile for development. All three configurations passed the same checks, and code finished each exercise faster. Readability varied by task. I preferred the baseline implementations for the cache and render queue.

| Profile | Checks passed | Time for 6 responses | Tokens generated | Aggregate decoding throughput |
|---|---:|---:|---:|---:|
| Model alone | 1,015 / 1,015 | 352.21 s | 4,290 | 12.27 tok/s |
| Standard DFlash | 1,015 / 1,015 | 95.86 s | 4,331 | 46.67 tok/s |
| Code profile | 1,015 / 1,015 | 72.88 s | 4,290 | 61.50 tok/s |

Aggregate decoding throughput is the total number of tokens divided by the total decoding time. The code profile cut end-to-end time by 24.0% compared with standard DFlash and 79.3% compared with the model alone. All three profiles produced complete responses with no truncation. The two totals of 4,290 tokens are a coincidence.

| Time per request | Model alone | Standard DFlash | Code profile |
|---|---:|---:|---:|
| Render queue | 44.28 s | 10.98 s | 7.77 s |
| Free slots | 23.78 s | 4.64 s | 3.51 s |
| LRU cache | 100.26 s | 31.55 s | 23.63 s |
| GPU scheduling | 78.21 s | 21.79 s | 18.40 s |
| JSON | 27.64 s | 5.95 s | 4.50 s |
| Code review | 78.04 s | 20.95 s | 15.07 s |

Two of the six answers matched character for character across all three profiles, namely the free slots and JSON responses. Each profile reproduced its free slots answer exactly on the repeat. We excluded the repeat from both timings and check totals.

## One function, three ways to run it

![For free_slots, the model alone took 23.78 s, standard DFlash 4.64 s and the code profile 3.51 s. All passed 501 checks.](docs/free-slots.svg)

The model wrote a Python function to find gaps in a calendar. All three profiles returned identical code on both runs. This chart shows the first run, the one included in the totals above. Most of the time saved on this task came from standard DFlash. The `code` profile saved another 1.13 seconds.

## Reviewing the answers

**Render queue.** The model alone assigns the arrival number to a variable named `serial`. The code profile reads `self._jobs[key][1]` directly. Both preserve the original arrival order on updates and break priority ties correctly. The first approach is slightly more explicit. I prefer standard DFlash here. It selects the arrival number first and writes to the dictionary just once, avoiding duplication.

**Free slots.** The model alone and the code profile produced identical text. Both sort the intervals and then scan them, handling invalid windows and single-pass iterators in the same way.

**LRU cache.** I found the model’s standalone solution easier to maintain. It uses an `OrderedDict` and a heap of expiration times. The code profile keeps a regular dictionary and an ordered dictionary in sync alongside the heap. It leaves an unused `_order` attribute and places the `heapq` import at the end of the file. It works, but the extra state makes maintenance harder. Standard DFlash takes the same approach as the model alone. All three limit heap growth by rebuilding it periodically.

**Scheduling.** The model alone and the code profile both select the right jobs even when scores tie. The standalone model’s `better` function makes the three criteria explicit. I prefer the code profile’s use of `bisect_right` to the standalone model’s handwritten binary search. Like standard DFlash, however, the code profile packs all three criteria into a single long condition. Both versions copy partial sequences, which can incur quadratic cost. That is acceptable under the 400-job limit.

**JSON statistics.** The model alone and the code profile returned exactly the same object without extra explanation. The test includes an older attempt that arrives late and duplicates that must be resolved by arrival order.

**Shared cache review.** I prefer the code profile’s explanation. The model alone and the code profile both describe duplicate builds, a per-key lock, a second check and lock release after an error. The standalone answer adds an ambiguous sentence about overwriting a failure. In the supplied code, an exception from `build` prevents assignment for that call. The other thread can still succeed. The code profile explains waiting and retrying more directly. Neither discusses growth of the lock dictionary, which was outside the requested scope. Standard DFlash also offers a valid solution, though the wording is vague about what a failure should release in the original code. All three reviews meet the 120-word limit.

## Test protocol

- We ran the tests on December 20, 2026. All profiles used the same AtomicChat Uncensored Q4_K_M target model on the GB10, an f16 KV cache, Flash Attention, a 65,536-token context, a batch size of 1,536 and a single text stream. The regular service remained independent.
- `classic` runs the reference binary without a draft model. `reference` uses the same binary with DFlash-2 INT4 and 7 linear proposals. `code` uses the modified engine, the same draft model, the adaptive tree, the modified CUDA kernel and block reuse of up to 128 positions after a 12-token match. We chose settings from earlier trials and kept them fixed throughout this series.
- We sent one request per exercise per profile in the order recorded in the results files, then repeated the free slots task at the end of each series. We tested `code` first, then `classic`, then `reference`. We restarted and warmed up the server once per profile. Requests ran over the Spark’s loopback interface. Automated checks ran on the CPU, some of them during generation.
- For each exercise we used the same JSON request body, verified by its SHA-256 hash and input token count. We set temperature to 0, seed to 12345, reasoning effort to low and the token limit to 2,048. We disabled prompt caching and allowed natural stopping. Timings and throughput include reasoning tokens. We compared and archived only the visible text. Timings include prompt processing and exclude startup and warm-up.
- The check counts represent scenarios, each involving a sequence of operations or a single check. A failure stops grading that response. Totals exclude the repeat and the French review. Six prompts are a small sample and cannot establish general equivalence. Several settings differ between profiles at once. Even at temperature zero, a small numerical difference between two nearly tied tokens can change the rest of the answer.

## How we assessed quality

We used the four generated programs exactly as returned, without removing code fences or fixing errors. After we reviewed the outputs, the grader ran them in disposable Python 3.12 containers with no network, GPU or host mounts. Each container ran as an unprivileged user with a read-only filesystem and time and memory limits. The test cases are in [cases.py](cases.py).

| Exercise | Checks |
|---|---|
| Render queue | Check text outside the two methods and their docstrings. Run 100 sequences of 100 operations, then drain the queue. |
| Free slots | Compare 500 scenarios against an independent whole-minute oracle and test an interval of 10¹² units. Cover invalid inputs, iterators, overlaps and preservation of the input. |
| Expiring LRU cache | Run 90 sequences of 150 operations, then update one key a million times while another key remains unexpired. Use a diagnostic threshold of 1 MiB of live Python allocations measured by tracemalloc during the loop. This detects data accumulation but cannot establish asymptotic complexity. |
| GPU scheduling | Compare 320 small problems against exhaustive search, then test 400 compatible jobs. Check every tie-breaking rule, including lexicographic order of the original indices. |
| JSON | Compare the decoded object against an independently calculated reference. Expect six successes, failures c and h, a median of 24.5 and a p95 of 100. |
| Code review | Assess the sequence of calls, mutual exclusion per key, parallelism across keys and retries after an exception. Enforce a 120-word limit by splitting on whitespace. |

## Exploring higher single-stream throughput

The `code` profile generated 4,290 tokens across 730 recorded verification passes on the six prompts. This works out to about 5.88 tokens per pass at 95.5 ms of decoding time per pass. The estimate includes the first token of each answer. Reaching 100 tokens/s would require about 9.55 useful tokens per pass at the same cost, or 58.8 ms per pass at the same yield.

We compared ten configurations on two 192-token outputs at temperature zero, first Python and then TypeScript. The `solo0` baseline uses the code profile’s settings. Candidate `solo3` enables DRAFTOPT mask 143 and uses cost coefficients of 0.02, 0.20 and 0.60. It requires a higher estimated gain to widen the tree, especially beyond 16 positions. Combined time for the two answers fell from 8.76 to 8.25 s. The TypeScript text changed. This short test helped select a candidate but does not establish a general improvement.

On the six complete exercises, the candidate passed all 1,015 checks. Its aggregate decoding throughput rose from 61.50 to 63.11 tok/s compared with the initial series, but it generated 4,747 tokens instead of 4,290. Total time rose from 72.88 to 78.43 s. We therefore kept the original recommendation. We ran each series once at different times, and the text differed on five exercises. The throughput gain is too small to support a broader conclusion.

The most direct next step is to improve the draft model’s predictions of upcoming code tokens. Measuring useful tokens per pass separately from time per pass helps identify a more accurate draft model that costs too much to run. Compare the time to a patch that passes tests as well, especially when the responses differ in length.

These overrides apply only to the code profile during measurement. To repeat the check on the Spark, run one series at a time and then use `grade.py` as described below.

```bash
systemd-run --user --collect --working-directory="$PWD" --unit=glimmer-candidat python3 -u quality.py candidat code --code-draft-opt 143 --code-cost 0.02,0.20,0.6
```

[Short trials](results/tuning.jsonl) · [Candidate responses](results/candidate.jsonl) · [Candidate checks](results/candidate-scores.jsonl)

## Reproducing the comparison

Run the commands from the repository on the Spark with the engine already built and the GPU available. Choose a new run name to avoid overwriting previous measurements. Wait for the first job to finish and review the responses before grading.

```bash
systemd-run --user --collect --working-directory="$PWD" --unit=glimmer-quality python3 -u quality.py qualitytrial code classic reference
```

For grading, choose a trusted local image with python3 and no declared volumes. The script refuses to download an image.

```bash
systemd-run --user --collect --working-directory="$PWD" --unit=glimmer-grade --property="StandardOutput=file:$PWD/.lab/qualitytrial-scores.jsonl" python3 grade.py .lab/qualitytrial.jsonl --image "$IMAGE"
```

To regenerate the side-by-side comparison for the archived series, run `python3 compare_quality.py` on the Mac or the Spark. The report generator verifies request hashes and checks that the scores match the responses before producing the comparison.
