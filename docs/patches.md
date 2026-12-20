# Engine patches

[Installation](../README.md) · [Patch set v1](../patches/v1/) · [Upstream licenses](../THIRD_PARTY_NOTICES.md)

[build.sh](../build.sh) pins llama.cpp and Glimmer Turbo to specific commits. It verifies the SHA-256 digest of the downloaded Turbo patch and applies it to a fresh engine checkout. On subsequent runs it checks the checkout revision and the recorded Turbo digest.

## What changes

| Patch | Input | Output |
|---|---|---|
| [engine.patch](../patches/v1/engine.patch) | llama.cpp with Glimmer Turbo applied | Four files in `.lab/engine` covering tree growth, prompt reuse, Q4 packing and the linear-chain test |
| [pilot.patch](../patches/v1/pilot.patch) | Adapted engine | Three C++ files in `.lab/pilot` for the draft head, branch ranking and linear prompt lookup |
| [tiles.patch](../patches/v1/tiles.patch) | Adapted engine | A separate CUDA source file for each configuration, with warp count, stage count and block pairing set by compiler flags |

[adapt.py](../adapt.py) checks the patch bytes and the full contents of every file listed in the [manifest](../patches/v1/manifest.json). It runs `git apply` on temporary copies, then checks each result against its expected SHA-256 digest. The build validates both overlays against the prospective engine before installing any local changes. These checks cover the six upstream files touched by Spark. They do not check every file in the checkout.

Reinstalling over the complete expected result skips the engine patch. The installer also copies `budget.hpp` and `copy.hpp` into `common/` with a `spark-` prefix. Files with identical contents retain their timestamps. The overlay builds reuse generated Ninja commands and redirect the affected compilation units into their own directories.

## If verification fails

An unexpected input can indicate a local edit, a different upstream revision or a partially applied update. Save any local changes and check the reported path against the manifest. If the cause is unclear, run the [installer](../install.sh) in a fresh checkout to keep the current build intact. Files are replaced one at a time, so an interrupted installation can leave a mixed state.

## Reviewing an update

1. Recreate the two pinned upstream revisions in a separate checkout. Verify the Turbo patch digest before applying it.
2. Compare the proposed engine changes with that baseline. Review each overlay against the resulting engine. Keep the overlays independent.
3. Generate unified diffs with `a/` and `b/` paths relative to the engine root. Record the SHA-256 digests of each patch and its complete input and output files. Use LF line endings.
4. Run the offline checks below from the project root. They use Git and temporary source files. No GPU, network access or model weights are required.

```sh
python3 -m unittest tests.test_patches
```

5. On the target hardware, test a clean install and a repeat install, then run `bash test.sh` against the resulting build. Check the tree logits and sampling tests before publishing benchmark results.
