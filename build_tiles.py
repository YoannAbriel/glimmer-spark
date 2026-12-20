"""Build an opt-in GB10 CUDA overlay from the local generated Ninja commands."""

import argparse

from adapt import ENGINE, overlay
from build_pilot import LAB, compile_file, link, ninja_commands


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--warps", type=int, choices=(2, 3, 4, 5, 6, 7, 8), default=4)
    parser.add_argument("--stages", choices=(2, 3), type=int, default=3)
    parser.add_argument(
        "--q6-pair",
        action="store_true",
        help="Two Q6_K units per stage on small batches",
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
    out = LAB / ("tiles" if options.warps == 4 else f"warp{options.warps}")
    if options.stages == 2:
        out = LAB / ("two" if options.warps == 4 else f"warp{options.warps}_two")
    if options.q6_pair:
        out = LAB / ("pair6" if options.warps == 4 else "warp6pair")
        options.stages = 2
    if options.q4_pair:
        out = LAB / "pair4"
        options.stages = 3
    overlay("tiles", out)
    cuda = ENGINE / "ggml/src/ggml-cuda"
    pair = 6 if options.q6_pair else 4 if options.q4_pair else 0
    flags = [
        "-I" + str(cuda),
        f"-DSPARK_WARPS={options.warps}",
        f"-DSPARK_STAGES={options.stages}",
        f"-DSPARK_PAIR={pair}",
    ]
    commands = ninja_commands("ggml-cuda")
    obj = compile_file(commands, cuda / "mmq-few.cu", out, flags)
    link(commands, "ggml-cuda", out, [obj])


if __name__ == "__main__":
    main()
