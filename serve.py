#!/usr/bin/env python3
"""Optional text-only lab server. Never updates or stops the user's service."""

import argparse
import fcntl
import os

from bench import LAB, PORT, PRESETS, command, guard, shell


def tuned_command(profile):
    import pilot

    opts = pilot.options(["serve", "quality", *TUNED[profile]])
    return pilot.apply_options(opts, *command("code", kernels="loop", trace=False))


TUNED = {"code6": ["--cuda", "warp6"], "direct": ["--direct", "--text-only"]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("profile", choices=[*PRESETS, *TUNED])
    p.add_argument("--kv", choices=["f16", "q8_0"], default="f16")
    p.add_argument("--official", action="store_true")
    p.add_argument("--cost")
    p.add_argument("--pack", action="store_true")
    p.add_argument("--kernels", choices=["safe", "loop"], default="safe")
    a = p.parse_args()
    LAB.mkdir(exist_ok=True)
    lock = (LAB / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.set_inheritable(lock.fileno(), True)
    if shell("ss", "-H", "-ltn", f"sport = :{PORT}"):
        raise SystemExit("Lab port busy")
    guard(True)
    if a.profile in TUNED:
        if (
            a.official
            or a.pack
            or a.kv != "f16"
            or a.cost not in (None, "0.01,0.10,0.10")
        ):
            p.error("tuned profiles have fixed settings")
        args, env = tuned_command(a.profile)
    else:
        args, env = command(
            a.profile,
            a.official,
            a.kv,
            a.cost,
            trace=False,
            kernels=a.kernels,
            pack=a.pack,
        )
    if a.profile == "code" and not (LAB / "tiles/libggml-cuda.so.1").is_file():
        raise SystemExit("Missing CUDA overlay. Run build.sh")
    args.extend(["--sleep-idle-seconds", "180"])
    os.chdir(LAB)
    os.execve(args[0], args, env)


if __name__ == "__main__":
    main()
