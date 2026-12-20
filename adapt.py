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
