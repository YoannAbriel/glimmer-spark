"""Run a single controlled GB10 profile, using the existing isolated harness."""

import argparse
import re
import sys

import bench

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--draft", type=int, default=0)
    p.add_argument("--pdl", type=int, choices=[0, 1])
    p.add_argument("--small", type=int, default=0)
    p.add_argument("--lib")
    p.add_argument("--tile", type=int, default=0)
    p.add_argument("--depth", type=int, choices=range(1, 16))
    p.add_argument("--draft-file", choices=["draft.gguf", "draft-int4.gguf"])
    p.add_argument("--resume", action="store_true")
    p.add_argument("--copy", type=int, default=0)
    p.add_argument("--width", type=int, default=24)
    p.add_argument("--nodes", type=int, choices=range(2, 65))
    p.add_argument("--grow")
    opts, args = p.parse_known_args()
    original = bench.command

    def command(*a, **kw):
        if a[0] == "code":
            p.error(
                "use spark with explicit flags for experiments, or bench.py for code"
            )
        cmd, env = original(*a, **kw)
        env["DRAFTOPT"] = str(opts.draft)
        env["SMALLOPS"] = str(opts.small)
        if opts.pdl is not None:
            env["GGML_CUDA_PDL"] = str(opts.pdl)
        if opts.lib:
            assert re.fullmatch(r"[a-z0-9_]+", opts.lib)
            lib = bench.LAB / opts.lib
            assert lib.is_dir()
            env["LD_LIBRARY_PATH"] = str(lib) + ":" + env["LD_LIBRARY_PATH"]
        if opts.draft_file:
            cmd[cmd.index("-md") + 1] = str(bench.WEIGHTS / opts.draft_file)
        if opts.depth:
            cmd[cmd.index("--spec-draft-n-max") + 1] = str(opts.depth)
        if opts.nodes:
            env["SPEC_TREE_N"] = str(opts.nodes)
        if opts.grow:
            env["SPEC_TREE_GROW"] = opts.grow
        env["SPARK_TILE"] = str(opts.tile)
        if opts.resume:
            env["SPARK_RESUME"] = "1"
        env["SPARK_COPY"] = str(opts.copy)
        env["SPARK_WIDTH"] = str(opts.width)
        print("knobs", vars(opts), flush=True)
        return cmd, env

    measure = bench.measure

    def annotated(*a, **kw):
        return dict(measure(*a, **kw), knobs=vars(opts))

    bench.measure = annotated
    bench.command = command
    sys.argv = [sys.argv[0], "--kernels", "loop", "--cost", "0.01,0.10,0.10"] + args
    bench.SUITES["slice"] = [("py", 192, 0, 123), ("ts", 192, 0, 121)]
    bench.SUITES["dev"] = [
        ("rust", 512, 0, 223),
        ("diff", 512, 0.8, 225),
        ("ts", 512, 0.8, 324),
        ("py", 512, 0, 321),
    ]
    bench.main()
