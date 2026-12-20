# Share model weights across requests

Use `--single-engine` when you want several requests in flight and have room for only one copy of the target weights. Each active request still needs memory for its context. Glimmer also loads its DFlash draft model when the matching pair is available.

## Choose a layout

| Slots and options | Recognized Glimmer pair on GB10 | Other compatible text GGUFs | Target copies |
|---|---|---|---:|
| `--slots 1`, with or without the flag | `code6` | `lookup` | 1 |
| `--slots 4` | 1 × `code6`, 3 × `batch` | 1 × `lookup`, 3 × `plain` | 2 |
| `--slots 4 --single-engine` | 4 × `batch` | 4 × `plain` | 1 |

The numbers in the route columns count slots. The default layout reserves one slot for speculative trees on Glimmer or prompt lookup on other models. With multiple slots in a single engine, all requests use linear DFlash on the recognized pair or ordinary decoding on other models. Even a lone request uses that route. For isolated edits, measure both layouts on your own files before choosing.

## Try it

After [installation](../README.md), run these commands on the inference host. The first command prints the plan and exits without loading the model. The second starts the service.

```bash
./glimmer.sh --single-engine --slots 4 --ctx 8192 --check
./glimmer.sh --single-engine --slots 4 --ctx 8192
```

Add `--model /path/to/model.gguf` to both commands to select another local model. From a second terminal, check the active engine and its slot count.

```bash
curl -fsS http://127.0.0.1:18042/health
```

On a supported Glimmer pair, expect one entry with route `batch` and four slots. Each completion includes the route in the `X-Glimmer-Route` response header. When every slot is occupied, the gateway returns HTTP 429 with `Retry-After: 1`. The gateway uses its usual port and one adjacent loopback port per engine.

## Check the memory budget

On GB10 the launcher compares available unified memory with the target GGUF file size multiplied by the number of copies, plus a fixed 36 GiB reserve. For a 17 GiB file, the thresholds for multiple slots are 70 GiB in the default layout and 53 GiB with `--single-engine`. These are estimates. Cache size, draft weights, temporary buffers and other applications affect actual memory use.

- With automatic slot selection, GB10 uses four slots when the chosen layout meets its threshold. Otherwise it selects one. Other GPUs default to one slot.
- An explicit request for multiple slots below the GB10 threshold fails before weights load. At launch, GB10 also checks for a busy GPU, activity on the existing Glimmer service and at least 45 GiB of available memory. These startup checks run after `--check` would have exited.
- `--ctx` sets the requested context per slot, including input and output. Four slots of 8,192 tokens request 32,768 tokens in total. The launcher caps the total at 524,288 tokens and the model may impose a smaller per-slot limit. Check the reported context at startup.

If memory is tight, reduce `--ctx`, then reduce `--slots`. Use `--slots 1` for the dedicated single-request path. Stop the running service before changing layouts.

## Measured on the GB10

With the Glimmer Q4 pair, four slots and a context of 4,096 tokens per slot, sharing the target reduced the drop in available system memory by **19.13 GiB** in this run.

| Configuration | Available before launch | Ready, before requests | Decrease | Correct short replies |
|---|---:|---:|---:|---:|
| Single engine | 113.35 GiB | 93.27 GiB | 20.09 GiB | 4/4 on batch |
| Two engines | 113.31 GiB | 74.10 GiB | 39.21 GiB | 1/1 on code6, 3/3 on batch |

Run `python3 -m evaluation.slots` from the repository root on the Spark with the lab stopped. It launches each layout in sequence, samples Linux `MemAvailable` five times at each stage, takes the median and then sends four concurrent successor questions. Differences use unrounded values. [Raw measurements](../results/slots-ab.jsonl).

This measures a change in system-wide available memory on unified memory hardware. It includes caches and runtime allocations. Other processes can change the result. It does not measure peak use with a full context, isolated weight size or sustained coding throughput.
