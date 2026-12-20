"""One controlled run with the optional pilot overlay. The chat service is never modified."""

import argparse
import math
import sys
from pathlib import Path

import bench
import quality


def direct_template(path):
    # Bounded read of the local GGUF metadata. Refuse unknown templates.
    with path.open("rb") as f:
        data = f.read(24 * 1024 * 1024)
    name = b"tokenizer.chat_template"
    key = len(name).to_bytes(8, "little") + name + (8).to_bytes(4, "little")
    if not data.startswith(b"GGUF") or data.count(key) != 1:
        raise ValueError("unexpected GGUF metadata")
    pos = data.index(key) + len(key)
    length = int.from_bytes(data[pos : pos + 8], "little")
    if not 0 < length <= 64000 or pos + 8 + length > len(data):
        raise ValueError("unexpected template length")
    template = data[pos + 8 : pos + 8 + length].decode()
    marker = "{{- '<|start|>assistant' -}}"
    if (
        template.count(marker) != 1
        or marker not in template.split("if add_generation_prompt")[-1]
        or "message.get('recipient') or 'user'" not in template
    ):
        raise ValueError("unexpected Glimmer template")
    return template.replace(marker, "{{- '<|start|>assistant to=user<|message|>' -}}")


def options(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument(
        "suite", choices=[*bench.SUITES, "quality", "slice", "fresh", "mix", "erosion"]
    )
    parser.add_argument(
        "--budget", type=int, choices=[-1, 0, 64, 128, 256, 512], default=-1
    )
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Experimental text-only output prefix, no tools",
    )
    parser.add_argument(
        "--text-only",
        action="store_true",
        help="Use the pure content parser only with the direct answer prefix",
    )
    parser.add_argument("--head", type=int, default=0)
    parser.add_argument("--draft", type=int, default=0)
    parser.add_argument("--sharp", type=float, default=1.0)
    parser.add_argument("--reach", type=float, default=1.0)
    parser.add_argument("--cost", default="0.01,0.10,0.10")
    parser.add_argument("--tile", type=int, default=1)
    parser.add_argument("--rows", type=int, choices=range(8, 33), default=32)
    parser.add_argument("--depth", type=int, choices=range(4, 16), default=15)
    parser.add_argument("--copy", type=int, default=12)
    parser.add_argument("--width", type=int, default=128)
    parser.add_argument("--kv", choices=["f16", "q8_0"], default="f16")
    parser.add_argument(
        "--cuda",
        choices=[
            "tiles",
            "two",
            "warp3",
            "warp5",
            "warp6",
            "warp7",
            "warp8",
            "warp6pair",
            "pair6",
            "pair4",
        ],
        default="tiles",
    )
    parser.add_argument("--small", type=int, choices=[0, 3, 4, 8, 12, 15], default=0)
    parser.add_argument(
        "--chunk", type=int, choices=[0, 128, 256, 512, 1024], default=512
    )
    parser.add_argument("--fit", type=int, choices=(0, 1), default=1)
    parser.add_argument("--topk", type=int, choices=(0, 1), default=1)
    parser.add_argument("--suffix", type=int, choices=(0, 1), default=1)
    args = parser.parse_args(argv)
    if args.text_only and not args.direct:
        parser.error("text-only needs the direct answer prefix")
    if not (0.25 <= args.sharp <= 3 and 0.4 <= args.reach <= 1.6):
        parser.error("sharp or reach outside search range")
    if args.head and not (8192 <= args.head <= 196608 and args.head % 256 == 0):
        parser.error("bad draft prefix")
    if not (0 <= args.copy <= 64 and 8 <= args.width <= 256):
        parser.error("invalid copy options")
    costs = [float(x) for x in args.cost.split(",")]
    if len(costs) != 3 or not all(math.isfinite(x) and 0 <= x <= 5 for x in costs):
        parser.error("bad cost")
    for name in (
        "pilot/libllama.so.1",
        "pilot/libllama-common.so.1",
        args.cuda + "/libggml-cuda.so.1",
    ):
        if not (bench.LAB / name).is_file():
            raise SystemExit("missing " + name)
    return args


def apply_options(args, cmd, env):
    env.update(
        SMALLOPS=str(args.small),
        GGML_CUDA_GRAPH_CHUNK_SIZE=str(args.chunk),
        SMALLOPS_TOPK=str(args.topk),
        SPEC_TREE_FIT=str(args.fit),
        SPEC_TREE_SFX=str(args.suffix),
        SPARK_TREE_COST=args.cost,
        SPARK_HEAD_LIMIT=str(args.head),
        SPARK_SHARP=str(args.sharp),
        SPARK_REACH=str(args.reach),
        DRAFTOPT=str(args.draft),
        SPARK_TILE=str(args.tile),
        SPEC_TREE_N=str(args.rows),
        SPARK_COPY=str(args.copy),
        SPARK_WIDTH=str(args.width),
    )
    env["LD_LIBRARY_PATH"] = ":".join(
        str(bench.LAB / name) for name in ["pilot", args.cuda, "build/bin"]
    )
    for flag, val in [
        ("-ctk", args.kv),
        ("-ctv", args.kv),
        ("--spec-draft-n-max", args.depth),
    ]:
        cmd[cmd.index(flag) + 1] = str(val)
    if args.direct:
        cmd.extend(["--chat-template", direct_template(Path(cmd[cmd.index("-m") + 1]))])
    if args.text_only:
        cmd.append("--skip-chat-parsing")
    if args.budget >= 0:
        cmd.extend(["--reasoning-budget", str(args.budget)])
    return cmd, env


def main():
    args = options()
    original = bench.command

    def configure(*a, **kw):
        return apply_options(args, *original(*a, **kw))

    def annotate(fn):
        def call(proc, log, *a, **kw):
            row = fn(proc, log, *a, **kw)
            if args.head and "[pilot-head]" not in log.read_text(errors="ignore"):
                raise RuntimeError("requested draft prefix did not run")
            if args.direct and any(
                mark in row.get("text", "")
                for mark in ("<|start|>", "<|message|>", "to=self")
            ):
                raise RuntimeError("unexpected channel markup")
            row["pilot"] = vars(args)
            return row

        return call

    bench.command = configure
    bench.measure = annotate(bench.measure)
    bench.SUITES.update(
        slice=[("py", 192, 0, 123), ("ts", 192, 0, 121)],
        fresh=[("py", 320, 0, 123), ("ts", 320, 0, 121), ("rust", 320, 0, 223)],
        mix=[("diff", 512, 0.8, 225), ("rust", 512, 0, 223), ("ts", 512, 0, 121)],
        erosion=[("review", 320, 0, 322), ("diff", 320, 0, 349)],
    )
    if args.suite == "quality":
        quality.generate = annotate(quality.generate)
        sys.argv = [
            sys.argv[0],
            args.tag,
            "code",
            "--code-draft-opt",
            str(args.draft),
            "--code-cost",
            args.cost,
        ]
        quality.main()
    else:
        sys.argv = [
            sys.argv[0],
            "--kernels",
            "loop",
            "--suite",
            args.suite,
            "--tag",
            args.tag,
            "--kv",
            args.kv,
            "code",
        ]
        bench.main()


if __name__ == "__main__":
    main()
