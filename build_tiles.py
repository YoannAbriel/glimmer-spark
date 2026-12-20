"""Build an opt-in GB10 CUDA overlay from the local generated Ninja commands."""

import argparse
import shlex
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parent / ".lab"
build = root / "build"
parser = argparse.ArgumentParser()
parser.add_argument("--warps", type=int, choices=(2, 3, 4, 5, 6, 7, 8), default=4)
parser.add_argument("--stages", choices=(2, 3), type=int, default=3)
parser.add_argument(
    "--q6-pair", action="store_true", help="Two Q6_K units per stage on small batches"
)
parser.add_argument(
    "--q4-pair", action="store_true", help="Two Q4_K units per stage on tall blocks"
)
options = parser.parse_args()
if (
    options.q6_pair
    and options.q4_pair
    or (options.q4_pair and options.warps != 4)
    or (options.q6_pair and options.warps not in (4, 6))
):
    parser.error("use four warps for paired blocks or six for Q6_K only")
out = root / ("tiles" if options.warps == 4 else f"warp{options.warps}")
if options.stages == 2:
    out = root / ("two" if options.warps == 4 else f"warp{options.warps}_two")
if options.q6_pair:
    out = root / ("pair6" if options.warps == 4 else "warp6pair")
    options.stages = 2
if options.q4_pair:
    out = root / "pair4"
    options.stages = 3
out.mkdir(exist_ok=True)
cuda = root / "engine/ggml/src/ggml-cuda"
source = cuda / "mmq-few.cu"
text = source.read_text()


def change(old, new):
    global text
    if text.count(old) != 1:
        raise ValueError("base revision mismatch: " + old)
    text = text.replace(old, new)


if options.q6_pair:
    change(
        "return type == GGML_TYPE_Q6_K || type == GGML_TYPE_F8_E4M3 || (ncg > 2",
        "return type == GGML_TYPE_F8_E4M3 || (ncg > 2",
    )
if options.q4_pair:
    change(
        "(ncg > 2 && !fp4) || nmt > 1 ? 1 : 2;",
        "(ncg > 2 && !fp4) || (nmt > 1 && type != GGML_TYPE_Q4_K) ? 1 : 2;",
    )
change("MMQ_FEW_NWARPS  = 4;", f"MMQ_FEW_NWARPS  = {options.warps};")
change(
    "return type == GGML_TYPE_Q6_K ? 3 : 2;",
    f"return type == GGML_TYPE_Q6_K ? {options.stages} : 2;",
)
change(
    "static int mmq_few_ncg(const int64_t ncols) {",
    """static int spark_tiles() {
    static const int mask = [] {
        const char * e = std::getenv("SPARK_TILE");
        return e ? std::atoi(e) : 0;
    }();
    return mask;
}

static int mmq_few_ncg(const int64_t ncols) {""",
)
change(
    "if (mmq_few_nmt(type, 2, src0->ne[1], fp4) == 2) {",
    """// Use a 16-row CTA only on selected shapes with a whole number of two-unit stages.
        const int mask = spark_tiles();
        const bool narrow = type == GGML_TYPE_Q4_K && src0->ne[0] % 512 == 0 && (
             (src0->ne[0] == 19968 && (mask & 1)) ||
             (src0->ne[0] == 6656 && src0->ne[1] == 19968 && (mask & 2)) ||
             (src0->ne[0] <= 6656 && src0->ne[1] < 19968 && (mask & 4)));
        if (!narrow && mmq_few_nmt(type, 2, src0->ne[1], fp4) == 2) {""",
)
change(
    "const bool x_is_constant, const int * pairs,\n        const ggml_type type_dst) {",
    "const bool x_is_constant, const int * pairs,\n        const ggml_type type_dst, const int spark_mode) {",
)
change(
    "x_is_constant, pairs, dst->type);",
    "x_is_constant, pairs, dst->type, spark_tiles());",
)
change(
    "// MUL_MAT_ID: grid y is the pairs",
    "static int spark_tiles();\n\n// MUL_MAT_ID: grid y is the pairs",
)
change(
    "const uintptr_t p1 = p0 + (contig ? nrows_blk*row_bytes : row_bytes);",
    """const uintptr_t p1 = p0 + (contig ? nrows_blk*row_bytes : row_bytes);
            if (contig && !has_ids && nunits == 78 && (spark_mode & 8)) {
                // Prime only the first K stripe per row, reducing outstanding L2 requests.
                for (int j=tid; j<nrows_blk*32; j+=nwarps*warp_size) {
                    ggml_cuda_prefetch_l2((const void *)(p0 + (j/32)*row_bytes + (j%32)*128));
                }
                continue;
            }""",
)
copy = out / source.name
copy.write_text("#include <cstdlib>\n" + text)
commands = subprocess.check_output(
    ["ninja", "-t", "commands", "ggml-cuda"], cwd=build, text=True
).splitlines()
(compile_cmd,) = [c for c in commands if " -c " + str(source) + " " in c]
(link_cmd,) = [c for c in commands if " -o bin/libggml-cuda.so." in c]
args = shlex.split(compile_cmd)
obj = args[args.index("-o") + 1]
args = shlex.split(
    compile_cmd.replace(str(source), str(copy)).replace(obj, str(out / "tile.o"))
)
subprocess.run(args + ["-I" + str(cuda)], cwd=build, check=True)
args = shlex.split(link_cmd)
assert args[:2] == [":", "&&"] and args[-2:] == ["&&", ":"] and args.count(obj) == 1
args = args[2:-2]
args[args.index(obj)] = str(out / "tile.o")
args[args.index("-o") + 1] = str(out / "cuda.tmp")
subprocess.run(args, cwd=build, check=True)
(out / "cuda.tmp").replace(out / "libggml-cuda.so.1")
