"""Add a growth policy and opt-in row counts to the isolated MIT dependency."""

import shutil
from pathlib import Path

here = Path(__file__).resolve().parent
root = here / ".lab" / "engine"
source = root / "common/spec-tree.cpp"
shutil.copyfile(here / "budget.hpp", source.with_name("spark-budget.hpp"))
original = source.read_text()
if '#include "spark-budget.hpp"' not in original:
    changes = [
        (
            '#include "spec-tree.h"',
            '#include "spec-tree.h"\n#include "spark-budget.hpp"',
        ),
        (
            "int32_t N = opt.n_nodes;",
            'static const spark::costs budget(std::getenv("SPARK_TREE_COST"));\n    int32_t N = opt.n_nodes;',
        ),
        (
            "e.value <= opt.grow[n/8 - 1]",
            "!spark::grow(reach, e.value, budget, opt.grow[n/8 - 1])",
        ),
        (
            "    // breadth-first",
            "    spark::record(nodes.size());\n    // breadth-first",
        ),
    ]
    for old, new in changes:
        if original.count(old) != 1:
            raise SystemExit("Incompatible source: " + old)
        original = original.replace(old, new)
    source.write_text(original)
loader = root / "src/llama-model-loader.cpp"
s = loader.read_text()
if "[spark-pack]" not in s:
    old = "*t_meta = t_q4u;"
    if s.count(old) != 1:
        raise SystemExit("Incompatible Q4 loader")
    loader.write_text(
        s.replace(
            old,
            old
            + r' if (std::getenv("SPARK_TRACE")) std::fprintf(stderr, "[spark-pack] converted tensor\n");',
        )
    )

# Keep the loader's uniformity, memory-map and backend checks. The GB10 CUDA
# backend identifies as IGPU. Opt in only on explicitly requested CUDA devices.
s = loader.read_text()
if '"SPARK_IGPU_PACK"' not in s:
    old = "buft_dev && ggml_backend_dev_type(buft_dev) == GGML_BACKEND_DEVICE_TYPE_GPU && buft == ggml_backend_dev_buffer_type(buft_dev) && q4u_enabled())"
    new = """buft_dev && (ggml_backend_dev_type(buft_dev) == GGML_BACKEND_DEVICE_TYPE_GPU ||
                    (ggml_backend_dev_type(buft_dev) == GGML_BACKEND_DEVICE_TYPE_IGPU &&
                     std::getenv("SPARK_IGPU_PACK") && std::string(ggml_backend_dev_name(buft_dev)).rfind("CUDA", 0) == 0)) &&
                buft == ggml_backend_dev_buffer_type(buft_dev) && q4u_enabled())"""
    if s.count(old) != 1:
        raise SystemExit("Missing IGPU anchor")
    loader.write_text(s.replace(old, new))

draft = root / "common/speculative.cpp"
shutil.copyfile(here / "copy.hpp", draft.with_name("spark-copy.hpp"))
s = draft.read_text()
if '#include "spark-copy.hpp"' not in s:
    prefix, anchor, body = s.partition(
        "struct common_speculative_impl_draft_dflash2 final"
    )
    old = "            const int32_t n_draft = params.n_max;"
    if (
        not anchor
        or old not in body.partition("struct common_speculative_impl_draft_lilicorr")[0]
    ):
        raise SystemExit("Missing DFlash2 anchor")
    for old_cursor, new_cursor in [
        (
            "    int32_t selector_top_k = 0;",
            "    std::vector<spark::cursor> cursors;\n    int32_t selector_top_k = 0;",
        ),
        (
            "        dflash2_rng.resize(n_seq);",
            "        cursors.resize(n_seq);\n        dflash2_rng.resize(n_seq);",
        ),
        (
            "            dflash2_seed[seq_id] = -1;",
            "            cursors[seq_id] = {int(prompt.size())};\n            dflash2_seed[seq_id] = -1;",
        ),
    ]:
        if (
            old_cursor
            not in body.partition("struct common_speculative_impl_draft_lilicorr")[0]
        ):
            raise SystemExit("Missing cursor anchor")
        body = body.replace(old_cursor, new_cursor, 1)
    new = """            static const int threshold = std::getenv("SPARK_COPY") ? std::atoi(std::getenv("SPARK_COPY")) : 0;
            static const int width = std::getenv("SPARK_WIDTH") ? std::atoi(std::getenv("SPARK_WIDTH")) : 24;
            static const bool resume = std::getenv("SPARK_RESUME") != nullptr;
            if (spark::propose(dp, common_draft_tree_n(), threshold, std::clamp(width, 1, 256),
                               resume ? &cursors[seq_id] : nullptr)) {
                continue;
            }

"""
    draft.write_text(
        '#include "spark-copy.hpp"\n'
        + prefix
        + anchor
        + body.replace(old, new + old, 1)
    )

# The server uses this reservation for context and logits limits. Keep
# normal lattice construction capped at its original number of candidates.
s = source.read_text()
if "spark_reserve" not in s:
    old = "    return n > 1 ? n : 0;"
    anchor = "    res.n_nodes = common_draft_tree_n();"
    if s.count(old) != 1 or s.count(anchor) != 1:
        raise SystemExit("Missing tree reservation anchor")
    source.write_text(
        s.replace(
            old,
            """    static const int spark_reserve = env_int("SPARK_COPY", 0) > 0 ?
            std::clamp(env_int("SPARK_WIDTH", 24), 1, 256) : 0;
    return n > 1 ? std::max(n, spark_reserve) : 0;""",
        ).replace(
            anchor,
            """
    res.n_nodes = common_draft_tree_n() ? std::clamp(env_int("SPEC_TREE_N", 0), 2, 64) : 0;""",
        )
    )

# Exercise the exact 128-position chain in the upstream comparison with
# one-token-at-a-time decoding, including rollback and state restoration.
tree_test = root / "tests/test-tree.cpp"
s = tree_test.read_text()
if "// spark linear chain" not in s:
    capacity = "p.n_batch = 64; p.n_ubatch = 32;"
    branch = "        auto path = [&](int n)"
    if s.count(capacity) != 1 or s.count(branch) != 1:
        raise SystemExit("Missing tree test anchor")
    s = s.replace(capacity, "p.n_batch = 128; p.n_ubatch = 128;")
    tree_test.write_text(
        s.replace(
            branch,
            """        if (N == 128) { // spark linear chain
            for (int i = 1; i < N; ++i) { par[i] = i - 1; dep[i] = i; }
        }
"""
            + branch,
        )
    )
