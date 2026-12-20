# One hour of testing on the GB10

We ran the tuning tests on December 20, 2026, from 12:25 to 13:25 UTC. We used one experimental engine at a time with one text slot and a 65,536-token context. We tested the other models after that hour. All inputs were synthetic or came from this repository. The weights and the Spark’s regular service remained unchanged.

## Choosing a mode

- `./spark.sh code` is the established baseline for file edits.
- `./spark.sh code6` increases the number of CUDA warps per block from four to six in the quantized matrix multiplication kernel for small batches. It uses the same Q4_K_M target model and DFlash-2 INT4 draft model. Numerical differences can change the rest of the generated text even at temperature zero.
- `./spark.sh direct` is experimental. The model starts in the channel for the final answer to the user. This reduces the number of tokens generated and changes how the model solves the problem. This mode uses a plain-text parser. Reserve it for simple text without tools or agents. Review the answers and check the calculations.
- `edit.py --reuse` puts the question or instruction after the file and enables prefix caching. See the [startup guide](README.md).

## Repeated questions about one file

We asked four different questions about `bench.py`, each with a verifiable JSON answer. We then repeated the test with the two modes in reverse order. Timings include the first question after warm-up. Each mode runs on its own server. The client always sends the entire file. The server can reuse only the computation for the shared prefix.

| Sequence | Without reuse | With reuse | Correct responses |
|---|---:|---:|---:|
| File questions, cache tested second | 23.84 s | 11.80 s | 8/8 |
| File questions, cache tested first | 23.69 s | 11.80 s | 8/8 |
| Four independent edits to validate.py | 13.05 s | 11.52 s | 8/8 |

After the first read, the server evaluated just 33, 21 and 26 tokens on successive inputs of over 4,500 tokens each. The time savings came from processing less of the input. Generation throughput did not double. The source file stayed identical across requests. See the [prefix reuse measurements](results/hour-prefix.jsonl).

## Choosing the settings

We ran [58 short trials](results/hour-screen.jsonl), including controls and repeats. We generated 320 tokens each for Python, TypeScript and Rust, or 192 tokens each for Python and TypeScript in the system tests. Aggregate throughput is the total number of generated tokens divided by total decoding time. Elapsed time is the sum of the end-to-end HTTP request times, excluding initial model loading. We used fixed-length outputs for tuning only and did not grade them as complete programs.

- Limiting the draft model’s vocabulary projection to 131,072 entries improved throughput by about 1.5%. At 8,192 entries, the acceptance rate collapsed and throughput fell to 27.4 tok/s.
- Adjusting branch weights improved throughput by up to 6% on these snippets. A depth of seven tokens was too shallow. Changing the CUDA graph size had little effect.
- Trials hy01 and hy05 returned HTTP 500 on the second snippet. Their files contain only the first measurement. In hy03, both visible outputs were empty when generation hit the token limit. We excluded these settings.
- Five warps increased throughput from 48.8 to 54.4 tok/s. Six warps achieved 53.7 tok/s with a shorter cycle. Seven and eight warps plateaued around 52.6 tok/s. We then tested five and six warps on complete responses.
- Setting the native reasoning limit to 0 or 128 tokens left every output unchanged on this configuration. The first direct answer prefill trial returned HTTP 500 with the original parser. All completed direct trials explicitly used the plain-text parser.

## Complete responses at temperature zero

![Three selected profiles from the table below. The code6 profile reaches 72.38 tok/s and finishes in 70.96 seconds. The direct profile gets the median wrong.](docs/tuning.svg)

Each trial used the same six [requests](quality.py) and the same HTTP parameters, including the seed. The direct profiles changed the local chat template before generation. Totals exclude the repeated free slots task. The 1,015 checks cover 101 scenarios for the queue, 501 for free slots, 91 for the cache, 321 for scheduling and one for JSON. These checks cover a handful of tasks. Counting them as 1,015 independent problems would overstate the sample size. We assessed the French code review separately. The [visible responses](results/hour-quality.jsonl) and [isolated checks](results/hour-scores.jsonl) share a run identifier. The checks append the suffix `scores`.

| Profile or trial | Checks passed | Six responses | Four Python tasks | Aggregate tok/s | Tokens |
|---|---:|---:|---:|---:|---:|
| code · ha0 | 1,015 | 73.00 s | 53.35 s | 61.41 | 4,290 |
| Q8 cache · hb6 | 1,015 | 78.44 s | 55.41 s | 61.78 | 4,639 |
| Five warps · hw5 | 1,015 | 73.49 s | 51.55 s | 63.62 | 4,475 |
| code6 · hw6 | 1,015 | 70.96 s | 52.59 s | 72.38 | 4,901 |
| code6 repeat · hw6re | 1,015 | 70.89 s | 52.50 s | 72.43 | 4,901 |
| Six warps and narrow blocks · hw7 | 1,015 | 71.22 s | 53.11 s | 64.15 | 4,366 |
| Paired Q6_K blocks · hwp | 925 | 65.07 s | 46.39 s | 65.97 | 4,084 |
| direct · hf0 | 1,014 | 19.47 s | 11.76 s | 85.68 | 1,439 |
| direct with six warps · hf1 | 1,014 | 18.79 s | 11.44 s | 88.77 | 1,430 |
| direct with five warps · hf2 | 1,014 | 18.73 s | 11.48 s | 88.09 | 1,413 |

Compared with code, code6 increased decoding throughput by 17.9% and reduced total time by 2.8%. It generated 611 more tokens. Both runs produced the same seven visible responses. Combined time rose from 35.28 to 37.14 s for [two 1,024-token responses](results/hour-work.jsonl). The first was Rust code and the second was in French at temperature 0.8. On a mixed batch of ten requests, it fell from 53.59 to 49.92 s. These results cannot establish performance across all repositories, very long contexts or multi-user workloads.

Variants hb2 and hwp passed an invalid argument to `dict.popitem`. All six direct variants, hf0 through hf5, passed the four Python exercises and calculated the wrong median, 26 instead of 24.5. The hf4 review also exceeded the 120-word limit. A full repeat of hf0 reproduced all seven outputs and took 19.49 s for the six tasks. In a separate series, hf0 passed 84 and 801 cases for two functions, then failed another JSON task with a format constraint. The hfqa measurements therefore stop after those two functions. Avoid direct mode for calculations, structured output and tool calls.

For two literal edits to Python and C++ files, combined times were 7.30 s with code, 7.53 s with code6 and 4.57 s with direct. The contents matched after removing code fences and surrounding whitespace. These copy rates of up to 466 tok/s depend on the code already present in the request.

We also tested the complete path from the Mac to the Spark using `./spark.sh code6`. The first two file questions received correct answers in 6.08 and 1.47 s, with 4,550 tokens reused on the second request. The replacement diff for `validate.py` matched the expected diff exactly and passed `git apply --check`.

## Reproducing the tests on the Spark

The reading test uses [the original copy of bench.py](fixtures/bench-initial.py), which predates the context check adjustment for Qwen. The repository includes this file only as input text so the test can run without Git history. Choose a new output identifier for each run. Run these commands from the repository after the base build. Raw files stay in `.lab`. To evaluate generated code, review the outputs first and follow the isolation procedure in [QUALITY.md](QUALITY.md).

```bash
python3 build_pilot.py
python3 build_tiles.py --warps 6
python3 quality.py reference_locale code
python3 pilot.py six_local quality --cuda warp6
python3 pilot.py direct_local quality --direct --text-only
python3 prefix.py lecture_locale --fixture fixtures/bench-initial.py
python3 prefix.py retouches_locales --edits --reverse
```

## Compatibility with other local weights

See the [compatibility measurements](results/hour-compat.jsonl). After the hour of tuning, each model received three text requests at temperature zero. The tasks were to return the squares of 1 through 10 as JSON without a schema, write a leap-year function tested on 801 years and rewrite a Python file with three substitutions. The table reports the HTTP request time for the file rewrite after warm-up. We ran each combination of weights and mode once. Pass counts cover the three initial requests.

| Local weights | Mode | Tasks passed | File edit without acceleration | File edit with selected mode |
|---|---|---:|---:|---:|
| Muse Glimmer Uncensored Q4_K_M | code6 | 3/3 | Unmeasured in this series | 3.67 s |
| Muse Glimmer Uncensored Q6_K | code6 | 3/3 | 97.74 s | 6.50 s |
| Gemma 4 12B Q4_K_M | simple | 2/3 | 36.99 s | 3.48 s |
| Gemma 4 26B A4B UD-Q4_K_M | simple | 3/3 | 18.56 s | 2.35 s |
| Qwen3 0.6B F16 | simple | 1/3 | 5.38 s, incorrect | 0.38 s, incorrect |

We tested DFlash-2 only on the two Glimmer quantizations. On Q6, code completed the edit in 6.53 s and direct in 3.48 s. Direct failed the JSON task on both quantizations. Enforcing the format on Q6 did not fix the problem.

For other model families, `simple` uses the engine’s native `ngram-simple` mode without a draft model. The local `linear` variant proposes passages from the longest matching suffix in the context. We checked the logs to confirm that the local variant actually ran. It took 3.51 and 2.39 s to edit the file on the two Gemma models. The native mode already works well here. Both methods use a ten-token match threshold and propose up to 96 tokens. Neither consistently speeds up novel responses. For both Gemma models and Qwen, the output hashes matched those of the model alone on all three tasks.

On Gemma 12B, enforcing a schema of ten integers fixed the JSON in a separate trial. Qwen still failed the JSON and file tasks. The engine capped Qwen’s initial context. The test harness rejected that launch and validated the new run at 40,960 tokens. We used the engine’s converter offline to create a temporary F16 copy from the local weights and removed it after testing.

These checks cover text only. We did not load image projectors, audio models or other multimedia components. This series did not test 32 concurrent requests.

```bash
python3 compat.py glimmer_q6 "$GLIMMER_MODELS/current.gguf" code6 code direct plain
python3 compat.py test_local "$AUTRE_GGUF" plain linear simple
python3 compat.py test_format "$AUTRE_GGUF" linear --schema --tasks check
```

Set `GLIMMER_MODELS` to the directory containing the Glimmer aliases and `AUTRE_GGUF` to the path of a local text model. For models with a smaller context, specify a supported size such as `--ctx 40960`. These tests run temporary local servers and leave the shared service unchanged.
