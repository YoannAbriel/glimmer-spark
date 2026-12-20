# How the local gateway routes a request

The gateway chooses a free engine for each `POST /v1/chat/completions`. Check `X-Glimmer-Route` for the actual engine and `X-Glimmer-Reason` for the policy behind that choice. Both headers work with streamed responses. The gateway keeps the slot until the response ends or the client disconnects.

| Available configuration | Preference | Fallback if busy |
|---|---|---|
| Glimmer and its draft model on GB10 | `code6` for every request | `batch` |
| Generic model, edit with reusable source | `lookup` | `plain` |
| Generic model, other requests | `plain` | `lookup` |

With [single-engine mode](memory.md) and multiple slots, every request goes to `batch` for a Glimmer pair or `plain` otherwise. With one slot, the launcher starts only `code6` or `lookup`. When every configured slot is busy the gateway returns HTTP 429 with `Retry-After: 1`. It never replays a request after an engine has begun handling it. Use `GET /health` to inspect capacity and active requests.

## Hinting at the task

Clients that already know the task can set the optional top-level JSON field `glimmer_intent`. Omit it for automatic detection. Use `edit` to prefer lookup for an edit the detector might miss, or `generate` to prefer ordinary decoding even when the prompt contains code.

```json
{
  "model": "auto",
  "glimmer_intent": "edit",
  "messages": [
    {"role": "user", "content": "Keep this line but change its default to 5.\n`retries = 2`"}
  ]
}
```

The gateway removes the hint before forwarding the JSON. Any other value, including `null` or an engine name, returns HTTP 400. The hint cannot enable the experimental `direct` profile, change the weights, reserve a slot, or bypass the constraints below. Glimmer always prefers the tree engine when it is loaded.

## Automatic detection on generic models

1. Prefer `plain` for tool requests, legacy function calls or structured output. This covers nonempty `tools`, `tool_choice`, `functions` or `function_call`, and any non-null `response_format`, `json_schema` or `grammar`. The original constraints still go to the engine. Also prefer `plain` when the last message is from an assistant, tool or other non-user role.
2. Apply a valid hint if supplied. Otherwise inspect the final user message only. For an array of text parts, join them with newlines for detection and preserve the original parts when forwarding.
3. Look for an English or French instruction such as “Please update”, “Could you fix”, “Remplace” or “Peux-tu corriger” at a sentence boundary. Require at least 32 characters of source after trimming surrounding whitespace per line or inline span. Count Markdown fences made of backticks or tildes, inline backticks, unified diffs, indented code and common source lines such as assignments and function declarations. Exclude the recognized source from the instruction search. The instruction may come before or after the source.
4. Prefer `lookup` when both signals are present. Otherwise prefer `plain`.

For example, “Explain this patch” above a diff stays on ordinary decoding even if the patch includes a comment saying “Replace the file”. “Applique ce correctif” above the same diff favors lookup.

## Reading the decision

| Reason | Meaning |
|---|---|
| `shared-batch` | A single Glimmer engine serves multiple slots. |
| `tree` | Glimmer’s dedicated engine takes priority. |
| `constrained` or `non-user` | The final request has a constraint or the last speaker is not the user. |
| `edit-hint` or `generate-hint` | The gateway applied a client hint. |
| `edit-source` | The detector found both a directive and reusable text. |
| `generate` | The detector found insufficient evidence for an edit. |

A `fallback-` prefix means the preferred engine was present but busy. The reason describes the preference even on a machine with only one engine. Read the route header to confirm which one actually ran.

## Limits

Detection examines at most the first 65,536 characters. An instruction at the end of a very long file may need an explicit hint. This heuristic estimates likely reuse. It cannot parse every language or enforce security rules. Unmarked prose in source, unusual quoting, negation, mixed languages and ambiguous instructions can fool it. A large rewrite may have little reusable text. For very short edits, lookup overhead may outweigh any gain. Compare time to a correct result on your own workload using the [benchmark protocol](../TUNING.md).
