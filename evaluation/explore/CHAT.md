# Ask for a patch through chat

This optional adapter turns one issue into a unified diff for one trusted Python repository. It serves a small subset of Chat Completions on loopback. Start it on a trusted, idle Spark with the [lab environment](../../QUICKSTART.md), model files and Python dependencies installed.

```bash
export GLIMMER_REPAIR_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
.lab/swenv/bin/python -m evaluation.explore.chat /path/to/repo --profile reopen &
```

Use the Python interpreter with the project's `requirements.txt` installed. Run the client with the same token in its environment. The example starts the server in the background. Wait for the listening address before sending a request. Use `fg` then Ctrl+C to stop it and `unset GLIMMER_REPAIR_TOKEN` when done. Do not share the token or paste it into an issue.

```bash
python3 - <<'PY'
import json
import os
import urllib.request

body = {
    "model": "glimmer-repair",
    "messages": [{"role": "user", "content": "Fix maths.add(a, b) to return the sum of a and b."}],
    "temperature": 0,
}
request = urllib.request.Request(
    "http://127.0.0.1:18045/v1/chat/completions",
    data=json.dumps(body).encode(),
    headers={"Content-Type": "application/json",
             "Authorization": "Bearer " + os.environ["GLIMMER_REPAIR_TOKEN"]},
)
with urllib.request.urlopen(request, timeout=600) as response:
    answer = json.load(response)
print(answer["repair"])
print(answer["choices"][0]["message"]["content"])
PY
```

## Choosing the profile

The operator chooses the default profile at startup. All profiles run at temperature zero. See the [comparison including tests](HOLDOUT.md).

| `--profile` | Behavior |
|---|---|
| `checked` | [Automatic retry after an independent check](LOOP.md). Requires a local Docker image and an operator-provided Python probe. |
| `direct` | Dedicated plain-text engine. Good starting point when time is tight. |
| `fast` | Reasoning with a shortcut for selecting files. It can be the slowest option. |
| `reopen` (default) | One code6 engine. Four matching files trigger reasoning. Direct edits can switch to reasoning on rejection. The agent can reopen a file mentioned in a rejected edit. |
| `cap512` | Experimental variant of `reopen` with a limit of 512 tokens per call instead of 2,048. Long edits can be cut short. |

**Retry a failed fix on the same engine.** With `reopen` or `cap512`, select `glimmer-repair-reason` and send the original issue again. This requests `fast` with up to 2,048 tokens per call. Both aliases share one engine, snapshot and request slot. You decide whether to retry after reviewing or testing the patch. The server cannot see your test verdict or the previous answer. Dedicated `direct` and `fast` servers only advertise `glimmer-repair`.

The adapter uses the benchmark's strict parser and search settings. It omits the CLI's extra location hints and longer retry. It also declines apparent comment-only patches. Use `GET /v1/models` with the bearer token to list the aliases. The response includes the snapshot revision, selected profile, initial route, call modes and agent time in `repair`. Only `checked` runs a probe. All profiles leave your checkout untouched.

## Did the retry change the answer?

We sent SymPy 15345 twice to one running `reopen` adapter with the original package snapshot in Git. The default alias produced the same patch as the unsuccessful automatic benchmark run in 4.26 s. The reasoning alias returned the same patch as the successful `fast` run in 24.41 s. Both passed `git apply --check`. Only the second patch matched the one that passed the target test and all eight regressions. We compared SHA-256 digests against the [separately graded runs](../../results/holdout.json). The HTTP timings cover the local request through receipt of the response and exclude server startup and grading. This was a selected demonstration after inspecting the results.

**Keep the input byte-for-byte identical when comparing runs.** On the earlier pytest 7432 ticket, the `cap512` server reproduced the archived reasoning patch in one call (10.65 s) with the original CRLF text. Our test client initially normalized the 27 line endings to LF. Two runs of that version each took two calls (23.05 s and 23.13 s) and returned the same different patch. We graded that patch separately and it passed the fix and all 77 regressions too. Temperature zero did not make these different inputs equivalent. This diagnostic is outside the 12-ticket comparison.

## Limits and trust

- Use one user message with a plain string up to 8,000 characters, at most 64 KiB of JSON. Only `model`, `messages`, optional `stream` and optional `temperature` (zero) are accepted. Disable tools, system prompts and history. Clients that require these features should use the regular chat gateway.
- `stream: true` returns a buffered event stream once a complete patch is ready. It does not stream partial code. Only one repair runs at a time. A disconnect does not release the slot early.
- HTTP 401 means the bearer token failed, 400 indicates unsupported input, 422 means no usable edit, 429 means busy and 503 indicates a generation failure. Check the lab before retrying.
- The repository is fixed at startup. Only supported, committed UTF-8 Python files from Git HEAD are read. Restart after changing commits. Review every proposed diff in isolation. In `checked` mode the adapter applies patches and runs a fixed test in a disposable offline container. Other profiles never execute the proposed code. No profile accepts shell commands or test scripts through the HTTP request.
- Anyone with the token may receive excerpts of the repository. Use a trusted machine and client. Keep both ports private. Only the HTTP adapter on 127.0.0.1 port 18045 checks the token. Its internal lab engine on 127.0.0.1 port 18042 has no authentication. Local logs can contain private text.
- The lab lock and idle checks still apply. Stop with Ctrl+C. This command never installs a service or changes the usual gateway.
