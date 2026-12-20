# Licenses and attribution

The [project's MIT license](LICENSE) covers Glimmer Spark's original contributions. You may use, modify, and redistribute them free of charge, including in commercial products. Include the copyright notice and the license text in all copies or substantial portions of the software.

## Inference engine and patch

[build.sh](build.sh) fetches the two components below separately. The local scripts include short excerpts of upstream code to locate and modify integration points in the engine.

| Component | Contribution | Revision and license |
|---|---|---|
| llama.cpp | Inference engine, server, and compute primitives | [`e922afc6eaaf`](https://github.com/ggml-org/llama.cpp/tree/e922afc6eaafefa3aafe1ef5a806643171b46841) · [MIT](https://github.com/ggml-org/llama.cpp/blob/e922afc6eaafefa3aafe1ef5a806643171b46841/LICENSE) |
| Glimmer Turbo | Draft tree, sampling, and CUDA kernels | [`3e5dfe8808c0`](https://github.com/NevermindNilas/glimmer-turbo/tree/3e5dfe8808c09177b22c5d15e392531f2af3c576) · [MIT](https://github.com/NevermindNilas/glimmer-turbo/blob/3e5dfe8808c09177b22c5d15e392531f2af3c576/LICENSE) |

Both projects use the same MIT license text. Their copyright notices appear together below. Include these notices when distributing copies that incorporate these components or substantial portions of their code.

```text
MIT License

Copyright (c) 2023-2026 The ggml authors
Copyright (c) 2026 The glimmer-turbo authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Separately installed dependencies

[install.sh](install.sh) installs the Python dependencies listed in [requirements.txt](requirements.txt) into a local virtual environment. [aiohttp](https://pypi.org/project/aiohttp/3.14.5/) is distributed under the [Apache License 2.0](https://github.com/aio-libs/aiohttp/blob/v3.14.5/LICENSE.txt). Transitive dependencies and build tools, including CUDA, retain their own terms.

Before distributing a binary, container image, or complete environment, review the licenses and notices for the libraries you actually bundle, including those built into llama.cpp.

## Model weights and results

This repository contains no model weights. The optional [fetch-control.sh](fetch-control.sh) script downloads Meta's official control model as identified in the [Glimmer Turbo manifest](https://github.com/NevermindNilas/glimmer-turbo/blob/3e5dfe8808c09177b22c5d15e392531f2af3c576/versions.env). For this revision of [Muse Glimmer 1.5 30B GGUF](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/blob/916bf4e6737f6e99751310a7d4c569f21da516aa/README.md), see the [Apache License 2.0](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/blob/916bf4e6737f6e99751310a7d4c569f21da516aa/LICENSE) and [Meta's usage policy](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/blob/916bf4e6737f6e99751310a7d4c569f21da516aa/USAGE_POLICY.md).

For each additional model, including draft models and third-party quantizations, check the terms of the exact revision you use. Model names in the benchmarks identify the configurations tested.

The [results](results/) include measurements and sample model outputs. Before reusing generated code from these samples, check its provenance and the terms that apply to it.
