# Automatic startup and routing tests

We tested the router on December 20, 2026, on an NVIDIA GB10 running Linux ARM64. A separate verification build was running during part of the testing, so treat the timings as approximate.

| Test | Observed result |
|---|---|
| Installation in a directory with no prior build | Downloaded the sources and verified patch from scratch. Built the server, the pilot profile and the six-warp variant. |
| Glimmer Q4, four concurrent requests | `code6` produced the exact edit. `batch` returned two correct `clamp` functions and one correct `leap` function. |
| Gemma 4 26B A4B, four concurrent requests | `lookup` produced the exact edit. `plain` returned three correct functions. |
| Glimmer Q4, 32 slots with 4,096 tokens each | All 32 requests returned HTTP 200 and correct answers. `code6` handled one request and `batch` handled 31. |
| Mac to Spark through the automatic tunnel | Two correct JSON responses in 5.52 and 1.72 s, followed by the expected diff in 3.18 s. |
| [SmolLM2 135M Instruct Q8](https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF) | The model loaded, handled two simultaneous requests and streamed responses over SSE. It failed the edit and `clamp` tasks. |

The code requests use synthetic data from [bench.py](bench.py). Each batch of four runs `edit`, `clamp`, `leap` and `clamp` at temperature zero with seed 110. We then check one edit in isolation and one streaming response through its final marker. We sent the concurrent requests from the Spark itself. In the 32-slot test, each request asked only for the successor of a different integer from 100 through 131. This short test measures neither code quality nor sustained throughput for 32 agents.

We verified the additional SmolLM2 model by SHA-256 before testing. The distribution excludes the model. Successful HTTP responses alone do not establish that the model produced correct content. Other GGUF models still need individual testing. We did not test multimodal inputs or make real external tool calls.

## Earlier measurements

- [Base model, DFlash and code profile comparison](QUALITY.md)
- [One hour of tuning and compatibility tests with Q6, Gemma and Qwen](TUNING.md)
- [Raw results](results/)

These earlier measurements used a single slot. High throughput on a file edit reflects how much text the engine can reuse from the prompt. It does not predict how fast the model can write a new program.
