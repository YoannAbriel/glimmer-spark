# From tokens to responses

[Installation](../README.md) · [PDF guide](guide.pdf) · [Offline simulator](explorer.html) · [Benchmark data](../results/)

Download `explorer.html` and open it in a browser. The file runs on its own, without a network connection, server, model or GPU. On macOS, run `open docs/explorer.html` from the project root.

## 1. What does 202 tokens per second mean?

![Six ordinary decoding steps produce six tokens per response. Four responses add up to 24 tokens.](parallel.svg)

A token is a piece of text. In ordinary decoding, the model uses previous tokens to predict the next one. The GPU can process several sequences together and share some of the work of reading the weights. Each sequence still has its own history.

Suppose the rate stays constant and 32 responses share the available throughput equally throughout the run. How long does it take to generate 1,000 tokens in one response?

| Example | Combined throughput | Per response | Time for 1,000 tokens per response |
|---|---:|---:|---:|
| One request | 30 tok/s | 30 tok/s | 33.33 s |
| 32 requests | 202 tok/s | 6.31 tok/s | 158.42 s |

These calculations use unrounded rates. They exclude prompt processing and any wait before processing begins. Actual throughput depends on the workload. For development, also measure time to first token and time until the tests pass.

## 2. How can one response run faster?

![After return, the draft model proposes several possible continuations. The target model accepts x + 1 and rejects the other branches.](speculation.svg)

**Predict the next few tokens.** With Glimmer and DFlash-2, a small draft model proposes continuations. The target model can accept several tokens in one pass. If predictions are poor, drafting and verification can cost more time than they save.

**Reuse unchanged code.** When rewriting a file with only a few lines changed, the engine can find the same passages in the input and verify them in blocks. The [lab guide](../LAB.md) explains how the engine selects branches. The [editing benchmarks](../RESULTS.md) measure the time saved.

**Reuse the start of the prompt.** When asking several questions about one file, `edit.py --reuse` puts the stable portion first. If the engine still has that prefix cached, it can skip some input processing. The client still sends the entire file. Across [four successive questions](../TUNING.md), total time fell from 23.84 to 11.80 seconds in one trial.

## 3. Where does the next request go?

![The router sends one request to code6 and three to batch. It rejects new requests while all four slots are busy.](route.svg)

In the simulator’s **Routing** tab, start with the four-slot example. Add one request to fill `batch`. Add another to trigger HTTP 429. Click request #1 and send a new request. It goes to `code6` again.

Enable **Single engine** with four slots to see all four requests use one engine. This [saves memory](memory.md) and removes the dedicated tree or lookup slot. Turn it off to compare the default routes.

Choose **Other GGUF**, then **Generate text** and **Edit a file**. The first request goes to `plain` and the recognized edit goes to `lookup`. With a single slot, only `lookup` loads for this model.

The [32-slot Glimmer test on the Spark](../VALIDATION.md) checked 32 short answers, one on `code6` and 31 on `batch`. All were correct on that exercise. Sustained throughput for 32 coding agents remains unmeasured.

## 4. What should you measure for coding tasks?

![The same six tasks took 352.21 s with the model alone, 95.86 s with standard DFlash and 72.88 s with the code profile.](baseline.svg)

The [expanded benchmark](../evaluation/) measures 24 prompts and six agent tasks with patch application and testing. The charts in this section show earlier experiments.

The [initial comparison](../QUALITY.md) used the same six prompts at temperature zero. All profiles passed the same automated checks. Only two answers were identical across all three profiles. Open the [HTML comparison](../results/comparison.html) locally to review the solutions side by side.

![In a separate run, code6 generated tokens faster but produced more of them. The direct profile got the median wrong.](tuning.svg)

In the [tuning runs](../TUNING.md), `code6` generated 4,901 tokens against 4,290 for `code`. The decode rate rose by 17.9%, while the time for all six responses fell by 2.8%. The `direct` profile changes how the model answers. It returned 26 instead of 24.5 for the median. The automatic router excludes it.

The charts use the first six responses from each run, excluding the repeated control task. Decode rate is total generated tokens divided by total decoding time. Elapsed time adds up HTTP request durations and excludes model loading. The 1,015 automated checks cover five tasks. The written review was assessed separately.

| Chart | Responses | Checks | Run identifiers in chart order |
|---|---|---|---|
| Baseline and variants | [quality.jsonl](../results/quality.jsonl) | [scores.jsonl](../results/scores.jsonl) | `classic`, `reference`, `code` |
| Tuning | [hour-quality.jsonl](../results/hour-quality.jsonl) | [hour-scores.jsonl](../results/hour-scores.jsonl) | `ha0`, `hw6`, `hf0`, with the suffix `scores` for checks |
