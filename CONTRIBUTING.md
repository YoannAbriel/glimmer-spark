# Contributing to Glimmer Spark

When reporting a bug, include the commit, operating system, smallest command that reproduces the issue, expected result and actual result. Use synthetic data.

To propose a change, create a branch, add a test that reproduces the issue and verify the fix. In the pull request, list the commands you ran, the results and any environments you could not test.

## Run the CPU checks

Start with a fresh clone, Python 3.11 or newer, Bash, a C++17 compiler and ShellCheck. These are the same checks that run on Linux in CI.

```bash
python3 -m venv .lab/ci
source .lab/ci/bin/activate
python3 -m pip install -r requirements.txt
shellcheck -- ./*.sh
bash test.sh
```

The suite needs no model weights or remote host. For just the Python tests, run `python3 -m unittest discover -v`. Put new tests in a `tests/test_*.py` file. Use loopback and synthetic data for network tests.

If `.lab/build` exists, `test.sh` also tests the compiled engine. See the [installation guide](README.md) for GPU checks.

## Document performance gains

- State the model, quantization, GPU, engine and CUDA versions, profile, context size and number of concurrent requests.
- Include a baseline on the same hardware. Keep requests, seed and limits fixed. To compare quality, use temperature zero and inspect the answers, including errors and truncation.
- Repeat measurements after warm-up. Report total time, generated tokens and throughput. Separate new text from edits and disclose any prefix reuse. For concurrent requests, distinguish aggregate throughput from per-request latency.
- Include failed runs. See the [quality comparison](QUALITY.md) and [tuning report](TUNING.md) for examples.

## Protect data and machines

Keep weights, raw logs, keys, private files and server addresses out of the repository. Review outputs and `git diff --cached` before publishing. Check any logs attached to issues as well.

Read generated code before testing it. Use a disposable environment with no network, privileges or access to host files, as described in the [evaluation procedure](QUALITY.md).

Report vulnerabilities to the maintainers privately. Use GitHub private vulnerability reporting if available. Keep exploitable details out of issues and pull requests.

## License

By submitting a contribution you agree to distribute it under the [MIT license](LICENSE) and confirm you have the necessary rights. Credit outside sources and retain their license notices. [Third-party components](THIRD_PARTY_NOTICES.md) keep their own terms.

## Update the diagrams

The SVG files in [docs](docs/) are self-contained. Keep their alternative text and references to the underlying measurements. Open [guide.html](docs/guide.html) locally and print all four pages to PDF with backgrounds enabled, no margins, and no headers or footers. Check the result before replacing `docs/guide.pdf`.

If routing priorities change in [router.py](router.py), check the [simulator](docs/explorer.html) too. Try one, four and 32 slots with both model families. Fill every slot, then free one and send another request.
