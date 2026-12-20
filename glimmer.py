"""One OpenAI-compatible text endpoint for local GGUF models."""

import argparse
import asyncio
import fcntl
import os
import re
import signal
import socket
import sys
from pathlib import Path

from aiohttp import ClientError, ClientSession, ClientTimeout, web

import bench
import compat
import hardware
import router


def architecture(path):
    # Bounded metadata probe. This decides eligibility for a known pair only.
    with path.open("rb") as file:
        header = file.read(1024 * 1024)
    if not header.startswith(b"GGUF"):
        raise ValueError("Expected a local GGUF file")
    key = b"general.architecture"
    field = len(key).to_bytes(8, "little") + key + (8).to_bytes(4, "little")
    _, marker, rest = header.partition(field)
    if not marker:
        return "unknown"
    size = int.from_bytes(rest[:8], "little")
    return (
        rest[8 : 8 + size].decode("ascii", errors="replace")
        if 0 < size < 128
        else "unknown"
    )


def capacity(card, available, weight_gib, requested, *, single_engine=False):
    # Keep the same reserve for KV caches, draft weights, runtime and OS.
    copies = 1 if single_engine else 2
    room = available >= copies * weight_gib + 36
    if not requested:
        return 4 if card.spark and room else 1
    if requested > 1 and card.spark and not room:
        if single_engine:
            raise ValueError(
                "Insufficient unified memory for multiple slots. Use --slots 1"
            )
        raise ValueError(
            "Insufficient unified memory for two engines. Try --single-engine or --slots 1"
        )
    return requested


def routes(model, home, card, slots, *, single_engine=False):
    arch = architecture(model)
    if arch in ("clip", "dflash"):
        raise ValueError("Select a text model, not a projector or auxiliary model")
    known = model.resolve() in [
        (home / x).resolve() for x in ("fast.gguf", "current.gguf")
    ]
    special = (
        card.spark
        and known
        and arch == "muse-glimmer"
        and (home / "draft-int4.gguf").is_file()
    )
    solo, group = ("code6", "batch") if special else ("lookup", "plain")
    if slots == 1:
        return [(solo, 1)]
    if single_engine:
        return [(group, slots)]
    return [(solo, 1), (group, slots - 1)]


def engine(model, mode, slots, ctx, port, alias):
    if mode == "batch":
        cmd, env = bench.command("chain", kernels="loop", trace=False)
    else:
        cmd, env = compat.configure(model, "simple" if mode == "lookup" else mode)
    env.pop("SPARK_TRACE", None)
    for flag, value in [
        ("-m", model),
        ("-np", slots),
        ("-c", ctx * slots),
        ("--port", port),
        ("--alias", alias),
    ]:
        cmd[cmd.index(flag) + 1] = str(value)
    cmd.extend(["--cont-batching", "--no-context-shift"])
    return cmd, env


async def ready(proc, lane, session, stop):
    async with asyncio.timeout(180):
        while not stop.is_set():
            if proc.returncode is not None:
                raise RuntimeError(f"{lane.name} exited at startup ({proc.returncode})")
            try:
                async with session.get(
                    f"http://127.0.0.1:{lane.port}/props", allow_redirects=False
                ) as r:
                    if r.status == 200:
                        data = await r.json()
                        if data.get("total_slots") != lane.slots:
                            raise RuntimeError("Unexpected slot count")
                        ctx = data["default_generation_settings"]["n_ctx"]
                        print(
                            f"{lane.name} ready, {lane.slots} slot(s) of {ctx} tokens",
                            flush=True,
                        )
                        return
            except (ClientError, TimeoutError):
                pass
            await asyncio.sleep(0.25)


async def terminate(proc):
    if proc.returncode is None:
        try:
            proc.terminate()
            await asyncio.wait_for(proc.wait(), 10)
        except TimeoutError:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:
            pass


async def run(lanes, commands, port, alias):
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    runner = web.AppRunner(
        router.create_app(lanes, alias),
        access_log=None,
        handler_cancellation=True,
        shutdown_timeout=5,
    )
    processes = []
    waiters = []
    try:
        async with ClientSession(
            trust_env=False, timeout=ClientTimeout(total=3)
        ) as session:
            for lane, (cmd, env) in zip(lanes, commands, strict=True):
                proc = await asyncio.create_subprocess_exec(
                    *cmd, cwd=bench.LAB, env=env
                )
                processes.append(proc)
                await ready(proc, lane, session, stop)
                if stop.is_set():
                    return
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        print(f"Listening on http://127.0.0.1:{port}/v1 (model {alias})", flush=True)
        waiters = [
            asyncio.create_task(stop.wait()),
            *(asyncio.create_task(p.wait()) for p in processes),
        ]
        await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)
        if not stop.is_set():
            raise RuntimeError("A local engine stopped")
    finally:
        for t in waiters:
            t.cancel()
        await runner.cleanup()
        await asyncio.gather(*(terminate(p) for p in processes))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--model",
        type=Path,
        default=bench.WEIGHTS / "fast.gguf",
        help="Local text GGUF",
    )
    p.add_argument("--alias", default="local")
    p.add_argument(
        "--slots", type=int, default=0, help="Total slots 1-32. Default auto"
    )
    p.add_argument(
        "--single-engine",
        action="store_true",
        help="Share one copy of the target weights across all slots. Multiple slots use batch or plain decoding.",
    )
    p.add_argument("--ctx", type=int, default=16384, help="Requested context per slot")
    p.add_argument(
        "--port",
        type=int,
        default=bench.PORT,
        help="Reserves one additional local port per engine",
    )
    p.add_argument(
        "--check",
        action="store_true",
        help="Check configuration without loading weights",
    )
    args = p.parse_args()
    if (
        not re.fullmatch("[A-Za-z0-9._-]{1,64}", args.alias)
        or not 1024 <= args.port <= 65533
    ):
        p.error("invalid alias or port")
    if not 0 <= args.slots <= 32 or not 2048 <= args.ctx <= 65536:
        p.error("slots must be 0-32 and context 2048-65536")
    card = hardware.detect()
    path = args.model.expanduser().resolve(strict=True)
    slots = capacity(
        card,
        bench.headroom(),
        path.stat().st_size / 2**30,
        args.slots,
        single_engine=args.single_engine,
    )
    if args.ctx * slots > 524288:
        p.error("requested context exceeds 524288 tokens across slots")
    plan = routes(path, bench.WEIGHTS, card, slots, single_engine=args.single_engine)
    print(f"{card.name} sm_{card.arch}, {architecture(path)}, {plan}", flush=True)
    bench.LAB.mkdir(exist_ok=True)
    with (bench.LAB / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lanes = [
            router.Lane(name, args.port + i, n) for i, (name, n) in enumerate(plan, 1)
        ]
        commands = [
            engine(path, x.name, x.slots, args.ctx, x.port, args.alias) for x in lanes
        ]
        for cmd, _ in commands:
            if not os.access(cmd[0], os.X_OK):
                raise ValueError("Run ./install.sh first")
        for port in range(args.port, args.port + len(lanes) + 1):
            with socket.socket() as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("127.0.0.1", port))
        if args.check:
            return
        if card.spark:
            bench.guard(True)
        asyncio.run(run(lanes, commands, args.port, args.alias))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
        print(
            f"Startup or runtime failure: {exc or type(exc).__name__}", file=sys.stderr
        )
        sys.exit(1)
